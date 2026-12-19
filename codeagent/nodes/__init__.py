"""Node registry. To add a node: write `fn(state, ctx) -> dict`, add it here and wire it in graph.py."""
from .generation import analyze, generate_code, generate_tests
from .repair import diagnose, fix
from .report import report
from .review import human_review
from .verification import verify

NODES = {
    "analyze": analyze,
    "generate_tests": generate_tests,
    "generate_code": generate_code,
    "verify": verify,
    "diagnose": diagnose,
    "fix": fix,
    "human_review": human_review,
    "report": report,
}

__all__ = ["NODES"]
