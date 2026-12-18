# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""``babregen trace RUN``: the steps of one run as a tree, with their seconds."""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from pathlib import Path

from babregen._tools import ConfigurationError
from babregen.commands import add_command, position
from babregen.events import read_events, trace_text

__all__ = ["register"]


def _run(args: argparse.Namespace, spec: object) -> int:
    try:
        events = read_events(args.run)
    except FileNotFoundError as exc:
        raise ConfigurationError(str(exc)) from None
    if args.name:
        events = [found for found in events if found.name in args.name]
    if args.format == "json":
        for found in events:
            print(json.dumps(asdict(found), ensure_ascii=False))
    else:
        print(trace_text(events, depth=args.depth), end="")
    return 0


@position(27)
def register(sub: argparse._SubParsersAction) -> None:
    """Add the ``trace`` command."""
    command = add_command(
        sub,
        "trace",
        _run,
        needs_spec=False,
        help="the steps of one run as a tree, each with its seconds and attributes",
    )
    command.add_argument("run", type=Path, help="a run directory or its events.jsonl")
    command.add_argument(
        "--depth",
        type=int,
        default=None,
        metavar="N",
        help="show only the first N levels of the tree (default: all)",
    )
    command.add_argument(
        "--name",
        action="append",
        default=[],
        metavar="NAME",
        help="show only the events of this name, e.g. session; may be repeated",
    )
    command.add_argument(
        "--format",
        choices=("text", "json"),
        default="text",
        help="text: a tree; json: one event a line (default: text)",
    )
