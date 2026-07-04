"""
main.py — Alibaba Cloud Function Compute HTTP handler (production code).

Deploy this file to FC. It MUST NOT be run locally with the Qwen API key
in your shell; use demo.py + relay/ for local development.

Environment variables (set in FC console):
    QWEN_API_KEY   — DashScope API key  (NEVER expose client-side)
    QWEN_MODEL     — model name, default "qwen-plus"
    PORT           — port for local __main__ fallback, default 9000
"""

import os
import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from openai import OpenAI

client = OpenAI(
    api_key=os.environ.get("QWEN_API_KEY"),
    base_url="https://dashscope-intl.aliyuncs.com/compatible-mode/v1"
)

MODEL = os.environ.get("QWEN_MODEL", "qwen-plus")


class handler(BaseHTTPRequestHandler):
    def _send(self, code, data):
        body = json.dumps(data).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self._send(200, {
            "ok": True,
            "service": "repo-spot-fc-relay",
            "message": "POST JSON to this endpoint"
        })

    def do_POST(self):
        try:
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length) if length > 0 else b"{}"
            payload = json.loads(raw.decode("utf-8"))

            # Primary field: "prompt". Fallback: "code_envelope".
            user_prompt = payload.get("prompt") or payload.get("code_envelope") or "Reply with ACK"

            resp = client.chat.completions.create(
                model=MODEL,
                messages=[
                    {"role": "system", "content": "You are a precise backend relay. Return concise, useful output."},
                    {"role": "user", "content": user_prompt}
                ],
                max_tokens=800
            )

            self._send(200, {
                "ok": True,
                "model": MODEL,
                "reply": resp.choices[0].message.content
            })
        except Exception as e:
            self._send(500, {
                "ok": False,
                "error": str(e)
            })


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "9000"))
    server = HTTPServer(("0.0.0.0", port), handler)
    print(f"FC relay running locally on http://0.0.0.0:{port}")
    server.serve_forever()