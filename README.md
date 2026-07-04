# repo.spot

**Autonomous DevSecOps agent swarm for self-healing repositories.**

Built for the **Global AI Hackathon Series — Qwen Cloud Agent Society track**.

repo.spot deploys a squad of Qwen-powered agents — Security Auditor, Code Architect, and QA Reviewer — that scan a Git repository, score every file by risk, and propose targeted patches for the most critical issues. Agents negotiate in a bounded loop with three verdicts: **APPROVE**, **REVISE**, or **ESCALATE**. The human stays in the loop for final sign-off, but the machine does the triage.

---

## Key features

- **Risk-based targeting** — Complexity, sensitivity (secret/crypto/exec patterns), and git churn (90-day history) are fused into a single score. Only files with `Risk ≥ 65` reach the LLM, keeping costs predictable.
- **Multi-agent negotiation** — Three specialist agents (Auditor → Architect → QA) with narrow JSON schemas. No free‑form chat. Each agent has a single job and a bounded output.
- **Bounded loop** — A strict state machine drives the workflow. At most one revision round (two Architect calls) before escalation. Demo‑safe: invalid JSON gets one repair attempt, then escalates.
- **Qwen Cloud native** — Runs on Alibaba Cloud Function Compute, calls Qwen via the OpenAI‑compatible endpoint. Models are configurable per agent role.
- **Visible swarm UX** — Console or web dashboard shows a risk matrix, streaming agent dialogue with `[Auditor]`, `[Architect]`, `[QA]` tags, side‑by‑side diffs, and an ROI panel.

---

## Architecture

```
┌─────────────────────────────────────────────────────┐
│                    Controller                        │
│  (strict state machine — not free-form chat)         │
│                                                      │
│  ┌──────────┐   ┌──────────┐   ┌──────────┐        │
│  │ Auditor  │ → │Architect │ → │    QA    │        │
│  │ (find)   │   │ (patch)  │   │(verify)  │        │
│  └──────────┘   └──────────┘   └──────────┘        │
│       │              │              │               │
│       ▼              ▼              ▼               │
│  ┌──────────────────────────────────────────┐       │
│  │        Qwen Cloud (DashScope)            │       │
│  │  dashscope-intl.aliyuncs.com/v1          │       │
│  │  Models: MODEL_AUDITOR / _ARCHITECT / _QA│       │
│  └──────────────────────────────────────────┘       │
└─────────────────────────────────────────────────────┘
       │
       ▼
  Alibaba Cloud Function Compute (FC relay)
       │
       ▼
  Target repository (git clone / scan)
```

All agent calls go through an **FC relay** that holds the Qwen API key — the key never reaches the client. The relay is a single‑file Python function, trivially deployable.

---

## Risk scoring

Every file in the repository gets a **Risk score** before any agent is invoked:

```
Risk = 0.5 × C_norm + 0.3 × S_count + 0.2 × H_churn
```

| Component | Weight | Definition |
|---|---|---|
| **Cₙₒᵣₘ** (complexity) | 0.5 | lines × nesting depth, scaled 0–100 |
| **S_cₒᵤₙₜ** (sensitivity) | 0.3 | regex hits on `eval`, `exec`, `password`, `secret`, `crypto`, `JWT`, `$_POST`, `$_GET`, `db_query`, `process.env`, `query` — 10 pts each, capped at 100 |
| **H_cₕᵤᵣₙ** (git churn) | 0.2 | `git log --since="90 days ago" --oneline -- <file> | wc -l` × 5, capped at 100 |

**Threshold:** `Risk ≥ 65` → file is sent to Qwen for auditing.  
**Below threshold:** file is treated as stable and used only for structural context.

---

## Agent swarm workflow

```
                        ┌──────────────┐
                        │  Build chunk  │
                        │  envelope     │
                        └──────┬───────┘
                               ▼
                        ┌──────────────┐
                        │   Auditor    │ ◄── emits up to 3 findings
                        │              │      (severity, evidence,
                        └──────┬───────┘       line range, fix direction)
                               │
                    ┌──────────┴──────────┐
                    ▼                     ▼
             APPROVE                    REVISE
             (mark safe,           ┌──────────────┐
              no patch)            │  Architect   │ ◄── outputs unified diff
                                   └──────┬───────┘
                                          ▼
                                    ┌──────────────┐
                                    │     QA       │ ◄── passes / fails /
                                    └──────┬───────┘      uncertain
                                           │
                               ┌───────────┴───────────┐
                               ▼                       ▼
                         APPROVE                   REVISE
                     (candidate patch)      ┌──────────────────┐
                                             │  round < 2?      │
                                             │  → one more      │
                                             │    Architect try │
                                             │  → else          │
                                             │    ESCALATE      │
                                             └──────────────────┘
```

### Agent roles

**Auditor** — Reads a chunk envelope for a target file. Emits up to 3 findings with `severity`, `evidence`, `line_range`, and a recommended fix direction. Does not write patches.

