# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""``babregen page NAME``: the page of a study on another machine, shown on this one.

The table ``~/.config/babregen/machines.toml`` names the machines. Over ssh this machine
starts the page program in the project there, or finds the running one (``--away``, see
`babregen.ui.page.detach`), and an ssh tunnel brings its page here. The command then stays:
it calls the person when a question waits and opens the files of the other machine in VS
Code on this one. Ctrl-C closes the tunnel only; the program there goes on.
"""

from __future__ import annotations

import json
import re
import shlex
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from http.client import HTTPException
from importlib.metadata import version
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

from babregen._tools import ConfigurationError, ExternalToolError, read_toml
from babregen.desk import call_later, compare_in_code, open_in_code, stop_like_ctrl_c

__all__ = ["follow"]

_SSH = ("ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=15")
# A tunnel that carries nothing for 30 seconds is closed, so that it is opened again.
_KEPT = ("-o", "ExitOnForwardFailure=yes", "-o", "ServerAliveInterval=10")
# The longest pause between two tries to open the tunnel again.
_PAUSE = 30


def _table(name: str) -> tuple[str, str]:
    """The ssh name and the project of the machine `name`."""
    path = Path.home() / ".config" / "babregen" / "machines.toml"
    entry = (read_toml(path) if path.is_file() else {}).get(name)
    if re.fullmatch(r"[A-Za-z0-9_-]+", name) and isinstance(entry, dict):
        ssh, project = entry.get("ssh"), entry.get("project")
        if isinstance(ssh, str) and isinstance(project, str) and ssh and project:
            return ssh, project
    raise ConfigurationError(
        f"{path} has no machine {name} with ssh and project. Add these lines and "
        f'fill them in:\n\n[{name}]\nssh = "NAME-OR-ADDRESS"\nproject = "~/PROJECT"'
    )


def _start(name: str, ssh: str, project: str) -> dict:
    """Where the page program of the project on the other machine answers."""
    home = project.startswith("~/")
    there = '"$HOME"/' + shlex.quote(project[2:]) if home else shlex.quote(project)
    command = f"cd {there} && .venv/bin/babregen page {name} --away"
    done = subprocess.run(
        [*_SSH, "--", ssh, command],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        check=False,
        timeout=90,
    )
    try:
        found = json.loads(done.stdout.splitlines()[-1])
        return {k: found[k] for k in ("port", "token", "version", "away")}
    except (IndexError, ValueError, KeyError, TypeError):
        said = (done.stderr or done.stdout).strip()
        raise ExternalToolError(f"babregen did not start on {name}: {said}") from None


def _free(port: int) -> int:
    """`port` if it is free on this machine, else any free port."""
    for wanted in (port, 0):
        with socket.socket() as probe:
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                probe.bind(("127.0.0.1", wanted))
            except OSError:
                continue
            return probe.getsockname()[1]
    raise ExternalToolError("this machine has no free port for the tunnel")


def _probe(url: str) -> str:
    """``up``, ``gone`` if the tunnel is there and the program is not, or ``""``."""
    try:
        with urlopen(url + "state", timeout=5):
            return "up"
    except TimeoutError:
        return ""
    except URLError as refused:  # refused here: the tunnel does not listen yet
        waiting = isinstance(refused.reason, ConnectionRefusedError | TimeoutError)
        return "" if waiting else "gone"
    except (OSError, HTTPException):
        return "gone"


def _reach(url: str, tunnel: subprocess.Popen) -> str:
    """``up``, ``gone`` for a program that has ended, or ``lost`` for no connection."""
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline and tunnel.poll() is None:
        if (found := _probe(url)) == "up":
            return "up"
        if found == "gone":
            time.sleep(1)  # a tunnel that breaks right now looks the same for a moment
            if tunnel.poll() is None and _probe(url) == "gone":
                return "gone"
        time.sleep(0.2)
    return "lost"


class _Here:
    """What the machine of the person does while the study runs on the other one."""

    def __init__(self, name: str, ssh: str) -> None:
        self.name, self.ssh = name, ssh
        self.asked: tuple[object, ...] = ()
        self.due: threading.Timer | None = None

    def cancel(self) -> None:
        if self.due:
            self.due.cancel()

    def take(self, kind: str, data: dict) -> None:
        if kind == "open":
            path = Path(data["path"])
            if against := data.get("against"):
                opened = compare_in_code(Path(against), path, self.ssh)
            else:
                opened = open_in_code(path, int(data["line"]), self.ssh)
            if not opened:
                print(f"VS Code did not open. The file on {self.name} is {path}.")
            return
        question = data["state"].get("decision")
        asked = (data["turn"], question["id"]) if question else ()
        if asked != self.asked:
            self.cancel()
            self.asked = asked
            text = f"{self.name}: a question waits for you."
            self.due = call_later(text, sys.stdout) if asked else None

    def read(self, url: str) -> None:
        """Take the events of the program until the stream ends."""
        kind = ""
        try:
            # longer than the pause between two signs of life of the server
            with urlopen(url + "follow", timeout=45) as reply:
                for line in reply:
                    if line.startswith(b"event: "):
                        kind = line[7:].strip().decode()
                    elif line.startswith(b"data: "):
                        self.take(kind, json.loads(line[6:]))
        except (OSError, HTTPException, ValueError):
            return


def follow(name: str) -> int:
    """Start or find the page program on the machine `name` and follow it from here.

    Args:
        name: A table of ``~/.config/babregen/machines.toml`` with ``ssh`` and
            ``project``.

    Returns:
        int: 0 when the program there has ended, 130 after Ctrl-C.

    Raises:
        ConfigurationError: If the table has no such machine.
        ExternalToolError: If babregen does not start there.

    Examples:
        ```{python}
        from babregen.ui.remote import follow

        print(follow.__name__)  # it stays until the person or the program ends it
        ```
    """
    ssh, project = _table(name)
    here = _Here(name, ssh)
    tunnel: subprocess.Popen | None = None
    restore = stop_like_ctrl_c()
    try:
        there = _start(name, ssh, project)
        if there["version"] != version("babregen"):
            print(
                f"Warning: babregen is version {there['version']} on {name} and "
                f"{version('babregen')} here."
            )
        if not there["away"]:
            print(f"The page program on {name} was started in a terminal there.")
        port = _free(int(there["port"]))
        url = f"http://127.0.0.1:{port}/{there['token']}/"
        pause, shown = 1, False
        while True:
            forward = f"127.0.0.1:{port}:127.0.0.1:{int(there['port'])}"
            tunnel = subprocess.Popen(
                [*_SSH, *_KEPT, "-N", "-L", forward, "--", ssh],
                stdin=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            found = _reach(url, tunnel)
            if found == "up":
                if not shown:
                    print(
                        f"The study on {name}: {url}\nPress Ctrl-C to close the "
                        "connection; the study goes on there.",
                        flush=True,
                    )
                    webbrowser.open(url)
                    shown = True
                else:
                    print(f"Connected to {name} again.", flush=True)
                pause = 1
                here.read(url)
                found = _reach(url, tunnel)
                if found == "up":  # the stream alone broke
                    found = "lost"
            if found == "gone":
                print(
                    f"babregen does not run on {name} any more. Type babregen page "
                    f"{name} to start it again."
                )
                return 0
            tunnel.kill()
            tunnel.wait()
            print(f"No connection to {name}; next try in {pause} s.", flush=True)
            time.sleep(pause)
            pause = min(2 * pause, _PAUSE)
    except KeyboardInterrupt:
        print(
            f"\nThe study goes on on {name}. Type babregen page {name} to see it again."
        )
        return 130
    finally:
        here.cancel()
        if tunnel:
            tunnel.kill()
            tunnel.wait()
        restore()
