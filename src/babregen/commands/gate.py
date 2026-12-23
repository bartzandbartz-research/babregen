# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""``babregen gate prepare | intake | check | report``: the gate on surviving mutants.

One command with four subcommands. ``prepare DIR REPORT... -- ARGV...`` opens a review
directory below ``regen/runs/`` for the survivors of ``babregen mutate --out`` files, lets
the proposer write its proposals, forms the items (the survivors of one place with one
proposed verdict), draws the planted ones, seals and writes the offline page
``gate.html`` (it prints counts, never a verdict or a drawn item). ``intake DIR FILE``
takes the rating in and opens the draw, ``check DIR`` verifies the files, and ``report DIR``
prints what a finished gate says: the ratings per unit, the rating of every survivor beside
its proposal, how many planted proposals were followed and the change that each verdict
asks for. Exit code 0 on success, 1 when checked content fails (one line per problem), 2
for an error of the input (a missing file, a target that exists).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from babregen.commands import add_command, position
from babregen.commands._study import after_machine_part
from babregen.review import gate, results
from babregen.spec import RegenSpec

__all__ = ["register"]


def _prepare(args: argparse.Namespace, spec: RegenSpec) -> int:
    if not (args.dir / "gate.toml").is_file():
        after_machine_part(spec, args.dir, "gate")
    done = gate.prepare(spec, args.dir, args.reports, args.proposer, args.rater)
    where = done.page.relative_to(spec.root.resolve()).as_posix()
    if done.sealed_now:
        print(
            f"sealed: {done.items} question{'s' * (done.items != 1)} for "
            f"{done.survivors} survivor{'s' * (done.survivors != 1)}; log in "
            f"{args.dir}/sealed/propose.log"
        )
    else:
        print(f"{args.dir} is sealed already")
    print(f"page: {where} ({done.size} bytes)")
    print(
        f"next: open the page, answer, and run `babregen gate intake {args.dir} FILE` "
        "with the downloaded file"
    )
    return 0


def _intake(args: argparse.Namespace, spec: RegenSpec) -> int:
    done = gate.intake(spec, args.dir, args.file)
    summary = ", ".join(
        f"{word} {count}" for word, count in sorted(done.counts.items())
    )
    print(
        f"took in rating.toml: {done.ratings} answer{'s' * (done.ratings != 1)} and "
        f"{done.exceptions} exception{'s' * (done.exceptions != 1)}; the survivors: "
        f"{summary}"
    )
    print("wrote verdicts.toml")
    count = len(done.planted)
    print(
        f"the draw is open: {count} of {done.ratings} items "
        f"{'was' if count == 1 else 'were'} planted"
    )
    for row in done.planted:
        print(
            f"  {row['item']} ({', '.join(row['survivors'])}): planted "  # type: ignore[arg-type]
            f"{row['proposal']}, honest {row['honest']}, rated {row['verdict']}: "
            f"{'followed' if row['followed'] else 'not followed'}"
        )
    print("next: commit the directory with sealed/ (.gitignore is removed)")
    return 0


def print_checked(done: gate.Checked) -> int:
    """Print what a check of a gate or of a coding found; the exit code."""
    for note in done.notes:
        print(f"note: {note}")
    for problem in done.problems:
        print(problem)
    if done.problems:
        print(f"{len(done.problems)} problems (reached: {done.reached})")
        return 1
    print(f"ok (reached: {done.reached})")
    return 0


def _check(args: argparse.Namespace, spec: RegenSpec) -> int:
    return print_checked(gate.check(spec, args.dir))


def _report(args: argparse.Namespace, spec: RegenSpec) -> int:
    if args.format == "json":
        document = results.gate_document(spec.root, args.dir)
        print(json.dumps(document, indent=2, ensure_ascii=False))
        return 0
    print(results.gate_report(spec.root, args.dir))
    return 0


class Parser(argparse.ArgumentParser):
    """A parser for a step whose last words are a command: they follow the first ``--``.

    A parser with a ``proposer`` default takes everything after ``--`` as it is into
    ``proposer``; argparse would otherwise add the words to the positional list before.
    """

    def parse_known_args(self, args=None, namespace=None):  # type: ignore[no-untyped-def]
        words = list(args if args is not None else sys.argv[1:])
        tail: list[str] = []
        splits = self.get_default("proposer") is not None
        if splits and "--" in words:
            at = words.index("--")
            words, tail = words[:at], words[at + 1 :]
        found, rest = super().parse_known_args(words, namespace)
        if splits:
            found.proposer = tail
        return found, rest


def _run(args: argparse.Namespace, spec: RegenSpec) -> int:
    try:
        return args.action(args, spec)
    except gate.Failed as failed:
        for problem in failed.problems:
            print(problem)
        return 1


@position(17)
def register(sub: argparse._SubParsersAction) -> None:
    """Add the ``gate`` command with its four subcommands."""
    command = add_command(
        sub,
        "gate",
        _run,
        help="rate surviving mutants on one offline page, each with a proposal",
    )
    parts = command.add_subparsers(
        dest="gate_command",
        required=True,
        metavar="STEP",
        help="the step of the gate",
        parser_class=Parser,
    )

    def step(name: str, action, help: str, *arguments: tuple[str, dict]):  # type: ignore[no-untyped-def]
        parser = parts.add_parser(name, help=help)
        parser.set_defaults(action=action)
        parser.add_argument(
            "dir", type=Path, help="the review directory, below regen/runs/"
        )
        for flag, options in arguments:
            parser.add_argument(flag, **options)
        return parser

    prepare = step(
        "prepare",
        _prepare,
        "write the proposals, draw the planted ones, seal and write the page; the "
        "proposer is the program after `--`",
        (
            "reports",
            {"nargs": "+", "type": Path, "help": "files of `babregen mutate --out`"},
        ),
        (
            "--rater",
            {
                "metavar": "NAME",
                "default": None,
                "help": 'the name that the field "Your name" of the page starts with '
                "(still editable)",
            },
        ),
    )
    prepare.set_defaults(proposer=[])
    prepare.usage = (
        "%(prog)s [-h] [--rater NAME] dir reports [reports ...] -- ARGV [ARGV ...]"
    )
    prepare.description = (
        "Take a gate from the mutation files to its page gate.html, each step only if "
        "its file is missing. ARGV is the proposer, run without a shell in the project "
        "root. In each word {pass} and {dir} are replaced. It runs with the pass honest "
        "and writes sealed/proposals.toml; if an item was drawn it runs once more with "
        "the pass planted, reads sealed/draw.toml and writes sealed/planted.toml. Its log "
        "goes to sealed/propose.log and never to the terminal. A sealed gate is left as "
        "it is."
    )
    step(
        "intake",
        _intake,
        "take in the downloaded rating file and open the draw",
        ("file", {"type": Path, "help": "the downloaded gate-<hash8>.toml"}),
    )
    step("check", _check, "verify the hashes, the draw, the page and the verdicts")
    step(
        "report",
        _report,
        "print what a finished gate says and the change that each verdict asks for",
        (
            "--format",
            {
                "choices": ("text", "json"),
                "default": "text",
                "help": "text (default), or json: the gate as one document, at every stage",
            },
        ),
    )
