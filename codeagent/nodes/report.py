"""Final node: write solution.py, test_solution.py, report.md and run.json (no LLM involved)."""
from __future__ import annotations

import json
import re
import time
from datetime import datetime
from pathlib import Path

from ..context import Context
from ..state import AgentState

STATUS_TEXT = {
    "PASSED": "PASSED - tests pass and no blocking security findings",
    "FAILED_MAX_ATTEMPTS": "FAILED - retry limit reached (best effort code saved)",
    "REJECTED_BY_HUMAN": "REJECTED BY HUMAN REVIEWER",
}


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40] or "task"


def render_report(state: AgentState, ctx: Context, duration: float) -> str:
    spec, history = state.get("spec", {}), state.get("history", [])
    verifies = [h for h in history if h["type"] == "verify"]
    fixes = [h for h in history if h["type"] == "fix"]
    stats = ctx.llm.stats
    lines = [
        "# Run report", "",
        f"**Status:** {STATUS_TEXT.get(state['status'], state['status'])}", "",
        f"**Task:** {state['task']}", "",
        "| Setting | Value |", "|---|---|",
        f"| Model | `{ctx.settings.provider}:{ctx.settings.model}` |",
        f"| Sandbox | `{ctx.runner.name}` |",
        f"| Max attempts | {state['max_attempts']} |",
        f"| Verification runs | {len(verifies)} |",
        f"| Fixes applied | {len(fixes)} |",
        f"| Human review rounds | {state.get('review_rounds', 0)} |",
        f"| LLM calls / tokens | {stats.calls} / {stats.total_tokens} |",
        f"| Duration | {duration:.1f}s |", "",
        "## Specification", "",
        f"{spec.get('summary', '')}", "",
        f"- Entrypoints: `{', '.join(spec.get('entrypoints', []))}`",
        *[f"- {r}" for r in spec.get("requirements", [])], "",
        "## Attempts", "",
        "| # | Cycle | Tests passed | Tests failed | Blocking security | Result |", "|---|---|---|---|---|---|",
    ]
    for v in verifies:
        result = "pass" if v["passed"] else ("syntax error" if v["syntax_error"] else "timeout" if v["timed_out"] else "fail")
        lines.append(
            f"| {v['attempt']} | {v['cycle']} | {v['tests_passed']} | {v['tests_failed']} "
            f"| {', '.join(v['blocking']) or '-'} | {result} |"
        )
    if fixes:
        lines += ["", "## Corrections", ""]
        for i, f in enumerate(fixes, 1):
            lines += [
                f"### Fix {i} (after attempt {f['attempt']}, cycle {f['cycle']}) - {f['category']} -> `{f['target']}`", "",
                f"**Diagnosis:** {f['root_cause']}", "",
            ]
            if f["rejected_reason"]:
                lines += [f"> Test edit REJECTED by the anti-weakening guard: {f['rejected_reason']}", ""]
            lines += ["```diff", f["diff"].rstrip() or "(no change)", "```", ""]
    findings = state.get("findings", [])
    lines += ["## Final security scan", ""]
    if findings:
        lines += ["| ID | Severity | Confidence | Line | Message |", "|---|---|---|---|---|"]
        lines += [f"| {f['test_id']} | {f['severity']} | {f['confidence']} | {f['line']} | {f['message']} |" for f in findings]
    else:
        lines.append("No findings." if ctx.settings.security_enabled else "Security scan disabled.")
    if state.get("notes"):
        lines += ["", "## Notes", ""] + [f"- {n}" for n in state["notes"]]
    lines += ["", "## Files", "", "- `solution.py`", "- `test_solution.py`", "- `run.json` (full state, for reproducibility)", ""]
    return "\n".join(lines)


def report(state: AgentState, ctx: Context) -> dict:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out = Path(ctx.settings.output_dir) / f"{stamp}_{_slug(state['task'])}"
    out.mkdir(parents=True, exist_ok=True)
    duration = time.time() - state.get("started_at", time.time())
    (out / "solution.py").write_text(state.get("code", ""), encoding="utf-8")
    (out / "test_solution.py").write_text(state.get("tests", ""), encoding="utf-8")
    (out / "report.md").write_text(render_report(state, ctx, duration), encoding="utf-8")
    snapshot = {k: v for k, v in state.items()}
    snapshot["llm_stats"] = vars(ctx.llm.stats)
    snapshot["duration_s"] = round(duration, 1)
    (out / "run.json").write_text(json.dumps(snapshot, indent=2, default=str), encoding="utf-8")
    return {"output_dir": str(out)}
