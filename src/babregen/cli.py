# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The command line: ``babregen [--root DIR] <command>``.

Subcommands, in the order of ``--help``::

    babregen --version                   # print the installed version
    babregen check [--strict] [--format {text,json}]   # the static check
    babregen deletion-test UNIT          # blast radius and knowledge gaps
    babregen context UNIT [-o FILE]      # regeneration bundle, no bodies
    babregen compact                     # compaction candidates
    babregen measures                    # pace, coverage and specification size
    babregen mutate UNIT [...]           # mutation score (planted mutants)
    babregen score UNIT FILE [...]       # judge a candidate module (accept/1)
    babregen new-unit MODULE --pace P [--dry-run]
    babregen local UNIT --model M --model-sha256 HEX --context-length N --protocol ID
                                          # a local model server in short sessions
    babregen schema KIND [-o FILE]       # JSON Schema of a record kind
    babregen explain ID                  # what a check means, with a wrong and a right fragment
    babregen example KIND                # one complete, commented record
    babregen new-decision ID --title T --driver T --decision T --approved-by NAME
    babregen add-intent UNIT --scope T --invariant T --reason T
    babregen add-consumer UNIT REF [--kind K] [--note T]
    babregen ui [--port N] [--no-browser] [--check]   # the browser interface, this machine only
    babregen rescore DIR [--out DIR]     # score the final candidate of archived runs again

Every command is one module of `babregen.commands` with a ``register`` function, except two
that this module registers itself: ``mutate`` and ``local`` import `babregen.mutation` and
`babregen.drivers`, which the architecture lets only ``cli`` import, and ``local`` keeps its
options here so that building the parser and printing ``babregen local --help`` import no
driver. `build_parser` puts the commands in the order above (`babregen.commands.order`), and
`USER_ERRORS` lists the exceptions that exit with code 2. The core commands are deterministic
and belong in ``make guard``. The driver ``babregen local`` regenerates a unit with an LLM;
it is non-deterministic and never belongs in ``make guard``; its module is imported only when
the command runs. ``babregen mutate`` runs the evaluations once per planted mutant, and
``babregen score`` judges one candidate: they are deterministic but slow, and do not belong in
``make guard`` either.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import TYPE_CHECKING

from babregen._tools import DEFAULT_TIMEOUT, ConfigurationError, ExternalToolError
from babregen.commands import add_command, order, position, registrars
from babregen.commands._output import write_file
from babregen.jsonout import error_document
from babregen.spec import (
    RegenSpec,
    SpecError,
    find_repo_root,
    load_spec,
    resolve_unit,
)

if TYPE_CHECKING:
    from babregen.mutation import MutantResult

__all__ = ["USER_ERRORS", "build_parser", "main"]

USER_ERRORS = (
    SpecError,
    FileNotFoundError,
    SyntaxError,
    ExternalToolError,
    ConfigurationError,
)
"""Exceptions that report a problem of the input, not of the tool: `main` prints them
as ``babregen: <message>`` and exits with code 2. Any other exception is a bug and
propagates with its traceback."""


