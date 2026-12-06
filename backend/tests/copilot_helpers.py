"""Synthetic files and fixtures for the Copilot tests. Nothing here is real data: every contract is invented."""

from app.copilot.synthetic_pdf import make_pdf

__all__ = ["ACME_CONTRACT_PAGES", "BOLT_PRICE_LIST", "make_pdf"]


ACME_CONTRACT_PAGES = [
    "Supply agreement between Northwind Traders and Acme Industrial. Term: 24 months from signature.",
    "Payment terms are net 45 days from the invoice date. Late payment carries interest at 1.5 percent per month.",
    "Delivery lead time is 10 working days. Orders above 5000 units ship free of charge to the main warehouse.",
]
BOLT_PRICE_LIST = (
    "Bolt Fasteners price list. Hex bolt M8 costs 0.12 per unit. Hex bolt M10 costs 0.19 per unit. "
    "Volume discount of 8 percent applies above 10000 units. Prices are valid until the end of the year."
)
