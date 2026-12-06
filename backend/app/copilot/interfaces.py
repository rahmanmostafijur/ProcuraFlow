"""The three things the Copilot needs from outside: a chat model, an embedding model and a vector store.

Each is a small protocol with a real implementation (Bedrock, Pinecone) and a deterministic fake. Nothing else in the
Copilot imports a provider library, so the whole feature can be tested offline and no test can spend money.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Protocol

# Metadata stored with a vector: plain values only, which every vector store accepts.
MetadataValue = str | int | bool
PUBLIC_ACCESS = "public"


class ProviderError(Exception):
    """A provider call failed for a reason retrying will not fix (bad request, access denied, bad configuration)."""


class TransientProviderError(ProviderError):
    """A provider call failed in a way that may succeed shortly: throttling, a timeout, a brief outage."""


@dataclass(frozen=True)
class TokenUsage:
    input_tokens: int = 0
    output_tokens: int = 0


@dataclass(frozen=True)
class ChatReply:
    text: str
    usage: TokenUsage
    model_id: str


@dataclass(frozen=True)
class EmbeddingBatch:
    vectors: list[list[float]]
    # Providers do not always report tokens for embeddings, so this may be an estimate (about four characters each).
    input_tokens: int


@dataclass(frozen=True)
class VectorRecord:
    id: str
    vector: list[float]
    text: str
    metadata: Mapping[str, MetadataValue] = field(default_factory=dict)


@dataclass(frozen=True)
class VectorMatch:
    id: str
    score: float
    text: str
    metadata: Mapping[str, MetadataValue]


class ChatModel(Protocol):
    """Writes text from a system instruction and one user message. It has no tools and cannot act."""

    model_id: str

    async def complete(self, system: str, user: str, *, max_output_tokens: int) -> ChatReply: ...


class EmbeddingModel(Protocol):
    model_id: str
    dimension: int

    async def embed_documents(self, texts: Sequence[str]) -> EmbeddingBatch: ...

    async def embed_query(self, text: str) -> list[float]: ...


class VectorStore(Protocol):
    """Vectors grouped by namespace. ``access_values`` limits a query to vectors whose ``access`` metadata is one of
    them, so who may see a passage is decided by the store and not by the caller remembering to filter afterwards."""

    async def upsert(self, namespace: str, records: Sequence[VectorRecord]) -> None: ...

    async def query(
        self, namespace: str, vector: Sequence[float], top_k: int, access_values: Sequence[str]
    ) -> list[VectorMatch]: ...

    async def delete(self, namespace: str, ids: Sequence[str]) -> None: ...


def log_text(error: Exception) -> str:
    """What to write to the server log for a failed call. A ProviderError's message was written to be safe (the
    provider's error code, never the request or response), and the operator needs it to tell a missing permission from
    a wrong region. Any other exception is logged by type only: its text may quote a document."""
    return f"{type(error).__name__}: {error}" if isinstance(error, ProviderError) else type(error).__name__


def estimate_tokens(text: str) -> int:
    """About four characters per token: a cost estimate, never a limit that matters."""
    return max(1, len(text) // 4)
