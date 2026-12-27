# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""``babregen page``: the walk of `babregen.walk`, shown on a page in the browser.

One process: the walk runs in the main thread, the server (`babregen.ui.server`) beside it.
Port and token are noted below ``~/.cache/babregen``, readable by the user only, so that an
open tab and a second ``babregen page`` find the running program. With ``--away``, which
`babregen.ui.remote` uses, it calls nobody and opens no editor on its own machine.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import secrets
import signal
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from collections.abc import Callable, Iterable, Iterator
from html import unescape
from importlib.metadata import version
from pathlib import Path
from typing import TextIO
from urllib.error import URLError
from urllib.request import urlopen

from babregen._tools import ExternalToolError
from babregen.desk import call_later, compare_in_code, open_in_code, stop_like_ctrl_c
from babregen.ui.markup import Find, finder
from babregen.ui.server import start
from babregen.walk import WAITS_SAID, Answer, answered, busy, change, check, walk

__all__ = ["Page", "detach", "run"]

_SIGNALS = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP, signal.SIGUSR1)
_STOP = "stop"
_DONE = "The study is complete"  # the status of the walk then
_KEEPS = (_DONE, "The model is made ready", "The model writes suggestions")


class Page:
    """The view of a walk on a page: it holds what the page shows and takes the answers.

    Args:
        root: The project root.
        out: Where the lines of the terminal go; standard output if None.
        machine: For a program that a person follows from another machine, the name by
            which that person calls this one.

    Attributes:
        root (Path): The project root.
        machine (str): The name of this machine for a program that is followed, else "".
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
    sides = (
        "The left side of this page has the question and your choices, the right side "
        "what to judge it by."
    )
    change = 'you press "Change this answer" under the next question'

    def __init__(
        self, root: Path, out: TextIO | None = None, machine: str = ""
    ) -> None:
        self.root = root
        self.machine = machine
        self.targets: set[str] = set()  # the places that the page shows as links
        self._found: tuple[int, Find] | None = None
        self._followers = 0
        self._opens: list[dict[str, object]] = []
        self.out = out or sys.stdout  # kept: the walk redirects stdout while it scores
        self._lock = threading.Lock()
        self._state: dict = {}
        self._lines: tuple[str, ...] = ()
        self._turn = 0
        self._given: Answer | None = None
        self._headline = ""
        self._status = ""
        self._elsewhere = 0
        self._asked: object = None  # the id of the question that was asked last
        self.stopped = False
        self._unheard: threading.Event | None = None  # ends the answer of the model
        self._main = threading.get_ident()

    def snapshot(self) -> tuple[dict, int, tuple[str, ...], int]:
        """The state, the number of the question, the conversation and the process that
        holds a busy project, as they are at one time."""
        with self._lock:
            return self._state, self._turn, self._lines, self._elsewhere

    def finder(self, turn: int) -> Find:
        """What finds the names on the page, made anew for each question."""
        found = self._found
        if found is None or found[0] != turn:
            study = str(self.snapshot()[0].get("study", ""))
            found = self._found = turn, finder(self.root, study)
        return found[1]

    def offer(self, parts: Iterable[str]) -> None:
        """Note the links of the parts that are sent: only these can be opened."""
        for part in parts:
            found = re.findall(r'data-at="([^"]*)"', part)
            self.targets.update(map(unescape, found))

    def _say(self, line: str, once: bool = False) -> None:
        """Add a line to the conversation; a headline only if it is not the last one."""
        with self._lock:
            if not once or line != self._headline:
                self._lines = (*self._lines, line)
                self._headline = line if once else ""

    def _log(self, line: str) -> None:
        """One line of the log in the terminal, with the time."""
        with contextlib.suppress(OSError):  # a closed terminal
            print(f"{time.strftime('%H:%M')}  {line}", file=self.out, flush=True)

    def _stands(self, status: str) -> None:
        """Log the status of the walk once, as long as no other one comes in between."""
        if status and status != self._status:
            self._status = status
            if status == _DONE:
                status = f"{status}. Press Finish on the page, or Ctrl-C here."
            self._log(status)

    @contextlib.contextmanager
    def heeding(self) -> Iterator[threading.Event]:
        """Wait for the model: the button Stop sets the event."""
        self._unheard = stop = threading.Event()
        try:
            yield stop
        finally:
            self._unheard = None

    def hush(self) -> None:
        """Stop the answer of the model, if one is awaited."""
        if unheard := self._unheard:
            unheard.set()

    def show(self, state: dict[str, object]) -> None:
        """Take the state and add its headline to the conversation if it is new."""
        status = str(state.get("status", ""))
        with self._lock:
            old = self._state.get("account") if status.startswith(_KEEPS) else None
            self._state = dict(state) | {"account": state.get("account") or old}
        self._stands(status)
        if (state.get("running") or {}).get("what") != "question":  # type: ignore[attr-defined]
            self._say(str(state["headline"]), once=True)

    def open(self, path: Path, line: int = 0) -> bool:
        """Open the file in VS Code, here or on the machine that follows."""
        if not self.machine:
            return open_in_code(path, line)
        return self._send({"path": str(path), "line": line})

    def compare(self, left: Path, right: Path) -> bool:
        """Show the difference of two files, here or on the machine that follows."""
        if not self.machine:
            return compare_in_code(left, right)
        return self._send({"path": str(right), "against": str(left)})

    def _send(self, what: dict[str, object]) -> bool:
        """Give the followers a file to open, and say whether there is one."""
        with self._lock:
            self._opens.append(what)
            return self._followers > 0

    @contextlib.contextmanager
    def following(self) -> Iterator[Callable[[], list[dict[str, object]]]]:
        """One follower for as long as the block runs; the value of the block returns the
        files to open since its last call."""
        with self._lock:
            self._followers += 1
            seen = len(self._opens)

        def new() -> list[dict[str, object]]:
            nonlocal seen
            with self._lock:
                made, seen = self._opens[seen:], len(self._opens)
            return made

        try:
            yield new
        finally:
            with self._lock:
                self._followers -= 1

    def ask(self, decision: dict[str, object]) -> Answer:
        """Put the question on the page and wait for its answer."""
        new = decision.get("id") != self._asked
        self._asked = decision.get("id")
        with self._lock:
            self._turn += 1
            self._given = None
            self._state = self._state | {
                "decision": decision,
                "running": None,
                "headline": decision["question"],
                "status": decision.get("status", self._state.get("status", "")),
                "place": decision["place"],
            }
        self._stands(str(decision.get("status", "")))
        total = int(decision.get("total", 1))  # type: ignore[call-overload]
        if not new:
            pass
        elif decision.get("place") in ("gate", "coding"):
            which = f"{decision.get('position', 1)} of {total}"
            self._log(f"Your judgement is needed on the page (question {which}).")
        elif len(decision["options"]) > 1:  # type: ignore[arg-type]
            self._log("A question waits on the page.")
        project = self._state.get("project", "")
        text = f"{project}: a question waits for you."
        # a followed program calls nobody: the machine of the person does
        due = None if self.machine else call_later(text, self.out)
        try:
            while (answer := self._given) is None:
                time.sleep(0.1)
        finally:
            if due:
                due.cancel()
        with self._lock:
            self._state = self._state | {"decision": None}
        if answer.choice == "change":
            self._say("You take back an earlier answer.")
        if answer.choice in ("change", "ask"):
            return answer
        labels = {o["key"]: o["label"] for o in decision["options"]}  # type: ignore[attr-defined]
        said = ", ".join(labels[k] for k in answer.picked or (answer.choice,))
        why = f" Why: {answer.reason}" if answer.reason else ""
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
                self._stands(str(made.get("status", "")))
                self._say(made["headline"], once=True)
            time.sleep(2)
        with self._lock:
            self._state, self._elsewhere = self._state | {"decision": None}, 0


def _end(place: str) -> dict[str, object]:
    """The question of the page when the walk has ended."""
    done = place == "done"
    keys = [_STOP] if done else ["go on", _STOP]
    labels = {"go on": "go on", _STOP: "Finish" if done else "stop babregen"}
    return {
        "id": "end",
        "place": place,
        "question": WAITS_SAID[done],
        "options": [{"key": k, "label": labels[k]} for k in keys],
        "finish": done,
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


def _private(path: Path) -> TextIO:
    """A new file at `path` that only the user can read, open for writing."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.unlink(missing_ok=True)
    handle = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    return os.fdopen(handle, "w", encoding="utf-8")


