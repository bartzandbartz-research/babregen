# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""A fake LM Studio for a whole walk: the command ``lms`` and a model that writes modules."""

from __future__ import annotations

import contextlib
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from conftest import GOOD_CALC
from test_regen_eval_drivers_lms import KEY, SMALL, Machine

from babregen.drivers import lms

TEST = """def test_the_limit_is_the_largest_first_summand():
    assert add(100, 1) == 101
    with pytest.raises(ValueError):
        add(101, 0)
"""

SENTENCE = "`add(a, b)` is the sum of both numbers, and `add(a, b) == a + b`."


def suggested_test(code: str = TEST) -> str:
    """The reply of a model that suggests the test `code`."""
    return f"intent: C-1\nreason: It adds at the limit.\n```python\n{code}```\n"


def sentence_reply(new: str = SENTENCE) -> str:
    """The reply of a model that suggests the invariant `new`."""
    return f"intent: C-1\nreason: The sum was open.\ninvariant: {new}\n"


def advice_reply(answer: str, **lines: list[int]) -> str:
    """The reply of a model that advises `answer` and names the ranges `lines`."""
    return json.dumps({"answer": answer, "reason": f"A reason for {answer}."} | lines)


class Studio:
    """The modules that the model answers with, one after another, and its replies to the
    requests for advice; the last one stays. Without replies it advises `gap` at the gate
    and `generator` for a failed rebuild."""

    def __init__(self) -> None:
        self.modules = [GOOD_CALC]
        self.status = 200
        self.generated = 0
        self.advice: list[str | int] = []  # a number is an HTTP status
        self.built: list[str] = []  # the model of each request for a module
        self.advised: list[dict] = []  # the bodies of the requests for advice
        self.suggested: list[dict] = []  # the bodies of the requests for suggestions
        self.asked: list[dict] = []  # the streamed questions of a person
        self.reply = "By reading the code, rebuild line 2 returns `a`."
        self.slow = threading.Event()  # if set, an answer to a person never ends
        self.on_build = lambda: None  # called when a module is asked for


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
                self.send(200, {"data": [{"id": KEY}, {"id": SMALL}]})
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

        def stream(self, body):
            """A streamed reply: the reasoning first, then the answer and the usage."""
            usage = {"prompt_tokens": 20, "completion_tokens": 30}
            parts = [
                {"choices": [{"delta": {"reasoning_content": "Hm."}}]},
                {"choices": [{"delta": {"content": fake.reply}}]},
                {"choices": [{"delta": {}, "finish_reason": "stop"}]},
                {"choices": [], "usage": usage},
            ]
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            for n, part in enumerate(parts):
                if n and fake.slow.is_set():
                    time.sleep(30)
                line = json.dumps({"model": body["model"]} | part)
                self.wfile.write(f"data: {line}\n\n".encode())
                self.wfile.flush()

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            text, status = "391", 200
            system = body["messages"][0]["content"]
            if system.startswith("You answer") and body.get("stream"):
                fake.asked.append(body)
                with contextlib.suppress(OSError):  # the person stopped it
                    self.stream(body)
                return
            if system.startswith("You answer"):
                text = ""  # the request of one token before the first question
            elif system.startswith("You advise"):
                fake.advised.append(body)
                if fake.advice:
                    text = fake.advice[0]
                    if len(fake.advice) > 1:
                        fake.advice.pop(0)
                    if isinstance(text, int):
                        text, status = "", text
                else:
                    gate = "Decide what they are" in system
                    text = advice_reply(
                        "evaluation-gap" if gate else "model-gap", module=[1, 2]
                    )
            elif system.startswith(("You write one test", "You propose a new")):
                fake.suggested.append(body)
                one_test = system.startswith("You write one test")
                text = suggested_test() if one_test else sentence_reply()
            elif system != "Answer briefly.":
                fake.on_build()
                fake.generated += 1
                fake.built.append(body["model"])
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
