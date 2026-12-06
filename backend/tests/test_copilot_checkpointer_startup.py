"""The agent's checkpoint tables are prepared when the application starts, not inside the first request.

LangGraph's last two migrations build indexes with ``CREATE INDEX CONCURRENTLY``, which waits for every open
transaction in the database. Inside a request, the request's own database session is one of them (signing the caller in
reads the user), so the first agent request used to wait for itself for ever. Found in a browser check against a real
server; the unit tests missed it because they open the checkpointer in a fixture, outside any request.
"""

import asyncio
import logging
import time
from collections.abc import AsyncIterator

import pytest
import pytest_asyncio
from fastapi import FastAPI, HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

import app.main as main_module
from app.copilot import checkpointer
from app.core.config import get_settings

TABLES = "checkpoint_writes, checkpoint_blobs, checkpoints, checkpoint_migrations"


@pytest_asyncio.fixture(autouse=True)
async def _no_checkpointer_left_open() -> AsyncIterator[None]:
    yield
    await checkpointer.shutdown_checkpointer()


async def test_a_request_that_holds_a_transaction_can_use_the_checkpointer_once_start_up_prepared_it(
    db_session: AsyncSession,
) -> None:
    await db_session.execute(text(f"DROP TABLE IF EXISTS {TABLES}"))
    await db_session.commit()

    await checkpointer.prepare_checkpointer(get_settings().test_database_url)
    await db_session.execute(text("SELECT 1"))  # this session now holds a transaction, as a signed-in request does

    saver = await asyncio.wait_for(checkpointer.get_checkpointer(), timeout=10)

    assert saver is not None
    present = await db_session.scalar(text("SELECT to_regclass('checkpoints') IS NOT NULL"))
    assert present is True


async def test_a_failed_preparation_is_logged_and_does_not_stop_the_application(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(checkpointer, "POOL_TIMEOUT_SECONDS", 1)

    with caplog.at_level(logging.ERROR):
        await checkpointer.prepare_checkpointer("postgresql://nobody:nothing@127.0.0.1:1/none")

    assert "could not be prepared at start-up" in caplog.text
    assert "nothing" not in caplog.text, "the connection string, which holds a password, must not be logged"


async def test_a_request_time_open_that_gets_stuck_answers_503_instead_of_hanging(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def stuck(database_url: str) -> object:
        await asyncio.sleep(60)
        raise AssertionError("unreachable")

    monkeypatch.setattr(checkpointer, "open_checkpointing", stuck)
    monkeypatch.setattr(checkpointer, "OPEN_TIMEOUT_SECONDS", 0.2)

    with pytest.raises(HTTPException) as error:
        await checkpointer.get_checkpointer()

    assert error.value.status_code == 503


async def test_after_a_failed_open_the_next_requests_answer_503_at_once_instead_of_each_waiting_their_turn(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    attempts = 0

    async def stuck(database_url: str) -> object:
        nonlocal attempts
        attempts += 1
        await asyncio.sleep(60)
        raise AssertionError("unreachable")

    monkeypatch.setattr(checkpointer, "open_checkpointing", stuck)
    monkeypatch.setattr(checkpointer, "OPEN_TIMEOUT_SECONDS", 0.2)
    with pytest.raises(HTTPException):
        await checkpointer.get_checkpointer()

    began = time.monotonic()
    answers = await asyncio.gather(*(checkpointer.get_checkpointer() for _ in range(5)), return_exceptions=True)

    assert [error.status_code for error in answers if isinstance(error, HTTPException)] == [503] * 5
    assert attempts == 1, "the database was not asked again while the last failure was fresh"
    assert time.monotonic() - began < 0.15


async def test_the_next_request_after_the_cooldown_tries_again(monkeypatch: pytest.MonkeyPatch) -> None:
    attempts = 0

    async def broken(database_url: str) -> object:
        nonlocal attempts
        attempts += 1
        raise OSError("database unreachable")

    monkeypatch.setattr(checkpointer, "open_checkpointing", broken)
    monkeypatch.setattr(checkpointer, "FAILED_OPEN_COOLDOWN_SECONDS", 0.1)
    with pytest.raises(HTTPException):
        await checkpointer.get_checkpointer()
    await asyncio.sleep(0.2)

    with pytest.raises(HTTPException):
        await checkpointer.get_checkpointer()

    assert attempts == 2


@pytest.mark.parametrize("enabled", [True, False])
async def test_start_up_prepares_the_checkpointer_only_when_the_copilot_is_on(
    monkeypatch: pytest.MonkeyPatch, enabled: bool
) -> None:
    prepared: list[str] = []

    async def record(database_url: str) -> None:
        prepared.append(database_url)

    monkeypatch.setattr(main_module, "prepare_checkpointer", record)
    monkeypatch.setattr(main_module, "settings", main_module.settings.model_copy(update={"copilot_enabled": enabled}))

    async with main_module.lifespan(FastAPI()):
        pass

    assert prepared == ([main_module.settings.database_url] if enabled else [])
