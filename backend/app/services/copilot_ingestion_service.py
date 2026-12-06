"""Indexing a Copilot document: read the stored file, split it, embed the chunks and write the vectors.

It runs after the upload request has returned, in a session of its own, so every outcome has to end up in the
document's row: ``ready``, or ``failed`` with a short reason the uploader can act on (never the provider's raw message
and never any of the document's text). A failed document can be retried; a retry first removes whatever the earlier
attempt had written, so the vector store never holds two versions of one document.
"""

import logging
import time
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.copilot.ingest_types import Chunk, IngestionError
from app.copilot.interfaces import (
    EmbeddingModel,
    ProviderError,
    TransientProviderError,
    VectorRecord,
    VectorStore,
    log_text,
)
from app.copilot.namespace import vector_namespace
from app.core.config import Settings
from app.models.copilot import CopilotDocument
from app.services import copilot_access, copilot_usage_service
from app.services.audit_service import record_audit_event
from app.storage import StorageBackend, StoredObjectNotFoundError

logger = logging.getLogger(__name__)

EMBED_BATCH = 32
MSG_BUSY = "The AI service was busy or unreachable. Use Retry in a few minutes."
MSG_REFUSED = "The AI service refused the request. Ask an administrator to check the Copilot settings."
MSG_MISSING_FILE = "The stored file could not be found. Upload it again."
MSG_UNEXPECTED = "Indexing failed unexpectedly. Use Retry; if it keeps failing, ask an administrator."


async def _begin(session: AsyncSession, document_id: int) -> tuple[CopilotDocument, int] | None:
    """Claim the document for indexing; None when it is gone or someone else already has it."""
    document = await session.scalar(
        select(CopilotDocument)
        .where(CopilotDocument.id == document_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if document is None or document.status != "pending":
        return None
    previous_chunks = document.chunk_count
    document.status = "indexing"
    document.attempts += 1
    document.error_message = None
    await session.commit()
    return document, previous_chunks


async def _chunks_of(storage: StorageBackend, document: CopilotDocument, settings: Settings) -> list[Chunk]:
    # pypdf and the LangChain splitters take most of a second to import, so they load with the first document.
    from app.copilot.loaders import parse_document_isolated, split_documents  # noqa: PLC0415

    data = await storage.read(document.storage_key)
    # A PDF is read in a child process that is killed at the time limit: a hostile file can neither stall the event
    # loop nor keep this task busy for ever.
    pages = await parse_document_isolated(
        data,
        document.content_type,
        max_pages=settings.copilot_max_document_pages,
        max_bytes=settings.copilot_max_document_bytes,
        timeout_seconds=settings.copilot_pdf_timeout_seconds,
    )
    return split_documents(pages, chunk_size=settings.copilot_chunk_size, chunk_overlap=settings.copilot_chunk_overlap)


async def _write_vectors(
    document: CopilotDocument, chunks: list[Chunk], embeddings: EmbeddingModel, vectors: VectorStore, namespace: str
) -> int:
    """Embed and upsert in batches; returns the embedding tokens used."""
    tokens = 0
    for start in range(0, len(chunks), EMBED_BATCH):
        batch = chunks[start : start + EMBED_BATCH]
        embedded = await embeddings.embed_documents([chunk.text for chunk in batch])
        tokens += embedded.input_tokens
        await vectors.upsert(
            namespace,
            [
                VectorRecord(
                    id=f"{document.id}:{chunk.index}",
                    vector=vector,
                    text=chunk.text,
                    metadata={
                        "document_id": document.id,
                        "page": chunk.page or 0,
                        "chunk": chunk.index,
                        "access": copilot_access.access_value_of(document),
                    },
                )
                for chunk, vector in zip(batch, embedded.vectors, strict=True)
            ],
        )
    return tokens


def _failure_message(error: Exception) -> str:
    if isinstance(error, IngestionError):
        return str(error)
    if isinstance(error, TransientProviderError):
        return MSG_BUSY
    if isinstance(error, ProviderError):
        return MSG_REFUSED
    if isinstance(error, StoredObjectNotFoundError):
        return MSG_MISSING_FILE
    return MSG_UNEXPECTED


async def ingest_document(
    session_factory: async_sessionmaker[AsyncSession],
    storage: StorageBackend,
    embeddings: EmbeddingModel,
    vectors: VectorStore,
    settings: Settings,
    document_id: int,
    actor_id: int,
) -> None:
    """Index one pending document. Never raises: the outcome is recorded on the document."""
    namespace = vector_namespace(settings=settings)
    started = time.monotonic()
    async with session_factory() as session:
        claimed = await _begin(session, document_id)
        if claimed is None:
            return
        document, previous_chunks = claimed
        try:
            chunks = await _chunks_of(storage, document, settings)
            # Record how many vectors this attempt may write before writing any, so a delete after a crash still
            # knows every id to remove; then clear what an earlier attempt left behind.
            stale_ids = [f"{document.id}:{index}" for index in range(max(previous_chunks, len(chunks)))]
            document.chunk_count = len(chunks)
            document.page_count = max((chunk.page or 0 for chunk in chunks), default=0) or None
            await session.commit()
            await vectors.delete(namespace, stale_ids)
            tokens = await _write_vectors(document, chunks, embeddings, vectors, namespace)
        except Exception as error:
            await _record_failure(session, settings, document, actor_id, error, started)
            return
        document.status = "ready"
        document.error_message = None
        document.embedding_model = embeddings.model_id
        document.indexed_at = datetime.now(UTC)
        copilot_usage_service.record_usage(
            session,
            settings,
            user_id=actor_id,
            kind="ingest",
            model_id=embeddings.model_id,
            embedding_tokens=tokens,
            latency_ms=int((time.monotonic() - started) * 1000),
            succeeded=True,
        )
        await record_audit_event(
            db=session,
            user_id=actor_id,
            action="copilot_document_indexed",
            entity_type="copilot_document",
            entity_id=document.id,
            extra_data={"chunks": len(chunks), "attempt": document.attempts},
        )
        await session.commit()


async def _record_failure(
    session: AsyncSession,
    settings: Settings,
    document: CopilotDocument,
    actor_id: int,
    error: Exception,
    started: float,
) -> None:
    if not isinstance(error, IngestionError | ProviderError | StoredObjectNotFoundError):
        logger.exception("copilot indexing failed unexpectedly document_id=%s", document.id)
    else:
        logger.warning("copilot indexing failed document_id=%s reason=%s", document.id, log_text(error))
    await session.rollback()
    failed = await session.get(CopilotDocument, document.id, populate_existing=True)
    if failed is None:
        return
    failed.status = "failed"
    failed.error_message = _failure_message(error)[:300]
    copilot_usage_service.record_usage(
        session,
        settings,
        user_id=actor_id,
        kind="ingest",
        model_id=failed.embedding_model or "none",
        latency_ms=int((time.monotonic() - started) * 1000),
        succeeded=False,
    )
    await record_audit_event(
        db=session,
        user_id=actor_id,
        action="copilot_document_index_failed",
        entity_type="copilot_document",
        entity_id=failed.id,
        extra_data={"reason": failed.error_message, "attempt": failed.attempts},
    )
    await session.commit()
