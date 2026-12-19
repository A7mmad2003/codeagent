"""Helpers for turning raw LLM text into code or JSON."""
from __future__ import annotations

import json
import re

_THINK = re.compile(r"<think>.*?</think>", re.S | re.I)
_FENCE = re.compile(r"```[ \t]*([\w+-]*)[^\r\n]*\r?\n(.*?)```", re.S)
_OPEN_FENCE = re.compile(r"```[ \t]*[\w+-]*[^\r\n]*\r?\n(.*)$", re.S)


def strip_reasoning(text: str) -> str:
    """Remove <think>...</think> blocks emitted by reasoning models."""
    return _THINK.sub("", text).strip()


def extract_code(text: str) -> str:
    """Return the Python code from a model reply (longest fenced block; tolerant of truncation)."""
    text = strip_reasoning(text)
    blocks = [(lang.lower(), body) for lang, body in _FENCE.findall(text)]
    python_blocks = [b for lang, b in blocks if lang in {"python", "py", "python3", ""}]
    candidates = python_blocks or [b for _, b in blocks]
    if candidates:
        return max(candidates, key=len).strip("\n") + "\n"
    open_block = _OPEN_FENCE.search(text)  # unterminated fence (truncated output)
    if open_block:
        return open_block.group(1).strip("\n") + "\n"
    return text.strip("\n") + "\n"


def parse_json_object(text: str) -> dict:
    """Parse the first JSON object found in a model reply."""
    text = strip_reasoning(text)
    fenced = _FENCE.search(text)
    if fenced:
        text = fenced.group(2)
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end < start:
        raise ValueError("no JSON object found in the reply")
    return json.loads(text[start : end + 1])
