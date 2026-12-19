from __future__ import annotations

from ..models import ExecResult


def trim_output(text: str, max_lines: int = 60, max_chars: int = 5000) -> str:
    """Keep the tail of a long pytest log: that is where the failures and the summary are."""
    lines = text.strip().splitlines()
    if len(lines) > max_lines:
        lines = ["...[earlier output omitted]..."] + lines[-max_lines:]
    out = "\n".join(lines)
    return out if len(out) <= max_chars else "...[truncated]...\n" + out[-max_chars:]


def evidence_text(result: ExecResult, syntax_issue: dict | None, findings_text: str, blocking: bool) -> str:
    parts = []
    if syntax_issue:
        parts.append(f"{syntax_issue['message']}")
    elif result.timed_out:
        parts.append("The test run TIMED OUT (infinite loop or far too slow).")
        parts.append(trim_output(result.combined, 25))
    elif not result.passed:
        parts.append(trim_output(result.combined))
    else:
        parts.append("All tests pass.")
    if blocking:
        parts.append("Blocking security findings:\n" + findings_text)
    return "\n\n".join(parts)
