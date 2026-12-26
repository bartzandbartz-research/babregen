# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of the chat interface of a model server (`babregen.drivers.chat`)."""

from __future__ import annotations

import contextlib
import hashlib
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from babregen._tools import ConfigurationError, ExternalToolError
from babregen.drivers.chat import Session, SessionAborted, probe_endpoint
from babregen.studyplan import Generator

pytestmark = pytest.mark.regen


@contextlib.contextmanager
def server(
    content: str | None = "hello",
    *,
    reasoning: str = "",
    reasoning_tokens: int = 0,
    prompt_tokens: int = 11,
    finish: str = "stop",
    status: int = 200,
):
    """A server that gives one answer to every request: its URL, and what it was sent."""
    seen: list[tuple[str, dict]] = []
    message = {"role": "assistant", "content": content}
    if reasoning:
        message["reasoning_content"] = reasoning
    reply = {
        "model": "m",
        "choices": [{"message": message, "finish_reason": finish}],
        "usage": {
            "prompt_tokens": prompt_tokens,
            "completion_tokens": 7,
            "completion_tokens_details": {"reasoning_tokens": reasoning_tokens},
        },
    }

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            seen.append((self.path, json.loads(body)))
            data = json.dumps(reply).encode()
            self.send_response(status)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{httpd.server_address[1]}", seen
    finally:
        httpd.shutdown()
        httpd.server_close()


def session(url, tmp_path, **settings) -> Session:
    made = Generator(model="m", context_length=65536, **settings).filled()
    return Session(
        made,
        tmp_path / "sessions.jsonl",
        system="SYSTEM",
        endpoint=url,
        say=lambda line: None,
    )


def test_a_session_posts_one_chat_request(tmp_path):
    with server() as (url, seen):
        assert session(url, tmp_path)("generate", "USER", 3) == "hello"
    ((path, body),) = seen
    assert path == "/v1/chat/completions"
    assert body == {
        "model": "m",
        "messages": [
            {"role": "system", "content": "SYSTEM"},
            {"role": "user", "content": "USER"},
        ],
        "max_tokens": 65536,
        "temperature": 0.7,
        "top_p": 0.8,
        "top_k": 20,
        "seed": 3,
        "stream": False,
    }


def test_the_reasoning_never_reaches_the_answer(tmp_path):
    with server("answer", reasoning="```python\nDRAFT = 1\n```") as (url, _):
        assert session(url, tmp_path)("generate", "u", 1) == "answer"
    # a server that does not separate the reasoning sends it in front of the answer
    with server("<think>\n```python\nDRAFT = 1\n```\n</think>\n\nanswer") as (url, _):
        assert session(url, tmp_path)("generate", "u", 1) == "answer"
    with server("<think>\nnever ended") as (url, _):
        assert session(url, tmp_path)("generate", "u", 1) == ""
    # a reply that spent its budget on reasoning has no content
    with server(None) as (url, _):
        assert session(url, tmp_path)("generate", "u", 1) == ""


def test_the_record_and_the_log_of_a_session(tmp_path):
    with server(reasoning="why", reasoning_tokens=5) as (url, seen):
        chat = session(url, tmp_path)
        chat("repair", "u", 9)
    (record,) = chat.records
    messages = seen[0][1]["messages"]
    digest = hashlib.sha256(json.dumps(messages).encode()).hexdigest()
    assert record["prompt_sha256"] == digest
    assert (record["n"], record["kind"], record["seed"]) == (1, "repair", 9)
    assert (record["prompt_tokens"], record["completion_tokens"]) == (11, 7)
    assert (record["reasoning_tokens"], record["finish_reason"]) == (5, "stop")
    logged = json.loads((tmp_path / "sessions.jsonl").read_text())
    assert logged["reply"]["choices"][0]["message"]["reasoning_content"] == "why"
    assert logged["request"]["messages"] == messages


@pytest.mark.parametrize(
    ("answer", "kind"),
    [
        ({"status": 503}, "http_503"),
        ({"content": 5}, "bad_json"),
        ({"prompt_tokens": 70000}, "context"),
        ({"finish": "length", "prompt_tokens": 40000}, "context"),
    ],
)
def test_a_failed_session_is_logged_and_has_a_class(tmp_path, answer, kind):
    with server(**answer) as (url, _):
        chat = session(url, tmp_path)
        with pytest.raises(Exception, match=r"session 1 \(generate\)") as caught:
            chat("generate", "u", 1)
    assert caught.value.kind == kind and chat.records == []
    assert "error" in json.loads((tmp_path / "sessions.jsonl").read_text())


def test_only_a_server_on_this_machine_is_asked(tmp_path):
    with pytest.raises(ConfigurationError, match="not a local endpoint"):
        probe_endpoint("http://example.com:1234")
    with pytest.raises(Exception, match="not a local endpoint"):
        session("http://example.com:1234", tmp_path)("generate", "u", 1)
    with pytest.raises(ExternalToolError, match="cannot reach a model server"):
        probe_endpoint("http://127.0.0.1:9", timeout=1.0)


def test_the_turns_that_a_caller_gives_follow_the_user_message(tmp_path):
    with server() as (url, seen):
        session(url, tmp_path)("suggest", "USER", 2, ["REFUSED", "WHY"])
    ((_, body),) = seen
    assert [(m["role"], m["content"]) for m in body["messages"]] == [
        ("system", "SYSTEM"),
        ("user", "USER"),
        ("assistant", "REFUSED"),
        ("user", "WHY"),
    ]


@contextlib.contextmanager
def streaming(*, hang: bool = False):
    """A server that streams its reasoning, then the answer; `hang` never ends."""
    seen: list[dict] = []
    release = threading.Event()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            seen.append(
                json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            )
            self.send_response(200)
            self.end_headers()
            parts = [
                {"choices": [{"delta": {"reasoning_content": "Hm."}}]},
                {"choices": [{"delta": {"content": "Yes."}}]},
                {"choices": [{"delta": {}, "finish_reason": "stop"}]},
                {"choices": [], "usage": {"prompt_tokens": 11, "completion_tokens": 7}},
            ]
            with contextlib.suppress(OSError):
                for n, part in enumerate(parts):
                    if n and hang:
                        release.wait(30)
                    self.wfile.write(f"data: {json.dumps(part)}\n\n".encode())
                    self.wfile.flush()

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{httpd.server_address[1]}", seen
    finally:
        release.set()
        httpd.shutdown()
        httpd.server_close()


def test_a_streamed_session_says_that_it_thinks_and_can_be_stopped(tmp_path):
    thought = []
    with streaming() as (url, seen):
        made = session(url, tmp_path)
        said = made(
            "question",
            "U",
            1,
            stop=threading.Event(),
            on_thinking=lambda: thought.append(1),
            reasoning_effort="low",
        )
    assert said == "Yes." and thought == [1]
    assert seen[0]["stream"] is True and seen[0]["reasoning_effort"] == "low"
    assert made.records[0]["completion_tokens"] == 7
    stop = threading.Event()
    with streaming(hang=True) as (url, _), pytest.raises(SessionAborted) as ended:
        session(url, tmp_path)("question", "U", 2, stop=stop, on_thinking=stop.set)
    assert ended.value.kind == "stopped"
