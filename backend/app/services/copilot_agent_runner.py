"""Driving the LangGraph agent from the service layer: its config, context, resume and decision payload.

LangGraph and LangChain take about two seconds to import, so they are loaded when the first agent call needs them and
an installation with the Copilot off never pays for them.
"""

from typing import TYPE_CHECKING, Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.copilot.providers import Providers
from app.core.config import Settings
from app.models.copilot import CopilotAgentRun
from app.models.user import User

if TYPE_CHECKING:
    from langchain_core.runnables import RunnableConfig
    from langgraph.graph.state import CompiledStateGraph

    from app.copilot.agent.graph import AgentContext, AgentState


def config_for(run_id: int, thread_id: str) -> "RunnableConfig":
    return {"configurable": {"thread_id": thread_id}, "metadata": {"run_id": run_id}}


def make_decision(*, approved: bool, user: User, comment: str | None) -> dict[str, Any]:
    """What the paused graph is resumed with."""
    return {"approved": approved, "user_id": user.id, "comment": comment}


async def continue_graph(
    saver: Any, run: CopilotAgentRun, context: "AgentContext", decision: dict[str, Any]
) -> dict[str, Any]:
    """Give the paused graph a person's decision and run it to its end.

    Normally the graph waits inside ``await_approval`` and is resumed. If an earlier approval was recorded and then
    failed while creating the orders, the graph waits at ``create_orders`` instead and no interrupt is pending, so the
    new decision replaces the old one and the graph carries on from there.
    """
    from langgraph.types import Command  # noqa: PLC0415

    graph = compiled_graph(saver)
    config = config_for(run.id, run.thread_id)
    snapshot = await graph.aget_state(config)
    if "create_orders" in snapshot.next:
        await graph.aupdate_state(config, {"decision": decision}, as_node="await_approval")
        values: dict[str, Any] = await graph.ainvoke(None, config, context=context)
    else:
        values = await graph.ainvoke(Command(resume=decision), config, context=context)
    return values


def compiled_graph(saver: Any) -> "CompiledStateGraph[AgentState, AgentContext, AgentState, AgentState]":
    from app.copilot.agent.graph import build_graph  # noqa: PLC0415

    return build_graph(saver)


def make_context(db: AsyncSession, providers: Providers, settings: Settings, actor: User) -> "AgentContext":
    from app.copilot.agent.graph import AgentContext  # noqa: PLC0415

    return AgentContext(db=db, providers=providers, settings=settings, actor=actor)
