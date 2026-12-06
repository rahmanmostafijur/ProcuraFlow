"""Dependencies the Copilot routes share: the settings, the on/off switch and a session factory for background work.

Each is a function a test can replace in ``app.dependency_overrides``, so a test can enable the Copilot, hand it fakes
and point background indexing at the test database without touching global state."""

from typing import Annotated

from fastapi import Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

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
