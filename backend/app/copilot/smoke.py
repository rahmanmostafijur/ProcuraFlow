"""A short check that the real services answer the way the Copilot expects, for a person to run once after setup.

It writes two invented sentences as vectors to a throwaway namespace, finds the public one again (the private one must
stay hidden), asks the chat model one short question, and deletes what it wrote, also when a step fails. It reads no
database and no document of the company. The calls cost a few cents at most; ``estimate_smoke`` says how many tokens,
and the command asks for a typed confirmation before any client is built.
"""

import asyncio
import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from decimal import Decimal

from app.copilot.interfaces import PUBLIC_ACCESS, ProviderError, TokenUsage, VectorRecord, estimate_tokens
from app.copilot.namespace import vector_namespace
from app.copilot.providers import Providers
from app.core.config import Settings
from app.services.copilot_usage_service import estimate_cost

PRIVATE_ACCESS = "finance:manage"
PUBLIC_TEXT = "The smoke test contract says payment is due net 30 days after the invoice date."
PRIVATE_TEXT = "The smoke test salary memo says the finance team receives a yearly bonus of two percent."
QUESTION = "When is payment due under the smoke test contract?"
CHAT_SYSTEM = "Answer in one short sentence."
CHAT_USER = "Reply with the single word: ready."
SMOKE_MAX_OUTPUT_TOKENS = 40
QUERY_ATTEMPTS = 8
QUERY_DELAY_SECONDS = 2.0
DETAIL_LIMIT = 200

Wait = Callable[[float], Awaitable[None]]


@dataclass(frozen=True)
class SmokeEstimate:
    embedding_tokens: int
    chat_input_tokens: int
    chat_output_tokens_at_most: int
    cost_usd: Decimal | None


@dataclass(frozen=True)
class SmokeStep:
    name: str
    passed: bool
    detail: str
    elapsed_ms: int


def estimate_smoke(settings: Settings) -> SmokeEstimate:
    embedding = estimate_tokens(PUBLIC_TEXT) + estimate_tokens(PRIVATE_TEXT) + estimate_tokens(QUESTION)
    chat_input = estimate_tokens(CHAT_SYSTEM) + estimate_tokens(CHAT_USER)
    cost = estimate_cost(
        settings,
        chat=TokenUsage(input_tokens=chat_input, output_tokens=SMOKE_MAX_OUTPUT_TOKENS),
        embedding_tokens=embedding,
    )
    return SmokeEstimate(embedding, chat_input, SMOKE_MAX_OUTPUT_TOKENS, cost)


def _failure(name: str, started: float, detail: str) -> SmokeStep:
    return SmokeStep(name, False, detail[:DETAIL_LIMIT], int((time.perf_counter() - started) * 1000))


def _success(name: str, started: float, detail: str) -> SmokeStep:
    return SmokeStep(name, True, detail, int((time.perf_counter() - started) * 1000))


async def _embed_and_store(
    providers: Providers, settings: Settings, namespace: str, ids: tuple[str, str]
) -> list[SmokeStep]:
    steps: list[SmokeStep] = []
    started = time.perf_counter()
    batch = await providers.embeddings.embed_documents([PUBLIC_TEXT, PRIVATE_TEXT])
    sizes = {len(vector) for vector in batch.vectors}
    if len(batch.vectors) != len(ids) or sizes != {settings.copilot_embedding_dimension}:
        found = ", ".join(str(size) for size in sorted(sizes)) or "none"
        return [
            _failure(
                "embed two sentences",
                started,
                f"expected vectors of {settings.copilot_embedding_dimension} numbers (COPILOT_EMBEDDING_DIMENSION) "
                f"but the model returned {found}; the Pinecone index must be created with the same dimension",
            )
        ]
    steps.append(_success("embed two sentences", started, f"{settings.copilot_embedding_dimension} dimensions"))

    started = time.perf_counter()
    records = [
        VectorRecord(ids[0], batch.vectors[0], PUBLIC_TEXT, {"document_id": 0, "page": 1, "access": PUBLIC_ACCESS}),
        VectorRecord(ids[1], batch.vectors[1], PRIVATE_TEXT, {"document_id": 0, "page": 2, "access": PRIVATE_ACCESS}),
    ]
    await providers.vectors.upsert(namespace, records)
    steps.append(_success("write two vectors", started, "to a throwaway namespace"))
    return steps


async def _find_again(
    providers: Providers, settings: Settings, namespace: str, ids: tuple[str, str], wait: Wait
) -> SmokeStep:
    started = time.perf_counter()
    vector = await providers.embeddings.embed_query(QUESTION)
    for attempt in range(QUERY_ATTEMPTS):
        matches = await providers.vectors.query(namespace, vector, settings.copilot_top_k, [PUBLIC_ACCESS])
        found = {match.id for match in matches}
        if ids[1] in found:
            return _failure("find the public sentence", started, "a vector the query was not allowed to see came back")
        if ids[0] in found:
            return _success(
                "find the public sentence", started, f"found after {attempt + 1} attempt(s); private hidden"
            )
        await wait(QUERY_DELAY_SECONDS)
    return _failure(
        "find the public sentence",
        started,
        f"not found after {QUERY_ATTEMPTS} attempts (the index may be slow, or its dimension or metric is wrong)",
    )


async def _chat(providers: Providers) -> SmokeStep:
    started = time.perf_counter()
    reply = await providers.chat.complete(CHAT_SYSTEM, CHAT_USER, max_output_tokens=SMOKE_MAX_OUTPUT_TOKENS)
    if not reply.text.strip():
        return _failure("ask the chat model", started, "the model returned no text")
    return _success("ask the chat model", started, f"{reply.usage.input_tokens + reply.usage.output_tokens} tokens")


async def _cleanup(providers: Providers, namespace: str, ids: tuple[str, str]) -> SmokeStep:
    started = time.perf_counter()
    try:
        await providers.vectors.delete(namespace, list(ids))
    except ProviderError as error:
        return _failure("delete the vectors", started, f"{type(error).__name__}: delete them by hand in {namespace}")
    return _success("delete the vectors", started, "throwaway namespace emptied")


async def run_smoke(providers: Providers, settings: Settings, *, wait: Wait = asyncio.sleep) -> list[SmokeStep]:
    """Run the steps in order, stop at the first failure, and always delete what was written."""
    namespace = vector_namespace(f"smoke-{uuid.uuid4().hex[:8]}", settings=settings)
    ids = ("smoke:public", "smoke:private")
    steps: list[SmokeStep] = []
    started = time.perf_counter()
    try:
        steps += await _embed_and_store(providers, settings, namespace, ids)
        if all(step.passed for step in steps):
            steps.append(await _find_again(providers, settings, namespace, ids, wait))
        if all(step.passed for step in steps):
            steps.append(await _chat(providers))
    except ProviderError as error:
        steps.append(_failure("provider call", started, f"{type(error).__name__}: the service refused or failed"))
    finally:
        steps.append(await _cleanup(providers, namespace, ids))
    return steps
