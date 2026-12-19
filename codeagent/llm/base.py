"""Provider-independent LLM interface. A new provider only has to implement `_chat`."""
from __future__ import annotations

import json
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from .utils import extract_code, parse_json_object, strip_reasoning

T = TypeVar("T", bound=BaseModel)


class LLMError(RuntimeError):
    """Configuration or API failure that retrying will not fix."""


@dataclass
class LLMStats:
    calls: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens


class BaseLLM(ABC):
    name = "base"

    def __init__(self, model: str, temperature: float = 0.2, max_tokens: int = 8192):
        self.model = model
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.stats = LLMStats()
        self.last_finish_reason: str | None = None  # e.g. 'stop' or 'length' (output was cut off)

    @abstractmethod
    def _chat(self, messages: list[dict], *, json_mode: bool, temperature: float) -> str:
        """Send chat messages, update self.stats, return the raw text reply."""

    def list_models(self) -> list[str]:
        """Model ids this provider offers. Providers that can list them should override this."""
        return [self.model]

    # ---- public API used by the nodes -------------------------------------------------
    def complete(self, system: str, user: str, temperature: float | None = None) -> str:
        messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        reply = self._chat(messages, json_mode=False, temperature=self._temp(temperature))
        return strip_reasoning(reply)

    def complete_code(self, system: str, user: str, temperature: float | None = None) -> str:
        return extract_code(self.complete(system, user, temperature))

    def complete_json(self, system: str, user: str, schema: type[T], retries: int = 2) -> T:
        """Ask for a JSON object, validate it with Pydantic, and re-ask with the error on failure."""
        schema_text = json.dumps(schema.model_json_schema(), indent=2)
        full_system = (
            f"{system}\n\nRespond with ONE JSON object and nothing else (no markdown, no prose). "
            f"It must validate against this JSON Schema:\n{schema_text}"
        )
        messages = [{"role": "system", "content": full_system}, {"role": "user", "content": user}]
        last_error = "unknown error"
        for _ in range(retries + 1):
            raw = self._chat(messages, json_mode=True, temperature=self._temp(0.0))
            try:
                return schema.model_validate(parse_json_object(raw))
            except (ValueError, ValidationError) as exc:
                last_error = str(exc)[:600]
                messages = messages + [
                    {"role": "assistant", "content": raw[:2000]},
                    {
                        "role": "user",
                        "content": f"That reply was invalid JSON for the schema: {last_error}\n"
                        "Reply again with only the corrected JSON object.",
                    },
                ]
        raise LLMError(f"model did not return valid JSON after {retries + 1} tries: {last_error}")

    def _temp(self, override: float | None) -> float:
        return self.temperature if override is None else override
