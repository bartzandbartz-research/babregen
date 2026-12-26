# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of the machine of the person (`babregen.desk`)."""

from __future__ import annotations

import io
import shutil
import signal
import subprocess
import sys
import threading

import pytest

from babregen.desk import call_later, compare_in_code, open_in_code, stop_like_ctrl_c

pytestmark = pytest.mark.regen


def test_a_file_is_opened_at_its_line_or_not_at_all(tmp_path, monkeypatch):
    started = []

    def run(command, **kwargs):
        started.append(command)
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(shutil, "which", lambda name: None)
    assert not open_in_code(tmp_path / "a.py", 3) and not started
    monkeypatch.setattr(shutil, "which", lambda name: "/bin/code")
    assert open_in_code(tmp_path / "a.py", 3) and open_in_code(tmp_path / "a.py")
    assert started == [
        ["/bin/code", "--goto", f"{tmp_path / 'a.py'}:3"],
        ["/bin/code", "--goto", str(tmp_path / "a.py")],
    ]
    assert compare_in_code(tmp_path / "a.py", tmp_path / "b.py")
    files = [str(tmp_path / "a.py"), str(tmp_path / "b.py")]
    assert started[-1] == ["/bin/code", "--diff", *files]
    there = ["/bin/code", "--remote", "ssh-remote+box"]
    assert open_in_code(tmp_path / "a.py", 3, "box")
    assert started[-1] == [*there, "--goto", f"{tmp_path / 'a.py'}:3"]
    assert compare_in_code(tmp_path / "a.py", tmp_path / "b.py", "box")
    assert started[-1] == [*there, "--diff", *files]


@pytest.mark.parametrize("number", [signal.SIGHUP, signal.SIGTERM, signal.SIGUSR1])
def test_a_closed_terminal_stops_as_ctrl_c_does(number):
    before = signal.getsignal(number)
    restore = stop_like_ctrl_c()
    try:
        with pytest.raises(KeyboardInterrupt):
            signal.raise_signal(number)
        signal.raise_signal(number)  # the second one cannot cut off the record
    finally:
        restore()
    assert signal.getsignal(number) == before


def test_an_ignored_signal_stays_ignored():
    before = signal.signal(signal.SIGHUP, signal.SIG_IGN)
    try:
        restore = stop_like_ctrl_c()
        signal.raise_signal(signal.SIGHUP)
        restore()
    finally:
        signal.signal(signal.SIGHUP, before)


class Clock:
    """A fake of `threading.Timer`: the time passes only when the test says so."""

    def __init__(self) -> None:
        self.due: list[Clock] = []

    def __call__(self, wait, function, arguments):
        self.wait, self.function, self.arguments = wait, function, arguments
        self.cancelled = False
        return self

    def start(self) -> None:
        self.due.append(self)

    def cancel(self) -> None:
        self.cancelled = True

    def reach(self, seconds: float) -> None:
        for one in self.due:
            if seconds >= one.wait and not one.cancelled:
                one.function(*one.arguments)


def test_the_person_is_called_once_after_a_minute_without_an_answer(monkeypatch):
    started, clock = [], Clock()
    monkeypatch.setattr(threading, "Timer", clock)
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(shutil, "which", lambda name: "/bin/osascript")
    monkeypatch.setattr(subprocess, "run", lambda c, **kw: started.append(c))
    out = io.StringIO()
    call_later('a "quoted" question waits', out)
    clock.reach(59)
    assert not started and not out.getvalue()
    clock.reach(60)
    (command,) = started
    assert command[0] == "/bin/osascript" and command[-1] == 'a "quoted" question waits'
    assert not any(
        "quoted" in part for part in command[:-1]
    )  # never part of the script
    assert out.getvalue() == "\a"
    call_later("answered in time", out).cancel()
    clock.due = clock.due[-1:]
    clock.reach(3600)
    assert len(started) == 1


def test_without_osascript_the_bell_alone_calls(monkeypatch):
    clock = Clock()
    monkeypatch.setattr(threading, "Timer", clock)
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(subprocess, "run", pytest.fail)
    out = io.StringIO()
    call_later("a question waits", out)
    clock.reach(60)
    assert out.getvalue() == "\a"
