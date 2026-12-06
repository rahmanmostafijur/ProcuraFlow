"""The real SDK classes the Copilot depends on, driven without any cloud access.

* Bedrock: the real ``ChatBedrockConverse`` and ``BedrockEmbeddings`` from langchain-aws run against a stub of the
  boto3 ``bedrock-runtime`` client, so message conversion, request parameters and error handling are the library's own.
* Pinecone: the real ``AsyncIndex`` of the Pinecone SDK talks over HTTP to a small server on 127.0.0.1 that imitates
  the data-plane endpoints, so the request bodies on the wire and the SDK's own exception classes are real.

Nothing here reaches AWS or Pinecone, and the stub client means no credential is read. What these tests cannot say is
whether the real services accept what is sent; that is the smoke check's job.
"""

import io
import json
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import pytest
from botocore.exceptions import ClientError  # type: ignore[import-untyped]

from app.copilot import bedrock, pinecone_store
from app.copilot.interfaces import ProviderError, TransientProviderError, VectorRecord
from app.copilot.resilience import ResilientVectorStore
from tests.conftest_copilot import copilot_settings

DIMENSION = 8
SECRET = "arn:aws:bedrock:us-east-1:123456789012:secret-resource"


def _settings(**overrides: object) -> Any:
    return copilot_settings(
        copilot_provider="aws",
        copilot_embedding_dimension=DIMENSION,
        copilot_chat_model_id="chat-model-id",
        copilot_embedding_model_id="embed-model-id",
        copilot_pinecone_api_key="test-api-key",
        copilot_pinecone_index_name="test-index",
        copilot_max_output_tokens=300,
        **overrides,
    )


@pytest.fixture(autouse=True)
def _no_aws_config(monkeypatch: pytest.MonkeyPatch) -> None:
    """Belt and braces: even if a client were built by mistake it must not read this machine's AWS files."""
    monkeypatch.setenv("AWS_CONFIG_FILE", "")
    monkeypatch.setenv("AWS_SHARED_CREDENTIALS_FILE", "")
    monkeypatch.setenv("AWS_EC2_METADATA_DISABLED", "true")


# --- Bedrock through langchain-aws ----------------------------------------------------------------------------------


class _BedrockClient:
    """A stand-in for ``boto3.client("bedrock-runtime")`` that records what the library sends."""

    meta = type("Meta", (), {"region_name": "us-east-1"})()

    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.error: Exception | None = None
        self.vector = [0.5] * DIMENSION

    def converse(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("converse", kwargs))
        if self.error:
            raise self.error
        return {
            "output": {"message": {"role": "assistant", "content": [{"text": "Net 45 days [1]."}]}},
            "stopReason": "end_turn",
            "usage": {"inputTokens": 12, "outputTokens": 5, "totalTokens": 17},
            "metrics": {"latencyMs": 3},
        }

    def invoke_model(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("invoke_model", kwargs))
        if self.error:
            raise self.error
        body = io.BytesIO(json.dumps({"embedding": self.vector, "inputTextTokenCount": 4}).encode())
        return {"body": body, "contentType": "application/json"}


def _client_error(code: str) -> ClientError:
    return ClientError({"Error": {"Code": code, "Message": SECRET}}, "Converse")


async def test_the_real_chat_class_sends_the_system_prompt_user_text_and_limits_and_reports_tokens() -> None:
    client = _BedrockClient()
    chat = bedrock.build_chat_model(_settings(), client=client)

    reply = await chat.complete("Answer only from the passages.", "What are the payment terms?", max_output_tokens=120)

    (name, sent) = client.calls[0]
    assert name == "converse"
    assert sent["modelId"] == "chat-model-id"
    assert sent["system"] == [{"text": "Answer only from the passages."}]
    assert sent["messages"] == [{"role": "user", "content": [{"text": "What are the payment terms?"}]}]
    assert sent["inferenceConfig"]["temperature"] == 0
    assert sent["inferenceConfig"]["maxTokens"] == 120, "the per-call limit must reach the model, not the default"
    assert (reply.text, reply.usage.input_tokens, reply.usage.output_tokens) == ("Net 45 days [1].", 12, 5)
    assert reply.model_id == "chat-model-id"


