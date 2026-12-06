"""Copilot question answering. Answers 404 while the Copilot is off; needs ``copilot:ask``."""

from typing import Annotated

from fastapi import APIRouter, Depends

from app.copilot.deps import CopilotSettings, require_copilot_enabled
from app.copilot.providers import CopilotProviders
from app.core.deps import CurrentUser, DbSession, has_permission, require_permission
from app.models.user import User
from app.schemas.copilot import AnswerRead, AskRequest, CopilotStatusRead
from app.services import copilot_qa_service

# Checked before the provider dependencies are built (see copilot_agent.py).
_require_ask = require_permission("copilot:ask")

router = APIRouter(
    prefix="/copilot", tags=["copilot"], dependencies=[Depends(require_copilot_enabled), Depends(_require_ask)]
)

RequireAsk = Annotated[User, Depends(_require_ask)]

# Not behind the on/off switch: it is how the app learns the Copilot is off. Supplier accounts are refused by
# ``CurrentUser`` like everywhere else.
status_router = APIRouter(prefix="/copilot", tags=["copilot"])


@status_router.get("/status", response_model=CopilotStatusRead)
async def copilot_status(settings: CopilotSettings, user: CurrentUser) -> CopilotStatusRead:
    enabled = settings.copilot_enabled
    can_run_agent = enabled and has_permission(user, "copilot:agent")
    return CopilotStatusRead(
        enabled=enabled,
        can_ask=enabled and has_permission(user, "copilot:ask"),
        can_manage_documents=enabled and has_permission(user, "copilot:documents"),
        can_run_agent=can_run_agent,
        can_approve_agent=can_run_agent and has_permission(user, "po:create"),
    )


@router.post("/ask", response_model=AnswerRead)
async def ask_question(
    payload: AskRequest, db: DbSession, settings: CopilotSettings, providers: CopilotProviders, user: RequireAsk
) -> AnswerRead:
    return await copilot_qa_service.ask(db, providers, settings, user, payload.question)
