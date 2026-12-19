"""Dependency container injected into every node (LLM, runner, scanners, policy, settings)."""
from __future__ import annotations

from dataclasses import dataclass

from .config import Settings
from .llm import BaseLLM, create_llm
from .sandbox import Runner, create_runner
from .security import Scanner, SecurityPolicy, default_scanners


@dataclass
class Context:
    settings: Settings
    llm: BaseLLM
    runner: Runner
    scanners: list[Scanner]
    policy: SecurityPolicy


def build_context(settings: Settings, llm: BaseLLM | None = None, runner: Runner | None = None) -> Context:
    return Context(
        settings=settings,
        llm=llm or create_llm(settings),
        runner=runner or create_runner(settings),
        scanners=default_scanners(settings),
        policy=SecurityPolicy(settings.security_min_severity),
    )
