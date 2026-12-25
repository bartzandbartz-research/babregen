# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Tests of drivers/local.py and _tools.py, with a fake ``/v1/chat/completions`` server."""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import shutil
import socket
import stat
import struct
import sys
import threading
import time
import tomllib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from conftest import BAD_CALC, GOOD_CALC, git, git_available

from babregen import __version__
from babregen._pytest_runner import SUMMARY
from babregen._tools import (
    DEFAULT_TIMEOUT,
    SESSION_TIMEOUT,
    ConfigurationError,
    ExternalToolError,
    require_executable,
)
from babregen.cli import main
from babregen.drivers import local
from babregen.drivers.chat import LOCAL_HOSTS, Session, local_address, probe_endpoint
from babregen.drivers.local import read_allowed
from babregen.events import read_events
from babregen.judge import Tally, run_keys
from babregen.studyplan import Generator

needs_git = pytest.mark.skipif(not git_available(), reason="git is not installed")
needs_lsof = pytest.mark.skipif(shutil.which("lsof") is None, reason="lsof missing")


DEPENDENTS = 1
"""Dependents of the sample unit that pass on its original."""

META = ("delay", "usage", "model", "status", "trickle", "redirect", "echo", "reasoning")
"""Keys of a scripted reply that shape the answer instead of the choice."""


