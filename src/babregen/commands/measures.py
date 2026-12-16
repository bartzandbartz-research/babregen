# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""``babregen measures``: pace, intent coverage and specification size."""

from __future__ import annotations

import argparse
import json

from babregen.commands import add_command, position
from babregen.measures import measures_document, measures_table
from babregen.spec import RegenSpec

__all__ = ["register"]


def _run(args: argparse.Namespace, spec: RegenSpec) -> int:
    if args.format == "json":
        print(json.dumps(measures_document(spec), indent=2))
    else:
        print(measures_table(spec))
    return 0


@position(5)
def register(sub: argparse._SubParsersAction) -> None:
    """Add the ``measures`` command."""
    command = add_command(
        sub,
        "measures",
        _run,
        help="pace, intent coverage and specification size of every unit",
    )
    command.add_argument(
        "--format",
        choices=["text", "json"],
        default="text",
        help="text (default) prints a table, json prints one document",
    )
