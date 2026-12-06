"""How an agent run is shown to a person: the stored row, its request and what this viewer may do with it."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.copilot.agent.models import RunPayload
from app.core.deps import has_permission
from app.models.copilot import CopilotAgentRun
from app.models.purchase_request import PurchaseRequest
from app.models.user import User
from app.schemas.copilot_agent import AgentRunRead
from app.schemas.person import PersonRead

STATUS_AWAITING = "awaiting_approval"
APPROVE_PERMISSION = "po:create"


def can_approve(run: CopilotAgentRun, payload: RunPayload | None, viewer: User) -> bool:
    return (
        run.status == STATUS_AWAITING
        and payload is not None
        and payload.recommendation.can_order
        and run.created_by != viewer.id
        and has_permission(viewer, APPROVE_PERMISSION)
    )


async def person_of(db: AsyncSession, user_id: int | None) -> PersonRead | None:
    user = await db.get(User, user_id) if user_id is not None else None
    return PersonRead(id=user.id, full_name=user.full_name) if user is not None else None


async def to_read(
    db: AsyncSession, run: CopilotAgentRun, request: PurchaseRequest, viewer: User, *, already_open: bool = False
) -> AgentRunRead:
    payload = RunPayload.model_validate(run.recommendation) if run.recommendation else None
    creator = await person_of(db, run.created_by)
    assert creator is not None  # noqa: S101 - created_by is a foreign key to users
    return AgentRunRead(
        id=run.id,
        purchase_request_id=run.purchase_request_id,
        request_number=request.request_number,
        request_title=request.title,
        status=run.status,
        recommendation=payload.recommendation if payload else None,
        explanation=payload.explanation if payload else None,
        created_by=creator,
        decided_by=await person_of(db, run.decided_by),
        decided_at=run.decided_at,
        decision_comment=run.decision_comment,
        purchase_order_ids=run.purchase_order_ids or [],
        error_message=run.error_message,
        created_at=run.created_at,
        can_approve=can_approve(run, payload, viewer),
        already_open=already_open,
    )
