"""Tests for the Copilot fakes, the retry wrapper and the namespace function. All offline."""

import asyncio
import math

import pytest

from app.copilot.fakes import FakeChatModel, HashEmbeddingModel, InMemoryVectorStore, quoting_responder
from app.copilot.interfaces import PUBLIC_ACCESS, ProviderError, TransientProviderError, VectorRecord
from app.copilot.namespace import vector_namespace
from app.copilot.resilience import ResilientChatModel, ResilientVectorStore, call_with_retries
from app.core.config import Settings

NS = "ns-test"


async def _no_sleep(_: float) -> None:
    return None


async def test_the_fake_embedding_is_deterministic_normalised_and_of_the_asked_dimension() -> None:
    model = HashEmbeddingModel(dimension=64)

    first = await model.embed_query("payment terms are net 45 days")
    second = await model.embed_query("payment terms are net 45 days")

    assert first == second
    assert len(first) == 64
    assert math.isclose(math.sqrt(sum(v * v for v in first)), 1.0)


async def test_passages_sharing_words_with_the_question_score_higher_than_unrelated_ones() -> None:
    model = HashEmbeddingModel()
    store = InMemoryVectorStore()
    texts = {"a": "Payment terms are net 45 days from invoice date", "b": "The warehouse is closed on public holidays"}
    batch = await model.embed_documents(list(texts.values()))
    await store.upsert(
        NS,
        [
            VectorRecord(id=key, vector=vec, text=text, metadata={"access": PUBLIC_ACCESS})
            for (key, text), vec in zip(texts.items(), batch.vectors, strict=True)
        ],
    )

    matches = await store.query(NS, await model.embed_query("what are the payment terms"), 2, [PUBLIC_ACCESS])

    assert [m.id for m in matches] == ["a", "b"]
    assert matches[0].score > 0.3 > matches[1].score


async def test_the_store_only_returns_vectors_whose_access_value_is_allowed() -> None:
    model = HashEmbeddingModel()
    store = InMemoryVectorStore()
    vec = (await model.embed_documents(["secret price list"])).vectors[0]
    await store.upsert(
        NS, [VectorRecord(id="s", vector=vec, text="secret price list", metadata={"access": "finance:manage"})]
    )
    query = await model.embed_query("price list")

    assert await store.query(NS, query, 5, [PUBLIC_ACCESS]) == []
    assert [m.id for m in await store.query(NS, query, 5, [PUBLIC_ACCESS, "finance:manage"])] == ["s"]


async def test_namespaces_are_isolated_and_delete_removes_only_the_named_ids() -> None:
    store = InMemoryVectorStore()
    record = VectorRecord(id="1:0", vector=[1.0, 0.0], text="t", metadata={"access": PUBLIC_ACCESS})
    await store.upsert(
        "one", [record, VectorRecord(id="1:1", vector=[0.0, 1.0], text="u", metadata={"access": PUBLIC_ACCESS})]
    )
    await store.upsert("two", [record])

    await store.delete("one", ["1:0", "missing"])

    assert store.ids("one") == {"1:1"}
    assert store.ids("two") == {"1:0"}


async def test_upserting_the_same_id_replaces_the_vector() -> None:
    store = InMemoryVectorStore()
    await store.upsert(NS, [VectorRecord(id="x", vector=[1.0], text="old", metadata={"access": PUBLIC_ACCESS})])
    await store.upsert(NS, [VectorRecord(id="x", vector=[1.0], text="new", metadata={"access": PUBLIC_ACCESS})])

    assert [m.text for m in await store.query(NS, [1.0], 5, [PUBLIC_ACCESS])] == ["new"]


async def test_the_fake_chat_model_records_calls_and_the_default_responder_cites_the_first_source() -> None:
    chat = FakeChatModel()
    user = "<<<SOURCE 1 | Contract | page 2>>>\nNet 45 days.\n<<<END SOURCE 1>>>\nQuestion: terms?"

    reply = await chat.complete("be careful", user, max_output_tokens=100)

    assert reply.text.endswith("[1]")
    assert "Net 45 days." in reply.text
    assert chat.calls == [("be careful", user)]
    assert reply.usage.input_tokens > 0


