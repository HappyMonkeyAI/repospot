"""
swarm/review.py

Single-file review flow: reads a file, builds the relay envelope, calls the
FC relay, and returns a structured ReviewResult.

This is the core product loop for the MVP:

    file path
        → read contents
        → build {prompt, code_envelope, file_path}
        → call_relay(...)
        → ReviewResult

The relay client is not modified — this layer is responsible for constructing
the right payload shape.

Temporary fallback behaviour (requirement 4):
    If RELAY_LEGACY_MODE=1 is set in the environment, the code_envelope is
    embedded directly in the prompt string, so backends that only honour the
    "prompt" field still receive the code. The flag is logged as a warning
    so it's obvious when the fallback is active.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from relay.client import call_relay, RelayError

_log = logging.getLogger(__name__)

# Detect legacy-mode fallback at import time so it's set once.
_LEGACY_MODE: bool = os.environ.get("RELAY_LEGACY_MODE", "0").strip() == "1"

if _LEGACY_MODE:
    _log.warning(
        "RELAY_LEGACY_MODE=1 — merging code_envelope into prompt. "
        "Disable once the backend honours all three fields."
    )

# Default review prompt. Can be overridden per-call.
DEFAULT_REVIEW_PROMPT = (
    "Review this file for correctness and suggest one improvement. "
    "Be concise. Focus on the most impactful issue."
)

# Max file size to send — protect against accidentally sending huge binaries.
MAX_FILE_BYTES = 32_000  # ~32 KB, well within Qwen's context window for MVP


@dataclass
class ReviewResult:
    """Structured result returned from a single-file review."""

    file_path: str
    model: str
    reply: str
    prompt_used: str
    ok: bool = True
    error: Optional[str] = None

    def was_legacy_mode(self) -> bool:
        return _LEGACY_MODE


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def review_file(
    path: str | Path,
    prompt: str = DEFAULT_REVIEW_PROMPT,
) -> ReviewResult:
    """
    Read *path*, send its contents to the FC relay for review, and return a
    ReviewResult.

    Parameters
    ----------
    path : str | Path
        The file to review.
    prompt : str
        The review instruction forwarded as the "prompt" field.

    Returns
    -------
    ReviewResult
        Always returns a ReviewResult. On relay failure, `ok=False` and
        `error` contains the human-readable reason.

    Raises
    ------
    FileNotFoundError
        If *path* does not exist (caller's responsibility to handle).
    ValueError
        If the file exceeds MAX_FILE_BYTES.
    """
    p = Path(path)

    if not p.exists():
        raise FileNotFoundError(f"File not found: {path}")

    # Read file content
    try:
        code = p.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        code = p.read_text(encoding="latin-1")

    if len(code.encode("utf-8")) > MAX_FILE_BYTES:
        raise ValueError(
            f"{path} is {len(code.encode('utf-8'))} bytes — "
            f"exceeds the {MAX_FILE_BYTES}-byte MVP limit. "
            "Trim the file or increase MAX_FILE_BYTES."
        )

    # Build relay call
    if _LEGACY_MODE:
        # Fallback: merge everything into prompt so older FC handlers work.
        merged_prompt = (
            f"{prompt}\n\n"
            f"File: {p}\n\n"
            f"```\n{code}\n```"
        )
        _log.debug("legacy mode — sending merged prompt only")
        try:
            result = call_relay(merged_prompt)
        except RelayError as exc:
            return ReviewResult(
                file_path=str(p),
                model="unknown",
                reply="",
                prompt_used=merged_prompt,
                ok=False,
                error=str(exc),
            )
    else:
        # Normal mode: send all three fields separately.
        _log.debug("sending prompt + code_envelope + file_path")
        try:
            result = call_relay(
                prompt,
                code_envelope=code,
                file_path=str(p),
            )
        except RelayError as exc:
            return ReviewResult(
                file_path=str(p),
                model="unknown",
                reply="",
                prompt_used=prompt,
                ok=False,
                error=str(exc),
            )

    return ReviewResult(
        file_path=str(p),
        model=result.get("model") or "unknown",
        reply=result.get("reply") or "",
        prompt_used=prompt,
        ok=True,
    )
