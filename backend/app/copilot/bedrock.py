"""AWS Bedrock chat and embedding models through ``langchain-aws``.

Imported only when ``COPILOT_PROVIDER=aws`` is in use, so the application does not load it otherwise. The classes
here take the LangChain model they wrap as an argument; only the ``build_*`` functions create a real one, and creating
one makes langchain-aws build a boto3 client from the standard AWS credential chain. No test calls the ``build_*``
functions with the real classes.
"""

from collections.abc import Sequence
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from app.copilot.interfaces import (
    ChatReply,
    EmbeddingBatch,
    ProviderError,
    TokenUsage,
    TransientProviderError,
    estimate_tokens,
)
from app.core.config import Settings

# Error codes Bedrock uses for "try again shortly".
TRANSIENT_ERROR_CODES = frozenset(
    {
        "ThrottlingException",
        "TooManyRequestsException",
        "ModelTimeoutException",
        "ModelNotReadyException",
        "ServiceUnavailableException",
        "InternalServerException",
    }
)


def translate_error(error: Exception) -> ProviderError:
    """A provider error with a message that is safe to show: the error code, never the request or the response."""
    code = ""
    response = getattr(error, "response", None)
    if isinstance(response, dict):
        code = str(response.get("Error", {}).get("Code", ""))
    name = type(error).__name__
    if code in TRANSIENT_ERROR_CODES or name in {"ReadTimeoutError", "ConnectTimeoutError", "EndpointConnectionError"}:
        return TransientProviderError(f"Bedrock is busy or unreachable ({code or name})")
    return ProviderError(f"Bedrock refused the request ({code or name})")


def _text_of(content: Any) -> str:
    """The text of a model reply: a string, or a list of content blocks as the Converse API returns."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = [block if isinstance(block, str) else str(block.get("text", "")) for block in content]
        return "".join(parts)
    return str(content)


class BedrockChatModel:
    def __init__(self, model: Any, model_id: str) -> None:
        self._model = model
        self.model_id = model_id

    async def complete(self, system: str, user: str, *, max_output_tokens: int) -> ChatReply:
        try:
            message = await self._model.ainvoke(
                [SystemMessage(content=system), HumanMessage(content=user)], max_tokens=max_output_tokens
            )
        except Exception as error:
            raise translate_error(error) from error
        text = _text_of(message.content).strip()
        usage = getattr(message, "usage_metadata", None) or {}
        return ChatReply(
            text=text,
            usage=TokenUsage(
                input_tokens=int(usage.get("input_tokens", estimate_tokens(system + user))),
                output_tokens=int(usage.get("output_tokens", estimate_tokens(text))),
            ),
            model_id=self.model_id,
        )


class BedrockEmbeddingModel:
    def __init__(self, embeddings: Any, model_id: str, dimension: int) -> None:
        self._embeddings = embeddings
        self.model_id = model_id
        self.dimension = dimension

    def _checked(self, vector: Sequence[float]) -> list[float]:
        if len(vector) != self.dimension:
            raise ProviderError(
                f"The embedding model returned {len(vector)} values but COPILOT_EMBEDDING_DIMENSION is "
                f"{self.dimension}; set it to the model's dimension and create the index with the same one"
            )
        return [float(value) for value in vector]

    async def embed_documents(self, texts: Sequence[str]) -> EmbeddingBatch:
        try:
            vectors = await self._embeddings.aembed_documents(list(texts))
        except Exception as error:
            raise translate_error(error) from error
        return EmbeddingBatch(
            vectors=[self._checked(vector) for vector in vectors],
            input_tokens=sum(estimate_tokens(text) for text in texts),
        )

    async def embed_query(self, text: str) -> list[float]:
        try:
            vector = await self._embeddings.aembed_query(text)
        except Exception as error:
            raise translate_error(error) from error
        return self._checked(vector)


def build_chat_model(settings: Settings, client: Any = None) -> BedrockChatModel:
    """The chat model. ``client`` is a boto3 ``bedrock-runtime`` client; left out, langchain-aws makes one from the
    standard credential chain. A test passes a stub, so the real LangChain class runs without any AWS access."""
    from langchain_aws import ChatBedrockConverse  # noqa: PLC0415 - loaded only when this provider is selected

    model_id = settings.copilot_chat_model_id or ""
    model = ChatBedrockConverse(
        model=model_id,  # type: ignore[call-arg]  # the field is aliased to "model"
        region_name=settings.copilot_aws_region,
        max_tokens=settings.copilot_max_output_tokens,
        temperature=0,
        timeout=settings.copilot_request_timeout_seconds,
        max_retries=0,
        client=client,
    )
    return BedrockChatModel(model, model_id)


def build_embedding_model(settings: Settings, client: Any = None) -> BedrockEmbeddingModel:
    """The embedding model; ``client`` as for ``build_chat_model``."""
    from langchain_aws import BedrockEmbeddings  # noqa: PLC0415 - loaded only when this provider is selected

    model_id = settings.copilot_embedding_model_id or ""
    embeddings = BedrockEmbeddings(
        model_id=model_id,
        region_name=settings.copilot_aws_region,
        dimensions=settings.copilot_embedding_dimension,
        normalize=True,
        client=client,
    )
    return BedrockEmbeddingModel(embeddings, model_id, settings.copilot_embedding_dimension)
