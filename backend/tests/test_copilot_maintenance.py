"""The Copilot's housekeeping: old agent checkpoints are pruned in bounded batches (never a run that still awaits a
decision), and documents whose indexing stalled are queued again on their own."""

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import delete, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.copilot.checkpointer import close_checkpointing, open_checkpointing
from app.core.config import get_settings
from app.models.audit import AuditLog
from app.models.copilot import CopilotAgentRun, CopilotDocument
from app.services import copilot_document_service as documents
from app.services import copilot_maintenance_service as maintenance
from app.storage.local import LocalStorage
from tests.agent_helpers import World, approve_run, make_world, reject_run, start_run
from tests.conftest_copilot import AgentEnv, CopilotEnv
from tests.fixture_types import AuthHeaders
from tests.flow_helpers import API

DOCUMENTS = f"{API}/copilot/documents"
RETENTION_DAYS = 30
LONG_AGO = timedelta(days=60)


async def _checkpoint_rows(db: AsyncSession, thread_id: str) -> int:
    total = 0
    for table in ("checkpoints", "checkpoint_blobs", "checkpoint_writes"):
        total += int(
            await db.scalar(text(f"SELECT count(*) FROM {table} WHERE thread_id = :t"), {"t": thread_id}) or 0  # noqa: S608
        )
    return total


async def _runs(db: AsyncSession) -> list[CopilotAgentRun]:
    rows = await db.scalars(
        select(CopilotAgentRun).order_by(CopilotAgentRun.id).execution_options(populate_existing=True)
    )
    return list(rows)


async def _age_all_runs(db: AsyncSession, age: timedelta) -> None:
    await db.execute(update(CopilotAgentRun).values(updated_at=datetime.now(UTC) - age))
    await db.commit()


async def _world_with_two_rejected_runs_and_one_waiting(
    client: AsyncClient, auth_headers: AuthHeaders, db: AsyncSession
) -> World:
    world = await make_world(client, auth_headers, db)
    for _ in range(2):
        run = (await start_run(client, world.officer, world.request_id)).json()
        assert (await reject_run(client, world.manager, run["id"])).status_code == 200
    assert (await start_run(client, world.officer, world.request_id)).status_code == 201
    return world


async def test_old_checkpoints_of_finished_runs_are_removed_and_a_waiting_run_is_never_touched(
    client: AsyncClient, auth_headers: AuthHeaders, db_session: AsyncSession, agent: AgentEnv
) -> None:
    world = await _world_with_two_rejected_runs_and_one_waiting(client, auth_headers, db_session)
    await _age_all_runs(db_session, LONG_AGO)
    rejected_a, rejected_b, waiting = await _runs(db_session)
    assert all([await _checkpoint_rows(db_session, run.thread_id) for run in (rejected_a, rejected_b, waiting)])

    pruned = await maintenance.prune_checkpoints(db_session, agent.checkpointing.saver, retention_days=RETENTION_DAYS)

    assert pruned == 2
    assert await _checkpoint_rows(db_session, rejected_a.thread_id) == 0
    assert await _checkpoint_rows(db_session, rejected_b.thread_id) == 0
    assert await _checkpoint_rows(db_session, waiting.thread_id) > 0
    approved = await approve_run(client, world.manager, waiting.id)
    assert approved.status_code == 200, approved.text
    assert len(approved.json()["purchase_order_ids"]) == 2


async def test_a_run_is_kept_until_it_is_older_than_the_retention(
    client: AsyncClient, auth_headers: AuthHeaders, db_session: AsyncSession, agent: AgentEnv
) -> None:
    world = await make_world(client, auth_headers, db_session)
    run = (await start_run(client, world.officer, world.request_id)).json()
    await reject_run(client, world.manager, run["id"])
    await _age_all_runs(db_session, timedelta(days=RETENTION_DAYS - 5))
    (stored,) = await _runs(db_session)

    pruned = await maintenance.prune_checkpoints(db_session, agent.checkpointing.saver, retention_days=RETENTION_DAYS)

    assert pruned == 0
    assert await _checkpoint_rows(db_session, stored.thread_id) > 0


async def test_each_pruning_pass_is_bounded_and_the_next_one_continues(
    client: AsyncClient, auth_headers: AuthHeaders, db_session: AsyncSession, agent: AgentEnv
) -> None:
    await _world_with_two_rejected_runs_and_one_waiting(client, auth_headers, db_session)
    await _age_all_runs(db_session, LONG_AGO)
    saver = agent.checkpointing.saver

    passes = [
        await maintenance.prune_checkpoints(db_session, saver, retention_days=RETENTION_DAYS, batch=1) for _ in range(3)
    ]

    assert passes == [1, 1, 0], "one run per pass, then nothing left that may be pruned"


