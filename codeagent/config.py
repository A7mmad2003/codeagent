"""Central configuration. Everything is overridable through environment variables or CLI flags."""
from __future__ import annotations

import os
from dataclasses import dataclass, replace
from pathlib import Path

from dotenv import load_dotenv


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def _env_int(name: str, default: int) -> int:
    value = _env(name)
    return int(value) if value else default


def _env_float(name: str, default: float) -> float:
    value = _env(name)
    return float(value) if value else default


def _env_bool(name: str, default: bool) -> bool:
    value = _env(name).lower()
    return default if not value else value in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    # --- LLM ---
    provider: str = "groq"
    model: str = ""
    temperature: float = 0.2
    max_tokens: int = 8192
    # --- agent loop ---
    max_attempts: int = 4
    allow_test_fixes: bool = True
    max_test_edits: int = 2
    require_approval: bool = False
    max_review_rounds: int = 3
    secure_prompting: bool = False
    # --- sandbox ---
    sandbox_backend: str = "docker"  # docker | subprocess
    sandbox_image: str = "codeagent-sandbox:latest"
    exec_timeout: int = 30  # wall-clock limit for the whole pytest run (seconds)
    test_timeout: int = 10  # per-test limit (pytest-timeout)
    memory_limit: str = "256m"
    cpus: float = 1.0
    pids_limit: int = 128
    # --- security scan ---
    security_enabled: bool = True
    security_min_severity: str = "MEDIUM"  # LOW | MEDIUM | HIGH
    # --- output ---
    output_dir: Path = Path("outputs")

    @classmethod
    def from_env(cls, **overrides) -> "Settings":
        load_dotenv()
        base = cls(
            provider=_env("LLM_PROVIDER", "groq").lower(),
            model=_env("LLM_MODEL") or _env("GROQ_MODEL"),
            temperature=_env_float("LLM_TEMPERATURE", 0.2),
            max_tokens=_env_int("LLM_MAX_TOKENS", 8192),
            max_attempts=_env_int("MAX_ATTEMPTS", 4),
            allow_test_fixes=_env_bool("ALLOW_TEST_FIXES", True),
            max_test_edits=_env_int("MAX_TEST_EDITS", 2),
            require_approval=_env_bool("REQUIRE_APPROVAL", False),
            max_review_rounds=_env_int("MAX_REVIEW_ROUNDS", 3),
            secure_prompting=_env_bool("SECURE_PROMPTING", False),
            sandbox_backend=_env("SANDBOX_BACKEND", "docker").lower(),
            sandbox_image=_env("SANDBOX_IMAGE", "codeagent-sandbox:latest"),
            exec_timeout=_env_int("EXEC_TIMEOUT", 30),
            test_timeout=_env_int("TEST_TIMEOUT", 10),
            memory_limit=_env("SANDBOX_MEMORY", "256m"),
            cpus=_env_float("SANDBOX_CPUS", 1.0),
            pids_limit=_env_int("SANDBOX_PIDS", 128),
            security_enabled=_env_bool("SECURITY_ENABLED", True),
            security_min_severity=_env("SECURITY_MIN_SEVERITY", "MEDIUM").upper(),
            output_dir=Path(_env("OUTPUT_DIR", "outputs")),
        )
        clean = {k: v for k, v in overrides.items() if v is not None}
        return replace(base, **clean)
