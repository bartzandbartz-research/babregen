# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""``babregen add evidence UNIT [INTENT-ID] ...``: create ``regen/evidence/ID.toml``."""

from __future__ import annotations

import argparse
from datetime import date

from babregen.commands import add_command
from babregen.commands._output import print_exact
from babregen.spec import RegenSpec
from babregen.write import add_evidence

__all__ = ["register_kind"]


def _iso_date(text: str) -> date:
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise argparse.ArgumentTypeError(
            f"{text!r} is not a date (YYYY-MM-DD)"
        ) from None


def _run(args: argparse.Namespace, spec: RegenSpec) -> int:
    done = add_evidence(
        spec,
        args.unit,
        args.intent,
        origin=args.origin,
        statement=args.statement,
        observed_on=args.date,
        review_after=args.review_after,
        evidence_id=args.id,
        dry_run=args.dry_run,
    )
    if args.dry_run:
        print_exact(done.text)
    else:
        print(done.report(spec.root))
    return 0


def register_kind(sub: argparse._SubParsersAction) -> None:
    """Add the ``add evidence`` command."""
    command = add_command(
        sub,
        "evidence",
        _run,
        help="create regen/evidence/ID.toml: one observation about a unit and, when "
        "one states the behaviour, about an intent item (never overwrites)",
    )
    command.add_argument("unit", help="unit name or unique suffix, e.g. core.calc")
    command.add_argument(
        "intent",
        metavar="INTENT-ID",
        nargs="?",
        default=None,
        help="id of the intent item, e.g. C-1; left out when no intent item states "
        "the behaviour that was observed",
    )
    command.add_argument(
        "--origin",
        required=True,
        help="where the observation comes from: an incident, a log, a report of a user",
    )
    command.add_argument("--statement", required=True, help="what was observed")
    command.add_argument(
        "--date",
        type=_iso_date,
        default=None,
        metavar="YYYY-MM-DD",
        help="date of the observation (default: today, UTC)",
    )
    command.add_argument(
        "--review-after",
        type=_iso_date,
        default=None,
        metavar="YYYY-MM-DD",
        help="date after which the check reports an observed record as due",
    )
    command.add_argument(
        "--id",
        default=None,
        metavar="ID",
        help="the file name without .toml (default: the date, the unit and, when "
        "given, the intent id)",
    )
    command.add_argument(
        "--dry-run",
        action="store_true",
        help="print the text that would be created and write nothing",
    )
