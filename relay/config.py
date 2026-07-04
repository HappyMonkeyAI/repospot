"""
relay/config.py

Frontend-safe configuration.
Only the FC relay endpoint URL and auth credentials are stored here —
never the Qwen API key.

Environment variables (set in .env or shell, never committed):
    RELAY_ENDPOINT_URL        FC endpoint URL
    RELAY_BASIC_AUTH_USER     HTTP Basic auth username  (optional but recommended)
    RELAY_BASIC_AUTH_PASSWORD HTTP Basic auth password  (optional but recommended)
    RELAY_DEBUG               Set to "1" for verbose HTTP logging
    RELAY_TIMEOUT             Request timeout in seconds (default 30)
"""

import base64
import os

# ---------------------------------------------------------------------------
# FC endpoint URL.  Override via RELAY_ENDPOINT_URL environment variable.
# ---------------------------------------------------------------------------
RELAY_ENDPOINT_URL: str = os.environ.get(
    "RELAY_ENDPOINT_URL",
    "https://qwen-proof-fn-oxcybwtfys.eu-west-1.fcapp.run",
)

# ---------------------------------------------------------------------------
# HTTP Basic Authentication.
# Read from env vars only — never hardcoded.
# If both vars are set, RELAY_AUTH_HEADER will be the ready-to-use header value.
# If either is missing, RELAY_AUTH_HEADER is None and no auth header is sent.
# ---------------------------------------------------------------------------
_auth_user: str = os.environ.get("RELAY_BASIC_AUTH_USER", "").strip()
_auth_pass: str = os.environ.get("RELAY_BASIC_AUTH_PASSWORD", "").strip()

if _auth_user and _auth_pass:
    _token = base64.b64encode(f"{_auth_user}:{_auth_pass}".encode("utf-8")).decode("ascii")
    RELAY_AUTH_HEADER: str | None = f"Basic {_token}"
else:
    RELAY_AUTH_HEADER = None

# ---------------------------------------------------------------------------
# Optional debug logging.
# ---------------------------------------------------------------------------
RELAY_DEBUG: bool = os.environ.get("RELAY_DEBUG", "0").strip() == "1"

# ---------------------------------------------------------------------------
# Request timeout in seconds (connect + read).
# ---------------------------------------------------------------------------
RELAY_TIMEOUT: float = float(os.environ.get("RELAY_TIMEOUT", "30").strip() or "30")
