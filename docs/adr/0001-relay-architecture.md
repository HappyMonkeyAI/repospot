# ADR 0001 — Relay architecture

**Status:** Accepted  
**Date:** 2025-07-04  
**Context:** repo.spot needs to proxy user prompts from client apps to Qwen without exposing the API key client-side.

**Decision:** Deploy a thin HTTP relay on Alibaba Cloud Function Compute. The relay (`main.py`) holds the `QWEN_API_KEY` and forwards incoming JSON payloads to the DashScope OpenAI-compatible endpoint. The `relay/` client package uses only stdlib `urllib` to communicate with the relay — no Qwen SDK, no extra deps, no key access.

**Consequences:**
- Qwen key stays server-side, safe from client exposure.
- The relay is a single-file FC function, trivially deployable.
- `relay/` is an independent package with zero runtime deps beyond stdlib.
- Backend response validation is minimal (`ok: bool`) — forward-compatible with unknown fields.
- All client apps route through the same endpoint, giving a single point to monitor/control.
