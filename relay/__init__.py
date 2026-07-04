# relay package — thin client for the Alibaba FC / Qwen relay endpoint
from .client import call_relay, ping_relay, RelayAuthError
from .config import RELAY_ENDPOINT_URL

__all__ = ["call_relay", "ping_relay", "RelayAuthError", "RELAY_ENDPOINT_URL"]
