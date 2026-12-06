"""add the Procurement Copilot tables: documents, usage log and agent runs

Revision ID: b7d2f4a6c8e0
Revises: c4e6a8b0d2f1
Create Date: 2026-12-06 09:00:00.000000

Purely additive: three new tables and their indexes. Nothing existing is altered, dropped or rewritten, so the
downgrade only removes what this revision added. The LangGraph checkpoint tables are not here: the library creates
and versions them itself (see docs/copilot/ADR-001-copilot-architecture.md).
"""

from collections.abc import Sequence
from datetime import datetime

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "b7d2f4a6c8e0"
down_revision: str | None = "c4e6a8b0d2f1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OPEN_RUNS = "status IN ('running', 'awaiting_approval')"


def _created_at() -> sa.Column[datetime]:
    return sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now())


def _updated_at() -> sa.Column[datetime]:
    return sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now())


def upgrade() -> None:
    op.create_table(
        "copilot_documents",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("supplier_id", sa.Integer(), sa.ForeignKey("suppliers.id")),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("filename", sa.String(255), nullable=False),
        sa.Column("content_type", sa.String(100), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False, unique=True),
        sa.Column("storage_key", sa.String(255), nullable=False, unique=True),
        sa.Column("required_permission", sa.String(50)),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("page_count", sa.Integer()),
        sa.Column("chunk_count", sa.Integer(), nullable=False),
        sa.Column("embedding_model", sa.String(100)),
        sa.Column("error_message", sa.String(300)),
        sa.Column("uploaded_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        _created_at(),
        _updated_at(),
        sa.Column("indexed_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("size_bytes > 0", name="ck_copilot_documents_size_positive"),
        sa.CheckConstraint("status IN ('pending', 'indexing', 'ready', 'failed')", name="ck_copilot_documents_status"),
        sa.CheckConstraint("attempts >= 0 AND chunk_count >= 0", name="ck_copilot_documents_counts"),
    )
    op.create_index("ix_copilot_documents_supplier_id", "copilot_documents", ["supplier_id"])
    op.create_index("ix_copilot_documents_uploaded_by", "copilot_documents", ["uploaded_by"])
    op.create_index("ix_copilot_documents_status", "copilot_documents", ["status"])

    op.create_table(
        "copilot_usage",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("model_id", sa.String(100), nullable=False),
        sa.Column("input_tokens", sa.Integer(), nullable=False),
        sa.Column("output_tokens", sa.Integer(), nullable=False),
        sa.Column("latency_ms", sa.Integer(), nullable=False),
        sa.Column("estimated_cost_usd", sa.Numeric(14, 6)),
        sa.Column("succeeded", sa.Boolean(), nullable=False),
        _created_at(),
        sa.CheckConstraint("kind IN ('ask', 'agent_run', 'ingest')", name="ck_copilot_usage_kind"),
    )
    op.create_index("ix_copilot_usage_user_kind_created", "copilot_usage", ["user_id", "kind", "created_at"])
    op.create_index("ix_copilot_usage_created_at", "copilot_usage", ["created_at"])

    op.create_table(
        "copilot_agent_runs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("purchase_request_id", sa.Integer(), sa.ForeignKey("purchase_requests.id"), nullable=False),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("thread_id", sa.String(36), nullable=False, unique=True),
        sa.Column("recommendation", postgresql.JSONB(astext_type=sa.Text())),  # type: ignore[no-untyped-call]
        sa.Column("recommendation_hash", sa.String(64)),
        sa.Column("decided_by", sa.Integer(), sa.ForeignKey("users.id")),
        sa.Column("decided_at", sa.DateTime(timezone=True)),
        sa.Column("decision_comment", sa.String(1000)),
        sa.Column("purchase_order_ids", postgresql.JSONB(astext_type=sa.Text())),  # type: ignore[no-untyped-call]
        sa.Column("error_message", sa.String(300)),
        _created_at(),
        _updated_at(),
        sa.CheckConstraint(
            "status IN ('running', 'awaiting_approval', 'approved', 'rejected', 'failed')",
            name="ck_copilot_agent_runs_status",
        ),
    )
    op.create_index("ix_copilot_agent_runs_purchase_request_id", "copilot_agent_runs", ["purchase_request_id"])
    op.create_index("ix_copilot_agent_runs_created_by", "copilot_agent_runs", ["created_by"])
    op.create_index("ix_copilot_agent_runs_decided_by", "copilot_agent_runs", ["decided_by"])
    op.create_index(
        "uq_copilot_agent_runs_open_request",
        "copilot_agent_runs",
        ["purchase_request_id"],
        unique=True,
        postgresql_where=sa.text(OPEN_RUNS),
    )


def downgrade() -> None:
    op.drop_table("copilot_agent_runs")
    op.drop_table("copilot_usage")
    op.drop_table("copilot_documents")
