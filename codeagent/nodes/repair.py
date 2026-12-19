"""Diagnose (deterministic classification + LLM judgement) and Fix (patch one file, keep a diff)."""
from __future__ import annotations

import hashlib
import re

from ..context import Context
from ..models import Diagnosis, DiagnosisJudgement, ExecResult, Finding, Spec
from ..prompts import DIAGNOSE_SYSTEM, FIX_SYSTEM, diagnose_user, fix_user, format_findings
from ..quality import is_weakened, make_diff
from ..state import AgentState
from .common import evidence_text


def _classify(result: ExecResult, syntax_issue: dict | None, blocking: list[Finding], feedback: str) -> str:
    """Cheap, deterministic classification done in code, not by the LLM."""
    if feedback:
        return "human_feedback"
    text = result.combined
    collection_syntax = "ERROR collecting" in text and re.search(r"^E\s+(SyntaxError|IndentationError)", text, re.M)
    if syntax_issue or collection_syntax:  # a handled-and-re-raised SyntaxError in a traceback is NOT a syntax failure
        return "syntax"
    if result.timed_out:
        return "timeout"
    if result.passed and blocking:
        return "security"
    exceptions = re.findall(r"^E\s+(\w+(?:Error|Exception))", result.combined, re.M)
    if any(name != "AssertionError" for name in exceptions):
        return "runtime"
    return "assertion"


def diagnose(state: AgentState, ctx: Context) -> dict:
    spec = Spec.model_validate(state["spec"])
    result = ExecResult.model_validate(state["exec_result"])
    blocking = [Finding.model_validate(f) for f in state.get("blocking", [])]
    syntax_issue = state.get("syntax_issue")
    feedback = state.get("human_feedback", "")
    category = _classify(result, syntax_issue, blocking, feedback)

    if category == "syntax" and syntax_issue:  # precise error: no LLM call needed
        diagnosis = Diagnosis(
            category="syntax", root_cause=syntax_issue["message"],
            fix_target="tests" if syntax_issue["file"] == "test_solution.py" else "code",
            fix_hint="Fix the syntax error at the reported line without changing behaviour.",
        )
    elif category == "security":  # tests pass; findings are precise: no LLM call needed
        diagnosis = Diagnosis(
            category="security",
            root_cause="Tests pass but the security scan reports blocking findings:\n" + format_findings(blocking),
            fix_target="code",
            fix_hint="Replace each flagged construct with a safe equivalent that keeps all tests passing.",
        )
    else:
        if category == "human_feedback":
            evidence = f"Human reviewer feedback (overrides the spec where they conflict):\n{feedback}"
        else:
            evidence = evidence_text(result, syntax_issue, format_findings(blocking), bool(blocking))
        judgement = ctx.llm.complete_json(
            DIAGNOSE_SYSTEM, diagnose_user(spec, state["code"], state["tests"], category, evidence),
            DiagnosisJudgement,
        )
        target = judgement.fix_target
        if target == "tests" and category != "human_feedback" and (
            not ctx.settings.allow_test_fixes or state.get("test_edits", 0) >= ctx.settings.max_test_edits
        ):
            target = "code"  # test-edit budget exhausted: the code must adapt
        diagnosis = Diagnosis(
            category=category, root_cause=judgement.root_cause,
            fix_target=target, fix_hint=judgement.fix_hint,
        )

    signature_raw = "|".join(
        [diagnosis.category, *sorted(result.failed_tests), *sorted(f"{f.test_id}:{f.line}" for f in blocking)]
    )
    signature = hashlib.sha1(signature_raw.encode()).hexdigest()[:10]
    return {
        "diagnosis": diagnosis.model_dump(),
        "failure_signature": signature,
        "repeated_failure": signature == state.get("failure_signature"),
        "human_feedback": "",
    }


def fix(state: AgentState, ctx: Context) -> dict:
    spec = Spec.model_validate(state["spec"])
    diagnosis = Diagnosis.model_validate(state["diagnosis"])
    result = ExecResult.model_validate(state["exec_result"])
    blocking = [Finding.model_validate(f) for f in state.get("blocking", [])]
    target = diagnosis.fix_target
    key, other_key = ("code", "tests") if target == "code" else ("tests", "code")
    old = state[key]

    if diagnosis.category == "human_feedback":
        evidence = f"Human reviewer feedback:\n{diagnosis.root_cause}"
    else:
        evidence = evidence_text(result, state.get("syntax_issue"), format_findings(blocking), bool(blocking))
    new = ctx.llm.complete_code(
        FIX_SYSTEM,
        fix_user(spec, diagnosis, target, old, state[other_key], evidence, state.get("repeated_failure", False)),
    )

    update: dict = {}
    rejected = None
    if target == "tests":
        rejected = is_weakened(old, new)
        if rejected:
            new = old  # guard: refuse to weaken the test suite
        else:
            update["test_edits"] = state.get("test_edits", 0) + 1
    update[key] = new

    entry = {
        "type": "fix", "cycle": state.get("cycle", 0), "attempt": state.get("attempt", 0),
        "target": target, "category": diagnosis.category, "root_cause": diagnosis.root_cause,
        "diff": make_diff(old, new, "solution.py" if target == "code" else "test_solution.py"),
        "rejected_reason": rejected,
    }
    update["history"] = list(state.get("history", [])) + [entry]
    return update
