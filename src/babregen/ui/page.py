# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""``babregen page``: the walk of `babregen.walk`, shown on a page in the browser.

One process: the walk runs in the main thread, the server of the page (`babregen.ui.server`)
in threads beside it. The page asks and answers; the terminal prints the address and one
line for each step and reads nothing. Port and token are noted below ``~/.cache/babregen``,
readable by the user only, so that a tab that is open finds the program again and a second
``babregen page`` finds the running one.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import secrets
import signal
import sys
import threading
import time
import webbrowser
from pathlib import Path
from typing import TextIO
from urllib.error import URLError
from urllib.request import urlopen

from babregen.desk import call_later, open_in_code, stop_like_ctrl_c
from babregen.ui.server import start
from babregen.walk import Answer, busy, check, walk

__all__ = ["Page", "run"]

_SIGNALS = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP, signal.SIGUSR1)
_STOP = "stop"


class Page:
    """The view of a walk on a page: it holds what the page shows and takes the answers.

    Args:
        root: The project root.
        out: Where the lines of the terminal go; standard output if None.

    Attributes:
        root (Path): The project root.
        stopped (bool): Whether the person pressed "Stop babregen" while the walk ran.

    Examples:
        ```{python}
        from pathlib import Path

        from babregen.ui.page import Page

        view = Page(Path("."))
        view.show({"headline": "Model loaded."})
        print(view.snapshot()[2])
        ```
    """

    go_on = 'choose "go on"'
    stay_open = "babregen running"

    def __init__(self, root: Path, out: TextIO | None = None) -> None:
        self.root = root
        self.out = out or sys.stdout  # kept: the walk redirects stdout while it scores
        self._lock = threading.Lock()
        self._state: dict = {}
        self._lines: tuple[str, ...] = ()
        self._turn = 0
        self._given: Answer | None = None
        self._headline = ""
        self._elsewhere = 0
        self.stopped = False
        self._main = threading.get_ident()

    def snapshot(self) -> tuple[dict, int, tuple[str, ...], int]:
        """The state, the number of the question, the conversation and the process that
        holds a busy project, as they are at one time."""
        with self._lock:
            return self._state, self._turn, self._lines, self._elsewhere

    def _say(self, line: str) -> None:
        with self._lock:
            self._lines = (*self._lines, line)
        with contextlib.suppress(OSError):  # a closed terminal
            print(line, file=self.out, flush=True)

    def _tell(self, headline: str) -> None:
        """Say a headline once, as long as no other one comes in between."""
        if headline != self._headline:
            self._headline = headline
            self._say(headline)

    def show(self, state: dict[str, object]) -> None:
        """Take the state and add its headline to the conversation if it is new."""
        with self._lock:
            self._state = dict(state)
        self._tell(str(state["headline"]))

    def open(self, path: Path, line: int = 0) -> bool:
        """Open the file in VS Code, if it is there."""
        return open_in_code(path, line)

    def ask(self, decision: dict[str, object]) -> Answer:
        """Put the question on the page and wait for its answer."""
        with self._lock:
            self._turn += 1
            self._given = None
            self._state = self._state | {
                "decision": decision,
                "running": None,
                "headline": decision["question"],
                "place": decision["place"],
            }
        with contextlib.suppress(OSError):
            print("A question waits on the page.", file=self.out, flush=True)
        project = self._state.get("project", "")
        due = call_later(f"{project}: a question waits for you.", self.out)
        try:
            while (answer := self._given) is None:
                time.sleep(0.1)
        finally:
            due.cancel()
        with self._lock:
            self._state = self._state | {"decision": None}
        labels = {o["key"]: o["label"] for o in decision["options"]}  # type: ignore[attr-defined]
        said = ", ".join(labels[k] for k in answer.picked or (answer.choice,))
        why = f" Why: {answer.reason}" if answer.reason else ""
        total = int(decision.get("total", 1))  # type: ignore[call-overload]
        which = f"Question {decision['position']} of {total}. " if total > 1 else ""
        self._say(f"{which}Your answer: {said}.{why}")
        return answer

    def take(self, turn: int, ident: str, answer: Answer) -> tuple[int, str]:
        """Take an answer of the page: the status of the reply and what is wrong."""
        with self._lock:
            asked = self._state.get("decision")
            if (
                not asked
                or self._elsewhere
                or self._given
                or (turn, ident) != (self._turn, asked["id"])
            ):
                return 409, "This question is answered already."
            if problem := check(asked, answer):
                return 422, problem
            self._given = answer
            return 200, ""

    def stop(self) -> None:
        """Stop the walk in the main thread as Ctrl-C would, wherever it is."""
        self.stopped = True
        signal.pthread_kill(self._main, signal.SIGUSR1)

    def follow(self) -> None:
        """Show what the walk of another process writes, until it lets go."""
        while busy(self.root):
            with contextlib.suppress(OSError, ValueError, KeyError):
                made = json.loads(
                    (self.root / "regen/runs/state.json").read_text(encoding="utf-8")
                )
                with self._lock:
                    self._state, self._elsewhere = made, int(made["pid"])
                self._tell(made["headline"])
            time.sleep(2)
        with self._lock:
            self._state, self._elsewhere = self._state | {"decision": None}, 0


