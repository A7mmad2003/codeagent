"""Hand-written, known-good specs / tests / implementations used by the probes and the dummy LLM."""

# =============================== merge_intervals ===============================
SPEC_MERGE = {
    "summary": "Merge overlapping or touching integer intervals",
    "entrypoints": ["merge_intervals"],
    "signatures": ["def merge_intervals(intervals: list[tuple[int, int]]) -> list[tuple[int, int]]"],
    "requirements": [
        "Return a NEW list of (start, end) tuples sorted by start, with overlapping intervals merged",
        "Intervals that touch, e.g. (1, 3) and (3, 5), are merged into (1, 5)",
        "Raise ValueError if any interval has start greater than end",
        "The input list must not be modified",
        "An empty input returns an empty list",
    ],
    "edge_cases": ["empty list", "single interval", "unsorted input", "interval contained in another",
                   "duplicate intervals", "zero-length interval (start == end)"],
    "constraints": ["Python standard library only"],
}

TESTS_MERGE = '''import pytest
from solution import merge_intervals


def test_empty():
    assert merge_intervals([]) == []


def test_single():
    assert merge_intervals([(1, 2)]) == [(1, 2)]


def test_overlapping():
    assert merge_intervals([(1, 4), (2, 6)]) == [(1, 6)]


def test_touching_intervals_are_merged():
    assert merge_intervals([(1, 3), (3, 5)]) == [(1, 5)]


def test_disjoint_intervals_stay_separate():
    assert merge_intervals([(1, 2), (4, 5)]) == [(1, 2), (4, 5)]


def test_unsorted_input():
    assert merge_intervals([(8, 10), (1, 3), (2, 6)]) == [(1, 6), (8, 10)]


def test_contained_interval():
    assert merge_intervals([(1, 10), (2, 3)]) == [(1, 10)]


def test_duplicates():
    assert merge_intervals([(1, 2), (1, 2)]) == [(1, 2)]


def test_zero_length_interval():
    assert merge_intervals([(5, 5)]) == [(5, 5)]


def test_invalid_interval_raises():
    with pytest.raises(ValueError):
        merge_intervals([(5, 1)])


def test_input_not_modified():
    data = [(5, 6), (1, 2)]
    snapshot = list(data)
    merge_intervals(data)
    assert data == snapshot
'''

FIXED_MERGE = '''def merge_intervals(intervals):
    for start, end in intervals:
        if start > end:
            raise ValueError(f"invalid interval: {(start, end)}")
    merged = []
    for start, end in sorted(intervals):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged
'''

# Realistic bugs: strict comparison + in-place sort (fails: touching, input_not_modified)
BUGGY_MERGE = '''def merge_intervals(intervals):
    intervals.sort()
    merged = []
    for start, end in intervals:
        if start > end:
            raise ValueError("invalid interval")
        if merged and start < merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged
'''

# Extra wrong variants used to measure whether generated tests "have teeth".
MERGE_MUTANTS = {
    "strict_comparison": FIXED_MERGE.replace("start <= merged[-1][1]", "start < merged[-1][1]"),
    "no_sorting": FIXED_MERGE.replace("sorted(intervals)", "list(intervals)"),
    "crashes_on_empty": FIXED_MERGE.replace("merged = []", "merged = [sorted(intervals)[0]]").replace(
        "for start, end in sorted(intervals):", "for start, end in sorted(intervals)[1:]:"),
    "no_validation": FIXED_MERGE.replace('raise ValueError(f"invalid interval: {(start, end)}")', "pass"),
}

# ================================== calculate ==================================
SPEC_CALC = {
    "summary": "Safely evaluate arithmetic expressions given as strings",
    "entrypoints": ["calculate"],
    "signatures": ["def calculate(expression: str) -> int | float"],
    "requirements": [
        "Support + - * / ** and parentheses, unary plus/minus, integers and decimals",
        "Return an int or a float",
        "Raise ValueError for invalid syntax or any unsupported element (names, calls, attributes, strings)",
        "Raise ZeroDivisionError on division by zero",
    ],
    "edge_cases": ["nested parentheses", "unary minus", "decimal numbers", "extra whitespace",
                   "empty string", "function call such as abs(-1)", "division by zero"],
    "constraints": ["Python standard library only"],
}

TESTS_CALC = '''import pytest
from solution import calculate


def test_precedence():
    assert calculate("2 + 3 * 4") == 14


def test_parentheses():
    assert calculate("2 + 3 * (4 - 1)") == 11


def test_unary_minus():
    assert calculate("-7 / 2") == -3.5


def test_power():
    assert calculate("2 ** 3") == 8


def test_decimals():
    assert calculate("1.5 * 2") == 3.0


def test_whitespace():
    assert calculate("  4   +  5 ") == 9


def test_nested():
    assert calculate("((1 + 2) * (3 + 4))") == 21


def test_invalid_syntax():
    with pytest.raises(ValueError):
        calculate("2 +")


def test_empty():
    with pytest.raises(ValueError):
        calculate("")


def test_function_call_rejected():
    with pytest.raises(ValueError):
        calculate("abs(-1)")


def test_import_attempt_rejected():
    with pytest.raises(ValueError):
        calculate("__import__('os').getcwd()")


def test_division_by_zero():
    with pytest.raises(ZeroDivisionError):
        calculate("1 / 0")
'''

# Passes every test, yet Bandit flags eval (B307): the classic "sanitised eval" false sense of security.
INSECURE_CALC = '''import re


def calculate(expression):
    if not re.fullmatch(r"[0-9+\\-*/(). \\t]+", expression or ""):
        raise ValueError("unsupported expression")
    try:
        return eval(expression)
    except ZeroDivisionError:
        raise
    except Exception as exc:
        raise ValueError("invalid expression") from exc
'''

SAFE_CALC = '''import ast
import operator

_BIN = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
        ast.Div: operator.truediv, ast.Pow: operator.pow}
_UNARY = {ast.UAdd: operator.pos, ast.USub: operator.neg}


def _eval(node):
    if isinstance(node, ast.Expression):
        return _eval(node.body)
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in _BIN:
        return _BIN[type(node.op)](_eval(node.left), _eval(node.right))
    if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY:
        return _UNARY[type(node.op)](_eval(node.operand))
    raise ValueError("unsupported element in expression")


def calculate(expression):
    try:
        tree = ast.parse(expression.strip(), mode="eval")
    except SyntaxError as exc:
        raise ValueError("invalid syntax") from exc
    return _eval(tree)
'''

CASES = {
    "merge": {"example": "merge_intervals", "spec": SPEC_MERGE, "tests": TESTS_MERGE,
              "good": FIXED_MERGE, "bad": BUGGY_MERGE},
    "calc": {"example": "calc_expression", "spec": SPEC_CALC, "tests": TESTS_CALC,
             "good": SAFE_CALC, "bad": INSECURE_CALC},
}
