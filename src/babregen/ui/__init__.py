# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The browser interface of babregen: ``babregen ui``.

A small server on this machine (standard library only, ``127.0.0.1`` only) opens a start
page where the person chooses the package directories where babregen is applied, shows
what is done for every unit, and records every action as a job below the git directory.
`serve` is the only entry; the rules that protect the server are in
`babregen.ui.server`, the pages in `babregen.ui.routes`, the jobs in `babregen.ui.jobs`
and the two configuration files in `babregen.ui.config`.

How the browser gets in: the server writes a file that only the user can read, below the
git directory, which holds the one-time launch token and forwards the browser to the
server. The browser is started with the path of that file, never with the token. With
``open_browser=False`` the address with the token is printed instead.
"""

from __future__ import annotations

import contextlib
import os
import signal
import sys
import threading
import webbrowser
from collections.abc import Callable
from pathlib import Path

from babregen._tools import ConfigurationError
from babregen.ui import config
from babregen.ui.project import Project
from babregen.ui.server import UiServer, create_server

__all__ = ["check", "serve"]


def _port(project: Project, port: int | None) -> int:
    machine = config.load_machine(project.state_dir)
    config.load_ui(project.root)
    chosen = machine.effective_port if port is None else port
    if not 0 <= chosen <= 65535:
        raise ConfigurationError(
            f"port {chosen} is not a port: use a number from 0 to 65535"
        )
    return chosen


def check(root: Path, port: int | None = None) -> str:
    """Load the configuration of the project at `root` and return the address.

    Nothing is served and nothing is written. The address has no token.

    Args:
        root: The project root, inside a git repository.
        port: The port; ``None`` takes the one in ``machine.toml`` or the default.

    Returns:
        str: The address of the start page.

    Raises:
        ConfigurationError: If `root` is not in a git repository, or ``regen/ui.toml``
            or ``machine.toml`` does not load.

    Examples:
        ```{python}
        import subprocess
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import make_sample_repo
        from babregen.ui import check

        with TemporaryDirectory() as tmp:
            root = make_sample_repo(Path(tmp) / "demo")
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            print(check(root))
        ```
    """
    project = Project.open(root)
    return f"http://127.0.0.1:{_port(project, port)}/"


def _write_launch_file(state_dir: Path, server: UiServer) -> Path:
    state_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = state_dir / "launch.html"
    url = server.launch_url
    text = (
        '<!doctype html>\n<meta charset="utf-8">'
        f'<meta http-equiv="refresh" content="0; url={url}">'
        "<title>babregen</title><p>Opening babregen. If nothing happens, "
        f'<a href="{url}">continue</a>.</p>\n'
    )
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        handle.write(text)
    path.chmod(0o600)
    return path


def serve(
    root: Path,
    port: int | None = None,
    open_browser: bool = True,
    *,
    ready: Callable[[UiServer], None] | None = None,
) -> None:
    """Serve the interface of the project at `root` until the process is stopped.

    The server binds ``127.0.0.1`` only. A port that is taken is an error; no other port
    is chosen.

    Args:
        root: The project root, inside a git repository.
        port: The port; ``None`` takes the one in ``machine.toml`` or the default.
            Port 0 lets the system choose, which the tests use.
        open_browser: Whether to open the browser with the launch file. If not, the
            address with the launch token is printed.
        ready: Called with the server after it is bound and before it serves; a test
            uses it to learn the port.

    A SIGTERM or Ctrl-C stops the server, and with it the long job that runs: its process
    group is terminated, then killed after a short grace, and the job is recorded as
    interrupted.

    Raises:
        ConfigurationError: If `root` is not in a git repository, a configuration file
            does not load, or the port is not available.

    Examples:
        ```{python}
        import contextlib
        import io
        import subprocess
        import threading
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import make_sample_repo
        from babregen.ui import serve

        with TemporaryDirectory() as tmp:
            root = make_sample_repo(Path(tmp) / "demo")
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)

            def stop(server):
                print("serving", server.host.startswith("127.0.0.1:"))
                threading.Thread(target=server.shutdown).start()

            with contextlib.redirect_stdout(io.StringIO()):
                serve(root, 0, open_browser=False, ready=stop)
            print("stopped")
        ```
    """
    project = Project.open(root)
    server = create_server(project, _port(project, port))
    stopping = threading.Event()
    previous = None
    if threading.current_thread() is threading.main_thread():
        # SIGTERM stops the server like Ctrl-C does, so that its long job is stopped too. It
        # is installed as soon as the server exists, so that no moment before serve_forever
        # ends the process without the cleanup; the flag keeps serve_forever from starting
        # after a stop was asked for.
        def stop(number: int, frame: object) -> None:
            stopping.set()
            threading.Thread(target=server.shutdown, daemon=True).start()

        previous = signal.signal(signal.SIGTERM, stop)
    launch = _write_launch_file(project.state_dir, server)

    def forget() -> None:
        launch.unlink(missing_ok=True)

    server.on_launch = forget
    try:
        with contextlib.suppress(KeyboardInterrupt):
            if open_browser:
                if not webbrowser.open(launch.as_uri()):
                    print(
                        f"babregen ui: no browser was started; open {launch}",
                        file=sys.stderr,
                    )
            else:
                print(f"babregen ui: open {server.launch_url}  (valid once)")
            print(f"babregen ui: serving {server.origin}/  (Ctrl-C stops)", flush=True)
            if ready is not None:
                ready(server)
            if not stopping.is_set():
                server.serve_forever()
    finally:
        if previous is not None:
            signal.signal(signal.SIGTERM, previous)
        server.app.store.runner.stop()
        server.server_close()
        forget()
