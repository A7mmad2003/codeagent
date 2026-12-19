import pytest

from codeagent.llm.utils import extract_code, parse_json_object, strip_reasoning


def test_extract_code_picks_longest_python_block():
    text = "intro\n```python\nx = 1\n```\nmore\n```python\ndef f():\n    return 2\n```"
    assert "def f" in extract_code(text)


def test_extract_code_handles_unterminated_fence():
    assert extract_code("```python\nprint(1)\n").strip() == "print(1)"


def test_extract_code_plain_text_fallback():
    assert extract_code("x = 1").strip() == "x = 1"


def test_strip_reasoning_removes_think_blocks():
    assert strip_reasoning("<think>hmm</think>answer") == "answer"


def test_parse_json_with_fence_and_prose():
    assert parse_json_object('Sure!\n```json\n{"a": 1}\n```') == {"a": 1}


def test_parse_json_missing_object():
    with pytest.raises(ValueError):
        parse_json_object("no json here")
