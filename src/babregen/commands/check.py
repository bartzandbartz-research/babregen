# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""``babregen check [--strict] [--compact] [--measures] [--format {text,json}]``.

The static check, and on request two more sections of the same result: the compaction
candidates and the measures of every unit.
"""

from __future__ import annotations

import argparse
import json

from babregen.checks import exit_code, run_checks, summary_line
from babregen.commands import add_command, position
from babregen.compact import compaction_report, compaction_summary
from babregen.jsonout import check_document
from babregen.measures import measures_document, measures_table
from babregen.spec import RegenSpec

__all__ = ["register"]


def _run(args: argparse.Namespace, spec: RegenSpec) -> int:
    findings = run_checks(spec)
    if args.format == "json":
        # ASCII only (every other character escaped), so that stdout cannot fail on the
        # encoding of the terminal or the pipe.
        document = dict(check_document(spec, findings))
        if args.compact:
            document["compact"] = [found.format() for found in compaction_report(spec)]
        if args.measures:
            document["measures"] = measures_document(spec)
        print(json.dumps(document, indent=2))
    else:
        for finding in findings:
            print(finding.format())
        print(summary_line(spec, findings))
        if any((spec.root / "regen" / "suggestions").glob("*")):
            print(
                "The files in regen/suggestions/ were read by babregen 3 and are no "
                "longer read; you can delete them."
            )
        if args.compact:
            candidates = compaction_report(spec)
            print("\ncompaction candidates:")
            for candidate in candidates:
                print(candidate.format())
            print(compaction_summary(candidates))
        if args.measures:
            print("\nmeasures:")
            print(measures_table(spec))
    return exit_code(findings, args.strict)


@position(1)
def register(sub: argparse._SubParsersAction) -> None:
    """Add the ``check`` command."""
    check = add_command(
        sub, "check", _run, help="validate regen/ against the source tree"
    )
    check.add_argument("--strict", action="store_true", help="fail on warnings as well")
    check.add_argument(
        "--compact",
        action="store_true",
        help="add the compaction candidates: what the records carry that nothing "
        "needs any more",
    )
    check.add_argument(
        "--measures",
        action="store_true",
        help="add the pace, the intent coverage and the specification size of every unit",
    )
    check.add_argument(
        "--format",
        choices=["text", "json"],
        default="text",
        help="text (default) prints one line per finding; json prints one document",
    )
