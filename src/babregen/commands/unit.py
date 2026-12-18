# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""``babregen unit MODULE [--pace P] [--dry-run]``: draft the record of a module.

The command drafts ``regen/units/<unit>.toml`` from the tree and, if the module has no
evaluation file yet, a first one with a failing test for each public name. It then shows
what the check still reports for the unit.
"""

from __future__ import annotations

import argparse

from babregen._tools import ConfigurationError
from babregen.commands import add_command, position
from babregen.commands._output import print_exact
from babregen.spec import PACES, RegenSpec
from babregen.start import draft_evaluations, write_evaluations
from babregen.write import scaffold_unit, write_unit

__all__ = ["register"]


def _pace(args: argparse.Namespace, spec: RegenSpec) -> str:
    """The pace of the option, or the only pace that the architecture declares."""
    if args.pace is not None:
        return args.pace
    declared = list(spec.architecture.pace_policy)
    if len(declared) == 1:
        return declared[0]
    raise ConfigurationError(
        "the architecture declares several paces; name one with --pace: "
        + ", ".join(declared)
    )


def _run(args: argparse.Namespace, spec: RegenSpec) -> int:
    pace = _pace(args, spec)
    if args.dry_run:
        target, evaluations = draft_evaluations(spec, args.module)
        _, text = scaffold_unit(spec, args.module, pace)
        print_exact(text)
        if not target.exists():
            print(f"\n# {target.relative_to(spec.root).as_posix()} (would be written):")
            print_exact(evaluations)
        return 0
    # The record is drafted first: a module that has a record already is refused
    # before any file is written.
    scaffold_unit(spec, args.module, pace)
    written = write_evaluations(spec, args.module)
    done = write_unit(spec, args.module, pace)
    if written is not None:
        print(f"wrote {written.relative_to(spec.root).as_posix()}")
    print(done.report(spec.root))
    return 0


@position(8)
def register(sub: argparse._SubParsersAction) -> None:
    """Add the ``unit`` command."""
    command = add_command(
        sub,
        "unit",
        _run,
        help="draft regen/units/<unit>.toml and a first evaluation file for a module",
    )
    command.add_argument("module", help="dotted module name, package prefix optional")
    command.add_argument(
        "--pace",
        choices=PACES,
        help="pace of the unit: how much verification a change to it needs "
        "(default: the pace of the architecture if it declares exactly one)",
    )
    command.add_argument(
        "--dry-run",
        action="store_true",
        help="print the drafts instead of writing them",
    )
