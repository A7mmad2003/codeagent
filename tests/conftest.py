from __future__ import annotations

import json

import pytest

from codeagent import prompts
from codeagent.config import Settings
from codeagent.context import Context
from codeagent.llm.base import BaseLLM
from codeagent.sandbox import SubprocessRunner
from codeagent.security import BanditScanner, SecurityPolicy

SPEC = {
    "summary": "Add two numbers",
    "entrypoints": ["add"],
    "signatures": ["def add(a: int, b: int) -> int"],
    "requirements": ["returns the sum of a and b"],
    "edge_cases": ["negative numbers", "zero"],
    "constraints": [],
}
TESTS = '''import pytest
from solution import add

def test_basic():
    assert add(1, 2) == 3

def test_negative():
    assert add(-1, -2) == -3

def test_zero():
    assert add(0, 0) == 0

def test_mixed():
    assert add(5, -2) == 3
'''
GOOD = "```python\ndef add(a, b):\n    return a + b\n```"
BUGGY = "```python\ndef add(a, b):\n    return a - b\n```"
JUDGEMENT = json.dumps(
    {"root_cause": "add subtracts instead of adding", "fix_target": "code", "fix_hint": "use +"}
)


class ScriptedLLM(BaseLLM):
    """Fake LLM: replies are queued per node (the last reply repeats)."""

    name = "scripted"
    MARKERS = {
        "analyze": prompts.ANALYZE_SYSTEM[:40],
        "tests": prompts.TESTS_SYSTEM[:40],
        "code": prompts.CODE_SYSTEM[:40],
        "diagnose": prompts.DIAGNOSE_SYSTEM[:40],
        "fix": prompts.FIX_SYSTEM[:40],
    }

    def __init__(self, script: dict[str, list[str]]):
        super().__init__("scripted")
        self.script = {k: list(v) for k, v in script.items()}
        self.calls: list[str] = []

    def _chat(self, messages, *, json_mode, temperature):
        system = messages[0]["content"]
        for node, marker in self.MARKERS.items():
            if marker in system:
                queue = self.script[node]
                self.calls.append(node)
                self.stats.calls += 1
                return queue.pop(0) if len(queue) > 1 else queue[0]
        raise AssertionError("unrecognised prompt")


@pytest.fixture
def make_ctx(tmp_path):
    def _make(script, **overrides):
        options = {"sandbox_backend": "subprocess", "output_dir": tmp_path / "out", "exec_timeout": 30}
        settings = Settings(**{**options, **overrides})
        base = {"analyze": [json.dumps(SPEC)], "tests": [f"```python\n{TESTS}\n```"]}
        base.update(script)
        llm = ScriptedLLM(base)
        ctx = Context(settings, llm, SubprocessRunner(settings), [BanditScanner()],
                      SecurityPolicy(settings.security_min_severity))
        return ctx, llm

    return _make
