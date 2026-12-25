# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""A fake LM Studio for a whole walk: the command ``lms`` and a model that writes modules."""

from __future__ import annotations

import contextlib
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from conftest import GOOD_CALC
from test_regen_eval_drivers_lms import KEY, Machine

from babregen.drivers import lms


class Studio:
    """The modules that the model answers with, one after another; the last one stays."""

    def __init__(self) -> None:
        self.modules = [GOOD_CALC]
        self.status = 200
        self.generated = 0


@contextlib.contextmanager
def studio(tmp_path: Path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    state_file = home / "state.json"
    fake = Studio()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def send(self, status, payload):
            data = json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.path == "/v1/models":
                self.send(200, {"data": [{"id": KEY}]})
                return
            loaded = json.loads(state_file.read_text())["loaded"]
            self.send(
                200,
                {
                    "data": [
                        {
                            "id": key,
                            "state": "loaded",
                            "quantization": "BF16",
                            "loaded_context_length": length,
                        }
                        for key, length in loaded.items()
                    ]
                },
            )

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            text, status = "391", 200
            if body["messages"][0]["content"] != "Answer briefly.":
                fake.generated += 1
                module = fake.modules[0]
                if len(fake.modules) > 1:
                    fake.modules.pop(0)
                text, status = f"````python\n{module}````\n", fake.status
            self.send(
                status,
                {
                    "model": body["model"],
                    "choices": [
                        {"message": {"content": text}, "finish_reason": "stop"}
                    ],
                    "usage": {
                        "prompt_tokens": 20,
                        "completion_tokens": 30,
                        "completion_tokens_details": {"reasoning_tokens": 12},
                    },
                },
            )

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    port = httpd.server_address[1]
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setattr(lms, "_memory_gb", lambda: 128.0)
    monkeypatch.setattr(lms, "_find_lms", lambda: str(home / ".lmstudio/bin/lms"))
    Machine(home, f"http://127.0.0.1:{port}", port)
    try:
        yield fake
    finally:
        httpd.shutdown()
        httpd.server_close()
