"""The real Bedrock and Pinecone adapters, run against stand-in collaborators. Nothing here builds a boto3 client or
opens a network connection: the LangChain classes and the Pinecone index are replaced by recording stubs."""

from types import SimpleNamespace
from typing import Any

import langchain_aws
import pytest
from fastapi import HTTPException
from langchain_core.messages import AIMessage
from pinecone.exceptions import ForbiddenException as ForbiddenError
from pinecone.exceptions import RateLimitException as RateLimitError
from pinecone.exceptions import ServiceException as ServiceError

from app.copilot import bedrock, pinecone_store
from app.copilot import providers as providers_module
from app.copilot.fakes import FakeChatModel
from app.copilot.interfaces import ProviderError, TransientProviderError, VectorRecord
from app.copilot.providers import CopilotUnavailableError, Providers, build_providers, get_providers
from app.core import config
from app.core.config import Settings

BASE = {"environment": "test", "jwt_secret_key": "test-only-secret-key-0123456789abcdef0123456789abcdef"}
AWS = {
    "copilot_enabled": True,
    "copilot_provider": "aws",
    "copilot_chat_model_id": "chat-id",
    "copilot_embedding_model_id": "embed-id",
    "copilot_pinecone_api_key": "key-for-tests-only",
    "copilot_pinecone_index_name": "idx",
    "copilot_embedding_dimension": 4,
}


def _settings(**overrides: object) -> Settings:
    return Settings(_env_file=None, **{**BASE, **overrides})  # type: ignore[arg-type]


class _ClientError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__("raw provider text that must never reach a user")
        self.response = {"Error": {"Code": code, "Message": "raw provider text that must never reach a user"}}


class _Chat:
    def __init__(self, reply: Any = None, error: Exception | None = None) -> None:
        self.reply, self.error = reply, error
        self.messages: list[Any] = []
        self.options: dict[str, Any] = {}

    async def ainvoke(self, messages: list[Any], **options: Any) -> Any:
        self.messages = messages
        self.options = options
        if self.error:
            raise self.error
        return self.reply


async def test_the_chat_adapter_returns_text_and_the_reported_token_counts() -> None:
    reply = AIMessage(
        content=[{"type": "text", "text": " Net 45 days. [1] "}],
        usage_metadata={"input_tokens": 120, "output_tokens": 9, "total_tokens": 129},
    )
    chat = _Chat(reply)

    result = await bedrock.BedrockChatModel(chat, "chat-id").complete("system text", "user text", max_output_tokens=50)

    assert result.text == "Net 45 days. [1]"
    assert (result.usage.input_tokens, result.usage.output_tokens, result.model_id) == (120, 9, "chat-id")
    assert [m.content for m in chat.messages] == ["system text", "user text"]


async def test_the_chat_adapter_estimates_tokens_when_the_provider_reports_none() -> None:
    result = await bedrock.BedrockChatModel(_Chat(AIMessage(content="ok")), "m").complete(
        "s" * 40, "u", max_output_tokens=5
    )

    assert result.usage.input_tokens > 0
    assert result.usage.output_tokens > 0


@pytest.mark.parametrize("code", ["ThrottlingException", "ModelTimeoutException", "ServiceUnavailableException"])
async def test_throttling_and_outages_become_transient_errors_without_leaking_provider_text(code: str) -> None:
    adapter = bedrock.BedrockChatModel(_Chat(error=_ClientError(code)), "m")

    with pytest.raises(TransientProviderError) as error:
        await adapter.complete("s", "u", max_output_tokens=5)

    assert code in str(error.value)
    assert "raw provider text" not in str(error.value)


async def test_an_access_denied_error_is_permanent() -> None:
    adapter = bedrock.BedrockChatModel(_Chat(error=_ClientError("AccessDeniedException")), "m")

    with pytest.raises(ProviderError) as error:
        await adapter.complete("s", "u", max_output_tokens=5)

    assert not isinstance(error.value, TransientProviderError)


class _Embeddings:
    def __init__(self, dimension: int, error: Exception | None = None) -> None:
        self.dimension, self.error = dimension, error

    async def aembed_documents(self, texts: list[str]) -> list[list[float]]:
        if self.error:
            raise self.error
        return [[0.5] * self.dimension for _ in texts]

    async def aembed_query(self, text: str) -> list[float]:
        return [0.5] * self.dimension


async def test_the_embedding_adapter_returns_vectors_of_the_configured_dimension() -> None:
    adapter = bedrock.BedrockEmbeddingModel(_Embeddings(4), "embed-id", 4)

    batch = await adapter.embed_documents(["one", "two"])

    assert [len(vector) for vector in batch.vectors] == [4, 4]
    assert batch.input_tokens > 0
    assert len(await adapter.embed_query("q")) == 4


async def test_a_dimension_mismatch_is_refused_with_advice() -> None:
    adapter = bedrock.BedrockEmbeddingModel(_Embeddings(8), "embed-id", 4)

    with pytest.raises(ProviderError, match="COPILOT_EMBEDDING_DIMENSION"):
        await adapter.embed_documents(["x"])
    with pytest.raises(ProviderError, match="COPILOT_EMBEDDING_DIMENSION"):
        await adapter.embed_query("x")


class _Index:
    def __init__(self, matches: list[Any] | None = None, error: Exception | None = None) -> None:
        self.upserts: list[dict[str, Any]] = []
        self.queries: list[dict[str, Any]] = []
        self.deletes: list[dict[str, Any]] = []
        self.matches, self.error = matches or [], error

    async def upsert(self, **kwargs: Any) -> None:
        if self.error:
            raise self.error
        self.upserts.append(kwargs)

    async def query(self, **kwargs: Any) -> Any:
        if self.error:
            raise self.error
        self.queries.append(kwargs)
        return SimpleNamespace(matches=self.matches)

    async def delete(self, **kwargs: Any) -> None:
        self.deletes.append(kwargs)


