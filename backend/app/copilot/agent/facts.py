"""Facts the agent reads from the database, through the existing models and services.

Nothing here calls a provider. For each request line it finds the suppliers that could fill it: current contract
prices in the request's currency first, and only when there are none the supplier named on the line or the product's
usual supplier at the request's own estimate.
"""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.copilot.agent.models import PriceSource
from app.core.clock import today_in
from app.models.catalog import CatalogItem
from app.models.currency import Currency
from app.models.product import Product
from app.models.purchase_request import PurchaseRequest, PurchaseRequestLine
from app.models.supplier import Supplier
from app.services.catalog_service import is_current
from app.services.company_settings_service import get_company_settings


@dataclass(frozen=True)
class Option:
    """One supplier who could fill a line, at a price."""

    supplier_id: int
    supplier_name: str
    unit_price: Decimal
    lead_time_days: int | None
    catalog_item_id: int | None
    source: PriceSource


@dataclass(frozen=True)
class LineFacts:
    line_id: int
    description: str
    quantity: int
    product_id: int | None
    estimated_unit_price: Decimal
    options: tuple[Option, ...]


@dataclass(frozen=True)
class RequestFacts:
    request_id: int
    request_number: str
    currency_code: str
    minor_units: int
    estimated_total: Decimal
    cost_centre_id: int | None
    lines: tuple[LineFacts, ...]


async def _product_id_of(db: AsyncSession, line: PurchaseRequestLine) -> int | None:
    if line.product_id is not None:
        return line.product_id
    if line.catalog_item_id is None:
        return None
    item = await db.get(CatalogItem, line.catalog_item_id)
    return item.product_id if item is not None else None


async def _current_catalog_options(
    db: AsyncSession, product_ids: set[int], currency_code: str, today: date
) -> dict[int, list[Option]]:
    rows = await db.scalars(
        select(CatalogItem)
        .options(selectinload(CatalogItem.supplier))
        .where(CatalogItem.product_id.in_(product_ids), CatalogItem.currency_code == currency_code)
    )
    options: dict[int, list[Option]] = {}
    for item in rows:
        if not is_current(item, today) or not item.supplier.is_active:
            continue
        options.setdefault(item.product_id, []).append(
            Option(
                supplier_id=item.supplier_id,
                supplier_name=item.supplier.name,
                unit_price=item.contract_price,
                lead_time_days=item.lead_time_days,
                catalog_item_id=item.id,
                source="catalog",
            )
        )
    return options


async def _fallback_option(db: AsyncSession, line: PurchaseRequestLine, product_id: int) -> Option | None:
    """The supplier on the line, else the product's usual supplier, at the line's own estimated price."""
    supplier_id = line.supplier_id
    if supplier_id is None:
        product = await db.get(Product, product_id)
        supplier_id = product.supplier_id if product is not None else None
    supplier = await db.get(Supplier, supplier_id) if supplier_id is not None else None
    if supplier is None or not supplier.is_active:
        return None
    return Option(
        supplier_id=supplier.id,
        supplier_name=supplier.name,
        unit_price=line.estimated_unit_price,
        lead_time_days=None,
        catalog_item_id=None,
        source="estimate",
    )


async def load_facts(db: AsyncSession, request: PurchaseRequest) -> RequestFacts:
    """The request and, per line, who could supply it. ``request`` must have its lines loaded."""
    settings = await get_company_settings(db)
    today = today_in(settings.timezone)
    currency = await db.get(Currency, request.currency_code)
    minor_units = currency.minor_units if currency is not None else 2
    # A line already turned into an order cannot be ordered again, so it is neither proposed nor estimated.
    open_lines = [line for line in request.lines if line.converted_po_id is None]
    product_ids = {pid for line in open_lines if (pid := await _product_id_of(db, line)) is not None}
    catalog = await _current_catalog_options(db, product_ids, request.currency_code, today) if product_ids else {}

    lines = []
    for line in open_lines:
        product_id = await _product_id_of(db, line)
        options: list[Option] = []
        if product_id is not None:
            options = list(catalog.get(product_id, []))
            if not options and (fallback := await _fallback_option(db, line, product_id)) is not None:
                options = [fallback]
        lines.append(
            LineFacts(
                line_id=line.id,
                description=line.description,
                quantity=line.quantity,
                product_id=product_id,
                estimated_unit_price=line.estimated_unit_price,
                options=tuple(options),
            )
        )
    return RequestFacts(
        request_id=request.id,
        request_number=request.request_number,
        currency_code=request.currency_code,
        minor_units=minor_units,
        estimated_total=sum((line.line_total for line in open_lines), Decimal(0)),
        cost_centre_id=request.cost_centre_id,
        lines=tuple(lines),
    )
