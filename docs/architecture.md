# repo.spot — Architecture

**Global AI Hackathon Series — Qwen Cloud Agent Society track**

---

## Diagram

```mermaid
flowchart TD
    Dev["🧑‍💻 Developer\nLocal repository"]

    subgraph CLIENT["Client — Python CLI  (repospot.py)"]
        Risk["Risk Scorer\nswarm/risk.py\n\nC_norm · S_count · H_churn\nno LLM calls"]
        Review["Review Flow\nswarm/review.py"]
        Relay["Relay Client\nrelay/client.py\nstdlib urllib · zero deps"]
    end

    subgraph ALIBABA["☁️  Alibaba Cloud"]
        FC["Function Compute\nHTTP Trigger\napp.py"]
        Env["FC Environment\nQWEN_API_KEY\nQWEN_MODEL"]
    end

    subgraph QWEN["🤖  Qwen Cloud"]
        Model["qwen-plus-2025-12-01\nvia DashScope\nOpenAI-compatible API"]
    end

    Dev -->|"file path"| Risk
    Risk -->|"Risk ≥ 65\ntargeted"| Review
    Risk -->|"Risk < 65\nskipped"| Dev
    Review -->|"call_relay(\n  prompt,\n  code_envelope,\n  file_path\n)"| Relay
    Relay -->|"POST JSON\nHTTPS"| FC
    Env -.->|"injects key"| FC
    FC -->|"OpenAI chat.completions\nstructured user message"| Model
    Model -->|"reply"| FC
    FC -->|"{ ok, model, reply }"| Relay
    Relay -->|"ReviewResult"| Review
    Review -->|"risk matrix\n+ model feedback"| Dev
```

---

## Component notes

### 🧑‍💻 Developer / local repository

The user runs `repospot.py` against any local source repository or individual file. No cloud credentials are needed on the client — only the FC endpoint URL.

---

### Risk Scorer — `swarm/risk.py`

Runs entirely locally before any network call is made.

```
Risk = 0.5 × C_norm  +  0.3 × S_count  +  0.2 × H_churn
```

| Component | Measures |
|---|---|
| **C_norm** | Lines × average nesting depth, scaled 0–100 |
| **S_count** | Hits on danger patterns (`eval`, `exec`, `secret`, `JWT`, …), 10 pts each |
| **H_churn** | Git commits on file in last 90 days × 5, capped at 100 |

Files with **Risk ≥ 65** are targeted for review. Files below threshold are skipped — keeping LLM costs predictable.

---

### Review Flow — `swarm/review.py`

Reads the file, enforces a 32 KB size guard, and calls the relay with three discrete fields:

```json
{
  "prompt":        "Review this file for correctness...",
  "code_envelope": "<full file contents>",
  "file_path":     "src/auth.py"
}
```

No prompt engineering happens here — field assembly is the backend's responsibility.

---

### Relay Client — `relay/client.py`

Thin HTTP client using Python stdlib only (`urllib`, `json`). No Qwen SDK, no API key, no extra dependencies.

**Error hierarchy:**

| Exception | Cause |
|---|---|
| `RelayNetworkError` | Timeout / DNS / connection refused |
| `RelayHTTPError` | Non-2xx status |
| `RelayParseError` | Response is not valid JSON |
| `RelayResponseError` | JSON missing required `ok` field |
| `RelayBackendError` | `{"ok": false, "error": "..."}` |

---

### Function Compute — `app.py`

Single-file Python HTTP handler deployed to **Alibaba Cloud Function Compute** with an HTTP trigger. Runs on the custom Python runtime, listening on port 9000.

The handler:
1. Validates the `Authorization: Basic …` header (HTTP Basic auth)
2. Reads `prompt`, `code_envelope`, and `file_path` from the POST body
3. Assembles them into a structured user message (no field silently overrides another)
4. Calls Qwen via the OpenAI-compatible DashScope endpoint
5. Returns `{ ok, model, reply }` or `{ ok: false, error }`

The `QWEN_API_KEY` is stored in FC environment variables only — it never appears in client code or HTTP traffic.

---

### Qwen — `qwen-plus-2025-12-01`

Called via `dashscope-intl.aliyuncs.com/compatible-mode/v1` using the `openai` Python SDK. The model receives:

- A system prompt: *"You are repo.spot, a precise code review assistant…"*
- A user message combining the instruction, file path context, and code block

---

## Data flow summary

```
repospot.py --repo ./my-project
    │
    ├─ score_file(each .py/.js/…)          # local, no network
    │       Risk < 65 → skip
    │       Risk ≥ 65 → ↓
    │
    ├─ review_file(path)
    │       reads file → call_relay(prompt, code_envelope, file_path)
    │               │
    │               └─ POST https://…fcapp.run/
    │                       │
    │                       └─ FC app.py → Qwen → reply
    │                               │
    │                       ← { ok:true, model:…, reply:… }
    │
    └─ renders risk matrix + per-file review in terminal
```

---

## Security properties

| Property | How |
|---|---|
| `QWEN_API_KEY` never client-side | Key lives in FC env vars only |
| No secrets in source or `.env` | `.env` is gitignored; key set in FC console |
| FC endpoint protected by HTTP Basic auth | `RELAY_BASIC_AUTH_USER` / `RELAY_BASIC_AUTH_PASSWORD` in `.env` only |
| Auth credentials never hardcoded | Encoded once at import time from env vars; absent from all source files |
| Auth failures surface as `RelayAuthError` | Clear diagnostic message with setup instructions |
| `.env.example` committed, `.env` gitignored | Collaborators see what to configure; real secrets never committed |
| `relay/` has zero runtime deps | Reduces supply-chain risk |
| 32 KB file cap | Prevents accidental large payload costs |
| Risk threshold before LLM call | Cost control; only high-risk files reach Qwen |
