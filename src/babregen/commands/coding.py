# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""``babregen coding start | check | page | intake``: code why rejected runs failed.

One command with four subcommands. ``start DIR RUN...`` opens a review directory below
``regen/runs/`` for the rejected runs, ``check DIR [RUN]`` checks proposals and answers,
``page DIR`` writes the offline page ``coding.html`` and ``intake DIR FILE`` takes the
downloaded answers in. Exit code 0 on success, 1 when checked content fails (printed as
``path:line: message``), 2 for an error of the input (a stage out of turn, a missing file,
a target that exists).
"""

from __future__ import annotations

import argparse
from pathlib import Path

from babregen.commands import add_command, position
from babregen.review import coding
from babregen.spec import RegenSpec

__all__ = ["register"]


def _report(problems: list[coding.Problem]) -> int:
    for problem in problems:
        print(problem.format())
    return 1 if problems else 0


def _start(args: argparse.Namespace, spec: RegenSpec) -> int:
    for name in coding.start(spec.root, args.dir, args.runs):
        print(f"wrote {name}")
    return 0


def _check(args: argparse.Namespace, spec: RegenSpec) -> int:
    notes: list[str] = []
    problems = coding.check(spec.root, args.dir, args.run, notes=notes)
    for note in notes:
        print(f"note: {note}")
    if not problems:
        print("ok")
    return _report(problems)


def _page(args: argparse.Namespace, spec: RegenSpec) -> int:
    target, problems = coding.page(spec.root, args.dir)
    if target is not None:
        print(f"wrote {target.relative_to(spec.root.resolve()).as_posix()}")
    return _report(problems)


def _intake(args: argparse.Namespace, spec: RegenSpec) -> int:
    problems, summary = coding.intake(spec.root, args.dir, args.file)
    if not problems:
        print(summary)
        print(f"wrote {args.dir}/{coding.ANSWERS}")
    return _report(problems)


def _run(args: argparse.Namespace, spec: RegenSpec) -> int:
    return args.action(args, spec)


@position(16)
def register(sub: argparse._SubParsersAction) -> None:
    """Add the ``coding`` command with its four subcommands."""
    command = add_command(
        sub,
        "coding",
        _run,
        help="code why rejected runs failed, on an offline page: start, check, page, intake",
    )
    parts = command.add_subparsers(
        dest="coding_command",
        required=True,
        metavar="STEP",
        help="start, check, page or intake",
    )

    start = parts.add_parser(
        "start", help="open a review directory for rejected runs and write the briefs"
    )
    start.set_defaults(action=_start)
    start.add_argument(
        "dir", type=Path, help="the new review directory, below regen/runs/"
    )
    start.add_argument(
        "runs", nargs="+", type=Path, help="run directories, in the order of the page"
    )

    check = parts.add_parser(
        "check", help="check proposals (every quote against its file) and the answers"
    )
    check.set_defaults(action=_check)
    check.add_argument("dir", type=Path, help="the review directory")
    check.add_argument(
        "run", nargs="?", default=None, help="only the proposal of this run"
    )

    page = parts.add_parser("page", help="write coding.html from the checked proposals")
    page.set_defaults(action=_page)
    page.add_argument("dir", type=Path, help="the review directory")

    intake = parts.add_parser(
        "intake", help="take the downloaded answers file in as answers.toml"
    )
    intake.set_defaults(action=_intake)
    intake.add_argument("dir", type=Path, help="the review directory")
    intake.add_argument("file", type=Path, help="the downloaded coding-<hash8>.toml")
