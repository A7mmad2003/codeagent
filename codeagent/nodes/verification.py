"""Verify node: syntax check, security scan, then tests in the sandbox. Decides pass / retry / give up."""
from __future__ import annotations

from ..context import Context
from ..models import ExecResult
from ..quality import check_syntax
from ..state import AgentState


def verify(state: AgentState, ctx: Context) -> dict:
    attempt = state.get("attempt", 0) + 1
    code, tests = state["code"], state["tests"]

    issue = check_syntax(code, "solution.py") or check_syntax(tests, "test_solution.py")
    findings, warnings = [], []
    if ctx.settings.security_enabled and not check_syntax(code, "solution.py"):
        for scanner in ctx.scanners:
            try:
                findings += scanner.scan(code)
            except Exception as exc:  # scanner failure must not crash the run
                warnings.append(f"{scanner.name} failed: {exc}")
    blocking = ctx.policy.blocking(findings)

    if issue:
        result = ExecResult(passed=False, exit_code=2, stderr=str(issue), backend="ast-precheck")
    else:
        result = ctx.runner.run_tests(code, tests)

    passed = result.passed and not blocking
    if passed:
        status = "PASSED"
    elif attempt >= state["max_attempts"]:
        status = "FAILED_MAX_ATTEMPTS"
    else:
        status = "running"

    entry = {
        "type": "verify", "cycle": state.get("cycle", 0), "attempt": attempt, "passed": passed,
        "tests_passed": result.passed_count, "tests_failed": result.failed_count,
        "failed_tests": result.failed_tests, "timed_out": result.timed_out,
        "syntax_error": str(issue) if issue else None,
        "findings": [f.model_dump() for f in findings],
        "blocking": [f.test_id for f in blocking],
        "duration_s": result.duration_s, "warnings": warnings,
    }
    return {
        "attempt": attempt,
        "exec_result": result.model_dump(),
        "syntax_issue": {"file": issue.file, "line": issue.line, "message": str(issue)} if issue else None,
        "findings": [f.model_dump() for f in findings],
        "blocking": [f.model_dump() for f in blocking],
        "status": status,
        "history": list(state.get("history", [])) + [entry],
    }
