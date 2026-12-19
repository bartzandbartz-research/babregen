# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""``babregen coding start | check | page | intake | report``: code why rejected runs failed.

One command with five subcommands. ``start DIR RUN...`` opens a review directory below
``regen/runs/`` for the rejected runs, ``check DIR [RUN]`` checks proposals and answers,
``page DIR`` writes the offline page of the next stage (``coding-own.html``, then
``coding-final.html``), ``intake DIR FILE`` takes the downloaded answers of that stage
in (``answers-own.toml``, ``answers-final.toml``) and ``report DIR`` prints what the
answers say: the categories per unit, the answers of every run in their order and the
change that each category asks for. Exit code 0 on success, 1 when checked content fails (printed as
``path:line: message``), 2 for an error of the input (a stage out of turn, a missing file,
a target that exists).
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from babregen.commands import add_command, position
from babregen.commands._study import after_machine_part
from babregen.review import coding, results
from babregen.spec import RegenSpec

__all__ = ["register"]


def _report(problems: list[coding.Problem]) -> int:
    for problem in problems:
        print(problem.format())
    return 1 if problems else 0


def _start(args: argparse.Namespace, spec: RegenSpec) -> int:
    after_machine_part(spec, args.dir, "coding")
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
    done, problems = coding.page(spec.root, args.dir, args.rater)
    if done is not None:
        where = done.path.relative_to(spec.root.resolve()).as_posix()
        print(f"wrote {where} (stage {done.stage}, {done.size} bytes)")
    return _report(problems)


def _intake(args: argparse.Namespace, spec: RegenSpec) -> int:
    problems, taken = coding.intake(spec.root, args.dir, args.file)
    if taken is not None:
        if taken.summary:
            print(taken.summary)
        else:
            print(f"took in {taken.path.name}: {taken.runs} answers")
        print(f"wrote {taken.path.relative_to(spec.root.resolve()).as_posix()}")
        print(
            f"next: commit {taken.path.name}, then run `babregen coding page`"
            if taken.stage == "own"
            else f"next: commit {taken.path.name}"
        )
    return _report(problems)


def _results(args: argparse.Namespace, spec: RegenSpec) -> int:
    if args.format == "json":
        document = results.coding_document(spec.root, args.dir)
        print(json.dumps(document, indent=2, ensure_ascii=False))
        return 0
    print(results.coding_report(spec.root, args.dir))
    compared = coding.proposal_comparison(spec.root, args.dir)
    if compared:
        print()
        print("answers and proposals")
        print(compared)
        print(
            "followed: the final category is that of the proposal; matched: the own "
            "category was that of the proposal; a proposal whose file does not have "
            "the hash that the final answer records shows `-`"
        )
    return 0


def _run(args: argparse.Namespace, spec: RegenSpec) -> int:
    return args.action(args, spec)


@position(16)
def register(sub: argparse._SubParsersAction) -> None:
    """Add the ``coding`` command with its five subcommands."""
    command = add_command(
        sub,
        "coding",
        _run,
        help="code why rejected runs failed, on an offline page: start, check, page, intake, report",
    )
    parts = command.add_subparsers(
        dest="coding_command",
        required=True,
        metavar="STEP",
        help="start, check, page, intake or report",
    )

    start = parts.add_parser(
        "start", help="open a review directory for rejected runs and write the briefs"
    )
    start.set_defaults(action=_start)
    start.add_argument(
        "dir", type=Path, help="the new review directory, below regen/runs/"
    )
    start.add_argument(
        "runs",
        nargs="*",
        metavar="RUN",
        type=Path,
        help="directories of rejected runs, at least one, in the order of the page",
    )

    check = parts.add_parser(
        "check",
        help="check proposals (every quote against its file), the pages and the answers",
    )
    check.set_defaults(action=_check)
    check.add_argument("dir", type=Path, help="the review directory")
    check.add_argument(
        "run", nargs="?", default=None, help="only the proposal of this run"
    )

    page = parts.add_parser(
        "page",
        help="write the page of the next stage: coding-own.html, then coding-final.html",
    )
    page.set_defaults(action=_page)
    page.add_argument("dir", type=Path, help="the review directory")
    page.add_argument(
        "--rater",
        metavar="NAME",
        default=None,
        help='the name that the field "Your name" of the page starts with (still editable)',
    )

    intake = parts.add_parser(
        "intake",
        help="take the downloaded answers of the next stage in as answers-<stage>.toml",
    )
    intake.set_defaults(action=_intake)
    intake.add_argument("dir", type=Path, help="the review directory")
    intake.add_argument(
        "file", type=Path, help="the downloaded coding-<stage>-<hash8>.toml"
    )

    report = parts.add_parser(
        "report",
        help="print what the answers say and the change that each category asks for",
    )
    report.set_defaults(action=_results)
    report.add_argument("dir", type=Path, help="the review directory")
    report.add_argument(
        "--format",
        choices=("text", "json"),
        default="text",
        help="text (default), or json: the coding as one document, at every stage",
    )