@pytest.mark.parametrize("code", ["ThrottlingException", "ModelTimeoutException", "ServiceUnavailableException"])
async def test_the_real_chat_class_turns_throttling_into_a_transient_error_without_the_providers_text(
    code: str,
) -> None:
    client = _BedrockClient()
    client.error = _client_error(code)
    chat = bedrock.build_chat_model(_settings(), client=client)

    with pytest.raises(TransientProviderError) as raised:
        await chat.complete("s", "u", max_output_tokens=100)

    assert code in str(raised.value)
    assert "arn:aws" not in str(raised.value)


async def test_the_real_chat_class_treats_access_denied_as_permanent() -> None:
    client = _BedrockClient()
    client.error = _client_error("AccessDeniedException")
    chat = bedrock.build_chat_model(_settings(), client=client)

    with pytest.raises(ProviderError) as raised:
        await chat.complete("s", "u", max_output_tokens=100)

    assert not isinstance(raised.value, TransientProviderError)
    assert "arn:aws" not in str(raised.value)


async def test_the_real_embedding_class_asks_for_the_configured_model_and_dimension() -> None:
    client = _BedrockClient()
    embeddings = bedrock.build_embedding_model(_settings(), client=client)

    query = await embeddings.embed_query("payment terms")
    batch = await embeddings.embed_documents(["one", "two"])

    assert len(query) == DIMENSION
    assert [len(vector) for vector in batch.vectors] == [DIMENSION, DIMENSION]
    name, sent = client.calls[0]
    assert (name, sent["modelId"]) == ("invoke_model", "embed-model-id")
    assert json.loads(sent["body"])["dimensions"] == DIMENSION
    assert len(client.calls) == 3, "one call for the query and one per text"


async def test_the_real_embedding_class_refuses_a_vector_of_the_wrong_size_with_advice() -> None:
    client = _BedrockClient()
    client.vector = [0.1] * (DIMENSION + 1)
    embeddings = bedrock.build_embedding_model(_settings(), client=client)

    with pytest.raises(ProviderError, match="COPILOT_EMBEDDING_DIMENSION"):
        await embeddings.embed_query("payment terms")


# --- Pinecone through its own SDK -----------------------------------------------------------------------------------


class _PineconeStub:
    """A loopback server imitating Pinecone's data plane. ``fail_with`` makes the next requests answer that status."""

    def __init__(self) -> None:
        self.requests: list[tuple[str, dict[str, str], dict[str, Any]]] = []
        self.fail_with: list[tuple[int, str]] = []
        stub = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                size = int(self.headers.get("content-length", 0))
                body = json.loads(self.rfile.read(size) or b"{}")
                stub.requests.append((self.path, {k.lower(): v for k, v in self.headers.items()}, body))
                if stub.fail_with:
                    status, text = stub.fail_with.pop(0)
                    self._send(status, {"message": text})
                    return
                if self.path == "/query":
                    metadata = {"text": "Net 45 days.", "document_id": 7, "page": 2, "access": "public"}
                    self._send(200, {"matches": [{"id": "7:1", "score": 0.91, "metadata": metadata}]})
                elif self.path == "/vectors/upsert":
                    self._send(200, {"upsertedCount": len(body["vectors"])})
                else:
                    self._send(200, {})

            def _send(self, status: int, payload: dict[str, Any]) -> None:
                data = json.dumps(payload).encode()
                self.send_response(status)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *args: object) -> None:
                return

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self._server.serve_forever, daemon=True).start()

    @property
    def host(self) -> str:
        return f"http://127.0.0.1:{self._server.server_port}"

    def paths(self) -> list[str]:
        return [path for path, _, _ in self.requests]

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()


@pytest.fixture
def pinecone_stub() -> Iterator[_PineconeStub]:
    stub = _PineconeStub()
    yield stub
    stub.close()


