"""Timeouts and bounded retries around provider calls, so a slow or throttled provider cannot hang a request or be
hammered forever. The wrappers implement the same protocols as the providers they wrap."""

import asyncio
from collections.abc import Awaitable, Callable, Sequence

from app.copilot.interfaces import (
    ChatModel,
    ChatReply,
    EmbeddingBatch,
    EmbeddingModel,
    TransientProviderError,
    VectorMatch,
    VectorRecord,
    VectorStore,
)

BASE_DELAY_SECONDS = 0.5
MAX_DELAY_SECONDS = 8.0
Sleep = Callable[[float], Awaitable[None]]


async def call_with_retries[T](
    operation: Callable[[], Awaitable[T]],
    *,
    timeout_seconds: float,
    max_retries: int,
    sleep: Sleep = asyncio.sleep,
) -> T:
    """Run ``operation`` with a per-attempt timeout; retry only transient failures, at most ``max_retries`` times.

    A failure that is not transient (a refused request, bad credentials) is raised at once: retrying it would only
    cost more. After the last attempt the transient error is raised.
    """
    attempt = 0
    while True:
        try:
            async with asyncio.timeout(timeout_seconds):
                return await operation()
        except (TransientProviderError, TimeoutError) as error:
            if attempt >= max_retries:
                if isinstance(error, TransientProviderError):
                    raise
                raise TransientProviderError(
                    f"the provider did not answer within {timeout_seconds:g} seconds"
                ) from error
            await sleep(min(BASE_DELAY_SECONDS * 2**attempt, MAX_DELAY_SECONDS))
            attempt += 1


class ResilientChatModel:
    def __init__(self, inner: ChatModel, *, timeout_seconds: float, max_retries: int, sleep: Sleep = asyncio.sleep):
        self._inner, self._timeout, self._retries, self._sleep = inner, timeout_seconds, max_retries, sleep
        self.model_id = inner.model_id

    async def complete(self, system: str, user: str, *, max_output_tokens: int) -> ChatReply:
        return await call_with_retries(
            lambda: self._inner.complete(system, user, max_output_tokens=max_output_tokens),
            timeout_seconds=self._timeout,
            max_retries=self._retries,
            sleep=self._sleep,
        )


class ResilientEmbeddingModel:
    def __init__(
        self, inner: EmbeddingModel, *, timeout_seconds: float, max_retries: int, sleep: Sleep = asyncio.sleep
    ):
        self._inner, self._timeout, self._retries, self._sleep = inner, timeout_seconds, max_retries, sleep
        self.model_id = inner.model_id
        self.dimension = inner.dimension

    async def embed_documents(self, texts: Sequence[str]) -> EmbeddingBatch:
        return await call_with_retries(
            lambda: self._inner.embed_documents(texts),
            timeout_seconds=self._timeout,
            max_retries=self._retries,
            sleep=self._sleep,
        )

    async def embed_query(self, text: str) -> list[float]:
        return await call_with_retries(
            lambda: self._inner.embed_query(text),
            timeout_seconds=self._timeout,
            max_retries=self._retries,
            sleep=self._sleep,
        )


class ResilientVectorStore:
    def __init__(self, inner: VectorStore, *, timeout_seconds: float, max_retries: int, sleep: Sleep = asyncio.sleep):
        self._inner, self._timeout, self._retries, self._sleep = inner, timeout_seconds, max_retries, sleep

    async def upsert(self, namespace: str, records: Sequence[VectorRecord]) -> None:
        await call_with_retries(
            lambda: self._inner.upsert(namespace, records),
            timeout_seconds=self._timeout,
            max_retries=self._retries,
            sleep=self._sleep,
        )

    async def query(
        self, namespace: str, vector: Sequence[float], top_k: int, access_values: Sequence[str]
    ) -> list[VectorMatch]:
        return await call_with_retries(
            lambda: self._inner.query(namespace, vector, top_k, access_values),
            timeout_seconds=self._timeout,
            max_retries=self._retries,
            sleep=self._sleep,
        )

    async def delete(self, namespace: str, ids: Sequence[str]) -> None:
        await call_with_retries(
            lambda: self._inner.delete(namespace, ids),
            timeout_seconds=self._timeout,
            max_retries=self._retries,
            sleep=self._sleep,
        )
