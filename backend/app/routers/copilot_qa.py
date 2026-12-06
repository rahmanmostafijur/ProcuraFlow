"""Copilot question answering. Answers 404 while the Copilot is off; needs ``copilot:ask``."""

from typing import Annotated

from fastapi import APIRouter, Depends

from app.copilot.deps import CopilotSettings, require_copilot_enabled
from app.copilot.providers import CopilotProviders
from app.core.deps import DbSession, require_permission
from app.models.user import User
from app.schemas.copilot import AnswerRead, AskRequest
from app.services import copilot_qa_service

router = APIRouter(prefix="/copilot", tags=["copilot"], dependencies=[Depends(require_copilot_enabled)])

RequireAsk = Annotated[User, Depends(require_permission("copilot:ask"))]


@router.post("/ask", response_model=AnswerRead)
async def ask_question(
    payload: AskRequest, db: DbSession, settings: CopilotSettings, providers: CopilotProviders, user: RequireAsk
) -> AnswerRead:
    return await copilot_qa_service.ask(db, providers, settings, user, payload.question)
