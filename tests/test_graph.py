import json

from codeagent.graph import route_after_review, route_after_verify
from codeagent.runner import run_agent
from conftest import BUGGY, GOOD, JUDGEMENT


def test_pass_on_first_try(make_ctx):
    ctx, llm = make_ctx({"code": [GOOD]})
    final = run_agent(ctx, "add two numbers")
    assert final["status"] == "PASSED" and final["attempt"] == 1
    assert "diagnose" not in llm.calls
    for name in ("solution.py", "test_solution.py", "report.md", "run.json"):
        assert (ctx.settings.output_dir.glob(f"*/{name}")), name


def test_fails_then_self_repairs(make_ctx):
    ctx, llm = make_ctx({"code": [BUGGY], "diagnose": [JUDGEMENT], "fix": [GOOD]})
    final = run_agent(ctx, "add two numbers")
    assert final["status"] == "PASSED" and final["attempt"] == 2
    fixes = [h for h in final["history"] if h["type"] == "fix"]
    assert len(fixes) == 1 and "-    return a - b" in fixes[0]["diff"]
    assert final["diagnosis"]["category"] == "assertion"


def test_stops_at_retry_limit_and_flags_repeated_failure(make_ctx):
    ctx, _ = make_ctx({"code": [BUGGY], "diagnose": [JUDGEMENT], "fix": [BUGGY]}, max_attempts=3)
    final = run_agent(ctx, "add two numbers")
    assert final["status"] == "FAILED_MAX_ATTEMPTS" and final["attempt"] == 3
    assert final["repeated_failure"] is True
    report = next(ctx.settings.output_dir.glob("*/report.md")).read_text(encoding="utf-8")
    assert "FAILED" in report


def test_security_finding_blocks_then_gets_fixed(make_ctx):
    insecure = "```python\ndef add(a, b):\n    return eval(f'{a}+{b}')\n```"
    ctx, llm = make_ctx({"code": [insecure], "fix": [GOOD]})
    final = run_agent(ctx, "add two numbers")
    assert final["status"] == "PASSED"
    first = final["history"][0]
    assert first["tests_failed"] == 0 and first["blocking"] and not first["passed"]
    assert "diagnose" not in llm.calls or final["diagnosis"]["category"] == "security"
    assert final["diagnosis"]["category"] == "security"


def test_syntax_error_is_caught_before_sandbox(make_ctx):
    ctx, _ = make_ctx({"code": ["```python\ndef add(a, b)\n    return a + b\n```"], "fix": [GOOD]})
    final = run_agent(ctx, "add")
    assert final["status"] == "PASSED"
    assert final["history"][0]["syntax_error"]
    assert final["diagnosis"]["category"] == "syntax"


def test_test_weakening_is_rejected(make_ctx):
    wrong_tests = "```python\nfrom solution import add\n\ndef test_a():\n    assert add(1, 2) == 3\n```"
    judgement = json.dumps({"root_cause": "tests wrong", "fix_target": "tests", "fix_hint": "relax"})
    ctx, _ = make_ctx({"code": [BUGGY], "diagnose": [judgement], "fix": [wrong_tests]}, max_attempts=2)
    final = run_agent(ctx, "add")
    fix_entry = [h for h in final["history"] if h["type"] == "fix"][0]
    assert fix_entry["rejected_reason"]
    assert final["status"] == "FAILED_MAX_ATTEMPTS"


def test_human_review_approve_and_revise(make_ctx):
    ctx, llm = make_ctx({"code": [GOOD], "diagnose": [JUDGEMENT], "fix": [GOOD]}, require_approval=True)
    decisions = iter([{"action": "revise", "feedback": "add a docstring"}, {"action": "approve"}])
    seen = []
    final = run_agent(ctx, "add", review_handler=lambda p: (seen.append(p), next(decisions))[1])
    assert final["status"] == "PASSED" and final["review_rounds"] == 1 and final["cycle"] == 1
    assert len(seen) == 2 and seen[0]["code"]
    assert final["diagnosis"]["category"] == "human_feedback"


