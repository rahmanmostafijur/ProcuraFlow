"""Per-user Copilot limits under simultaneous requests, and uploads that are deleted straight away.

The limits are counted from rows in the database, so the point of these tests is that the check and the count it
protects change together: requests that arrive at the same instant must not all see "one left".
"""

import asyncio
from typing import Any

import pytest
from fastapi import HTTPException
from httpx import AsyncClient, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.copilot.interfaces import TransientProviderError
from app.models.copilot import CopilotUsage
from app.models.user import User
from app.services import copilot_agent_service as agent_service
from app.services import copilot_usage_service as usage
from tests.agent_helpers import make_world, start_run
from tests.conftest_copilot import AgentFactory, CopilotFactory, copilot_settings
from tests.fixture_types import AuthHeaders
from tests.flow_helpers import API

ASK = f"{API}/copilot/ask"
DOCUMENTS = f"{API}/copilot/documents"
QUESTION = "What are the payment terms, net how many days from the invoice date?"
SIMULTANEOUS = 8


async def _ask(client: AsyncClient, headers: dict[str, str]) -> Response:
    return await client.post(ASK, json={"question": QUESTION}, headers=headers)


async def _upload(client: AsyncClient, headers: dict[str, str], text: str) -> Response:
    return await client.post(DOCUMENTS, files={"file": ("terms.txt", text.encode(), "text/plain")}, headers=headers)


async def _usage_rows(db: AsyncSession, kind: str) -> list[CopilotUsage]:
    return list(await db.scalars(select(CopilotUsage).where(CopilotUsage.kind == kind).order_by(CopilotUsage.id)))


# --- questions ------------------------------------------------------------------------------------------------------


async def test_simultaneous_questions_cannot_pass_the_hourly_allowance(
    client: AsyncClient, auth_headers: AuthHeaders, copilot_factory: CopilotFactory, db_session: AsyncSession
) -> None:
    env = copilot_factory(copilot_ask_limit_per_hour=3)
    env.embeddings.delay_seconds = 0.3  # every request is inside the provider before any of them has finished
    manager = await auth_headers("procurement_manager")

    responses = await asyncio.gather(*[_ask(client, manager) for _ in range(SIMULTANEOUS)])

    statuses = sorted(response.status_code for response in responses)
    assert statuses == [200] * 3 + [429] * (SIMULTANEOUS - 3)
    assert len(await _usage_rows(db_session, "ask")) == 3


async def test_a_question_that_fails_in_the_provider_uses_one_row_not_two(
    client: AsyncClient, auth_headers: AuthHeaders, copilot_factory: CopilotFactory, db_session: AsyncSession
) -> None:
    env = copilot_factory(copilot_ask_limit_per_hour=2)
    env.embeddings.fail_next(TransientProviderError("throttled"))
    manager = await auth_headers("procurement_manager")

    first = await _ask(client, manager)
    second = await _ask(client, manager)
    third = await _ask(client, manager)

    assert (first.status_code, second.status_code, third.status_code) == (503, 200, 429)
    rows = await _usage_rows(db_session, "ask")
    assert [row.succeeded for row in rows] == [False, True], "one row per call, settled in place"
    assert rows[1].model_id != usage.PENDING_MODEL_ID


# --- agent runs -----------------------------------------------------------------------------------------------------


async def test_simultaneous_reservations_of_the_daily_run_allowance_stop_at_the_limit(
    session_factory: async_sessionmaker[AsyncSession], auth_headers: AuthHeaders, db_session: AsyncSession
) -> None:
    await auth_headers("procurement_manager")
    user_id = int(await db_session.scalar(select(User.id).order_by(User.id).limit(1)) or 0)
    settings = copilot_settings(copilot_agent_limit_per_day=2)

    async def reserve() -> int:
        async with session_factory() as session:
            try:
                await usage.reserve_allowance(session, settings, user_id, "agent_run")
                await asyncio.sleep(0.2)  # hold the transaction open, as a request with more work to do would
                await session.commit()
            except HTTPException as error:
                return error.status_code
            return 200

    results = await asyncio.gather(*[reserve() for _ in range(SIMULTANEOUS)])

    assert sorted(results) == [200] * 2 + [429] * (SIMULTANEOUS - 2)
    assert len(await _usage_rows(db_session, "agent_run")) == 2


async def test_an_agent_run_that_fails_still_counts_against_the_daily_allowance(
    client: AsyncClient,
    auth_headers: AuthHeaders,
    db_session: AsyncSession,
    agent_factory: AgentFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await agent_factory(copilot_agent_limit_per_day=1)
    world = await make_world(client, auth_headers, db_session)

    async def broken(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("database exploded")

    monkeypatch.setattr("app.copilot.agent.graph.build_recommendation", broken)
    failed = await start_run(client, world.officer, world.request_id)
    again = await start_run(client, world.officer, world.request_id)

    assert failed.json()["status"] == "failed"
    assert again.status_code == 429, "a failed run is a run: it used the allowance"
    assert [row.succeeded for row in await _usage_rows(db_session, "agent_run")] == [False]


async def test_a_second_start_that_loses_the_race_at_the_last_allowance_gets_the_open_run_not_a_refusal(
    client: AsyncClient,
    auth_headers: AuthHeaders,
    db_session: AsyncSession,
    agent_factory: AgentFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await agent_factory(copilot_agent_limit_per_day=1)
    world = await make_world(client, auth_headers, db_session)
    first = await start_run(client, world.officer, world.request_id)
    real_open_run = agent_service._open_run
    seen: list[int] = []

    async def blind_once(db: AsyncSession, request_id: int) -> Any:
        seen.append(1)  # the double click: this request looked before the first one had created its run
        return None if len(seen) == 1 else await real_open_run(db, request_id)

    monkeypatch.setattr(agent_service, "_open_run", blind_once)

    raced = await start_run(client, world.officer, world.request_id)

    assert raced.status_code == 200, raced.text
    assert (raced.json()["id"], raced.json()["already_open"]) == (first.json()["id"], True)
    assert len(await _usage_rows(db_session, "agent_run")) == 1, "the loser must not use a second allowance"


# --- uploads --------------------------------------------------------------------------------------------------------


async def test_uploading_and_deleting_in_a_loop_cannot_evade_the_upload_limit(
    client: AsyncClient, auth_headers: AuthHeaders, copilot_factory: CopilotFactory
) -> None:
    copilot_factory(copilot_upload_limit_per_hour=2)
    manager = await auth_headers("procurement_manager")
    statuses = []

    for number in range(4):
        response = await _upload(client, manager, f"file number {number} about payment terms")
        statuses.append(response.status_code)
        if response.status_code == 201:
            deleted = await client.delete(f"{DOCUMENTS}/{response.json()['id']}", headers=manager)
            assert deleted.status_code == 204

    assert statuses == [201, 201, 429, 429]


async def test_simultaneous_uploads_cannot_pass_the_hourly_upload_limit(
    client: AsyncClient, auth_headers: AuthHeaders, copilot_factory: CopilotFactory
) -> None:
    env = copilot_factory(copilot_upload_limit_per_hour=2)
    env.embeddings.delay_seconds = 0.2
    manager = await auth_headers("procurement_manager")

    responses = await asyncio.gather(
        *[_upload(client, manager, f"file number {number} about payment terms") for number in range(SIMULTANEOUS)]
    )

    assert sorted(response.status_code for response in responses) == [201] * 2 + [429] * (SIMULTANEOUS - 2)
