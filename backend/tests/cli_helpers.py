"""Test doubles shared by the tests of the Copilot commands. None of them can reach the network."""

from collections.abc import Sequence

from app.copilot.fakes import FakeChatModel, HashEmbeddingModel, InMemoryVectorStore
from app.copilot.interfaces import ProviderError, VectorMatch
from app.copilot.providers import Providers
from app.core.config import Settings
from tests.conftest_copilot import copilot_settings


class CountingVectors(InMemoryVectorStore):
    """An in-memory store that can say how many vectors remain in any namespace and can fail on demand."""

    def __init__(self, fail_queries: bool = False) -> None:
        super().__init__()
        self.fail_queries = fail_queries

    def total(self) -> int:
        return sum(len(records) for records in self._namespaces.values())

    async def query(
        self, namespace: str, vector: Sequence[float], top_k: int, access_values: Sequence[str]
    ) -> list[VectorMatch]:
        if self.fail_queries:
            raise ProviderError("the store is down")
        return await super().query(namespace, vector, top_k, access_values)


def fake_providers(
    vectors: InMemoryVectorStore | None = None, dimension: int = 256, chat: FakeChatModel | None = None
) -> Providers:
    return Providers(
        chat=chat or FakeChatModel(),
        embeddings=HashEmbeddingModel(dimension),
        vectors=vectors or InMemoryVectorStore(),
        is_real=False,
    )


def never_build(_settings: object) -> Providers:
    raise AssertionError("a provider was built when none should be")


def never_ask(_prompt: str) -> str:
    raise AssertionError("the person was prompted when they should not have been")


def real_settings(**overrides: object) -> Settings:
    """Settings that select the real services, with made-up names and key. No client is ever built from them."""
    return copilot_settings(
        copilot_provider="aws",
        copilot_chat_model_id="chat-model-for-tests",
        copilot_embedding_model_id="embedding-model-for-tests",
        copilot_pinecone_api_key="not-a-real-key",
        copilot_pinecone_index_name="test-index",
        **overrides,
    )
