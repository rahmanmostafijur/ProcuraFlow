"""Builds PDFs with a real text layer from plain text. Used by the tests and by the evaluation script to turn the
invented contracts into the files the ingestion pipeline reads; it never touches real documents."""

import io
import textwrap

from reportlab.pdfgen import canvas

PAGE_TOP = 800
LINE_HEIGHT = 14
WRAP_COLUMNS = 90


def make_pdf(pages: list[str], *, password: str | None = None) -> bytes:
    """A PDF with a real text layer, one entry of ``pages`` per page ("" gives a page with no text at all)."""
    buffer = io.BytesIO()
    document = canvas.Canvas(buffer, encrypt=password) if password else canvas.Canvas(buffer)
    for page_text in pages:
        y = PAGE_TOP
        for line in textwrap.wrap(page_text, WRAP_COLUMNS):
            document.drawString(50, y, line)
            y -= LINE_HEIGHT
        document.showPage()
    document.save()
    return buffer.getvalue()
