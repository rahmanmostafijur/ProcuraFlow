"""Copilot housekeeping, meant to be run from cron by ``python -m app.cli.copilot_maintenance``.

* Pruning removes LangGraph checkpoint rows of agent runs that are over. A run's graph state is only needed while the
  run waits for a decision; afterwards the recommendation lives on the run's own row. A run that is still ``running``
  or ``awaiting_approval`` is never touched, whatever its age, and each pass handles a bounded number of runs so a
  large backlog never becomes one long transaction.
* Requeueing indexes again a document whose job stopped without finishing (no sign of life for two minutes) and that
  has attempts left. A job that is alive keeps touching its document, so it is never started twice.
"""

import logging
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.copilot.providers import Providers
from app.core.config import Settings
from app.models.copilot import OPEN_RUN_STATUSES
from app.services import copilot_document_service as documents
from app.services import copilot_ingestion_service as ingestion
from app.storage import StorageBackend

logger = logging.getLogger(__name__)

PRUNE_BATCH = 200
REQUEUE_BATCH = 20

_OPEN = ", ".join(f"'{status}'" for status in OPEN_RUN_STATUSES)
_CHECKPOINTS_EXIST = text("SELECT to_regclass('checkpoints') IS NOT NULL")
# ``checkpoints`` is LangGraph's own table (see ``app.copilot.checkpointer``); the join only finds runs that still
# have rows there, so a run that was pruned is not looked at again and old runs never starve newer ones.
_PRUNABLE_THREADS = text(
    "SELECT r.thread_id FROM copilot_agent_runs r "  # noqa: S608 - only constants are interpolated
    f"WHERE r.status NOT IN ({_OPEN}) AND r.updated_at < :cutoff "
    "AND EXISTS (SELECT 1 FROM checkpoints c WHERE c.thread_id = r.thread_id) "
    "ORDER BY r.updated_at, r.id LIMIT :batch"
)


async def prune_checkpoints(
    db: AsyncSession,
    saver: Any,
    *,
    retention_days: int,
    batch: int = PRUNE_BATCH,
    now: datetime | None = None,
) -> int:
    """Delete the graph state of up to ``batch`` finished runs last changed more than ``retention_days`` ago, with the
    checkpointer's own ``adelete_thread``. Returns how many runs were pruned."""
    if not await db.scalar(_CHECKPOINTS_EXIST):
        return 0  # the agent has never run here, so LangGraph has not created its tables
    cutoff = (now or datetime.now(UTC)) - timedelta(days=retention_days)
    threads = list((await db.scalars(_PRUNABLE_THREADS, {"cutoff": cutoff, "batch": batch})).all())
    await db.commit()  # end the read transaction before talking to the checkpointer's own connections
    for thread_id in threads:
        await saver.adelete_thread(thread_id)
    if threads:
        logger.info("copilot maintenance pruned the checkpoints of %s finished agent runs", len(threads))
    return len(threads)


async def _close_exhausted(session_factory: async_sessionmaker[AsyncSession], batch: int) -> int:
    async with session_factory() as db:
        candidates = await documents.exhausted_document_ids(db, batch)
    closed = 0
    for document_id in candidates:
        try:
            async with session_factory() as db:
                closed += int(await documents.fail_if_exhausted(db, document_id))
        except HTTPException as error:
            if error.status_code != status.HTTP_404_NOT_FOUND:
                raise  # the document was deleted while we worked; anything else is a real problem
    return closed


async def requeue_stale_documents(
    session_factory: async_sessionmaker[AsyncSession],
    storage: StorageBackend,
    providers: Providers,
    settings: Settings,
    *,
    batch: int = REQUEUE_BATCH,
) -> int:
    """Index again up to ``batch`` documents whose job has stopped, and close those that are out of attempts as failed.
    Returns how many were queued again."""
    async with session_factory() as db:
        candidates = await documents.stalled_document_ids(db, batch)
    requeued = 0
    for document_id in candidates:
        try:
            async with session_factory() as db:
                uploader = await documents.requeue_if_stale(db, document_id)
        except HTTPException as error:
            if error.status_code != status.HTTP_404_NOT_FOUND:
                raise
            continue  # deleted while we worked
        if uploader is None:
            continue  # someone else retried it, or it finished, in the meantime
        requeued += 1
        await ingestion.ingest_document(
            session_factory, storage, providers.embeddings, providers.vectors, settings, document_id, uploader
        )
    closed = await _close_exhausted(session_factory, batch)
    if requeued or closed:
        logger.info("copilot maintenance queued %s stalled documents again and closed %s", requeued, closed)
    return requeued
