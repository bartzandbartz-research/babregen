# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""``babregen new-decision ID ...``: create ``regen/decisions/ID.toml``."""

from __future__ import annotations

import argparse
from datetime import date

from babregen.commands import add_command, position
from babregen.commands._output import print_exact
from babregen.spec import DECISION_STATUSES, RegenSpec, SpecError
from babregen.write import new_decision

__all__ = ["register"]


def _iso_date(text: str) -> date:
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise argparse.ArgumentTypeError(
            f"{text!r} is not a date (YYYY-MM-DD)"
        ) from None


def _run(args: argparse.Namespace, spec: RegenSpec) -> int:
    if len(args.alternative) != len(args.rejected_because):
        raise SpecError(
            f"{len(args.alternative)} --alternative but {len(args.rejected_because)} "
            "--rejected-because: give one reason for each rejected option"
        )
    done = new_decision(
        spec,
        args.id,
        title=args.title,
        driver=args.driver,
        decision=args.decision,
        approved_by=args.approved_by,
        decided_on=args.date,
        status=args.status,
        review_after=args.review_after,
        evidence=args.evidence,
        assumes=args.assumes,
        alternatives=list(zip(args.alternative, args.rejected_because, strict=True)),
        cite=args.cite,
        dry_run=args.dry_run,
    )
    if args.dry_run:
        print_exact(done.text)
    else:
        print(done.report(spec.root))
    return 0


@position(13)
def register(sub: argparse._SubParsersAction) -> None:
    """Add the ``new-decision`` command."""
    command = add_command(
        sub,
        "new-decision",
        _run,
        help="create regen/decisions/ID.toml from the options (never overwrites)",
    )
    command.add_argument(
        "id", metavar="ID", help="decision id: the file name without .toml"
    )
    command.add_argument("--title", required=True, help="what was decided, in one line")
    command.add_argument("--driver", required=True, help="what forced the decision")
    command.add_argument(
        "--decision", required=True, help="what was decided, and what it protects"
    )
    command.add_argument(
        "--approved-by", required=True, metavar="NAME", help="who stands behind it"
    )
    command.add_argument(
        "--date",
        type=_iso_date,
        default=None,
        metavar="YYYY-MM-DD",
        help="date of the decision (default: today, UTC)",
    )
    command.add_argument(
        "--status",
        choices=DECISION_STATUSES,
        default="active",
        help="status of the record (default: %(default)s)",
    )
    command.add_argument(
        "--review-after",
        type=_iso_date,
        default=None,
        metavar="YYYY-MM-DD",
        help="date after which the check reports the record as due for review",
    )
    command.add_argument(
        "--evidence",
        action="append",
        default=[],
        metavar="REF",
        help="file:PATH (must exist), commit:SHA, KB:ENTRY or url:URL (repeatable)",
    )
    command.add_argument(
        "--assumes",
        action="append",
        default=[],
        metavar="TEXT",
        help="a condition the decision rests on (repeatable)",
    )
    command.add_argument(
        "--alternative",
        action="append",
        default=[],
        metavar="OPTION",
        help="a rejected option; pair each with --rejected-because (repeatable)",
    )
    command.add_argument(
        "--rejected-because",
        action="append",
        default=[],
        metavar="TEXT",
        help="why the option before it lost (repeatable)",
    )
    command.add_argument(
        "--cite",
        action="store_true",
        help="also add the id to `decisions` of regen/architecture.toml, which cites the "
        "record for the whole package (the list must be written on one line)",
    )
    command.add_argument(
        "--dry-run",
        action="store_true",
        help="print the text that would be created and write nothing",
    )