async def test_pruning_before_the_agent_was_ever_used_does_nothing(
    db_session: AsyncSession, copilot: CopilotEnv
) -> None:
    await db_session.execute(text("DROP TABLE IF EXISTS checkpoint_writes, checkpoint_blobs, checkpoints"))
    await db_session.execute(text("DROP TABLE IF EXISTS checkpoint_migrations"))
    await db_session.commit()

    try:
        assert await maintenance.prune_checkpoints(db_session, None, retention_days=RETENTION_DAYS) == 0
    finally:
        # LangGraph's last two migrations build indexes concurrently, which waits for every open transaction, so put
        # the tables back now, with this test's own transaction closed, for the tests that follow.
        await db_session.commit()
        await close_checkpointing(await open_checkpointing(get_settings().test_database_url))


# --- documents whose indexing stalled -----------------------------------------------------------------------------


async def _upload(client: AsyncClient, headers: dict[str, str], text_: str) -> dict[str, Any]:
    response = await client.post(
        DOCUMENTS, files={"file": ("terms.txt", text_.encode(), "text/plain")}, headers=headers
    )
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    return body


async def test_stalled_documents_are_queued_again_and_live_or_exhausted_ones_are_left_alone(
    client: AsyncClient,
    auth_headers: AuthHeaders,
    copilot: CopilotEnv,
    db_session: AsyncSession,
    session_factory: async_sessionmaker[AsyncSession],
    storage: LocalStorage,
) -> None:
    manager = await auth_headers("procurement_manager")
    stalled = await _upload(client, manager, "stalled document about payment terms net 30")
    live = await _upload(client, manager, "live document about delivery lead time 10 days")
    exhausted = await _upload(client, manager, "exhausted document about warranty twelve months")
    old = datetime.now(UTC) - timedelta(minutes=10)
    await db_session.execute(
        update(CopilotDocument).where(CopilotDocument.id == stalled["id"]).values(status="indexing", updated_at=old)
    )
    await db_session.execute(
        update(CopilotDocument)
        .where(CopilotDocument.id == live["id"])
        .values(status="indexing", updated_at=datetime.now(UTC) - timedelta(seconds=20))
    )
    await db_session.execute(
        update(CopilotDocument)
        .where(CopilotDocument.id == exhausted["id"])
        .values(status="pending", attempts=5, updated_at=old)
    )
    await db_session.commit()

    requeued = await maintenance.requeue_stale_documents(session_factory, storage, copilot.providers, copilot.settings)

    statuses = {
        row.id: row.status
        for row in await db_session.scalars(select(CopilotDocument).execution_options(populate_existing=True))
    }
    assert requeued == 1
    # The one that is out of attempts is not tried again; it is closed with a reason, so the uploader sees what
    # happened instead of a document that says "reading" for ever.
    assert statuses == {stalled["id"]: "ready", live["id"]: "indexing", exhausted["id"]: "failed"}
    closed = await db_session.scalar(select(CopilotDocument.error_message).where(CopilotDocument.id == exhausted["id"]))
    assert closed is not None
    assert "upload it again" in closed
    failures = (
        await db_session.scalars(select(AuditLog).where(AuditLog.action == "copilot_document_index_failed"))
    ).all()
    assert [(row.entity_id, row.user_id, (row.extra_data or {}).get("automatic")) for row in failures] == [
        (exhausted["id"], None, True)
    ]
    audit = (
        await db_session.scalars(select(AuditLog).where(AuditLog.action == "copilot_document_retry_requested"))
    ).all()
    assert [(row.entity_id, row.user_id, (row.extra_data or {}).get("automatic")) for row in audit] == [
        (stalled["id"], None, True)
    ]


async def test_a_document_deleted_while_maintenance_runs_does_not_stop_the_pass(
    client: AsyncClient,
    auth_headers: AuthHeaders,
    copilot: CopilotEnv,
    db_session: AsyncSession,
    session_factory: async_sessionmaker[AsyncSession],
    storage: LocalStorage,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    manager = await auth_headers("procurement_manager")
    gone = await _upload(client, manager, "document that is deleted during the pass about insurance cover")
    kept = await _upload(client, manager, "document that stays about penalty clauses and late delivery")
    old = datetime.now(UTC) - timedelta(minutes=10)
    await db_session.execute(
        update(CopilotDocument)
        .where(CopilotDocument.id.in_((gone["id"], kept["id"])))
        .values(status="indexing", updated_at=old)
    )
    await db_session.commit()
    real_listing = documents.stalled_document_ids

    async def listing_then_delete(db: AsyncSession, limit: int) -> list[int]:
        ids = await real_listing(db, limit)
        await db_session.execute(delete(CopilotDocument).where(CopilotDocument.id == gone["id"]))
        await db_session.commit()
        return ids

    monkeypatch.setattr(documents, "stalled_document_ids", listing_then_delete)

    requeued = await maintenance.requeue_stale_documents(session_factory, storage, copilot.providers, copilot.settings)

    assert requeued == 1
    statuses = {
        row.id: row.status
        for row in await db_session.scalars(select(CopilotDocument).execution_options(populate_existing=True))
    }
    assert statuses == {kept["id"]: "ready"}


async def test_the_maintenance_command_does_nothing_while_the_copilot_is_off() -> None:
    from app.cli import copilot_maintenance  # noqa: PLC0415

    assert await copilot_maintenance.run(prune=True, requeue=True) == {
        "checkpoint_runs_pruned": 0,
        "documents_requeued": 0,
    }
