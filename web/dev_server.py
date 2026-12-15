"""Serve the demo locally with the offline mock (or a real model if FINEPRINT_PROVIDER is set).

    python web/dev_server.py        # then open http://localhost:8767
"""
from __future__ import annotations

import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from whereused import api  # noqa: E402
from whereused.llm import get_llm  # noqa: E402

LLM = get_llm()


class H(BaseHTTPRequestHandler):
    def _send(self, code: int, body: bytes, kind: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self._send(200, (ROOT / "web" / "index.html").read_bytes(), "text/html; charset=utf-8")

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        name = self.path.rsplit("/", 1)[-1]
        try:
            out = {"config": lambda: api.config(LLM.name), 
                   "run": lambda: api.run(body, LLM)}[name]()
            self._send(200, json.dumps(out).encode(), "application/json")
        except (api.ApiError, KeyError) as e:
            self._send(400, json.dumps({"error": str(e)}).encode(), "application/json")

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    print("http://localhost:8767")
    ThreadingHTTPServer(("127.0.0.1", 8767), H).serve_forever()