@position(9)
def _add_local(sub: argparse._SubParsersAction) -> None:
    """Register ``babregen local`` and every option of the driver.

    The options are defined here, not by the driver, so that building the parser and
    printing ``babregen local --help`` import no driver module.
    """
    local = add_command(
        sub,
        "local",
        _local,
        help="regenerate a unit with a local model in short sessions (non-deterministic)",
        # The first paragraph of the purpose in drivers/local.py, copied because this
        # module may not import the driver to read it.
        description="Regenerate a unit with a local model. A deterministic driver "
        "splits the work into fresh model sessions. Each session receives only the "
        "context of its step, has its own output and time budget, and leaves its "
        "result in a file; no conversation history is carried from one session to "
        "the next. The run starts from a clean working tree: the base commit, the "
        "bundle and the scoring are those of HEAD.",
    )
    local.add_argument("unit", help="unit name or unique suffix, e.g. core.calc")
    local.add_argument("--model", required=True, help="model identifier in LM Studio")
    local.add_argument(
        "--model-sha256",
        required=True,
        metavar="HEX",
        help="SHA-256 of the model file (of the manifest of a model folder, see "
        "docs/drivers.qmd), 64 hexadecimal digits; recorded in run.toml, not verified",
    )
    local.add_argument(
        "--context-length",
        required=True,
        type=int,
        metavar="N",
        help="context length the server loaded the model with; recorded in run.toml",
    )
    local.add_argument(
        "--protocol",
        required=True,
        metavar="ID",
        help="id of the active decision record in regen/decisions/ that fixes the "
        "protocol of the run",
    )
    local.add_argument(
        "--endpoint",
        default="http://127.0.0.1:1234",
        help="URL of the LM Studio server; only a local address is accepted "
        "(default: %(default)s)",
    )
    local.add_argument(
        "--allow",
        action="append",
        default=[],
        metavar="FILE",
        help="repository file the generator may see (repeatable)",
    )
    local.add_argument(
        "--host",
        default="",
        metavar="LABEL",
        help="free label of this machine, recorded in run.toml and added to the "
        "default run directory name; it is not looked up",
    )
    local.add_argument("--attempts", type=int, default=3, help="generate + repairs")
    local.add_argument(
        "--out",
        type=Path,
        help="run directory, which must not exist or be empty (default: "
        "regen/runs/<date>-<unit>-<model>-seed<seed>[-<host>][-r<k>]/, with --canary "
        "regen/runs/<date>-canary-<model>[-<host>][-r<k>]/; r<k> is the first repeat "
        "that is free)",
    )
    local.add_argument(
        "--reasoning",
        choices=["off", "on", "none"],
        default="off",
        help="off: append an empty think block to the prompt; on: open the think block, "
        "the answer is the reply after </think>; none: append nothing (the model has "
        "no reasoning mode)",
    )
    local.add_argument(
        "--template",
        # keep in sync with drivers.local.TEMPLATES (cli may not import the driver);
        # tests/test_cli.py::test_local_template_choices_are_the_templates_of_the_driver
        choices=["chatml", "mistral"],
        default="chatml",
        help="prompt format: chatml (Qwen) or mistral (Devstral)",
    )
    local.add_argument("--max-tokens", type=int, default=8192, help="per code session")
    local.add_argument(
        "--report-tokens",
        type=int,
        default=4096,
        help="tokens of the reply to the gap report and to the canary (default: %(default)s)",
    )
    local.add_argument("--session-timeout", type=float, default=900.0, help="seconds")
    local.add_argument(
        "--score-timeout",
        type=float,
        default=DEFAULT_TIMEOUT,
        help="seconds each scoring call (a pytest run, a dependent check) may take, "
        "positive and finite; a run that exceeds it is killed and counts as a failed "
        "evaluation run",
    )
    local.add_argument(
        "--failure-chars",
        type=int,
        default=12000,
        help="upper bound, in characters, of the failure summary a repair prompt shows",
    )
    local.add_argument(
        "--temperature",
        type=float,
        default=0.7,
        help="sampling temperature (default: %(default)s)",
    )
    local.add_argument(
        "--top-p",
        type=float,
        default=0.8,
        help="nucleus sampling threshold (default: %(default)s)",
    )
    local.add_argument(
        "--top-k",
        type=int,
        default=20,
        help="number of most likely tokens sampled from (default: %(default)s)",
    )
    local.add_argument(
        "--seed",
        type=int,
        default=1,
        help="seed of the first session and of the report; the session of attempt n "
        "uses --seed + n - 1",
    )
    local.add_argument(
        "--python",
        type=Path,
        help="interpreter that scores candidates "
        "(default: <root>/.venv/bin/python if present, else this interpreter)",
    )
    local.add_argument("--canary", action="store_true", help="run the canary and stop")


