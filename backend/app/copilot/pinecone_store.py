"""Pinecone vector store through the official client (see docs/copilot/ADR-001 for why not ``langchain-pinecone``).

Imported only when ``COPILOT_PROVIDER=aws`` is in use. The store is given a function that returns the index, so a
test can hand it a fake; only ``build_vector_store`` makes a real client, and it does so on first use, not at start-up.
"""

import asyncio
from collections.abc import Awaitable, Callable, Sequence
from typing import Any

from app.copilot.interfaces import ProviderError, TransientProviderError, VectorMatch, VectorRecord
from app.core.config import Settings

UPSERT_BATCH = 100
DELETE_BATCH = 1000
TEXT_KEY = "text"
RETRYABLE_STATUS = frozenset({408, 429, 500, 502, 503, 504})

IndexProvider = Callable[[], Awaitable[Any]]


def translate_error(error: Exception) -> ProviderError:
    """A provider error whose message is safe to show: a status or a class name, never the request body."""
    # The Pinecone client carries the HTTP code as ``status_code``; ``status`` is what older clients and urllib3 use.
    status = getattr(error, "status_code", None) or getattr(error, "status", None)
    name = type(error).__name__
    if status in RETRYABLE_STATUS or name in {"PineconeTimeoutError", "PineconeConnectionError", "TimeoutError"}:
        return TransientProviderError(f"Pinecone is busy or unreachable ({status or name})")
    return ProviderError(f"Pinecone refused the request ({status or name})")


def _vector_payload(record: VectorRecord) -> dict[str, Any]:
    metadata: dict[str, Any] = dict(record.metadata)
    metadata[TEXT_KEY] = record.text
    return {"id": record.id, "values": record.vector, "metadata": metadata}


class PineconeVectorStore:
    def __init__(self, index_provider: IndexProvider) -> None:
        self._index_provider = index_provider
        self._index: Any = None

    async def _get_index(self) -> Any:
        if self._index is None:
            try:
                self._index = await self._index_provider()
            except ProviderError:
                raise
            except Exception as error:
                raise translate_error(error) from error
        return self._index

    async def upsert(self, namespace: str, records: Sequence[VectorRecord]) -> None:
        index = await self._get_index()
        try:
            for start in range(0, len(records), UPSERT_BATCH):
                batch = records[start : start + UPSERT_BATCH]
                await index.upsert(vectors=[_vector_payload(record) for record in batch], namespace=namespace)
        except Exception as error:
            raise translate_error(error) from error

    async def query(
        self, namespace: str, vector: Sequence[float], top_k: int, access_values: Sequence[str]
    ) -> list[VectorMatch]:
        index = await self._get_index()
        try:
            response = await index.query(
                vector=list(vector),
                top_k=top_k,
                namespace=namespace,
                filter={"access": {"$in": list(access_values)}},
                include_metadata=True,
            )
        except Exception as error:
            raise translate_error(error) from error
        matches: list[VectorMatch] = []
        for match in response.matches:
            metadata = dict(match.metadata or {})
            text = str(metadata.pop(TEXT_KEY, ""))
            matches.append(VectorMatch(id=match.id, score=float(match.score), text=text, metadata=metadata))
        return matches

    async def delete(self, namespace: str, ids: Sequence[str]) -> None:
        if not ids:
            return
        index = await self._get_index()
        try:
            for start in range(0, len(ids), DELETE_BATCH):
                await index.delete(ids=list(ids[start : start + DELETE_BATCH]), namespace=namespace)
        except Exception as error:
            raise translate_error(error) from error


def build_vector_store(settings: Settings) -> PineconeVectorStore:
    """A store that creates its Pinecone client on first use. With no host configured it looks the host up by index
    name and refuses an index whose dimension differs from COPILOT_EMBEDDING_DIMENSION."""

    async def provide_index() -> Any:
        from pinecone import AsyncIndex  # noqa: PLC0415 - loaded only when this provider is selected

        api_key = settings.copilot_pinecone_api_key or ""
        host = settings.copilot_pinecone_index_host
        if not host:
            host = await asyncio.to_thread(_look_up_host, settings)
        return AsyncIndex(host=host, api_key=api_key, timeout=float(settings.copilot_request_timeout_seconds))

    return PineconeVectorStore(provide_index)


def _look_up_host(settings: Settings) -> str:
    from pinecone import Pinecone  # noqa: PLC0415 - loaded only when this provider is selected

    description = Pinecone(api_key=settings.copilot_pinecone_api_key or "").describe_index(
        settings.copilot_pinecone_index_name or ""
    )
    if int(description.dimension or 0) != settings.copilot_embedding_dimension:
        raise ProviderError(
            f"The Pinecone index has dimension {description.dimension} but COPILOT_EMBEDDING_DIMENSION is "
            f"{settings.copilot_embedding_dimension}"
        )
    return str(description.host)
