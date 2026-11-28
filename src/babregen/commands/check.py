# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""``babregen check [--strict] [--format {text,json}]``: the static check."""

from __future__ import annotations

import argparse
import json

from babregen.checks import exit_code, run_checks, summary_line
from babregen.commands import add_command, position
from babregen.jsonout import check_document
from babregen.spec import RegenSpec

__all__ = ["register"]


def _run(args: argparse.Namespace, spec: RegenSpec) -> int:
    findings = run_checks(spec)
    if args.format == "json":
        # ASCII only (every other character escaped), so that stdout cannot fail on the
        # encoding of the terminal or the pipe.
        print(json.dumps(check_document(spec, findings), indent=2))
    else:
        for finding in findings:
            print(finding.format())
        print(summary_line(spec, findings))
    return exit_code(findings, args.strict)


@position(1)
def register(sub: argparse._SubParsersAction) -> None:
    """Add the ``check`` command."""
    check = add_command(
        sub, "check", _run, help="validate regen/ against the source tree"
    )
    check.add_argument("--strict", action="store_true", help="fail on warnings as well")
    check.add_argument(
        "--format",
        choices=["text", "json"],
        default="text",
        help="text (default) prints one line per finding; json prints one document",
    )
