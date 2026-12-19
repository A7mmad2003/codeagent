"""One-line, ASCII-only descriptions of graph updates (shared by the CLI and the Streamlit UI)."""
from __future__ import annotations


def describe_update(node: str, delta: dict) -> str:
    if node == "analyze":
        spec = delta["spec"]
        return (f"Spec ready: {', '.join(spec['entrypoints'])} | {len(spec['requirements'])} requirements, "
                f"{len(spec['edge_cases'])} edge cases")
    if node == "generate_tests":
        return f"Test suite generated from the spec only ({delta['tests'].count('def test')} tests)"
    if node == "generate_code":
        return f"Solution generated ({len(delta['code'].splitlines())} lines)"
    if node == "verify":
        r, a = delta["exec_result"], delta["attempt"]
        sec = len(delta.get("blocking", []))
        state = {"PASSED": "PASS", "running": "FAIL - retrying", "FAILED_MAX_ATTEMPTS": "FAIL - limit reached"}[delta["status"]]
        extra = " | TIMEOUT" if r["timed_out"] else ""
        return (f"Attempt {a}: {r['passed_count']} passed, {r['failed_count']} failed, "
                f"{sec} blocking security finding(s){extra} -> {state}")
    if node == "diagnose":
        d = delta["diagnosis"]
        rep = " (same failure as before)" if delta.get("repeated_failure") else ""
        return f"Diagnosis [{d['category']}] -> fix {d['fix_target']}{rep}: {d['root_cause'].splitlines()[0][:140]}"
    if node == "fix":
        last = delta["history"][-1]
        added = sum(1 for l in last["diff"].splitlines() if l.startswith("+") and not l.startswith("+++"))
        removed = sum(1 for l in last["diff"].splitlines() if l.startswith("-") and not l.startswith("---"))
        guard = f" [test edit rejected: {last['rejected_reason']}]" if last["rejected_reason"] else ""
        return f"Patched {last['target']} (+{added}/-{removed} lines){guard}"
    if node == "human_review":
        return {"PASSED": "Human approved", "running": "Human requested a revision",
                "REJECTED_BY_HUMAN": "Human rejected / aborted"}.get(delta.get("status", ""), "Review done")
    if node == "report":
        return f"Report written to {delta['output_dir']}"
    return node
