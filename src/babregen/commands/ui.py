# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""``babregen ui``: the browser interface (see `babregen.ui`)."""

from __future__ import annotations

import argparse
from pathlib import Path

from babregen.commands import add_command, position
from babregen.spec import RegenSpec, find_repo_root
from babregen.ui import check, serve

__all__ = ["register"]


def _root(args: argparse.Namespace) -> Path:
    """The project: ``--root``, else the first directory upwards with a record, else here."""
    if args.root:
        return Path(args.root)
    try:
        return find_repo_root()
    except FileNotFoundError:
        return Path.cwd()


def _run(args: argparse.Namespace, spec: RegenSpec | None) -> int:
    root = _root(args)
    if args.approve:
        from babregen.ui.agents import approve

        approve(root)
        return 0
    if args.check:
        print(check(root, args.port))
        return 0
    serve(root, args.port, open_browser=not args.no_browser)
    return 0


@position(18)
def register(sub: argparse._SubParsersAction) -> None:
    """Add the ``ui`` command."""
    ui = add_command(
        sub,
        "ui",
        _run,
        needs_spec=False,
        help="the browser interface: choose the pilots, see the units, run the steps",
        description="Serve the interface of this project on 127.0.0.1 and open the "
        "browser. It needs a git repository. Nothing leaves this machine.",
    )
    ui.add_argument(
        "--port",
        type=int,
        default=None,
        metavar="N",
        help="port of the server for this run (default: machine.toml, else 8765); "
        "a port that is taken is an error",
    )
    ui.add_argument(
        "--no-browser",
        action="store_true",
        help="do not open the browser; print the address with the one-time token",
    )
    ui.add_argument(
        "--approve",
        action="store_true",
        help="show each command of regen/agents.toml and approve it, once, in this terminal; "
        "a button runs only an approved command",
    )
    ui.add_argument(
        "--check",
        action="store_true",
        help="load the configuration, print the address and serve nothing",
    )
