"""Static checks on code and on generated tests (cheap defenses against weak or mirrored tests)."""
from __future__ import annotations

import ast
import difflib
from dataclasses import dataclass


@dataclass
class SyntaxIssue:
    file: str
    line: int
    message: str

    def __str__(self) -> str:
        return f"SyntaxError in {self.file} line {self.line}: {self.message}"


def check_syntax(source: str, filename: str) -> SyntaxIssue | None:
    try:
        ast.parse(source, filename=filename)
    except SyntaxError as exc:
        return SyntaxIssue(filename, exc.lineno or 0, exc.msg or "invalid syntax")
    return None


def _test_functions(tree: ast.AST) -> list[ast.FunctionDef | ast.AsyncFunctionDef]:
    return [
        n for n in ast.walk(tree)
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name.startswith("test")
    ]


def _count_assertions(node: ast.AST) -> int:
    total = 0
    for child in ast.walk(node):
        if isinstance(child, ast.Assert):
            total += 1
        elif isinstance(child, ast.With):
            for item in child.items:
                call = item.context_expr
                func = getattr(call, "func", None)
                name = getattr(func, "attr", None) or getattr(func, "id", None)
                if isinstance(call, ast.Call) and name in {"raises", "warns"}:
                    total += 1
    return total


def test_names(source: str) -> list[str]:
    try:
        return [f.name for f in _test_functions(ast.parse(source))]
    except SyntaxError:
        return []


def test_stats(source: str) -> tuple[int, int]:
    """(number of test functions, number of assertions)."""
    tree = ast.parse(source)
    return len(_test_functions(tree)), _count_assertions(tree)


test_names.__test__ = False  # not pytest tests
test_stats.__test__ = False


def validate_tests(source: str, entrypoints: list[str]) -> list[str]:
    """Return a list of problems; empty means the generated test file is acceptable."""
    issue = check_syntax(source, "test_solution.py")
    if issue:
        return [str(issue)]
    tree = ast.parse(source)
    problems: list[str] = []
    imports_solution = any(
        (isinstance(n, ast.ImportFrom) and n.module == "solution")
        or (isinstance(n, ast.Import) and any(a.name == "solution" for a in n.names))
        for n in ast.walk(tree)
    )
    if not imports_solution:
        problems.append(f"the file must import the code under test: from solution import {', '.join(entrypoints)}")
    funcs = _test_functions(tree)
    if len(funcs) < 3:
        problems.append(f"only {len(funcs)} test functions found; write at least 5")
    empty = [f.name for f in funcs if _count_assertions(f) == 0]
    if empty:
        problems.append("these tests contain no assertion: " + ", ".join(empty))
    return problems


def is_weakened(old_tests: str, new_tests: str) -> str | None:
    """Reason string if `new_tests` has fewer tests or assertions than `old_tests`."""
    try:
        old_n, old_a = test_stats(old_tests)
        new_n, new_a = test_stats(new_tests)
    except SyntaxError:
        return "the edited test file has a syntax error"
    if new_n < old_n:
        return f"test count dropped from {old_n} to {new_n}"
    if new_a < old_a:
        return f"assertion count dropped from {old_a} to {new_a}"
    return None


def make_diff(old: str, new: str, name: str) -> str:
    return "".join(
        difflib.unified_diff(
            old.splitlines(keepends=True), new.splitlines(keepends=True),
            fromfile=f"a/{name}", tofile=f"b/{name}",
        )
    )


def validate_code(source: str, entrypoints: list[str]) -> list[str]:
    """Cheap sanity check right after generation: an empty reply or missing entrypoints
    is re-asked immediately instead of burning a verify + diagnose + fix cycle.
    Syntax errors are NOT handled here: the repair loop deals with them deterministically."""
    if not source.strip():
        return ["the reply contained no code"]
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []
    defined: set[str] = set()
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            defined.add(node.name)
        elif isinstance(node, ast.Assign):
            defined.update(t.id for t in node.targets if isinstance(t, ast.Name))
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            defined.add(node.target.id)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            defined.update((a.asname or a.name).split(".")[0] for a in node.names)
    missing = [name for name in entrypoints if name not in defined]
    return [f"the module does not define: {', '.join(missing)}"] if missing else []
