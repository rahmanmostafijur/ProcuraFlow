"""Reading a PDF in a child process, with a hard time limit, so it cannot stall the server.

A thread cannot be stopped, and a pure-Python parser holds the interpreter lock, so parsing in a thread of the server
can still slow every request down and never ends on a file built to loop. A child process can be killed. The server
waits for it in a worker thread, so its event loop is never blocked, and kills it when the limit passes.
"""

import asyncio
import json
import subprocess
import sys
from pathlib import Path

from app.copilot import pdf_worker
from app.copilot.ingest_types import IngestionError

WORKER_PATH = Path(pdf_worker.__file__).resolve()


class ParseTimeoutError(IngestionError):
    """The PDF took longer than the limit to read. The message tells the uploader what to do."""


def worker_command(max_pages: int, max_characters: int) -> list[str]:
    return [sys.executable, "-I", str(WORKER_PATH), str(max_pages), str(max_characters)]


def _run_worker(data: bytes, max_pages: int, max_characters: int, timeout_seconds: int) -> bytes:
    process = subprocess.Popen(  # noqa: S603 - fixed command line, no shell, only numbers are interpolated
        worker_command(max_pages, max_characters),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    )
    try:
        output, _ = process.communicate(data, timeout=timeout_seconds)
    except subprocess.TimeoutExpired:
        process.kill()
        process.communicate()  # reap it, so no zombie is left
        raise ParseTimeoutError(
            f"Reading this PDF took longer than {timeout_seconds} seconds, so indexing stopped. "
            "Use Retry; if it keeps failing, split the file into smaller parts."
        ) from None
    if process.returncode != 0:
        raise IngestionError("The PDF could not be read. It may be damaged.")
    return output


async def read_pdf_pages_isolated(
    data: bytes, *, max_pages: int, max_characters: int, max_bytes: int, timeout_seconds: int
) -> list[tuple[int, str]]:
    """The pages of a PDF as ``(number, text)``. Raises IngestionError (with a message for the uploader) for a file
    that is too large, refused by the parser, or not read within ``timeout_seconds``."""
    if len(data) > max_bytes:
        raise IngestionError(f"The file is too large to read; the limit is {max_bytes // (1024 * 1024)} MB.")
    output = await asyncio.to_thread(_run_worker, data, max_pages, max_characters, timeout_seconds)
    try:
        result = json.loads(output)
        if "refused" in result:
            raise IngestionError(refusal_message(str(result["refused"]), int(result.get("detail", 0)), max_pages))
        return [(int(number), str(text)) for number, text in result["pages"]]
    except (ValueError, KeyError, TypeError):
        raise IngestionError("The PDF could not be read. It may be damaged.") from None


def refusal_message(code: str, detail: int, max_pages: int) -> str:
    """What to tell the uploader for a refusal code from the worker."""
    if code == pdf_worker.ENCRYPTED:
        return "The PDF is password-protected. Remove the password and upload it again."
    if code == pdf_worker.TOO_MANY_PAGES:
        return f"The PDF has {detail} pages; the limit is {max_pages}."
    if code == pdf_worker.TOO_MUCH_TEXT:
        return "The PDF has too much text to index."
    return "The PDF could not be read. It may be damaged."