def test_the_default_responder_says_it_cannot_find_an_answer_without_sources() -> None:
    assert "could not find" in quoting_responder("s", "Question: anything?")


async def test_a_call_that_fails_transiently_is_retried_and_then_succeeds() -> None:
    chat = FakeChatModel(failures=[TransientProviderError("throttled"), TransientProviderError("throttled")])
    sleeps: list[float] = []

    async def record_sleep(seconds: float) -> None:
        sleeps.append(seconds)

    resilient = ResilientChatModel(chat, timeout_seconds=5, max_retries=2, sleep=record_sleep)
    reply = await resilient.complete("s", "u", max_output_tokens=50)

    assert reply.text
    assert len(chat.calls) == 3
    assert sleeps == [0.5, 1.0]


async def test_retries_stop_after_the_bound_and_the_error_is_raised() -> None:
    chat = FakeChatModel(failures=[TransientProviderError("down")] * 5)
    resilient = ResilientChatModel(chat, timeout_seconds=5, max_retries=1, sleep=_no_sleep)

    with pytest.raises(TransientProviderError):
        await resilient.complete("s", "u", max_output_tokens=50)

    assert len(chat.calls) == 2


async def test_a_permanent_failure_is_not_retried() -> None:
    chat = FakeChatModel(failures=[ProviderError("access denied")])
    resilient = ResilientChatModel(chat, timeout_seconds=5, max_retries=3, sleep=_no_sleep)

    with pytest.raises(ProviderError):
        await resilient.complete("s", "u", max_output_tokens=50)

    assert len(chat.calls) == 1


async def test_a_call_that_hangs_is_cut_off_by_the_timeout_and_reported_as_transient() -> None:
    chat = FakeChatModel(delay_seconds=1.0)
    resilient = ResilientChatModel(chat, timeout_seconds=0.05, max_retries=1, sleep=_no_sleep)

    with pytest.raises(TransientProviderError, match="did not answer"):
        await resilient.complete("s", "u", max_output_tokens=50)

    assert len(chat.calls) == 2


async def test_the_retry_helper_returns_the_value_of_the_first_success() -> None:
    attempts = 0

    async def flaky() -> str:
        nonlocal attempts
        attempts += 1
        if attempts < 2:
            raise TransientProviderError("again")
        return "done"

    assert await call_with_retries(flaky, timeout_seconds=1, max_retries=3, sleep=_no_sleep) == "done"
    assert attempts == 2


async def test_the_resilient_store_passes_calls_through() -> None:
    inner = InMemoryVectorStore()
    store = ResilientVectorStore(inner, timeout_seconds=1, max_retries=0)

    await store.upsert(NS, [VectorRecord(id="a", vector=[1.0], text="t", metadata={"access": PUBLIC_ACCESS})])
    found = await store.query(NS, [1.0], 3, [PUBLIC_ACCESS])
    await store.delete(NS, ["a"])

    assert [m.id for m in found] == ["a"]
    assert inner.ids(NS) == set()


def test_the_namespace_comes_from_one_function_using_the_configured_prefix() -> None:
    settings = Settings(
        _env_file=None,
        environment="test",
        jwt_secret_key="test-only-secret-key-0123456789abcdef0123456789abcdef",
        copilot_namespace_prefix="acme",
    )

    assert vector_namespace(settings=settings) == "acme-default"
    assert vector_namespace("tenant-7", settings=settings) == "acme-tenant-7"


def test_event_loop_policy_check_is_not_needed_for_the_fakes() -> None:
    # The fakes use plain asyncio only, so they run on any event loop, including the Windows default.
    assert asyncio.iscoroutinefunction(HashEmbeddingModel().embed_query)
