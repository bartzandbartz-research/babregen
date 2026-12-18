# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""``babregen init [--package NAME] [--source-dir DIR] [--dry-run]``: start a project.

The command drafts ``regen/architecture.toml`` from the source tree. It needs no
``regen/`` tree, and it never overwrites the file.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from babregen.commands import add_command, position
from babregen.commands._output import print_exact
from babregen.start import draft_architecture, next_step, write_architecture

__all__ = ["register"]


def _run(args: argparse.Namespace, spec: object) -> int:
    root = Path(args.root).resolve() if args.root else Path.cwd()
    if args.dry_run:
        print_exact(draft_architecture(root, args.package, args.source_dir))
        return 0
    written = write_architecture(root, args.package, args.source_dir)
    print(f"wrote {written.relative_to(root).as_posix()}")
    print(f"next: {next_step(root).command}")
    return 0


@position(0)
def register(sub: argparse._SubParsersAction) -> None:
    """Add the ``init`` command; it needs no ``regen/`` tree."""
    command = add_command(
        sub,
        "init",
        _run,
        needs_spec=False,
        help="draft regen/architecture.toml from the source tree (never overwrites)",
    )
    command.add_argument(
        "--package",
        metavar="NAME",
        help="the top-level package (default: the only one)",
    )
    command.add_argument(
        "--source-dir",
        metavar="DIR",
        help="the directory that holds the package (default: src, else the root)",
    )
    command.add_argument(
        "--dry-run", action="store_true", help="print the draft instead of writing it"
    )
