"""
app.py — Alibaba Cloud Function Compute HTTP handler (production code).

Deploy this file to FC as the entrypoint.
Local dev uses demo.py + relay/ — do NOT run this locally with your Qwen key in the shell.

Environment variables (set in FC console — never client-side):
    QWEN_API_KEY   — DashScope API key  (required)
    QWEN_MODEL     — model name         (default: "qwen-plus")
    PORT           — local fallback port (default: 9000)

Request contract (POST /):
    {
        "prompt":        "...",   # instruction / question  (optional but recommended)
        "code_envelope": "...",   # file contents to review (optional)
        "file_path":     "..."    # file path hint           (optional)
    }

Response contract:
    {
        "ok":    true | false,
        "model": "qwen-plus-2025-12-01",
        "reply": "...",
        "error": "..."            # only present when ok=false
    }

All three request fields are combined into a single, structured user message
before being forwarded to Qwen. No field silently wins over another.
"""

import os
import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from openai import OpenAI

# ---------------------------------------------------------------------------
# Initialise the OpenAI-compatible DashScope client.
# The key is read from FC environment variables — never from the request.
# ---------------------------------------------------------------------------
client = OpenAI(
    api_key=os.environ.get("QWEN_API_KEY"),
    base_url="https://dashscope-intl.aliyuncs.com/compatible-mode/v1",
)

MODEL = os.environ.get("QWEN_MODEL", "qwen-plus")

SYSTEM_PROMPT = (
    "You are repo.spot, a precise code review assistant. "
    "When given source code, return concise, actionable feedback. "
    "Focus on correctness, security, and one concrete improvement. "
    "Keep replies short and well-structured."
)


# ---------------------------------------------------------------------------
# Prompt builder — combines all three envelope fields into one user message.
# No field shadows another; missing fields are silently omitted.
# ---------------------------------------------------------------------------

def _build_user_message(prompt: str, code_envelope: str, file_path: str) -> str:
    """
    Assemble the user message from the three envelope fields.

    Result shape (fields present in this example):

        Review this file for correctness and suggest one improvement.

        File: src/auth.py

        ```
        def login(user, pw):
            ...
        ```
    """
    parts: list[str] = []

    if prompt:
        parts.append(prompt.strip())

    if file_path:
        parts.append(f"\nFile: {file_path.strip()}")

    if code_envelope:
        parts.append(f"\n```\n{code_envelope.rstrip()}\n```")

    return "\n".join(parts) if parts else "Respond with: ACK"


# ---------------------------------------------------------------------------
# HTTP handler
# ---------------------------------------------------------------------------

class handler(BaseHTTPRequestHandler):

    def log_message(self, fmt, *args):  # silence default access log in FC
        pass

    def _send(self, code: int, data: dict) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    # GET / — health check
    def do_GET(self) -> None:
        self._send(200, {
            "ok": True,
            "service": "repo-spot-fc-relay",
            "model": MODEL,
            "message": "POST JSON with prompt, code_envelope, file_path",
        })

    # POST / — review request
    def do_POST(self) -> None:
        try:
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length) if length > 0 else b"{}"

            try:
                payload = json.loads(raw.decode("utf-8"))
            except json.JSONDecodeError as exc:
                self._send(400, {"ok": False, "error": f"Invalid JSON: {exc}"})
                return

            if not isinstance(payload, dict):
                self._send(400, {"ok": False, "error": "Request body must be a JSON object"})
                return

            prompt        = payload.get("prompt", "") or ""
            code_envelope = payload.get("code_envelope", "") or ""
            file_path     = payload.get("file_path", "") or ""

            user_message = _build_user_message(prompt, code_envelope, file_path)

            resp = client.chat.completions.create(
                model=MODEL,
                messages=[
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user",   "content": user_message},
                ],
                max_tokens=800,
            )

            reply = resp.choices[0].message.content if resp.choices else ""

            self._send(200, {
                "ok":    True,
                "model": MODEL,
                "reply": reply,
            })

        except Exception as exc:
            self._send(500, {
                "ok":    False,
                "error": str(exc),
            })


# ---------------------------------------------------------------------------
# Local entrypoint (for smoke-testing only — not used in FC deployment)
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    port = int(os.environ.get("PORT", "9000"))
    server = HTTPServer(("0.0.0.0", port), handler)
    print(f"[repo.spot FC relay]  listening on http://0.0.0.0:{port}")
    print(f"[repo.spot FC relay]  model: {MODEL}")
    server.serve_forever()
