"""Request and response shapes of the purchasing agent API. Amounts are decimal strings."""

from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints

from app.copilot.agent.models import Explanation, Recommendation
from app.schemas.person import PersonRead

Comment = Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)]


class StartRunRequest(BaseModel):
    purchase_request_id: int = Field(ge=1)


class DecisionRequest(BaseModel):
    comment: Comment | None = None


class AgentRunRead(BaseModel):
    id: int
    purchase_request_id: int
    request_number: str
    request_title: str
    status: str
    recommendation: Recommendation | None
    explanation: Explanation | None
    created_by: PersonRead
    decided_by: PersonRead | None
    decided_at: datetime | None
    decision_comment: str | None
    purchase_order_ids: list[int]
    error_message: str | None
    created_at: datetime
    # For the person asking: whether Approve is open to them (not the run's creator, holds po:create, orderable).
    can_approve: bool
    # True when starting returned a run that was already open for the request instead of a new one.
    already_open: bool = False
