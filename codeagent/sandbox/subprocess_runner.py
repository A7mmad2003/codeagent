"""Development-only backend: runs pytest in a temp dir on the host. NOT a security boundary."""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from ..config import Settings
from ..models import ExecResult
from .parsing import parse_pytest, pytest_args

_SECRET_HINTS = ("KEY", "TOKEN", "SECRET", "PASSWORD", "CREDENTIAL")


class SubprocessRunner:
    name = "subprocess"

    def __init__(self, settings: Settings):
        self.s = settings

    def healthcheck(self) -> list[str]:
        problems = []
        try:
            import pytest_timeout  # noqa: F401
        except ImportError:
            problems.append("pytest-timeout is not installed in this environment")
        return problems

    def _clean_env(self) -> dict[str, str]:
        env = {k: v for k, v in os.environ.items() if not any(h in k.upper() for h in _SECRET_HINTS)}
        env.update({"PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1"})
        return env

    def run_tests(self, code: str, tests: str) -> ExecResult:
        with tempfile.TemporaryDirectory(prefix="codeagent_") as tmp:
            work = Path(tmp)
            (work / "solution.py").write_text(code, encoding="utf-8")
            (work / "test_solution.py").write_text(tests, encoding="utf-8")
            start = time.time()
            try:
                proc = subprocess.run(
                    [sys.executable, *pytest_args(self.s.test_timeout)],
                    cwd=work, env=self._clean_env(), capture_output=True, text=True,
                    encoding="utf-8", errors="replace", timeout=self.s.exec_timeout,
                )
                return parse_pytest(proc.stdout, proc.stderr, proc.returncode, False,
                                    self.name, time.time() - start)
            except subprocess.TimeoutExpired as exc:
                def _text(value) -> str:
                    return value.decode("utf-8", "replace") if isinstance(value, bytes) else (value or "")
                return parse_pytest(_text(exc.stdout), _text(exc.stderr) + "\nTIMEOUT", 124, True,
                                    self.name, time.time() - start)
