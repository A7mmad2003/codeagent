"""Scanner interface and the severity policy that decides what blocks delivery."""
from __future__ import annotations

from typing import Protocol

from ..models import Finding

RANK = {"LOW": 1, "MEDIUM": 2, "HIGH": 3}


class Scanner(Protocol):
    name: str

    def scan(self, code: str) -> list[Finding]: ...


class SecurityPolicy:
    """HIGH severity always blocks. MEDIUM blocks when confidence is MEDIUM or HIGH.
    LOW is reported but never blocks (unless min_severity is lowered to LOW)."""

    def __init__(self, min_severity: str = "MEDIUM"):
        self.min_rank = RANK.get(min_severity.upper(), 2)

    def blocks(self, finding: Finding) -> bool:
        severity = RANK.get(finding.severity, 1)
        confidence = RANK.get(finding.confidence, 1)
        if severity < self.min_rank:
            return False
        if severity >= RANK["HIGH"]:
            return True
        return confidence >= RANK["MEDIUM"] or self.min_rank <= RANK["LOW"]

    def blocking(self, findings: list[Finding]) -> list[Finding]:
        return [f for f in findings if self.blocks(f)]
