# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The command line: ``babregen [--root DIR] <command>``.

Subcommands, in the order of ``--help``::

    babregen                             # walk the study to the next decision that is yours
    babregen page                        # the same walk on a page in the browser
    babregen --version                   # print the installed version
    babregen init [--package NAME] [--source-dir DIR] [--dry-run]
                                          # draft regen/architecture.toml from the tree
    babregen check [--strict] [--compact] [--measures] [--format {text,json}]
                                          # the static check, with two optional sections
    babregen deletion-test UNIT          # blast radius and knowledge gaps
    babregen mutate UNIT [...]           # mutation score (planted mutants)
    babregen score UNIT FILE [...]       # judge a candidate module (accept/2)
    babregen unit MODULE [--pace P] [--dry-run]
                                          # draft a unit record and a first evaluation file
    babregen run UNIT --model M --protocol ID [...]
                                          # a local model server in short sessions
    babregen help [ID | example KIND | schema KIND] [-o FILE]
                                          # a check ID, a commented record, a JSON Schema
    babregen add decision ID --title T --driver T --decision T --approved-by NAME
    babregen add intent UNIT --scope T --invariant T --reason T
    babregen add consumer UNIT REF [--kind K] [--note T]
    babregen add deviation DIR --clause N --text T [--id ID]
    babregen rescore DIR [--out DIR]     # score the final candidate of archived runs again
    babregen report DIR [--format {text,json}] [--html] [--figures DIR] [--summary-model M]
                                          # what a study directory holds, with recommendations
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
four that this module registers itself (the call without a command is its own too): ``page``
imports the page in the browser (`babregen.ui`) only when it runs, ``mutate`` and ``run`` import `babregen.mutation`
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
import contextlib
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
    ENDPOINT,
    SESSION_TIMEOUT,
    SUMMARY_TOKENS,
    ConfigurationError,
    ExternalToolError,
    require_timeout,
)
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
    from babregen.drivers.lms import Loaded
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


def _walk(args: argparse.Namespace, spec: None) -> int:
    """Run ``babregen`` without a command: the walk, shown in the terminal."""
    from babregen.desk import stop_like_ctrl_c
    from babregen.talk import Terminal
    from babregen.walk import walk

    restore = stop_like_ctrl_c()
    try:
        place = walk(_walk_root(args), Terminal())
    except KeyboardInterrupt:
        with contextlib.suppress(OSError):  # the terminal may be gone
            print("\nStopped. Type babregen to continue.")
        return 130
    finally:
        restore()
    return 2 if place == "fault" else 0


@position(2)
def _register_page(sub: argparse._SubParsersAction) -> None:
    page = add_command(
        sub,
        "page",
        _page,
        needs_spec=False,
        help="walk the study on a page in the browser, served on this machine only",
    )
    page.add_argument(
        "machine",
        nargs="?",
        metavar="MACHINE",
        help="a machine of ~/.config/babregen/machines.toml: start or follow the study "
        "there, with the page here",
    )
    page.add_argument(
        "--away",
        action="store_true",
        help="start the page program in the background and print where it answers; "
        "babregen page MACHINE runs this on the other machine",
    )


def _page(args: argparse.Namespace, spec: None) -> int:
    """Run ``babregen page``; the page and its server are imported only here."""
    from babregen.ui.page import detach
    from babregen.ui.page import run as serve
    from babregen.ui.remote import follow

    if args.away:
        return detach(_walk_root(args), args.machine or "")
    return follow(args.machine) if args.machine else serve(_walk_root(args))


def _walk_root(args: argparse.Namespace) -> Path:
    """The project of ``--root``, else of the folder above, else the working directory."""
    if args.root is not None:
        return args.root
    try:
        return find_repo_root()
    except (SpecError, FileNotFoundError):
        return Path.cwd()


