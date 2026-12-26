# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of ``babregen page NAME`` (`babregen.ui.remote`).

A fake ``ssh`` stands for the other machine: it runs the command here, and for ``-N -L`` it
forwards the port. The program that it starts is the real one, in a session of its own, with
a fake ``lms`` and a fake model server for LM Studio.
"""

from __future__ import annotations

import contextlib
import json
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

import pytest
from conftest import git_available
from page_client import Client
from studio import studio
from walk_project import UNIT, project

from babregen.cli import main
from babregen.studyplan import StudyPlan, UiConfig, write_ui
from babregen.ui import remote

pytestmark = [
    pytest.mark.regen,
    pytest.mark.skipif(not git_available(), reason="git is not installed"),
    pytest.mark.skipif(shutil.which("lsof") is None, reason="lsof is not installed"),
]

SSH = """
import os, socket, subprocess, sys, threading
from pathlib import Path

args = sys.argv[1:]
host, rest = args[args.index("--") + 1], args[args.index("--") + 2 :]
if host != "box.example":
    sys.exit("ssh: Could not resolve hostname " + host)
if "-N" not in args:
    sys.exit(subprocess.run(["/bin/sh", "-c", rest[0]]).returncode)
_, local, _, port = args[args.index("-L") + 1].split(":")
Path(os.environ["TUNNEL"]).write_text(f"{os.getpid()} {local}")


def carry(here, there):
    try:
        while data := here.recv(65536):
            there.sendall(data)
    except OSError:
        pass
    for end in (here, there):
        try:
            end.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass


server = socket.create_server(("127.0.0.1", int(local)))
while True:
    here, _ = server.accept()
    try:
        there = socket.create_connection(("127.0.0.1", int(port)))
    except OSError:
        here.close()  # as ssh closes a channel that it cannot open
        continue
    threading.Thread(target=carry, args=(here, there), daemon=True).start()
    threading.Thread(target=carry, args=(there, here), daemon=True).start()
"""

LMS = "import os, sys\nos.execv({0!r}, [{0!r}, *sys.argv[1:]])\n"
MEMORY = """
try:
    from babregen.drivers import lms
except ImportError:
    pass
else:
    lms._memory_gb = lambda: 128.0
