"""Human-in-the-loop checkpoint using LangGraph's interrupt()."""
from __future__ import annotations

from langgraph.types import interrupt

from ..context import Context
from ..quality import make_diff
from ..state import AgentState


def human_review(state: AgentState, ctx: Context) -> dict:
    payload = {
        "code": state["code"],
        "tests": state["tests"],
        "diff_from_first_draft": make_diff(state.get("first_code", ""), state["code"], "solution.py"),
        "exec_result": state["exec_result"],
        "findings": state.get("findings", []),
        "history": state.get("history", []),
        "review_round": state.get("review_rounds", 0) + 1,
    }
    decision = interrupt(payload)  # the graph pauses here until resumed with a decision dict
    action = (decision or {}).get("action", "approve")
    feedback = ((decision or {}).get("feedback") or "").strip()
    rounds = state.get("review_rounds", 0)

    if action == "approve":
        return {"status": "PASSED"}
    if action == "revise" and feedback and rounds < ctx.settings.max_review_rounds:
        return {
            "status": "running", "human_feedback": feedback, "review_rounds": rounds + 1,
            "attempt": 0, "cycle": state.get("cycle", 0) + 1, "test_edits": 0,
            "failure_signature": "", "repeated_failure": False,
        }
    return {"status": "REJECTED_BY_HUMAN"}
