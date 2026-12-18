# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""``babregen graph [UNIT ...] [--format {json,dot,mermaid}] [-o FILE]``: the record graph."""

from __future__ import annotations

import argparse
from pathlib import Path

from babregen.commands import add_command, position
from babregen.commands._output import write_file
from babregen.graph import build_graph, to_dot, to_json, to_mermaid
from babregen.spec import RegenSpec

__all__ = ["register"]

_WRITERS = {"json": to_json, "dot": to_dot, "mermaid": to_mermaid}


def _run(args: argparse.Namespace, spec: RegenSpec) -> int:
    text = _WRITERS[args.format](build_graph(spec, args.units or None))
    if args.output:
        write_file(args.output, text)
        print(f"wrote {args.output}")
    else:
        print(text, end="")
    return 0


@position(24)
def register(sub: argparse._SubParsersAction) -> None:
    """Add the ``graph`` command."""
    command = add_command(
        sub,
        "graph",
        _run,
        help="the record graph: the nodes behind the bundles, with their hashes",
    )
    command.add_argument(
        "units", nargs="*", metavar="UNIT", help="unit names or suffixes (default: all)"
    )
    command.add_argument(
        "--format",
        choices=sorted(_WRITERS),
        default="json",
        help="json (default), dot for Graphviz, or mermaid",
    )
    command.add_argument(
        "-o",
        "--output",
        type=Path,
        default=None,
        help="write to FILE instead of stdout",
    )
