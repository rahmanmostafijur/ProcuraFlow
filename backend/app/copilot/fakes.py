"""Deterministic stand-ins for the real providers. Every test, the evaluation script's offline mode and local
development with ``COPILOT_PROVIDER=fake`` use these; none of them can reach the network or spend money.

The fakes are honest about being fakes: the embedding is a hashed bag of words, so passages that share words with a
question score higher, which is enough to exercise retrieval, thresholds and filters but says nothing about how well
a real embedding model retrieves. Never quote a retrieval result obtained with them as an accuracy figure.
"""

import asyncio
import hashlib
import math
import re
from collections import defaultdict
from collections.abc import Callable, Sequence

from app.copilot.interfaces import (
    ChatReply,
    EmbeddingBatch,
    TokenUsage,
    VectorMatch,
    VectorRecord,
    estimate_tokens,
)

_WORD = re.compile(r"[a-z0-9]+")
MIN_WORD_LENGTH = 2
_STOPWORDS = frozenset(
    [
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "by",
        "for",
        "from",
        "has",
        "have",
        "in",
        "is",
        "it",
        "its",
        "of",
        "on",
        "or",
        "that",
        "the",
        "this",
        "to",
        "was",
        "were",
        "will",
        "with",
        "what",
        "which",
        "who",
        "when",
        "how",
        "much",
        "many",
        "do",
        "does",
        "did",
        "can",
        "should",
        "would",
    ]
)
_SOURCE_BLOCK = re.compile(r"<<<SOURCE (\d+) \|[^\n]*>>>\n(.*?)\n<<<END SOURCE \1>>>", re.DOTALL)


class HashEmbeddingModel:
    """A hashed bag of words, normalised to unit length. The same text always gives the same vector."""

    def __init__(self, dimension: int = 1024, model_id: str = "fake-hash-embedding") -> None:
        self.dimension = dimension
        self.model_id = model_id
        self.documents_embedded = 0
        self.queries_embedded = 0

    def _vector(self, text: str) -> list[float]:
        counts: dict[int, float] = defaultdict(float)
        for word in _WORD.findall(text.lower()):
            if len(word) < MIN_WORD_LENGTH or word in _STOPWORDS:
                continue
            digest = hashlib.sha256(word.encode()).digest()
            index = int.from_bytes(digest[:4], "big") % self.dimension
            counts[index] += 1.0 if digest[4] % 2 == 0 else -1.0
        norm = math.sqrt(sum(value * value for value in counts.values()))
        vector = [0.0] * self.dimension
        if norm:
            for index, value in counts.items():
                vector[index] = value / norm
        return vector

    async def embed_documents(self, texts: Sequence[str]) -> EmbeddingBatch:
        self.documents_embedded += len(texts)
        return EmbeddingBatch(
            vectors=[self._vector(text) for text in texts], input_tokens=sum(estimate_tokens(t) for t in texts)
        )

    async def embed_query(self, text: str) -> list[float]:
        self.queries_embedded += 1
        return self._vector(text)


Responder = Callable[[str, str], str]


def quoting_responder(system: str, user: str) -> str:
    """What a well-behaved model would do: answer from the first source block and cite it, or say it does not know."""
    blocks = _SOURCE_BLOCK.findall(user)
    if not blocks:
        return "I could not find this in the documents."
    number, text = blocks[0]
    return f"According to the documents: {' '.join(text.split())[:300]} [{number}]"


class FakeChatModel:
    """Replies through a ``responder`` function and records every call, so a test can see exactly what the model was
    sent. ``failures`` are raised one per call before replies start, to exercise retries."""

    def __init__(
        self,
        responder: Responder = quoting_responder,
        *,
        failures: Sequence[Exception] = (),
        delay_seconds: float = 0.0,
        model_id: str = "fake-chat",
    ) -> None:
        self.model_id = model_id
        self._responder = responder
        self._failures = list(failures)
        self._delay = delay_seconds
        self.calls: list[tuple[str, str]] = []

    async def complete(self, system: str, user: str, *, max_output_tokens: int) -> ChatReply:
        self.calls.append((system, user))
        if self._delay:
            await asyncio.sleep(self._delay)
        if self._failures:
            raise self._failures.pop(0)
        text = self._responder(system, user)
        return ChatReply(
            text=text,
            usage=TokenUsage(
                input_tokens=estimate_tokens(system + user), output_tokens=min(estimate_tokens(text), max_output_tokens)
            ),
            model_id=self.model_id,
        )


class InMemoryVectorStore:
    """Cosine search over vectors held in a dict, with the same namespace and access filter as the real store."""

    def __init__(self) -> None:
        self._namespaces: dict[str, dict[str, VectorRecord]] = defaultdict(dict)

    async def upsert(self, namespace: str, records: Sequence[VectorRecord]) -> None:
        for record in records:
            self._namespaces[namespace][record.id] = record

    async def query(
        self, namespace: str, vector: Sequence[float], top_k: int, access_values: Sequence[str]
    ) -> list[VectorMatch]:
        allowed = set(access_values)
        scored = [
            VectorMatch(
                id=record.id,
                score=sum(a * b for a, b in zip(vector, record.vector, strict=True)),
                text=record.text,
                metadata=dict(record.metadata),
            )
            for record in self._namespaces[namespace].values()
            if record.metadata.get("access") in allowed
        ]
        scored.sort(key=lambda match: (-match.score, match.id))
        return scored[:top_k]

    async def delete(self, namespace: str, ids: Sequence[str]) -> None:
        for vector_id in ids:
            self._namespaces[namespace].pop(vector_id, None)

    def ids(self, namespace: str) -> set[str]:
        """Test helper: the ids currently stored in a namespace."""
        return set(self._namespaces[namespace])
