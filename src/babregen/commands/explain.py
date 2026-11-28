# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""``babregen explain ID``: what a check means, a wrong and a right fragment, the usual fix."""

from __future__ import annotations

import argparse

from babregen.commands import add_command, position
from babregen.explain import explain_text
from babregen.spec import RegenSpec

__all__ = ["register"]


def _run(args: argparse.Namespace, spec: RegenSpec | None) -> int:
    print(explain_text(args.id), end="")
    return 0


@position(11)
def register(sub: argparse._SubParsersAction) -> None:
    """Add the ``explain`` command; it needs no ``regen/`` tree."""
    command = add_command(
        sub,
        "explain",
        _run,
        needs_spec=False,
        help="explain a check ID: condition, a wrong and a right fragment, the usual fix",
    )
    command.add_argument(
        "id", metavar="ID", help="a check ID such as EVAL03 (any case)"
    )
