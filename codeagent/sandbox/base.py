"""Runner interface: the only thing the agent knows about code execution."""
from __future__ import annotations

from typing import Protocol

from ..models import ExecResult


class RunnerError(RuntimeError):
    """The execution backend itself is unavailable or misconfigured (not a test failure)."""


class Runner(Protocol):
    name: str

    def healthcheck(self) -> list[str]:
        """Return a list of problems (empty list means ready)."""

    def run_tests(self, code: str, tests: str) -> ExecResult:
        """Write solution.py + test_solution.py in isolation, run pytest, return the result."""
