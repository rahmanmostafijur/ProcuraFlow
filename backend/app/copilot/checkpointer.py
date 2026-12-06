"""The PostgreSQL checkpointer that keeps an agent run's graph state between the recommendation and the decision.

It is prepared when the application starts, and only when the Copilot is on, so an installation with the Copilot off
never opens a connection or creates a table (an agent route opens it on first use if start-up could not). ``setup()``
creates LangGraph's own checkpoint tables (``checkpoints``, ``checkpoint_writes``, ``checkpoint_blobs`` and
``checkpoint_migrations``); they are not part of the Alembic history because the library versions them itself. The pool
is separate from the application's SQLAlchemy engine because the checkpointer speaks psycopg 3, and it is closed when
the application shuts down.
"""

import asyncio
import logging
import sys
import time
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
# Opening includes creating the tables. LangGraph's last two migrations build indexes concurrently, which wait for every
# open transaction in the database, so a request that opens the checkpointer while its own session holds a transaction
# would wait for ever. The tables are prepared at start-up for that reason (``prepare_checkpointer``); this limit turns
# any other stall into an error answer.
OPEN_TIMEOUT_SECONDS = 30
# After a failed open, requests are refused at once for this long rather than each making its own attempt.
FAILED_OPEN_COOLDOWN_SECONDS = 5.0
UNAVAILABLE_DETAIL = "The Copilot agent is not available right now. Try again later."


class CheckpointerUnavailableError(Exception):
    """The checkpointer cannot run in this process. The message names the cause for the server log only."""


@dataclass
class Checkpointing:
    pool: Any
    saver: Any


_current: Checkpointing | None = None
_last_failure: float | None = None  # time.monotonic() of the last failed open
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
    try:
        await pool.open(wait=True, timeout=POOL_TIMEOUT_SECONDS)
        saver = AsyncPostgresSaver(pool)
        await saver.setup()
    except BaseException:
        await pool.close()
        raise
    return Checkpointing(pool=pool, saver=saver)


async def close_checkpointing(checkpointing: Checkpointing) -> None:
    await checkpointing.pool.close()


async def prepare_checkpointer(database_url: str) -> None:
    """Open the checkpointer and create its tables, at application start-up, before any request holds a transaction.

    A failure is logged (by type only: the message may quote the connection string) and does not stop the application;
    the first agent request then tries again and answers 503 if it still cannot."""
    global _current, _last_failure  # noqa: PLW0603 - one pool per process, created once
    async with _open_lock:
        if _current is not None:
            return
        try:
            _current = await asyncio.wait_for(open_checkpointing(database_url), OPEN_TIMEOUT_SECONDS)
        except Exception as error:
            _last_failure = time.monotonic()
            logger.error("copilot checkpointer could not be prepared at start-up: %s", type(error).__name__)


async def get_checkpointer() -> Any:
    """FastAPI dependency: the shared saver, opened on first use if start-up did not manage to. Tests replace it with
    one on their own loop.

    While the database cannot be reached each attempt can take ``OPEN_TIMEOUT_SECONDS`` and the attempts are made one
    at a time, so for a few seconds after a failure the next requests are refused at once instead of each waiting its
    turn for a failure of its own."""
    global _current, _last_failure  # noqa: PLW0603 - one pool per process, created lazily
    async with _open_lock:
        if _current is None:
            recently_failed = (
                _last_failure is not None and time.monotonic() - _last_failure < FAILED_OPEN_COOLDOWN_SECONDS
            )
            if recently_failed:
                raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=UNAVAILABLE_DETAIL)
            try:
                _current = await asyncio.wait_for(open_checkpointing(get_settings().database_url), OPEN_TIMEOUT_SECONDS)
            except Exception as error:
                _last_failure = time.monotonic()
                logger.error("copilot checkpointer could not be opened: %s", type(error).__name__)
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=UNAVAILABLE_DETAIL
                ) from error
        return _current.saver


async def shutdown_checkpointer() -> None:
    global _current, _last_failure  # noqa: PLW0603 - the module's one pool and its failure time
    _last_failure = None
    if _current is not None:
        current, _current = _current, None
        await close_checkpointing(current)
