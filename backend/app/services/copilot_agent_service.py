"""Agent runs: start one for an approved purchase request, then approve or reject its recommendation.

The run row's status decides what can still happen; the LangGraph state under its thread id is only the agent's
working memory. Approving locks the row, re-derives the recommendation from the database, refuses if anything it
would order has changed, marks the run approved and lets the graph create the draft orders, all in the one
transaction that ``convert_request`` commits. A second approval finds the run already approved and gets 409.
"""

import logging
import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.copilot.agent.models import RunPayload
from app.copilot.agent.recommend import build_recommendation, recommendation_hash
from app.copilot.interfaces import TokenUsage
from app.copilot.providers import Providers
from app.core.config import Settings
from app.core.deps import has_permission
from app.models.copilot import OPEN_RUN_STATUSES, CopilotAgentRun
from app.models.enums import PurchaseRequestStatus
from app.models.purchase_request import PurchaseRequest, PurchaseRequestLine
from app.models.role import Role
from app.models.user import User
from app.schemas.copilot_agent import AgentRunRead
from app.schemas.person import PersonRead
from app.services import copilot_usage_service as usage
from app.services.audit_service import record_audit_event
from app.services.purchase_request_service import READ_ALL_PERMISSION, get_request

if TYPE_CHECKING:
    from langchain_core.runnables import RunnableConfig
    from langgraph.graph.state import CompiledStateGraph

    from app.copilot.agent.graph import AgentContext, AgentState

logger = logging.getLogger(__name__)

KIND_AGENT_RUN = "agent_run"
STATUS_RUNNING = "running"
STATUS_AWAITING = "awaiting_approval"
LIST_LIMIT = 100
APPROVE_PERMISSION = "po:create"
# A run is prepared within a minute or two; one still 'running' after this is orphaned (the process died).
STALE_RUNNING = timedelta(minutes=10)

MSG_RUN_FAILED = "The recommendation could not be prepared. Try again in a moment."
MSG_RUN_ORPHANED = "This recommendation was never finished (the server stopped while preparing it). Start a new run."
MSG_PRICES_CHANGED = (
    "Prices, suppliers, the budget or the lines still to order changed after this recommendation was made. "
    "Start a new run."
)
MSG_ORDERS_FAILED = "The purchase orders could not be created. Nothing was changed; try again or ask for help."


def _error(code: int, message: str) -> HTTPException:
    return HTTPException(status_code=code, detail=message)


# LangGraph and LangChain take about two seconds to import, so they are loaded when the first agent call needs them and
# an installation with the Copilot off never pays for them.


def _config_for(run_id: int, thread_id: str) -> "RunnableConfig":
    return {"configurable": {"thread_id": thread_id}, "metadata": {"run_id": run_id}}


def _decision(*, approved: bool, user: User, comment: str | None) -> dict[str, Any]:
    """What the paused graph is resumed with."""
    return {"approved": approved, "user_id": user.id, "comment": comment}


async def _continue_graph(
    saver: Any, run: CopilotAgentRun, context: "AgentContext", decision: dict[str, Any]
) -> dict[str, Any]:
    """Give the paused graph a person's decision and run it to its end.

    Normally the graph waits inside ``await_approval`` and is resumed. If an earlier approval was recorded and then
    failed while creating the orders, the graph waits at ``create_orders`` instead and no interrupt is pending, so the
    new decision replaces the old one and the graph carries on from there.
    """
    from langgraph.types import Command  # noqa: PLC0415

    graph = _graph(saver)
    config = _config_for(run.id, run.thread_id)
    snapshot = await graph.aget_state(config)
    if "create_orders" in snapshot.next:
        await graph.aupdate_state(config, {"decision": decision}, as_node="await_approval")
        values: dict[str, Any] = await graph.ainvoke(None, config, context=context)
    else:
        values = await graph.ainvoke(Command(resume=decision), config, context=context)
    return values


def _graph(saver: Any) -> "CompiledStateGraph[AgentState, AgentContext, AgentState, AgentState]":
    from app.copilot.agent.graph import build_graph  # noqa: PLC0415

    return build_graph(saver)


def _context(db: AsyncSession, providers: Providers, settings: Settings, actor: User) -> "AgentContext":
    from app.copilot.agent.graph import AgentContext  # noqa: PLC0415

    return AgentContext(db=db, providers=providers, settings=settings, actor=actor)


def _can_approve(run: CopilotAgentRun, payload: RunPayload | None, viewer: User) -> bool:
    return (
        run.status == STATUS_AWAITING
        and payload is not None
        and payload.recommendation.can_order
        and run.created_by != viewer.id
        and has_permission(viewer, APPROVE_PERMISSION)
    )


