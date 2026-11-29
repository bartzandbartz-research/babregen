# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""``babregen new-unit MODULE --pace P [--dry-run]``: draft the record of a module."""

from __future__ import annotations

import argparse

from babregen.commands import add_command, position
from babregen.commands._output import print_exact
from babregen.spec import PACES, RegenSpec
from babregen.write import Written, scaffold_unit, write_unit

__all__ = ["register"]


def _run(args: argparse.Namespace, spec: RegenSpec) -> int:
    if args.dry_run:
        _, text = scaffold_unit(spec, args.module, args.pace)
        print_exact(text)
        return 0
    target, findings = write_unit(spec, args.module, args.pace)
    done = Written(
        path=target,
        text=target.read_text(encoding="utf-8"),
        created=True,
        written=True,
        findings=tuple(findings),
        next="write the intent items and evaluations, then run babregen check",
    )
    print(done.report(spec.root))
    return 0


@position(8)
def register(sub: argparse._SubParsersAction) -> None:
    """Add the ``new-unit`` command."""
    command = add_command(
        sub,
        "new-unit",
        _run,
        help="draft regen/units/<unit>.toml for a module from the tree",
    )
    command.add_argument("module", help="dotted module name, package prefix optional")
    command.add_argument(
        "--pace",
        required=True,
        choices=PACES,
        help="pace of the unit: how much verification a change to it needs",
    )
    command.add_argument(
        "--dry-run", action="store_true", help="print the draft instead of writing it"
    )