"""


def _script(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"#!{sys.executable}\n{text}")
    path.chmod(0o755)


@pytest.fixture
def box(tmp_path, monkeypatch):
    """The project on the other machine, the table that names it and what ran here."""
    with studio(tmp_path, monkeypatch):
        root = project(tmp_path / "there")
        plan = StudyPlan(units=(UNIT,))
        write_ui(root, UiConfig(protocol="study-protocol", study="study", plan=plan))
        babregen = "from babregen.cli import main\nraise SystemExit(main())\n"
        _script(root / ".venv/bin/babregen", babregen)
        (root / ".git/info/exclude").write_text(".venv/\n")
        tools = tmp_path / "bin"
        _script(tools / "ssh", SSH)
        ran = tmp_path / "code.txt"
        _script(
            tools / "code",
            f"import sys\nwith open({str(ran)!r}, 'a') as f:\n"
            "    print(*sys.argv[1:], file=f)\n",
        )
        # the program is a process of its own: it gets the fake lms from PATH and, like
        # the walk of the test, a machine with enough memory
        _script(tools / "lms", LMS.format(str(tmp_path / "home/.lmstudio/bin/lms")))
        (tools / "sitecustomize.py").write_text(MEMORY)
        monkeypatch.setenv("PATH", f"{tools}{os.pathsep}{os.environ['PATH']}")
        monkeypatch.setenv("PYTHONPATH", str(tools), prepend=os.pathsep)
        monkeypatch.setenv("TUNNEL", str(tmp_path / "tunnel"))
        table = tmp_path / "home/.config/babregen/machines.toml"
        table.parent.mkdir(parents=True)
        table.write_text(f'[box]\nssh = "box.example"\nproject = "{root}"\n')
        try:
            yield root, ran, tmp_path / "tunnel"
        finally:
            for note in (tmp_path / "home/.cache/babregen").glob("page-*.json"):
                with contextlib.suppress(OSError, ValueError):
                    os.kill(json.loads(note.read_text())["pid"], signal.SIGKILL)


def away(root: Path, capsys, monkeypatch) -> dict:
    monkeypatch.chdir(root)
    assert main(["page", "box", "--away"]) == 0
    return json.loads(capsys.readouterr().out.splitlines()[-1])


def client(found: dict) -> Client:
    return Client(f"http://127.0.0.1:{found['port']}/{found['token']}/")


def test_the_program_starts_in_a_session_of_its_own_and_is_found_again(
    box, capsys, monkeypatch
):
    root, ran, _ = box
    first = away(root, capsys, monkeypatch)
    assert away(root, capsys, monkeypatch) == first and first["away"]
    note = next(Path(os.environ["HOME"]).glob(".cache/babregen/page-*.json"))
    pid = json.loads(note.read_text())["pid"]
    assert os.getsid(pid) == pid
    assert note.with_suffix(".log").stat().st_mode & 0o777 == 0o600
    asked = client(first).asked("plan")
    assert asked["machine"] == "box"
    # nobody follows: the page names the file, and no editor is started there
    assert client(first).answer(asked, "3")[0] == 200
    client(first).asked("end")
    assert not ran.exists()
    client(first).post("stop", {})


def _until(seen) -> None:
    deadline = time.monotonic() + 60
    while not seen():
        assert time.monotonic() < deadline
        time.sleep(0.1)


@pytest.mark.parametrize("end", ["ctrl-c", "stop"])
def test_the_follower_opens_files_here_and_ctrl_c_leaves_the_program(
    box, capsys, monkeypatch, end
):
    root, ran, tunnel = box
    addresses, calls, failed = [], [], []
    monkeypatch.setattr(webbrowser, "open", addresses.append)

    class Due:
        def __init__(self, text, out):
            calls.append(text)

        def cancel(self):
            calls.append("cancelled")

    monkeypatch.setattr(remote, "call_later", Due)
    main_thread = threading.get_ident()
    seen = {}

    def browse() -> None:
        try:
            _until(lambda: addresses)
            here = Client(addresses[0])
            seen["url"] = addresses[0]
            asked = here.asked("plan")
            _until(lambda: calls)
            pid, port = tunnel.read_text().split()
            os.kill(int(pid), signal.SIGKILL)  # the connection breaks
            _until(lambda: tunnel.read_text().split()[0] != pid)
            assert tunnel.read_text().split()[1] == port  # the same address again
            _until(lambda: "Connected to box again." in seen.get("said", ""))
            asked = here.asked("plan")
            assert here.answer(asked, "3")[0] == 200
            _until(ran.exists)
        except BaseException as exc:  # noqa: BLE001 - raised in the test below
            failed.append(exc)
        finally:
            if end == "stop" and not failed:
                here.post("stop", {})
            else:
                signal.pthread_kill(main_thread, signal.SIGINT)

    def said(*words: object, **kwargs: object) -> None:
        seen["said"] = seen.get("said", "") + " ".join(map(str, words)) + "\n"

    monkeypatch.setattr("builtins.print", said)
    browser = threading.Thread(target=browse, daemon=True)
    browser.start()
    code = remote.follow("box")
    browser.join(timeout=60)
    assert not failed, failed
    assert calls[0] == "box: a question waits for you."
    opened = f"--remote ssh-remote+box.example --goto {root / 'regen/ui.toml'}"
    assert ran.read_text().strip() == opened
    note = next(Path(os.environ["HOME"]).glob(".cache/babregen/page-*.json"))
    there = client(json.loads(note.read_text()))
    if end == "ctrl-c":
        assert code == 130 and "The study goes on on box." in seen["said"]
        assert there.request("state")[0] == 200
        there.post("stop", {})
    else:
        assert code == 0 and "babregen does not run on box any more" in seen["said"]


def test_an_unknown_machine_and_an_unreachable_one_are_said(box, tmp_path, capsys):
    assert main(["page", "elsewhere"]) == 2
    said = capsys.readouterr().err
    assert '[elsewhere]\nssh = "NAME-OR-ADDRESS"\nproject = "~/PROJECT"' in said
    table = tmp_path / "home/.config/babregen/machines.toml"
    table.write_text('[box]\nssh = "nowhere"\nproject = "~/x"\n')
    assert main(["page", "box"]) == 2
    assert "did not start on box: ssh: Could not resolve" in capsys.readouterr().err


def test_a_program_in_a_terminal_there_and_another_version_are_said(
    box, capsys, monkeypatch
):
    root = box[0]
    started = subprocess.Popen(
        [root / ".venv/bin/babregen", "page"],
        cwd=root,
        env=os.environ | {"BROWSER": "true"},
        stdout=subprocess.DEVNULL,
        start_new_session=True,
    )
    try:
        notes = Path(os.environ["HOME"]) / ".cache/babregen"
        _until(lambda: list(notes.glob("page-*.json")))
        main_thread = threading.get_ident()
        monkeypatch.setattr(
            webbrowser,
            "open",
            lambda url: signal.pthread_kill(main_thread, signal.SIGINT),
        )
        monkeypatch.setattr(remote, "version", lambda name: "9.9.9")
        assert remote.follow("box") == 130
        said = capsys.readouterr().out
        assert "started in a terminal there" in said and "and 9.9.9 here." in said
    finally:
        started.kill()
        started.wait()
