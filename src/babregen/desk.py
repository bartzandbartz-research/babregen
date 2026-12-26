# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""What belongs to the machine at which the person sits: the editor, the call for an
answer and the signals."""

from __future__ import annotations

import contextlib
import shutil
import signal
import subprocess
import sys
import threading
from collections.abc import Callable
from pathlib import Path
from typing import TextIO

__all__ = ["HELD", "call_later", "compare_in_code", "open_in_code", "stop_like_ctrl_c"]


# Every signal that stops babregen: Ctrl-C, the two below and SIGUSR1, with which the
# page stops the walk in the main thread.
_STOPS = (signal.SIGHUP, signal.SIGTERM, signal.SIGUSR1)
HELD = (signal.SIGINT, *_STOPS)
"""The signals that stop babregen; `_git.commit` holds them back while it commits."""


def compare_in_code(left: Path, right: Path, host: str = "") -> bool:
    """Show the difference of two files in VS Code.

    Args:
        left: The file before.
        right: The file after.
        host: The ssh name of the machine that holds the files; "" is this machine.

    Returns:
        bool: Whether the command ``code`` is there and took the files.

    Examples:
        ```{python}
        from pathlib import Path
        from unittest import mock

        from babregen.desk import compare_in_code

        with mock.patch("shutil.which", return_value=None):
            print(compare_in_code(Path("a.py"), Path("b.py")))
        ```
    """
    return _code(host, "--diff", str(left), str(right))


def _code(host: str, *arguments: str) -> bool:
    editor = shutil.which("code")
    if not editor:
        return False
    there = ["--remote", f"ssh-remote+{host}"] if host else []
    command = [editor, *there, *arguments]
    done = subprocess.run(command, check=False, capture_output=True)
    return done.returncode == 0


def open_in_code(path: Path, line: int = 0, host: str = "") -> bool:
    """Open the file `path` in VS Code, at the line `line` if it is given.

    Args:
        path: The file.
        line: The line, counted from 1; 0 opens the file without a line.
        host: The ssh name of the machine that holds the file; "" is this machine. VS Code
            needs its extension Remote-SSH for another machine.

    Returns:
        bool: Whether the command ``code`` is there and took the file.

    Examples:
        ```{python}
        from pathlib import Path
        from unittest import mock

        from babregen.desk import open_in_code

        with mock.patch("shutil.which", return_value=None):
            print(open_in_code(Path("calc.py"), 3))
        ```
    """
    return _code(host, "--goto", f"{path}:{line}" if line else str(path))


# After how many seconds without an answer the person is called.
_WAIT = 60.0

# The text is an argument of the script and never part of its code.
_NOTIFY = (
    "on run argv",
    'display notification (item 1 of argv) with title "babregen"',
    "end run",
)


def _call(text: str, out: TextIO) -> None:
    with contextlib.suppress(OSError):  # a closed terminal
        out.write("\a")
        out.flush()
    tool = shutil.which("osascript") if sys.platform == "darwin" else None
    if tool:
        script = [word for line in _NOTIFY for word in ("-e", line)]
        with contextlib.suppress(OSError, subprocess.SubprocessError):
            command = [tool, *script, text]
            subprocess.run(command, check=False, capture_output=True, timeout=10)


def call_later(text: str, out: TextIO) -> threading.Timer:
    """Call the person if a question waits for 60 seconds.

    The call is the bell of the terminal and, on macOS, one notification. Cancel what is
    returned as soon as the question has its answer.

    Args:
        text: The sentence of the notification.
        out: Where the bell of the terminal goes.

    Returns:
        threading.Timer: The call that is due; ``cancel()`` takes it back.

    Examples:
        ```{python}
        import sys

        from babregen.desk import call_later

        due = call_later("demo: a question waits for you.", sys.stdout)
        due.cancel()  # the answer came in time
        ```
    """
    timer = threading.Timer(_WAIT, _call, (text, out))
    timer.daemon = True
    # the thread inherits the mask, so that every signal reaches the main thread
    before = signal.pthread_sigmask(signal.SIG_BLOCK, HELD)
    try:
        timer.start()
    finally:
        signal.pthread_sigmask(signal.SIG_SETMASK, before)
    return timer


def stop_like_ctrl_c() -> Callable[[], None]:
    """Let SIGHUP, SIGTERM and SIGUSR1 raise `KeyboardInterrupt`, as Ctrl-C does.

    A closed terminal window then records a run that was going as interrupted. The second
    signal is ignored, so that it cannot cut off that record. A signal that was ignored
    before, as under ``nohup``, stays ignored. Only the main thread may call this.

    Returns:
        Callable[[], None]: What puts the handlers back.

    Examples:
        ```{python}
        import signal

        from babregen.desk import stop_like_ctrl_c

        restore = stop_like_ctrl_c()
        try:
            signal.raise_signal(signal.SIGTERM)
        except KeyboardInterrupt:
            print("stopped")
        restore()
        ```
    """

    def interrupt(number: int, frame: object) -> None:
        signal.signal(number, signal.SIG_IGN)
        raise KeyboardInterrupt

    before = {n: signal.getsignal(n) for n in _STOPS}
    for number, old in before.items():
        if old != signal.SIG_IGN:
            signal.signal(number, interrupt)

    def restore() -> None:
        for number, old in before.items():
            signal.signal(number, signal.SIG_DFL if old is None else old)

    return restore
