"""Helpers to present a provider's model list: hide non-chat models, strongest (largest) first."""
from __future__ import annotations

import re

# Audio, speech, safety-classifier and embedding models cannot run the agent's prompts.
_NON_CHAT = ("whisper", "tts", "orpheus", "guard", "safeguard", "embed", "rerank", "moderation", "playai")
_SIZE = re.compile(r"(?<![\w.])(\d+(?:\.\d+)?)b(?![a-z])")


def is_chat_model(model_id: str) -> bool:
    lowered = model_id.lower()
    return not any(marker in lowered for marker in _NON_CHAT)


def _size_billions(model_id: str) -> float:
    sizes = [float(x) for x in _SIZE.findall(model_id.lower())]
    return max(sizes) if sizes else 0.0


def rank_models(model_ids: list[str], include_all: bool = False) -> list[str]:
    """Chat-capable models first-class; sorted by parameter count (largest first), then by name."""
    kept = [m for m in model_ids if include_all or is_chat_model(m)]
    return sorted(kept, key=lambda m: (-_size_billions(m), m))
