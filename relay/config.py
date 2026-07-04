"""
relay/config.py

Frontend-safe configuration.
Only the FC relay endpoint URL is stored here — never the Qwen API key.

Set RELAY_ENDPOINT_URL in your .env (or environment) to override.
"""

import os

# ---------------------------------------------------------------------------
# Default: the live Alibaba Cloud Function Compute HTTP-trigger endpoint.
# Override via the RELAY_ENDPOINT_URL environment variable.
# ---------------------------------------------------------------------------
RELAY_ENDPOINT_URL: str = os.environ.get(
    "RELAY_ENDPOINT_URL",
    "https://qwen-proof-fn-oxcybwtfys.eu-west-1.fcapp.run",
)

# Optional: set RELAY_DEBUG=1 in your env to enable verbose console output.
RELAY_DEBUG: bool = os.environ.get("RELAY_DEBUG", "0").strip() == "1"

# Request timeout in seconds (connect + read).
RELAY_TIMEOUT: float = float(os.environ.get("RELAY_TIMEOUT", "30"))
