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
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import TextIO

from babregen.desk import open_in_code
from babregen.walk import Answer, check

__all__ = ["Terminal"]

_WIDTH = 88


def _span(seconds: float) -> str:
    minutes = round(seconds / 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours} h {minutes} min" if hours else f"{minutes} min"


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
            )
        )
    return "\n".join(filled)


def _choice(answer: str, options: list[dict]) -> str:
    """The number and the words of the choice whose key is `answer`."""
    return next(
        f"{n}, {option['label']}"
        for n, option in enumerate(options, 1)
        if option["key"] == answer
    )


def _second(second: dict, differ: bool | None, options: list[dict]) -> str:
    """What the second answer of the model says beside its first."""
    if differ is None:
        said = "The model gave no usable second answer."
    elif differ:
        said = (
            f"The second answer differs: {_choice(second['answer'], options)}. "
            f"{second['reason']} The model is not sure here, so decide from the lines "
            "below."
        )
    else:
        said = (
            "The second answer is the same. It comes from the same model, so this is "
            "weak support."
        )
    return textwrap.fill(said, _WIDTH, max_lines=6, placeholder=" …")


def _advice(advice: dict | None, options: list[dict]) -> str:
    """The advice of the model as one short paragraph, with the number of its choice."""
    if not advice:
        return "The model gave no usable advice for this case."
    whom = (
        f"Advice for the {advice['group']} changes of this place together"
        if advice.get("group")
        else "Advice"
    )
    said = f"{whom}: {_choice(advice['answer'], options)}. {advice['reason']}"
    return textwrap.fill(said, _WIDTH, max_lines=5, placeholder=" …")


def _progress(running: dict) -> str:
    if running["what"] == "mutation":
        return f"  {running['done']} faults tried."
    elapsed = max(
        time.time() - datetime.fromisoformat(running["started"]).timestamp(), 0
    )
    total = running["hours_used"] * 3600 + elapsed
    left = max(running["left_seconds"] - elapsed, 0)
    return (
        f"  This rebuild: {_span(elapsed)}. The study: {_span(total)} so far, "
        f"at most {_span(left)} left."
    )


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

    def __init__(
        self,
        read: Callable[[str], str] = input,
        out: TextIO | None = None,
        interactive: bool | None = None,
    ) -> None:
        self.read = read
        self.out = out or sys.stdout  # kept: the walk redirects stdout while it scores
        self.interactive = sys.stdin.isatty() if interactive is None else interactive
        self.headline = ""
        self.running: dict | None = None
        self.drawn = 0
        self.lock = threading.Lock()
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
            line = _progress(self.running)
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
        running = state.get("running")
        if running is None:
            self.running = None
        if headline != self.headline:
            self.headline = headline
            self._print(_wrapped(headline))
        if running is not None and self.out.isatty():
            self.running = dict(running)  # type: ignore[call-overload]
            if self.ticker is None or not self.ticker.is_alive():
                self.ticker = threading.Thread(target=self._tick, daemon=True)
                self.ticker.start()

    def open(self, path: Path, line: int = 0) -> bool:
        """Open the file in VS Code, if it is there."""
        return open_in_code(path, line)

    def ask(self, decision: dict[str, object]) -> Answer | None:
        """Print the question with its evidence and read the numbered answer."""
        self.running = None
        options: list[dict] = decision["options"]  # type: ignore[assignment]
        total = int(decision.get("total", 1))  # type: ignore[call-overload]
        number = f"Question {decision['position']} of {total}. " if total > 1 else ""
        self._print()
        self._print(_wrapped(number + str(decision["question"])))
        if "advice" in decision:
            self._print()
            self._print(_advice(decision["advice"], options))  # type: ignore[arg-type]
        if second := decision.get("second"):
            self._print(_second(second, decision.get("differ"), options))  # type: ignore[arg-type]
        width = shutil.get_terminal_size().columns - 4
        if decision.get("evidence"):
            self._print()
        for piece in decision.get("evidence", []):  # type: ignore[attr-defined]
            if piece.get("inline"):
                line = f"{piece['title']}: {piece['text']}"
                self._print(line if len(line) <= width else line[: width - 1] + "…")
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
        self._print()
        for number, option in enumerate(options, 1):
            hint = f": {option['hint']}" if option.get("hint") else ""
            self._print(_wrapped(f"  {number}  {option['label']}{hint}"))
        if not self.interactive:
            self._print(
                "This needs your answer, and there is no terminal to type it into. "
                "Type babregen in a terminal."
            )
            return None
        try:
            return self._answer(decision, options)
        except (EOFError, KeyboardInterrupt):
            self._print("\nThe question stays open. Type babregen to be asked again.")
            return None

    def _answer(self, decision: dict[str, object], options: list[dict]) -> Answer:
        multiple = bool(decision.get("multiple"))
        while True:
            typed = self.read("> ").split()
            if (
                typed
                and (multiple or len(typed) == 1)
                and all(t.isdigit() and 1 <= int(t) <= len(options) for t in typed)
            ):
                break
            self._print("Type a number from the list above, then press return.")
        keys = tuple(dict.fromkeys(options[int(t) - 1]["key"] for t in typed))
        answer = Answer(keys[0], "", keys)
        while check(
            decision, answer
        ):  # the choices are right, so the reason is missing
            answer = Answer(keys[0], self.read("Why? One line: ").strip(), keys)
        return answer
