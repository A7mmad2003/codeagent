"""Scripted 'LLM' that needs no API key and makes no network call.

It only knows two tasks (the bundled examples `merge_intervals` and `calc_expression`) and
replays a realistic story: a buggy / insecure first draft, a diagnosis, a repair.
Use it to test the CLI, the Docker sandbox, the report and the Streamlit UI at zero quota cost:

    python scripts/dummy_llm.py run --example merge_intervals
    python scripts/dummy_llm.py run --example calc_expression --approve
    streamlit run scripts/dummy_ui.py
"""
from __future__ import annotations

import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import fixtures as fx  # noqa: E402
from codeagent import prompts  # noqa: E402
from codeagent.llm import register_provider  # noqa: E402
from codeagent.llm.base import BaseLLM, LLMError  # noqa: E402

MARKERS = {
    "analyze": prompts.ANALYZE_SYSTEM[:40], "tests": prompts.TESTS_SYSTEM[:40],
    "code": prompts.CODE_SYSTEM[:40], "diagnose": prompts.DIAGNOSE_SYSTEM[:40],
    "fix": prompts.FIX_SYSTEM[:40],
}
JUDGEMENT_MERGE = {
    "root_cause": "Touching intervals such as (1, 3) and (3, 5) are not merged because the comparison "
                  "is strict (<), and the input list is sorted in place, which mutates the caller's data.",
    "fix_target": "code",
    "fix_hint": "Compare with <= and iterate over sorted(intervals) instead of calling intervals.sort().",
}


def _fence(code: str) -> str:
    return f"```python\n{code}\n```"


class DummyLLM(BaseLLM):
    name = "dummy"

    def __init__(self, model: str = "dummy", delay: float = 0.4):
        super().__init__(model)
        self.delay, self.code_calls = delay, 0

    def _chat(self, messages, *, json_mode, temperature):
        blob = "\n".join(m["content"] for m in messages)
        if "calculate" in blob:
            case = fx.CASES["calc"]
        elif "merge_intervals" in blob:
            case = fx.CASES["merge"]
        else:
            raise LLMError("The dummy model only knows the examples 'merge_intervals' and 'calc_expression'.")
        node = next((n for n, marker in MARKERS.items() if marker in messages[0]["content"]), None)
        time.sleep(self.delay)
        self.stats.calls += 1
        if node == "analyze":
            return json.dumps(case["spec"])
        if node == "tests":
            return _fence(case["tests"])
        if node == "code":
            self.code_calls += 1
            return _fence(case["bad"] if self.code_calls == 1 else case["good"])
        if node == "diagnose":
            return json.dumps(JUDGEMENT_MERGE)
        if node == "fix":
            return _fence(case["good"])
        raise LLMError("dummy model: unrecognised prompt")


def register() -> None:
    register_provider("dummy", lambda settings: DummyLLM())


if __name__ == "__main__":
    os.environ["LLM_PROVIDER"] = "dummy"
    os.environ["LLM_MODEL"] = "dummy"
    register()
    from codeagent.cli import main

    sys.exit(main(sys.argv[1:]))
