"""Shapes of the agent's recommendation.

Every amount is a ``Decimal`` in code and a decimal string in JSON (``model_dump(mode="json")``), computed from the
database by ``recommend.py``. No field here is ever filled from a model's text except ``Explanation.text``, which is
prose and sets no figure.
"""

from decimal import Decimal
from typing import Literal

from pydantic import BaseModel

from app.schemas.copilot import CitationRead

PriceSource = Literal["catalog", "estimate"]
BudgetStatus = Literal["ok", "over", "no_budget", "no_cost_centre", "unknown"]
ExplanationSource = Literal["model", "template"]


class ProposedLine(BaseModel):
    line_id: int
    product_id: int
    description: str
    quantity: int
    unit_price: Decimal
    line_total: Decimal
    price_source: PriceSource
    catalog_item_id: int | None
    lead_time_days: int | None
    # Why this supplier and price, worked out by the rule in recommend.py.
    reason: str


class ProposedOrder(BaseModel):
    supplier_id: int
    supplier_name: str
    lines: list[ProposedLine]
    total: Decimal


class BudgetCheck(BaseModel):
    status: BudgetStatus
    base_currency_code: str
    fiscal_year: int | None = None
    cost_centre_name: str | None = None
    # Both in the base currency, from the budget metric; None when the status is not "ok" or "over".
    remaining: Decimal | None = None
    proposed_total: Decimal | None = None
    note: str | None = None


class Recommendation(BaseModel):
    request_number: str
    currency_code: str
    orders: list[ProposedOrder]
    total: Decimal
    estimated_total: Decimal
    # Estimate minus proposed total in the request currency; negative when the proposal costs more.
    saving: Decimal
    budget: BudgetCheck
    # Reasons the agent cannot propose orders for the whole request; when there are any, nothing can be approved.
    issues: list[str]

    @property
    def can_order(self) -> bool:
        return bool(self.orders) and not self.issues


class Explanation(BaseModel):
    text: str
    source: ExplanationSource
    citations: list[CitationRead]


class RunPayload(BaseModel):
    """What a run keeps for the approver, in ``copilot_agent_runs.recommendation``."""

    recommendation: Recommendation
    explanation: Explanation