async def _person(db: AsyncSession, user_id: int | None) -> PersonRead | None:
    user = await db.get(User, user_id) if user_id is not None else None
    return PersonRead(id=user.id, full_name=user.full_name) if user is not None else None


async def _to_read(
    db: AsyncSession, run: CopilotAgentRun, request: PurchaseRequest, viewer: User, *, already_open: bool = False
) -> AgentRunRead:
    payload = RunPayload.model_validate(run.recommendation) if run.recommendation else None
    creator = await _person(db, run.created_by)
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
        decided_by=await _person(db, run.decided_by),
        decided_at=run.decided_at,
        decision_comment=run.decision_comment,
        purchase_order_ids=run.purchase_order_ids or [],
        error_message=run.error_message,
        created_at=run.created_at,
        can_approve=_can_approve(run, payload, viewer),
        already_open=already_open,
    )


async def _ordered_by(db: AsyncSession, request_id: int) -> set[int]:
    """The purchase orders the request's lines have been converted into so far."""
    rows = await db.scalars(
        select(PurchaseRequestLine.converted_po_id).where(
            PurchaseRequestLine.request_id == request_id, PurchaseRequestLine.converted_po_id.is_not(None)
        )
    )
    return {order_id for order_id in rows if order_id is not None}


def _is_orphaned(run: CopilotAgentRun) -> bool:
    return run.status == STATUS_RUNNING and datetime.now(UTC) - run.updated_at > STALE_RUNNING


async def _open_run(db: AsyncSession, request_id: int) -> CopilotAgentRun | None:
    run: CopilotAgentRun | None = await db.scalar(
        select(CopilotAgentRun).where(
            CopilotAgentRun.purchase_request_id == request_id, CopilotAgentRun.status.in_(OPEN_RUN_STATUSES)
        )
    )
    return run


async def _load_run(
    db: AsyncSession, run_id: int, user: User, *, for_update: bool = False
) -> tuple[CopilotAgentRun, PurchaseRequest]:
    """The run and its request, or 404 when either does not exist or the user may not see the request."""
    stmt = select(CopilotAgentRun).where(CopilotAgentRun.id == run_id)
    if for_update:
        stmt = stmt.with_for_update()
    run = await db.scalar(stmt.execution_options(populate_existing=True))
    if run is None:
        raise _error(status.HTTP_404_NOT_FOUND, "Agent run not found")
    request = await get_request(db, run.purchase_request_id, user)
    return run, request


async def get_run(db: AsyncSession, user: User, run_id: int) -> AgentRunRead:
    run, request = await _load_run(db, run_id, user)
    return await _to_read(db, run, request, user)


async def list_runs(
    db: AsyncSession, user: User, *, purchase_request_id: int | None, status_filter: str | None
) -> list[AgentRunRead]:
    """Newest first. People who see every request see every run; others see runs they started or on their requests."""
    stmt = (
        select(CopilotAgentRun, PurchaseRequest)
        .join(PurchaseRequest, PurchaseRequest.id == CopilotAgentRun.purchase_request_id)
        .order_by(CopilotAgentRun.created_at.desc(), CopilotAgentRun.id.desc())
        .limit(LIST_LIMIT)
    )
    if not has_permission(user, READ_ALL_PERMISSION):
        stmt = stmt.where((CopilotAgentRun.created_by == user.id) | (PurchaseRequest.requester_id == user.id))
    if purchase_request_id is not None:
        stmt = stmt.where(CopilotAgentRun.purchase_request_id == purchase_request_id)
    if status_filter is not None:
        stmt = stmt.where(CopilotAgentRun.status == status_filter)
    rows = (await db.execute(stmt)).all()
    return [await _to_read(db, run, request, user) for run, request in rows]


async def _fresh_user(db: AsyncSession, user_id: int) -> User:
    """The user again, with the role and permissions loaded. A rollback expires every object of the session, and an
    expired attribute cannot be read in async code, so anything that runs after a rollback starts from here."""
    stmt = (
        select(User)
        .options(selectinload(User.role).selectinload(Role.permissions))
        .where(User.id == user_id)
        .execution_options(populate_existing=True)
    )
    return (await db.execute(stmt)).scalar_one()


async def _fail_run(db: AsyncSession, run_id: int, actor_id: int, message: str, action: str = "failed") -> None:
    """Mark a run failed in a fresh transaction (the failed one has been rolled back)."""
    run = await db.get(CopilotAgentRun, run_id, populate_existing=True)
    if run is None:
        return
    run.status = "failed"
    run.error_message = message
    await record_audit_event(
        db,
        user_id=actor_id,
        action=f"copilot_agent_run_{action}",
        entity_type="copilot_agent_run",
        entity_id=run.id,
        extra_data={"reason": message},
    )
    await db.commit()


