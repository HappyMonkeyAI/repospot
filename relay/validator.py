"""
relay/validator.py

Minimal response-shape validator.
Keeps validation logic separate so it can grow independently of the HTTP client.

Current expected shape:
    {
        "ok": bool,               # required
        "model": str | None,      # optional
        "reply": str | None,      # optional
        "error": str | None,      # optional
    }

Future fields (e.g. "code_envelope", "file_path") will pass through untouched
because we only assert the shape of fields we know about.
"""

from __future__ import annotations
from typing import Any


class RelayResponseError(ValueError):
    """Raised when the relay response does not match the expected shape."""


def validate_relay_response(data: Any) -> dict:
    """
    Validate that *data* is a dict with at least an "ok" boolean field.
    Returns the dict unchanged if valid; raises RelayResponseError otherwise.

    Future fields are ignored (forward-compatible).
    """
    if not isinstance(data, dict):
        raise RelayResponseError(
            f"Expected a JSON object from relay, got {type(data).__name__}"
        )

    if "ok" not in data:
        raise RelayResponseError("Relay response missing required 'ok' field")

    if not isinstance(data["ok"], bool):
        raise RelayResponseError(
            f"'ok' field must be a bool, got {type(data['ok']).__name__}"
        )

    # Optional fields — reject anything that is neither str nor None
    for field in ("model", "reply", "error"):
        if field in data and not isinstance(data[field], (str, type(None))):
            raise RelayResponseError(
                f"'{field}' field must be str or null, got {type(data[field]).__name__}"
            )

    return data
