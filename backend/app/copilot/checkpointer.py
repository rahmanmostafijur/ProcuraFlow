"""The PostgreSQL checkpointer that keeps an agent run's graph state between the recommendation and the decision.

It is opened the first time an agent route needs it, not at start-up, so an installation with the Copilot off never
opens a connection or creates a table. ``setup()`` creates LangGraph's own checkpoint tables (``checkpoints``,
``checkpoint_writes``, ``checkpoint_blobs`` and ``checkpoint_migrations``); they are not part of the Alembic history
because the library versions them itself. The pool is separate from the application's SQLAlchemy engine because the
checkpointer speaks psycopg 3, and it is closed when the application shuts down.
"""

import asyncio
import logging
import sys
from dataclasses import dataclass
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy.engine import make_url

from app.core.config import get_settings

logger = logging.getLogger(__name__)

POOL_MAX_SIZE = 4
POOL_TIMEOUT_SECONDS = 10
POOL_MAX_IDLE_SECONDS = 120
POOL_MAX_LIFETIME_SECONDS = 600
UNAVAILABLE_DETAIL = "The Copilot agent is not available right now. Try again later."


class CheckpointerUnavailableError(Exception):
    """The checkpointer cannot run in this process. The message names the cause for the server log only."""


@dataclass
class Checkpointing:
    pool: Any
    saver: Any


_current: Checkpointing | None = None
_open_lock = asyncio.Lock()


def psycopg_conninfo(database_url: str) -> str:
    """The SQLAlchemy URL the application uses, as the plain ``postgresql://`` URL psycopg expects.

    The application rewrites ``sslmode`` to ``ssl`` for asyncpg; psycopg only knows ``sslmode``, so it is put back.
    """
    url = make_url(database_url)
    query = {("sslmode" if key == "ssl" else key): value for key, value in url.query.items()}
    return url.set(drivername="postgresql", query=query).render_as_string(hide_password=False)


def _require_supported_loop() -> None:
    # psycopg's async mode needs a selector event loop; Windows defaults to the proactor loop.
    if sys.platform == "win32" and type(asyncio.get_running_loop()).__name__ == "ProactorEventLoop":
        raise CheckpointerUnavailableError(
            "psycopg cannot run on the Windows proactor event loop; run the server with the selector event loop "
            "or on Linux (see HowToSetup.md)"
        )


async def open_checkpointing(database_url: str) -> Checkpointing:
    """Open a pool on the database, create the checkpoint tables if they are missing, and return both."""
    _require_supported_loop()
    from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver  # noqa: PLC0415 - only agent routes need it
    from psycopg.rows import dict_row  # noqa: PLC0415
    from psycopg_pool import AsyncConnectionPool  # noqa: PLC0415

    pool: Any = AsyncConnectionPool(  # row_factory is set in kwargs, which the type stubs cannot see
        psycopg_conninfo(database_url),
        min_size=1,
        max_size=POOL_MAX_SIZE,
        timeout=POOL_TIMEOUT_SECONDS,
        # The database may drop idle connections (as the main engine's pre-ping and recycle settings assume).
        check=AsyncConnectionPool.check_connection,
        max_idle=POOL_MAX_IDLE_SECONDS,
        max_lifetime=POOL_MAX_LIFETIME_SECONDS,
        open=False,
        kwargs={"autocommit": True, "prepare_threshold": None, "row_factory": dict_row},
    )
    await pool.open(wait=True, timeout=POOL_TIMEOUT_SECONDS)
    try:
        saver = AsyncPostgresSaver(pool)
        await saver.setup()
    except BaseException:
        await pool.close()
        raise
    return Checkpointing(pool=pool, saver=saver)


async def close_checkpointing(checkpointing: Checkpointing) -> None:
    await checkpointing.pool.close()


async def get_checkpointer() -> Any:
    """FastAPI dependency: the shared saver, opened on first use. Tests replace it with one on their own loop."""
    global _current  # noqa: PLW0603 - one pool per process, created lazily
    async with _open_lock:
        if _current is None:
            try:
                _current = await open_checkpointing(get_settings().database_url)
            except Exception as error:
                logger.error("copilot checkpointer could not be opened: %s", type(error).__name__)
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=UNAVAILABLE_DETAIL
                ) from error
        return _current.saver


async def shutdown_checkpointer() -> None:
    global _current
    if _current is not None:
        current, _current = _current, None
        await close_checkpointing(current)
