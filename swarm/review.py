"""
swarm/review.py

Single-file review flow: reads a file, builds the relay envelope, calls the
FC relay, and returns a structured ReviewResult.

Product loop:

    file path
        → read contents
        → call_relay(prompt, code_envelope=..., file_path=...)
        → ReviewResult

The backend (app.py on FC) assembles all three fields into a structured user
message before forwarding to Qwen. No client-side merging is needed.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from relay.client import call_relay, RelayError

_log = logging.getLogger(__name__)

# Default review instruction. Can be overridden per-call.
DEFAULT_REVIEW_PROMPT = (
    "Review this file for correctness and suggest one improvement. "
    "Be concise. Focus on the most impactful issue."
)

# Max file size — guards against sending large binaries.
# ~32 KB stays well within Qwen's context window for the MVP.
MAX_FILE_BYTES = 32_000


@dataclass
class ReviewResult:
    """Structured result from a single-file review."""

    file_path: str
    model: str
    reply: str
    prompt_used: str
    ok: bool = True
    error: Optional[str] = None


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

    Sends three discrete fields to the backend:
        prompt        — the review instruction
        code_envelope — the file contents
        file_path     — the file path (for context in the model's reply)

    The backend (app.py) combines these into a structured user message before
    calling Qwen. No merging happens client-side.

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
        If *path* does not exist.
    ValueError
        If the file exceeds MAX_FILE_BYTES.
    """
    p = Path(path)

    if not p.exists():
        raise FileNotFoundError(f"File not found: {path}")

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

    _log.debug("review_file: sending %s to relay", p)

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