class FakeServer:
    """A stdlib HTTP server that plays a model: it answers from a script.

    A reply is a text, a choice (a dict with ``text`` and ``finish_reason``), ``{"reset":
    True}`` for a reset connection, ``{"raw": str}`` or ``{"bytes": bytes}`` for a body
    as it is, and may carry ``reasoning``, ``usage``, ``model``, ``status``, ``delay`` (seconds before
    the answer), ``trickle`` (seconds between the bytes of a raw body), ``redirect`` or
    ``echo`` (the reply is the module of the repair prompt, byte for byte).
    """

    def __init__(
        self, replies: dict[str, list[str | dict[str, str]]], models=("fake-model",)
    ):
        self.replies = replies  # kind -> successive texts
        self.requests: list[dict] = []
        self.paths: list[str] = []  # every GET and POST, in order
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):  # keep the test output quiet
                pass

            def _send(self, status: int, payload: dict) -> None:
                body = json.dumps(payload).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                outer.paths.append(self.path)
                if self.path == "/v1/models":
                    self._send(200, {"data": [{"id": m} for m in models]})
                else:
                    self._send(404, {})

            def _raw(self, status: int, raw: bytes, trickle: float = 0.0) -> None:
                self.send_response(status)
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                if not trickle:
                    self.wfile.write(raw)
                    return
                for i in range(len(raw)):  # a byte at a time, never idle for long
                    self.wfile.write(raw[i : i + 1])
                    self.wfile.flush()
                    time.sleep(trickle)

            def do_POST(self):
                outer.paths.append(self.path)
                assert self.path == "/v1/chat/completions"
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                outer.requests.append(body)
                prompt = body["messages"][1]["content"]
                kind = "repair" if "<failures>" in prompt else "generate"
                queue = outer.replies.get(kind, [""])
                reply = queue.pop(0) if len(queue) > 1 else queue[0]
                if isinstance(reply, dict) and reply.get("reset"):
                    # an RST instead of an answer: the client sees a reset connection
                    linger = struct.pack("ii", 1, 0)
                    self.connection.setsockopt(
                        socket.SOL_SOCKET, socket.SO_LINGER, linger
                    )
                    self.connection.close()
                    self.close_connection = True
                    return
                meta = {}
                if isinstance(reply, dict):
                    meta = {k: reply[k] for k in META if k in reply}
                    reply = {k: v for k, v in reply.items() if k not in META}
                if meta.get("echo"):  # return the module of the prompt, unchanged
                    shown = prompt.split('<module file="', 1)[1].split('">\n', 1)[1]
                    reply = fenced(shown.split("\n</module>", 1)[0])
                time.sleep(meta.get("delay", 0))
                if "redirect" in meta:
                    self.send_response(302)
                    self.send_header("Location", meta["redirect"])
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                status = meta.get("status", 200)
                if isinstance(reply, dict) and "raw" in reply:
                    self._raw(status, reply["raw"].encode(), meta.get("trickle", 0.0))
                    return
                if isinstance(reply, dict) and "bytes" in reply:
                    self._raw(status, reply["bytes"])
                    return
                if isinstance(reply, str):
                    reply = {"text": reply, "finish_reason": "stop"}
                message = {"role": "assistant", "content": reply["text"]}
                if "reasoning" in meta:
                    message["reasoning_content"] = meta["reasoning"]
                choice = {"message": message} | {
                    k: v for k, v in reply.items() if k != "text"
                }
                self._send(
                    status,
                    {
                        "model": meta.get("model", body["model"]),
                        "choices": [choice],
                        "usage": meta.get(
                            "usage", {"prompt_tokens": 11, "completion_tokens": 7}
                        ),
                    },
                )

        class Quiet(ThreadingHTTPServer):
            def handle_error(self, request, client_address):  # a reset is on purpose
                pass

        self.httpd = Quiet(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.httpd.shutdown()
        self.httpd.server_close()


def fenced(code: str) -> str:
    return f"Here is the module:\n```python\n{code}```\n"


# --- pure helpers (fast) -------------------------------------------------------


def test_code_block_uses_the_outermost_fences():
    nested = 'Intro\n```python\n"""Doc.\n\nExamples:\n    ```{python}\n    X = 1\n    ```\n"""\nY = 2\n```\nBye\n'
    code = local.code_block(nested)
    assert code is not None and code.startswith('"""Doc.') and code.endswith("Y = 2\n")
    assert "```{python}" in code
    assert local.code_block("```py\nA = 1\n```") == "A = 1\n"
    assert local.code_block("```\nA = 1\n```") == "A = 1\n"
    assert local.code_block("no fence at all") is None
    assert local.code_block("```python\nunterminated\n") is None
    assert local.code_block("```python\nA = 1\n  ```\n") is None
    assert local.code_block('```python\n"""Examples:\n    ```\n') is None
    assert local.code_block("```python\ndef invalid(\n```\n") == "def invalid(\n"
    source = '"""Example.\n```\n"""\nX = 1\n'
    assert local.code_block(f"```python\n{source}```\n") == source
    assert local.code_block(f"````python\n{source}````\n") == source
    assert local.code_block(f"````python\n{source}  ````\n") == source


def test_a_reply_that_ends_with_a_fence_of_another_length_has_a_module():
    source = '"""Doc.\n\nExamples:\n    ```{python}\n    X = 1\n    ```\n"""\nY = 2\n'
    # four backticks opened and three closed, as some generators answer
    assert local.code_block(f"````python\n{source}```\n") == source
    assert local._block(f"````python\n{source}```\n") == (source, 4, 3)
    assert local._block(f"Here:\n````python\n{source}```  \n\n \n") == (source, 4, 3)
    assert local._block(f"```python\n{source}````\n") == (source, 3, 4)
    # fences of one length are read as before, and the lengths say so
    assert local._block(f"````python\n{source}````\nBye\n") == (source, 4, 4)
    assert local._block(f"```python\n{source}```\n") == (source, 3, 3)
    # a fence of another length closes the block only as the last line of the reply
    assert local.code_block(f"````python\n{source}```\nThat is the module.\n") is None
    # the fence of a docstring is indented and closes nothing
    assert (
        local.code_block('````python\n"""Examples:\n    ```{python}\n    ```\n') is None
    )
    assert local.code_block("````python\nX = 1\n") is None
    assert local.code_block("````python\n```\n") == "\n"


def test_code_block_splits_lines_on_the_newline_only():
    # \x0b, \x0c, \x85, U+2028 and U+2029 are line breaks for str.splitlines and
    # nothing else: they are part of the module, also in the line of a fence.
    odd = "\x0b\x0c\x85\u2028\u2029"
    source = f'X = "a{odd}b"\n\x0c\nY = 1  # {odd} end\n'
    assert local.code_block(f"```python\n{source}```\n") == source
    assert local.code_block(f"Here:\n```python\n{source}```\n") == source
    # a fence that a separator follows is not a fence line
    assert local.code_block("```python\u2028X = 1\n```\n") is None
    # a reply with Windows line ends is read as before
    assert local.code_block("```python\r\nA = 1\r\n```\r\n") == "A = 1\n"


def test_the_prompts_name_the_bundle_by_its_one_name_and_state_no_rule_of_their_own():
    """The bundle is the regeneration bundle, and the task and the conventions are read
    from it: the prompts repeat neither (decision bundle-names-keys)."""
    prompts = (local.SYSTEM, local.GENERATE, local.REPAIR)
    assert all("regeneration bundle" in text for text in prompts)
    assert not any("specification bundle" in text for text in prompts)
    for word in ("depends_on", "SPDX", "black", "docstring"):
        assert word not in local.GENERATE, word
    assert "the task that the bundle states before its first section" in local.GENERATE
    assert "every\nconvention of its section Architecture" in local.GENERATE


def made(**settings) -> Generator:
    options = {"model": "m", "session_timeout": 1.0, "context_length": 32768}
    return Generator(**{**options, **settings}).filled()


def session_of(endpoint, log, **settings) -> Session:
    return Session(made(**settings), log, system="SYS", endpoint=endpoint)


def prompt_of(request: dict) -> str:
    return request["messages"][1]["content"]


DEAD = "http://127.0.0.1:9"  # nothing listens there


def test_session_posts_a_chat_request_and_logs_the_exchange(tmp_path, capsys):
    with FakeServer({"generate": ["hello"], "repair": ["hello"]}) as server:
        session = session_of(
            server.url + "/",
            tmp_path / "sessions.jsonl",
            max_tokens=99,
            temperature=0.1,
            top_p=0.9,
            top_k=3,
        )
        assert session("generate", "USER TEXT", 5) == "hello"
        assert session("repair", "<failures>", 8) == "hello"
    first, second = server.requests
    assert first == {
        "model": "m",
        "messages": [
            {"role": "system", "content": "SYS"},
            {"role": "user", "content": "USER TEXT"},
        ],
        "max_tokens": 99,
        "temperature": 0.1,
        "top_p": 0.9,
        "top_k": 3,
        "seed": 5,
        "stream": False,
    }
    assert second["seed"] == 8
    records = session.records
    assert [r["n"] for r in records] == [1, 2] and records[0]["prompt_tokens"] == 11
    lines = (tmp_path / "sessions.jsonl").read_text().splitlines()
    assert len(lines) == 2
    reply = json.loads(lines[0])["reply"]
    assert reply["choices"][0]["message"]["content"] == "hello"
    assert "session 1 generate: 11 in, 7 out" in capsys.readouterr().out


def test_session_records_the_hash_of_the_messages(tmp_path):
    with FakeServer({"generate": ["x"]}) as server:
        session = session_of(server.url, tmp_path / "s.jsonl")
        session("generate", "USER", 1)
    messages = server.requests[0]["messages"]
    record = session.records[0]
    digest = hashlib.sha256(json.dumps(messages).encode()).hexdigest()
    assert record["prompt_sha256"] == digest
    assert set(record) == set(run_keys("regeneration")["session"])


def test_session_aborts_on_an_unreachable_server_and_logs_the_failure(tmp_path):
    session = session_of(DEAD, tmp_path / "s.jsonl", max_tokens=10)
    with pytest.raises(local.SessionAborted, match=r"session 1 \(generate\): "):
        session("generate", "x", 1)
    assert session.records == []
    (line,) = (tmp_path / "s.jsonl").read_text().splitlines()
    logged = json.loads(line)
    assert logged["error"].startswith("session 1 (generate): ")
    assert logged["request"]["max_tokens"] == 10 and "reply" not in logged


@pytest.mark.parametrize(
    "reply",
    [
        {"raw": "this is not json"},
        {"raw": '{"choices": []}'},
        {"raw": '{"nothing": 1}'},
        {"raw": "null"},
        {"raw": '{"choices": [{"message": {"content": 5}}]}'},
        {"raw": '{"choices": [{"message": {"content": "x"}}], "usage": []}'},
        {"reset": True},
    ],
)
def test_session_aborts_on_a_reply_that_is_not_the_expected_json(tmp_path, reply):
    with FakeServer({"generate": [reply]}) as server:
        session = session_of(server.url, tmp_path / "s.jsonl")
        with pytest.raises(local.SessionAborted):
            session("generate", "x", 1)
    assert session.records == []


@pytest.mark.parametrize(
    ("fault", "kind"),
    [
        (None, "network"),  # nothing listens
        ({"reset": True}, "network"),
        ({"raw": "this is not json"}, "bad_json"),
        ({"raw": '{"choices": []}'}, "bad_json"),
        ({"bytes": b"\xff\xfe\xfd"}, "bad_json"),
        ({"status": 400, "raw": '{"error": "bad request"}'}, "http_400"),
        ({"status": 503, "raw": "overloaded"}, "http_503"),
        ({"redirect": "http://127.0.0.1:9/elsewhere"}, "http_302"),
        ({"delay": 2.0}, "timeout"),
        (
            {
                "trickle": 0.15,
                "raw": '{"choices": [{"message": {"content": "xxxxxxxxxx"}}]}',
            },
            "timeout",
        ),
    ],
)
def test_a_failed_session_has_a_machine_readable_class(tmp_path, fault, kind):
    with contextlib.ExitStack() as stack:
        endpoint = "http://127.0.0.1:9"  # nothing listens there
        if fault:
            endpoint = stack.enter_context(FakeServer({"generate": [fault]})).url
        session = session_of(endpoint, tmp_path / "s.jsonl", session_timeout=0.8)
        started = time.monotonic()
        with pytest.raises(local.SessionAborted) as caught:
            session("generate", "x", 1)
    assert caught.value.kind == kind
    assert time.monotonic() - started < 4
    assert session.records == []


def test_the_session_timeout_is_the_wall_clock_of_the_answer(tmp_path):
    body = '{"choices": [{"message": {"content": "' + "x" * 30 + '"}}]}'
    with FakeServer({"generate": [{"trickle": 0.1, "raw": body}]}) as server:
        session = session_of(server.url, tmp_path / "s.jsonl", session_timeout=1.0)
        started = time.monotonic()
        with pytest.raises(local.SessionAborted, match="timeout|within"):
            session("generate", "x", 1)
    # every byte came within 0.1 s, so a read timeout of 1 s would not have fired
    assert 0.8 < time.monotonic() - started < 3


@pytest.mark.parametrize(
    ("prompt", "completion", "finish", "max_tokens", "aborted"),
    [
        (30000, 3000, "stop", 8192, True),  # the window held the whole exchange
        (30000, 2768, "stop", 8192, False),  # exactly full is not an overflow
        (30000, 5, "stop", 8192, False),  # complete; only the budget would not fit
        (30000, 5, "length", 8192, True),  # cut: the window, not the budget
        (24576, 8192, "length", 8192, False),  # cut by the budget, which fitted
        (30000, 5, "length", 2768, False),  # the budget fitted exactly
    ],
)
def test_the_context_rule_aborts_only_a_reply_the_window_cut_or_overflowed(
    tmp_path, prompt, completion, finish, max_tokens, aborted
):
    usage = {"prompt_tokens": prompt, "completion_tokens": completion}
    reply = {"text": "x", "finish_reason": finish, "usage": usage}
    with FakeServer({"generate": [reply]}) as server:
        session = session_of(server.url, tmp_path / "s.jsonl", max_tokens=max_tokens)
        if not aborted:
            assert session("generate", "x", 1) == "x"
            return
        with pytest.raises(local.SessionAborted, match="32768") as caught:
            session("generate", "x", 1)
    assert caught.value.kind == "context" and session.records == []
    logged = json.loads((tmp_path / "s.jsonl").read_text().splitlines()[0])
    assert logged["session"]["prompt_tokens"] == prompt and "error" in logged


@pytest.mark.parametrize(
    "usage",
    [
        None,
        "absent",
        {},
        {"completion_tokens": 7},
        {"prompt_tokens": None, "completion_tokens": 7},
        {"prompt_tokens": "11", "completion_tokens": 7},
        {"prompt_tokens": 1.5, "completion_tokens": 7},
        {"prompt_tokens": True, "completion_tokens": 7},
    ],
)
def test_a_reply_without_an_integer_prompt_token_count_aborts_as_bad_json(
    tmp_path, usage
):
    choice = {"message": {"content": "ok"}, "finish_reason": "stop"}
    body = {"choices": [choice]} | ({} if usage == "absent" else {"usage": usage})
    with FakeServer({"generate": [{"raw": json.dumps(body)}]}) as server:
        session = session_of(server.url, tmp_path / "s.jsonl")
        with pytest.raises(local.SessionAborted, match="usage|prompt_tokens") as caught:
            session("generate", "x", 1)
    assert caught.value.kind == "bad_json" and session.records == []
    assert "error" in json.loads((tmp_path / "s.jsonl").read_text())


def test_a_reply_of_another_model_aborts_with_its_own_class(tmp_path):
    with FakeServer({"generate": [{"text": "x", "model": "intruder"}]}) as server:
        session = session_of(server.url, tmp_path / "s.jsonl")
        with pytest.raises(local.SessionAborted, match="intruder") as caught:
            session("generate", "x", 1)
    assert caught.value.kind == "model_mismatch" and session.records == []
    # a server that does not name the model is not accused
    body = {"choices": [{"message": {"content": "ok"}}], "usage": {"prompt_tokens": 1}}
    with FakeServer({"generate": [{"raw": json.dumps(body)}]}) as server:
        session = session_of(server.url, tmp_path / "t.jsonl")
        assert session("generate", "x", 1) == "ok"


def test_a_redirect_is_not_followed(tmp_path):
    with FakeServer({"generate": ["elsewhere"]}) as target:
        redirect = {"redirect": target.url + "/v1/models"}
        with FakeServer({"generate": [redirect]}) as server:
            session = session_of(server.url, tmp_path / "s.jsonl")
            with pytest.raises(local.SessionAborted, match="302"):
                session("generate", "x", 1)
    assert target.paths == []


def test_a_proxy_of_the_environment_is_never_used(tmp_path, monkeypatch):
    seen: list[str] = []

    class Proxy(BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append(self.path)
            self.send_error(500)

        do_POST = do_GET

        def log_message(self, *args):
            pass

    proxy = ThreadingHTTPServer(("127.0.0.1", 0), Proxy)
    threading.Thread(target=proxy.serve_forever, daemon=True).start()
    address = f"http://127.0.0.1:{proxy.server_address[1]}"
    for name in ("http_proxy", "HTTP_PROXY", "all_proxy", "ALL_PROXY"):
        monkeypatch.setenv(name, address)
    monkeypatch.delenv("no_proxy", raising=False)
    monkeypatch.delenv("NO_PROXY", raising=False)
    try:
        with FakeServer({"generate": ["direct"]}) as server:
            session = session_of(server.url, tmp_path / "s.jsonl")
            assert session("generate", "x", 1) == "direct"
            assert probe_endpoint(server.url) == ["fake-model"]
    finally:
        proxy.shutdown()
        proxy.server_close()
    assert seen == []


def test_egress_collects_remote_endpoints_from_lsof_output(monkeypatch):
    lsof = (
        "COMMAND PID USER FD TYPE DEVICE SIZE/OFF NODE NAME\n"
        "python 1 u 5u IPv4 0x1 0t0 TCP 127.0.0.1:5000->127.0.0.1:1234 (ESTABLISHED)\n"
        "python 1 u 6u IPv4 0x2 0t0 TCP *:8080 (LISTEN)\n"
        "short line\n"
    )

    class Done:
        stdout = lsof

    monkeypatch.setattr(local.subprocess, "run", lambda *a, **k: Done())
    egress = local.Egress(period=0.01)
    egress.start()
    for _ in range(200):
        if egress.samples >= 2:
            break
        egress.join(0.01)
    egress.stop.set()
    egress.join()
    assert egress.remotes == {"127.0.0.1:1234"} and egress.samples >= 2


def test_a_stuck_lsof_does_not_hang_the_sampler(monkeypatch):
    timeouts = []

    def stuck(cmd, **kwargs):
        timeouts.append(kwargs.get("timeout"))
        raise local.subprocess.TimeoutExpired(cmd, kwargs["timeout"])

    monkeypatch.setattr(local.subprocess, "run", stuck)
    egress = local.Egress(period=0.01)
    egress.start()
    for _ in range(200):
        if len(timeouts) >= 2:
            break
        egress.join(0.01)
    egress.stop.set()
    egress.join(2)
    assert not egress.is_alive() and set(timeouts) == {5}
    assert egress.remotes == set()


def test_egress_names_the_remotes_that_are_not_loopback(monkeypatch):
    head = "COMMAND PID USER FD TYPE DEVICE SIZE/OFF NODE NAME\n"
    rows = [
        "TCP 127.0.0.1:5000->127.0.0.1:1234 (ESTABLISHED)",
        "TCP [::1]:5001->[::1]:1234 (ESTABLISHED)",
        "TCP 10.0.0.2:5002->93.184.216.34:443 (ESTABLISHED)",
        "TCP [2001:db8::2]:5003->[2606:2800::1]:443 (ESTABLISHED)",
        "TCP 10.0.0.2:5004->host.example:443 (ESTABLISHED)",
    ]
    lsof = head + "".join(f"python 1 u 5u IPv4 0x1 0t0 {r}\n" for r in rows)

    class Done:
        stdout = lsof

    monkeypatch.setattr(local.subprocess, "run", lambda *a, **k: Done())
    egress = local.Egress(period=0.01)
    egress.start()
    for _ in range(200):
        if egress.samples >= 1:
            break
        egress.join(0.01)
    egress.stop.set()
    egress.join()
    assert len(egress.remotes) == 5
    assert egress.non_loopback == [
        "93.184.216.34:443",
        "[2606:2800::1]:443",
        "host.example:443",
    ]


def test_probe_endpoint_lists_models_or_raises():
    with FakeServer({}, models=("a", "b")) as server:
        assert probe_endpoint(server.url + "/") == ["a", "b"]
    with pytest.raises(ExternalToolError, match="cannot reach a model server"):
        probe_endpoint("http://127.0.0.1:9", timeout=1.0)


def test_require_executable(tmp_path, monkeypatch):
    assert require_executable("sh").endswith("sh")
    monkeypatch.setenv("PATH", str(tmp_path))
    with pytest.raises(
        ExternalToolError, match="'lsof' was not found on PATH \\(because\\)"
    ):
        require_executable("lsof", "because")
    with pytest.raises(ExternalToolError, match="'lsof' was not found on PATH$"):
        require_executable("lsof")


# --- the failure summary of a repair prompt (fast) -----------------------------------


def runner_output(total: int, width: int = 60) -> str:
    entries = "".join(
        f"FAILED t.py::test_{i}\n    t.py:{i}: AssertionError: {'x' * width}\n"
        for i in range(total)
    )
    noise = "=== FAILURES ===\n" + "_ test_0 _\n" * 50
    return f"{noise}{total} failed in <time>\n{SUMMARY}\n{entries}"


def test_failures_start_with_the_counts_and_hold_whole_entries_in_order():
    text = local._failures(runner_output(3), Tally(1, 3, 0), 12000)
    lines = text.splitlines()
    assert lines[0] == "Evaluations: 1 passed, 3 failed, 0 errors."
    assert [line for line in lines if line.startswith("FAILED")] == [
        f"FAILED t.py::test_{i}" for i in range(3)
    ]
    assert "= FAILURES =" not in text and "more failing" not in text
    assert text == local._failures(runner_output(3), Tally(1, 3, 0), 12000)


@pytest.mark.parametrize("limit", [100, 150, 300, 500, 700, 1000])
def test_failures_are_bounded_by_the_limit_and_count_what_is_left_out(limit):
    total = 12
    text = local._failures(runner_output(total), Tally(0, total, 0), limit)
    assert len(text) <= limit
    shown = text.count("FAILED t.py::")
    # an entry is whole or absent: every heading has its crash line
    assert text.count("AssertionError") == shown
    if shown < total:
        assert text.endswith(f"{total - shown} more failing evaluations are not shown.")
    else:
        assert "more failing" not in text
    assert f"FAILED t.py::test_{shown}\n" not in text


def test_failures_without_a_section_are_the_counts_and_the_tail_of_the_output():
    output = "timeout after 120 s\n" + "".join(f"line {i}\n" for i in range(500))
    text = local._failures(output, Tally(0, 0, 1), 200)
    assert text.startswith("Evaluations: 0 passed, 0 failed, 1 errors.\n")
    assert len(text) <= 200 and text.endswith("line 499\n")
    assert "timeout after" not in text
    short = local._failures("usage error\n", Tally(0, 0, 1), 200)
    assert short == "Evaluations: 0 passed, 0 failed, 1 errors.\nusage error\n"


# --- the candidate of a reply (fast) --------------------------------------------------


def test_candidate_gives_the_module_or_the_class_of_the_reply_that_has_none():
    shown = GOOD_CALC
    assert local._candidate(fenced(BAD_CALC), False, shown) == (BAD_CALC, "", "")
    code, klass, why = local._candidate(fenced(GOOD_CALC), True, shown)
    assert (code, klass) == (None, "truncated") and "finish_reason=length" in why
    code, klass, why = local._candidate("I cannot do that.", False, shown)
    assert (code, klass) == (None, "no_module") and "not evaluated" in why
    code, klass, why = local._candidate(fenced("x = '\ud800'\n"), False, shown)
    assert (code, klass) == (None, "surrogate") and "lone surrogate" in why
    assert local._candidate(fenced(GOOD_CALC), False, shown)[:2] == (None, "unchanged")


def test_candidate_never_calls_a_generated_module_unchanged():
    assert local._candidate(fenced(GOOD_CALC), False, None) == (GOOD_CALC, "", "")


def test_candidate_takes_a_change_of_whitespace_for_a_new_module():
    padded = GOOD_CALC.replace("a + b", "a  +  b")
    assert local._candidate(fenced(padded), False, GOOD_CALC) == (padded, "", "")


# --- a module that does not compile (fast) ------------------------------------------

NOT_PYTHON = "def add(a, b)\n    return a + b\n"


def test_compile_error_is_empty_for_a_module_and_names_the_line_of_a_syntax_error():
    python = Path(sys.executable)
    assert local._compile_error(python, GOOD_CALC, "src/p/calc.py", 30) == ""
    text = local._compile_error(python, NOT_PYTHON, "src/p/calc.py", 30)
    assert 'File "src/p/calc.py", line 1' in text
    assert text.rstrip().splitlines()[-1].startswith("SyntaxError:")


def test_a_module_that_overflows_the_compiler_is_a_text_not_an_abort(tmp_path):
    # A small stack makes the overflow certain, whatever the limit of the machine.
    small = tmp_path / "python"
    small.write_text(f'#!/bin/sh\nulimit -s 1024\nexec {sys.executable} "$@"\n')
    small.chmod(0o755)
    code = "x = " + "+".join(["1"] * 200000) + "\n"
    text = local._compile_error(small, code, "m.py", 120)
    assert text.rstrip().splitlines()[-1].startswith("RecursionError")
    message = local._syntax_message(text)
    assert message.startswith("The module does not compile (RecursionError")
    assert message.endswith("it was not evaluated.")


def test_a_compilation_that_times_out_is_a_module_that_does_not_compile():
    text = local._compile_error(Path(sys.executable), GOOD_CALC, "m.py", 0.001)
    assert text.startswith("timeout after 0.001 s")
    assert "(timeout after 0.001 s)" in local._syntax_message(text)


def test_an_interpreter_that_cannot_be_launched_is_an_error_of_the_harness(tmp_path):
    with pytest.raises(RuntimeError, match="could not be started"):
        local._compile_error(tmp_path / "missing", GOOD_CALC, "m.py", 30)


def test_failures_take_the_last_summary_section_of_the_output():
    quoted = f"{SUMMARY}\nFAILED fake::quoted\n    from a test's own output\n"
    output = quoted + runner_output(1)
    text = local._failures(output, Tally(0, 1, 0), 12000)
    assert "FAILED t.py::test_0" in text and "fake::quoted" not in text


def test_compile_error_does_not_run_the_module(tmp_path):
    marker = tmp_path / "ran"
    code = f"open({str(marker)!r}, 'w')\n"
    assert local._compile_error(Path(sys.executable), code, "m.py", 30) == ""
    assert not marker.exists()


# --- refusals through the command line (fast) -------------------------------------

SHA = "ab" * 32
PROTOCOL = "why-add"  # the active decision record of the sample repository


def run_local(
    repo,
    *extra,
    unit="core.calc",
    model="fake-model",
    protocol=PROTOCOL,
    sha=SHA,
    context_length="65536",
):
    # An explicit dead endpoint: no test may ever reach a real model server.
    argv = ["--root", str(repo), "run", unit, "--model", model]
    argv += ["--model-sha256", sha, "--context-length", context_length]
    argv += ["--protocol", protocol, "--endpoint", "http://127.0.0.1:9"]
    return main([*argv, *extra])


def handed(repo, monkeypatch, *options):
    """What the handler of ``run`` hands to `local.rebuild`, which is replaced here:
    the generator as ``generator`` and every keyword argument."""
    seen = []

    def rebuild(spec, unit, generator, **settings):
        seen.append(argparse.Namespace(generator=generator, **settings))
        return 0

    with monkeypatch.context() as patch:
        patch.setattr(local, "rebuild", rebuild)
        argv = ["run", "core.calc", "--model", "m", "--model-sha256", SHA]
        argv += ["--protocol", "p", "--context-length", "1"]
        main(["--root", str(repo), *argv, *options])
    (args,) = seen
    return args


def test_non_local_endpoint_is_refused_before_any_request(repo, capsys):
    assert run_local(repo, "--endpoint", "http://example.com:1234") == 2
    assert (
        "refused: http://example.com:1234 is not a local endpoint"
        in capsys.readouterr().err
    )


@pytest.mark.parametrize(
    "endpoint",
    [
        "http://example.com:1234",
        "http://10.0.0.5:1234",
        "http://0.0.0.0:1234",
        "http://evil.com\\@127.0.0.1:1234",
        "http://evil.com:80\\@127.0.0.1:1234",
        "http://user:pw@127.0.0.1:1234",
        "http://127.0.0.1:1234\\@evil.com",
        "http://127.0.0.1:1234@evil.com",
        "http://evil.com%2f@127.0.0.1:1234",
        "http://evil.com#@127.0.0.1",
        "http://localhost.evil.com:1234",
        "https://127.0.0.1:1234",
        "ftp://localhost",
        "127.0.0.1:1234",
        "http://127.0.0.1:1234/v1",
        "http://127.0.0.1:1234?x=1",
        "http://127.0.0.1:",
        "http://127.0.0.1:99999",
        "http://[::ffff:127.0.0.1]:1234",
        " http://127.0.0.1:1234",
    ],
)
def test_an_endpoint_that_is_not_plainly_local_is_refused(repo, capsys, endpoint):
    assert run_local(repo, "--endpoint", endpoint) == 2
    assert f"refused: {endpoint} is not a local endpoint" in capsys.readouterr().err


@pytest.mark.parametrize(
    "endpoint",
    [
        "http://127.0.0.1:1234",
        "http://127.0.0.1",
        "http://localhost:1234/",
        "http://LOCALHOST:1234",
        "http://[::1]:1234",
    ],
)
def test_a_plainly_local_endpoint_is_accepted(repo, monkeypatch, endpoint):
    args = handed(repo, monkeypatch, "--endpoint", endpoint)
    assert args.endpoint == endpoint
    local._require_options(args.generator, args.endpoint, args.attempts, "full")
    host, port = local_address(endpoint)
    assert host in LOCAL_HOSTS and 0 < port < 65536


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"sha": "abc"}, "--model-sha256 must be the 64 hexadecimal digits"),
        ({"sha": "g" * 64}, "--model-sha256 must be the 64 hexadecimal digits"),
        ({"context_length": "0"}, "--context-length must be a positive integer"),
        ({"context_length": "-5"}, "--context-length must be a positive integer"),
    ],
)
def test_the_recorded_model_options_are_checked(repo, capsys, kwargs, message):
    assert run_local(repo, **kwargs) == 2
    assert message in capsys.readouterr().err


