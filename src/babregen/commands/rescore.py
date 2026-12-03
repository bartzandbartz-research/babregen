# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""``babregen rescore DIR``: score the final candidate of every archived run again."""

from __future__ import annotations

import argparse
from pathlib import Path

from babregen.commands import add_command, position
from babregen.judge import rescore
from babregen.spec import RegenSpec

__all__ = ["register"]


def _run(args: argparse.Namespace, spec: RegenSpec) -> int:
    return rescore(spec, args.dir, python=args.python, out=args.out)


@position(19)
def register(sub: argparse._SubParsersAction) -> None:
    """Add the ``rescore`` command."""
    command = add_command(
        sub,
        "rescore",
        _run,
        help="score the final candidate of every archived run again and compare the verdicts",
    )
    command.add_argument(
        "dir",
        type=Path,
        help="a run directory, or the directory that holds the run directories",
    )
    command.add_argument(
        "--python", type=Path, default=None, help="interpreter for pytest"
    )
    command.add_argument(
        "--out",
        type=Path,
        default=None,
        help="keep the rescored runs below this directory, one directory for each run "
        "(default: keep nothing)",
    )
