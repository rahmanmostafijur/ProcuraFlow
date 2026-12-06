"""Synthetic files and fixtures for the Copilot tests. Nothing here is real data: every contract is invented."""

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


ACME_CONTRACT_PAGES = [
    "Supply agreement between Northwind Traders and Acme Industrial. Term: 24 months from signature.",
    "Payment terms are net 45 days from the invoice date. Late payment carries interest at 1.5 percent per month.",
    "Delivery lead time is 10 working days. Orders above 5000 units ship free of charge to the main warehouse.",
]
BOLT_PRICE_LIST = (
    "Bolt Fasteners price list. Hex bolt M8 costs 0.12 per unit. Hex bolt M10 costs 0.19 per unit. "
    "Volume discount of 8 percent applies above 10000 units. Prices are valid until the end of the year."
)
