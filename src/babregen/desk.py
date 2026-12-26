# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""What belongs to the machine at which the person sits: the editor and the signals."""

from __future__ import annotations

import shutil
import signal
import subprocess
from collections.abc import Callable
from pathlib import Path

__all__ = ["HELD", "compare_in_code", "open_in_code", "stop_like_ctrl_c"]


# Every signal that stops babregen: Ctrl-C, the two below and SIGUSR1, with which the
# page stops the walk in the main thread.
_STOPS = (signal.SIGHUP, signal.SIGTERM, signal.SIGUSR1)
HELD = (signal.SIGINT, *_STOPS)
"""The signals that stop babregen; `_git.commit` holds them back while it commits."""


def compare_in_code(left: Path, right: Path) -> bool:
    """Show the difference of two files in VS Code.

    Args:
        left: The file before.
        right: The file after.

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
    return _code("--diff", str(left), str(right))


def _code(*arguments: str) -> bool:
    editor = shutil.which("code")
    if not editor:
        return False
    done = subprocess.run([editor, *arguments], check=False, capture_output=True)
    return done.returncode == 0


def open_in_code(path: Path, line: int = 0) -> bool:
    """Open the file `path` in VS Code, at the line `line` if it is given.

    Args:
        path: The file.
        line: The line, counted from 1; 0 opens the file without a line.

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
    return _code("--goto", f"{path}:{line}" if line else str(path))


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