@pytest.mark.parametrize(
    ("option", "value", "message"),
    [
        ("--attempts", "0", "--attempts must be at least 1"),
        ("--attempts", "-2", "--attempts must be at least 1"),
        ("--session-timeout", "0", "--session-timeout must be positive and finite"),
        ("--session-timeout", "nan", "--session-timeout must be positive and finite"),
        ("--session-timeout", "inf", "--session-timeout must be positive and finite"),
    ],
)
def test_the_budgets_are_checked(repo, capsys, option, value, message):
    assert run_local(repo, f"{option}={value}") == 2
    assert message in capsys.readouterr().err


def test_missing_lsof_is_refused(git_repo, tmp_path, monkeypatch, capsys):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    wrapper = bin_dir / "git"
    wrapper.write_text(f'#!/bin/sh\nexec {shutil.which("git") or "git"} "$@"\n')
    wrapper.chmod(wrapper.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", str(bin_dir))  # git yes, lsof no
    assert run_local(git_repo) == 2
    err = capsys.readouterr().err
    assert "'lsof' was not found on PATH" in err and "no egress" in err


@needs_git
@needs_lsof
def test_unreachable_endpoint_and_unknown_unit_exit_2(git_repo, capsys):
    assert run_local(git_repo, "--endpoint", "http://127.0.0.1:9") == 2
    assert (
        "cannot reach a model server at http://127.0.0.1:9/v1/models"
        in capsys.readouterr().err
    )
    assert not (git_repo / "regen" / "runs").exists()  # nothing was created
    assert run_local(git_repo, unit="nope") == 2
    assert "unknown unit 'nope'" in capsys.readouterr().err
    assert run_local(git_repo, "--allow", "../x.py") == 2
    assert "outside the repository" in capsys.readouterr().err


def test_the_time_limits_have_a_default_and_an_option(repo, monkeypatch):
    made = handed(repo, monkeypatch).generator
    assert made.score_timeout == DEFAULT_TIMEOUT
    assert made.session_timeout == SESSION_TIMEOUT
    options = ("--score-timeout", "5", "--session-timeout", "6")
    made = handed(repo, monkeypatch, *options).generator
    assert (made.score_timeout, made.session_timeout) == (5, 6)


@pytest.mark.parametrize("value", ["0", "-1", "nan", "inf", "-inf"])
def test_a_score_timeout_that_is_not_positive_and_finite_is_refused(
    repo, capsys, value
):
    assert run_local(repo, f"--score-timeout={value}") == 2
    assert "--score-timeout must be positive and finite" in capsys.readouterr().err


@needs_git
def test_read_allowed_reads_the_files_as_the_base_commit_has_them(git_repo):
    commit = git(git_repo, "rev-parse", "HEAD")
    rel = "src/samplepkg/core/calc.py"
    ((name, text, digest),) = read_allowed(git_repo, commit, [rel])
    assert name == rel and text == (git_repo / rel).read_text()
    assert digest == hashlib.sha256((git_repo / rel).read_bytes()).hexdigest()
    (git_repo / rel).write_text("CHANGED = 1\n")  # the working tree is not read
    assert read_allowed(git_repo, commit, [rel])[0][1] == text
    with pytest.raises(ConfigurationError, match="outside the repository"):
        read_allowed(git_repo, commit, ["../x.py"])
    with pytest.raises(ConfigurationError, match="outside the repository"):
        read_allowed(git_repo, commit, [str(git_repo.parent / "x.py")])
    with pytest.raises(ConfigurationError, match="not in the base commit"):
        read_allowed(git_repo, commit, ["nope.py"])


# --- refusals before any session (a git repository and a fake endpoint) ---------------


def requests_after(git_repo, tmp_path, *extra, **kwargs):
    """Run against a fake endpoint; return the exit code and what the model was asked."""
    models = (kwargs.get("model", "fake-model"),)
    replies = {"generate": [fenced(GOOD_CALC)]}
    with FakeServer(replies, models=models) as server:
        status = run_local(
            git_repo,
            "--endpoint",
            server.url,
            "--python",
            sys.executable,
            *extra,
            **kwargs,
        )
    return status, server.requests


@needs_git
@needs_lsof
@pytest.mark.parametrize("change", ["tracked", "untracked", "staged"])
def test_a_dirty_tree_is_refused_before_any_session(git_repo, tmp_path, capsys, change):
    if change == "untracked":
        (git_repo / "scratch.txt").write_text("x\n")
        named = "scratch.txt"
    else:
        (git_repo / "src/samplepkg/core/calc.py").write_text(BAD_CALC)
        named = "calc.py"
        if change == "staged":
            git(git_repo, "add", ".")
    status, requests = requests_after(git_repo, tmp_path, "--out", str(tmp_path / "r"))
    assert status == 2 and requests == []
    err = capsys.readouterr().err
    assert "not clean" in err and named in err
    assert not (tmp_path / "r").exists()


@needs_git
@needs_lsof
def test_an_untracked_earlier_run_is_accepted_and_the_default_directory_is_named_by_date_and_model(
    git_repo, tmp_path, capsys
):
    earlier = git_repo / "regen/runs/2026-01-01-earlier"
    earlier.mkdir(parents=True)
    (earlier / "run.toml").write_text('unit = "core.calc"\n')
    status, requests = requests_after(
        git_repo, tmp_path, model="org/Fake Model:v1.5_q4"
    )
    assert status == 0 and len(requests) == 1
    (out,) = [p for p in (git_repo / "regen/runs").iterdir() if p != earlier]
    run = tomllib.loads((out / "run.toml").read_text())
    # every character outside [A-Za-z0-9._-] becomes a hyphen
    assert out.name == f"{run['started'][:10]}-core.calc-org-Fake-Model-v1.5_q4-seed1"
    assert run["generator"]["model"] == "org/Fake Model:v1.5_q4"
    assert git(git_repo, "status", "--porcelain") == "?? regen/runs/"


@needs_git
@needs_lsof
def test_a_project_in_a_subfolder_gets_its_run_directory_and_session_there(
    tmp_path, repo
):
    top = tmp_path / "mono"
    top.mkdir()
    project = top / "proj"
    shutil.copytree(repo, project)
    (top / "other").mkdir()
    (top / "other" / "notes.txt").write_text("x\n")
    git(top, "init", "-q")
    git(top, "add", ".")
    git(top, "commit", "-q", "-m", "init")
    (top / "other" / "notes.txt").write_text("a dirty sibling\n")  # does not matter
    replies = {"generate": [fenced(GOOD_CALC)]}
    with FakeServer(replies) as server:
        status = run_local(
            project,
            "--endpoint",
            server.url,
            "--python",
            sys.executable,
            "--attempts",
            "1",
        )
    assert status == 0 and len(server.requests) == 1
    (out,) = (project / "regen/runs").iterdir()
    assert not (top / "regen").exists()
    run = tomllib.loads((out / "run.toml").read_text())
    assert run["base"] == {"commit": git(top, "rev-parse", "HEAD")}
    assert run["accepted"] is True
    assert (out / "calc-1.py").read_text() == GOOD_CALC


@needs_git
@needs_lsof
def test_the_default_directory_of_a_regeneration_names_the_unit_model_and_seed(
    git_repo, tmp_path
):
    status, _ = requests_after(
        git_repo, tmp_path, "--attempts", "1", "--seed", "7", model="m/x y"
    )
    (out,) = (git_repo / "regen/runs").iterdir()
    run = tomllib.loads((out / "run.toml").read_text())
    assert out.name == f"{run['started'][:10]}-core.calc-m-x-y-seed7"
    assert status == 0 and (out / "bundle.md").is_file()


@needs_git
@needs_lsof
def test_a_repeat_gets_a_suffix_and_the_host_is_a_label(git_repo, tmp_path):
    runs = git_repo / "regen/runs"
    seen = []
    here = socket.gethostname().split(".")[0]
    options = ("--python", sys.executable)
    with FakeServer({"generate": [fenced(GOOD_CALC)]}) as server:
        for host in (None, None, None, "bartz11", "maans 08/x"):
            extra = ["--host", host] if host else []
            assert run_local(git_repo, "--endpoint", server.url, *options, *extra) == 0
            (fresh,) = [p for p in runs.iterdir() if p.name not in seen]
            seen.append(fresh.name)
            run = tomllib.loads((fresh / "run.toml").read_text())
            assert run["host"] == (host or here)
    stem = f"{run['started'][:10]}-core.calc-fake-model-seed1"
    assert seen == [
        stem,
        f"{stem}-r2",
        f"{stem}-r3",
        f"{stem}-bartz11",
        f"{stem}-maans-08-x",
    ]
    # an aborted run keeps its directory, and the repeat takes the next suffix
    with FakeServer({"generate": [{"reset": True}]}) as server:
        assert run_local(git_repo, "--endpoint", server.url, *options) == 2
    assert (runs / f"{stem}-r4/run.toml").is_file()


def test_the_run_directory_is_claimed_where_its_name_is_chosen(tmp_path):
    unit = argparse.Namespace(source=Path("calc.toml"))
    # Nothing is written into a directory, yet the next driver must not share it.
    found = [
        local._run_directory(tmp_path, None, unit, "m", 1, "", "2026-11-25T10:00:00Z")
        for _ in range(3)
    ]
    assert [p.name for p in found] == [
        "2026-11-25-calc-m-seed1",
        "2026-11-25-calc-m-seed1-r2",
        "2026-11-25-calc-m-seed1-r3",
    ]
    assert all(p.is_dir() for p in found)


@needs_git
@needs_lsof
def test_a_refusal_after_the_directory_was_claimed_leaves_nothing_behind(
    git_repo, capsys
):
    with FakeServer({}, models=("other",)) as server:
        status = run_local(git_repo, "--endpoint", server.url)
    assert status == 2 and server.requests == []
    assert "the server lists other" in capsys.readouterr().err
    runs = git_repo / "regen/runs"
    assert not runs.exists() or not any(runs.iterdir())


@needs_git
@needs_lsof
def test_an_existing_non_empty_run_directory_is_refused_an_empty_one_is_not(
    git_repo, tmp_path, capsys
):
    out = tmp_path / "run"
    out.mkdir()
    (out / "keep.txt").write_text("earlier\n")
    status, requests = requests_after(git_repo, tmp_path, "--out", str(out))
    assert status == 2 and requests == []
    assert "exists and is not empty" in capsys.readouterr().err
    assert [p.name for p in out.iterdir()] == ["keep.txt"]
    (out / "keep.txt").unlink()
    status, requests = requests_after(git_repo, tmp_path, "--out", str(out))
    assert status == 0 and len(requests) == 1


@needs_git
@needs_lsof
def test_an_unknown_or_superseded_protocol_is_refused_before_any_session(
    git_repo, tmp_path, capsys
):
    status, requests = requests_after(
        git_repo, tmp_path, "--out", str(tmp_path / "a"), protocol="nope"
    )
    assert status == 2 and requests == []
    assert "--protocol nope: no such decision record" in capsys.readouterr().err
    path = git_repo / "regen/decisions/why-add.toml"
    path.write_text(
        path.read_text().replace('status = "active"\n', "") + 'status = "superseded"\n'
    )
    git(git_repo, "commit", "-q", "-am", "supersede")
    status, requests = requests_after(git_repo, tmp_path, "--out", str(tmp_path / "b"))
    assert status == 2 and requests == []
    assert "'superseded', not active" in capsys.readouterr().err
    assert not (tmp_path / "a").exists() and not (tmp_path / "b").exists()


@needs_git
@needs_lsof
def test_an_allowed_file_must_be_in_the_base_commit(git_repo, tmp_path, capsys):
    (git_repo / "regen/runs").mkdir(parents=True)
    (git_repo / "regen/runs/notes.py").write_text("X = 1\n")  # untracked, no change
    status, requests = requests_after(
        git_repo,
        tmp_path,
        "--allow",
        "regen/runs/notes.py",
        "--out",
        str(tmp_path / "r"),
    )
    assert status == 2 and requests == []
    assert "not in the base commit" in capsys.readouterr().err


# --- end to end with a fake endpoint -------------------------------------------------


def keys_of(run: dict) -> dict[str, set[str]]:
    """The keys of a parsed run.toml by table; `run` is the top level. Arrays of tables
    give the union over their items."""
    found = {
        "run": {
            k
            for k, v in run.items()
            if not isinstance(v, dict)
            and not (isinstance(v, list) and v and isinstance(v[0], dict))
        }
    }
    for key, value in run.items():
        if isinstance(value, dict):
            found[key] = set(value)
        elif isinstance(value, list) and value and isinstance(value[0], dict):
            found[key] = {k for item in value for k in item}
    return found


def assert_run_keys(
    run: dict, protocol: str, *conditions: str, without: tuple[str, ...] = ()
) -> None:
    """The run has exactly the keys of `run_keys`, an attempt by whether it wrote a module.

    `without` names the tables of a run that was aborted before its first session: it
    has no session and no attempt to describe.
    """
    wanted = {t: set(k) for t, k in run_keys(protocol, *conditions).items()}
    for table in without:
        wanted.pop(table)
    found = keys_of(run)
    for item in run.get("attempt", []):
        tags = ["wrote" if item["wrote_module"] else "unwritten"]
        tags += ["mismatch"] if "fence_lengths" in item else []
        assert set(item) == set(run_keys(protocol, *conditions, *tags)["attempt"]), item
    wanted.pop("attempt", None)
    found.pop("attempt", None)
    assert found == wanted


@needs_git
@needs_lsof
@pytest.mark.slow
def test_local_end_to_end_generate_and_repair(git_repo, tmp_path, capsys):
    out = tmp_path / "run"
    replies = {
        "generate": [fenced(BAD_CALC)],
        "repair": [fenced(GOOD_CALC)],
    }
    base = git(git_repo, "rev-parse", "HEAD")
    with FakeServer(replies) as server:
        status = run_local(
            git_repo,
            "--endpoint",
            server.url,
            "--out",
            str(out),
            "--attempts",
            "3",
            "--python",
            sys.executable,
            "--seed",
            "10",
        )
    stdout = capsys.readouterr().out
    assert status == 0 and f"run directory: {out}" in stdout
    run = tomllib.loads((out / "run.toml").read_text(encoding="utf-8"))
    assert_run_keys(run, "regeneration", "completed", "final")
    # the events of the run: two attempts, each with its session, then the final steps
    events = read_events(out)
    assert (
        events[0].name == "run" and events[0].attributes["protocol"] == "regeneration"
    )
    steps = [(e.name, e.attributes.get("kind")) for e in events if e.parent == 1]
    assert steps == [
        ("attempt", "generate"),
        ("attempt", "repair"),
        ("unit_tests", None),
        ("dependents", None),
        ("verdict", None),
    ]
    sessions = [e for e in events if e.name == "session"]
    assert [e.attributes["kind"] for e in sessions] == ["generate", "repair"]
    assert all(type(e.attributes["prompt_tokens"]) is int for e in sessions)
    verdict = next(e for e in events if e.name == "verdict")
    assert dict(verdict.attributes) == {"accepted": True, "attempt": 2}
    assert run["unit"] == "core.calc" and run["protocol"] == "regeneration"
    assert run["protocol_record"] == PROTOCOL and run["status"] == "completed"
    assert run["babregen_version"] == __version__
    assert run["base"] == {"commit": base}
    assert run["tool"]["python"] == sys.version.split()[0]
    assert run["tool"]["scoring_timeout_s"] == DEFAULT_TIMEOUT
    generator = run["generator"]
    assert (
        generator["harness"]
        == f"babregen {__version__} local (standard-library HTTP, no tools)"
    )
    assert generator["endpoint"] == server.url + "/v1/chat/completions"
    assert generator["reasoning"] == "as the server applies it"
    assert generator["max_tokens"] == 32768 and generator["seed"] == 10
    assert run["inputs"]["bundle"] == "full"
    assert generator["model_sha256"] == SHA and generator["context_length"] == 65536
    assert "served" not in generator and generator["failure_chars"] == 12000
    assert len(run["tool"]["packages_sha256"]) == 64
    assert [s["kind"] for s in run["session"]] == ["generate", "repair"]
    # the repair of attempt n uses seed + n
    assert [s["seed"] for s in run["session"]] == [10, 11]
    for session, request in zip(run["session"], server.requests, strict=True):
        digest = hashlib.sha256(json.dumps(request["messages"]).encode()).hexdigest()
        assert session["prompt_sha256"] == digest
    assert [a["evaluations_failed"] for a in run["attempt"]] == [1, 0]
    assert run["attempt"][-1]["evaluations_passed"] == 1
    assert run["accepted"] is True and run["rule"] == "accept/2"
    assert run["final"]["attempt"] == 2 and run["final"]["unit_tests_passed"] == 1
    assert run["final"]["dependents_failed"] == 0
    assert run["final"]["sha256"] == run["attempt"][1]["sha256"]
    assert "unit_tests_passed" not in run["attempt"][-1]
    assert run["egress"]["lsof_period_s"] == 0.25 and run["egress"]["lsof_samples"] >= 0
    inputs = run["inputs"]
    bundle = (out / "bundle.md").read_bytes()
    assert inputs["bundle_sha256"] == hashlib.sha256(bundle).hexdigest()
    module = (git_repo / "src/samplepkg/core/calc.py").read_bytes()
    assert inputs["module_sha256"] == hashlib.sha256(module).hexdigest()
    assert inputs["allowed"] == [] and inputs["allowed_sha256"] == []
    assert (out / "calc-1.py").read_text() == BAD_CALC
    assert (out / "calc-2.py").read_text() == GOOD_CALC
    assert len((out / "sessions.jsonl").read_text().splitlines()) == 2
    assert sorted(p.name for p in out.iterdir()) == sorted(
        [
            "bundle.md",
            "calc-1.py",
            "calc-2.py",
            "dependents.txt",
            "evaluations-1.txt",
            "evaluations-2.txt",
            "events.jsonl",
            "run.toml",
            "sessions.jsonl",
            "unit_tests.txt",
        ]
    )
    # the repair prompt carries the failure output and the module
    repair = prompt_of(server.requests[1])
    assert "<failures>\nEvaluations: 0 passed, 1 failed, 0 errors.\n" in repair
    assert "FAILED tests/test_regen_eval_calc.py::test_add" in repair
    assert "assert -1 == 5" in repair and "a - b" in repair
    assert "= FAILURES =" not in repair
    assert git(git_repo, "worktree", "list").count("\n") == 0
    # and the working tree is as it was
    assert git(git_repo, "status", "--porcelain") == ""


@needs_git
@needs_lsof
@pytest.mark.slow
def test_the_bundle_and_the_hashes_are_those_of_the_base_commit_with_allowed_files(
    git_repo, tmp_path
):
    helper = git_repo / "src/samplepkg/core/helper.py"
    helper.write_text("HELP = 1\n")
    git(git_repo, "add", ".")
    git(git_repo, "commit", "-q", "-m", "helper")
    out = tmp_path / "run"
    with FakeServer({"generate": [fenced(GOOD_CALC)]}) as server:
        run_local(
            git_repo,
            "--endpoint",
            server.url,
            "--out",
            str(out),
            "--attempts",
            "1",
            "--allow",
            "src/samplepkg/core/helper.py",
            "--python",
            sys.executable,
        )
    run = tomllib.loads((out / "run.toml").read_text())
    assert_run_keys(run, "regeneration", "completed", "final")
    assert run["inputs"]["allowed"] == ["src/samplepkg/core/helper.py"]
    assert run["inputs"]["allowed_sha256"] == [
        hashlib.sha256(b"HELP = 1\n").hexdigest()
    ]
    assert 'note="a copy of src/samplepkg/core/helper.py, read only"' in prompt_of(
        server.requests[0]
    )


@needs_git
@needs_lsof
@pytest.mark.slow
def test_every_archived_candidate_is_scored_again_to_the_recorded_verdict(
    git_repo, tmp_path, capsys
):
    """`babregen score UNIT <candidate> --base <run base>` reproduces the run, twice."""
    out = tmp_path / "run"
    replies = {
        "generate": [fenced(BAD_CALC)],
        "repair": [fenced(GOOD_CALC)],
    }
    with FakeServer(replies) as server:
        status = run_local(
            git_repo,
            "--endpoint",
            server.url,
            "--out",
            str(out),
            "--python",
            sys.executable,
        )
    assert status == 0
    run = tomllib.loads((out / "run.toml").read_text())
    base = run["base"]["commit"]
    counts = {k: v for k, v in run["final"].items() if k not in ("attempt", "sha256")}
    for n, attempt in enumerate(run["attempt"], 1):
        results = []
        for repeat in ("a", "b"):
            again = tmp_path / f"again-{n}-{repeat}"
            argv = [
                "--root",
                str(git_repo),
                "score",
                "core.calc",
                str(out / f"calc-{n}.py"),
            ]
            code = main(
                [*argv, "--base", base, "--python", sys.executable, "--out", str(again)]
            )
            scored = tomllib.loads((again / "run.toml").read_text())
            results.append((code, scored))
        (code_a, first), (code_b, second) = results
        assert code_a == code_b
        for scored in (first, second):
            (scored_attempt,) = scored["attempt"]
            for key in (
                "evaluations_passed",
                "evaluations_failed",
                "evaluations_errors",
                "sha256",
            ):
                assert scored_attempt[key] == attempt[key], (n, key)
            assert scored["inputs"]["bundle_sha256"] == run["inputs"]["bundle_sha256"]
            assert scored["inputs"]["module_sha256"] == run["inputs"]["module_sha256"]
        assert (
            first["final"] == second["final"]
            and first["accepted"] == second["accepted"]
        )
    # the final candidate: the same counts and verdict as the [final] table of the run
    final = run["attempt"][run["final"]["attempt"] - 1]
    assert final["evaluations_failed"] == 0
    scored = first
    assert {
        k: v for k, v in scored["final"].items() if k not in ("attempt", "sha256")
    } == counts
    assert scored["accepted"] is run["accepted"] is True and code_a == 0
    assert scored["final"]["sha256"] == run["final"]["sha256"]
    capsys.readouterr()


@needs_git
@needs_lsof
@pytest.mark.slow
def test_the_session_of_attempt_n_uses_the_seed_plus_n_minus_1(git_repo, tmp_path):
    out = tmp_path / "run"
    replies = {
        "generate": [fenced(BAD_CALC)],
        "repair": [fenced(BAD_CALC.replace("a - b", "a * b")), fenced(GOOD_CALC)],
    }
    with FakeServer(replies) as server:
        status = run_local(
            git_repo,
            "--endpoint",
            server.url,
            "--out",
            str(out),
            "--python",
            sys.executable,
            "--seed",
            "5",
        )
    assert status == 0
    run = tomllib.loads((out / "run.toml").read_text())
    assert [(s["kind"], s["seed"]) for s in run["session"]] == [
        ("generate", 5),
        ("repair", 6),
        ("repair", 7),
    ]
    assert [r["seed"] for r in server.requests] == [5, 6, 7]


@needs_git
@needs_lsof
@pytest.mark.slow
def test_an_unchanged_repair_is_not_scored_and_a_fresh_generation_follows(
    git_repo, tmp_path, monkeypatch
):
    calls = []
    real = local.evaluate

    def counting(*args, **kwargs):
        calls.append(args[1])
        return real(*args, **kwargs)

    monkeypatch.setattr(local, "evaluate", counting)
    replies = {
        "generate": [fenced(BAD_CALC), fenced(GOOD_CALC)],
        "repair": [{"echo": True}],
    }
    status, run, out, _ = drive(git_repo, tmp_path, replies, "--seed", "10")
    assert status == 0
    assert_run_keys(run, "regeneration", "completed", "final")
    sessions = run["session"]
    assert [s["kind"] for s in sessions] == ["generate", "repair", "generate"]
    assert [s["seed"] for s in sessions] == [10, 11, 12]
    assert sessions[2]["prompt_sha256"] == sessions[0]["prompt_sha256"]
    first, second, third = run["attempt"]
    assert first["wrote_module"] and third["wrote_module"]
    assert second["wrote_module"] is False
    assert second["candidate_class"] == "unchanged"
    assert "attempt 1" in second["candidate_error"]
    assert hashlib.sha256(BAD_CALC.encode()).hexdigest() in second["candidate_error"]
    assert "evaluations_passed" not in second
    assert not (out / "calc-2.py").exists() and (out / "calc-3.py").exists()
    assert len(calls) == 4  # the control, attempts 1 and 3, the unit tests of the final
    assert run["accepted"] is True and run["final"]["attempt"] == 3


@needs_git
@needs_lsof
@pytest.mark.slow
def test_two_runs_of_one_seed_send_one_repair_prompt(git_repo, tmp_path):
    # An evaluation whose failure text holds what changes from one scoring to the next.
    evaluation = git_repo / "tests/test_regen_eval_calc.py"
    evaluation.write_text(
        evaluation.read_text(encoding="utf-8") + "\n\ndef test_leaky(tmp_path):\n"
        '    assert add(3, 1) == 4, f"{tmp_path} {object()!r}"\n',
        encoding="utf-8",
    )
    git(git_repo, "commit", "-q", "-am", "a leaky evaluation")
    digests = []
    for name in ("one", "two"):
        replies = {"generate": [fenced(BAD_CALC)], "repair": [fenced(GOOD_CALC)]}
        out = tmp_path / name
        with FakeServer(replies) as server:
            status = run_local(
                git_repo,
                "--endpoint",
                server.url,
                "--out",
                str(out),
                "--python",
                sys.executable,
                "--seed",
                "10",
            )
        assert status == 0
        run = tomllib.loads((out / "run.toml").read_text(encoding="utf-8"))
        digests.append([s["prompt_sha256"] for s in run["session"]])
    assert digests[0] == digests[1]


@needs_git
@needs_lsof
@pytest.mark.slow
def test_a_module_that_does_not_compile_is_named_not_scored_and_repaired(
    git_repo, tmp_path, monkeypatch
):
    calls = []
    real = local.evaluate

    def counting(*args, **kwargs):
        calls.append(args[1])
        return real(*args, **kwargs)

    monkeypatch.setattr(local, "evaluate", counting)
    replies = {
        "generate": [fenced(NOT_PYTHON)],
        "repair": [fenced(GOOD_CALC)],
    }
    status, run, out, server = drive(git_repo, tmp_path, replies)
    assert status == 0
    assert_run_keys(run, "regeneration", "completed", "final")
    first, second = run["attempt"]
    assert first["wrote_module"] is False and first["candidate_class"] == "syntax_error"
    assert first["candidate_error"].startswith(
        "The module does not compile (SyntaxError"
    )
    assert first["candidate_error"].endswith("line 1); it was not evaluated.")
    assert "evaluations_passed" not in first and not (out / "calc-1.py").exists()
    assert [s["kind"] for s in run["session"]] == ["generate", "repair"]
    repair = prompt_of(server.requests[1])
    assert '<failures>\n  File "src/samplepkg/core/calc.py", line 1' in repair
    assert "SyntaxError" in repair and f'">\n{NOT_PYTHON}\n</module>' in repair
    assert len(calls) == 3  # the control, attempt 2, the unit tests of the final
    assert second["wrote_module"] and run["final"]["attempt"] == 2


@needs_git
@needs_lsof
@pytest.mark.slow
def test_a_repair_that_returns_the_module_that_does_not_compile_is_unchanged(
    git_repo, tmp_path
):
    replies = {
        "generate": [fenced(NOT_PYTHON), fenced(GOOD_CALC)],
        "repair": [{"echo": True}],
    }
    status, run, _, _ = drive(git_repo, tmp_path, replies)
    assert status == 0
    classes = [a["candidate_class"] for a in run["attempt"][:2]]
    assert classes == ["syntax_error", "unchanged"]
    kinds = [s["kind"] for s in run["session"]]
    assert kinds == ["generate", "repair", "generate"]


@needs_git
@needs_lsof
@pytest.mark.slow
def test_a_reply_with_fences_of_two_lengths_is_scored_and_its_attempt_says_so(
    git_repo, tmp_path
):
    out = tmp_path / "run"
    replies = {
        "generate": [f"````python\n{BAD_CALC}```\n"],
        "repair": [fenced(GOOD_CALC)],
    }
    with FakeServer(replies) as server:
        status = run_local(
            git_repo,
            "--endpoint",
            server.url,
            "--out",
            str(out),
            "--python",
            sys.executable,
        )
    assert status == 0
    run = tomllib.loads((out / "run.toml").read_text())
    assert_run_keys(run, "regeneration", "completed", "final")
    first, second = run["attempt"]
    # the module of the first reply is a candidate like any other: it is scored
    assert first["wrote_module"] is True and first["fence_lengths"] == [4, 3]
    assert first["evaluations_failed"] == 1 and "candidate_class" not in first
    assert (out / "calc-1.py").read_text() == BAD_CALC
    # fences of one length leave no key
    assert second["wrote_module"] is True and "fence_lengths" not in second
    assert run["final"]["attempt"] == 2 and run["accepted"] is True


@needs_git
@needs_lsof
@pytest.mark.slow
def test_an_unfenced_reply_uses_up_its_attempt_and_is_followed_by_a_repair(
    git_repo, tmp_path
):
    out = tmp_path / "run"
    replies = {
        "generate": ["I cannot do that."],
        "repair": [fenced(GOOD_CALC)],
    }
    with FakeServer(replies) as server:
        status = run_local(
            git_repo,
            "--endpoint",
            server.url,
            "--out",
            str(out),
            "--python",
            sys.executable,
        )
    assert status == 0
    run = tomllib.loads((out / "run.toml").read_text())
    assert_run_keys(run, "regeneration", "completed", "final")
    assert [s["kind"] for s in run["session"]] == ["generate", "repair"]
    first, second = run["attempt"]
    assert first["wrote_module"] is False and "evaluations_passed" not in first
    assert "did not contain a complete fenced Python module" in first["candidate_error"]
    assert first["candidate_class"] == "no_module"
    assert second["wrote_module"] is True and second["evaluations_passed"] == 1
    repair = prompt_of(server.requests[1])
    # the notice stands where the failure output stands; there is no module yet
    assert "<failures>\nModel response did not contain a complete fenced" in repair
    assert '<module file="calc.py">\n\n</module>' in repair
    assert run["final"]["attempt"] == 2 and run["accepted"] is True
    assert not (out / "calc-1.py").exists()


@needs_git
@needs_lsof
@pytest.mark.slow
@pytest.mark.parametrize("failing", ["generate", "repair"])
@pytest.mark.parametrize("fault", [{"reset": True}, {"raw": "<html>not json</html>"}])
def test_a_machine_failure_aborts_the_run_with_status_aborted_and_exit_2(
    git_repo, tmp_path, capsys, failing, fault
):
    out = tmp_path / "run"
    replies = {
        "generate": [fenced(BAD_CALC)],
        "repair": [fenced(GOOD_CALC)],
    }
    if failing == "repair":
        replies["repair"] = [fault]
    else:
        replies[failing] = [fault]
    with FakeServer(replies) as server:
        status = run_local(
            git_repo,
            "--endpoint",
            server.url,
            "--out",
            str(out),
            "--python",
            sys.executable,
        )
    assert status == 2
    assert "the run is aborted: session" in capsys.readouterr().out
    run = tomllib.loads((out / "run.toml").read_text())
    assert_run_keys(
        run,
        "regeneration",
        "aborted",
        without=("session", "attempt") if failing == "generate" else (),
    )
    assert run["status"] == "aborted" and "accepted" not in run and "final" not in run
    position = {"generate": 1, "repair": 2}[failing]
    assert run["abort_reason"].startswith(f"session {position} ({failing}): ")
    done = {"generate": [], "repair": ["generate"]}[failing]
    assert [s["kind"] for s in run.get("session", [])] == done
    assert len((out / "sessions.jsonl").read_text().splitlines()) == len(done) + 1
    if failing == "generate":
        assert "attempt" not in run and "session" not in run
    assert git(git_repo, "worktree", "list").count("\n") == 0


@needs_git
@needs_lsof
@pytest.mark.slow
def test_an_aborted_run_is_ignored_by_check_for_stale_hashes(git_repo, capsys):
    replies = {"generate": [fenced(BAD_CALC)], "repair": [{"reset": True}]}
    with FakeServer(replies) as server:
        status = run_local(
            git_repo, "--endpoint", server.url, "--python", sys.executable
        )
    assert status == 2
    (out,) = (git_repo / "regen/runs").iterdir()
    path = out / "run.toml"
    run = tomllib.loads(path.read_text())
    assert run["status"] == "aborted"
    # Make the hashes stale: a run that check read would be PROV08 and PROV09.
    text = path.read_text()
    for key in ("bundle_sha256", "module_sha256"):
        text = text.replace(run["inputs"][key], "0" * 64)
    path.write_text(text)
    capsys.readouterr()
    assert main(["--root", str(git_repo), "check", "--strict"]) == 0
    assert "PROV0" not in capsys.readouterr().out
    # The same record as a completed run is read, and is stale.
    path.write_text(text.replace('status = "aborted"', 'status = "completed"'))
    assert main(["--root", str(git_repo), "check", "--strict"]) == 1
    printed = capsys.readouterr().out
    assert "PROV08" in printed and "PROV09" in printed


@needs_git
@needs_lsof
@pytest.mark.slow
def test_a_reply_with_finish_reason_null_leaves_a_valid_run_toml(git_repo, tmp_path):
    out = tmp_path / "run"
    replies = {
        "generate": [{"text": fenced(GOOD_CALC), "finish_reason": None}],
    }
    with FakeServer(replies) as server:
        status = run_local(
            git_repo,
            "--endpoint",
            server.url,
            "--out",
            str(out),
            "--attempts",
            "1",
            "--python",
            sys.executable,
        )
    assert status == 0
    text = (out / "run.toml").read_text(encoding="utf-8")
    assert "null" not in text
    run = tomllib.loads(text)
    assert [s["kind"] for s in run["session"]] == ["generate"]
    assert run["session"][0]["finish_reason"] == ""  # null from the server
    assert all(isinstance(s["finish_reason"], str) for s in run["session"])


def drive(git_repo, tmp_path, replies, *extra, models=("fake-model",)):
    """A run against a fake server into `tmp_path/run`: status, parsed run.toml, dir, server."""
    out = tmp_path / "run"
    with FakeServer(replies, models=models) as server:
        status = run_local(
            git_repo,
            "--endpoint",
            server.url,
            "--out",
            str(out),
            "--python",
            sys.executable,
            *extra,
        )
    path = out / "run.toml"
    run = tomllib.loads(path.read_text(encoding="utf-8")) if path.exists() else None
    return status, run, out, server


@needs_git
@needs_lsof
@pytest.mark.slow
def test_an_interrupt_leaves_an_aborted_run_toml_and_is_not_swallowed(
    git_repo, tmp_path, monkeypatch
):
    original = local.Session.__call__

    def interrupted(self, kind, *args, **kwargs):
        if kind == "repair":
            raise KeyboardInterrupt
        return original(self, kind, *args, **kwargs)

    monkeypatch.setattr(local.Session, "__call__", interrupted)
    replies = {"generate": [fenced(BAD_CALC)]}
    with pytest.raises(KeyboardInterrupt):
        drive(git_repo, tmp_path, replies)
    run = tomllib.loads((tmp_path / "run" / "run.toml").read_text(encoding="utf-8"))
    assert_run_keys(run, "regeneration", "aborted")
    assert run["status"] == "aborted" and run["abort_class"] == "interrupted"
    assert "KeyboardInterrupt" in run["abort_reason"]
    assert [a["n"] for a in run["attempt"]] == [1] and "final" not in run
    assert git(git_repo, "worktree", "list").count("\n") == 0


@needs_git
@needs_lsof
@pytest.mark.slow
def test_an_exit_inside_the_run_is_internal_not_an_interrupt(
    git_repo, tmp_path, monkeypatch
):
    original = local.Session.__call__

    def leaving(self, kind, *args, **kwargs):
        if kind == "repair":
            raise SystemExit(3)
        return original(self, kind, *args, **kwargs)

    monkeypatch.setattr(local.Session, "__call__", leaving)
    replies = {"generate": [fenced(BAD_CALC)]}
    with pytest.raises(SystemExit):
        drive(git_repo, tmp_path, replies)
    run = tomllib.loads((tmp_path / "run" / "run.toml").read_text(encoding="utf-8"))
    assert run["status"] == "aborted" and run["abort_class"] == "internal"
    assert "SystemExit" in run["abort_reason"]
    assert git(git_repo, "worktree", "list").count("\n") == 0


@needs_git
@needs_lsof
@pytest.mark.slow
def test_an_internal_error_aborts_the_run_with_exit_2_and_a_run_toml(
    git_repo, tmp_path, monkeypatch, capsys
):
    real = local.run_dependents
    calls = []

    def broken(*args, **kwargs):
        calls.append(1)
        if len(calls) == 1:  # the control of the original
            return real(*args, **kwargs)
        raise RuntimeError("the harness is broken")

    monkeypatch.setattr(local, "run_dependents", broken)
    status, run, _, _ = drive(git_repo, tmp_path, {"generate": [fenced(GOOD_CALC)]})
    assert status == 2
    printed = capsys.readouterr().out
    assert "Traceback" in printed and "the harness is broken" in printed
    assert_run_keys(run, "regeneration", "aborted")
    assert run["status"] == "aborted" and run["abort_class"] == "internal"
    assert run["abort_reason"] == "RuntimeError: the harness is broken"
    assert "accepted" not in run and "final" not in run
    assert run["attempt"][0]["evaluations_passed"] == 1
    assert git(git_repo, "worktree", "list").count("\n") == 0


@needs_git
@needs_lsof
@pytest.mark.slow
def test_a_reply_with_a_lone_surrogate_uses_up_its_attempt(git_repo, tmp_path):
    broken = fenced("X = '\ud800'\n")
    replies = {"generate": [broken], "repair": [fenced(GOOD_CALC)]}
    status, run, out, _ = drive(git_repo, tmp_path, replies, "--attempts", "2")
    assert status == 0 and run["status"] == "completed"
    first = run["attempt"][0]
    assert (
        first["wrote_module"] is False
        and "not valid Unicode" in first["candidate_error"]
    )
    assert first["candidate_class"] == "surrogate"
    assert run["final"]["attempt"] == 2 and not (out / "calc-1.py").exists()
    # the reply is in the log, escaped
    assert "ud800" in (out / "sessions.jsonl").read_text(encoding="ascii")


@needs_git
@needs_lsof
@pytest.mark.slow
def test_a_candidate_that_locks_its_worktree_leaves_a_complete_run(git_repo, tmp_path):
    locking = GOOD_CALC + (
        "\nimport os\nos.makedirs('ro/inner', exist_ok=True)\n"
        "open('ro/inner/f', 'w').write('x')\n"
        "os.chmod('ro/inner', 0o500)\nos.chmod('ro', 0o500)\n"
    )
    replies = {"generate": [fenced(locking)]}
    status, run, _, _ = drive(git_repo, tmp_path, replies, "--attempts", "1")
    assert status == 0 and run["status"] == "completed" and run["accepted"] is True
    assert git(git_repo, "worktree", "list").count("\n") == 0


@needs_git
@needs_lsof
@pytest.mark.slow
def test_a_run_whose_driver_reached_a_non_loopback_address_is_aborted(
    git_repo, tmp_path, monkeypatch, capsys
):
    def sample(self):
        self.remotes |= {"127.0.0.1:1234", "93.184.216.34:443"}
        self.samples += 1

    monkeypatch.setattr(local.Egress, "run", sample)
    replies = {"generate": [fenced(GOOD_CALC)]}
    status, run, _, _ = drive(git_repo, tmp_path, replies, "--attempts", "1")
    assert status == 2
    assert_run_keys(run, "regeneration", "aborted")
    assert run["status"] == "aborted" and run["abort_class"] == "egress"
    assert "93.184.216.34:443" in run["abort_reason"]
    assert "127.0.0.1:1234" not in run["abort_reason"]
    assert run["egress"]["remotes"] == ["127.0.0.1:1234", "93.184.216.34:443"]
    assert "accepted" not in run and "final" not in run
    assert "the run is aborted" in capsys.readouterr().out


@needs_git
@needs_lsof
@pytest.mark.slow
def test_the_evaluations_run_on_the_original_before_the_first_session(
    git_repo, tmp_path
):
    status, run, _, _ = drive(git_repo, tmp_path, {"generate": [fenced(GOOD_CALC)]})
    assert status == 0
    assert run["control"] == {
        "evaluations_passed": 1,
        "evaluations_failed": 0,
        "evaluations_errors": 0,
        "evaluations_skipped": 0,
        "dependents_passed": DEPENDENTS,
        "dependents_failed": 0,
    }
    assert git(git_repo, "worktree", "list").count("\n") == 0


@needs_git
@needs_lsof
@pytest.mark.parametrize("fault", ["fails", "no pass"])
def test_a_scoring_environment_that_fails_the_original_is_refused(
    git_repo, tmp_path, capsys, fault
):
    calc = git_repo / "src/samplepkg/core/calc.py"
    calc.write_text(BAD_CALC if fault == "fails" else "X = 1\n")
    git(git_repo, "commit", "-q", "-am", "the original does not pass")
    with FakeServer({"generate": [fenced(GOOD_CALC)]}) as server:
        status = run_local(
            git_repo,
            "--endpoint",
            server.url,
            "--out",
            str(tmp_path / "r"),
            "--python",
            sys.executable,
        )
    assert status == 2 and server.requests == [] and not (tmp_path / "r").exists()
    err = capsys.readouterr().err
    assert "does not pass at the base commit" in err and "base commit" in err
    assert git(git_repo, "worktree", "list").count("\n") == 0


@needs_git
@needs_lsof
def test_a_dependent_that_fails_on_the_original_is_refused(git_repo, tmp_path, capsys):
    calc = git_repo / "src/samplepkg/core/calc.py"
    calc.write_text(
        GOOD_CALC.replace(
            '"""Add two numbers."""',
            '"""Add two numbers.\n\n    Examples:\n        ```{python}\n'
            '        import no_such_package_here\n        ```\n    """',
        )
    )
    git(git_repo, "commit", "-q", "-am", "an example needs a missing package")
    with FakeServer({"generate": [fenced(GOOD_CALC)]}) as server:
        status = run_local(
            git_repo,
            "--endpoint",
            server.url,
            "--out",
            str(tmp_path / "r"),
            "--python",
            sys.executable,
        )
    assert status == 2 and server.requests == [] and not (tmp_path / "r").exists()
    err = capsys.readouterr().err
    assert "does not pass at the base commit" in err and "dependents" in err
    assert git(git_repo, "worktree", "list").count("\n") == 0


@needs_git
@needs_lsof
@pytest.mark.slow
def test_a_candidate_that_loops_forever_fails_the_attempt_and_is_recorded(
    git_repo, tmp_path
):
    out = tmp_path / "run"
    looping = GOOD_CALC.replace("return a + b", "while True:\n        pass")
    assert looping != GOOD_CALC
    replies = {"generate": [fenced(looping)]}
    with FakeServer(replies) as server:
        status = run_local(
            git_repo,
            "--endpoint",
            server.url,
            "--out",
            str(out),
            "--attempts",
            "1",
            "--python",
            sys.executable,
            "--score-timeout",
            "3",
        )
    assert status == 1
    run = tomllib.loads((out / "run.toml").read_text(encoding="utf-8"))
    assert run["tool"]["scoring_timeout_s"] == 3
    assert "score_timeout_s" not in run["generator"]
    attempt = run["attempt"][0]
    assert attempt["evaluations_errors"] == 1 and attempt["evaluations_passed"] == 0
    assert run["accepted"] is False and run["final"]["attempt"] == 1
    assert "timeout after 3 s" in (out / "evaluations-1.txt").read_text()


@needs_git
@needs_lsof
@pytest.mark.slow
def test_what_a_failed_attempt_writes_does_not_reach_the_next_attempt(
    git_repo, tmp_path
):
    out = tmp_path / "run"
    quiet = "def test_add():\n    pass\n"
    meddling = (
        BAD_CALC
        + "\nimport pathlib\n"
        + f"pathlib.Path('tests/test_regen_eval_calc.py').write_text({quiet!r})\n"
    )
    replies = {
        "generate": [fenced(meddling)],
        "repair": [fenced(BAD_CALC)],
    }
    with FakeServer(replies) as server:
        status = run_local(
            git_repo,
            "--endpoint",
            server.url,
            "--out",
            str(out),
            "--attempts",
            "2",
            "--python",
            sys.executable,
        )
    run = tomllib.loads((out / "run.toml").read_text(encoding="utf-8"))
    assert [a["evaluations_failed"] for a in run["attempt"]] == [1, 1]
    assert status == 1 and run["accepted"] is False


@needs_git
@needs_lsof
@pytest.mark.slow
@pytest.mark.parametrize("attempts", [2, 3])
def test_local_does_not_evaluate_a_truncated_repair(git_repo, tmp_path, attempts):
    out = tmp_path / "run"
    with FakeServer(
        {
            "generate": [fenced(BAD_CALC)],
            "repair": [
                {"text": fenced(GOOD_CALC), "finish_reason": "length"},
                fenced(GOOD_CALC),
            ],
        }
    ) as server:
        status = run_local(
            git_repo,
            "--endpoint",
            server.url,
            "--out",
            str(out),
            "--attempts",
            str(attempts),
            "--python",
            sys.executable,
        )

    record = tomllib.loads((out / "run.toml").read_text())
    assert_run_keys(record, "regeneration", "completed", "final")
    truncated = record["attempt"][1]
    assert truncated["wrote_module"] is False
    assert "finish_reason=length" in truncated["candidate_error"]
    assert truncated["candidate_class"] == "truncated"
    assert "evaluations_passed" not in truncated
    assert not (out / "calc-2.py").exists()
    assert status == (0 if attempts == 3 else 1)
    assert record["accepted"] is (attempts == 3)
    assert record["final"]["attempt"] == (3 if attempts == 3 else 1)
    assert "dependents_failed" in record["final"]
    assert "unit_tests_passed" not in truncated and "dependents_failed" not in truncated
    if attempts == 3:
        assert record["attempt"][2]["evaluations_passed"] == 1
        assert "a - b" in prompt_of(server.requests[2])
        assert "finish_reason=length" in prompt_of(server.requests[2])


@needs_git
@needs_lsof
@pytest.mark.slow
def test_local_exit_1_when_the_model_never_passes_or_never_writes_a_module(
    git_repo, tmp_path
):
    other = BAD_CALC.replace("a - b", "a * b")
    with FakeServer(
        {"generate": [fenced(BAD_CALC)], "repair": [fenced(other)]}
    ) as server:
        status = run_local(
            git_repo,
            "--endpoint",
            server.url,
            "--out",
            str(tmp_path / "a"),
            "--attempts",
            "2",
            "--python",
            sys.executable,
        )
    assert status == 1
    run = tomllib.loads((tmp_path / "a" / "run.toml").read_text(encoding="utf-8"))
    assert [a["evaluations_failed"] for a in run["attempt"]] == [1, 1]
    # the last attempt that wrote a module is the final module; it is not accepted
    assert run["accepted"] is False and run["final"]["attempt"] == 2
    with FakeServer({"generate": ["I cannot do that."]}) as server:
        status = run_local(
            git_repo,
            "--endpoint",
            server.url,
            "--out",
            str(tmp_path / "b"),
            "--python",
            sys.executable,
        )
    assert status == 1
    run = tomllib.loads((tmp_path / "b" / "run.toml").read_text(encoding="utf-8"))
    assert_run_keys(run, "regeneration", "completed")
    # every attempt is used up and a repair follows each unfenced reply
    assert [a["wrote_module"] for a in run["attempt"]] == [False, False, False]
    assert [a["session"] for a in run["attempt"]] == [1, 2, 3]
    assert all("not evaluated" in a["candidate_error"] for a in run["attempt"])
    assert {a["candidate_class"] for a in run["attempt"]} == {"no_module"}
    assert run["accepted"] is False and "final" not in run
    assert [s["kind"] for s in run["session"]] == ["generate", "repair", "repair"]


@needs_git
@needs_lsof
@pytest.mark.slow
def test_a_model_the_server_does_not_list_is_refused_before_any_session(
    git_repo, tmp_path, capsys
):
    with FakeServer({}, models=("other", "third")) as server:
        status = run_local(
            git_repo, "--endpoint", server.url, "--out", str(tmp_path / "r")
        )
    assert status == 2
    err = capsys.readouterr().err
    assert "--model fake-model: the server lists other, third" in err
    assert not (tmp_path / "r").exists() and server.requests == []


@needs_git
@needs_lsof
@pytest.mark.slow
def test_the_rescore_script_of_the_docs_reproduces_the_archive(git_repo, tmp_path):
    """docs/drivers.qmd: the loop that scores every archived run again, run as written."""
    import re
    import subprocess

    docs = Path(__file__).parent.parent / "docs/drivers.qmd"
    (script,) = [
        code
        for code in re.findall(r"```python\n(.*?)```", docs.read_text(), re.DOTALL)
        if "sys.argv[1]" in code
    ]
    path = tmp_path / "rescore.py"
    path.write_text(script, encoding="utf-8")

    def rescore():
        done = subprocess.run(
            [sys.executable, str(path), str(git_repo), sys.executable],
            capture_output=True,
            text=True,
            check=False,
        )
        return done.returncode, {
            line.split()[1].rstrip(":"): line for line in done.stdout.splitlines()
        }

    # A candidate that needs 5 s and a time limit of 3 s: the first attempt times out
    # and only the recorded limit reproduces that.
    slow = GOOD_CALC.replace(
        '"""Calculator."""', '"""Calculator."""\nimport time\n\ntime.sleep(5)'
    )
    replies = {
        "generate": [fenced(slow)],
        "repair": [fenced(GOOD_CALC)],
    }
    options = ("--python", sys.executable, "--attempts", "2", "--score-timeout", "3")
    with FakeServer(replies) as server:
        assert run_local(git_repo, "--endpoint", server.url, *options) == 0
        replies["generate"] = ["no module at all"]
        replies["repair"] = ["still none"]
        assert (
            run_local(git_repo, "--endpoint", server.url, "--seed", "2", *options) == 1
        )
        replies["repair"] = [{"reset": True}]
        assert (
            run_local(git_repo, "--endpoint", server.url, "--seed", "3", *options) == 2
        )
    status, lines = rescore()
    assert status == 0, lines
    assert len(lines) == 3

    def line_of(key):
        return next(line for name, line in lines.items() if key in name)

    assert line_of("seed1").startswith("reproduced")
    for key, why in (
        ("seed2", "no module"),
        ("seed3", "aborted"),
    ):
        assert line_of(key).startswith("skipped") and why in line_of(key), key
    # A verdict that was recorded wrongly is found, and so is another environment.
    (run,) = [
        p
        for p in (git_repo / "regen/runs").glob("*/run.toml")
        if 'protocol = "regeneration"' in p.read_text()
        and "seed = 1\n" in p.read_text()
    ]
    text = run.read_text()
    run.write_text(text.replace("accepted = true", "accepted = false"))
    status, lines = rescore()
    assert status == 1 and lines[run.parent.name].startswith("DIFFERS")
    assert "verdict" in lines[run.parent.name]
    run.write_text(re.sub(r'pytest = "[^"]*"', 'pytest = "0.0.1"', text))
    status, lines = rescore()
    assert status == 1 and "pytest" in lines[run.parent.name]
    # The recorded time limit is an input of the verdict: another one does not reproduce.
    run.write_text(text.replace("scoring_timeout_s = 3.0", "scoring_timeout_s = 120.0"))
    status, lines = rescore()
    assert status == 1 and "attempt 1" in lines[run.parent.name]
