# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The chat interface of the model server: the HTTP exchange and one chat request.

Requests go to the server of LM Studio on this machine with the standard library's
``http.client``, which asks no proxy and follows no redirect, and the whole answer of a
request must arrive within its time limit of wall clock. The endpoint must be exactly
``http://localhost``, ``http://127.0.0.1`` or ``http://[::1]`` with an optional port.

A request to ``/v1/chat/completions`` holds the model, a system and a user message, the
output budget, the sampling values and the seed. The server renders the prompt with the
chat template of the model file and decides how the model reasons; the tool sets neither.
The answer of a session is the content of the message of the reply. The reasoning text of
the model is no part of it: it stays in ``sessions.jsonl``, which holds every request and
reply, and the record of the session counts its tokens.
"""

from __future__ import annotations

import contextlib
import hashlib
import http.client
import json
import re
import socket
import threading
import time
from collections.abc import Callable, Sequence
from pathlib import Path

from babregen._tools import ENDPOINT, ConfigurationError, ExternalToolError
from babregen.events import event
from babregen.studyplan import Generator

__all__ = [
    "FAULTS",
    "LOCAL_HOSTS",
    "Session",
    "SessionAborted",
    "exchange",
    "local_address",
    "probe_endpoint",
]

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
"""The host names that a model server may have: this machine alone."""


class SessionAborted(Exception):
    """A session failed in a way that ends the run: the network, a timeout or a bad reply.

    Attributes:
        kind (str): The machine-readable class of the failure, ``abort_class`` in
            ``run.toml``.

    Examples:
        ```{python}
        from babregen.drivers.chat import SessionAborted

        print(SessionAborted("no answer", "timeout").kind)
        ```
    """

    def __init__(self, reason: str, kind: str) -> None:
        super().__init__(reason)
        self.kind = kind


FAULTS = (
    SessionAborted,
    ValueError,
    KeyError,
    IndexError,
    TypeError,
    AttributeError,
)
"""What a failed exchange or an unexpected reply raises: `SessionAborted` at the
source, and the errors that parsing a reply of the wrong shape throws."""


_ENDPOINT = re.compile(
    r"http://(?P<host>[A-Za-z0-9.-]+|\[[0-9A-Fa-f:]+\])(?::(?P<port>[0-9]{1,5}))?/?"
)

# A server that does not separate the reasoning sends it in front of the answer. It must
# not reach the answer: a draft in a code fence would be read as the module.
_THINK = re.compile(r"\A\s*<think>.*?(?:</think>\s*|\Z)", re.DOTALL)


def local_address(endpoint: str) -> tuple[str, int]:
    """The host and the port of `endpoint`, the one place that reads them.

    The whole text must be ``http://<host>[:<port>][/]`` with ``localhost``,
    ``127.0.0.1`` or ``[::1]`` as the host: no user information, no path, no query, and
    nothing that another parser could read as another host (``evil.com\\@127.0.0.1``).

    Raises:
        ConfigurationError: If `endpoint` is anything else.

    Examples:
        ```{python}
        from babregen.drivers.chat import local_address

        print(local_address("http://localhost:1234"))
        ```
    """
    found = _ENDPOINT.fullmatch(endpoint)
    host = found["host"].lower().strip("[]") if found else ""
    port = int(found["port"] or 80) if found else 0
    if host not in LOCAL_HOSTS or not 0 < port < 65536:
        raise ConfigurationError(
            f"refused: {endpoint} is not a local endpoint; it must be "
            "http://localhost:PORT, http://127.0.0.1:PORT or http://[::1]:PORT"
        )
    return host, port


def exchange(
    endpoint: str,
    path: str,
    timeout: float,
    body: bytes | None = None,
    *,
    stop: threading.Event | None = None,
    on_line: Callable[[bytes], None] | None = None,
) -> bytes:
    """One request to the server: GET, or POST of `body`; the body of a 200 answer.

    `timeout` bounds the whole exchange, as wall clock: a server that sends one byte
    now and then does not extend it. The standard library connects to exactly the
    address of `endpoint`: no proxy of the environment is asked and no redirect is
    followed (a 3xx answer is an error).

    With `on_line` a 200 answer is read line by line as it arrives and nothing is returned.
    Setting `stop` closes the connection, which ends the work of the server.

    Raises:
        SessionAborted: Of kind ``stopped`` if `stop` was set, ``timeout`` if the answer is not complete within
            `timeout` seconds, ``network`` on a network error or an answer that is not
            HTTP, ``http_<code>`` if the status is not 200.

    Examples:
        ```{python}
        from babregen.drivers.chat import SessionAborted, exchange

        try:
            exchange("http://127.0.0.1:9", "/v1/models", 1.0)
        except SessionAborted as exc:
            print(exc.kind)
        ```
    """
    host, port = local_address(endpoint)
    connection = http.client.HTTPConnection(host, port, timeout=timeout)
    stop = stop or threading.Event()
    expired, done = threading.Event(), threading.Event()
    started = time.monotonic()
    try:
        connection.connect()
        # The response takes the socket from the connection, so keep it here.
        sock = connection.sock
        assert sock is not None

        def cut() -> None:
            deadline = started + timeout
            while not done.wait(0.1):
                if stop.is_set() or time.monotonic() > deadline:
                    if not stop.is_set():
                        expired.set()
                    with contextlib.suppress(OSError):  # wakes the read that waits
                        sock.shutdown(socket.SHUT_RDWR)
                    return

        threading.Thread(target=cut, daemon=True).start()
        headers = {} if body is None else {"Content-Type": "application/json"}
        connection.request("GET" if body is None else "POST", path, body, headers)
        response = connection.getresponse()
        if on_line and response.status == 200:
            for line in response:
                on_line(line)
            data = b""
        else:
            data = response.read()
    except (OSError, http.client.HTTPException) as exc:
        if stop.is_set():
            raise SessionAborted("stopped", "stopped") from exc
        if expired.is_set() or isinstance(exc, TimeoutError):
            raise SessionAborted(
                f"no complete answer within {timeout:g} s", "timeout"
            ) from exc
        raise SessionAborted(f"{type(exc).__name__}: {exc}", "network") from exc
    finally:
        done.set()
        connection.close()
    if stop.is_set():  # a closed stream can end without an error
        raise SessionAborted("stopped", "stopped")
    if expired.is_set():
        raise SessionAborted(f"no complete answer within {timeout:g} s", "timeout")
    if response.status != 200:
        raise SessionAborted(
            f"HTTP {response.status}: {data[:200].decode('utf-8', 'replace')!r}",
            f"http_{response.status}",
        )
    return data


def _streamed(
    endpoint: str,
    timeout: float,
    payload: bytes,
    stop: threading.Event,
    on_thinking: Callable[[], None],
) -> dict:
    """One streamed chat request, put together into the reply of a request that is not."""
    content: list[str] = []
    reply: dict = {"choices": [{"message": {}, "finish_reason": None}]}
    thought = False

    def take(line: bytes) -> None:
        nonlocal thought
        if not line.startswith(b"data: ") or line.strip() == b"data: [DONE]":
            return
        part = json.loads(line[6:])
        if "error" in part:
            raise SessionAborted(f"the server says: {part['error']}", "bad_json")
        reply.update({k: part[k] for k in ("model", "usage") if part.get(k)})
        for choice in part.get("choices") or []:
            delta = choice.get("delta") or {}
            if not thought and (
                delta.get("reasoning_content") or delta.get("reasoning")
            ):
                thought = True
                on_thinking()
            content.append(delta.get("content") or "")
            if choice.get("finish_reason"):
                reply["choices"][0]["finish_reason"] = choice["finish_reason"]

    exchange(
        endpoint, "/v1/chat/completions", timeout, payload, stop=stop, on_line=take
    )
    if not reply["choices"][0]["finish_reason"]:
        raise SessionAborted("the answer broke off", "network")
    reply["choices"][0]["message"] = {"content": "".join(content)}
    return reply


class Session:
    """One fresh request to the local server; nothing is kept between sessions.

    Calling a session sends one ``/v1/chat/completions`` request, says a progress line,
    appends the request and the reply to the log and returns the answer. A failed session
    is logged and aborts the run (the driver writes ``status = "aborted"`` and exits 2):
    there is no text to continue with. Its class (``network``, ``timeout``,
    ``http_<code>``, ``bad_json``, ``context``, ``model_mismatch``) becomes
    ``abort_class``.

    Attributes:
        generator (Generator): The model and its settings, every value filled in.
        log (Path): The ``sessions.jsonl`` file.
        records (list[dict[str, object]]): One record per completed call, for
            ``run.toml``.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen.drivers.chat import Session
        from babregen.studyplan import Generator

        with TemporaryDirectory() as tmp:
            session = Session(
                Generator(model="m", context_length=65536).filled(),
                Path(tmp) / "sessions.jsonl",
                system="You write Python.",
            )
            print(session.records)
        ```
    """

    def __init__(
        self,
        generator: Generator,
        log: Path,
        *,
        system: str,
        endpoint: str = ENDPOINT,
        say: Callable[[str], None] = print,
    ) -> None:
        """Remember the generator, the log file and the system message.

        Args:
            generator: The model and its settings, as `Generator.filled` gives them.
            log: The ``sessions.jsonl`` file to append to.
            system: The system message of every session.
            endpoint: Base URL of the server.
            say: What takes the progress line of a session.
        """
        self.generator = generator
        self.log = log
        self.system = system
        self.endpoint = endpoint
        self.say = say
        self.records: list[dict[str, object]] = []

    def _append(self, entry: dict[str, object]) -> None:
        with self.log.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry))
            fh.write("\n")

    def warm(self, user: str, stop: threading.Event) -> None:
        """Ask for one token, so that the server holds the prompt before a question of a
        person. Nothing is logged, and a failure is of no account."""
        made = self.generator
        body = {
            "model": made.model,
            "messages": [
                {"role": "system", "content": self.system},
                {"role": "user", "content": user},
            ],
            "max_tokens": 1,
        }
        with contextlib.suppress(SessionAborted):
            exchange(
                self.endpoint,
                "/v1/chat/completions",
                made.session_timeout,
                json.dumps(body).encode(),
                stop=stop,
            )

    def __call__(
        self,
        kind: str,
        user: str,
        seed: int,
        follow: Sequence[str] = (),
        *,
        stop: threading.Event | None = None,
        on_thinking: Callable[[], None] = lambda: None,
        **settings: object,
    ) -> str:
        """Send one fresh request.

        Args:
            kind: ``"generate"`` or ``"repair"``.
            user: The user message of this session.
            seed: Sampling seed.
            follow: The turns after the user message, the model's and the user's in
                turn: a refused reply and why it was refused.
            stop: If given, the reply is streamed, and setting it ends the request.
            on_thinking: Called at the first piece of reasoning of a streamed reply.
            settings: More fields of the request.

        Returns:
            str: The answer: the content of the reply, without the reasoning.

        Raises:
            SessionAborted: On a network error, a timeout (of the whole answer, as wall
                clock), a status other than 200, a reply that is not the expected JSON,
                a reply whose ``usage.prompt_tokens`` is not an integer, a reply that
                does not fit the context length (``prompt_tokens`` plus
                ``completion_tokens`` exceed it, or ``finish_reason`` is ``length`` and
                ``prompt_tokens`` plus the output budget exceed it) and a reply of
                another model. The failure is in ``sessions.jsonl``.
        """
        made = self.generator
        messages = [
            {"role": "system", "content": self.system},
            {"role": "user", "content": user},
            *(
                {"role": "user" if n % 2 else "assistant", "content": turn}
                for n, turn in enumerate(follow)
            ),
        ]
        body = {
            "model": made.model,
            "messages": messages,
            "max_tokens": made.max_tokens,
            "temperature": made.temperature,
            "top_p": made.top_p,
            "top_k": made.top_k,
            "seed": seed,
            "stream": stop is not None,
            **({"stream_options": {"include_usage": True}} if stop else {}),
            **settings,
        }
        payload = json.dumps(body).encode()
        started = time.monotonic()
        record: dict[str, object] = {
            "n": len(self.records) + 1,
            "kind": kind,
            "seed": seed,
            "prompt_sha256": hashlib.sha256(
                json.dumps(messages).encode("utf-8")
            ).hexdigest(),
        }
        try:
            where = self.endpoint, made.session_timeout, payload
            reply = (
                _streamed(*where, stop, on_thinking)
                if stop
                else json.loads(exchange(where[0], "/v1/chat/completions", *where[1:]))
            )
            choice = reply["choices"][0]
            # a reply that spent its budget on reasoning has no content
            text = choice["message"]["content"] or ""
            if not isinstance(text, str):
                raise TypeError(f"the reply holds {type(text).__name__}, not text")
            usage = reply.get("usage") or {}
            prompt_tokens = usage.get("prompt_tokens")
            if type(prompt_tokens) is not int:
                raise SessionAborted(
                    "the reply reports no integer usage.prompt_tokens, so the "
                    "context cannot be audited",
                    "bad_json",
                )
            completion_tokens = int(usage.get("completion_tokens") or 0)
            details = usage.get("completion_tokens_details") or {}
            # a server may send null; run.toml has no null
            finish = str(choice.get("finish_reason") or "")
            record |= {
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
                "reasoning_tokens": int(details.get("reasoning_tokens") or 0),
                "finish_reason": finish,
            }
            answered = reply.get("model")
            if answered is not None and answered != made.model:
                raise SessionAborted(
                    f"the reply is from model {answered!r}, not {made.model!r}",
                    "model_mismatch",
                )
            window = made.context_length
            if prompt_tokens + completion_tokens > window or (
                finish == "length" and prompt_tokens + made.max_tokens > window
            ):
                raise SessionAborted(
                    f"{prompt_tokens} prompt tokens and {completion_tokens} generated "
                    f"(budget {made.max_tokens}) do not fit the context length "
                    f"{window}; the server's window is smaller than the one recorded",
                    "context",
                )
        except FAULTS as exc:
            if isinstance(exc, SessionAborted):
                abort_class, detail = exc.kind, str(exc)
            else:
                abort_class, detail = "bad_json", f"{type(exc).__name__}: {exc}"
            reason = f"session {record['n']} ({kind}): {detail}"
            self._append({"session": record, "request": body, "error": reason})
            event(
                "session",
                time.monotonic() - started,
                **record,
                abort_class=abort_class,
            )
            self.say(f"session {record['n']} {kind}: aborted, {reason}")
            raise SessionAborted(reason, abort_class) from exc
        record["seconds"] = round(time.monotonic() - started, 1)
        self.records.append(record)
        self._append({"session": record, "request": body, "reply": reply})
        shown = {key: value for key, value in record.items() if key != "seconds"}
        event("session", time.monotonic() - started, **shown)
        self.say(
            f"session {record['n']} {kind}: {record['prompt_tokens']} in, "
            f"{record['completion_tokens']} out ({record['reasoning_tokens']} of them "
            f"reasoning), {record['seconds']} s, {record['finish_reason']}"
        )
        return _THINK.sub("", text)


def probe_endpoint(url: str, timeout: float = 5.0) -> list[str]:
    """Ask an OpenAI-compatible server which models it serves (``GET /v1/models``).

    Args:
        url: Base URL of the server, for example ``"http://127.0.0.1:1234"``.
        timeout: Seconds to wait. Defaults to 5.0.

    Returns:
        list[str]: The model identifiers the server lists.

    Raises:
        ExternalToolError: If the server cannot be reached or does not answer with the
            expected JSON.
        ConfigurationError: If `url` is not plainly local.

    Examples:
        ```{python}
        from babregen._tools import ExternalToolError
        from babregen.drivers.chat import probe_endpoint

        try:
            probe_endpoint("http://127.0.0.1:9", timeout=1.0)
        except ExternalToolError as exc:
            print("unreachable:", "127.0.0.1:9" in str(exc))
        ```
    """
    target = url.rstrip("/") + "/v1/models"
    local_address(url)  # a refused address is no unreachable server
    try:
        payload = json.loads(exchange(url, "/v1/models", timeout))
        return [str(item["id"]) for item in payload["data"]]
    except FAULTS as exc:
        raise ExternalToolError(
            f"cannot reach a model server at {target}: {exc}. "
            "Start LM Studio's local server (or pass --endpoint)."
        ) from exc
