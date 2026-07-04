# relay package — thin client for the Alibaba FC / Qwen relay endpoint
from .client import call_relay, ping_relay
from .config import RELAY_ENDPOINT_URL

__all__ = ["call_relay", "ping_relay", "RELAY_ENDPOINT_URL"]
