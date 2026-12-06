"""Dependencies the Copilot routes share: the settings, the on/off switch and a session factory for background work.

Each is a function a test can replace in ``app.dependency_overrides``, so a test can enable the Copilot, hand it fakes
and point background indexing at the test database without touching global state."""

from typing import Annotated

from fastapi import Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.copilot.interfaces import ProviderError, TransientProviderError
from app.core.config import Settings, get_settings
from app.db.session import AsyncSessionLocal


def get_copilot_settings() -> Settings:
    return get_settings()


CopilotSettings = Annotated[Settings, Depends(get_copilot_settings)]


async def require_copilot_enabled(settings: CopilotSettings) -> None:
    """With the Copilot off its routes answer 404, as if they did not exist."""
    if not settings.copilot_enabled:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not Found")


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    """For work that outlives the request (indexing a document), which needs a session of its own."""
    return AsyncSessionLocal


SessionFactory = Annotated[async_sessionmaker[AsyncSession], Depends(get_session_factory)]


def provider_error_to_http(error: ProviderError) -> HTTPException:
    """What the client is told when a provider call fails. The provider's own message stays in the server log."""
    if isinstance(error, TransientProviderError):
        return HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The AI service is busy or unreachable right now. Try again in a moment.",
        )
    return HTTPException(
        status_code=status.HTTP_502_BAD_GATEWAY,
        detail="The AI service refused the request. Ask an administrator to check the Copilot settings.",
    )
