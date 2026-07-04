# repo.spot — Context

## Stack & runtime

- **Python 3.12+** — no type-checker or linter configured yet
- **Dependencies**: `openai`, `python-dotenv`; `relay/` uses only stdlib (`urllib`, `json`)
- **Infrastructure**: Alibaba Cloud Function Compute (HTTP trigger)
- **LLM**: Qwen via DashScope (OpenAI-compatible endpoint)
- **Backend entrypoint**: `app.py` (patched; handles `prompt` + `code_envelope` + `file_path` as separate fields)
- **Legacy backend**: `main.py` (old short-circuit version — kept for reference, do not redeploy)

## Non-negotiable rules

1. **QWEN_API_KEY never goes client-side.** The FC relay (`main.py`) is the only place that holds the key. The `relay/` package and `demo.py` have no access to it.
2. **`.env` is gitignored.** Keep `QWEN_API_KEY` and secrets out of version control.
3. **`relay/` is a thin pass-through.** No prompt transformation, caching, or business logic — it sends user input and returns the relay response.
4. **`main.py` is production code.** It must be deployable as-is to FC. Local dev uses `demo.py` + `relay/`.

## Workflow protocols

- **Local dev**: `python repospot.py <file>` or `python repospot.py --repo <dir>`
- **Quick REPL**: `python demo.py "prompt"` or `python demo.py` (simple relay REPL, no scoring)
- **Connection test**: `python verify_connection.py` (needs `QWEN_API_KEY` in `.env`)
- **Health check**: `python repospot.py --ping`
- **Risk score only**: `python repospot.py --score <file>`
- **Backend test**: `python test_backend.py` (starts app.py locally, runs 4 tests)
- **Deploy**: Ship `app.py` to Alibaba FC, set env vars in FC console

## Resolved architecture decisions

| Decision | Choice |
|---|---|
| Relay pattern | Thin FC pass-through — no client-side key |
| Client lib | stdlib `urllib` — zero extra deps in `relay/` |
| Response validation | Minimal — only assert `ok: bool`. Forward-compatible with unknown fields |
| Demo | Standalone `demo.py` — not part of `relay/` package |

## What not to do

- Do **not** add caching or prompt transformation to `relay/`
- Do **not** store the Qwen key in client configuration or source
- Do **not** use `relay/` for anything other than FC relay communication
- Do **not** commit `.env`

## Project-specific guidance

- If the relay endpoint changes, update `relay/config.py` and the default in `.env`
- If the backend response shape evolves, update `relay/validator.py` — keep it minimal
- The `relay/` package is importable by external code — maintain backward compatibility
- `swarm/risk.py` uses the exact formula from the README — do not change weights without updating README
- `app.py` is the production backend — `main.py` is the old version, kept for reference only
- `swarm/review.py` sends all three fields separately; the backend assembles the structured prompt
- `repospot.py` is the main CLI entry point; `demo.py` stays as the simple relay REPL
- Architecture diagram: `docs/architecture.md` — keep in sync with any structural changes
