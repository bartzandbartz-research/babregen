# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""``babregen add intent UNIT ...``: append one ``[[intent]]`` block to a unit record."""

from __future__ import annotations

import argparse

from babregen.commands import add_command
from babregen.commands._output import print_exact
from babregen.spec import RegenSpec
from babregen.write import add_intent

__all__ = ["register_kind"]


def _run(args: argparse.Namespace, spec: RegenSpec) -> int:
    done = add_intent(
        spec,
        args.unit,
        scope=args.scope,
        invariant=args.invariant,
        reason=args.reason,
        suggestion=args.suggestion,
        observation=args.observation,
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


def register_kind(sub: argparse._SubParsersAction) -> None:
    """Add the ``add intent`` command."""
    command = add_command(
        sub,
        "intent",
        _run,
        help="append one [[intent]] block to the record of a unit",
    )
    command.add_argument("unit", help="unit name or unique suffix, e.g. core.calc")
    command.add_argument(
        "--suggestion",
        default=None,
        metavar="ID",
        help="accept the suggestion record ID of the unit: its prose is the default of "
        "--scope, --invariant and --reason, and the record is marked as accepted",
    )
    command.add_argument(
        "--observation",
        default=None,
        metavar="ID",
        help="the observed evidence record ID of the unit became this item: the record "
        "is marked as promoted and names the item",
    )
    command.add_argument(
        "--scope",
        default=None,
        help="where the requirement applies (required without --suggestion)",
    )
    command.add_argument(
        "--invariant",
        default=None,
        help="what must remain true, whatever the implementation (required without "
        "--suggestion)",
    )
    command.add_argument(
        "--reason",
        default=None,
        help="why the invariant matters (required without --suggestion)",
    )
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
