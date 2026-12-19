from __future__ import annotations

import json
import os
from pathlib import Path


def examples_path() -> Path:
    override = os.environ.get("CODEAGENT_EXAMPLES")
    return Path(override) if override else Path(__file__).resolve().parents[1] / "examples" / "tasks.json"


def load_examples() -> list[dict]:
    path = examples_path()
    if not path.exists():
        return []
    return json.loads(path.read_text(encoding="utf-8"))


def get_example(example_id: str) -> dict:
    for item in load_examples():
        if item["id"] == example_id:
            return item
    ids = ", ".join(i["id"] for i in load_examples())
    raise KeyError(f"unknown example {example_id!r}. Available: {ids}")
