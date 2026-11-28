# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""``babregen add-consumer UNIT REF``: append one ``[[consumers]]`` block to a unit record."""

from __future__ import annotations

import argparse

from babregen.commands import add_command, position
from babregen.commands._output import print_exact
from babregen.spec import CONSUMER_KINDS, RegenSpec
from babregen.write import add_consumer

__all__ = ["register"]


def _run(args: argparse.Namespace, spec: RegenSpec) -> int:
    done = add_consumer(
        spec,
        args.unit,
        args.ref,
        kind=args.kind,
        note=args.note,
        dry_run=args.dry_run,
    )
    if args.dry_run:
        print_exact(done.text)
    else:
        print(done.report(spec.root))
    return 0


@position(15)
def register(sub: argparse._SubParsersAction) -> None:
    """Add the ``add-consumer`` command."""
    command = add_command(
        sub,
        "add-consumer",
        _run,
        help="append one [[consumers]] block to the record of a unit",
    )
    command.add_argument("unit", help="unit name or unique suffix, e.g. core.calc")
    command.add_argument(
        "ref",
        metavar="REF",
        help="a repository path, or free text for an external consumer",
    )
    command.add_argument(
        "--kind",
        choices=CONSUMER_KINDS,
        default=None,
        help="default: doc for a file that is not Python, test below tests, else code",
    )
    command.add_argument(
        "--note", default="", metavar="TEXT", help="what the consumer relies on"
    )
    command.add_argument(
        "--dry-run",
        action="store_true",
        help="print the text that would be appended and write nothing",
    )
