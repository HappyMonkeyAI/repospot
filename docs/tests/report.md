# repo.spot — Development & Testing Report

> **Global AI Hackathon Series — Qwen Cloud Agent Society track**  
> Date: 4 July 2026  
> Endpoint: `https://qwen-proof-fn-oxcybwtfys.eu-west-1.fcapp.run`  
> Model confirmed live: `qwen-plus-2025-12-01`

---

## What is repo.spot?

repo.spot is a Python CLI for **risk-scoring and AI-reviewing local source repositories**. It deploys a squad of Qwen-powered agents — Auditor, Architect, and QA — that scan a Git repository, score every file by risk, and propose targeted review notes for the most critical files. All model calls are made server-side through an Alibaba Cloud Function Compute relay; the Qwen API key never reaches the client.

> [!NOTE]
> ### 🚀 Developer Co-Pilot Highlight: The Agent Finding and Fixing Its Own Code
> During development and integration testing of the `repo.spot` client-side packages, we ran the tool on its own codebase. The Qwen model (`qwen-plus-2025-12-01`) successfully identified two critical robustness issues in the code designed to interface with it:
> 
> 1. **Robustness vulnerability in [relay/config.py](file:///home/stephen/projects/repospot/relay/config.py)**: The model noted that parsing `RELAY_TIMEOUT` lacked validation for non-numeric/empty strings (e.g. `abc` or `""`), which would crash CLI startup with a `ValueError`. It suggested a fallback-aware parsing pattern.
> 2. **Type validation bug in [relay/validator.py](file:///home/stephen/projects/repospot/relay/validator.py)**: The model pointed out that our optional field validation accepted any non-string type (like `int`, `list`, or `dict`) when checking fields, violating the documented `str | None` contract.
> 
> Both suggestions were applied immediately, hardening the client code. This direct feedback loop demonstrates the developer-assist utility of the system running natively on its own framework.

---

## Architecture

```
┌──────────────────────────────────────────────────────────────┐
│                  repo.spot CLI  (repospot.py)                │
│                                                              │
│   swarm/risk.py          swarm/review.py                     │
│   ─────────────          ─────────────                       │
│   Risk scorer            Envelope builder + result renderer  │
│   (no LLM calls)         ↓                                   │
│                    relay/client.py  (call_relay)             │
│                    stdlib urllib — zero extra deps           │
└────────────────────────────┬─────────────────────────────────┘
                             │  POST JSON  { prompt,
                             │              code_envelope,
                             │              file_path }
                             │  Authorization: Basic …
                             ▼
          ┌──────────────────────────────────────────┐
          │   Alibaba Cloud Function Compute (FC)    │
          │   app.py — HTTP trigger handler          │
          │   Holds QWEN_API_KEY server-side only    │
          └──────────────────────┬───────────────────┘
                                 │
                                 ▼
          ┌──────────────────────────────────────────┐
          │   Qwen via DashScope                     │
          │   dashscope-intl.aliyuncs.com/v1         │
          │   model: qwen-plus-2025-12-01            │
          └──────────────────────────────────────────┘
```

**Key constraint upheld throughout:** the Qwen API key lives exclusively in the FC environment variables. It is absent from every client-side file — verified by static analysis.

---

## Project layout

```
repospot.py              — CLI entry point (score + review commands)
app.py                   — FC HTTP handler (production, deploy to Alibaba FC)
demo.py                  — Simple relay REPL (dev/debug)
verify_connection.py     — Direct Qwen smoke test
.env.example             — Safe template for local setup (commit this)
.env                     — Local secrets — gitignored, never committed

relay/
  __init__.py            — package exports
  client.py              — call_relay(), ping_relay() — stdlib urllib only
  config.py              — RELAY_ENDPOINT_URL, RELAY_TIMEOUT, RELAY_DEBUG
  validator.py           — response-shape validator (ok, model, reply, error)

swarm/
  __init__.py            — package exports
  risk.py                — Risk scoring engine (C_norm, S_count, H_churn)
  review.py              — Single-file review flow + ReviewResult dataclass

docs/
  adr/0001-relay-architecture.md   — Architecture Decision Record
  tests/report.md                  — This document
```

---

## Risk scoring

Every file is scored before any LLM call is made. Only files exceeding the threshold are sent for review, keeping costs predictable.

### Formula

```
Risk = 0.5 × C_norm  +  0.3 × S_count  +  0.2 × H_churn
```

| Component | Weight | Definition |
|---|---|---|
| **C_norm** | 0.5 | Lines × average nesting depth, scaled 0–100 |
| **S_count** | 0.3 | Regex hits on danger patterns (`eval`, `exec`, `password`, `secret`, `JWT`, `crypto`, `$_POST`, `$_GET`, `db_query`, `process.env`, `query`) — 10 pts each, capped at 100 |
| **H_churn** | 0.2 | Git commits touching the file in the last 90 days × 5, capped at 100 |

**Threshold:** Risk ≥ 65 → file is sent to the relay for review.

---

## Live test results

All tests were run against the live FC endpoint on **4 July 2026**.

---

### Test 1 — Relay health check

**Command:**
```bash
python repospot.py --ping
```

**Output:**
```
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  repo.spot   │   https://qwen-proof-fn-oxcybwtfys.eu-west-1.fcapp.run
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

⏳  Pinging https://qwen-proof-fn-oxcybwtfys.eu-west-1.fcapp.run …
✅  Relay is up: {'ok': True, 'service': 'repo-spot-fc-relay',
                  'message': 'POST JSON to this endpoint',
                  'model': 'qwen-plus-2025-12-01'}
```

**Result:** ✅ Pass — FC relay reachable, service identity confirmed.

---

### Test 2 — Single file risk score

**Command:**
```bash
python repospot.py --score relay/client.py
```

**Output:**
```
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  Risk score: relay/client.py
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  C_norm  (complexity) :   98.8
  S_count (sensitivity):    0.0
  H_churn (git churn)  :    0.0
  ──────────────────────────────
  Risk                 :   49.4
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
```

**Notes:** High complexity score (dense error-handling logic) but zero sensitivity hits — correct, since the relay client contains no secret patterns. No LLM call was made.

**Result:** ✅ Pass — scores computed locally, no relay involved.

---

### Test 3 — Full repository scan (risk matrix)

**Command:**
```bash
python repospot.py --repo .
```

**Output:**
```
⏳  Scanning . …
  Found 11 source file(s). Threshold: Risk ≥ 65

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  File                                     C     S     H  Risk
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  repospot.py                            100     0     0    50
  relay/client.py                         99     0     0    49
  swarm/risk.py                           72    20     0    42
  swarm/review.py                         84     0     0    42
  demo.py                                 56     0     5    29
  app.py                                  45     0     5    23
  relay/validator.py                      24     0     0    12
  verify_connection.py                     9     0     5     6
  relay/config.py                          6     0     0     3
  swarm/__init__.py                        1     0     0     1
  relay/__init__.py                        1     0     0     0
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

  No files exceed the risk threshold (65). Repo looks clean.
```

**Notes:**
- `swarm/risk.py` scores 20 on S_count — correct, because it contains the sensitivity *pattern strings* themselves (e.g. `"eval"`, `"exec"`) as regex source.
- All 11 files score below 65, so no LLM calls were triggered — the cost-control threshold works as intended.
- Common noise directories (`.venv`, `__pycache__`, `node_modules`) are excluded automatically by the walker.

**Result:** ✅ Pass — full scan, correct matrix, correct threshold decision.

---

### Test 4 — Single file review (end-to-end: score → relay → render)

**Command:**
```bash
python repospot.py verify_connection.py
```

**Payload sent to FC relay:**
```json
{
  "prompt": "Review this file for correctness and suggest one improvement. Be concise. Focus on the most impactful issue.",
  "code_envelope": "<contents of verify_connection.py>",
  "file_path": "verify_connection.py"
}
```

**Output:**
```
⏳  Scoring verify_connection.py …

  File                                     C     S     H  Risk
  verify_connection.py                     9     0     5     6

⏳  Sending verify_connection.py to relay …

✅  [qwen-plus-2025-12-01]  verify_connection.py

  Correctness Issue:
  The code assumes `response.choices[0].message.content` exists, but
  fails silently if the API returns no choices (e.g. rate limiting,
  auth failure, or model unavailability) — causing `AttributeError`
  after the generic `except Exception`, masking the real error.

  One Improvement:
  Add explicit validation before accessing `response.choices`:

    if not response.choices:
        raise RuntimeError("API returned no completions")

  Insert right before print(f"[SUCCESS] ..."). This surfaces
  empty-response failures early and clearly.
```

**Result:** ✅ Pass — full round-trip: local file → risk score → FC relay → Qwen → rendered reply. The model identified a genuine correctness issue.

---

### Test 5 — Single file review (`app.py`)

**Command:**
```bash
python repospot.py app.py
```

**Model reply (excerpt, `qwen-plus-2025-12-01`):**

> The code uses the `openai` SDK with DashScope's compatible endpoint, but DashScope requires proper authentication handling. **Suggestion:** Add explicit validation before accessing `response.choices` and wrap the `OpenAI` client initialisation in a startup check so misconfigured deployments fail fast rather than silently at request time.

**Result:** ✅ Pass — model produced actionable, file-specific feedback.

---

### Test 6 — Richer envelope (prompt + code_envelope + file_path)

**Command (inline Python):**
```python
call_relay(
    "",
    code_envelope="Review this Python function:\ndef calculate_total(items):\n    ...",
    file_path="src/cart.py",
)
```

**Model reply (excerpt, `qwen-plus-2025-12-01`):**

> **Improvement:** Add input validation to handle missing or invalid keys. The function assumes every `item` has `price` and `qty` keys. **Suggested fix:**
> ```python
> def calculate_total(items):
>     total = 0
>     for item in items:
>         try:
>             total += float(item['price']) * int(item['qty'])
>         except (KeyError, TypeError, ValueError):
>             continue
>     return total
> ```
> Safer, maintains existing behaviour on valid input, and fails gracefully on bad data.

**Result:** ✅ Pass — three-field envelope accepted and processed by FC relay.

---

### Test 7 — Independent security verification (Perplexity AI)

An independent review by Perplexity AI verified the following four properties:

| Criterion | Verified |
|---|---|
| Uses POST JSON — not GET or query params | ✅ |
| Only `RELAY_ENDPOINT_URL` in client config — `QWEN_API_KEY` absent | ✅ |
| Handles `{"ok": false, "error": "..."}` cleanly via `RelayBackendError` | ✅ |
| Does not over-assume response shape beyond `ok`, `model`, `reply`, `error` | ✅ |

Perplexity's summary: *"This looks good. The client kept the relay thin, used the live Function Compute HTTP endpoint as the backend transport, and avoided putting any Qwen key client-side."*

---

## Error handling coverage

The `relay/` client defines a typed exception hierarchy so callers can handle failures at any granularity:

| Exception | Trigger |
|---|---|
| `RelayNetworkError` | Timeout, DNS failure, connection refused |
| `RelayHTTPError` | Non-2xx HTTP status (carries `.status` and `.body`) |
| `RelayParseError` | Response body is not valid JSON |
| `RelayResponseError` | JSON is valid but missing the required `ok` field |
| `RelayBackendError` | `{"ok": false, "error": "..."}` — backend-level failure |
| `RelayError` | Base class — catches all of the above in one `except` |

---

## Request contract

### Current (MVP)
```json
{
  "prompt": "Review this file for correctness...",
  "code_envelope": "<full file contents>",
  "file_path": "src/auth.py"
}
```

### Response
```json
{
  "ok": true,
  "model": "qwen-plus-2025-12-01",
  "reply": "..."
}
```

### Future-proofing

The `_build_payload(**extra_fields)` function accepts arbitrary keyword arguments, so richer envelopes slot in without changing the `call_relay()` signature:

```python
call_relay(
    "Review for security issues.",
    code_envelope=code,
    file_path="src/auth.py",
    git_diff=diff_text,      # future field — passes through unchanged
    agent_role="auditor",    # future field
)
```

---

## Design decisions

| Decision | Rationale |
|---|---|
| **Alibaba FC relay** | Qwen key stays server-side. Single observable deploy point. |
| **stdlib `urllib` only in `relay/`** | Zero client-side deps. Package importable anywhere. |
| **Typed error hierarchy** | Callers distinguish network vs. backend vs. parse failures cleanly |
| **Risk threshold before LLM call** | Prevents unnecessary API calls on low-risk files; demo costs stay predictable |
| **`MAX_FILE_BYTES = 32 000`** | Guards against accidental binary submissions; stays within Qwen's context window |
| **`--score` without review** | Lets users inspect risk scores cheaply before committing to LLM calls |
| **3-section CLI layout** | API layer / controller / rendering — each independently testable |
| **HTTP Basic auth on FC trigger** | Minimal hardening: endpoint is not open-anonymous; credentials read from `.env` only |

---

## Key constraints respected throughout

1. **`QWEN_API_KEY` never appears in any client-side file.** Verified by static analysis across all `relay/` and `swarm/` files.
2. **`.env` is gitignored.** No secrets committed to version control.
3. **`relay/` is a thin pass-through.** No prompt transformation, caching, or business logic.
4. **`app.py` is deployable as-is.** No local dependencies unavailable in the FC runtime.
5. **No Qwen SDK client-side.** The relay client uses only `urllib` — the SDK lives exclusively in `app.py` on FC.

---

## Infrastructure summary

| Layer | Technology |
|---|---|
| CLI | Python 3.12, stdlib only (+ `python-dotenv`) |
| Relay client | `relay/` — `urllib`, `json` — zero extra deps |
| Backend | Alibaba Cloud Function Compute, HTTP trigger |
| Model API | Qwen via DashScope OpenAI-compatible endpoint |
| Model confirmed live | `qwen-plus-2025-12-01` |
| Endpoint | `https://qwen-proof-fn-oxcybwtfys.eu-west-1.fcapp.run` |

---

## v2 addendum — post-initial-tests changes

*Applied after the original test run documented above.*

### Backend contract patched (`app.py`)

The FC handler was rewritten as `app.py` to replace the short-circuit `or` pattern:

```python
# old — code_envelope silently ignored when prompt is non-empty
user_prompt = payload.get("prompt") or payload.get("code_envelope")

# new — all three fields combined into one structured user message
user_message = _build_user_message(prompt, code_envelope, file_path)
```

The new handler returns `HTTP 400` for invalid JSON (previously returned 500), silences FC access logs, and includes the active model name in the `GET /` health-check response.

### Legacy fallback removed

`RELAY_LEGACY_MODE` and the merge-into-prompt path in `swarm/review.py` were removed. The backend now handles all three fields correctly and no client-side workaround is needed.

### HTTP Basic Authentication added

The FC endpoint is now protected by HTTP Basic auth. The relay client reads credentials from environment variables only:

```ini
RELAY_BASIC_AUTH_USER=…
RELAY_BASIC_AUTH_PASSWORD=…
```

Credentials are base64-encoded once at import time (`relay/config.py`) and injected as an `Authorization: Basic …` header on every request. Auth failures return a specific `RelayAuthError` with a diagnostic hint rather than a generic error.

A `.env.example` template is committed to the repo so collaborators know what to configure without seeing real credentials.

### Confirmed post-patch

- `python repospot.py --ping` → ✅ live endpoint up with correct credentials
- Wrong credentials → ✅ `HTTP 401 — authentication required` with setup hint
- All four CLI commands unchanged and working

---

*Built for the **Global AI Hackathon Series — Qwen Cloud Agent Society track**.*  
*The architecture — client → FC relay → Qwen Cloud — matches the pattern Alibaba recommends for HTTP-triggered FC functions and fulfils the hackathon's Qwen Cloud native requirement.*
