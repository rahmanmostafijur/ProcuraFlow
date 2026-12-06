"""Indexing jobs prove they are alive: a stalled one is offered for retry promptly, a live one is never run twice,
and a job that has been taken over stops instead of overwriting the newer one."""

import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

import app.services.copilot_ingestion_service as ingestion
from app.models.audit import AuditLog
from app.models.copilot import CopilotDocument
from app.services.copilot_document_service import STALE_INDEXING
from app.storage.local import LocalStorage
from tests.conftest_copilot import CopilotEnv
from tests.fixture_types import AuthHeaders
from tests.flow_helpers import API

DOCUMENTS = f"{API}/copilot/documents"
LONG_TEXT = " ".join(f"Clause {n} sets the payment terms to net {n} days." for n in range(400))
STEP = 0.3


async def _upload_long(client: AsyncClient, headers: dict[str, str]) -> int:
    response = await client.post(
        DOCUMENTS, files={"file": ("long.txt", LONG_TEXT.encode(), "text/plain")}, headers=headers
    )
    assert response.status_code == 201, response.text
    return int(response.json()["id"])


async def _set(db: AsyncSession, document_id: int, **values: object) -> None:
    await db.execute(update(CopilotDocument).where(CopilotDocument.id == document_id).values(**values))
    await db.commit()


async def _row(db: AsyncSession, document_id: int) -> CopilotDocument:
    row = await db.scalar(
        select(CopilotDocument).where(CopilotDocument.id == document_id).execution_options(populate_existing=True)
    )
    assert row is not None
    return row


def _ingest(
    factory: async_sessionmaker[AsyncSession], storage: LocalStorage, env: CopilotEnv, document_id: int, actor: int
) -> "asyncio.Task[None]":
    return asyncio.create_task(
        ingestion.ingest_document(factory, storage, env.embeddings, env.vectors, env.settings, document_id, actor)
    )


async def _wait_for_status(db: AsyncSession, document_id: int, wanted: str) -> None:
    for _ in range(200):
        if (await _row(db, document_id)).status == wanted:
            return
        await asyncio.sleep(0.05)
    raise AssertionError(f"the document never became {wanted}")


async def test_a_live_indexing_job_keeps_touching_its_document(
    client: AsyncClient,
    auth_headers: AuthHeaders,
    copilot: CopilotEnv,
    db_session: AsyncSession,
    session_factory: async_sessionmaker[AsyncSession],
    storage: LocalStorage,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(ingestion, "HEARTBEAT_SECONDS", 0.05)
    manager = await auth_headers("procurement_manager")
    document_id = await _upload_long(client, manager)
    actor = (await _row(db_session, document_id)).uploaded_by
    await _set(db_session, document_id, status="pending")
    copilot.embeddings.delay_seconds = STEP

    task = _ingest(session_factory, storage, copilot, document_id, actor)
    await _wait_for_status(db_session, document_id, "indexing")
    seen = set()
    while not task.done():
        row = await _row(db_session, document_id)
        if row.status == "indexing":
            seen.add(row.updated_at)
        await asyncio.sleep(0.1)
    await task

    assert len(seen) >= 3, "an indexing document must show signs of life while it works"
    assert (await _row(db_session, document_id)).status == "ready"


async def test_a_silent_indexing_document_is_offered_for_retry_after_two_minutes_not_before(
    client: AsyncClient, auth_headers: AuthHeaders, copilot: CopilotEnv, db_session: AsyncSession
) -> None:
    manager = await auth_headers("procurement_manager")
    document_id = await _upload_long(client, manager)
    assert timedelta(minutes=2) >= STALE_INDEXING

    await _set(db_session, document_id, status="indexing", updated_at=datetime.now(UTC) - timedelta(seconds=60))
    beating = (await client.get(f"{DOCUMENTS}/{document_id}", headers=manager)).json()["can_retry"]
    await _set(db_session, document_id, status="indexing", updated_at=datetime.now(UTC) - timedelta(minutes=3))
    silent = (await client.get(f"{DOCUMENTS}/{document_id}", headers=manager)).json()["can_retry"]

    assert (beating, silent) == (False, True)


async def test_two_workers_never_index_one_document_at_once(
    client: AsyncClient,
    auth_headers: AuthHeaders,
    copilot: CopilotEnv,
    db_session: AsyncSession,
    session_factory: async_sessionmaker[AsyncSession],
    storage: LocalStorage,
) -> None:
    manager = await auth_headers("procurement_manager")
    document_id = await _upload_long(client, manager)
    chunks = (await _row(db_session, document_id)).chunk_count
    actor = (await _row(db_session, document_id)).uploaded_by
    await _set(db_session, document_id, status="pending")
    copilot.embeddings.documents_embedded = 0
    copilot.embeddings.delay_seconds = 0.2

    await asyncio.gather(*[_ingest(session_factory, storage, copilot, document_id, actor) for _ in range(3)])

    assert copilot.embeddings.documents_embedded == chunks, "the document was embedded by one worker only"
    assert (await _row(db_session, document_id)).status == "ready"


async def test_a_job_that_was_taken_over_stops_without_overwriting_the_newer_one(
    client: AsyncClient,
    auth_headers: AuthHeaders,
    copilot: CopilotEnv,
    db_session: AsyncSession,
    session_factory: async_sessionmaker[AsyncSession],
    storage: LocalStorage,
) -> None:
    manager = await auth_headers("procurement_manager")
    document_id = await _upload_long(client, manager)
    first = await _row(db_session, document_id)
    chunks, attempts, actor = first.chunk_count, first.attempts, first.uploaded_by
    await _set(db_session, document_id, status="pending")
    copilot.embeddings.delay_seconds = STEP

    slow = _ingest(session_factory, storage, copilot, document_id, actor)
    await _wait_for_status(db_session, document_id, "indexing")
    # The first worker is alive but was thought dead (say a long pause): the document is put back and a second
    # worker claims it while the first is still going.
    await _set(db_session, document_id, status="pending")
    takeover = _ingest(session_factory, storage, copilot, document_id, actor)
    await asyncio.gather(slow, takeover)

    row = await _row(db_session, document_id)
    assert (row.status, row.attempts) == ("ready", attempts + 2)
    assert copilot.stored_ids() == {f"{document_id}:{index}" for index in range(chunks)}
    actions = list(
        await db_session.scalars(
            select(AuditLog.action).where(AuditLog.entity_id == document_id, AuditLog.entity_type == "copilot_document")
        )
    )
    assert actions.count("copilot_document_indexed") == 2, "the first upload and the takeover; not the stale worker"
    assert "copilot_document_index_failed" not in actions
