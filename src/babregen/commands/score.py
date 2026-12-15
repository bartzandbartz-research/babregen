# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""``babregen score UNIT FILE``: judge a candidate module by ``accept/2``."""

from __future__ import annotations

import argparse
from pathlib import Path

from babregen._tools import DEFAULT_TIMEOUT
from babregen.commands import add_command, position
from babregen.judge import score
from babregen.spec import RegenSpec, resolve_unit

__all__ = ["register"]


def _run(args: argparse.Namespace, spec: RegenSpec) -> int:
    return score(
        spec,
        resolve_unit(spec, args.unit),
        args.candidate,
        base=args.base,
        python=args.python,
        timeout=args.timeout,
        out=args.out,
    )


@position(7)
def register(sub: argparse._SubParsersAction) -> None:
    """Add the ``score`` command."""
    command = add_command(
        sub,
        "score",
        _run,
        help="judge a candidate module for one unit: evaluations, unit tests, dependents",
    )
    command.add_argument("unit", help="unit name or unique suffix, e.g. core.calc")
    command.add_argument("candidate", type=Path, help="the module to judge")
    command.add_argument(
        "--base",
        default="HEAD",
        help="revision whose records, evaluations and consumers are judged against",
    )
    command.add_argument(
        "--timeout",
        type=float,
        default=DEFAULT_TIMEOUT,
        help="seconds each pytest run and each dependent may take, positive and "
        "finite; a slower run is killed and counts as an error",
    )
    command.add_argument(
        "--python", type=Path, default=None, help="interpreter for pytest"
    )
    command.add_argument(
        "--out", type=Path, default=None, help="run directory (default: a temp dir)"
    )
