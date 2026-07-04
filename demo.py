#!/usr/bin/env python3
"""
demo.py — Interactive CLI demo for the repo.spot FC relay.

Usage:
    python demo.py                 # interactive REPL loop
    python demo.py "your prompt"   # single-shot from command line

Architecture:
    This file is intentionally split into three thin sections:
        1. relay import        (api layer)
        2. run_prompt()        (controller / state)
        3. main() / REPL       (rendering / output)
"""

from __future__ import annotations

import sys

from dotenv import load_dotenv  # loads RELAY_ENDPOINT_URL from .env if set

load_dotenv()

# --- 1. API layer -----------------------------------------------------------
from relay.client import (
    RelayAuthError,
    RelayBackendError,
    RelayError,
    RelayHTTPError,
    RelayNetworkError,
    RelayParseError,
    call_relay,
    ping_relay,
)
from relay.config import RELAY_ENDPOINT_URL

# --- 2. Controller / state --------------------------------------------------

def run_prompt(prompt: str) -> None:
    """
    Submit *prompt* to the FC relay and print the result.

    States rendered:
        [LOADING]  — shown before the request fires
        [REPLY]    — successful response
        [ERROR]    — any failure, with a clear message
    """
    print(f"\n⏳  Sending to relay ({RELAY_ENDPOINT_URL}) …", flush=True)

    try:
        result = call_relay(prompt)
    except RelayAuthError as exc:
        _render_error("Authentication failed", str(exc))
        return
    except RelayNetworkError as exc:
        _render_error("Network failure", str(exc))
        return
    except RelayHTTPError as exc:
        _render_error(f"HTTP {exc.status}", exc.body[:300])
        return
    except RelayParseError as exc:
        _render_error("Invalid JSON from relay", str(exc))
        return
    except RelayBackendError as exc:
        _render_error("Backend error", exc.error_message)
        return
    except RelayError as exc:
        _render_error("Relay error", str(exc))
        return

    _render_reply(result)


# --- 3. Rendering / output --------------------------------------------------

def _render_reply(result: dict) -> None:
    model = result.get("model") or "unknown"
    reply = result.get("reply") or ""
    print(f"\n✅  [{model}]\n")
    print(reply)
    print()


def _render_error(label: str, detail: str) -> None:
    print(f"\n❌  {label}: {detail}\n", file=sys.stderr)


# --- Entry point ------------------------------------------------------------

def main() -> None:
    print("━━━  repo.spot  |  FC relay demo  ━━━")
    print(f"Endpoint: {RELAY_ENDPOINT_URL}")

    # Health-check mode: python demo.py --ping
    if len(sys.argv) == 2 and sys.argv[1] == "--ping":
        print("\n⏳  Pinging relay …", flush=True)
        try:
            info = ping_relay()
            print(f"\n✅  Relay is up: {info}\n")
        except RelayError as exc:
            _render_error("Ping failed", str(exc))
        return

    # Single-shot mode: python demo.py "some prompt"
    if len(sys.argv) > 1:
        prompt = " ".join(sys.argv[1:])
        run_prompt(prompt)
        return

    # Interactive REPL
    print('Type a prompt and press Enter. Type "exit" or Ctrl-C to quit.\n')
    while True:
        try:
            prompt = input("prompt> ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nBye.")
            break

        if not prompt:
            continue
        if prompt.lower() in {"exit", "quit", "q"}:
            print("Bye.")
            break

        run_prompt(prompt)


if __name__ == "__main__":
    main()