@position(9)
def _add_local(sub: argparse._SubParsersAction) -> None:
    """Register ``babregen run`` and every option of the driver.

    The options are defined here, not by the driver, so that building the parser and
    printing ``babregen run --help`` import no driver module.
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
        "--model",
        metavar="NAME",
        help="mistral-5-nano (default) or devstral-small-2-24b; the model is found, "
        "loaded and checked in LM Studio",
    )
    local.add_argument(
        "--protocol",
        required=True,
        metavar="ID",
        help="id of the active decision record in regen/decisions/ that fixes the "
        "protocol of the run",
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
        help="label of this machine, added to the default run directory name and "
        "recorded in run.toml (default in run.toml: the short host name)",
    )
    local.add_argument("--attempts", type=int, default=3, help="generate + repairs")
    local.add_argument(
        "--out",
        type=Path,
        help="run directory, which must not exist or be empty (default: "
        "regen/runs/<date>-<unit>-<model>-seed<seed>[-<host>][-r<k>]/; r<k> is the "
        "first repeat that is free)",
    )
    local.add_argument(
        "--session-timeout",
        type=float,
        default=SESSION_TIMEOUT,
        help="seconds the answer of a session may take (default: %(default)s)",
    )
    local.add_argument(
        "--score-timeout",
        type=float,
        default=DEFAULT_TIMEOUT,
        help="seconds each scoring call (a pytest run, a dependent check) may take, "
        "positive and finite; a run that exceeds it is killed and counts as a failed "
        "evaluation run",
    )
    local.add_argument(
        "--seed",
        type=int,
        default=1,
        help="seed of the first session; the session of attempt n uses --seed + n - 1",
    )
    local.add_argument(
        "--python",
        type=Path,
        help="interpreter that scores candidates "
        "(default: <root>/.venv/bin/python if present, else this interpreter)",
    )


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
        description="Regenerative-software tooling: intent, evaluations, provenance, "
        "deletion. Without a command, babregen walks the study of the project to the "
        "next decision that is yours.",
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
    parser.set_defaults(handler=_walk, needs_spec=False)
    sub = parser.add_subparsers(dest="command")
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


def _loaded(name: str | None) -> Loaded:
    """The model `name`, loaded and checked; asks what `lms.ready` does not do unasked.

    Raises:
        ConfigurationError: If `name` is no known model, the answer is not to go on, or
            a question comes up and standard input is no terminal.
    """
    from babregen.drivers.lms import DEFAULT_MODEL, KNOWN, Question, ready

    model = KNOWN.get(name or DEFAULT_MODEL)
    if model is None:
        raise ConfigurationError(
            f"--model {name}: the known models are {', '.join(KNOWN)}"
        )
    agreed: set[str] = set()
    while isinstance(found := ready(model, agreed=agreed), Question):
        print(found.text)
        for number, choice in enumerate(found.choices, 1):
            print(f"  {number}  {choice}")
        if not sys.stdin.isatty():
            raise ConfigurationError(
                "this needs your answer: run the command in a terminal"
            )
        if input("Your choice: ").strip() != "1":
            raise ConfigurationError("stopped, as you chose")
        agreed.add(found.key)
    return found


def _local(args: argparse.Namespace, spec: RegenSpec) -> int:
    """Run ``babregen run``; the driver modules are imported only here."""
    # Imported here: lazy for the user, static for `babregen check`
    # (regen/architecture.toml lets only cli import the drivers).
    from babregen.drivers.local import rebuild

    require_timeout(args.session_timeout, "--session-timeout")
    require_timeout(args.score_timeout, "--score-timeout")
    unit = resolve_unit(spec, args.unit)
    loaded = _loaded(args.model)
    generator = loaded.generator(
        session_timeout=args.session_timeout, score_timeout=args.score_timeout
    )
    return rebuild(
        spec,
        unit,
        generator,
        seed=args.seed,
        protocol=args.protocol,
        attempts=args.attempts,
        endpoint=loaded.endpoint,
        allow=args.allow,
        host=args.host,
        out=args.out,
        python=args.python,
    )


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
        default=ENDPOINT,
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


_BUILTIN = [_register_page, _register_mutate, _add_local, _register_report]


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
