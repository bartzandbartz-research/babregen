# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""``babregen redraft [UNIT ...] [--at COMMIT] [--format {text,json}]``: the draft against the record."""

from __future__ import annotations

import argparse
import json

from babregen.commands import add_command, position
from babregen.redraft import redraft, redraft_commit, redraft_document, redraft_table
from babregen.spec import RegenSpec, find_repo_root

__all__ = ["register"]


def _run(args: argparse.Namespace, spec: RegenSpec | None) -> int:
    # The records of the commit are compared, not those of the working tree, so the
    # command needs only the root and loads no spec of the working tree.
    root = find_repo_root(args.root)
    rows = redraft(root, args.units, args.at)
    if args.format == "json":
        commit = rows[0].commit if rows else redraft_commit(root, args.at)
        print(json.dumps(redraft_document(commit, rows), indent=2))
    else:
        print(redraft_table(rows))
    return 0


@position(23)
def register(sub: argparse._SubParsersAction) -> None:
    """Add the ``redraft`` command."""
    command = add_command(
        sub,
        "redraft",
        _run,
        needs_spec=False,
        help="compare the draft of new-unit with the unit records of a commit",
        description="For each unit, draft its record again in a temporary worktree of a "
        "commit and compare the draft with the record that the commit holds. The working "
        "tree is not changed. No model runs.",
    )
    command.add_argument(
        "units",
        nargs="*",
        metavar="UNIT",
        help="unit name or unique suffix (default: every unit of the commit)",
    )
    command.add_argument(
        "--at",
        default="HEAD",
        metavar="COMMIT",
        help="commit whose records are compared (default: %(default)s)",
    )
    command.add_argument(
        "--format",
        choices=["text", "json"],
        default="text",
        help="text (default) prints a table, json prints one document",
    )
