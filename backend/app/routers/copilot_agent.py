"""Copilot purchasing agent: start a run for an approved purchase request, read it, approve or reject it.

Every route answers 404 while the Copilot is off and needs ``copilot:agent``. Approving also needs ``po:create`` and
someone other than the person who started the run; the service checks both, with the request's visibility rules.
"""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Response, status

from app.copilot.checkpointer import get_checkpointer
from app.copilot.deps import CopilotSettings, require_copilot_enabled
from app.copilot.providers import CopilotProviders
from app.core.deps import DbSession, require_permission
from app.models.copilot import RUN_STATUSES
from app.models.user import User
from app.schemas.copilot_agent import AgentRunRead, DecisionRequest, StartRunRequest
from app.services import copilot_agent_service as agent

# One callable, used both as a route dependency and as the ``user`` parameter: FastAPI runs it once, and before the
# provider and checkpointer dependencies, so a caller who is not allowed never makes the server open a connection.
_require_agent = require_permission("copilot:agent")

router = APIRouter(
    prefix="/copilot/agent/runs",
    tags=["copilot"],
    dependencies=[Depends(require_copilot_enabled), Depends(_require_agent)],
)

RequireAgent = Annotated[User, Depends(_require_agent)]
# The LangGraph PostgreSQL saver, opened on first use; typed loosely so importing this module does not import langgraph.
Checkpointer = Annotated[Any, Depends(get_checkpointer)]
RunStatus = Annotated[str | None, Query(pattern="^(" + "|".join(RUN_STATUSES) + ")$")]


@router.get("", response_model=list[AgentRunRead])
async def list_runs(
    db: DbSession,
    user: RequireAgent,
    purchase_request_id: Annotated[int | None, Query(ge=1)] = None,
    run_status: RunStatus = None,
) -> list[AgentRunRead]:
    return await agent.list_runs(db, user, purchase_request_id=purchase_request_id, status_filter=run_status)


@router.post("", response_model=AgentRunRead, status_code=status.HTTP_201_CREATED)
async def start_run(
    payload: StartRunRequest,
    response: Response,
    db: DbSession,
    settings: CopilotSettings,
    providers: CopilotProviders,
    saver: Checkpointer,
    user: RequireAgent,
) -> AgentRunRead:
    run, created = await agent.start_run(db, providers, settings, saver, user, payload.purchase_request_id)
    if not created:
        response.status_code = status.HTTP_200_OK
    return run


@router.get("/{run_id}", response_model=AgentRunRead)
async def get_run(run_id: int, db: DbSession, user: RequireAgent) -> AgentRunRead:
    return await agent.get_run(db, user, run_id)


@router.post("/{run_id}/approve", response_model=AgentRunRead)
async def approve_run(
    run_id: int,
    payload: DecisionRequest,
    db: DbSession,
    settings: CopilotSettings,
    providers: CopilotProviders,
    saver: Checkpointer,
    user: RequireAgent,
) -> AgentRunRead:
    return await agent.approve_run(db, providers, settings, saver, user, run_id, payload.comment)


@router.post("/{run_id}/reject", response_model=AgentRunRead)
async def reject_run(
    run_id: int,
    payload: DecisionRequest,
    db: DbSession,
    settings: CopilotSettings,
    providers: CopilotProviders,
    saver: Checkpointer,
    user: RequireAgent,
) -> AgentRunRead:
    return await agent.reject_run(db, providers, settings, saver, user, run_id, payload.comment)
