# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""``babregen deletion-test UNIT``: blast radius and knowledge gaps of one unit."""

from __future__ import annotations

import argparse

from babregen.commands import add_command, position
from babregen.reports import deletion_test
from babregen.spec import RegenSpec

__all__ = ["register"]


def _run(args: argparse.Namespace, spec: RegenSpec) -> int:
    result = deletion_test(spec, args.unit)
    print(result.markdown)
    return 0 if result.regenerable else 1


@position(2)
def register(sub: argparse._SubParsersAction) -> None:
    """Add the ``deletion-test`` command."""
    command = add_command(
        sub,
        "deletion-test",
        _run,
        help="blast radius and knowledge gaps of one unit",
    )
    command.add_argument("unit", help="unit name or unique suffix, e.g. core.calc")
