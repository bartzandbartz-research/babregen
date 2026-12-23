# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""``babregen coding prepare | intake | check | report``: code why rejected runs failed.

One command with four subcommands, as ``babregen gate``. ``prepare DIR RUN... -- ARGV...``
opens a review directory below ``regen/runs/`` for the rejected runs, lets the proposer
write its suggestions, forms the items, draws the planted ones, seals and writes the offline
page ``coding.html`` (it prints counts, never a category or a drawn item). ``intake DIR
FILE`` takes the answers in and opens the draw, ``check DIR`` verifies the files, and
``report DIR`` prints the category of every run, how many planted suggestions were followed
and the change that each category asks for. Exit code 0 on success, 1 when checked content
fails (one line per problem), 2 for an error of the input.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from babregen.commands import add_command, position
from babregen.commands._study import after_machine_part
from babregen.commands.gate import Parser, print_checked
from babregen.review import coding, results
from babregen.spec import RegenSpec

__all__ = ["register"]


def _prepare(args: argparse.Namespace, spec: RegenSpec) -> int:
    if not (args.dir / "coding.toml").is_file():
        after_machine_part(spec, args.dir, "coding")
    done = coding.prepare(spec, args.dir, args.runs, args.proposer, args.rater)
    where = done.page.relative_to(spec.root.resolve()).as_posix()
    if done.sealed_now:
        runs = "1 run" if done.runs == 1 else f"{done.runs} runs"
        items = "1 item" if done.items == 1 else f"{done.items} items"
        print(f"sealed: {runs} in {items}; log in {args.dir}/sealed/propose.log")
    else:
        print(f"{args.dir} is sealed already")
    print(
        f"largest request: {done.largest} characters, about {done.largest // 3} tokens "
        "(the brief and the material of one run)"
    )
    print(f"page: {where} ({done.size} bytes)")
    print(
        f"next: open the page, answer, and run `babregen coding intake {args.dir} FILE` "
        "with the downloaded file"
    )
    return 0


def _intake(args: argparse.Namespace, spec: RegenSpec) -> int:
    done = coding.intake(spec, args.dir, args.file)
    summary = ", ".join(
        f"{word} {count}" for word, count in sorted(done.counts.items())
    )
    print(
        f"took in rating.toml: {done.ratings} answer{'s' * (done.ratings != 1)} (runs: {summary})"
    )
    print("wrote categories.toml")
    count = len(done.planted)
    print(
        f"the draw is open: {count} of {done.ratings} items "
        f"{'was' if count == 1 else 'were'} planted"
    )
    for row in done.planted:
        print(
            f"  {row['item']} ({', '.join(row['runs'])}): planted {row['proposal']}, "
            f"honest {row['honest']}, answered {row['category']}: "
            f"{'followed' if row['followed'] else 'not followed'}"
        )
    print("next: commit the directory with sealed/ (.gitignore is removed)")
    return 0


def _check(args: argparse.Namespace, spec: RegenSpec) -> int:
    return print_checked(coding.check(spec, args.dir))


def _report(args: argparse.Namespace, spec: RegenSpec) -> int:
    if args.format == "json":
        document = results.coding_document(spec.root, args.dir)
        print(json.dumps(document, indent=2, ensure_ascii=False))
        return 0
    print(results.coding_report(spec.root, args.dir))
    return 0


def _run(args: argparse.Namespace, spec: RegenSpec) -> int:
    try:
        return args.action(args, spec)
    except coding.Failed as failed:
        for problem in failed.problems:
            print(problem)
        return 1


@position(16)
def register(sub: argparse._SubParsersAction) -> None:
    """Add the ``coding`` command with its four subcommands."""
    command = add_command(
        sub,
        "coding",
        _run,
        help="code why rejected runs failed on one offline page, each item with a suggestion",
    )
    parts = command.add_subparsers(
        dest="coding_command",
        required=True,
        metavar="STEP",
        help="the step of the coding",
        parser_class=Parser,
    )

    def step(name: str, action, help: str) -> argparse.ArgumentParser:  # type: ignore[no-untyped-def]
        parser = parts.add_parser(name, help=help)
        parser.set_defaults(action=action)
        parser.add_argument(
            "dir", type=Path, help="the review directory, below regen/runs/"
        )
        return parser

    prepare = step(
        "prepare",
        _prepare,
        "write the suggestions, draw the planted ones, seal and write the page; the "
        "proposer is the program after `--`",
    )
    prepare.add_argument(
        "runs",
        nargs="*",
        metavar="RUN",
        type=Path,
        help="directories of rejected runs; needed until coding.toml exists",
    )
    prepare.add_argument(
        "--rater",
        metavar="NAME",
        default=None,
        help='the name that the field "Your name" of the page starts with (still editable)',
    )
    prepare.set_defaults(proposer=[])
    prepare.usage = "%(prog)s [-h] [--rater NAME] dir [RUN ...] -- ARGV [ARGV ...]"
    prepare.description = (
        "Take a coding from the run directories to its page coding.html, each step only "
        "if its file is missing. ARGV is the proposer, run without a shell in the project "
        "root. In each word {pass} and {dir} are replaced. It runs with the pass honest, "
        "reads BRIEF.md and writes sealed/proposals.toml, one suggestion for each run; if "
        "an item was drawn it runs once more with the pass planted, reads "
        "sealed/draw.toml and writes sealed/planted.toml. Its log goes to "
        "sealed/propose.log and never to the terminal. A sealed coding is left as it is."
    )
    step(
        "intake", _intake, "take in the downloaded answers and open the draw"
    ).add_argument("file", type=Path, help="the downloaded coding-<hash8>.toml")
    step("check", _check, "verify the patterns, the draw, the page and the categories")
    step(
        "report",
        _report,
        "print the category of every run and the change that each category asks for",
    ).add_argument(
        "--format",
        choices=("text", "json"),
        default="text",
        help="text (default), or json: the coding as one document, at every stage",
    )
