# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The command line: ``babregen [--root DIR] <command>``.

Subcommands, in the order of ``--help``::

    babregen --version                   # print the installed version
    babregen init [--package NAME] [--source-dir DIR] [--dry-run]
                                          # draft regen/architecture.toml from the tree
    babregen check [--strict] [--compact] [--measures] [--format {text,json}]
                                          # the static check, with two optional sections
    babregen next                        # what to do next, with the command for it
    babregen deletion-test UNIT          # blast radius and knowledge gaps
    babregen mutate UNIT [...]           # mutation score (planted mutants)
    babregen score UNIT FILE [...]       # judge a candidate module (accept/2)
    babregen unit MODULE [--pace P] [--dry-run]
                                          # draft a unit record and a first evaluation file
    babregen run UNIT [--profile NAME] [...]
                                          # a local model server in short sessions
    babregen help [ID | example KIND | schema KIND] [-o FILE]
                                          # a check ID, a commented record, a JSON Schema
    babregen add decision ID --title T --driver T --decision T --approved-by NAME
    babregen add intent UNIT --scope T --invariant T --reason T
    babregen add consumer UNIT REF [--kind K] [--note T]
    babregen add deviation DIR --clause N --text T [--id ID]
    babregen coding STEP ...             # code why rejected runs failed, on an offline page
    babregen gate STEP ...               # rate surviving mutants on one offline page
    babregen rescore DIR [--out DIR]     # score the final candidate of archived runs again
    babregen report DIR [--format {text,json}] [--html] [--figures DIR] [--summary-model M]
                                          # what a study directory holds, with recommendations
    babregen plan [FILE]                 # show the plan of a study in regen/ui.toml, or write it
    babregen redraft [UNIT ...] [--at COMMIT] [--format {text,json}]
                                          # the draft of unit against the records of a commit
    babregen graph [UNIT ...] [--format {json,dot,mermaid}] [-o FILE]
    babregen why UNIT [--since RUN] [--bundle [--section HEADING] [-o FILE]]
                                          # the nodes behind a bundle, or the bundle
    babregen stale [--order] [--format {text,json}]
    babregen trace RUN [--depth N] [--name NAME] [--format {text,json}]
    babregen records [--collect]         # the records and their facts, as JSON
    babregen runs DIR [--replies]        # the run records below DIR, as JSON

Every command is one module of `babregen.commands` with a ``register`` function, except
three that this module registers itself: ``mutate`` and ``run`` import `babregen.mutation`
and `babregen.drivers`, which the architecture lets only ``cli`` import, and ``run`` keeps its
options here so that building the parser and printing ``babregen run --help`` import no
driver. ``report`` is the third: its report is deterministic (`babregen.study`), and only its
option ``--summary-model`` imports a driver. `build_parser` puts the commands in the order above (`babregen.commands.order`), and
`USER_ERRORS` lists the exceptions that exit with code 2. The core commands are deterministic
and belong in ``make guard``. The driver ``babregen run`` regenerates a unit with an LLM;
it is non-deterministic and never belongs in ``make guard``; its module is imported only when
the command runs. ``babregen mutate`` runs the evaluations once per planted mutant, and
``babregen score`` judges one candidate: they are deterministic but slow, and do not belong in
``make guard`` either.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import traceback
from collections.abc import Sequence
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import TYPE_CHECKING

from babregen._tools import (
    DEFAULT_TIMEOUT,
    MAX_TOKENS,
    SUMMARY_TOKENS,
    ConfigurationError,
    ExternalToolError,
)
from babregen.commands import add_command, order, position, registrars
from babregen.commands._output import write_file
from babregen.jsonout import error_document
from babregen.profiles import choose_profile, fill_options
from babregen.spec import (
    RegenSpec,
    SpecError,
    find_repo_root,
    load_spec,
    resolve_unit,
)

if TYPE_CHECKING:
    from babregen.mutation import MutantResult

__all__ = ["CRASH_CODE", "USER_ERRORS", "build_parser", "main", "run"]

