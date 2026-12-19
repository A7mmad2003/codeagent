"""Groq provider (OpenAI-style chat API) with rate-limit aware retries."""
from __future__ import annotations

import os
import time

from .base import BaseLLM, LLMError

RETRYABLE_STATUS = {429, 500, 502, 503, 504}


class GroqLLM(BaseLLM):
    name = "groq"

    def __init__(
        self,
        model: str,
        temperature: float = 0.2,
        max_tokens: int = 8192,
        api_key: str | None = None,
        max_retries: int = 6,
    ):
        super().__init__(model, temperature, max_tokens)
        try:
            import groq
        except ImportError as exc:  # pragma: no cover
            raise LLMError("The 'groq' package is missing: pip install groq") from exc
        key = api_key or os.environ.get("GROQ_API_KEY", "").strip()
        if not key:
            raise LLMError("GROQ_API_KEY is not set. Put it in a .env file (see .env.example).")
        if not model:
            raise LLMError(
                "No model configured. Run `python -m codeagent models` to list the models "
                "your account can use, then set LLM_MODEL in .env."
            )
        self._groq = groq
        self.max_retries = max_retries
        self.client = groq.Groq(api_key=key, max_retries=0)  # retries are handled below

    def list_models(self) -> list[str]:
        try:
            return sorted(m.id for m in self.client.models.list().data)
        except self._groq.APIStatusError as exc:
            raise LLMError(f"Groq API error {exc.status_code}: {exc.message}") from exc
        except self._groq.APIConnectionError as exc:
            raise LLMError(f"Cannot reach the Groq API: {exc}") from exc

    def _chat(self, messages: list[dict], *, json_mode: bool, temperature: float) -> str:
        kwargs: dict = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": self.max_tokens,
        }
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}
        groq = self._groq
        for attempt in range(self.max_retries + 1):
            try:
                response = self.client.chat.completions.create(**kwargs)
            except groq.APIStatusError as exc:
                if exc.status_code in RETRYABLE_STATUS and attempt < self.max_retries:
                    time.sleep(self._delay(exc, attempt))
                    continue
                raise LLMError(f"Groq API error {exc.status_code}: {exc.message}") from exc
            except groq.APIConnectionError as exc:  # includes timeouts
                if attempt < self.max_retries:
                    time.sleep(min(2 ** (attempt + 1), 30))
                    continue
                raise LLMError(f"Cannot reach the Groq API: {exc}") from exc
            usage = getattr(response, "usage", None)
            self.stats.calls += 1
            if usage:
                self.stats.prompt_tokens += usage.prompt_tokens or 0
                self.stats.completion_tokens += usage.completion_tokens or 0
            choice = response.choices[0]
            self.last_finish_reason = choice.finish_reason
            return choice.message.content or ""
        raise LLMError("Groq retries exhausted")  # pragma: no cover

    @staticmethod
    def _delay(exc, attempt: int) -> float:
        header = None
        try:
            header = exc.response.headers.get("retry-after")
        except Exception:  # noqa: BLE001
            pass
        if header:
            try:
                wait = float(header)
            except ValueError:
                wait = 2 ** (attempt + 1)
            if wait > 180:
                raise LLMError(
                    f"Rate limit asks for a {int(wait)}s wait (probably the daily quota). "
                    "Switch model or try later."
                ) from exc
            return wait + 0.5
        return min(2 ** (attempt + 1), 60)
