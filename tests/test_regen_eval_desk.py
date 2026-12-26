# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of the machine of the person (`babregen.desk`)."""

from __future__ import annotations

import shutil
import signal
import subprocess

import pytest

from babregen.desk import compare_in_code, open_in_code, stop_like_ctrl_c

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
