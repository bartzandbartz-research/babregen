# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""A browser for the tests of the page: it runs beside ``babregen page``, which walks in the
main thread as it does for a person, and speaks to it over HTTP."""

from __future__ import annotations

import contextlib
import json
import queue
import threading
import webbrowser
from collections.abc import Callable
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from babregen.ui import page


class Client:
    def __init__(self, url: str) -> None:
        self.url = url

    def request(
        self, path: str, body: bytes | None = None, **headers: str
    ) -> tuple[int, dict, bytes]:
        """Status, headers and body of a request; a body makes it a post of JSON."""
        given = {"Content-Type": "application/json"} if body is not None else {}
        given |= {k.replace("_", "-"): v for k, v in headers.items()}
        asked = Request(self.url + path, data=body, headers=given)
        try:
            with urlopen(asked, timeout=30) as reply:
                return reply.status, dict(reply.headers), reply.read()
        except HTTPError as refused:
            return refused.code, dict(refused.headers), refused.read()

    def post(self, path: str, data: object) -> tuple[int, dict]:
        status, _, body = self.request(path, json.dumps(data).encode())
        return status, json.loads(body)

    @contextlib.contextmanager
    def events(self):
        """The events of one stream, one after another."""
        with urlopen(self.url + "events", timeout=60) as reply:
            yield (json.loads(line[6:]) for line in reply if line.startswith(b"data: "))

    def asked(self, ident: str) -> dict:
        """The first event of a new stream in which the question `ident` is open: a
        later event of a stream holds only the parts of the page that changed."""
        while True:
            with self.events() as stream:
                first = next(stream)
                if (
                    (first["state"].get("decision") or {})
                    .get("id", "")
                    .startswith(ident)
                ):
                    return first
                next(stream)  # wait for a change, then read the whole page anew

    def answer(self, event: dict, choice: str, reason: str = "") -> tuple[int, dict]:
        return self.post(
            "answer",
            {
                "turn": event["turn"],
                "id": event["state"]["decision"]["id"],
                "choice": choice,
                "reason": reason,
                "picked": [],
            },
        )


def drive(root: Path, monkeypatch, script: Callable[[Client], None]) -> int:
    """Run ``babregen page`` on `root` and `script` against it; the program is stopped
    when the script ends. Returns the exit code of the program."""
    addresses: queue.Queue[str] = queue.Queue()
    monkeypatch.setattr(webbrowser, "open", addresses.put)
    failed: list[BaseException] = []

    def browse() -> None:
        client = Client(addresses.get(timeout=60))
        try:
            script(client)
        except BaseException as exc:  # noqa: BLE001 - raised in the test below
            failed.append(exc)
        finally:
            with contextlib.suppress(URLError, OSError):
                client.post("stop", {})

    browser = threading.Thread(target=browse, daemon=True)
    browser.start()
    try:
        code = page.run(root)
    finally:
        browser.join(timeout=60)
        if failed:
            raise failed[0]
    return code
