#!/usr/bin/env python3
"""
repospot.py — repo.spot CLI

Usage:
    python repospot.py <file>              # review a single file
    python repospot.py --repo <dir>        # score all files, review targeted ones
    python repospot.py --score <file>      # risk-score only, no review
    python repospot.py --ping              # health-check the FC relay

Environment:
    RELAY_ENDPOINT_URL   FC endpoint (set in .env or shell)
    RELAY_LEGACY_MODE=1  merge code_envelope into prompt for older backends
    RELAY_DEBUG=1        verbose HTTP logging

No extra libraries. Stdlib only beyond relay/ and swarm/.
"""

from __future__ import annotations

import sys
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(dotenv_path=Path(__file__).parent / ".env")

# --- public imports ---------------------------------------------------------
from relay.client import RelayError, RelayAuthError, ping_relay
from relay.config import RELAY_ENDPOINT_URL
from swarm.review import review_file, ReviewResult
from swarm.risk import score_file, RiskScore, RISK_THRESHOLD


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Rendering
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

_W = 68  # console width

def _rule(char: str = "━") -> None:
    print(char * _W)


def _header() -> None:
    print()
    _rule()
    print(f"  repo.spot   │   {RELAY_ENDPOINT_URL}")
    _rule()
    print()


def _render_risk_matrix(scores: list[RiskScore]) -> None:
    """Print the risk matrix table."""
    _rule()
    print(f"  {'File':<36} {'C':>5} {'S':>5} {'H':>5} {'Risk':>5}  ")
    _rule()
    for s in scores:
        tag = "◄── TARGETED" if s.targeted else ""
        name = s.file_path
        if len(name) > 36:
            name = "…" + name[-35:]
        print(f"  {name:<36} {s.c_norm:>5.0f} {s.s_count:>5.0f} {s.h_churn:>5.0f} {s.risk:>5.0f}  {tag}")
    _rule()
    print()


def _render_review(result: ReviewResult) -> None:
    """Print a single review result in a readable format."""
    if not result.ok:
        print(f"\n❌  Review failed for {result.file_path}")
        print(f"    {result.error}")
        print()
        return

    print(f"\n✅  [{result.model}]  {result.file_path}")
    print()
    # Indent reply by 2 spaces for readability
    for line in result.reply.splitlines():
        print(f"  {line}")
    print()
    _rule("─")
    print()


def _render_error(label: str, detail: str) -> None:
    print(f"\n❌  {label}: {detail}\n", file=sys.stderr)


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Commands
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

def cmd_ping() -> None:
    print(f"⏳  Pinging {RELAY_ENDPOINT_URL} …", flush=True)
    try:
        info = ping_relay()
        print(f"✅  Relay is up: {info}\n")
    except RelayAuthError as exc:
        _render_error("Authentication failed", str(exc))
        sys.exit(1)
    except RelayError as exc:
        _render_error("Ping failed", str(exc))
        sys.exit(1)


def cmd_score(path: str) -> None:
    """Risk-score a single file and print the result."""
    try:
        s = score_file(path)
    except (FileNotFoundError, PermissionError) as exc:
        _render_error("Cannot score file", str(exc))
        sys.exit(1)

    _rule()
    print(f"  Risk score: {path}")
    _rule()
    print(f"  C_norm  (complexity) : {s.c_norm:>6.1f}")
    print(f"  S_count (sensitivity): {s.s_count:>6.1f}")
    print(f"  H_churn (git churn)  : {s.h_churn:>6.1f}")
    print(f"  ──────────────────────────────")
    print(f"  Risk                 : {s.risk:>6.1f}  {'← TARGETED' if s.targeted else ''}")
    _rule()
    print()


def cmd_review_file(path: str) -> None:
    """Review a single file: score it, then send to relay."""
    print(f"⏳  Scoring {path} …", flush=True)
    try:
        score = score_file(path)
    except (FileNotFoundError, PermissionError) as exc:
        _render_error("Cannot read file", str(exc))
        sys.exit(1)

    _render_risk_matrix([score])

    print(f"⏳  Sending {path} to relay …", flush=True)
    try:
        result = review_file(path)
    except (FileNotFoundError, ValueError) as exc:
        _render_error("Review failed", str(exc))
        sys.exit(1)

    _render_review(result)


def cmd_review_repo(repo_path: str) -> None:
    """
    Walk a directory, score all source files, then review targeted ones.

    Source files: .py, .js, .ts, .go, .rb, .php, .java, .c, .cpp, .cs, .sh
    """
    root = Path(repo_path)
    if not root.is_dir():
        _render_error("Not a directory", repo_path)
        sys.exit(1)

    SOURCE_EXTS = {
        ".py", ".js", ".ts", ".go", ".rb", ".php",
        ".java", ".c", ".cpp", ".cs", ".sh", ".rs",
    }

    print(f"⏳  Scanning {repo_path} …", flush=True)

    # Collect scoreable files (skip hidden dirs, .venv, node_modules)
    candidates: list[Path] = []
    for p in sorted(root.rglob("*")):
        if p.is_dir():
            continue
        # Skip hidden directories and common noise
        if any(part.startswith(".") or part in {"node_modules", ".venv", "__pycache__", "dist", "build"}
               for part in p.parts):
            continue
        if p.suffix.lower() in SOURCE_EXTS:
            candidates.append(p)

    if not candidates:
        print(f"  No source files found in {repo_path}\n")
        return

    # Score all files
    scores: list[RiskScore] = []
    for p in candidates:
        try:
            scores.append(score_file(p))
        except Exception:
            pass  # unreadable file — skip silently

    # Sort by risk descending
    scores.sort(key=lambda s: s.risk, reverse=True)

    print(f"  Found {len(scores)} source file(s). "
          f"Threshold: Risk ≥ {RISK_THRESHOLD}\n")
    _render_risk_matrix(scores)

    targeted = [s for s in scores if s.targeted]

    if not targeted:
        print(f"  No files exceed the risk threshold ({RISK_THRESHOLD}). "
              f"Repo looks clean.\n")
        return

    print(f"  Reviewing {len(targeted)} targeted file(s)…\n")
    _rule()
    print()

    for s in targeted:
        print(f"⏳  [{s.file_path}]  Risk={s.risk:.0f}", flush=True)
        try:
            result = review_file(s.file_path)
        except (FileNotFoundError, ValueError) as exc:
            _render_error("Skipped", str(exc))
            continue
        _render_review(result)


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Entry point
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

def _usage() -> None:
    print(__doc__)
    sys.exit(0)


def main() -> None:
    _header()
    args = sys.argv[1:]

    if not args or args[0] in {"-h", "--help"}:
        _usage()

    if args[0] == "--ping":
        cmd_ping()

    elif args[0] == "--score" and len(args) >= 2:
        cmd_score(args[1])

    elif args[0] == "--repo" and len(args) >= 2:
        cmd_review_repo(args[1])

    elif not args[0].startswith("--"):
        # Bare file path
        cmd_review_file(args[0])

    else:
        print(f"Unknown argument: {args[0]}")
        _usage()


if __name__ == "__main__":
    main()