def test_human_abort(make_ctx):
    ctx, _ = make_ctx({"code": [GOOD]}, require_approval=True)
    final = run_agent(ctx, "add", review_handler=lambda p: {"action": "abort"})
    assert final["status"] == "REJECTED_BY_HUMAN"


def test_routing_functions():
    assert route_after_verify(False)({"status": "PASSED"}) == "report"
    assert route_after_verify(True)({"status": "PASSED"}) == "human_review"
    assert route_after_verify(True)({"status": "running"}) == "diagnose"
    assert route_after_verify(True)({"status": "FAILED_MAX_ATTEMPTS"}) == "report"
    assert route_after_review({"status": "running"}) == "diagnose"
    assert route_after_review({"status": "REJECTED_BY_HUMAN"}) == "report"


def test_sandbox_parsing_and_docker_tar():
    from codeagent.sandbox.docker_runner import DockerRunner
    from codeagent.sandbox.parsing import parse_pytest

    out = "FAILED test_solution.py::test_a - assert 1 == 2\n2 failed, 3 passed in 0.12s\n"
    r = parse_pytest(out, "", 1, False, "x", 0.1)
    assert (r.passed_count, r.failed_count, r.failed_tests, r.passed) == (3, 2, ["test_solution.py::test_a"], False)
    assert parse_pytest("5 passed in 0.01s\n", "", 0, False, "x", 0.1).passed
    assert not parse_pytest("no tests ran in 0.01s\n", "", 5, False, "x", 0.1).passed
    assert not parse_pytest("5 passed in 0.01s\n", "", 0, True, "x", 0.1).passed  # timeout always fails



def test_timeout_is_detected_by_subprocess_runner(make_ctx):
    ctx, _ = make_ctx({}, exec_timeout=3, test_timeout=2)
    hang = "def add(a, b):\n    while True:\n        pass\n"
    result = ctx.runner.run_tests(hang, "from solution import add\n\ndef test_x():\n    assert add(1, 2) == 3\n")
    assert not result.passed and (result.timed_out or "Timeout" in result.combined)


def _boot(tmp_path, code, tests, timeout="20", test_timeout=5):
    """Run the container bootstrap locally (no Docker needed) the way the container would."""
    import os, subprocess, sys
    from codeagent.sandbox.docker_runner import _BOOT, _b64
    from codeagent.sandbox.parsing import pytest_args
    import json
    env = dict(os.environ, CA_SOLUTION=_b64(code), CA_TESTS=_b64(tests), CA_TIMEOUT=timeout,
               CA_ARGS=json.dumps(pytest_args(test_timeout)))
    return subprocess.run([sys.executable, "-c", _BOOT], cwd=tmp_path, env=env,
                          capture_output=True, text=True, timeout=60)


def test_docker_bootstrap_runs_pytest_and_hides_its_inputs(tmp_path):
    code = "import os\n\ndef leak():\n    return [k for k in os.environ if k.startswith('CA_')]\n"
    tests = "from solution import leak\n\ndef test_no_ca_env():\n    assert leak() == []\n"
    proc = _boot(tmp_path, code, tests)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "1 passed" in proc.stdout
    assert (tmp_path / "solution.py").read_text() == code


def test_docker_bootstrap_reports_failures_and_timeouts(tmp_path):
    bad = _boot(tmp_path, "def f():\n    return 1\n", "from solution import f\n\ndef test_x():\n    assert f() == 2\n")
    assert bad.returncode == 1 and "1 failed" in bad.stdout
    hang = _boot(tmp_path, "def f():\n    while True:\n        pass\n",
                 "from solution import f\n\ndef test_x():\n    f()\n", timeout="2", test_timeout=60)
    assert hang.returncode == 124 and "TIMEOUT" in hang.stderr
