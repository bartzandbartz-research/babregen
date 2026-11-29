# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""``babregen schema {architecture,unit,decision} [-o FILE]``: the JSON Schema of a record kind."""

from __future__ import annotations

import argparse
from pathlib import Path

from babregen.commands import add_command, position
from babregen.commands._output import write_file
from babregen.schema import schema_text
from babregen.spec import FIELDS, RegenSpec

__all__ = ["register"]


def _run(args: argparse.Namespace, spec: RegenSpec | None) -> int:
    text = schema_text(args.kind)
    if args.output:
        write_file(args.output, text)
        print(f"wrote {args.output}")
    else:
        print(text, end="")
    return 0


@position(10)
def register(sub: argparse._SubParsersAction) -> None:
    """Add the ``schema`` command; it needs no ``regen/`` tree."""
    command = add_command(
        sub,
        "schema",
        _run,
        needs_spec=False,
        help="print the JSON Schema of a record kind (for editors)",
    )
    command.add_argument(
        "kind", choices=sorted(FIELDS), help="the kind of record to print the schema of"
    )
    command.add_argument(
        "-o",
        "--output",
        type=Path,
        default=None,
        help="write to FILE instead of stdout",
    )
