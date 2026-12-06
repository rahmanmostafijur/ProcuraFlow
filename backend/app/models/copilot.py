"""Procurement Copilot tables: uploaded documents, the usage log and the purchasing agent's runs.

Status values are plain strings guarded by check constraints, like the other document tables, so a migration never
has to alter a database enum. No document text and no question text is stored here: the text lives in the file store
and the vector store, and a question is never kept.
"""

from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

DOCUMENT_STATUSES = ("pending", "indexing", "ready", "failed")
RUN_STATUSES = ("running", "awaiting_approval", "approved", "rejected", "failed")
OPEN_RUN_STATUSES = ("running", "awaiting_approval")
USAGE_KINDS = ("ask", "agent_run", "ingest")


def _in_list(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(value) for value in values)})"


class CopilotDocument(Base):
    """A PDF or text file that the Copilot reads, with where it is in indexing. The content hash is unique, so the
    same file is stored and embedded once."""

    __tablename__ = "copilot_documents"
    __table_args__ = (
        CheckConstraint("size_bytes > 0", name="ck_copilot_documents_size_positive"),
        CheckConstraint(_in_list("status", DOCUMENT_STATUSES), name="ck_copilot_documents_status"),
        CheckConstraint("attempts >= 0 AND chunk_count >= 0", name="ck_copilot_documents_counts"),
        Index("ix_copilot_documents_status", "status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    supplier_id: Mapped[int | None] = mapped_column(ForeignKey("suppliers.id"), index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    content_type: Mapped[str] = mapped_column(String(100), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    storage_key: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    # Fixed at upload. Empty: anyone with the Copilot may read it; otherwise only holders of this permission.
    required_permission: Mapped[str | None] = mapped_column(String(50))
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    page_count: Mapped[int | None] = mapped_column(Integer)
    chunk_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    embedding_model: Mapped[str | None] = mapped_column(String(100))
    # A short, safe reason shown to the uploader; never the provider's raw message.
    error_message: Mapped[str | None] = mapped_column(String(300))
    uploaded_by: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    indexed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CopilotUsage(Base):
    """One row per call that used a provider: who, what kind, which model, tokens, how long, what it probably cost.

    It is the basis of the per-user rate limits and of the cost report. It holds no text and no personal data beyond
    the user id."""

    __tablename__ = "copilot_usage"
    __table_args__ = (
        CheckConstraint(_in_list("kind", USAGE_KINDS), name="ck_copilot_usage_kind"),
        Index("ix_copilot_usage_user_kind_created", "user_id", "kind", "created_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    model_id: Mapped[str] = mapped_column(String(100), nullable=False)
    input_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # Null when no prices are configured: the cost is then unknown, not zero.
    estimated_cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(14, 6))
    succeeded: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)


class CopilotAgentRun(Base):
    """One run of the purchasing agent for a purchase request. The status here, not the graph's, decides whether a
    recommendation can still be approved; the graph's own state is kept by the LangGraph checkpointer under
    ``thread_id``."""

    __tablename__ = "copilot_agent_runs"
    __table_args__ = (
        CheckConstraint(_in_list("status", RUN_STATUSES), name="ck_copilot_agent_runs_status"),
        # A request has at most one run that is still open, so starting twice returns the same run.
        Index(
            "uq_copilot_agent_runs_open_request",
            "purchase_request_id",
            unique=True,
            postgresql_where=text(_in_list("status", OPEN_RUN_STATUSES)),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    purchase_request_id: Mapped[int] = mapped_column(ForeignKey("purchase_requests.id"), nullable=False, index=True)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="running")
    thread_id: Mapped[str] = mapped_column(String(36), unique=True, nullable=False)
    # Amounts inside are decimal strings computed from the database; see app/copilot/agent/.
    recommendation: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    recommendation_hash: Mapped[str | None] = mapped_column(String(64))
    decided_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), index=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_comment: Mapped[str | None] = mapped_column(String(1000))
    purchase_order_ids: Mapped[list[int] | None] = mapped_column(JSONB)
    error_message: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
