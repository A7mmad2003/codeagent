"""Bandit wrapper. Runs on the host as static analysis: the generated code is never executed here."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

from ..models import Finding


class BanditScanner:
    name = "bandit"

    def scan(self, code: str) -> list[Finding]:
        with tempfile.TemporaryDirectory(prefix="codeagent_scan_") as tmp:
            target = Path(tmp) / "solution.py"
            target.write_text(code, encoding="utf-8")
            proc = subprocess.run(
                # --ignore-nosec: a model must not "fix" a finding by adding `# nosec`
                [sys.executable, "-m", "bandit", "-f", "json", "--ignore-nosec", "-q", str(target)],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
            )
        out = proc.stdout
        start = out.find("{")
        if start == -1:
            raise RuntimeError((proc.stderr or "bandit produced no output").strip()[:300])
        data = json.loads(out[start:])
        return [
            Finding(
                tool=self.name,
                test_id=item.get("test_id", "B000"),
                severity=item.get("issue_severity", "LOW"),
                confidence=item.get("issue_confidence", "LOW"),
                message=item.get("issue_text", ""),
                line=int(item.get("line_number", 0)),
                snippet=(item.get("code") or "").strip(),
            )
            for item in data.get("results", [])
        ]
