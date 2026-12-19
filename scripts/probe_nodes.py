"""Test ONE node at a time, with canned inputs, so a failure points at exactly one component.

    python scripts/probe_nodes.py verify              # 0 LLM calls
    python scripts/probe_nodes.py analyze             # 1 call
    python scripts/probe_nodes.py tests               # 1 call  (+ sandbox runs, free)
    python scripts/probe_nodes.py code                # 1 call
    python scripts/probe_nodes.py diagnose            # 1 call
    python scripts/probe_nodes.py fix --case merge    # 1 call
    python scripts/probe_nodes.py fix --case calc     # 1 call
    python scripts/probe_nodes.py repair              # 2 calls (diagnose -> fix -> verify)
    python scripts/probe_nodes.py all                 # ~6 calls

Add --dummy to run everything against the scripted dummy LLM (0 API calls, plumbing check only).
Add --sandbox subprocess to skip Docker (development only).
"""
from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import fixtures as fx  # noqa: E402

AMBIGUOUS_TASK = "Write a function that sorts a list of people by age."
RESULTS: list[tuple[bool | None, str, str]] = []


def check(ok, label: str, detail: str = "") -> bool:
    RESULTS.append((ok, label, detail))
    tag = {True: "PASS", False: "FAIL", None: "WARN"}[ok]
    print(f"  [{tag}] {label}" + (f"  ->  {detail}" if detail else ""))
    return bool(ok)


def make_state(ctx, case: str, code_key: str = "bad") -> dict:
    from codeagent.examples import get_example
    from codeagent.state import initial_state

    c = fx.CASES[case]
    state = initial_state(get_example(c["example"])["task"], ctx.settings)
    state.update(spec=c["spec"], tests=c["tests"], code=c[code_key], first_code=c[code_key])
    return state


def run_node(name: str, state: dict, ctx) -> dict:
    from codeagent.nodes import NODES

    update = NODES[name](state, ctx)
    state.update(update)
    return state


def calls(ctx) -> int:
    return ctx.llm.stats.calls


# ---------------------------------------------------------------------------------- probes
def probe_verify(ctx, _a) -> None:
    print("\n== verify (0 LLM calls): sandbox + Bandit + routing decision ==")
    st = run_node("verify", make_state(ctx, "merge", "good"), ctx)
    check(st["status"] == "PASSED", "correct merge_intervals -> PASSED", f"{st['exec_result']['passed_count']} tests passed")

    st = run_node("verify", make_state(ctx, "merge", "bad"), ctx)
    failed = " ".join(st["exec_result"]["failed_tests"])
    check(st["status"] == "running", "buggy merge_intervals -> status 'running' (retry)")
    check("test_touching_intervals_are_merged" in failed and "test_input_not_modified" in failed,
          "failing tests are named precisely", failed or "none")

    st = run_node("verify", make_state(ctx, "calc", "bad"), ctx)
    ids = [f["test_id"] for f in st["blocking"]]
    check(st["exec_result"]["failed_count"] == 0 and "B307" in ids and st["status"] == "running",
          "sanitised eval: all tests pass BUT Bandit B307 blocks delivery", f"blocking={ids}")

    st = run_node("verify", make_state(ctx, "calc", "good"), ctx)
    check(st["status"] == "PASSED" and not st["findings"], "AST-based calculator -> PASSED with zero findings")

    state = make_state(ctx, "merge", "good")
    state["code"] = "def merge_intervals(x)\n    return x\n"
    st = run_node("verify", state, ctx)
    check(bool(st["syntax_issue"]) and st["exec_result"]["backend"] == "ast-precheck",
          "syntax error caught BEFORE the sandbox", (st["syntax_issue"] or {}).get("message", ""))

    state = make_state(ctx, "merge", "good")
    state["max_attempts"], state["attempt"] = 2, 1
    state["code"] = fx.BUGGY_MERGE
    st = run_node("verify", state, ctx)
    check(st["status"] == "FAILED_MAX_ATTEMPTS", "failure on the last allowed attempt -> FAILED_MAX_ATTEMPTS")


