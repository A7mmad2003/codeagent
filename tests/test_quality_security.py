from codeagent.models import Finding
from codeagent.quality import check_syntax, is_weakened, test_stats, validate_tests
from codeagent.security import BanditScanner, SecurityPolicy

GOOD_TESTS = "from solution import f\n" + "".join(f"def test_{i}():\n    assert f({i}) == {i}\n" for i in range(4))


def test_validate_tests_accepts_good_file():
    assert validate_tests(GOOD_TESTS, ["f"]) == []


def test_validate_tests_flags_missing_import_few_tests_and_no_assert():
    problems = validate_tests("def test_a():\n    pass\n", ["f"])
    text = " ".join(problems)
    assert "import" in text and "only 1" in text and "no assertion" in text


def test_syntax_check():
    assert check_syntax("def f(:\n", "x.py") is not None
    assert check_syntax("x = 1\n", "x.py") is None


def test_weakening_guard():
    fewer = GOOD_TESTS.rsplit("def test_3", 1)[0]
    assert "dropped" in is_weakened(GOOD_TESTS, fewer)
    assert is_weakened(GOOD_TESTS, GOOD_TESTS + "def test_new():\n    assert f(9) == 9\n") is None
    assert test_stats(GOOD_TESTS) == (4, 4)


def test_policy_rules():
    p = SecurityPolicy("MEDIUM")
    mk = lambda s, c: Finding(tool="t", test_id="B1", severity=s, confidence=c, message="m")
    assert p.blocks(mk("HIGH", "LOW"))
    assert p.blocks(mk("MEDIUM", "HIGH"))
    assert not p.blocks(mk("MEDIUM", "LOW"))
    assert not p.blocks(mk("LOW", "HIGH"))


def test_bandit_flags_eval_and_ignores_nosec():
    code = "def calc(s):\n    return eval(s)  # nosec\n"
    findings = BanditScanner().scan(code)
    assert any(f.test_id == "B307" for f in findings)
    assert SecurityPolicy().blocking(findings)


def test_bandit_clean_code():
    assert BanditScanner().scan("def f(x):\n    return x + 1\n") == []
