"""The Copilot usage log and the per-user rate limits.

One row per call that used a provider: who, what kind, which model, tokens, latency and an estimated cost. Rows hold no
document text, no question text and nothing about the user beyond their id; the log line written next to each row has
no user id at all. The limits are counted from the same table, so every instance shares them and a restart resets
nothing.
"""

import logging
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.copilot.interfaces import TokenUsage
from app.core.config import Settings
from app.models.copilot import CopilotUsage

logger = logging.getLogger(__name__)

TOKENS_PER_PRICE_UNIT = Decimal(1000)
COST_PLACES = Decimal("0.000001")
ASK_WINDOW = timedelta(hours=1)
AGENT_WINDOW = timedelta(days=1)
# What a reserved row says until the call it was reserved for has finished and settled it. A row that stays like this
# belongs to a call that never got to report (the process died), and it keeps counting against the allowance.
PENDING_MODEL_ID = "pending"
_LOCK_SQL = text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))")


async def lock_user_kind(db: AsyncSession, kind: str, user_id: int) -> None:
    """Wait until no other transaction holds this user's lock for this kind of call; hold it until this transaction
    ends. Two requests that count and then add would otherwise both see room for one more."""
    await db.execute(_LOCK_SQL, {"key": f"copilot:{kind}:{user_id}"})


def estimate_cost(settings: Settings, *, chat: TokenUsage | None = None, embedding_tokens: int = 0) -> Decimal | None:
    """The cost in US dollars from the configured per-1,000-token prices, or None when a price that is needed is not
    set (an unknown cost is not recorded as zero)."""
    total = Decimal(0)
    if chat is not None and (chat.input_tokens or chat.output_tokens):
        if settings.copilot_price_chat_input_per_1k is None or settings.copilot_price_chat_output_per_1k is None:
            return None
        total += settings.copilot_price_chat_input_per_1k * chat.input_tokens / TOKENS_PER_PRICE_UNIT
        total += settings.copilot_price_chat_output_per_1k * chat.output_tokens / TOKENS_PER_PRICE_UNIT
    if embedding_tokens:
        if settings.copilot_price_embed_per_1k is None:
            return None
        total += settings.copilot_price_embed_per_1k * embedding_tokens / TOKENS_PER_PRICE_UNIT
    return total.quantize(COST_PLACES)


def record_usage(  # noqa: PLR0913 - one row has this many facts
    db: AsyncSession,
    settings: Settings,
    *,
    user_id: int,
    kind: str,
    model_id: str,
    chat: TokenUsage | None = None,
    embedding_tokens: int = 0,
    latency_ms: int,
    succeeded: bool,
    reservation: CopilotUsage | None = None,
) -> CopilotUsage:
    """Write what a call used into the session (the caller commits it together with the rest of the request's work).

    A call that reserved its allowance first passes that row as ``reservation`` and it is filled in; otherwise a new
    row is added."""
    cost = estimate_cost(settings, chat=chat, embedding_tokens=embedding_tokens)
    input_tokens = (chat.input_tokens if chat else 0) + embedding_tokens
    output_tokens = chat.output_tokens if chat else 0
    row = reservation or CopilotUsage(user_id=user_id, kind=kind)
    row.model_id = model_id[:100]
    row.input_tokens = input_tokens
    row.output_tokens = output_tokens
    row.latency_ms = latency_ms
    row.estimated_cost_usd = cost
    row.succeeded = succeeded
    if reservation is None:
        db.add(row)
    logger.info(
        "copilot usage kind=%s model=%s input_tokens=%s output_tokens=%s latency_ms=%s cost_usd=%s ok=%s",
        kind,
        model_id,
        input_tokens,
        output_tokens,
        latency_ms,
        "unknown" if cost is None else cost,
        succeeded,
    )
    return row


async def reserve_allowance(db: AsyncSession, settings: Settings, user_id: int, kind: str) -> CopilotUsage:
    """Use one unit of the user's allowance for this kind of call, or refuse with 429 and a Retry-After.

    Checking and counting are one step: the user's lock is taken first and the row that counts is added before the lock
    is released (when the caller commits), so requests sent at the same instant are let in one at a time and cannot
    all pass. The returned row says ``pending`` until ``record_usage`` settles it with what the call actually used; a
    call that fails or never finishes still counts."""
    limit, window = (
        (settings.copilot_agent_limit_per_day, AGENT_WINDOW)
        if kind == "agent_run"
        else (settings.copilot_ask_limit_per_hour, ASK_WINDOW)
    )
    await lock_user_kind(db, kind, user_id)
    now = datetime.now(UTC)
    row = (
        await db.execute(
            select(func.count(), func.min(CopilotUsage.created_at)).where(
                CopilotUsage.user_id == user_id, CopilotUsage.kind == kind, CopilotUsage.created_at >= now - window
            )
        )
    ).one()
    used, oldest = row
    if used >= limit and oldest is not None:
        wait = max(1, int((oldest + window - now).total_seconds()) + 1)
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"You have used your Copilot allowance ({limit} per {'day' if kind == 'agent_run' else 'hour'}). "
            "Try again later.",
            headers={"Retry-After": str(wait)},
        )
    reservation = CopilotUsage(user_id=user_id, kind=kind, model_id=PENDING_MODEL_ID, latency_ms=0, succeeded=False)
    db.add(reservation)
    await db.flush()
    return reservation