CRASH_CODE = 70
"""The exit code after an exception that no command expected (``EX_SOFTWARE``)."""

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
    """Register ``babregen run`` and every option of the driver.

    The options are defined here, not by the driver, so that building the parser and
    printing ``babregen run --help`` import no driver module. An option that a profile
    may set has no default here: `profiles.fill_options` gives it one.
    """
    local = add_command(
        sub,
        "run",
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
    local.add_argument(
        "--profile",
        metavar="NAME",
        help="a profile of regen/models.toml: the model, its hash, the context length, "
        "the protocol and the settings of the generator; an option given here takes "
        "precedence (default: the profile of the file if it holds exactly one)",
    )
    local.add_argument("--model", help="model identifier in LM Studio")
    local.add_argument(
        "--model-sha256",
        metavar="HEX",
        help="SHA-256 of the model file (of the manifest of a model folder, see "
        "docs/drivers.qmd), 64 hexadecimal digits; recorded in run.toml, not verified",
    )
    local.add_argument(
        "--context-length",
        type=int,
        metavar="N",
        help="context length the server loaded the model with; recorded in run.toml",
    )
    local.add_argument(
        "--protocol",
        metavar="ID",
        help="id of the active decision record in regen/decisions/ that fixes the "
        "protocol of the run",
    )
    local.add_argument(
        "--endpoint",
        help="URL of the LM Studio server; only a local address is accepted "
        "(default: http://127.0.0.1:1234)",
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
        help="off: append an empty think block to the prompt; on: open the think block, "
        "the answer is the reply after </think>; none: append nothing (the model has "
        "no reasoning mode)",
    )
    local.add_argument(
        "--template",
        # keep in sync with drivers.local.TEMPLATES (cli may not import the driver);
        # tests/test_cli.py::test_local_template_choices_are_the_templates_of_the_driver
        choices=["chatml", "mistral", "qwen4"],
        help="prompt format: chatml (Qwen3.x), mistral (Devstral, needs --reasoning "
        "none) or qwen4 (Qwen4, needs --reasoning off)",
    )
    local.add_argument(
        "--max-tokens",
        type=int,
        default=MAX_TOKENS,
        help="tokens of the reply of one code session (default: %(default)s)",
    )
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
        help="sampling temperature (default: 0.7)",
    )
    local.add_argument(
        "--top-p",
        type=float,
        help="nucleus sampling threshold (default: 0.8)",
    )
    local.add_argument(
        "--top-k",
        type=int,
        help="number of most likely tokens sampled from (default: 20)",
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
    text, those of ``run`` included. Building it imports no driver.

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
    """Run ``babregen run``; the driver module is imported only here.

    The options that were not given are filled from the profile and then from the
    defaults, so the driver gets every option as before.
    """
    # Imported here: lazy for the user, static for `babregen check`
    # (regen/architecture.toml lets only cli import the drivers).
    from babregen.drivers.local import run_local

    profile = choose_profile(spec.root, args.profile)
    for key, value in fill_options(vars(args), profile).items():
        setattr(args, key, value)
    if args.score_timeout is None:
        args.score_timeout = DEFAULT_TIMEOUT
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


@position(20)
def _register_report(sub: argparse._SubParsersAction) -> None:
    report = add_command(
        sub,
        "report",
        _report,
        help="what a study directory holds: the numbers, the deviations and what follows",
        description="Read a study directory below regen/runs/ and write one report: the "
        "protocol and the freeze, the controls, the mutation analysis, the runs and their "
        "reproduction, the gate, the coding, the deviations from the protocol that the "
        "files show, and recommendations from fixed rules. A part that is missing is "
        "reported as not done. The command reads only and is deterministic; only "
        "--summary-model calls a model, a local one.",
    )
    report.add_argument("dir", type=Path, help="the study directory")
    report.add_argument(
        "--format",
        choices=["text", "json"],
        default="text",
        help="text (default) writes the Markdown file, json prints the report as one "
        "document to stdout and writes no file; it refuses --out, --html, --figures and "
        "--summary-model",
    )
    report.add_argument(
        "--out",
        type=Path,
        default=None,
        help="the Markdown file to write (default: DIR/REPORT.md)",
    )
    report.add_argument(
        "--html",
        action="store_true",
        help="also write one HTML page with the charts inside, beside the Markdown "
        "file and with its name",
    )
    report.add_argument(
        "--figures",
        type=Path,
        default=None,
        help="also write every chart as SVG and as PDF into this directory, for a paper",
    )
    report.add_argument(
        "--summary-model",
        default=None,
        metavar="MODEL",
        help="add a last section that the model MODEL of a local server writes from "
        "the report (non-deterministic; the section names the model)",
    )
    report.add_argument(
        "--endpoint",
        default="http://127.0.0.1:1234",
        help="URL of the local server for --summary-model; only a local address is "
        "accepted (default: %(default)s)",
    )
    report.add_argument(
        "--seed", type=int, default=1, help="seed of the request of --summary-model"
    )
    report.add_argument(
        "--summary-tokens",
        type=int,
        default=SUMMARY_TOKENS,
        help="upper bound of the reply of the model, its reasoning included "
        "(default: %(default)s)",
    )
    report.add_argument(
        "--summary-timeout",
        type=float,
        default=1800.0,
        help="seconds that the request of --summary-model may take (default: %(default)s)",
    )


def _report(args: argparse.Namespace, spec: RegenSpec) -> int:
    """Run ``babregen report``; the driver is imported only for ``--summary-model``."""
    from babregen.figures import chart_pdf, chart_svg
    from babregen.study import (
        DROPPED_CHARTS,
        model_summary,
        read_study,
        report_document,
        report_html,
        report_markdown,
        study_charts,
    )

    if args.format == "json":
        refused = [
            option
            for option, given in (
                ("--out", args.out is not None),
                ("--html", args.html),
                ("--figures", args.figures is not None),
                ("--summary-model", args.summary_model),
            )
            if given
        ]
        if refused:
            raise ConfigurationError(
                f"--format json prints the report to stdout and writes no file, so it "
                f"cannot be combined with {', '.join(refused)}"
            )
        print(json.dumps(report_document(read_study(spec, args.dir)), indent=2))
        return 0
    study = read_study(spec, args.dir)
    out: Path = args.out or args.dir / "REPORT.md"
    figures = None
    if args.figures is not None:
        args.figures.mkdir(parents=True, exist_ok=True)
        charts = study_charts(study)
        for (
            old
        ) in DROPPED_CHARTS:  # of an earlier layout: the report shows them no more
            for suffix in (".svg", ".pdf"):
                if old not in charts:
                    (args.figures / f"{old}{suffix}").unlink(missing_ok=True)
        for name, chart in charts.items():
            (args.figures / f"{name}.svg").write_text(
                chart_svg(chart), encoding="utf-8"
            )
            (args.figures / f"{name}.pdf").write_bytes(chart_pdf(chart))
            print(f"wrote {args.figures / name}.svg and .pdf")
        try:
            relative = args.figures.resolve().relative_to(out.resolve().parent)
            figures = relative.as_posix() or "."
        except ValueError:  # not below the report: the report shows the tables only
            figures = None
    try:
        links = Path(
            os.path.relpath(args.dir.resolve(), out.resolve().parent)
        ).as_posix()
    except ValueError:  # another drive: no relative path leads to the modules
        links = None
    text = report_markdown(study, figures, links=links)
    summary = None
    if args.summary_model:
        from babregen.drivers.summary import summarise

        print(
            f"asking {args.summary_model} for the summary; this can take minutes",
            file=sys.stderr,
        )
        written = summarise(
            args.endpoint,
            args.summary_model,
            text,
            seed=args.seed,
            max_tokens=args.summary_tokens,
            timeout=args.summary_timeout,
        )
        summary = model_summary(text, written, args.summary_model, args.seed)
        text = report_markdown(study, figures, summary, links)
    write_file(out, text)
    print(f"wrote {out}")
    if args.html:
        write_file(out.with_suffix(".html"), report_html(study, summary, links))
        print(f"wrote {out.with_suffix('.html')}")
    print(
        f"report: {len(study.runs)} runs, {len(study.deviations)} deviations, "
        f"{len(study.recommendations)} recommendations"
    )
    return 0


_BUILTIN = [_register_mutate, _add_local, _register_report]


def main(argv: Sequence[str] | None = None) -> int:
    """Run the ``babregen`` command line.

    Args:
        argv: Command-line arguments without the program name. Defaults to
            ``sys.argv[1:]``.

    Returns:
        int: Exit code. 0 on success, 1 if ``check`` found errors (or warnings with
            ``--strict``) or ``deletion-test`` found gaps, or ``mutate`` left a mutant
            alive, or ``score`` or ``run`` did not accept the candidate by
            ``accept/2``, 2 on a malformed spec, an unknown unit, a ``unit`` module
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
            print("exit", main(["--root", str(root), "why", "nope"]))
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


def run() -> int:
    """Run the command line as a program does: the entry of ``babregen`` and ``python -m``.

    An exception that no command expected is a crash: its traceback is printed and the
    exit code is `CRASH_CODE`. Exit code 1 stays the answer of a command (findings,
    survivors, a rejected candidate), so whoever starts the command, a script or the
    graphical interface of the package babregen-slm, never reads a crash as a result.

    Returns:
        int: The exit code of `main`, or `CRASH_CODE` after a crash.

    Examples:
        ```{python}
        import sys
        from unittest import mock

        from babregen.cli import CRASH_CODE, run

        with mock.patch.object(sys, "argv", ["babregen", "--version"]):
            try:
                run()
            except SystemExit as done:
                print("exit", done.code, "crash code", CRASH_CODE)
        ```
    """
    try:
        return main()
    except Exception:  # noqa: BLE001 - a crash gets a code of its own
        traceback.print_exc()
        return CRASH_CODE