def _running(note: Path) -> dict[str, object] | None:
    """The note of the page program that answers now, or None."""
    try:
        noted = json.loads(note.read_text(encoding="utf-8"))
        url = f"http://127.0.0.1:{int(noted['port'])}/{noted['token']}/"
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return noted if _answers(url) else None


def detach(root: Path, machine: str = "") -> int:
    """Print where the page program of `root` answers, and start it first if none runs.

    It gets a session of its own and a log beside its note, so that it goes on when the
    ssh connection ends. The line printed is JSON: ``port``, ``token``, ``version``, ``away``.

    Args:
        root: The project root.
        machine: The name by which the person calls this machine; its host name if "".

    Returns:
        int: 0.

    Raises:
        ExternalToolError: If the program does not answer within 30 seconds.

    Examples:
        ```{python}
        from babregen.ui.page import detach

        print(detach.__name__)  # it starts a program that serves until it is stopped
        ```
    """
    root = Path(root).resolve()
    note = _note(root)
    if not (found := _running(note)):
        log = note.with_suffix(".log")
        code = (
            "import sys; from babregen.ui.page import run; "
            "sys.exit(run(sys.argv[1], sys.argv[2]))"
        )
        name = machine or socket.gethostname().split(".")[0]
        with _private(log) as file:
            child = subprocess.Popen(
                [sys.executable, "-P", "-c", code, str(root), name],
                stdin=subprocess.DEVNULL,
                stdout=file,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
        deadline = time.monotonic() + 30
        while not (found := _running(note)):
            if child.poll() is not None or time.monotonic() > deadline:
                child.kill()
                said = log.read_text(encoding="utf-8", errors="replace")[-2000:]
                raise ExternalToolError(f"babregen page did not start:\n{said}")
            time.sleep(0.2)
    print(json.dumps({k: found[k] for k in ("port", "token", "version", "away")}))
    return 0


def run(root: Path, machine: str = "") -> int:
    """Serve the page of the project at `root` and walk its study until it is stopped.

    A program that already runs for this project is not started again: its page is opened.

    Args:
        root: The project root.
        machine: The name of this machine, for a program that is followed from another
            one (`detach`). It opens no browser then.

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
    page = Page(root, machine=machine)
    restore = stop_like_ctrl_c()
    # the server threads inherit the mask, so that every signal reaches the walk
    before = signal.pthread_sigmask(signal.SIG_BLOCK, _SIGNALS)
    try:
        server = start(page, port, token)
    finally:
        signal.pthread_sigmask(signal.SIG_SETMASK, before)
    try:
        with _private(note) as file:
            made = {
                "port": server.server_address[1],
                "token": token,
                "pid": os.getpid(),
            }
            made |= {"version": version("babregen"), "away": bool(machine)}
            json.dump(made, file)
        if not machine:
            print(f"The page is at {server.url}\nPress Ctrl-C to stop.", flush=True)
            webbrowser.open(server.url)
        while True:
            place = walk(root, page)
            if place == "busy":
                page.follow()
            answer = page.ask(_end(place) | {"answered": answered(root)})
            if answer.choice == "change":
                change(root, answer.picked[0])
            elif answer.choice == _STOP:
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
