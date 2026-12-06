"""Request and response shapes of the Copilot API. Amounts, where they appear, are decimal strings."""

from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.schemas.person import PersonRead

MAX_QUESTION_CHARS_HARD = 4000


class CopilotDocumentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    filename: str
    supplier_id: int | None
    supplier_name: str | None
    required_permission: str | None
    status: str
    error_message: str | None
    size_bytes: int
    page_count: int | None
    chunk_count: int
    uploaded_by: PersonRead
    created_at: datetime
    indexed_at: datetime | None
    # Whether Retry is currently offered: the document failed, or has been "indexing" for too long to be alive.
    can_retry: bool
    # True when the same file had already been uploaded: the existing record is returned and nothing new is stored.
    already_uploaded: bool = False


class AskRequest(BaseModel):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=MAX_QUESTION_CHARS_HARD)]


class CitationRead(BaseModel):
    document_id: int
    title: str
    filename: str
    page: int | None
    snippet: str
    score: float = Field(description="Cosine similarity of the passage to the question, 0 to 1")


class AnswerRead(BaseModel):
    answer: str
    # False when the Copilot does not know: nothing relevant was found, or no answer could be tied to a source.
    grounded: bool
    citations: list[CitationRead]


class CopilotStatusRead(BaseModel):
    """What the signed-in person can do with the Copilot, so the app shows only what will work."""

    enabled: bool
    can_ask: bool
    can_manage_documents: bool
    can_run_agent: bool
    can_approve_agent: bool
