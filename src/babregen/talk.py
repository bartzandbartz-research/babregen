# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The terminal conversation: the view of a walk (`babregen.walk`) with print and input.

It shows one sentence for what happens, redraws one line while something runs, and asks
numbered choices and nothing else. End of input or Ctrl-C at a question leaves it open.
"""

from __future__ import annotations

import contextlib
import shutil
import sys
import textwrap
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import TextIO

from babregen.desk import call_later, open_in_code
from babregen.walk import (
    COMPARE_LINE,
    OPEN_LINE,
    READ_SAID,
    SHOW_WHOLE,
    TRUST_SAID,
    Answer,
    advice_said,
    check,
    ids_said,
    progress_said,
    second_said,
    thinks_said,
)

__all__ = ["Terminal"]

_WIDTH = 88


def _wrapped(text: str, indent: str = "") -> str:
    """`text` filled to the width of a terminal, its line breaks and indents kept."""
    filled = []
    for line in text.split("\n"):
        own = indent + line[: len(line) - len(line.lstrip())]
        filled.append(
            textwrap.fill(
                line.lstrip(),
                _WIDTH,
                initial_indent=own,
                subsequent_indent=own + ("   " if own else ""),
                break_on_hyphens=False,  # an id and a path stay whole
            )
        )
    return "\n".join(filled)


def _short(said: str, lines: int) -> str:
    """`said` as one paragraph of at most `lines` lines."""
    return textwrap.fill(said, _WIDTH, max_lines=lines, placeholder=" …")


def _whole(decision: dict[str, object]) -> list[dict]:
    """The pieces of evidence of which the screen shows a part."""
    return [
        piece
        for piece in decision.get("evidence", [])  # type: ignore[attr-defined]
        if piece.get("more")
        or (piece.get("unfold") and piece.get("short") != piece["text"])
    ]


class Terminal:
    """The view of a walk in a terminal.

    Args:
        read: What reads one line after a prompt.
        out: Where the lines go; standard output if None.
        interactive: Whether a person can answer; whether standard input is a terminal
            if None.

    Examples:
        ```{python}
        from babregen.talk import Terminal

        view = Terminal(read=lambda prompt: "1", interactive=True)
        options = [{"key": "1", "label": "go on", "hint": ""}]
        print(view.ask({"question": "Ready?", "options": options}).choice)
        ```
    """

    go_on = "type babregen again"
    stay_open = "this terminal open"
    sides = "Each question shows the code and the records above your choices."
    change = 'you type c at the next question, or delete the block with id "{id}" in that file'

    def __init__(
        self,
        read: Callable[[str], str] = input,
        out: TextIO | None = None,
        interactive: bool | None = None,
    ) -> None:
        self.read = read
        self.out = out or sys.stdout  # kept: the walk redirects stdout while it scores
        self.interactive = sys.stdin.isatty() if interactive is None else interactive
        self.project = ""
        self.headline = ""
        self.running: dict | None = None
        self.drawn = 0
        self.lock = threading.Lock()
        self.heard = ("", 0)  # the question on the screen and what was asked about it
        self.trusted = False  # whether the lines about trust were printed
        self.ticker: threading.Thread | None = None

    def _print(self, text: str = "") -> None:
        # a closed terminal must not turn a stop into a crash
        with self.lock, contextlib.suppress(OSError):
            if self.drawn:  # the running line goes before anything else is printed
                self.out.write("\r" + " " * self.drawn + "\r")
                self.drawn = 0
            self.out.write(text + "\n")
            self.out.flush()

    def _draw(self) -> None:
        with self.lock:
            if self.running is None:
                return
            line = "  " + progress_said(self.running, time.time())
            self.out.write("\r" + line.ljust(self.drawn))
            self.out.flush()
            self.drawn = len(line)

    def _tick(self) -> None:
        while self.running is not None:
            self._draw()
            time.sleep(1)

    def show(self, state: dict[str, object]) -> None:
        """Print the headline if it is new, and keep the running line current."""
        headline = str(state["headline"])
        self.project = str(state.get("project") or self.project)
        running = state.get("running")
        if running is None:
            self.running = None
        if headline != self.headline:
            self.headline = headline
            self._print(_wrapped(headline))
            if account := state.get("account"):
                self._account(str(account["text"]))  # type: ignore[index]
        if running is not None and self.out.isatty():
            self.running = dict(running)  # type: ignore[call-overload]
            if self.ticker is None or not self.ticker.is_alive():
                self.ticker = threading.Thread(target=self._tick, daemon=True)
                self.ticker.start()

    def _account(self, text: str) -> None:
        """Print the account without the marks of its headings and lists."""
        for line in text.rstrip("\n").split("\n"):
            if line.startswith("- "):
                line = "  " + line[2:]
            self._print(_wrapped(line.lstrip("# ") if line[:1] == "#" else line))

    @contextlib.contextmanager
    def heeding(self) -> Iterator[threading.Event]:
        """Wait for the model: Ctrl-C ends the answer and not babregen."""
        stop = threading.Event()
        self._print("Ctrl-C stops the answer.")
        try:
            yield stop
        except KeyboardInterrupt:
            stop.set()
            self._print("Stopped.")
        finally:
            self.running = None

    def _answered(self, window: dict) -> None:
        """Print the last answer of the model."""
        last = window["said"][-1]
        self._print()
        self._print(f"You asked: {last['question']}")
        if last["problem"]:
            self._print(f"No answer: {last['problem']}.")
        else:
            self._print(_wrapped(last["answer"]))
            self._print(READ_SAID)

    def open(self, path: Path, line: int = 0) -> bool:
        """Open the file in VS Code, if it is there."""
        return open_in_code(path, line)

    def ask(self, decision: dict[str, object]) -> Answer | None:
        """Print the question with its evidence and read the numbered answer."""
        self.running = None
        options: list[dict] = decision["options"]  # type: ignore[assignment]
        window: dict = decision.get("window") or {}  # type: ignore[assignment]
        heard = (str(decision.get("id")), len(window.get("said", [])))
        before, self.heard = self.heard, heard
        if heard[0] == before[0] and heard[1] > before[1]:  # only the news
            self._answered(window)
            self._print("Type a number for your verdict, or ? and a question.")
            return self._wait(decision, options)
        total = int(decision.get("total", 1))  # type: ignore[call-overload]
        number = f"Question {decision['position']} of {total}. " if total > 1 else ""
        self._print()
        if status := decision.get("status"):
            self._print(f"-- {status} --")
        self._print(_wrapped(number + str(decision["question"])))
        coding = bool(decision.get("steps"))
        if "advice" in decision and not coding:
            self._print()
            self._print(_short(advice_said(decision["advice"]), 5))  # type: ignore[arg-type]
        if (second := decision.get("second")) and not coding:
            said = second_said(second, decision.get("differ"))  # type: ignore[arg-type]
            self._print(_short(said, 6))
        width = shutil.get_terminal_size().columns - 4
        if decision.get("evidence"):
            self._print()
        if (said := ids_said(decision)) and not decision.get("steps"):
            self._print(_wrapped(said))
        for piece in decision.get("evidence", []):  # type: ignore[attr-defined]
            if piece.get("more"):
                continue
            if piece.get("kind") == "facts":
                self._print(_wrapped(piece["short"]))
                continue
            where = f" ({piece['file']})" if piece.get("file") else ""
            self._print(f"{piece['title']}{where}:")
            for line in str(piece.get("short", piece["text"])).split("\n"):
                if most := piece.get("wrap"):
                    cut = {"placeholder": " …", "subsequent_indent": "   "}
                    rows = textwrap.wrap(line, width, max_lines=most, **cut)
                else:
                    rows = [line if len(line) <= width else line[: width - 1] + "…"]
                for row in rows:
                    self._print(f"    {row}")
            if path := piece.get("path"):
                at = f":{piece['line']}" if piece.get("line") else ""
                self._print("    " + OPEN_LINE.format(f"{path}{at}"))
        for piece in decision.get("whole", []):  # type: ignore[attr-defined]
            if piece.get("against") and piece.get("path"):
                self._print(COMPARE_LINE.format(piece["against"], piece["path"]))
        steps: list = decision.get("steps") or []  # type: ignore[assignment]
        if steps:
            if said := thinks_said(decision):
                self._print()
                self._print(_wrapped(said))
            options = self._step(steps[0], options)
        self._choices(options)
        if _whole(decision):
            self._print(SHOW_WHOLE)
        if decision.get("answered"):
            self._print("Type c and press return to change an earlier answer.")
        if decision.get("multiple"):
            self._print("Type their numbers with spaces between them.")
        if "window" in decision:
            self._print("A line that starts with ? is a question to the model.")
            if not self.trusted:
                self.trusted = True
                self._print(_wrapped(TRUST_SAID))
        return self._wait(decision, options)

    def _step(self, step: tuple, options: list[dict]) -> list[dict]:
        """Ask one yes or no question: its choices in place of the verdicts."""
        self._print()
        self._print(_wrapped(step[0]))
        return self._step_options(step, options)

    def _step_options(self, step: tuple, options: list[dict]) -> list[dict]:
        _, yes, no = step
        verdicts = {yes or "next": "yes", no: "no", "undecided": "I cannot tell"}
        extras = [o for o in options if o["key"] in ("again", "case") and not yes]
        return [{"key": k, "label": v} for k, v in verdicts.items()] + extras

    def _wait(self, decision: dict[str, object], options: list[dict]) -> Answer | None:
        """Read the answer, and call the person if it takes long."""
        if not self.interactive:
            self._print(
                "This needs your answer, and there is no terminal to type it into. "
                "Type babregen in a terminal."
            )
            return None
        due = call_later(f"{self.project}: a question waits for you.", self.out)
        try:
            return self._answer(decision, options)
        except (EOFError, KeyboardInterrupt):
            self._print("\nThe question stays open. Type babregen to be asked again.")
            return None
        finally:
            due.cancel()

    def _choices(self, options: list[dict]) -> None:
        self._print()
        for number, option in enumerate(options, 1):
            self._print(_wrapped(f"  {number}  {option['label']}"))
            if option.get("hint"):
                self._print(_wrapped(option["hint"], "     "))
            if option.get("example"):
                self._print(_wrapped(f"Example: {option['example']}", "     "))

    def _answer(self, decision: dict[str, object], options: list[dict]) -> Answer:
        multiple = bool(decision.get("multiple"))
        steps: list = decision.get("steps") or []  # type: ignore[assignment]
        offered, options = options, (
            self._step_options(steps[0], options) if steps else options
        )
        while True:
            line = self.read("> ").strip()
            asking = line.startswith("?") and "window" in decision
            if asking and (question := line[1:].strip()):
                return Answer("ask", question)
            typed = line.split()
            if typed == ["c"] and (given := decision.get("answered")):
                for number, one in enumerate(given, 1):  # type: ignore[arg-type]
                    self._print(_wrapped(f"  {number}  {one['said']}"))
                picked = self.read("Change which answer? ").strip()
                if picked.isdigit() and 1 <= int(picked) <= len(given):  # type: ignore[arg-type]
                    ident = given[int(picked) - 1]["id"]  # type: ignore[index]
                    return Answer("change", "", (ident,))
                self._choices(options)
                continue
            if typed == ["w"] and (whole := _whole(decision)):
                for piece in whole:
                    self._print(f"\n{piece['unfold']} ({piece['title']}):")
                    self._print(str(piece["text"]))
                self._choices(options)
                continue
            if (
                typed
                and (multiple or len(typed) == 1)
                and all(t.isdigit() and 1 <= int(t) <= len(options) for t in typed)
            ):
                break
            self._print("Type a number from the list above, then press return.")
        keys = tuple(dict.fromkeys(options[int(t) - 1]["key"] for t in typed))
        if keys[0] == "next":
            options = self._step(steps[1], offered)
            self._choices(options)
            steps = steps[1:]
            return self._answer(decision | {"steps": steps}, offered)
        if steps and keys[0] not in ("again", "case"):
            why = self.read("Why? One line, or just press return: ").strip()
            return Answer(keys[0], why, keys)
        answer = Answer(keys[0], "", keys)
        while check(
            decision, answer
        ):  # the choices are right, so the reason is missing
            prompt = decision.get("prompt", "Why? One line:")
            answer = Answer(keys[0], self.read(f"{prompt} ").strip(), keys)
        return answer