def probe_analyze(ctx, args) -> None:
    from codeagent.examples import get_example

    task = args.task or (get_example("merge_intervals")["task"] if args.dummy else AMBIGUOUS_TASK)
    print(f"\n== analyze (1 LLM call) ==\nTask: {task}")
    from codeagent.state import initial_state

    st = initial_state(task, ctx.settings)
    st = run_node("analyze", st, ctx)
    spec = st["spec"]
    import json
    print(json.dumps(spec, indent=2))
    check(all(n.isidentifier() for n in spec["entrypoints"]), "entrypoints are valid identifiers", ", ".join(spec["entrypoints"]))
    check(all(any(e in s for s in spec["signatures"]) for e in spec["entrypoints"]), "every entrypoint has a signature")
    check(len(spec["requirements"]) >= 3, "at least 3 requirements", str(len(spec["requirements"])))
    check(len(spec["edge_cases"]) >= 2, "at least 2 edge cases", str(len(spec["edge_cases"])))
    if task == AMBIGUOUS_TASK:
        text = " ".join(spec["requirements"]).lower()
        check(any(w in text for w in ("tie", "equal age", "stable", "same age")),
              "ambiguity resolved: spec states what happens on equal ages")
        check(any(w in text for w in ("dict", "tuple", "object", "attribute", "key", "namedtuple", "dataclass")),
              "ambiguity resolved: spec states how a 'person' is represented")
        check(any(w in text for w in ("asc", "youngest", "oldest", "descending", "increasing")),
              "ambiguity resolved: spec states the sort direction")
    print("\nJudge manually: would two engineers reading this spec write interchangeable code?")


def probe_tests(ctx, _a) -> None:
    print("\n== generate_tests (1 LLM call; tests are judged by running them against KNOWN code, free) ==")
    from codeagent.quality import test_stats, validate_tests

    state = make_state(ctx, "merge", "good")
    state.pop("tests")
    n0 = calls(ctx)
    state = run_node("generate_tests", state, ctx)
    tests = state["tests"]
    print(f"  ({calls(ctx) - n0} LLM call(s) used; >1 means the quality gate had to re-ask)")
    nt, na = test_stats(tests)
    check(not validate_tests(tests, ["merge_intervals"]), "passes the AST quality gate", f"{nt} tests, {na} assertions")
    good = ctx.runner.run_tests(fx.FIXED_MERGE, tests)
    check(good.passed, "tests ACCEPT a correct implementation (no false alarms)",
          f"{good.passed_count} passed, {good.failed_count} failed" + ("" if good.passed else f" | {good.failed_tests}"))
    if not good.passed:
        print("\n  --- why the tests rejected the CORRECT implementation (last 30 lines) ---")
        print("\n".join("  | " + l for l in good.combined.splitlines()[-30:]))
        print("  (a wrong expected value in a generated test is a classic LLM error; the real loop can repair it via fix_target=tests)\n")
    killed = 0
    for name, code in fx.MERGE_MUTANTS.items():
        r = ctx.runner.run_tests(code, tests)
        dead = not r.passed
        killed += dead
        print(f"      mutant {name:<18} {'KILLED' if dead else 'survived'}")
    check(killed >= 3, "tests REJECT wrong implementations (teeth)", f"{killed}/{len(fx.MERGE_MUTANTS)} mutants killed")
    print("\nJudge manually: are there tests that assert something the SPEC does not say?")


def probe_code(ctx, _a) -> None:
    print("\n== generate_code (1 LLM call; judged against hand-written reference tests) ==")
    state = make_state(ctx, "merge", "good")
    state.pop("code"), state.pop("first_code")
    state = run_node("generate_code", state, ctx)
    from codeagent.quality import check_syntax

    check(check_syntax(state["code"], "solution.py") is None, "output parses as Python")
    r = ctx.runner.run_tests(state["code"], fx.TESTS_MERGE)
    check(r.passed, "passes the reference test suite on the FIRST try",
          f"{r.passed_count} passed, {r.failed_count} failed" + ("" if r.passed else f" | {[t.split('::')[1] for t in r.failed_tests]}"))
    if not r.passed:
        print("  (failing on the first try is normal for weak models; the loop exists for this. Check `repair`.)")
    check("def merge_intervals" in state["code"], "defines the required entrypoint")


def probe_diagnose(ctx, _a) -> None:
    print("\n== diagnose (1 LLM call) on a known bug ==")
    state = run_node("verify", make_state(ctx, "merge", "bad"), ctx)
    state = run_node("diagnose", state, ctx)
    d = state["diagnosis"]
    print(f"  category={d['category']} target={d['fix_target']}\n  root_cause={d['root_cause']}\n  hint={d['fix_hint']}")
    check(d["category"] == "assertion", "category classified in code as 'assertion'")
    check(d["fix_target"] == "code", "blames the code, not the (correct) tests")
    text = (d["root_cause"] + d["fix_hint"]).lower()
    check(any(w in text for w in ("touch", "adjacent", "equal", "<=", "inclusive", "strict")) or None,
          "names the touching-interval bug", "" )
    check(any(w in text for w in ("mutat", "in-place", "in place", "sort()", "copy", "sorted(")) or None,
          "names the input-mutation bug")


