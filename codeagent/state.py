"""LangGraph state. Values are JSON-compatible (dicts, lists, str, int) so checkpoints and run.json stay simple."""
from __future__ import annotations

import time
from typing import TypedDict

from .config import Settings


class AgentState(TypedDict, total=False):
    task: str
    spec: dict
    tests: str
    code: str
    first_code: str
    exec_result: dict
    syntax_issue: dict | None
    findings: list[dict]
    blocking: list[dict]
    diagnosis: dict
    failure_signature: str
    repeated_failure: bool
    attempt: int  # verification runs in the current cycle
    max_attempts: int
    cycle: int  # incremented each time a human asks for a revision
    test_edits: int
    review_rounds: int
    human_feedback: str
    history: list[dict]
    notes: list[str]
    status: str  # running | PASSED | FAILED_MAX_ATTEMPTS | REJECTED_BY_HUMAN
    started_at: float
    output_dir: str


def initial_state(task: str, settings: Settings) -> AgentState:
    return AgentState(
        task=task,
        attempt=0,
        max_attempts=settings.max_attempts,
        cycle=0,
        test_edits=0,
        review_rounds=0,
        human_feedback="",
        failure_signature="",
        repeated_failure=False,
        history=[],
        notes=[],
        status="running",
        started_at=time.time(),
    )
