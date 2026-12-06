"""Reading the text of a PDF. This file is also run as a child process: ``python -I pdf_worker.py MAX_PAGES MAX_CHARS``
reads the PDF from standard input and writes one line of JSON to standard output.

It imports only ``pypdf`` and the standard library, so it starts quickly and can run with ``-I`` (no user site, no
current directory on the path). The server runs it with a time limit and kills it when the limit passes, which is the
only way to stop a parser stuck on a hostile file; it also gets a memory ceiling where the operating system has one.

Output is either ``{"pages": [[1, "text"], ...]}`` or ``{"refused": CODE, "detail": N}``. A refusal carries a code,
never the parser's own message, which may quote the file.
"""

import importlib
import io
import json
import sys

ENCRYPTED = "encrypted"
TOO_MANY_PAGES = "pages"
TOO_MUCH_TEXT = "text"
UNREADABLE = "unreadable"
MEMORY_CEILING_BYTES = 1024 * 1024 * 1024


class PdfRefusedError(Exception):
    def __init__(self, code: str, detail: int = 0) -> None:
        super().__init__(code)
        self.code = code
        self.detail = detail


def read_pdf_pages(data: bytes, max_pages: int, max_characters: int) -> list[tuple[int, str]]:
    """The text of each page that has any, with its page number from 1. Raises PdfRefusedError."""
    from pypdf import PdfReader  # noqa: PLC0415 - the module is cheap to import until a PDF is actually read

    try:
        reader = PdfReader(io.BytesIO(data), strict=False)
        if reader.is_encrypted and not reader.decrypt(""):
            raise PdfRefusedError(ENCRYPTED)
        page_total = len(reader.pages)
        if page_total > max_pages:
            raise PdfRefusedError(TOO_MANY_PAGES, page_total)
        pages: list[tuple[int, str]] = []
        characters = 0
        for number, page in enumerate(reader.pages, start=1):
            text = page.extract_text() or ""
            characters += len(text)
            if characters > max_characters:
                raise PdfRefusedError(TOO_MUCH_TEXT)
            if text.strip():
                pages.append((number, text))
    except PdfRefusedError:
        raise
    except Exception as error:  # a damaged or hostile PDF can fail in many ways inside the parser
        raise PdfRefusedError(UNREADABLE) from error
    return pages


def _limit_memory() -> None:
    """Cap the process's address space where the platform has ``resource`` (Linux, macOS); Windows has none."""
    try:
        resource = importlib.import_module("resource")
        resource.setrlimit(resource.RLIMIT_AS, (MEMORY_CEILING_BYTES, MEMORY_CEILING_BYTES))
    except (ImportError, ValueError, OSError):
        return


def main(argv: list[str]) -> int:
    _limit_memory()
    max_pages, max_characters = int(argv[1]), int(argv[2])
    data = sys.stdin.buffer.read()
    try:
        result: dict[str, object] = {"pages": read_pdf_pages(data, max_pages, max_characters)}
    except PdfRefusedError as refusal:
        result = {"refused": refusal.code, "detail": refusal.detail}
    sys.stdout.write(json.dumps(result))
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
