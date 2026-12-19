"""Pydantic data models shared by every component. The graph state stores them as plain dicts."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator


class Spec(BaseModel):
    """Structured specification produced by the Analyze node."""

    summary: str
    entrypoints: list[str] = Field(min_length=1)
    signatures: list[str] = Field(default_factory=list)
    requirements: list[str] = Field(min_length=1)
    edge_cases: list[str] = Field(default_factory=list)
    constraints: list[str] = Field(default_factory=list)

    @field_validator("entrypoints")
    @classmethod
    def _identifiers(cls, names: list[str]) -> list[str]:
        for name in names:
            if not name.isidentifier():
                raise ValueError(f"entrypoint {name!r} is not a valid Python identifier")
        return names


class ExecResult(BaseModel):
    passed: bool
    exit_code: int
    stdout: str = ""
    stderr: str = ""
    timed_out: bool = False
    failed_tests: list[str] = Field(default_factory=list)
    passed_count: int = 0
    failed_count: int = 0
    duration_s: float = 0.0
    backend: str = ""

    @property
    def combined(self) -> str:
        return "\n".join(part for part in (self.stdout, self.stderr) if part.strip())


class Finding(BaseModel):
    tool: str
    test_id: str
    severity: str  # LOW | MEDIUM | HIGH
    confidence: str  # LOW | MEDIUM | HIGH
    message: str
    line: int = 0
    snippet: str = ""

    @field_validator("severity", "confidence")
    @classmethod
    def _upper(cls, value: str) -> str:
        return value.upper()


class DiagnosisJudgement(BaseModel):
    """The part of the diagnosis that the LLM decides."""

    root_cause: str
    fix_target: Literal["code", "tests"]
    fix_hint: str


class Diagnosis(BaseModel):
    category: Literal[
        "syntax", "timeout", "runtime", "assertion", "security", "human_feedback"
    ]
    root_cause: str
    fix_target: Literal["code", "tests"]
    fix_hint: str