def _store(stub: _PineconeStub) -> pinecone_store.PineconeVectorStore:
    return pinecone_store.build_vector_store(_settings(copilot_pinecone_index_host=stub.host))


def _record(number: int) -> VectorRecord:
    return VectorRecord(
        id=f"7:{number}",
        vector=[0.1] * DIMENSION,
        text=f"clause {number}",
        metadata={"document_id": 7, "page": 1, "chunk": number, "access": "public"},
    )


async def test_the_real_pinecone_sdk_sends_batched_upserts_with_text_metadata_and_the_api_key(
    pinecone_stub: _PineconeStub,
) -> None:
    store = _store(pinecone_stub)

    await store.upsert("ns", [_record(n) for n in range(150)])

    assert pinecone_stub.paths() == ["/vectors/upsert", "/vectors/upsert"]
    _, headers, first = pinecone_stub.requests[0]
    assert headers["api-key"] == "test-api-key"
    assert first["namespace"] == "ns"
    assert [len(call[2]["vectors"]) for call in pinecone_stub.requests] == [100, 50]
    assert first["vectors"][0]["metadata"] == {
        "document_id": 7,
        "page": 1,
        "chunk": 0,
        "access": "public",
        "text": "clause 0",
    }


async def test_the_real_pinecone_sdk_query_carries_the_access_filter_and_unpacks_the_match(
    pinecone_stub: _PineconeStub,
) -> None:
    store = _store(pinecone_stub)

    matches = await store.query("ns", [0.1] * DIMENSION, 4, ["public", "po:approve"])

    _, _, body = pinecone_stub.requests[0]
    assert body["namespace"] == "ns"
    assert body["topK"] == 4
    assert body["filter"] == {"access": {"$in": ["public", "po:approve"]}}
    assert body["includeMetadata"] is True
    (match,) = matches
    assert (match.id, match.text) == ("7:1", "Net 45 days.")
    assert match.score == pytest.approx(0.91)
    assert match.metadata == {"document_id": 7, "page": 2, "access": "public"}


async def test_the_real_pinecone_sdk_deletes_by_id_in_the_namespace(pinecone_stub: _PineconeStub) -> None:
    store = _store(pinecone_stub)

    await store.delete("ns", ["7:0", "7:1"])

    path, _, body = pinecone_stub.requests[0]
    assert (path, body) == ("/vectors/delete", {"namespace": "ns", "ids": ["7:0", "7:1"]})


async def test_a_rejected_request_is_a_permanent_error_that_does_not_quote_the_response(
    pinecone_stub: _PineconeStub,
) -> None:
    store = _store(pinecone_stub)
    pinecone_stub.fail_with = [(400, f"bad vector {SECRET}")]

    with pytest.raises(ProviderError) as raised:
        await store.query("ns", [0.1] * DIMENSION, 4, ["public"])

    assert not isinstance(raised.value, TransientProviderError)
    assert "arn:aws" not in str(raised.value)
    assert "400" in str(raised.value)


async def test_throttling_and_server_errors_from_the_real_sdk_are_transient(pinecone_stub: _PineconeStub) -> None:
    store = _store(pinecone_stub)
    pinecone_stub.fail_with = [(429, "slow down")] * 10

    with pytest.raises(TransientProviderError, match="429"):
        await store.query("ns", [0.1] * DIMENSION, 4, ["public"])

    pinecone_stub.fail_with = [(503, "unavailable")] * 10
    with pytest.raises(TransientProviderError, match="503"):
        await store.delete("ns", ["7:0"])


async def test_the_retry_wrapper_recovers_from_a_brief_outage_of_the_real_sdk(pinecone_stub: _PineconeStub) -> None:
    store = ResilientVectorStore(_store(pinecone_stub), timeout_seconds=10, max_retries=3)
    pinecone_stub.fail_with = [(503, "unavailable")]

    matches = await store.query("ns", [0.1] * DIMENSION, 4, ["public"])

    assert len(matches) == 1
    assert pinecone_stub.paths().count("/query") >= 2, "the first answer was an error, so there must have been a retry"
