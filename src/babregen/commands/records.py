# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""``babregen records [--collect]``: the records as one JSON document.

The document holds the architecture file, the unit records and the decision records as
their files state them, with the facts that follow from them: the module of a unit and its
functions, the clauses of a decision text, and what an author typed. With ``--collect`` it
also holds the number of durable evaluations that pytest collects in each evaluation file.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from babregen.commands import add_command, position
from babregen.jsonout import records_document
from babregen.judge import collect_evaluations
from babregen.spec import RegenSpec

__all__ = ["register"]


def _run(args: argparse.Namespace, spec: RegenSpec) -> int:
    document = records_document(spec)
    if args.collect:
        files = sorted({f for unit in spec.units.values() for f in unit.evaluations})
        document["evaluations"] = collect_evaluations(
            spec.root, files, Path(sys.executable), spec.architecture.source_dir
        )
    print(json.dumps(document, indent=2, ensure_ascii=False))
    return 0


@position(28)
def register(sub: argparse._SubParsersAction) -> None:
    """Add the ``records`` command."""
    command = add_command(
        sub,
        "records",
        _run,
        help="the records and the facts that follow from them, as one JSON document",
    )
    command.add_argument(
        "--collect",
        action="store_true",
        help="add ``evaluations``: the durable evaluations that pytest collects in each "
        "evaluation file (starts pytest once)",
    )