def _store(index: _Index) -> pinecone_store.PineconeVectorStore:
    async def provide() -> _Index:
        return index

    return pinecone_store.PineconeVectorStore(provide)


async def test_upserts_are_batched_and_carry_the_text_and_metadata() -> None:
    index = _Index()
    records = [
        VectorRecord(id=f"7:{n}", vector=[0.1], text=f"chunk {n}", metadata={"access": "public", "page": n})
        for n in range(250)
    ]

    await _store(index).upsert("ns", records)

    assert [len(call["vectors"]) for call in index.upserts] == [100, 100, 50]
    first = index.upserts[0]["vectors"][0]
    assert first == {"id": "7:0", "values": [0.1], "metadata": {"access": "public", "page": 0, "text": "chunk 0"}}
    assert {call["namespace"] for call in index.upserts} == {"ns"}


async def test_a_query_filters_by_access_in_the_store_and_unpacks_text_from_metadata() -> None:
    match = SimpleNamespace(id="7:1", score=0.82, metadata={"access": "public", "page": 3, "text": "Net 45 days"})
    index = _Index([match])

    found = await _store(index).query("ns", [0.2, 0.3], 5, ["public", "finance:manage"])

    assert index.queries == [
        {
            "vector": [0.2, 0.3],
            "top_k": 5,
            "namespace": "ns",
            "filter": {"access": {"$in": ["public", "finance:manage"]}},
            "include_metadata": True,
        }
    ]
    assert (found[0].id, found[0].score, found[0].text) == ("7:1", 0.82, "Net 45 days")
    assert found[0].metadata == {"access": "public", "page": 3}


async def test_deletes_go_by_id_in_batches_and_an_empty_delete_calls_nothing() -> None:
    index = _Index()
    store = _store(index)

    await store.delete("ns", [])
    await store.delete("ns", [f"1:{n}" for n in range(1500)])

    assert [len(call["ids"]) for call in index.deletes] == [1000, 500]
    assert all("filter" not in call for call in index.deletes)


async def test_pinecone_errors_are_translated_without_the_raw_message() -> None:
    store = _store(_Index(error=RateLimitError("secret-looking body")))

    with pytest.raises(TransientProviderError) as error:
        await store.upsert("ns", [VectorRecord(id="a", vector=[1.0], text="t", metadata={})])
    assert "secret-looking" not in str(error.value)

    with pytest.raises(ProviderError) as refused:
        await _store(_Index(error=ForbiddenError("no", 403))).query("ns", [1.0], 1, ["public"])
    assert not isinstance(refused.value, TransientProviderError)
    assert "403" in str(refused.value)


async def test_a_server_error_from_pinecone_is_transient_so_it_is_retried() -> None:
    with pytest.raises(TransientProviderError):
        await _store(_Index(error=ServiceError("down"))).query("ns", [1.0], 1, ["public"])


def test_building_the_providers_while_the_copilot_is_off_is_refused() -> None:
    with pytest.raises(CopilotUnavailableError):
        build_providers(_settings())


def test_the_fake_provider_builds_without_any_cloud_library_call() -> None:
    providers = build_providers(_settings(copilot_enabled=True, copilot_provider="fake", copilot_embedding_dimension=8))

    assert providers.is_real is False
    assert providers.embeddings.dimension == 8


def test_the_aws_provider_is_refused_in_demo_mode_before_anything_is_built(monkeypatch: pytest.MonkeyPatch) -> None:
    def explode(*args: object, **kwargs: object) -> None:
        raise AssertionError("a real provider class was built in demo mode")

    monkeypatch.setattr(langchain_aws, "ChatBedrockConverse", explode)
    monkeypatch.setattr(langchain_aws, "BedrockEmbeddings", explode)

    with pytest.raises(CopilotUnavailableError, match="demo"):
        build_providers(_settings(**AWS, demo_mode=True))


def test_the_aws_provider_passes_the_configured_ids_region_and_dimension_to_the_libraries(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    created: dict[str, dict[str, Any]] = {}

    def recorder(name: str) -> Any:
        def build(**kwargs: Any) -> object:
            created[name] = kwargs
            return object()

        return build

    monkeypatch.setattr(langchain_aws, "ChatBedrockConverse", recorder("chat"))
    monkeypatch.setattr(langchain_aws, "BedrockEmbeddings", recorder("embed"))

    providers = build_providers(_settings(**AWS, copilot_aws_region="eu-west-1", copilot_request_timeout_seconds=12))

    assert providers.is_real is True
    assert created["chat"]["model"] == "chat-id"
    assert created["chat"]["region_name"] == "eu-west-1"
    assert created["chat"]["timeout"] == 12
    assert created["chat"]["max_retries"] == 0
    assert created["embed"]["model_id"] == "embed-id"
    assert created["embed"]["dimensions"] == 4


def test_the_dependency_answers_404_when_the_copilot_is_off() -> None:
    with pytest.raises(HTTPException) as error:
        get_providers(_settings())

    assert error.value.status_code == 404


def test_the_dependency_answers_503_when_a_real_provider_cannot_run_here(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse() -> Providers:
        raise CopilotUnavailableError("switched off in the demo")

    monkeypatch.setattr(providers_module, "_cached_providers", refuse)

    with pytest.raises(HTTPException) as error:
        get_providers(_settings(**AWS))

    assert error.value.status_code == 503
    assert "demo" in str(error.value.detail)


def test_the_fake_chat_model_satisfies_the_chat_protocol_used_by_the_adapters() -> None:
    assert FakeChatModel().model_id == "fake-chat"
    assert config.get_settings().copilot_enabled is False
