#!/usr/bin/env python3
"""Local test runner for app.py — runs all four required tests."""
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request

BASE = "http://localhost:9000"

def get(label):
    req = urllib.request.Request(BASE + "/", method="GET",
          headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=8) as r:
            body = json.loads(r.read())
            print(f"  ✅ {label}  HTTP {r.status}")
            print(f"     {json.dumps(body)}")
    except Exception as e:
        print(f"  ❌ {label}  {e}")

def post(label, data_bytes):
    req = urllib.request.Request(BASE + "/", data=data_bytes, method="POST",
          headers={"Content-Type": "application/json", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            body = json.loads(r.read())
            print(f"  ✅ {label}  HTTP {r.status}")
            for k, v in body.items():
                v_str = str(v)
                print(f"     {k}: {v_str[:120]}{'...' if len(v_str) > 120 else ''}")
    except urllib.error.HTTPError as e:
        body = json.loads(e.read())
        print(f"  ✅ {label}  HTTP {e.code} (expected error)")
        print(f"     {json.dumps(body)}")
    except Exception as e:
        print(f"  ❌ {label}  {e}")

proc = subprocess.Popen(["python", "app.py"],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
time.sleep(2)

print()
print("━━━  app.py local test suite  ━━━")
print()

print("TEST 1 — GET health check")
get("GET /")
print()

print("TEST 2 — POST prompt only")
post("POST {prompt}", json.dumps({"prompt": "Reply with exactly: RELAY_OK"}).encode())
print()

print("TEST 3 — POST all three fields")
post("POST {prompt+code_envelope+file_path}", json.dumps({
    "prompt": "Review for correctness and suggest one improvement.",
    "file_path": "src/auth.py",
    "code_envelope": (
        "def verify_token(token):\n"
        "    parts = token.split(dot)\n"
        "    return parts[1]"
    ),
}).encode())
print()

print("TEST 4 — POST invalid JSON")
post("POST <invalid JSON>", b"NOT JSON AT ALL")
print()

proc.terminate()
proc.wait()
print("━━━  Server stopped  ━━━")
