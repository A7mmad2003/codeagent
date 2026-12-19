from codeagent.llm.utils import extract_code
from codeagent.quality import validate_code
from codeagent.runner import run_agent
from conftest import GOOD


def test_fence_with_filename_info_string():
    assert extract_code("```python solution.py\ndef f():\n    return 1\n```").strip() == "def f():\n    return 1"


def test_validate_code_rules():
    assert validate_code("", ["f"]) and validate_code("   \n", ["f"])
    assert validate_code("x = 1\n", ["f"])
    assert validate_code("def f():\n    pass\n", ["f"]) == []
    assert validate_code("class C:\n    pass\n", ["C"]) == []
    assert validate_code("from os.path import join as f\n", ["f"]) == []
    assert validate_code("def broken(:\n", ["f"]) == []  # syntax errors belong to the repair loop


def test_empty_code_reply_is_reasked_without_using_a_repair_attempt(make_ctx):
    ctx, llm = make_ctx({"code": ["", GOOD]})
    final = run_agent(ctx, "add")
    assert final["status"] == "PASSED" and final["attempt"] == 1
    assert llm.calls.count("code") == 2 and "diagnose" not in llm.calls and "fix" not in llm.calls
