# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""``babregen next``: what to do next in this project, with the command for it.

The command reads the state of the project: the architecture file, the unit records, the
check and the runs. It needs no ``regen/`` tree, writes nothing and exits 0.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from babregen.commands import add_command, position
from babregen.spec import SpecError, find_repo_root
from babregen.start import next_step

__all__ = ["register"]


def _run(args: argparse.Namespace, spec: object) -> int:
    if args.root:
        root = Path(args.root).resolve()
    else:
        try:
            root = find_repo_root()
        except (SpecError, FileNotFoundError):
            root = Path.cwd()
    step = next_step(root)
    print(step.why)
    print(f"next: {step.command}" if step.command else "next: nothing to do")
    return 0


@position(1)
def register(sub: argparse._SubParsersAction) -> None:
    """Add the ``next`` command; it needs no ``regen/`` tree."""
    add_command(
        sub,
        "next",
        _run,
        needs_spec=False,
        help="what to do next in this project, with the command for it",
    )