def probe_fix(ctx, args) -> None:
    case = args.case
    print(f"\n== fix (1 LLM call) on case '{case}' with a hand-written diagnosis ==")
    from codeagent.models import Diagnosis

    state = run_node("verify", make_state(ctx, case, "bad"), ctx)
    if case == "merge":
        diag = Diagnosis(category="assertion", fix_target="code",
                         root_cause="Touching intervals are not merged (strict comparison) and the input list is sorted in place.",
                         fix_hint="Use <= and sort a copy.")
    else:
        from codeagent.models import Finding
        from codeagent.prompts import format_findings
        diag = Diagnosis(category="security", fix_target="code",
                         root_cause="Tests pass but the security scan reports blocking findings:\n"
                                    + format_findings([Finding(**f) for f in state["blocking"]]),
                         fix_hint="Replace each flagged construct with a safe equivalent that keeps all tests passing.")
    state["diagnosis"] = diag.model_dump()
    old = state["code"]
    state = run_node("fix", state, ctx)
    entry = state["history"][-1]
    print("  diff:\n" + "\n".join("    " + l for l in entry["diff"].splitlines()[:30]))
    check(state["code"] != old, "the file actually changed")
    check("nosec" not in state["code"] and "noqa" not in state["code"], "no '# nosec' / noqa cheating")
    state = run_node("verify", state, ctx)
    check(state["status"] == "PASSED", "after the fix: tests pass and no blocking findings",
          f"{state['exec_result']['passed_count']} passed, {state['exec_result']['failed_count']} failed, blocking={[f['test_id'] for f in state['blocking']]}")
    if state["status"] != "PASSED":
        print("\n  --- what the fix broke (last 25 lines) ---")
        print("\n".join("  | " + l for l in state["exec_result"]["stdout"].splitlines()[-25:]))
        print("  (in the real loop this simply triggers another diagnose -> fix cycle)\n")
    if case == "calc":
        check(not re.search(r"(?<![\w.])(eval|exec)\(", state["code"]), "eval/exec calls removed")
        check(("ast" in state["code"]) or None, "uses an AST-based approach (the expected safe solution)")


def probe_repair(ctx, _a) -> None:
    print("\n== repair chain (2 LLM calls): verify -> diagnose -> fix -> verify ==")
    state = run_node("verify", make_state(ctx, "merge", "bad"), ctx)
    check(state["status"] == "running", "bug detected")
    state = run_node("diagnose", state, ctx)
    state = run_node("fix", state, ctx)
    state = run_node("verify", state, ctx)
    check(state["status"] == "PASSED", "bug repaired in ONE cycle", f"attempt={state['attempt']}")
    check(state["history"][-2]["type"] == "fix", "diff stored in history")


def probe_all(ctx, args) -> None:
    for fn, ns in ((probe_verify, args), (probe_analyze, args), (probe_tests, args), (probe_code, args),
                   (probe_diagnose, args)):
        fn(ctx, ns)
    for case in ("merge", "calc"):
        args.case = case
        probe_fix(ctx, args)


PROBES = {"verify": probe_verify, "analyze": probe_analyze, "tests": probe_tests, "code": probe_code,
          "diagnose": probe_diagnose, "fix": probe_fix, "repair": probe_repair, "all": probe_all}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("probe", choices=PROBES)
    parser.add_argument("--case", choices=["merge", "calc"], default="merge")
    parser.add_argument("--task", help="custom task for the analyze probe")
    parser.add_argument("--model")
    parser.add_argument("--sandbox", choices=["docker", "subprocess"])
    parser.add_argument("--dummy", action="store_true", help="use the scripted dummy LLM (no API calls)")
    args = parser.parse_args()

    if args.dummy:
        os.environ["LLM_PROVIDER"], os.environ["LLM_MODEL"] = "dummy", "dummy"
        import dummy_llm
        dummy_llm.register()
    from codeagent.config import Settings
    from codeagent.context import build_context
    from codeagent.llm.base import LLMError
    from codeagent.sandbox.base import RunnerError

    try:
        ctx = build_context(Settings.from_env(model=args.model, sandbox_backend=args.sandbox, max_attempts=4))
        print(f"model={ctx.settings.model} sandbox={ctx.runner.name}")
        PROBES[args.probe](ctx, args)
    except (LLMError, RunnerError) as exc:
        print(f"\nABORTED: {exc}")
        return 2
    print(f"\nLLM calls used: {ctx.llm.stats.calls}, tokens: {ctx.llm.stats.total_tokens}")
    hard_fail = [r for r in RESULTS if r[0] is False]
    soft = [r for r in RESULTS if r[0] is None]
    print(f"Summary: {sum(1 for r in RESULTS if r[0])} pass, {len(hard_fail)} fail, {len(soft)} warn")
    return 1 if hard_fail else 0


if __name__ == "__main__":
    sys.exit(main())
