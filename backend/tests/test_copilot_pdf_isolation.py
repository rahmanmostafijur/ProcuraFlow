"""PDF text extraction runs in a child process with a hard time limit, so a hostile or huge file can neither stall
the server's event loop nor keep a worker busy for ever."""

import asyncio
import subprocess
import sys
import time
from typing import Any

import pytest
from httpx import AsyncClient
from langchain_core.documents import Document
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.copilot import pdf_isolation
from app.copilot.ingest_types import IngestionError
from app.copilot.loaders import parse_document, parse_document_isolated
from app.core.file_types import KINDS, PDF
from app.models.copilot import CopilotDocument
from tests.conftest_copilot import CopilotFactory
from tests.copilot_helpers import ACME_CONTRACT_PAGES, make_pdf
from tests.fixture_types import AuthHeaders
from tests.flow_helpers import API

PDF_TYPE = KINDS[PDF][0]
DOCUMENTS = f"{API}/copilot/documents"
GENEROUS = 60
A_PARSE_THAT_NEVER_FINISHES = [sys.executable, "-c", "import time; time.sleep(120)"]


def _hang(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(pdf_isolation, "worker_command", lambda max_pages, max_characters: A_PARSE_THAT_NEVER_FINISHES)


def _spy_on_processes(monkeypatch: pytest.MonkeyPatch) -> list[subprocess.Popen[bytes]]:
    started: list[subprocess.Popen[bytes]] = []
    real = subprocess.Popen

    def spy(*args: Any, **kwargs: Any) -> subprocess.Popen[bytes]:
        process = real(*args, **kwargs)
        started.append(process)
        return process

    monkeypatch.setattr(subprocess, "Popen", spy)
    return started


async def _isolated(
    data: bytes, *, max_pages: int = 50, seconds: int = GENEROUS, max_bytes: int = 10_000_000
) -> list[Document]:
    return await parse_document_isolated(
        data, PDF_TYPE, max_pages=max_pages, max_bytes=max_bytes, timeout_seconds=seconds
    )


async def test_the_child_process_reads_the_same_pages_as_reading_in_process() -> None:
    data = make_pdf(ACME_CONTRACT_PAGES)

    isolated = await _isolated(data)

    in_process = parse_document(data, PDF_TYPE, max_pages=50)
    assert [(d.metadata["page"], d.page_content) for d in isolated] == [
        (d.metadata["page"], d.page_content) for d in in_process
    ]


@pytest.mark.parametrize(
    ("data", "match"),
    [
        (make_pdf(["", ""]), "no text layer"),
        (make_pdf(["secret text"], password="s3cret-pass"), "password"),
        (b"%PDF-1.7\nthis is not really a pdf \x00\x01", "could not be read"),
    ],
)
async def test_the_child_process_refuses_the_same_files_with_the_same_messages(data: bytes, match: str) -> None:
    with pytest.raises(IngestionError, match=match):
        await _isolated(data)


async def test_a_pdf_over_the_page_limit_is_refused_by_the_child_process() -> None:
    with pytest.raises(IngestionError, match="3 pages; the limit is 2"):
        await _isolated(make_pdf(["a", "b", "c"]), max_pages=2)


async def test_a_file_over_the_byte_limit_is_refused_before_any_process_starts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    started = _spy_on_processes(monkeypatch)

    with pytest.raises(IngestionError, match="too large"):
        await _isolated(make_pdf(ACME_CONTRACT_PAGES), max_bytes=100)

    assert started == []


async def test_a_parse_that_never_finishes_is_killed_at_the_time_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    _hang(monkeypatch)
    started = _spy_on_processes(monkeypatch)
    began = time.monotonic()

    with pytest.raises(pdf_isolation.ParseTimeoutError, match="took longer than 1 seconds"):
        await _isolated(make_pdf(ACME_CONTRACT_PAGES), seconds=1)

    assert time.monotonic() - began < 15
    assert len(started) == 1
    assert started[0].poll() is not None, "the stuck process must be gone, not left running"


async def test_a_stuck_parse_does_not_stop_the_event_loop(monkeypatch: pytest.MonkeyPatch) -> None:
    _hang(monkeypatch)
    ticks = 0

    async def ticker() -> None:
        nonlocal ticks
        while True:
            await asyncio.sleep(0.01)
            ticks += 1

    task = asyncio.create_task(ticker())
    with pytest.raises(IngestionError):
        await _isolated(make_pdf(ACME_CONTRACT_PAGES), seconds=1)
    task.cancel()

    assert ticks > 40, f"the loop only ran {ticks} times in about a second"


async def test_a_pdf_that_times_out_is_marked_failed_with_a_retryable_reason(
    client: AsyncClient,
    auth_headers: AuthHeaders,
    copilot_factory: CopilotFactory,
    monkeypatch: pytest.MonkeyPatch,
    db_session: AsyncSession,
) -> None:
    copilot_factory(copilot_pdf_timeout_seconds=1)
    manager = await auth_headers("procurement_manager")
    with monkeypatch.context() as patch:
        _hang(patch)
        created = await client.post(
            DOCUMENTS, files={"file": ("slow.pdf", make_pdf(ACME_CONTRACT_PAGES), "application/pdf")}, headers=manager
        )
    shown = (await client.get(f"{DOCUMENTS}/{created.json()['id']}", headers=manager)).json()

    assert shown["status"] == "failed"
    assert "took longer than 1 seconds" in shown["error_message"]
    assert "Retry" in shown["error_message"]
    assert shown["can_retry"] is True

    retried = await client.post(f"{DOCUMENTS}/{created.json()['id']}/retry", headers=manager)
    row = await db_session.scalar(select(CopilotDocument))
    assert row is not None
    await db_session.refresh(row)
    assert (retried.status_code, row.status) == (200, "ready")


async def test_the_child_process_gets_none_of_the_servers_secrets(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("JWT_SECRET_KEY", "DATABASE_URL", "COPILOT_PINECONE_API_KEY", "AWS_SECRET_ACCESS_KEY"):
        monkeypatch.setenv(name, "value-that-must-not-leak")
    passed: dict[str, Any] = {}
    real = subprocess.Popen

    def spy(*args: Any, **kwargs: Any) -> subprocess.Popen[bytes]:
        passed.update(kwargs)
        return real(*args, **kwargs)

    monkeypatch.setattr(subprocess, "Popen", spy)

    await _isolated(make_pdf(ACME_CONTRACT_PAGES))

    environment = passed["env"]
    assert environment, "an explicit, minimal environment must be passed, not the server's own"
    assert not [name for name in environment if name.endswith(("KEY", "URL")) or name.startswith(("AWS", "COPILOT"))]
    assert "value-that-must-not-leak" not in environment.values()


async def test_only_a_few_pdfs_are_read_at_once_so_hostile_files_cannot_use_every_thread(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    running = 0
    most = 0

    def slow_read(data: bytes, max_pages: int, max_characters: int, timeout_seconds: int) -> bytes:
        nonlocal running, most
        running += 1
        most = max(most, running)
        time.sleep(0.2)
        running -= 1
        return b'{"pages": [[1, "text"]]}'

    monkeypatch.setattr(pdf_isolation, "_run_worker", slow_read)

    pages = await asyncio.gather(*(_isolated(b"%PDF-1.4 " + bytes([n])) for n in range(8)))

    assert [len(one) for one in pages] == [1] * 8
    assert most <= pdf_isolation.MAX_PARALLEL_PARSES
