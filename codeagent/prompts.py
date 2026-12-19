"""All prompts in one place. Each node has one system prompt and one user-message builder."""
from __future__ import annotations

from .models import Diagnosis, Finding, Spec

ANALYZE_SYSTEM = """You are a senior Python engineer. Turn the user's programming task into a precise, testable specification.
Rules:
- The solution is ONE module named solution.py using only the Python 3 standard library.
- entrypoints: names of the top-level functions or classes solution.py must define (the public API the tests import).
- signatures: one full Python signature per entrypoint, with type hints.
- requirements: ATOMIC, verifiable behaviours: exactly one behaviour per item, never several rules in one sentence. Usually 4 to 8 items: normal behaviour, ordering/ties/mutation rules, and each error condition with the exact exception type raised.
- edge_cases: one boundary or error situation per item (empty input, single element, duplicates, invalid types...).
- If the task leaves a detail open, choose the most conventional behaviour and state that choice explicitly in the requirements, so tests and code agree on it.
- Do not write any code."""

TESTS_SYSTEM = """You are a meticulous QA engineer writing a pytest suite from a specification. You have NOT seen the implementation and must not assume anything about its internals.
Rules:
- Output exactly one ```python code block containing the complete file test_solution.py.
- Import the public API with: from solution import <names>  (names are given in the spec).
- Write 8 to 15 small, independent test functions named test_*. Cover every requirement and every listed edge case, including error cases (use pytest.raises).
- Every test must contain at least one assert (or pytest.raises). Prefer exact expected values you can verify by hand.
- One behaviour per test. Keep inputs small (at most 4 elements) and work out every expected value by hand, step by step, before writing the assert. If you cannot be certain of an exact value, assert a property of the result instead. A wrong expected value is worse than a missing test.
- Test only behaviour stated in the spec. Never test private helpers.
- Deterministic and fast: no network, no sleeping, no unseeded randomness, no files outside tmp_path.
- Use only pytest and the standard library."""

CODE_SYSTEM = """You are an expert Python developer. Implement the specification as a single module solution.py.
Rules:
- Output exactly one ```python code block containing the complete file.
- Define every entrypoint named in the spec with exactly the given signature.
- Python standard library only. No tests, no input(), no top-level side effects, no __main__ block.
- Raise the exceptions the spec requires and follow the stated behaviours literally.
- Write clear, correct code with type hints and short docstrings."""

SECURE_ADDENDUM = """
- Write secure code: never use eval/exec, shell=True, pickle on untrusted data, hard-coded secrets, or weak hashes (md5/sha1) for security purposes."""

DIAGNOSE_SYSTEM = """You are a debugging expert. A generated Python solution and its generated pytest suite were run and something is wrong. Find the root cause and decide which file must change.
Rules:
- fix_target = "tests" ONLY if a failing test contradicts the specification, has a wrong expected value, or has a bug of its own. Otherwise "code".
- If human reviewer feedback is given, it overrides the specification where they conflict; choose "tests" only when the tests must change to reflect the new requirement, and "code" otherwise.
- root_cause: 1 to 3 specific sentences (function, input, expected vs actual).
- fix_hint: a concrete instruction for the engineer who will edit the file."""

FIX_SYSTEM = """You are an expert Python engineer repairing one file. You receive the specification, the file to fix, a diagnosis, and the evidence (test output and/or security findings).
Rules:
- Output exactly one ```python code block with the COMPLETE corrected file. No explanations.
- Keep every entrypoint name and signature from the spec.
- When fixing solution.py: make the tests pass; the tests are the reference and must not be changed.
- When fixing test_solution.py: correct only the wrong expectation(s). Keep every other test. NEVER delete tests or weaken or remove assertions.
- For security findings: replace the vulnerable construct with a safe alternative. NEVER add '# nosec' or 'noqa' comments; they are ignored by the scanner.
- Make the SMALLEST change that fixes the problem: keep names, structure, comments and formatting of everything that already works. Do not add docstrings or reformat unrelated code.
- Before answering, re-read every test and every edge case in the spec: your change must not break anything that currently passes (for example whitespace handling, empty input, error types).
- Python standard library only."""


def format_spec(spec: Spec) -> str:
    def bullets(items: list[str]) -> str:
        return "\n".join(f"- {i}" for i in items) or "- (none)"

    return (
        f"Summary: {spec.summary}\n"
        f"Entrypoints: {', '.join(spec.entrypoints)}\n"
        f"Signatures:\n{bullets(spec.signatures)}\n"
        f"Requirements:\n{bullets(spec.requirements)}\n"
        f"Edge cases:\n{bullets(spec.edge_cases)}\n"
        f"Constraints:\n{bullets(spec.constraints)}"
    )


def format_findings(findings: list[Finding]) -> str:
    return "\n".join(
        f"- {f.test_id} [{f.severity}/{f.confidence}] line {f.line}: {f.message}\n    {f.snippet.splitlines()[0] if f.snippet else ''}"
        for f in findings
    ) or "(none)"


def analyze_user(task: str) -> str:
    return f"Programming task:\n{task}"


def tests_user(spec: Spec, previous: str | None = None, problems: list[str] | None = None) -> str:
    text = f"Specification:\n{format_spec(spec)}\n\nWrite test_solution.py."
    if previous and problems:
        text += (
            "\n\nYour previous attempt had these problems, fix them:\n- " + "\n- ".join(problems)
            + f"\n\nPrevious attempt:\n```python\n{previous}\n```"
        )
    return text


def code_user(
    spec: Spec, test_names: list[str], previous: str | None = None, problems: list[str] | None = None
) -> str:
    text = (
        f"Specification:\n{format_spec(spec)}\n\n"
        f"A hidden pytest suite will check your code. Its test names (bodies are not shown):\n"
        + "\n".join(f"- {n}" for n in test_names)
        + "\n\nWrite solution.py."
    )
    if problems:
        text += (
            "\n\nYour previous answer was unusable: " + "; ".join(problems)
            + ". Reply with the COMPLETE solution.py inside one ```python code block."
        )
        if previous and previous.strip():
            text += f"\n\nPrevious answer:\n```python\n{previous}\n```"
    return text


def diagnose_user(spec: Spec, code: str, tests: str, category: str, evidence: str) -> str:
    return (
        f"Specification:\n{format_spec(spec)}\n\n"
        f"solution.py:\n```python\n{code}\n```\n\n"
        f"test_solution.py:\n```python\n{tests}\n```\n\n"
        f"Failure category (pre-classified): {category}\n"
        f"Evidence:\n{evidence}"
    )


def fix_user(
    spec: Spec, diagnosis: Diagnosis, target: str, current: str, other: str,
    evidence: str, repeated: bool,
) -> str:
    filename = "solution.py" if target == "code" else "test_solution.py"
    other_name = "test_solution.py" if target == "code" else "solution.py"
    text = (
        f"Specification:\n{format_spec(spec)}\n\n"
        f"Diagnosis ({diagnosis.category}): {diagnosis.root_cause}\nHint: {diagnosis.fix_hint}\n\n"
        f"Evidence:\n{evidence}\n\n"
        f"{other_name} (read-only context):\n```python\n{other}\n```\n\n"
        f"{filename} (the file to fix):\n```python\n{current}\n```\n\n"
        f"Return the complete corrected {filename}."
    )
    if repeated:
        text += (
            "\n\nIMPORTANT: the previous fix did not change the failure. "
            "Do not repeat it; take a substantially different approach."
        )
    return text
