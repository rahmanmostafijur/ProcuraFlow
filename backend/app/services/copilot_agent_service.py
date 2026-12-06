"""Agent runs: start one for an approved purchase request, then approve or reject its recommendation.

The run row's status decides what can still happen; the LangGraph state under its thread id is only the agent's
working memory. Approving locks the row, re-derives the recommendation from the database, refuses if anything it
would order has changed, marks the run approved and lets the graph create the draft orders, all in the one
transaction that ``convert_request`` commits. A second approval finds the run already approved and gets 409.
"""

import logging
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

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
from app.models.copilot import OPEN_RUN_STATUSES, CopilotAgentRun, CopilotUsage
from app.models.enums import PurchaseRequestStatus
from app.models.purchase_request import PurchaseRequest, PurchaseRequestLine
from app.models.role import Role
from app.models.user import User
from app.schemas.copilot_agent import AgentRunRead
from app.services import copilot_usage_service as usage
from app.services.audit_service import record_audit_event
from app.services.copilot_agent_runner import (
    compiled_graph,
    config_for,
    continue_graph,
    make_context,
    make_decision,
)
from app.services.copilot_agent_views import APPROVE_PERMISSION, STATUS_AWAITING, to_read
from app.services.purchase_request_service import READ_ALL_PERMISSION, get_request

logger = logging.getLogger(__name__)

KIND_AGENT_RUN = "agent_run"
STATUS_RUNNING = "running"
LIST_LIMIT = 100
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
    return await to_read(db, run, request, user)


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
    return [await to_read(db, run, request, user) for run, request in rows]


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


@dataclass(frozen=True)
class RunTicket:
    """What the first graph step needs to know about the run just created and the allowance it used."""

    run_id: int
    thread_id: str
    request_id: int
    reservation: CopilotUsage


async def _already_open(db: AsyncSession, run: CopilotAgentRun, user_id: int, request_id: int) -> AgentRunRead:
    """The open run of a request, for a caller whose own attempt to start one lost a race (a rollback expired their
    user and the request, so both are read again)."""
    user = await _fresh_user(db, user_id)
    request = await get_request(db, request_id, user)
    return await to_read(db, run, request, user, already_open=True)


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
        return await to_read(db, existing, request, user, already_open=True), False
    try:
        reservation = await usage.reserve_allowance(db, settings, user_id, KIND_AGENT_RUN)
    except HTTPException as refused:
        if refused.status_code != status.HTTP_429_TOO_MANY_REQUESTS:
            raise
        # A double click: the other request made the run (and used the last allowance) while this one waited for the
        # user's lock. Show that run rather than an error about a limit this request did not really use.
        await db.rollback()
        raced = await _open_run(db, request_id)
        if raced is None:
            raise
        return await _already_open(db, raced, user_id, request_id), False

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
        return await _already_open(db, raced, user_id, request_id), False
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
    ticket = RunTicket(run_id=run_id, thread_id=thread_id, request_id=request_id, reservation=reservation)
    await _prepare_recommendation(db, providers, settings, saver, user, ticket)
    # The preparation may have rolled back, which expires the user and the request; read them again.
    user = await _fresh_user(db, user_id)
    run, request = await _load_run(db, run_id, user)
    return await to_read(db, run, request, user), True


async def _prepare_recommendation(
    db: AsyncSession,
    providers: Providers,
    settings: Settings,
    saver: Any,
    user: User,
    ticket: RunTicket,
) -> None:
    """Run the graph up to the human decision and store what it found; any failure ends the run as failed. Either
    way the run's reserved allowance is settled, so a failed run still counts."""
    started = time.perf_counter()
    user_id = user.id
    run_id, reservation = ticket.run_id, ticket.reservation
    context = make_context(db, providers, settings, user)

    def settle(**facts: Any) -> None:
        usage.record_usage(
            db,
            settings,
            user_id=user_id,
            kind=KIND_AGENT_RUN,
            latency_ms=int((time.perf_counter() - started) * 1000),
            reservation=reservation,
            **facts,
        )

    try:
        values = await compiled_graph(saver).ainvoke(
            {"run_id": run_id, "request_id": ticket.request_id}, config_for(run_id, ticket.thread_id), context=context
        )
        payload = RunPayload.model_validate(
            {"recommendation": values["recommendation"], "explanation": values["explanation"]}
        )
    except HTTPException as error:
        await db.rollback()
        settle(model_id=providers.chat.model_id, succeeded=False)
        await _fail_run(db, run_id, user_id, str(error.detail))
        return
    except Exception:
        logger.exception("copilot agent run %s failed while preparing a recommendation", run_id)
        await db.rollback()
        settle(model_id=providers.chat.model_id, succeeded=False)
        await _fail_run(db, run_id, user_id, MSG_RUN_FAILED)
        return

    telemetry = values.get("telemetry", {})
    run = await db.get(CopilotAgentRun, run_id, populate_existing=True)
    assert run is not None  # noqa: S101 - it was committed above
    run.status = STATUS_AWAITING
    run.recommendation = payload.model_dump(mode="json")
    run.recommendation_hash = values["recommendation_hash"]
    settle(
        model_id=str(telemetry.get("model_id", providers.chat.model_id)),
        chat=TokenUsage(telemetry.get("chat_input_tokens", 0), telemetry.get("chat_output_tokens", 0)),
        embedding_tokens=telemetry.get("embedding_tokens", 0),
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
    return await to_read(db, run, request, user)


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
    context = make_context(db, providers, settings, user)
    try:
        result = await continue_graph(saver, run, context, make_decision(approved=True, user=user, comment=comment))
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
    if run.created_by != user.id and not has_permission(user, APPROVE_PERMISSION):
        # Seeing a request is not enough to cancel someone else's recommendation: the person who started it, or
        # someone who could approve it, may.
        raise _error(
            status.HTTP_403_FORBIDDEN,
            "Only the person who started this run, or someone who can create purchase orders, can reject it",
        )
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
    return await to_read(db, run, request, user)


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
    context = make_context(db, providers, settings, user)
    try:
        await continue_graph(saver, run, context, make_decision(approved=False, user=user, comment=comment))
    except Exception:
        logger.warning("copilot agent run %s: the graph could not be closed after the rejection", run.id, exc_info=True)
