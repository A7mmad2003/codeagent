"""Shared pytest command line and output parser, used by every backend."""
from __future__ import annotations

import re

from ..models import ExecResult

MAX_CAPTURE = 20_000  # characters kept per stream

_FAILED_LINE = re.compile(r"^(?:FAILED|ERROR) (\S+?)(?: - .*)?\s*$", re.M)
_COUNT = re.compile(r"(\d+) (passed|failed|errors?)")


def pytest_args(test_timeout: int) -> list[str]:
    return [
        "-m", "pytest", "-q", "--no-header", "--tb=short", "-rfE",
        "-p", "no:cacheprovider", "--disable-warnings", f"--timeout={test_timeout}",
        "test_solution.py",
    ]


def _clip(text: str) -> str:
    return text if len(text) <= MAX_CAPTURE else text[:2000] + "\n...[truncated]...\n" + text[-(MAX_CAPTURE - 2000):]


def parse_pytest(
    stdout: str, stderr: str, exit_code: int, timed_out: bool, backend: str, duration: float
) -> ExecResult:
    passed = failed = 0
    for line in reversed(stdout.splitlines()):
        if re.search(r" in [\d.]+s", line) and _COUNT.search(line):
            for number, kind in _COUNT.findall(line):
                if kind == "passed":
                    passed = int(number)
                else:
                    failed += int(number)
            break
    failed_tests = sorted(set(_FAILED_LINE.findall(stdout)))
    ok = exit_code == 0 and passed > 0 and not timed_out
    return ExecResult(
        passed=ok,
        exit_code=exit_code,
        stdout=_clip(stdout),
        stderr=_clip(stderr),
        timed_out=timed_out,
        failed_tests=failed_tests,
        passed_count=passed,
        failed_count=failed,
        duration_s=round(duration, 2),
        backend=backend,
    )
