# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The server of the page: on 127.0.0.1 only, with a token as the first part of the path.

It serves the files of the page, the state and a stream of the parts that changed (``follow``
adds the files to open), and takes an answer, a file to open, the stop of an answer of the
model and the stop. Its threads print
nothing, since the walk redirects standard output while it scores.
"""

from __future__ import annotations

import hmac
import json
import threading
import time
from collections.abc import Callable
from contextlib import AbstractContextManager, nullcontext
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
from pathlib import Path
from typing import Protocol

from babregen.ui.render import ask_html, panel_html, talk_html
from babregen.walk import Answer

__all__ = ["Server", "start"]

_FILES = {
    "": ("index.html", "text/html; charset=utf-8"),
    "app.css": ("app.css", "text/css; charset=utf-8"),
    "app.js": ("app.js", "text/javascript; charset=utf-8"),
}
_HEADERS = (
    (
        "Content-Security-Policy",
        (
            "default-src 'none'; script-src 'self'; style-src 'self'; "
            "connect-src 'self'; img-src 'self'; base-uri 'none'; form-action 'none'; "
            "frame-ancestors 'none'"
        ),
    ),
    ("Referrer-Policy", "no-referrer"),
    ("Cache-Control", "no-store"),
    ("X-Content-Type-Options", "nosniff"),
)
_BODY = 64 * 1024
# How often a stream looks for a change, and after how long it says that it is alive.
_LOOK, _ALIVE = 0.3, 15.0


class _Page(Protocol):
    """What the server needs of `babregen.ui.page.Page`, which imports the server."""

    root: Path
    machine: str

    def open(self, path: Path, line: int = 0) -> bool: ...
    def compare(self, left: Path, right: Path) -> bool: ...
    def following(self) -> AbstractContextManager[Callable[[], list[dict]]]: ...
    def snapshot(self) -> tuple[dict, int, tuple[str, ...], int]: ...
    def take(self, turn: int, ident: str, answer: Answer) -> tuple[int, str]: ...
    def stop(self) -> None: ...
    def hush(self) -> None: ...


def _static(name: str) -> bytes:
    return (files("babregen.ui") / "static" / name).read_bytes()


class Server(ThreadingHTTPServer):
    """The HTTP server of one page.

    Attributes:
        page (babregen.ui.page.Page): What it shows and where the answers go.
        token (str): The first part of every path.
        closing (bool): Set before it shuts down; the streams end then.

    Examples:
        ```{python}
        from babregen.ui.server import Server

        print(Server.__name__)  # `start` makes one and runs it
        ```
    """

    daemon_threads = True

    def __init__(self, port: int, page: _Page, token: str) -> None:
        super().__init__(("127.0.0.1", port), _Handler)
        self.page = page
        self.token = token
        self.closing = False

    @property
    def url(self) -> str:
        """The address of the page."""
        return f"http://127.0.0.1:{self.server_address[1]}/{self.token}/"

    def handle_error(self, request: object, client_address: object) -> None:
        """A tab that was closed is no error to report."""

    def stop(self) -> None:
        """End the streams, the server and its socket."""
        self.closing = True
        self.shutdown()
        self.server_close()


def start(page: _Page, port: int, token: str) -> Server:
    """A server of `page` that runs in a thread of its own.

    Args:
        page: What it shows.
        port: The port to take if it is free; 0 takes any.
        token: The first part of every path.

    Returns:
        Server: The running server; `Server.stop` ends it.

    Examples:
        ```{python}
        from pathlib import Path
        from urllib.request import urlopen

        from babregen.ui.page import Page
        from babregen.ui.server import start

        server = start(Page(Path(".")), 0, "secret")
        print(urlopen(server.url + "state").read())
        server.stop()
        ```
    """
    try:
        server = Server(port, page, token)
    except OSError:  # another program has the port now
        server = Server(0, page, token)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


class _Handler(BaseHTTPRequestHandler):
    server: Server

    def log_message(self, format: str, *args: object) -> None:
        """Nothing is logged: the address holds the token."""

    def _send(self, status: int, kind: str, body: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        for name, value in _HEADERS:
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def _reply(self, code: int, /, **said: object) -> None:
        self._send(code, "application/json", json.dumps(said).encode())

    def _name(self) -> str | None:
        """The part of the path behind the token, or None after a refusal."""
        host = self.headers.get("Host", "").rsplit(":", 1)[0]
        if host not in ("127.0.0.1", "localhost"):
            self._reply(403, problem="The host is not this machine.")
            return None
        parts = self.path.split("/", 2)
        token = self.server.token.encode()
        if len(parts) < 3 or not hmac.compare_digest(parts[1].encode(), token):
            self._reply(404, problem="There is nothing here.")
            return None
        return parts[2]

    def do_GET(self) -> None:
        name = self._name()
        if name is None:
            return
        if name == "state":
            self._reply(200, **self.server.page.snapshot()[0])
        elif name == "events":
            self._events(nullcontext(list))
        elif name == "follow":
            self._events(self.server.page.following())
        elif name in _FILES:
            file, kind = _FILES[name]
            self._send(200, kind, _static(file))
        else:
            self._reply(404, problem="There is nothing here.")

    def _events(
        self, following: AbstractContextManager[Callable[[], list[dict]]]
    ) -> None:
        """One event for every change, with the parts of the page that changed, and one
        for every file that a follower shall open."""
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        for name, value in _HEADERS:
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(b"retry: 1000\n\n")
        sent: dict[str, str] = {}
        last: object = None
        number, quiet = 0, time.monotonic()
        with following as opens:
            while not self.server.closing:
                for what in opens():
                    self.wfile.write(
                        f"event: open\ndata: {json.dumps(what)}\n\n".encode()
                    )
                    self.wfile.flush()
                state, turn, lines, elsewhere = self.server.page.snapshot()
                now = time.time()
                find = self.server.page.finder(turn)
                made = {
                    "talk": talk_html(lines, find),
                    "panel": panel_html(state, now, find),
                    "ask": ask_html(state, turn, now, elsewhere, find),
                }
                self.server.page.offer(made.values())
                changed = {k: v for k, v in made.items() if sent.get(k) != v}
                if changed or last != (state, turn, elsewhere):
                    last = (state, turn, elsewhere)
                    sent |= changed
                    number += 1
                    data = {
                        "now": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
                        "turn": turn,
                        "can_answer": not elsewhere,
                        "machine": self.server.page.machine,
                        "state": state,
                        "html": changed,
                    }
                    event = f"event: state\nid: {number}\ndata: {json.dumps(data)}\n\n"
                elif time.monotonic() - quiet > _ALIVE:
                    event = ": alive\n\n"
                else:
                    time.sleep(_LOOK)
                    continue
                self.wfile.write(event.encode())
                self.wfile.flush()
                quiet = time.monotonic()

    def do_POST(self) -> None:
        name = self._name()
        if name is None:
            return
        length = self.headers.get("Content-Length", "")
        if not length.isdigit() or int(length) > _BODY:
            left = min(int(length), 16 * _BODY) if length.isdigit() else 0
            while left > 0 and (read := self.rfile.read(min(left, _BODY))):
                left -= len(read)
            self._reply(413, problem="The request is too large.")
            return
        body = self.rfile.read(int(length))
        origin = self.headers.get("Origin")
        if origin and origin != f"http://{self.headers.get('Host')}":
            self._reply(403, problem="The request comes from another page.")
            return
        kind = self.headers.get("Content-Type", "").split(";")[0].strip()
        if kind != "application/json":
            self._reply(415, problem="The request is not JSON.")
            return
        try:
            data = json.loads(body)
            if not isinstance(data, dict):
                raise TypeError(data)
            act = {
                "answer": self._answer,
                "open": self._open,
                "stop": self._stop,
                "hush": self._hush,
            }[name]
            act(data)
        except (KeyError, TypeError, ValueError, IndexError, StopIteration):
            self._reply(400, problem="The request cannot be read.")

    def _answer(self, data: dict) -> None:
        picked = tuple(str(k) for k in data.get("picked", []))
        answer = Answer(str(data["choice"]), str(data.get("reason", "")), picked)
        status, problem = self.server.page.take(data["turn"], data["id"], answer)
        self._reply(status, **({"problem": problem} if problem else {}))

    def _hush(self, data: dict) -> None:
        self._reply(200)
        self.server.page.hush()

    def _open(self, data: dict) -> None:
        """Open a place that the page shows as a link; never one of the request alone."""
        page = self.server.page
        root = page.root
        if data.get("compare"):
            decision = page.snapshot()[0].get("decision") or {}
            piece = next(p for p in decision.get("whole", []) if p.get("against"))
            opened = page.compare(root / piece["against"], root / piece["path"])
            path = piece["path"]
        else:
            if data["at"] not in page.targets:
                raise ValueError(data["at"])
            path, _, line = str(data["at"]).partition(":")
            opened = page.open(root / path, int(line or 0))
        self._reply(200, opened=opened, path=path)

    def _stop(self, data: dict) -> None:
        self._reply(200)
        self.server.page.stop()
