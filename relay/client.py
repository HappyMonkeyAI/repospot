"""
relay/client.py

Thin HTTP client for the Alibaba Cloud Function Compute / Qwen relay endpoint.

Backend contract (app.py on FC)
---------------------------------
  GET  /  → {"ok": true, "service": "repo-spot-fc-relay", "model": "...", "message": "..."}
  POST /  → body: {"prompt": "...", "code_envelope": "...", "file_path": "..."}
           ← {"ok": true,  "model": "...", "reply": "..."}
           ← {"ok": false, "error": "..."}

Authentication
--------------
The FC endpoint is protected by HTTP Basic Authentication.
Set RELAY_BASIC_AUTH_USER and RELAY_BASIC_AUTH_PASSWORD in your .env.
If both are set, every request includes:
    Authorization: Basic <base64(user:password)>
If either is unset, no auth header is sent (unauthenticated mode).

Public API
----------
call_relay(prompt, **extra_fields) -> dict
    POST the prompt (and any future envelope fields) to the FC relay.
    Known extra_fields understood by the backend:
        code_envelope (str) — file contents for review.
        file_path     (str) — file path hint for the model.

    Raises:
        RelayAuthError      — 401/403 from the endpoint (auth misconfigured)
        RelayNetworkError   — connection / timeout failure
        RelayHTTPError      — other non-2xx HTTP status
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

from .config import RELAY_AUTH_HEADER, RELAY_DEBUG, RELAY_ENDPOINT_URL, RELAY_TIMEOUT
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


class RelayAuthError(RelayError):
    """
    The FC endpoint returned 401 Unauthorized or 403 Forbidden.

    This means RELAY_BASIC_AUTH_USER / RELAY_BASIC_AUTH_PASSWORD are missing,
    wrong, or the endpoint auth has changed.  Check your .env.
    """

    def __init__(self, status: int, url: str):
        self.status = status
        hint = (
            "Set RELAY_BASIC_AUTH_USER and RELAY_BASIC_AUTH_PASSWORD in your .env "
            "to match the FC endpoint credentials."
        )
        super().__init__(f"HTTP {status} — authentication required for {url}. {hint}")


class RelayBackendError(RelayError):
    """Backend returned ok=false with an error message."""

    def __init__(self, error_message: str, raw: dict):
        self.error_message = error_message
        self.raw = raw
        super().__init__(f"Backend error: {error_message}")


# Re-export so callers can do `from relay.client import RelayAuthError`
__all__ = [
    "call_relay",
    "ping_relay",
    "RelayError",
    "RelayAuthError",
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

    headers: dict[str, str] = {
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    if RELAY_AUTH_HEADER:
        headers["Authorization"] = RELAY_AUTH_HEADER
        _log.debug("relay → using Basic auth")
    else:
        _log.debug("relay → no auth header (RELAY_BASIC_AUTH_USER/PASSWORD not set)")

    req = urllib.request.Request(
        url,
        data=payload,
        headers=headers,
        method="POST",
    )

    _log.debug("relay → POST %s (timeout=%ss)", url, RELAY_TIMEOUT)

    # --- Network call -------------------------------------------------------
    try:
        with urllib.request.urlopen(req, timeout=RELAY_TIMEOUT) as resp:
            status = resp.status
            raw_body = resp.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        # HTTPError is a subclass of URLError — must be caught first.
        if exc.code in (401, 403):
            raise RelayAuthError(exc.code, url) from exc
        raw_body = exc.read().decode("utf-8") if exc.fp else ""
        raise RelayHTTPError(exc.code, raw_body) from exc
    except urllib.error.URLError as exc:
        raise RelayNetworkError(
            f"Could not reach relay at {url}: {exc.reason}"
        ) from exc
    except TimeoutError as exc:
        raise RelayNetworkError(
            f"Request to {url} timed out after {RELAY_TIMEOUT}s"
        ) from exc

    _log.debug("relay ← HTTP %s body: %s", status, raw_body[:500])

    # --- HTTP status check (safety net for any edge cases) -------------------
    if status in (401, 403):
        raise RelayAuthError(status, url)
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
    ping_headers: dict[str, str] = {"Accept": "application/json"}
    if RELAY_AUTH_HEADER:
        ping_headers["Authorization"] = RELAY_AUTH_HEADER

    req = urllib.request.Request(
        url,
        headers=ping_headers,
        method="GET",
    )
    _log.debug("relay → GET %s (ping)", url)
    try:
        with urllib.request.urlopen(req, timeout=RELAY_TIMEOUT) as resp:
            status = resp.status
            raw_body = resp.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            raise RelayAuthError(exc.code, url) from exc
        raw_body = exc.read().decode("utf-8") if exc.fp else ""
        raise RelayHTTPError(exc.code, raw_body) from exc
    except urllib.error.URLError as exc:
        raise RelayNetworkError(f"Could not reach relay at {url}: {exc.reason}") from exc
    except TimeoutError as exc:
        raise RelayNetworkError(f"Ping to {url} timed out after {RELAY_TIMEOUT}s") from exc

    _log.debug("relay ← ping HTTP %s body: %s", status, raw_body[:200])
    if status in (401, 403):
        raise RelayAuthError(status, url)
    if not (200 <= status < 300):
        raise RelayHTTPError(status, raw_body)

    try:
        return json.loads(raw_body)
    except json.JSONDecodeError as exc:
        raise RelayParseError(f"Ping returned non-JSON: {raw_body[:200]!r}") from exc
