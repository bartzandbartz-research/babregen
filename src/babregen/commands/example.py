# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""``babregen example {architecture,unit,decision}``: one complete, commented record."""

from __future__ import annotations

import argparse

from babregen.commands import add_command, position
from babregen.explain import EXAMPLES, TEMPLATES, example_text
from babregen.spec import RegenSpec

__all__ = ["register"]


def _run(args: argparse.Namespace, spec: RegenSpec | None) -> int:
    print(example_text(args.kind), end="")
    return 0


@position(12)
def register(sub: argparse._SubParsersAction) -> None:
    """Add the ``example`` command; it needs no ``regen/`` tree."""
    command = add_command(
        sub,
        "example",
        _run,
        needs_spec=False,
        help="print one complete, valid, commented record of a kind",
    )
    command.add_argument(
        "kind",
        choices=sorted({**EXAMPLES, **TEMPLATES}),
        help="the kind of record to show an example of",
    )
