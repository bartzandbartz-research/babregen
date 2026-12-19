# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""``babregen gate start | prepare | assign | seal | page | intake | check | report``: the gate on surviving mutants.

One command with eight subcommands. ``start DIR REPORT...`` opens a review directory below
``regen/runs/`` for the survivors of ``babregen mutate --out`` files, ``assign DIR`` and
``seal DIR`` draw and commit to the planted proposals (they print counts, never a verdict),
``page DIR`` writes the offline page of the next stage, ``intake DIR FILE`` takes the
downloaded ratings in, ``check DIR`` verifies the hashes, the chain and the order of the
commits, and ``report DIR`` prints what a finished gate says: the verdicts per unit, the
ratings of every survivor in their order and the change that each verdict asks for. Exit code 0 on success, 1 when checked content fails (one line per problem), 2 for
an error of the input (a stage out of turn, a missing file, a target that exists).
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


def _start(args: argparse.Namespace, spec: RegenSpec) -> int:
    after_machine_part(spec, args.dir, "gate")
    done = gate.start(spec, args.dir, args.reports)
    print(f"started: {done.survivors} survivors from {done.reports} mutation files")
    print(
        f"next: the first agent reads BRIEF-first.md and writes {args.dir}/sealed/first.toml"
    )
    return 0


def _prepare(args: argparse.Namespace, spec: RegenSpec) -> int:
    if not (args.dir / "gate.toml").is_file():
        after_machine_part(spec, args.dir, "gate")
    done = gate.prepare(spec, args.dir, args.reports, args.proposer)
    if not done.ran:
        print(f"{args.dir} is sealed already; nothing to do")
        return 0
    for name in done.ran:
        if name == "start":
            print(
                f"started: {done.survivors} survivors from {len(args.reports)} mutation files"
            )
        elif name in ("first", "second"):
            print(f"proposer {name}: log in {args.dir}/sealed/propose-{name}.log")
        elif name == "assign":
            print(f"assigned: {done.survivors}")
        else:
            print(f"sealed: {done.survivors} survivors, {done.drawn} drawn")
    print(
        f"next: commit {args.dir}/seal.toml (and push it if the branch has an upstream), "
        "then run `babregen gate page`"
    )
    return 0


def _assign(args: argparse.Namespace, spec: RegenSpec) -> int:
    print(f"assigned: {gate.assign(spec, args.dir)}")
    print(
        f"next: the second agent reads BRIEF-second.md and writes {args.dir}/sealed/second.toml"
    )
    return 0


def _seal(args: argparse.Namespace, spec: RegenSpec) -> int:
    survivors, drawn = gate.seal(spec, args.dir)
    print(f"sealed: {survivors} survivors, {drawn} drawn")
    print(
        f"next: commit {args.dir}/seal.toml (and push it if the branch has an upstream), "
        "then run `babregen gate page`"
    )
    return 0


def _page(args: argparse.Namespace, spec: RegenSpec) -> int:
    done = gate.page(spec, args.dir, args.rater)
    where = done.path.relative_to(spec.root.resolve()).as_posix()
    print(f"wrote {where} (stage {done.stage}, {done.size} bytes)")
    if done.pushed is not None:
        print(f"pushed = {'true' if done.pushed else 'false'}")
    return 0


def _intake(args: argparse.Namespace, spec: RegenSpec) -> int:
    done = gate.intake(spec, args.dir, args.file)
    summary = ", ".join(
        f"{word} {count}" for word, count in sorted(done.counts.items())
    )
    print(f"took in rating-{done.stage}.toml: {done.ratings} ratings ({summary})")
    if done.verdicts is None:
        print(f"next: commit rating-{done.stage}.toml, then run `babregen gate page`")
    else:
        words = ", ".join(
            f"{word} {count}" for word, count in sorted(done.verdicts.items())
        )
        print(f"wrote verdicts.toml ({words})")
        print(
            "next: commit verdicts.toml and sealed/ (.gitignore is removed) with the ratings"
        )
    return 0


def _check(args: argparse.Namespace, spec: RegenSpec) -> int:
    done = gate.check(spec, args.dir)
    for note in done.notes:
        print(f"note: {note}")
    for problem in done.problems:
        print(problem)
    if done.problems:
        print(f"{len(done.problems)} problems (stage reached: {done.reached})")
        return 1
    print(f"ok (stage reached: {done.reached})")
    return 0


def _report(args: argparse.Namespace, spec: RegenSpec) -> int:
    if args.format == "json":
        document = results.gate_document(spec.root, args.dir)
        print(json.dumps(document, indent=2, ensure_ascii=False))
        return 0
    print(results.gate_report(spec.root, args.dir))
    return 0


class _Parser(argparse.ArgumentParser):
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
    """Add the ``gate`` command with its eight subcommands."""
    command = add_command(
        sub,
        "gate",
        _run,
        help="rate surviving mutants blind, in three stages with offline pages",
    )
    parts = command.add_subparsers(
        dest="gate_command",
        required=True,
        metavar="STEP",
        help="the step of the gate",
        parser_class=_Parser,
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

    step(
        "start",
        _start,
        "open a review directory for the survivors of mutation files and write the briefs",
        (
            "reports",
            {"nargs": "+", "type": Path, "help": "files of `babregen mutate --out`"},
        ),
    )
    prepare = step(
        "prepare",
        _prepare,
        "run start, the proposer, assign, the proposer again and seal; the proposer is "
        "the program after `--`",
        (
            "reports",
            {"nargs": "+", "type": Path, "help": "files of `babregen mutate --out`"},
        ),
    )
    prepare.set_defaults(proposer=[])
    prepare.usage = "%(prog)s [-h] dir reports [reports ...] -- ARGV [ARGV ...]"
    prepare.description = (
        "Run the steps of a gate before the blind rating, each only if its file is "
        "missing. ARGV is the proposer, run without a shell in the project root, once "
        "for the stage first and once for the stage second. In each word {stage} and "
        "{dir} are replaced. Its log goes to sealed/propose-<stage>.log and never to "
        "the terminal. A sealed gate is left as it is."
    )
    step(
        "assign",
        _assign,
        "draw, for each survivor, a verdict that the first agent did not propose",
    )
    step(
        "seal",
        _seal,
        "draw the planted proposals and commit to everything by salted hashes",
    )
    page = step("page", _page, "write the offline page of the next stage")
    page.add_argument(
        "--rater",
        metavar="NAME",
        default=None,
        help='the name that the field "Your name" of the page starts with (still editable)',
    )
    step(
        "intake",
        _intake,
        "take in the downloaded rating file of the next stage",
        ("file", {"type": Path, "help": "the downloaded gate-<stage>-<hash8>.toml"}),
    )
    step(
        "check", _check, "verify the hashes, the chain, the commit order and the rules"
    )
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
