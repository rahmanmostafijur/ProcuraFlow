"""Fixtures for the Copilot tests, loaded as a pytest plugin from conftest.py.

``copilot`` switches the feature on for one test with fake providers and points background work at the test database;
nothing here can reach AWS or Pinecone. The settings are tuned so small synthetic documents give several chunks and
the hashed-word fake embedding clears the relevance floor.
"""

from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.copilot.deps import get_copilot_settings, get_session_factory
from app.copilot.fakes import FakeChatModel, HashEmbeddingModel, InMemoryVectorStore
from app.copilot.interfaces import EmbeddingBatch
from app.copilot.namespace import vector_namespace
from app.copilot.providers import Providers, get_providers
from app.core.config import Settings
from app.main import app

TEST_SECRET = "test-only-secret-key-0123456789abcdef0123456789abcdef"


class ControllableEmbeddings(HashEmbeddingModel):
    """The hashing embedding, with errors a test can queue up: each is raised by one call, in order."""

    def __init__(self, dimension: int) -> None:
        super().__init__(dimension)
        self.queued_errors: list[Exception] = []

    def fail_next(self, *errors: Exception) -> None:
        self.queued_errors.extend(errors)

    async def embed_documents(self, texts: Sequence[str]) -> EmbeddingBatch:
        if self.queued_errors:
            raise self.queued_errors.pop(0)
        return await super().embed_documents(texts)

    async def embed_query(self, text: str) -> list[float]:
        if self.queued_errors:
            raise self.queued_errors.pop(0)
        return await super().embed_query(text)


class ControllableVectors(InMemoryVectorStore):
    def __init__(self) -> None:
        super().__init__()
        self.queued_errors: list[Exception] = []

    def fail_next(self, *errors: Exception) -> None:
        self.queued_errors.extend(errors)

    async def delete(self, namespace: str, ids: Sequence[str]) -> None:
        if self.queued_errors:
            raise self.queued_errors.pop(0)
        await super().delete(namespace, ids)


@dataclass
class CopilotEnv:
    settings: Settings
    chat: FakeChatModel
    embeddings: ControllableEmbeddings
    vectors: ControllableVectors
    providers: Providers

    @property
    def namespace(self) -> str:
        return vector_namespace(settings=self.settings)

    def stored_ids(self) -> set[str]:
        return self.vectors.ids(self.namespace)


def copilot_settings(**overrides: object) -> Settings:
    base: dict[str, object] = {
        "environment": "test",
        "jwt_secret_key": TEST_SECRET,
        "copilot_enabled": True,
        "copilot_provider": "fake",
        "copilot_embedding_dimension": 256,
        "copilot_min_relevance": 0.05,
        "copilot_chunk_size": 300,
        "copilot_chunk_overlap": 50,
        "copilot_top_k": 4,
    }
    return Settings(_env_file=None, **{**base, **overrides})  # type: ignore[arg-type]


CopilotFactory = Callable[..., CopilotEnv]


@pytest.fixture
def copilot_factory(session_factory: async_sessionmaker[AsyncSession]) -> Iterator[CopilotFactory]:
    """Build and install a Copilot environment with chosen settings; everything is removed after the test."""

    def install(**overrides: object) -> CopilotEnv:
        settings = copilot_settings(**overrides)
        chat = FakeChatModel()
        embeddings = ControllableEmbeddings(settings.copilot_embedding_dimension)
        vectors = ControllableVectors()
        providers = Providers(chat=chat, embeddings=embeddings, vectors=vectors, is_real=False)
        app.dependency_overrides[get_copilot_settings] = lambda: settings
        app.dependency_overrides[get_providers] = lambda: providers
        app.dependency_overrides[get_session_factory] = lambda: session_factory
        return CopilotEnv(settings, chat, embeddings, vectors, providers)

    yield install
    for dependency in (get_copilot_settings, get_providers, get_session_factory):
        app.dependency_overrides.pop(dependency, None)


@pytest.fixture
def copilot(copilot_factory: CopilotFactory) -> CopilotEnv:
    """The Copilot switched on with default test settings."""
    return copilot_factory()
