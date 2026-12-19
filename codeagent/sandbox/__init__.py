"""Execution backends. Add one by implementing `Runner` and registering it in BACKENDS."""
from __future__ import annotations

from typing import Callable

from ..config import Settings
from .base import Runner, RunnerError
from .docker_runner import DockerRunner
from .subprocess_runner import SubprocessRunner

BACKENDS: dict[str, Callable[[Settings], Runner]] = {
    "docker": DockerRunner,
    "subprocess": SubprocessRunner,
}


def create_runner(settings: Settings) -> Runner:
    try:
        factory = BACKENDS[settings.sandbox_backend]
    except KeyError:
        raise RunnerError(
            f"Unknown sandbox backend {settings.sandbox_backend!r}. Available: {', '.join(BACKENDS)}"
        ) from None
    return factory(settings)


__all__ = ["Runner", "RunnerError", "DockerRunner", "SubprocessRunner", "create_runner"]
