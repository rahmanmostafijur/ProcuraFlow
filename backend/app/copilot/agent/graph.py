"""The LangGraph graph: gather -> explain -> wait for a human -> create draft orders.

Only the last node writes anything, and only after ``await_approval`` has been resumed with an approval that the
service checked first (permission, separation of duties, a fresh recommendation). The graph's state lives in the
PostgreSQL checkpointer under the run's thread id, so a restart between the recommendation and the decision loses
nothing. Nodes take the database session, providers and acting user from the run's context, which is never stored.

Document text reaches the graph only as fenced passages in the explanation prompt; nothing in a document can pick a
supplier, a price or a quantity, call a tool, or approve anything.
"""

import logging
from dataclasses import dataclass
from typing import Any, TypedDict

from fastapi import HTTPException, status
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.runtime import Runtime
from langgraph.types import interrupt
from sqlalchemy.ext.asyncio import AsyncSession

from app.copilot.agent.explain import explain
from app.copilot.agent.models import Recommendation
from app.copilot.agent.recommend import build_recommendation, recommendation_hash
from app.copilot.interfaces import PUBLIC_ACCESS, ProviderError, estimate_tokens, log_text
from app.copilot.providers import Providers
from app.copilot.text import SourcePassage
from app.core.config import Settings
from app.models.copilot import CopilotDocument
from app.models.enums import PurchaseRequestStatus
from app.models.user import User
from app.schemas.purchase_request import ConvertLine, ConvertOrder, ConvertRequest
from app.services.copilot_qa_service import retrieve_passages
from app.services.purchase_request_service import get_request
from app.services.request_conversion_service import convert_request

logger = logging.getLogger(__name__)

MAX_SUPPLIERS_RETRIEVED = 5
SUPPLIER_QUERY_TOPICS = "payment terms delivery lead time discounts penalties warranty"


@dataclass
class AgentContext:
    """Who and what a node may use during one invocation. ``actor`` is the person driving this step: the one who
    started the run, or later the one who approved it."""

    db: AsyncSession
    providers: Providers
    settings: Settings
    actor: User


class AgentState(TypedDict, total=False):
    run_id: int
    request_id: int
    recommendation: dict[str, Any]
    recommendation_hash: str
    explanation: dict[str, Any]
    telemetry: dict[str, Any]
    decision: dict[str, Any]
    purchase_order_ids: list[int]


def _conflict(message: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=message)


async def gather(state: AgentState, runtime: Runtime[AgentContext]) -> dict[str, Any]:
    context = runtime.context
    request = await get_request(context.db, state["request_id"], context.actor)
    if request.status != PurchaseRequestStatus.APPROVED:
        raise _conflict(f"Only an approved request can be ordered; this one is '{request.status.value}'")
    recommendation = await build_recommendation(context.db, request)
    return {
        "recommendation": recommendation.model_dump(mode="json"),
        "recommendation_hash": recommendation_hash(recommendation),
    }


async def _supplier_passages(context: AgentContext, recommendation: Recommendation) -> tuple[list[SourcePassage], int]:
    """Public passages from each chosen supplier's own documents, and the tokens the searches embedded."""
    found: dict[tuple[int, int | None, str], SourcePassage] = {}
    embedded = 0
    for order in recommendation.orders[:MAX_SUPPLIERS_RETRIEVED]:
        query = f"{order.supplier_name} {SUPPLIER_QUERY_TOPICS}"
        embedded += estimate_tokens(query)

        def own_public_document(document: CopilotDocument, supplier_id: int = order.supplier_id) -> bool:
            return document.required_permission is None and document.supplier_id == supplier_id

        for passage in await retrieve_passages(
            context.db,
            context.providers,
            context.settings,
            query,
            access=[PUBLIC_ACCESS],
            readable=own_public_document,
        ):
            found[(passage.document_id, passage.page, passage.text)] = passage
    ranked = sorted(found.values(), key=lambda passage: -passage.score)
    return ranked[: context.settings.copilot_top_k], embedded


async def write_explanation(state: AgentState, runtime: Runtime[AgentContext]) -> dict[str, Any]:
    context = runtime.context
    recommendation = Recommendation.model_validate(state["recommendation"])
    passages: list[SourcePassage] = []
    embedded = 0
    failed = False
    try:
        passages, embedded = await _supplier_passages(context, recommendation)
    except ProviderError as error:
        logger.warning("copilot agent retrieval failed: %s", log_text(error))
        failed = True
    outcome = await explain(
        recommendation, passages, context.providers.chat, context.settings.copilot_max_output_tokens
    )
    reply = outcome.reply
    telemetry = {
        "embedding_tokens": embedded,
        "chat_input_tokens": reply.usage.input_tokens if reply else 0,
        "chat_output_tokens": reply.usage.output_tokens if reply else 0,
        "model_id": reply.model_id if reply else context.providers.chat.model_id,
        "failed": failed or outcome.chat_failed,
    }
    return {"explanation": outcome.explanation.model_dump(mode="json"), "telemetry": telemetry}


async def await_approval(state: AgentState, runtime: Runtime[AgentContext]) -> dict[str, Any]:
    """Stop here until the service resumes the run with the person's decision."""
    decision = interrupt({"run_id": state["run_id"], "recommendation_hash": state["recommendation_hash"]})
    return {"decision": decision}


def _conversion_of(recommendation: Recommendation) -> ConvertRequest:
    return ConvertRequest(
        orders=[
            ConvertOrder(
                supplier_id=order.supplier_id,
                lines=[
                    ConvertLine(line_id=line.line_id, product_id=line.product_id, unit_price=line.unit_price)
                    for line in order.lines
                ],
            )
            for order in recommendation.orders
        ]
    )


async def create_orders(state: AgentState, runtime: Runtime[AgentContext]) -> dict[str, Any]:
    """The only write: the existing request-to-order conversion, as the approver, with the recommended prices."""
    context = runtime.context
    decision = state.get("decision") or {}
    if decision.get("approved") is not True or decision.get("user_id") != context.actor.id:
        raise _conflict("This run has not been approved by the person acting now")
    recommendation = Recommendation.model_validate(state["recommendation"])
    if not recommendation.can_order:
        raise _conflict("This recommendation cannot be ordered")
    order_ids = await convert_request(context.db, state["request_id"], _conversion_of(recommendation), context.actor)
    return {"purchase_order_ids": order_ids}


def route_after_approval(state: AgentState) -> str:
    return "create_orders" if (state.get("decision") or {}).get("approved") is True else END


def build_graph(
    checkpointer: BaseCheckpointSaver[Any],
) -> CompiledStateGraph[AgentState, AgentContext, AgentState, AgentState]:
    builder = StateGraph(AgentState, context_schema=AgentContext)
    builder.add_node("gather", gather)
    builder.add_node("write_explanation", write_explanation)
    builder.add_node("await_approval", await_approval)
    builder.add_node("create_orders", create_orders)
    builder.add_edge(START, "gather")
    builder.add_edge("gather", "write_explanation")
    builder.add_edge("write_explanation", "await_approval")
    builder.add_conditional_edges("await_approval", route_after_approval, ["create_orders", END])
    builder.add_edge("create_orders", END)
    return builder.compile(checkpointer=checkpointer)
