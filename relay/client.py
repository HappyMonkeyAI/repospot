"""
relay/client.py

Thin HTTP client for the Alibaba Cloud Function Compute / Qwen relay endpoint.

Backend contract (main.py on FC)
---------------------------------
  GET  /  → {"ok": true, "service": "repo-spot-fc-relay", "message": "..."}
  POST /  → body: {"prompt": "..."}  (or "code_envelope" as fallback)
           ← {"ok": true,  "model": "qwen-plus", "reply": "..."}
           ← {"ok": false, "error": "..."}

Public API
----------
call_relay(prompt, **extra_fields) -> dict
    POST the prompt (and any future envelope fields) to the FC relay.
    Known extra_fields understood by the backend:
        code_envelope (str) — used as prompt when "prompt" is absent.
        file_path     (str) — forwarded for future use (ignored today).

    Raises:
        RelayNetworkError   — connection / timeout failure
        RelayHTTPError      — non-2xx HTTP status
        RelayParseError     — response body is not valid JSON
        RelayResponseError  — JSON doesn't match the expected shape
        RelayBackendError   — backend returned {"ok": false, "error": "..."}

ping_relay() -> dict
    GET the health-check endpoint. Returns the raw JSON dict.
    Raises the same error family as call_relay.

All errors inherit from RelayError so callers can catch the whole family with
a single except clause if they prefer.
"""

from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request
from typing import Any

from .config import RELAY_DEBUG, RELAY_ENDPOINT_URL, RELAY_TIMEOUT
from .validator import RelayResponseError, validate_relay_response

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
_log = logging.getLogger(__name__)

if RELAY_DEBUG:
    logging.basicConfig(level=logging.DEBUG)
    _log.setLevel(logging.DEBUG)


# ---------------------------------------------------------------------------
# Error hierarchy
# ---------------------------------------------------------------------------

class RelayError(Exception):
    """Base class for all relay client errors."""


class RelayNetworkError(RelayError):
    """Could not reach the FC endpoint (timeout, DNS, connection refused, …)."""


class RelayHTTPError(RelayError):
    """The FC endpoint returned a non-2xx HTTP status code."""

    def __init__(self, status: int, body: str):
        self.status = status
        self.body = body
        super().__init__(f"HTTP {status}: {body[:200]}")


class RelayParseError(RelayError):
    """Response body could not be decoded as JSON."""


class RelayBackendError(RelayError):
    """Backend returned ok=false with an error message."""

    def __init__(self, error_message: str, raw: dict):
        self.error_message = error_message
        self.raw = raw
        super().__init__(f"Backend error: {error_message}")


# Re-export so callers can do `from relay.client import RelayResponseError`
__all__ = [
    "call_relay",
    "ping_relay",
    "RelayError",
    "RelayNetworkError",
    "RelayHTTPError",
    "RelayParseError",
    "RelayBackendError",
    "RelayResponseError",
]


# ---------------------------------------------------------------------------
# Core client
# ---------------------------------------------------------------------------

def _build_payload(prompt: str, **extra_fields: Any) -> bytes:
    """
    Build the JSON request body.

    Current shape:
        {"prompt": "<string>"}

    Future-proofed: pass keyword arguments for additional envelope fields, e.g.:
        call_relay(prompt, code_envelope="...", file_path="src/foo.py")
    """
    body: dict[str, Any] = {"prompt": prompt}
    body.update(extra_fields)  # future fields slot in here without API changes
    _log.debug("relay → payload: %s", body)
    return json.dumps(body, ensure_ascii=False).encode("utf-8")


def call_relay(prompt: str, **extra_fields: Any) -> dict:
    """
    POST *prompt* (and any *extra_fields*) to the FC relay endpoint.

    Parameters
    ----------
    prompt : str
        The user / system prompt to forward to Qwen via the relay.
    **extra_fields :
        Future envelope fields (e.g. code_envelope, file_path).

    Returns
    -------
    dict
        Validated response from the relay, e.g.:
            {"ok": True, "model": "qwen-plus-2025-12-01", "reply": "…"}

    Raises
    ------
    RelayNetworkError, RelayHTTPError, RelayParseError,
    RelayResponseError, RelayBackendError
    """
    payload = _build_payload(prompt, **extra_fields)
    url = RELAY_ENDPOINT_URL

    req = urllib.request.Request(
        url,
        data=payload,
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        method="POST",
    )

    _log.debug("relay → POST %s (timeout=%ss)", url, RELAY_TIMEOUT)

    # --- Network call -------------------------------------------------------
    try:
        with urllib.request.urlopen(req, timeout=RELAY_TIMEOUT) as resp:
            status = resp.status
            raw_body = resp.read().decode("utf-8")
    except urllib.error.URLError as exc:
        raise RelayNetworkError(
            f"Could not reach relay at {url}: {exc.reason}"
        ) from exc
    except TimeoutError as exc:
        raise RelayNetworkError(
            f"Request to {url} timed out after {RELAY_TIMEOUT}s"
        ) from exc

    _log.debug("relay ← HTTP %s body: %s", status, raw_body[:500])

    # --- HTTP status check --------------------------------------------------
    if not (200 <= status < 300):
        raise RelayHTTPError(status, raw_body)

    # --- JSON parse ---------------------------------------------------------
    try:
        data = json.loads(raw_body)
    except json.JSONDecodeError as exc:
        raise RelayParseError(
            f"Relay returned non-JSON body: {raw_body[:200]!r}"
        ) from exc

    # --- Shape validation ---------------------------------------------------
    validate_relay_response(data)  # raises RelayResponseError on bad shape

    # --- Backend-level error ------------------------------------------------
    if not data["ok"]:
        error_msg = data.get("error") or "Unknown backend error"
        raise RelayBackendError(error_msg, raw=data)

    _log.debug("relay ← ok reply: %s", str(data.get("reply", ""))[:200])
    return data


def ping_relay() -> dict:
    """
    GET the FC relay health-check endpoint.

    Returns the raw response dict, e.g.:
        {"ok": True, "service": "repo-spot-fc-relay", "message": "POST JSON to this endpoint"}

    Raises RelayNetworkError, RelayHTTPError, RelayParseError on failure.
    """
    url = RELAY_ENDPOINT_URL
    req = urllib.request.Request(
        url,
        headers={"Accept": "application/json"},
        method="GET",
    )
    _log.debug("relay → GET %s (ping)", url)
    try:
        with urllib.request.urlopen(req, timeout=RELAY_TIMEOUT) as resp:
            status = resp.status
            raw_body = resp.read().decode("utf-8")
    except urllib.error.URLError as exc:
        raise RelayNetworkError(f"Could not reach relay at {url}: {exc.reason}") from exc
    except TimeoutError as exc:
        raise RelayNetworkError(f"Ping to {url} timed out after {RELAY_TIMEOUT}s") from exc

    _log.debug("relay ← ping HTTP %s body: %s", status, raw_body[:200])
    if not (200 <= status < 300):
        raise RelayHTTPError(status, raw_body)

    try:
        return json.loads(raw_body)
    except json.JSONDecodeError as exc:
        raise RelayParseError(f"Ping returned non-JSON: {raw_body[:200]!r}") from exc
