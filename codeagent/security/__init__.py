from __future__ import annotations

from ..config import Settings
from .bandit_scanner import BanditScanner
from .base import RANK, Scanner, SecurityPolicy


def default_scanners(settings: Settings) -> list[Scanner]:
    """Extend this list (e.g. with a Semgrep scanner) to add more security checks."""
    return [BanditScanner()] if settings.security_enabled else []


__all__ = ["BanditScanner", "Scanner", "SecurityPolicy", "RANK", "default_scanners"]
