# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""``babregen stale [--order] [--format {text,json}]``: the units that are out of date."""

from __future__ import annotations

import argparse
import json

from babregen.commands import add_command, position
from babregen.graph import recorded_nodes, regeneration_order, stale_units
from babregen.spec import RegenSpec

__all__ = ["register"]


def _run(args: argparse.Namespace, spec: RegenSpec) -> int:
    recorded = recorded_nodes(spec)
    stale = stale_units(spec, {name: nodes for name, (_, nodes) in recorded.items()})
    names = [s.unit for s in stale]
    if args.order:
        names = regeneration_order(spec, names)
    by_name = {s.unit: s for s in stale}
    without = sorted(set(spec.units) - set(recorded))
    if args.format == "json":
        document = {
            "format": 1,
            "stale": [
                {
                    "unit": name,
                    "run": recorded[name][0],
                    "changes": [
                        {"node": node, "state": state}
                        for node, state in by_name[name].changes
                    ],
                }
                for name in names
            ],
            "current": sorted(set(recorded) - set(names)),
            "no_run": without,
        }
        print(json.dumps(document, indent=2))
        return 0
    for name in names:
        print(f"{name}  (newest run: {recorded[name][0]})")
        for node, state in by_name[name].changes:
            print(f"  {state}: {node}")
    print(
        f"stale: {len(names)}, current: {len(recorded) - len(names)}, "
        f"no run with node hashes: {len(without)}"
    )
    return 0


@position(26)
def register(sub: argparse._SubParsersAction) -> None:
    """Add the ``stale`` command."""
    command = add_command(
        sub,
        "stale",
        _run,
        help="the units whose records, contracts or module changed since their newest run",
    )
    command.add_argument(
        "--order",
        action="store_true",
        help="list the stale units in the order in which to regenerate them",
    )
    command.add_argument(
        "--format",
        choices=["text", "json"],
        default="text",
        help="text (default) or one JSON document",
    )
