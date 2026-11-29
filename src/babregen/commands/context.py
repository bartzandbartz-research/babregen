# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""``babregen context UNIT [-o FILE]``: the regeneration bundle of one unit."""

from __future__ import annotations

import argparse
from pathlib import Path

from babregen.commands import add_command, position
from babregen.commands._output import write_file
from babregen.context import build_context
from babregen.spec import RegenSpec

__all__ = ["register"]


def _run(args: argparse.Namespace, spec: RegenSpec) -> int:
    bundle = build_context(spec, args.unit)
    if args.output:
        write_file(args.output, bundle)
        print(f"wrote {args.output}")
    else:
        print(bundle, end="")
    return 0


@position(3)
def register(sub: argparse._SubParsersAction) -> None:
    """Add the ``context`` command."""
    command = add_command(
        sub, "context", _run, help="write the regeneration bundle of one unit"
    )
    command.add_argument("unit", help="unit name or unique suffix, e.g. core.calc")
    command.add_argument(
        "-o",
        "--output",
        type=Path,
        default=None,
        help="write to FILE instead of stdout",
    )
