"""Nodes that create artifacts: analyze (spec), generate_tests, generate_code."""
from __future__ import annotations

from ..context import Context
from ..models import Spec
from ..prompts import (
    ANALYZE_SYSTEM, CODE_SYSTEM, SECURE_ADDENDUM, TESTS_SYSTEM,
    analyze_user, code_user, tests_user,
)
from ..quality import test_names, validate_code, validate_tests
from ..state import AgentState


def analyze(state: AgentState, ctx: Context) -> dict:
    spec = ctx.llm.complete_json(ANALYZE_SYSTEM, analyze_user(state["task"]), Spec)
    return {"spec": spec.model_dump()}


def generate_tests(state: AgentState, ctx: Context) -> dict:
    """Separate LLM call that sees ONLY the spec, so tests cannot mirror bugs of the solution."""
    spec = Spec.model_validate(state["spec"])
    tests, problems = "", None
    for _ in range(3):
        tests = ctx.llm.complete_code(TESTS_SYSTEM, tests_user(spec, tests or None, problems))
        problems = validate_tests(tests, spec.entrypoints)
        if not problems:
            break
    notes = list(state.get("notes", []))
    if problems:
        notes.append("Generated tests still have quality issues: " + "; ".join(problems))
    return {"tests": tests, "notes": notes}


def generate_code(state: AgentState, ctx: Context) -> dict:
    spec = Spec.model_validate(state["spec"])
    system = CODE_SYSTEM + (SECURE_ADDENDUM if ctx.settings.secure_prompting else "")
    names = test_names(state["tests"])
    notes = list(state.get("notes", []))
    code, problems = "", None
    for _ in range(3):  # re-ask on empty / entrypoint-less replies without using a repair attempt
        code = ctx.llm.complete_code(system, code_user(spec, names, code, problems))
        if ctx.llm.last_finish_reason == "length":
            note = "The model output was cut off (finish_reason=length): raise LLM_MAX_TOKENS."
            if note not in notes:
                notes.append(note)
        problems = validate_code(code, spec.entrypoints)
        if not problems:
            break
    if problems:
        notes.append("Generated code still has problems: " + "; ".join(problems))
    return {"code": code, "first_code": code, "notes": notes}