def build_parser() -> argparse.ArgumentParser:
    """Build the argument parser of the ``babregen`` command line.

    The parser is the single description of every command, option, default and help
    text, those of ``local`` included. Building it imports no driver.

    Returns:
        argparse.ArgumentParser: The parser, with the command in ``command``.

    Examples:
        ```{python}
        from babregen.cli import build_parser

        args = build_parser().parse_args(["--root", "demo", "check", "--strict"])
        print(args.command, args.strict, args.root)
        ```
    """
    parser = argparse.ArgumentParser(
        prog="babregen",
        description="Regenerative-software tooling: intent, evaluations, provenance, deletion.",
    )
    try:  # package metadata, not babregen.__version__: cli may not import the root
        installed = version("babregen")
    except PackageNotFoundError:  # pragma: no cover - running from an unbuilt tree
        installed = "0+unknown"
    parser.add_argument("--version", action="version", version=f"%(prog)s {installed}")
    parser.add_argument(
        "--root",
        type=Path,
        default=None,
        help="repository root (default: search upwards)",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    for register in order([*_BUILTIN, *registrars()]):
        register(sub)
    return parser


@position(6)
def _register_mutate(sub: argparse._SubParsersAction) -> None:
    mutate = add_command(
        sub,
        "mutate",
        _mutate,
        help="mutation score of one unit: run its evaluations against mutants",
    )
    mutate.add_argument("unit", help="unit name or unique suffix, e.g. core.calc")
    mutate.add_argument(
        "--max", type=int, default=None, help="run only the first N mutants"
    )
    mutate.add_argument(
        "--timeout",
        type=float,
        default=DEFAULT_TIMEOUT,
        help="seconds per evaluation run; a slower mutant counts as killed",
    )
    mutate.add_argument(
        "--python", type=Path, default=None, help="interpreter for pytest"
    )
    mutate.add_argument(
        "--out", type=Path, default=None, help="also write every result to FILE (TOML)"
    )


def _local(args: argparse.Namespace, spec: RegenSpec) -> int:
    """Run ``babregen local``; the driver module is imported only here."""
    # Imported here: lazy for the user, static for `babregen check`
    # (regen/architecture.toml lets only cli import the drivers).
    from babregen.drivers.local import run_local

    return run_local(spec, resolve_unit(spec, args.unit), args)


def _mutate(args: argparse.Namespace, spec: RegenSpec) -> int:
    """Run ``babregen mutate``: progress on stderr, the report on stdout."""
    # Imported here: it runs pytest once per mutant and is not needed by the check.
    from babregen.mutation import mutation_score, score_markdown, score_toml

    def progress(result: MutantResult) -> None:
        state = "killed" if result.killed else "SURVIVED"
        print(f"{result.mutant.id} {state} ({result.detail})", file=sys.stderr)

    report = mutation_score(
        spec,
        args.unit,
        python=args.python,
        max_mutants=args.max,
        timeout=args.timeout,
        progress=progress,
    )
    print(score_markdown(report))
    if args.out:
        write_file(args.out, score_toml(report))
        print(f"wrote {args.out}")
    return 0 if report.killed == report.planted else 1


_BUILTIN = [_register_mutate, _add_local]


def main(argv: Sequence[str] | None = None) -> int:
    """Run the ``babregen`` command line.

    Args:
        argv: Command-line arguments without the program name. Defaults to
            ``sys.argv[1:]``.

    Returns:
        int: Exit code. 0 on success, 1 if ``check`` found errors (or warnings with
            ``--strict``) or ``deletion-test`` found gaps, or ``mutate`` left a mutant
            alive, or ``score`` or ``local`` did not accept the candidate by
            ``accept/1``, 2 on a malformed spec, an unknown unit, a ``new-unit`` module
            that is missing or already recorded, or a command that lacks a tool
            (``git``, ``lsof``) or refuses an option. Argument errors, also an unknown
            command, exit with status 2 through ``SystemExit``.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import make_sample_repo
        from babregen.cli import main

        with TemporaryDirectory() as tmp:
            root = make_sample_repo(Path(tmp) / "demo")
            print("exit", main(["--root", str(root), "check"]))
            print("exit", main(["--root", str(root), "context", "nope"]))
        ```
    """
    args = build_parser().parse_args(argv)
    root: Path | None = None
    try:
        spec = None
        if args.needs_spec:
            root = args.root or find_repo_root()
            spec = load_spec(root)
        return args.handler(args, spec)
    except USER_ERRORS as exc:
        if getattr(args, "format", "text") == "json":
            # The root that was found or given; the working directory when none exists.
            document = error_document(exc, root or args.root or Path.cwd())
            print(json.dumps(document, indent=2))
        else:
            print(f"babregen: {exc}", file=sys.stderr)
        return 2
