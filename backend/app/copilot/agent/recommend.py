"""The recommendation, computed in code.

The rule is fixed and explainable: for each line the cheapest current contract price wins, a tie goes to the shorter
lead time and then to the lower supplier id; a line with no contract price keeps the request's own estimate and its
named or usual supplier. Totals are summed from per-line amounts rounded like every other document, and the budget
figures come from the budget metric. A model never touches any of this: ``Explanation`` is prose written afterwards.
"""

import hashlib
import json
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.copilot.agent.facts import LineFacts, Option, RequestFacts, load_facts
from app.copilot.agent.models import BudgetCheck, ProposedLine, ProposedOrder, Recommendation
from app.core.money import quantize_money
from app.models.purchase_request import PurchaseRequest
from app.services import metrics_service
from app.services.company_settings_service import get_company_settings
from app.services.po_pricing import to_base_amount

MAX_ORDERS = 20  # what one conversion request accepts
NO_LEAD_TIME = 10**6
DESCRIPTION_CHARS = 60


def _preference(option: Option) -> tuple[Decimal, int, int]:
    return (
        option.unit_price,
        NO_LEAD_TIME if option.lead_time_days is None else option.lead_time_days,
        option.supplier_id,
    )


def _reason(chosen: Option, option_count: int) -> str:
    if chosen.source == "estimate":
        return "No current contract price in this currency; the request's own estimate is used with its supplier."
    if option_count == 1:
        return "The only supplier with a current contract price."
    return f"Lowest of {option_count} current contract prices; a tie goes to the shorter lead time."


def _proposed_line(line: LineFacts, product_id: int, chosen: Option, minor_units: int) -> ProposedLine:
    return ProposedLine(
        line_id=line.line_id,
        product_id=product_id,
        description=line.description,
        quantity=line.quantity,
        unit_price=chosen.unit_price,
        line_total=quantize_money(Decimal(line.quantity) * chosen.unit_price, minor_units),
        price_source=chosen.source,
        catalog_item_id=chosen.catalog_item_id,
        lead_time_days=chosen.lead_time_days,
        reason=_reason(chosen, len(line.options)),
    )


def choose_orders(facts: RequestFacts) -> tuple[list[ProposedOrder], list[str]]:
    """One proposed order per chosen supplier, and the reasons any line could not be placed."""
    issues: list[str] = []
    grouped: dict[int, tuple[str, list[ProposedLine]]] = {}
    for number, line in enumerate(facts.lines, start=1):
        label = f"Line {number} ({line.description[:DESCRIPTION_CHARS]})"
        if line.product_id is None:
            issues.append(f"{label} has no product yet, so it cannot be ordered automatically.")
            continue
        if not line.options:
            issues.append(
                f"{label} has no supplier with a current contract price in {facts.currency_code}, "
                "and none is named on the line or the product."
            )
            continue
        chosen = min(line.options, key=_preference)
        proposed = _proposed_line(line, line.product_id, chosen, facts.minor_units)
        grouped.setdefault(chosen.supplier_id, (chosen.supplier_name, []))[1].append(proposed)
    orders = [
        ProposedOrder(
            supplier_id=supplier_id,
            supplier_name=name,
            lines=lines,
            total=sum((ln.line_total for ln in lines), Decimal(0)),
        )
        for supplier_id, (name, lines) in sorted(grouped.items())
    ]
    if len(orders) > MAX_ORDERS:
        issues.append(
            f"The request would need {len(orders)} purchase orders; at most {MAX_ORDERS} can be created at once."
        )
    return orders, issues


async def check_budget(db: AsyncSession, facts: RequestFacts, total: Decimal) -> BudgetCheck:
    """Does the proposed total fit the cost centre's remaining budget? The approval engine compares the same way."""
    settings = await get_company_settings(db)
    base = settings.base_currency_code
    if facts.cost_centre_id is None:
        return BudgetCheck(status="no_cost_centre", base_currency_code=base)
    try:
        proposed = await to_base_amount(db, total, facts.currency_code)
    except HTTPException as error:
        return BudgetCheck(status="unknown", base_currency_code=base, note=str(error.detail))
    context = metrics_service.MetricsContext.from_settings(settings)
    positions = await metrics_service.budget_positions(db, context, context.fiscal_year, facts.cost_centre_id)
    if not positions:
        return BudgetCheck(
            status="no_budget", base_currency_code=base, fiscal_year=context.fiscal_year, proposed_total=proposed
        )
    position = positions[0]
    return BudgetCheck(
        status="over" if proposed > position.remaining else "ok",
        base_currency_code=base,
        fiscal_year=position.fiscal_year,
        cost_centre_name=position.cost_centre_name,
        remaining=position.remaining,
        proposed_total=proposed,
    )


async def build_recommendation(db: AsyncSession, request: PurchaseRequest) -> Recommendation:
    """The recommendation for an approved request, from the database as it is now."""
    facts = await load_facts(db, request)
    orders, issues = choose_orders(facts)
    total = sum((order.total for order in orders), Decimal(0))
    estimated = quantize_money(facts.estimated_total, facts.minor_units)
    return Recommendation(
        request_number=facts.request_number,
        currency_code=facts.currency_code,
        orders=orders,
        total=total,
        estimated_total=estimated,
        saving=metrics_service.recommendation_saving(estimated, total, bool(orders)),
        budget=await check_budget(db, facts, total),
        issues=issues,
    )


def _plain(amount: Decimal) -> str:
    return format(amount.normalize(), "f")


def recommendation_hash(recommendation: Recommendation) -> str:
    """A fingerprint of what an approval would order: suppliers, lines, quantities, prices, the budget verdict and the
    open issues. If it differs when someone approves, the situation changed and the run must be redone."""
    material = {
        "currency": recommendation.currency_code,
        "issues": recommendation.issues,
        "budget": recommendation.budget.status,
        "orders": [
            [order.supplier_id, [[ln.line_id, ln.product_id, ln.quantity, _plain(ln.unit_price)] for ln in order.lines]]
            for order in recommendation.orders
        ],
    }
    return hashlib.sha256(json.dumps(material, sort_keys=True).encode()).hexdigest()