**Architect** — Consumes the Auditor's top finding. Produces the smallest backward‑compatible patch as a unified diff. Avoids refactoring unrelated code and preserves public interfaces where possible.

**QA** — Challenges the patch for regressions, compatibility, and incomplete remediation. Returns `status` (pass / fail / uncertain), one blocking issue (if any), and a small set of test cases.

### Verdicts

| Verdict | Meaning |
|---|---|
| **APPROVE** | No issues found (Auditor) or patch is sound (QA). File is marked safe or patched. |
| **REVISE** | Issue detected — pass to next agent (Auditor → Architect) or allow one revision (Architect → QA). |
| **ESCALATE** | Second revision failed, or agent output was invalid twice. Human must decide. |

---

## Demo and usage

### Console demo

```
$ python demo.py --repo /path/to/target/repo

Risk Matrix
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  File                      C_norm  S_count  H_churn  Risk
  src/auth.py                  82       70       45     72  ◄── TARGETED
  src/api/payments.py          65       80       30     68  ◄── TARGETED
  src/config/db.py             45       60       10     48
  src/utils/format.py          12        0       20      2
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

[Auditor] src/auth.py — line 142: hardcoded JWT secret
  Severity: high
  Evidence: jwt.sign(payload, "supersecret")
  Fix: move secret to env var

[Architect] src/auth.py — proposed patch
  @@ -140,6 +140,7 @@
  -jwt.sign(payload, "supersecret")
  +jwt.sign(payload, os.environ["JWT_SECRET"])

[QA] src/auth.py — status: pass
  Test cases:
    1. Token generation with env set → passes
    2. Token generation with missing env → raises KeyError (documented)
    3. Existing token validation unchanged → passes

✅  Candidate patch written to patches/src-auth.diff
```

### Web dashboard

A web UI (Flask/FastAPI) provides the same information rendered as:
- Risk matrix table with per‑file scores and targeted files highlighted.
- Streaming multi‑agent dialogue with `[Auditor]`, `[Architect]`, `[QA]` tags.
- Side‑by‑side git diff view.
- ROI panel showing "Issues mitigated", "Estimated time saved", and "Patch count."

---

## Setup (Qwen Cloud + Alibaba Cloud)

### 1. Qwen Cloud access

1. Create an account on [Alibaba Cloud DashScope](https://dashscope.console.aliyun.com/).
2. Obtain an API key from the DashScope console.
3. Set the key as the `QWEN_API_KEY` environment variable on your FC deployment (never in client code).

### 2. Deploy the FC relay

The relay (`main.py`) is a single HTTP handler. Deploy it to **Alibaba Cloud Function Compute** with an HTTP trigger.

Required environment variables in the FC console:

| Variable | Default | Description |
|---|---|---|
| `QWEN_API_KEY` | — | DashScope API key |
| `QWEN_MODEL` | `qwen-plus` | Default Qwen model |
| `MODEL_AUDITOR` | `qwen-plus` | Auditor model override |
| `MODEL_ARCHITECT` | `qwen-plus` | Architect model override |
| `MODEL_QA` | `qwen-plus` | QA model override |

### 3. Configure the client

Create a `.env` file (local dev only):

```
RELAY_ENDPOINT_URL=https://your-fc-instance.fcapp.run
RELAY_DEBUG=0
RELAY_TIMEOUT=30
```

---

## Local development

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# Set up your .env (see above)

# Test the relay connection
python verify_connection.py

# Run the swarm demo on a target repo
python demo.py --repo ../some-repo

# Interactive REPL mode
python demo.py
```

### Project layout

```
main.py                  — FC HTTP relay (production)
relay/
  __init__.py            — package exports
  client.py              — thin HTTP client (call_relay, ping_relay)
  config.py              — endpoint URL, timeout, debug flag
  validator.py           — response-shape validator
swarm/                   — multi‑agent controller
  controller.py          — state machine orchestrator
  auditor.py             — Auditor agent prompt + schema
  architect.py           — Architect agent prompt + schema
  qa.py                  — QA agent prompt + schema
  risk.py                — Risk scoring engine
demo.py                  — console demo + REPL
verify_connection.py     — direct Qwen smoke test
```

---

## Limitations & future work

- **Static analysis only.** The system scans source text — it does not run tests or deploy patches. Patch correctness is bounded by LLM reasoning + QA review, not execution.
- **One revision round.** The loop allows a single Architect revision. Production deployments may want configurable depth or iterative QA.
- **Single‑repo scope.** The current design targets one repository per run. Multi‑repo orchestration is a natural extension.
- **No real‑time monitoring.** The system is pull‑based (you run it against a repo). Integration with CI/CD or webhooks would enable continuous self‑healing.
- **Patch granularity.** Patches are file‑level. Cross‑file changes require explicit coordination, which is future work.

---

## License

MIT

---

*Built for the **Global AI Hackathon Series — Qwen Cloud Agent Society track**.*  
*Multi‑agent negotiation, measurable risk reduction, and human‑in‑the‑loop DevSecOps.*
