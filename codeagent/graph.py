"""LangGraph wiring. The two routing functions below are the decision logic of the agent."""
from __future__ import annotations

from langgraph.graph import END, START, StateGraph

from .context import Context
from .nodes import NODES
from .state import AgentState


def _bind(fn, ctx: Context):
    def node(state: AgentState) -> dict:
        return fn(state, ctx)

    node.__name__ = fn.__name__
    return node


def route_after_verify(require_approval: bool):
    def route(state: AgentState) -> str:
        status = state["status"]
        if status == "PASSED":
            return "human_review" if require_approval else "report"
        if status == "running":
            return "diagnose"  # failed, attempts left
        return "report"  # FAILED_MAX_ATTEMPTS

    return route


def route_after_review(state: AgentState) -> str:
    return "diagnose" if state["status"] == "running" else "report"


def build_graph(ctx: Context, checkpointer=None):
    graph = StateGraph(AgentState)
    for name, fn in NODES.items():
        graph.add_node(name, _bind(fn, ctx))

    graph.add_edge(START, "analyze")
    graph.add_edge("analyze", "generate_tests")
    graph.add_edge("generate_tests", "generate_code")
    graph.add_edge("generate_code", "verify")
    graph.add_conditional_edges(
        "verify",
        route_after_verify(ctx.settings.require_approval),
        {"diagnose": "diagnose", "human_review": "human_review", "report": "report"},
    )
    graph.add_edge("diagnose", "fix")
    graph.add_edge("fix", "verify")
    graph.add_conditional_edges(
        "human_review", route_after_review, {"diagnose": "diagnose", "report": "report"}
    )
    graph.add_edge("report", END)
    return graph.compile(checkpointer=checkpointer)