def _end(place: str) -> dict[str, object]:
    """The question of the page when the walk has ended."""
    keys = [_STOP] if place == "done" else ["go on", _STOP]
    labels = {"go on": "go on", _STOP: "stop babregen"}
    return {
        "id": "end",
        "place": place,
        "question": (
            "There is nothing left to do."
            if place == "done"
            else "babregen waits for you."
        ),
        "options": [{"key": k, "label": labels[k]} for k in keys],
    }


def _note(root: Path) -> Path:
    name = hashlib.sha256(str(root).encode()).hexdigest()[:16]
    return Path.home() / ".cache" / "babregen" / f"page-{name}.json"


def _noted(path: Path) -> tuple[int, str]:
    """Port and token of the note, or 0 and a new token."""
    try:
        noted = json.loads(path.read_text(encoding="utf-8"))
        return int(noted["port"]), str(noted["token"])
    except (OSError, ValueError, KeyError, TypeError):
        return 0, secrets.token_urlsafe(32)


def _answers(url: str) -> bool:
    try:
        with urlopen(url + "state", timeout=2) as reply:
            return reply.status == 200
    except (URLError, OSError):
        return False


def _write_note(path: Path, port: int, token: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.unlink(missing_ok=True)
    handle = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(handle, "w", encoding="utf-8") as file:
        json.dump({"port": port, "token": token, "pid": os.getpid()}, file)


def run(root: Path) -> int:
    """Serve the page of the project at `root` and walk its study until it is stopped.

    A page program that runs already for this project is not started again: its address
    is printed and opened.

    Args:
        root: The project root.

    Returns:
        int: 0 after "Stop babregen" or for a running program, 130 after Ctrl-C.

    Examples:
        ```{python}
        from babregen.ui.page import run

        print(run.__name__)  # it serves until a person stops it
        ```
    """
    root = Path(root).resolve()
    note = _note(root)
    port, token = _noted(note)
    if port and _answers(url := f"http://127.0.0.1:{port}/{token}/"):
        print(f"babregen page runs already: {url}")
        webbrowser.open(url)
        return 0
    page = Page(root)
    restore = stop_like_ctrl_c()
    # the server threads inherit the mask, so that every signal reaches the walk
    before = signal.pthread_sigmask(signal.SIG_BLOCK, _SIGNALS)
    try:
        server = start(page, port, token)
    finally:
        signal.pthread_sigmask(signal.SIG_SETMASK, before)
    try:
        _write_note(note, server.server_address[1], token)
        print(f"The page is at {server.url}\nPress Ctrl-C to stop.", flush=True)
        webbrowser.open(server.url)
        while True:
            place = walk(root, page)
            if place == "busy":
                page.follow()
            if page.ask(_end(place)).choice == _STOP:
                return 0
    except KeyboardInterrupt:
        if page.stopped:
            print("Stopped.")
            return 0
        print("\nStopped. Type babregen page to continue.")
        return 130
    finally:
        server.stop()
        restore()
