# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""``babregen add-intent UNIT ...``: append one ``[[intent]]`` block to a unit record."""

from __future__ import annotations

import argparse

from babregen.commands import add_command, position
from babregen.commands._output import print_exact
from babregen.spec import RegenSpec
from babregen.write import add_intent

__all__ = ["register"]


def _run(args: argparse.Namespace, spec: RegenSpec) -> int:
    done = add_intent(
        spec,
        args.unit,
        scope=args.scope,
        invariant=args.invariant,
        reason=args.reason,
        item_id=args.id,
        evaluations=args.evaluation,
        decisions=args.decision,
        dry_run=args.dry_run,
    )
    if args.dry_run:
        print_exact(done.text)
    else:
        print(done.report(spec.root))
    return 0


@position(14)
def register(sub: argparse._SubParsersAction) -> None:
    """Add the ``add-intent`` command."""
    command = add_command(
        sub,
        "add-intent",
        _run,
        help="append one [[intent]] block to the record of a unit",
    )
    command.add_argument("unit", help="unit name or unique suffix, e.g. core.calc")
    command.add_argument("--scope", required=True, help="where the requirement applies")
    command.add_argument(
        "--invariant",
        required=True,
        help="what must remain true, whatever the implementation",
    )
    command.add_argument("--reason", required=True, help="why the invariant matters")
    command.add_argument(
        "--id",
        default=None,
        metavar="ID",
        help="id of the item (default: the dominant PREFIX- of the unit plus the next number)",
    )
    command.add_argument(
        "--evaluation",
        action="append",
        default=[],
        metavar="NAME",
        help="a test function in the evaluation files of the unit (repeatable)",
    )
    command.add_argument(
        "--decision",
        action="append",
        default=[],
        metavar="ID",
        help="id of a decision record behind the item (repeatable)",
    )
    command.add_argument(
        "--dry-run",
        action="store_true",
        help="print the text that would be appended and write nothing",
    )
