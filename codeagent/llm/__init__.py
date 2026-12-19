"""LLM provider registry. Add a provider with `register_provider("name", factory)`."""
from __future__ import annotations

from typing import Callable

from ..config import Settings
from .base import BaseLLM, LLMError, LLMStats
from .groq_client import GroqLLM

ProviderFactory = Callable[[Settings], BaseLLM]

PROVIDERS: dict[str, ProviderFactory] = {
    "groq": lambda s: GroqLLM(s.model, s.temperature, s.max_tokens),
}


def register_provider(name: str, factory: ProviderFactory) -> None:
    PROVIDERS[name.lower()] = factory


def create_llm(settings: Settings) -> BaseLLM:
    try:
        factory = PROVIDERS[settings.provider]
    except KeyError:
        raise LLMError(
            f"Unknown LLM provider {settings.provider!r}. Available: {', '.join(PROVIDERS)}"
        ) from None
    return factory(settings)


__all__ = ["BaseLLM", "LLMError", "LLMStats", "GroqLLM", "create_llm", "register_provider"]