async def start_run(
    db: AsyncSession, providers: Providers, settings: Settings, saver: Any, user: User, request_id: int
) -> tuple[AgentRunRead, bool]:
    """Start the agent for an approved request. Returns the run and whether it is new: a request has at most one open
    run, and starting again returns it."""
    request = await get_request(db, request_id, user)
    if request.status != PurchaseRequestStatus.APPROVED:
        raise _error(
            status.HTTP_409_CONFLICT, f"Only an approved request can be ordered; this one is '{request.status.value}'"
        )
    user_id = user.id
    existing = await _open_run(db, request_id)
    if existing is not None and _is_orphaned(existing):
        await _fail_run(db, existing.id, user_id, MSG_RUN_ORPHANED, action="expired")
        existing = None
    if existing is not None:
        return await _to_read(db, existing, request, user, already_open=True), False
    await usage.enforce_rate_limit(db, settings, user_id, KIND_AGENT_RUN)

    run = CopilotAgentRun(
        purchase_request_id=request_id, created_by=user_id, status=STATUS_RUNNING, thread_id=str(uuid.uuid4())
    )
    db.add(run)
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        raced = await _open_run(db, request_id)
        if raced is None:
            raise
        user = await _fresh_user(db, user_id)
        request = await get_request(db, request_id, user)
        return await _to_read(db, raced, request, user, already_open=True), False
    await record_audit_event(
        db,
        user_id=user_id,
        action="copilot_agent_run_started",
        entity_type="copilot_agent_run",
        entity_id=run.id,
        extra_data={"purchase_request_id": request_id},
    )
    run_id, thread_id = run.id, run.thread_id
    await db.commit()
    await _prepare_recommendation(db, providers, settings, saver, user, run_id, thread_id, request_id)
    # The preparation may have rolled back, which expires the user and the request; read them again.
    user = await _fresh_user(db, user_id)
    run, request = await _load_run(db, run_id, user)
    return await _to_read(db, run, request, user), True


async def _prepare_recommendation(
    db: AsyncSession,
    providers: Providers,
    settings: Settings,
    saver: Any,
    user: User,
    run_id: int,
    thread_id: str,
    request_id: int,
) -> None:
    """Run the graph up to the human decision and store what it found; any failure ends the run as failed."""
    started = time.perf_counter()
    user_id = user.id
    context = _context(db, providers, settings, user)
    try:
        values = await _graph(saver).ainvoke(
            {"run_id": run_id, "request_id": request_id}, _config_for(run_id, thread_id), context=context
        )
        payload = RunPayload.model_validate(
            {"recommendation": values["recommendation"], "explanation": values["explanation"]}
        )
    except HTTPException as error:
        await db.rollback()
        await _fail_run(db, run_id, user_id, str(error.detail))
        return
    except Exception:
        logger.exception("copilot agent run %s failed while preparing a recommendation", run_id)
        await db.rollback()
        await _fail_run(db, run_id, user_id, MSG_RUN_FAILED)
        return

    telemetry = values.get("telemetry", {})
    run = await db.get(CopilotAgentRun, run_id, populate_existing=True)
    assert run is not None  # noqa: S101 - it was committed above
    run.status = STATUS_AWAITING
    run.recommendation = payload.model_dump(mode="json")
    run.recommendation_hash = values["recommendation_hash"]
    usage.record_usage(
        db,
        settings,
        user_id=user_id,
        kind=KIND_AGENT_RUN,
        model_id=str(telemetry.get("model_id", providers.chat.model_id)),
        chat=TokenUsage(telemetry.get("chat_input_tokens", 0), telemetry.get("chat_output_tokens", 0)),
        embedding_tokens=telemetry.get("embedding_tokens", 0),
        latency_ms=int((time.perf_counter() - started) * 1000),
        succeeded=not telemetry.get("failed", False),
    )
    await record_audit_event(
        db,
        user_id=user_id,
        action="copilot_agent_run_recommended",
        entity_type="copilot_agent_run",
        entity_id=run_id,
        extra_data={
            "orders": len(payload.recommendation.orders),
            "can_order": payload.recommendation.can_order,
            "explanation_source": payload.explanation.source,
        },
    )
    await db.commit()


