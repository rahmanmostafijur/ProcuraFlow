"""Answering a question from the indexed documents, with citations.

The order is deliberate: rate limit, embed the question, query the vector store with the caller's access values, check
every hit again against the database, drop weak hits, and only then call the chat model. When nothing relevant is left
the model is not called at all, so "I do not know" costs one embedding and cannot be talked into an invention.
"""

import logging
import time
from collections.abc import Callable, Mapping, Sequence

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.copilot.deps import provider_error_to_http
from app.copilot.interfaces import MetadataValue, ProviderError, TokenUsage, VectorMatch, estimate_tokens, log_text
from app.copilot.namespace import vector_namespace
from app.copilot.providers import Providers
from app.copilot.text import (
    QA_SYSTEM,
    SourcePassage,
    build_question_prompt,
    resolve_citations,
    snippet_of,
)
from app.core.config import Settings
from app.models.copilot import CopilotDocument, CopilotUsage
from app.models.user import User
from app.schemas.copilot import AnswerRead, CitationRead
from app.services import copilot_usage_service as usage
from app.services.copilot_access import access_values, can_read

logger = logging.getLogger(__name__)

KIND_ASK = "ask"
STATUS_READY = "ready"
MSG_NOT_FOUND = "I could not find this in the documents you have access to."


def _int_metadata(metadata: Mapping[str, MetadataValue], key: str) -> int | None:
    value = metadata.get(key)
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else None


Readable = Callable[[CopilotDocument], bool]


async def _readable_documents(
    db: AsyncSession, readable: Readable, matches: list[VectorMatch]
) -> dict[int, CopilotDocument]:
    """The documents behind the hits that still exist, are ready and pass ``readable``, per the database."""
    ids = {doc_id for match in matches if (doc_id := _int_metadata(match.metadata, "document_id")) is not None}
    if not ids:
        return {}
    rows = await db.scalars(select(CopilotDocument).where(CopilotDocument.id.in_(ids)))
    return {d.id: d for d in rows if d.status == STATUS_READY and readable(d)}


def _passages(
    matches: list[VectorMatch], documents: dict[int, CopilotDocument], min_relevance: float
) -> list[SourcePassage]:
    passages = []
    for match in matches:
        doc_id = _int_metadata(match.metadata, "document_id")
        document = documents.get(doc_id) if doc_id is not None else None
        if document is None or match.score < min_relevance:
            continue
        passages.append(
            SourcePassage(
                document_id=document.id,
                title=document.title,
                filename=document.filename,
                page=_int_metadata(match.metadata, "page"),
                text=match.text,
                score=match.score,
            )
        )
    return passages


async def retrieve_passages(
    db: AsyncSession,
    providers: Providers,
    settings: Settings,
    query: str,
    *,
    access: Sequence[str],
    readable: Readable,
) -> list[SourcePassage]:
    """The passages that answer ``query``: the vector store is asked only for ``access`` values, every hit is checked
    again against its database row with ``readable``, and weak hits are dropped. Raises ProviderError."""
    vector = await providers.embeddings.embed_query(query)
    matches = await providers.vectors.query(vector_namespace(settings=settings), vector, settings.copilot_top_k, access)
    documents = await _readable_documents(db, readable, matches)
    return _passages(matches, documents, settings.copilot_min_relevance)


def citation_of(passage: SourcePassage) -> CitationRead:
    return CitationRead(
        document_id=passage.document_id,
        title=passage.title,
        filename=passage.filename,
        page=passage.page,
        snippet=snippet_of(passage.text),
        score=round(max(0.0, min(1.0, passage.score)), 4),
    )


def _elapsed_ms(started: float) -> int:
    return int((time.perf_counter() - started) * 1000)


async def _fail(
    db: AsyncSession,
    settings: Settings,
    user: User,
    reservation: CopilotUsage,
    model_id: str,
    started: float,
    error: ProviderError,
) -> HTTPException:
    """Record the failed call (it counts against the rate limit like any other), commit, and give back the response."""
    logger.warning("copilot ask failed: %s", log_text(error))
    usage.record_usage(
        db,
        settings,
        user_id=user.id,
        kind=KIND_ASK,
        model_id=model_id,
        latency_ms=_elapsed_ms(started),
        succeeded=False,
        reservation=reservation,
    )
    await db.commit()
    return provider_error_to_http(error)


async def ask(db: AsyncSession, providers: Providers, settings: Settings, user: User, question: str) -> AnswerRead:
    if len(question) > settings.copilot_max_question_chars:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Questions can be at most {settings.copilot_max_question_chars} characters long",
        )
    reservation = await usage.reserve_allowance(db, settings, user.id, KIND_ASK)
    # Commit the reservation, which also ends the transaction: the provider calls below can take a minute, and a
    # connection must not be held for that long.
    await db.commit()
    started = time.perf_counter()
    embedding_tokens = estimate_tokens(question)

    try:
        passages = await retrieve_passages(
            db,
            providers,
            settings,
            question,
            access=access_values(user),
            readable=lambda document: can_read(document, user),
        )
    except ProviderError as error:
        raise await _fail(db, settings, user, reservation, providers.embeddings.model_id, started, error) from error

    if not passages:
        usage.record_usage(
            db,
            settings,
            user_id=user.id,
            kind=KIND_ASK,
            model_id=providers.embeddings.model_id,
            embedding_tokens=embedding_tokens,
            latency_ms=_elapsed_ms(started),
            succeeded=True,
            reservation=reservation,
        )
        await db.commit()
        return AnswerRead(answer=MSG_NOT_FOUND, grounded=False, citations=[])

    try:
        reply = await providers.chat.complete(
            QA_SYSTEM, build_question_prompt(passages, question), max_output_tokens=settings.copilot_max_output_tokens
        )
    except ProviderError as error:
        raise await _fail(db, settings, user, reservation, providers.chat.model_id, started, error) from error

    resolved = resolve_citations(reply.text, len(passages))
    usage.record_usage(
        db,
        settings,
        user_id=user.id,
        kind=KIND_ASK,
        model_id=reply.model_id,
        chat=TokenUsage(reply.usage.input_tokens, reply.usage.output_tokens),
        embedding_tokens=embedding_tokens,
        latency_ms=_elapsed_ms(started),
        succeeded=True,
        reservation=reservation,
    )
    await db.commit()
    if resolved is None:
        return AnswerRead(answer=MSG_NOT_FOUND, grounded=False, citations=[])
    return AnswerRead(
        answer=resolved.text, grounded=True, citations=[citation_of(passages[number - 1]) for number in resolved.cited]
    )
