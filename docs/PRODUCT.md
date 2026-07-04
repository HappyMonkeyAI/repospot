# repo.spot — Product & Demo Guide

**Autonomous DevSecOps review for local repositories, powered by Qwen on Alibaba Cloud.**

---

## What repo.spot does

repo.spot scans a local source repository, assigns each file a **risk score** based on complexity, sensitivity patterns, and git churn, then sends the highest-risk files to **Qwen** (via an Alibaba Cloud Function Compute relay) for concise, actionable code review.

The key properties:
- Risk scoring runs **entirely locally** — no network calls, no costs, instant results
- Only files above the **Risk ≥ 65 threshold** trigger an LLM review
- The Qwen API key **never leaves the server** — it lives in FC environment variables only
- The client sends three clean fields: `prompt`, `code_envelope`, `file_path`

---

## CLI commands

```bash
# Health-check the relay
python repospot.py --ping

# Risk-score a single file (no LLM call)
python repospot.py --score src/auth.py

# Full review of a single file (score + LLM feedback)
python repospot.py src/auth.py

# Scan an entire repository (score all files, review targeted ones)
python repospot.py --repo ./my-project
```

---

## Setup

### 1. Install dependencies

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Configure the client (frontend-safe)

Copy `.env.example` to `.env` and fill in your values:

```bash
cp .env.example .env
```

```ini
# .env — never commit this file

# FC endpoint URL (safe to share — not a secret)
RELAY_ENDPOINT_URL=https://your-fc-function.eu-west-1.fcapp.run

# HTTP Basic auth credentials (match what you set in FC trigger / gateway)
RELAY_BASIC_AUTH_USER=your_username_here
RELAY_BASIC_AUTH_PASSWORD=your_password_here

# Optional
RELAY_DEBUG=0
RELAY_TIMEOUT=30
```

> **Note:** The Qwen API key (`QWEN_API_KEY`) is **never** set here. It lives only in the FC console.

#### How auth works

When both `RELAY_BASIC_AUTH_USER` and `RELAY_BASIC_AUTH_PASSWORD` are set, the relay client automatically includes:

```
Authorization: Basic <base64(username:password)>
```

on every request. If either variable is missing, requests are sent without auth (the endpoint will return a 401 and the CLI will print a clear error).

#### Testing the endpoint with curl

```bash
# Health check (GET)
curl -u "your_username:your_password" \
  https://your-fc-function.eu-west-1.fcapp.run/

# Code review (POST)
curl -u "your_username:your_password" \
  -X POST \
  -H "Content-Type: application/json" \
  -d '{
    "prompt": "Review this function for correctness.",
    "file_path": "src/auth.py",
    "code_envelope": "def verify(token):\n    return token.split(\".\")[1]"
  }' \
  https://your-fc-function.eu-west-1.fcapp.run/
```

#### Auth failure error

If credentials are wrong or missing, the CLI shows:

```
❌  Authentication failed: HTTP 401 — authentication required for https://…
    Set RELAY_BASIC_AUTH_USER and RELAY_BASIC_AUTH_PASSWORD in your .env
    to match the FC endpoint credentials.
```

### 3. Deploy the backend (one-time, Alibaba Cloud)

Upload `app.py` to **Alibaba Cloud Function Compute** with an HTTP trigger.

Set these environment variables **in the FC console**:

| Variable | Required | Default | Description |
|---|---|---|---|
| `QWEN_API_KEY` | ✅ | — | DashScope API key |
| `QWEN_MODEL` | ✗ | `qwen-plus` | Model to use |
| `PORT` | ✗ | `9000` | Local fallback only |

The key must be set in the FC console — it must never appear in `app.py` or any client file.

---

## How Qwen is used

The FC handler assembles a structured user message from the three envelope fields:

```
Review this file for correctness and suggest one improvement.

File: src/auth.py

```python
def verify_token(token):
    parts = token.split(".")
    return parts[1]
```
```

This is sent to `qwen-plus` via the OpenAI-compatible DashScope endpoint. The model returns a concise review, which the FC handler wraps in `{ ok, model, reply }` and returns to the client.

---

## Recommended demo flow

This is the sequence for a recorded hackathon demo:

```bash
# 1. Show the relay is live and authenticated
python repospot.py --ping

# 2. Show risk scoring (fast, local, no LLM)
python repospot.py --score src/auth.py

# 3. Show a full single-file review
python repospot.py src/auth.py

# 4. Highlight the "Co-Pilot Self-Review" (Qwen finding its own config bug!)
python repospot.py relay/config.py

# 5. Show the full repo scan — risk matrix + targeted reviews
python repospot.py --repo ./demo-target-repo
```

### 💡 Demo Narrative Tips

- **For Step 4 (Self-Review)**: Point out that you ran `repospot.py` on its own configuration file, `relay/config.py`. Explain how the Qwen review output caught a real robustness issue: setting `RELAY_TIMEOUT` to a non-numeric string like `"abc"` would crash the program on startup. Mention that this co-pilot recommendation was applied immediately to improve system reliability.
- **For Step 5 (Repo Scan)**: Point the CLI at a target directory containing files with deep nesting or security-sensitive keywords (`eval`, `secret`) to trigger the risk scoring threshold and display a live Qwen code review response.

---

## Architecture overview

See [`docs/architecture.md`](architecture.md) for the full Mermaid diagram.

Short version:

```
local CLI → risk scorer (local) → relay client (stdlib urllib)
    → Alibaba Cloud Function Compute (app.py)
        → Qwen via DashScope (OpenAI-compatible)
    ← { ok, model, reply }
← rendered feedback in terminal
```

---

## File layout

```
app.py                   FC HTTP handler — deploy this to Alibaba FC
repospot.py              CLI entry point
demo.py                  Simple relay REPL (dev/debug)
verify_connection.py     Direct Qwen smoke test (needs QWEN_API_KEY locally)
test_backend.py          Local test runner for app.py

relay/
  client.py              call_relay(), ping_relay() — stdlib urllib only
  config.py              RELAY_ENDPOINT_URL, RELAY_TIMEOUT, RELAY_DEBUG
  validator.py           Response-shape validator

swarm/
  risk.py                Risk scoring engine
  review.py              File review flow + ReviewResult

docs/
  architecture.md        Mermaid diagram + component notes
  tests/report.md        Development and testing report (hackathon judges)
  PRODUCT.md             This file
```