async def approve_run(
    db: AsyncSession,
    providers: Providers,
    settings: Settings,
    saver: Any,
    user: User,
    run_id: int,
    comment: str | None,
) -> AgentRunRead:
    run, request = await _load_run(db, run_id, user, for_update=True)
    if run.status != STATUS_AWAITING:
        raise _error(status.HTTP_409_CONFLICT, f"This run is '{run.status}', so it cannot be approved")
    if run.created_by == user.id:
        raise _error(status.HTTP_403_FORBIDDEN, "You cannot approve a recommendation you asked for")
    if not has_permission(user, APPROVE_PERMISSION):
        raise _error(status.HTTP_403_FORBIDDEN, "You need permission to create purchase orders to approve this")
    payload = RunPayload.model_validate(run.recommendation)
    if not payload.recommendation.can_order:
        raise _error(status.HTTP_409_CONFLICT, "This recommendation cannot be ordered; reject it and fix the request")

    fresh = await build_recommendation(db, request)
    if recommendation_hash(fresh) != run.recommendation_hash:
        run.status = "failed"
        run.error_message = MSG_PRICES_CHANGED
        await record_audit_event(
            db,
            user_id=user.id,
            action="copilot_agent_run_stale",
            entity_type="copilot_agent_run",
            entity_id=run.id,
            extra_data={"reason": "recommendation changed before approval"},
        )
        await db.commit()
        raise _error(status.HTTP_409_CONFLICT, MSG_PRICES_CHANGED)

    run.status = "approved"
    run.decided_by = user.id
    run.decided_at = datetime.now(UTC)
    run.decision_comment = comment or None
    await record_audit_event(
        db,
        user_id=user.id,
        action="copilot_agent_run_approved",
        entity_type="copilot_agent_run",
        entity_id=run.id,
        extra_data={"purchase_request_id": run.purchase_request_id},
    )
    await db.flush()
    user_id, run_id = user.id, run.id
    order_ids = await _resume_and_order(db, providers, settings, saver, user, run, comment)
    # A failure inside rolled back and expired everything; read the person, the run and the request again.
    user = await _fresh_user(db, user_id)
    run, request = await _load_run(db, run_id, user)
    run.purchase_order_ids = order_ids
    await db.commit()
    return await _to_read(db, run, request, user)


async def _resume_and_order(
    db: AsyncSession,
    providers: Providers,
    settings: Settings,
    saver: Any,
    user: User,
    run: CopilotAgentRun,
    comment: str | None,
) -> list[int]:
    """Resume the graph with the approval; its last node creates the draft orders and commits this transaction."""
    run_id, request_id = run.id, run.purchase_request_id
    already_ordered = await _ordered_by(db, request_id)
    context = _context(db, providers, settings, user)
    try:
        result = await _continue_graph(saver, run, context, _decision(approved=True, user=user, comment=comment))
    except HTTPException:
        await db.rollback()
        raise
    except Exception as error:
        logger.exception("copilot agent run %s could not create the purchase orders", run_id)
        await db.rollback()
        # The conversion commits on its own. If it got that far, the orders exist and the run is already approved:
        # report them instead of claiming that nothing happened.
        stored = await db.get(CopilotAgentRun, run_id, populate_existing=True)
        if stored is not None and stored.status == "approved":
            return sorted(await _ordered_by(db, request_id) - already_ordered)
        raise _error(status.HTTP_502_BAD_GATEWAY, MSG_ORDERS_FAILED) from error
    order_ids: list[int] = result["purchase_order_ids"]
    return order_ids


async def reject_run(
    db: AsyncSession,
    providers: Providers,
    settings: Settings,
    saver: Any,
    user: User,
    run_id: int,
    comment: str | None,
) -> AgentRunRead:
    run, request = await _load_run(db, run_id, user, for_update=True)
    if run.status != STATUS_AWAITING:
        raise _error(status.HTTP_409_CONFLICT, f"This run is '{run.status}', so it cannot be rejected")
    run.status = "rejected"
    run.decided_by = user.id
    run.decided_at = datetime.now(UTC)
    run.decision_comment = comment or None
    await record_audit_event(
        db,
        user_id=user.id,
        action="copilot_agent_run_rejected",
        entity_type="copilot_agent_run",
        entity_id=run.id,
        extra_data={"purchase_request_id": run.purchase_request_id},
    )
    await db.commit()
    await _finish_graph(db, providers, settings, saver, user, run, comment)
    return await _to_read(db, run, request, user)


async def _finish_graph(
    db: AsyncSession,
    providers: Providers,
    settings: Settings,
    saver: Any,
    user: User,
    run: CopilotAgentRun,
    comment: str | None,
) -> None:
    """Let the graph end cleanly after a rejection. The rejection already stands, so a failure here is only logged."""
    context = _context(db, providers, settings, user)
    try:
        await _continue_graph(saver, run, context, _decision(approved=False, user=user, comment=comment))
    except Exception:
        logger.warning("copilot agent run %s: the graph could not be closed after the rejection", run.id, exc_info=True)
