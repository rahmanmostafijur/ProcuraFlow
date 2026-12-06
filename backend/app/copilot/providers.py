"""Which providers the Copilot uses, built once from the settings.

The real ones (Bedrock, Pinecone) are imported only when selected. While ``DEMO_MODE`` is on, building them is
refused outright, so no visitor of a public demo can cause a call that costs money. Routes get the providers through
``get_providers``; a test replaces that dependency with fakes.
"""

from dataclasses import dataclass
from functools import lru_cache
from typing import Annotated

from fastapi import Depends, HTTPException, status

from app.copilot.deps import CopilotSettings
from app.copilot.fakes import FakeChatModel, HashEmbeddingModel, InMemoryVectorStore
from app.copilot.interfaces import ChatModel, EmbeddingModel, VectorStore
from app.copilot.resilience import ResilientChatModel, ResilientEmbeddingModel, ResilientVectorStore
from app.core.config import Settings, get_settings


class CopilotUnavailableError(Exception):
    """The Copilot cannot run in this deployment (switched off, or a real provider in demo mode)."""


@dataclass(frozen=True)
class Providers:
    chat: ChatModel
    embeddings: EmbeddingModel
    vectors: VectorStore
    # True for Bedrock and Pinecone. The usage log and the smoke script care; the fakes cost nothing.
    is_real: bool


def build_providers(settings: Settings) -> Providers:
    if not settings.copilot_enabled:
        raise CopilotUnavailableError("The Copilot is not enabled")
    timeout, retries = float(settings.copilot_request_timeout_seconds), settings.copilot_max_retries

    if settings.copilot_provider == "fake":
        return Providers(
            chat=ResilientChatModel(FakeChatModel(), timeout_seconds=timeout, max_retries=retries),
            embeddings=ResilientEmbeddingModel(
                HashEmbeddingModel(settings.copilot_embedding_dimension), timeout_seconds=timeout, max_retries=retries
            ),
            vectors=ResilientVectorStore(InMemoryVectorStore(), timeout_seconds=timeout, max_retries=retries),
            is_real=False,
        )

    if settings.demo_mode:
        raise CopilotUnavailableError("The Copilot calls paid cloud services and is switched off in the demo")
    from app.copilot import bedrock, pinecone_store  # noqa: PLC0415 - loaded only when this provider is selected

    return Providers(
        chat=ResilientChatModel(bedrock.build_chat_model(settings), timeout_seconds=timeout, max_retries=retries),
        embeddings=ResilientEmbeddingModel(
            bedrock.build_embedding_model(settings), timeout_seconds=timeout, max_retries=retries
        ),
        vectors=ResilientVectorStore(
            pinecone_store.build_vector_store(settings), timeout_seconds=timeout, max_retries=retries
        ),
        is_real=True,
    )


@lru_cache
def _cached_providers() -> Providers:
    return build_providers(get_settings())


def get_providers(settings: CopilotSettings) -> Providers:
    """FastAPI dependency. 404 when the Copilot is off (the routes do not exist as far as a client can tell), 503
    when it is on but cannot run here."""
    if not settings.copilot_enabled:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not Found")
    try:
        return _cached_providers()
    except CopilotUnavailableError as error:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(error)) from error


CopilotProviders = Annotated[Providers, Depends(get_providers)]
