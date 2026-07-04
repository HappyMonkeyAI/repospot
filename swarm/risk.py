"""
swarm/risk.py

Risk scorer — assigns each file a Risk score in [0, 100].

Formula (from README):
    Risk = 0.5 × C_norm + 0.3 × S_count + 0.2 × H_churn

Components:
    C_norm   — complexity: (lines × avg_nesting_depth), scaled 0–100
    S_count  — sensitivity: regex hits on known danger patterns, 10 pts each, capped 100
    H_churn  — git churn: commits touching file in last 90 days × 5, capped 100

Threshold: Risk ≥ 65 → file is targeted for review.

No external deps — stdlib only.
"""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

# ---------------------------------------------------------------------------
# Sensitivity patterns (10 pts each, capped at 100)
# ---------------------------------------------------------------------------
_SENSITIVITY_PATTERNS: list[re.Pattern] = [
    re.compile(p, re.IGNORECASE)
    for p in [
        r"\beval\b",
        r"\bexec\b",
        r"\bpassword\b",
        r"\bsecret\b",
        r"\bcrypto\b",
        r"\bJWT\b",
        r"\$_POST\b",
        r"\$_GET\b",
        r"\bdb_query\b",
        r"\bprocess\.env\b",
        r"\bquery\b",
    ]
]

RISK_THRESHOLD = 65  # files with Risk >= this are targeted


@dataclass
class RiskScore:
    file_path: str
    c_norm: float     # 0–100
    s_count: float    # 0–100
    h_churn: float    # 0–100
    risk: float       # 0–100
    targeted: bool    # risk >= RISK_THRESHOLD

    def row(self) -> tuple:
        """Return display columns for the risk matrix."""
        tag = "◄── TARGETED" if self.targeted else ""
        return (
            self.file_path,
            f"{self.c_norm:.0f}",
            f"{self.s_count:.0f}",
            f"{self.h_churn:.0f}",
            f"{self.risk:.0f}",
            tag,
        )


# ---------------------------------------------------------------------------
# Scoring helpers
# ---------------------------------------------------------------------------

def _complexity(text: str) -> float:
    """
    Approximate nesting depth per line and combine with line count.
    Uses indent width as a proxy for depth (4 spaces or 1 tab = 1 level).
    """
    lines = text.splitlines()
    if not lines:
        return 0.0

    depths = []
    for line in lines:
        if not line.strip():
            continue
        # count leading spaces/tabs
        leading = len(line) - len(line.lstrip())
        depths.append(leading // 4 + 1)  # min depth 1

    avg_depth = sum(depths) / len(depths) if depths else 1.0
    raw = len(lines) * avg_depth
    # Scale: 500 raw → 100, linear, capped
    return min(raw / 5.0, 100.0)


def _sensitivity(text: str) -> float:
    hits = sum(1 for p in _SENSITIVITY_PATTERNS if p.search(text))
    return min(hits * 10.0, 100.0)


def _churn(path: Path) -> float:
    """Count commits touching *path* in the last 90 days via git log."""
    try:
        result = subprocess.run(
            [
                "git", "log",
                "--since=90 days ago",
                "--oneline",
                "--",
                str(path),
            ],
            capture_output=True,
            text=True,
            timeout=10,
            cwd=path.parent if path.parent.exists() else None,
        )
        count = len(result.stdout.strip().splitlines())
        return min(count * 5.0, 100.0)
    except Exception:
        return 0.0  # git not available or not a repo — treat as no churn


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def score_file(path: str | Path) -> RiskScore:
    """
    Compute and return a RiskScore for the file at *path*.

    The file must be readable as UTF-8 (or latin-1 fallback).
    """
    p = Path(path)

    try:
        text = p.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        text = p.read_text(encoding="latin-1")

    c = _complexity(text)
    s = _sensitivity(text)
    h = _churn(p)
    risk = round(0.5 * c + 0.3 * s + 0.2 * h, 1)

    return RiskScore(
        file_path=str(path),
        c_norm=round(c, 1),
        s_count=round(s, 1),
        h_churn=round(h, 1),
        risk=risk,
        targeted=risk >= RISK_THRESHOLD,
    )
