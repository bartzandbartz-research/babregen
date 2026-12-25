# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""``babregen runs DIR [--replies]``: the run directories below DIR as one JSON document."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from babregen.commands import add_command, position
from babregen.decide.runs import runs_document
from babregen.spec import RegenSpec

__all__ = ["register"]


def _run(args: argparse.Namespace, spec: RegenSpec | None) -> int:
    document = runs_document(args.dir, replies=args.replies)
    print(json.dumps(document, indent=2, ensure_ascii=False))
    return 0


@position(29)
def register(sub: argparse._SubParsersAction) -> None:
    """Add the ``runs`` command."""
    command = add_command(
        sub,
        "runs",
        _run,
        needs_spec=False,
        help="the run records below a directory and their attempts, as one JSON document",
    )
    command.add_argument(
        "dir",
        type=Path,
        metavar="DIR",
        help="a directory whose subdirectories with a run.toml are the runs",
    )
    command.add_argument(
        "--replies",
        action="store_true",
        help="add the replies of the sessions of each run",
    )
