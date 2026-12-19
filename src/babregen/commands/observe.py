# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""``babregen observe run | list | promote | dismiss``: the observations of a project.

One command with four subcommands. ``run [UNIT ...]`` runs the durable evaluations
against the package that is installed and, with ``--write``, writes one evidence record
for each unit and intent item with a failed evaluation. ``list`` prints the evidence
records that wait for a person. ``promote ID --became WHAT`` and ``dismiss ID --reason
WHY`` settle one record.

Exit code of ``run``: 0 when no evaluation failed, 1 when one failed, 2 when a unit could
not be judged or the package was not found. The other subcommands exit 0 on success and 2
for an error of the input.
"""

from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path

from babregen._tools import DEFAULT_TIMEOUT, ConfigurationError, require_timeout
from babregen.commands import add_command, position
from babregen.commands._output import print_exact
from babregen.judge import resolve_python
from babregen.observe import observe_run, queue_document, write_failures
from babregen.spec import EVIDENCE_STATUSES, RegenSpec
from babregen.write import dismiss_evidence, promote_evidence

__all__ = ["register"]

_WIDTH = 96


def _iso_date(text: str) -> date:
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise argparse.ArgumentTypeError(
            f"{text!r} is not a date (YYYY-MM-DD)"
        ) from None


def _observe(args: argparse.Namespace, spec: RegenSpec) -> int:
    if args.python is None and args.path is None:
        raise ConfigurationError(
            "name the interpreter of the environment in which the released package is "
            "installed (--python), or a directory that holds the package (--path)"
        )
    timeout = require_timeout(args.timeout, "--timeout")
    python = resolve_python(spec.root, args.python)
    seen = observe_run(spec, args.units, python, timeout=timeout, path=args.path)
    done = (
        write_failures(
            spec, seen, observed_on=args.date, review_after=args.review_after
        )
        if args.write
        else [(failure, None, "") for failure in seen.failures]
    )
    held = {entry.signal: key for key, entry in spec.evidence.items() if entry.signal}
    if args.format == "json":
        document = {
            "package": {
                "name": seen.package.package,
                "version": seen.package.version,
                "place": seen.package.place,
            },
            "units": [
                {
                    "unit": name,
                    "passed": tally.passed,
                    "failed": tally.failed,
                    "errors": tally.errors,
                    "skipped": tally.skipped,
                    "judged": name not in seen.unjudged,
                }
                for name, tally in seen.tallies.items()
            ],
            "failures": [
                {
                    "unit": failure.unit,
                    "intent": failure.intent,
                    "evaluations": list(failure.evaluations),
                    "statement": failure.statement,
                    "signal": failure.signal,
                    "record": record or held.get(failure.signal),
                    "written": written is not None,
                }
                for failure, written, record in done
            ],
            "exit_code": seen.exit_code,
        }
        print(json.dumps(document, indent=2, ensure_ascii=False))
        return seen.exit_code
    print(f"observed: {seen.package.label}, imported from {seen.package.place}")
    for name, tally in seen.tallies.items():
        mark = "  (not judged)" if name in seen.unjudged else ""
        print(
            f"{name}: {tally.passed} passed, {tally.failed} failed, "
            f"{tally.errors} errors{mark}"
        )
        if name in seen.unjudged:
            print(
                "".join(f"    {line}\n" for line in seen.output[name].splitlines()),
                end="",
            )
        for failure, written, record in done:
            if failure.unit != name:
                continue
            print(f"  {failure.intent or '-'}  {', '.join(failure.evaluations)}")
            if written is not None:
                print(f"      wrote {written.path.relative_to(spec.root).as_posix()}")
            elif (known := record or held.get(failure.signal)) is not None:
                print(f"      known: regen/evidence/{known}.toml holds this signal")
    count = sum(1 for _, written, _ in done if written is not None)
    if seen.unjudged:
        print(
            f"not judged: {len(seen.unjudged)} of {len(seen.tallies)} units. Nothing is "
            "known about them"
        )
    failed = f"intent items with a failed evaluation: {len(seen.failures)}"
    if not seen.failures:
        print("no evaluation failed")
    elif args.write:
        print(
            f"{failed}; evidence records written: {count}. next: babregen observe list"
        )
    else:
        print(f"{failed}; nothing written: --write writes them as evidence records")
    return seen.exit_code


def _short(text: str, width: int) -> str:
    return text if len(text) <= width else text[: width - 3].rstrip() + "..."


def _list(args: argparse.Namespace, spec: RegenSpec) -> int:
    status = None if args.status == "all" else args.status
    queue = queue_document(spec, status=status, unit=args.unit, today=args.today)
    if args.format == "json":
        print(json.dumps(queue, indent=2, ensure_ascii=False))
        return 0
    rows = queue["observations"]
    assert isinstance(rows, list)
    for row in rows:
        mark = " due" if row["due"] else ""
        state = "" if status else f"  {row['status']}"
        print(
            f"{row['id']}  {row['unit']}  {row['intent'] or '-'}  "
            f"{row['days']} d{mark}{state}"
        )
        print(f"    {_short(row['statement'], _WIDTH - 4)}")
        if row["became"]:
            print(f"    became: {row['became']}")
        if row["reason"]:
            print(f"    reason: {_short(row['reason'], _WIDTH - 12)}")
    counts = queue["counts"]
    assert isinstance(counts, dict)
    print(", ".join(f"{counts[name]} {name}" for name in EVIDENCE_STATUSES))
    if counts["observed"] and status in (None, "observed"):
        print(
            "settle one: babregen observe promote ID --became WHAT, babregen add intent "
            "UNIT --observation ID, or babregen observe dismiss ID --reason WHY"
        )
    return 0


def _settled(args: argparse.Namespace, spec: RegenSpec, done) -> int:
    if args.dry_run:
        print_exact(done.text)
    else:
        print(done.report(spec.root))
    return 0


def _promote(args: argparse.Namespace, spec: RegenSpec) -> int:
    done = promote_evidence(
        spec,
        args.id,
        args.became,
        reason=args.reason,
        settled_on=args.date,
        dry_run=args.dry_run,
    )
    return _settled(args, spec, done)


def _dismiss(args: argparse.Namespace, spec: RegenSpec) -> int:
    done = dismiss_evidence(
        spec, args.id, args.reason, settled_on=args.date, dry_run=args.dry_run
    )
    return _settled(args, spec, done)


def _run(args: argparse.Namespace, spec: RegenSpec) -> int:
    return args.action(args, spec)


def _settle_options(command: argparse.ArgumentParser) -> None:
    command.add_argument(
        "--date",
        type=_iso_date,
        default=None,
        metavar="YYYY-MM-DD",
        help="the day the record is settled (default: today, UTC)",
    )
    command.add_argument(
        "--dry-run",
        action="store_true",
        help="print the lines that would be appended and write nothing",
    )


@position(30)
def register(sub: argparse._SubParsersAction) -> None:
    """Add the ``observe`` command with its four subcommands."""
    command = add_command(
        sub,
        "observe",
        _run,
        help="observations of the software that runs: run the evaluations against the "
        "installed package, list, promote, dismiss",
    )
    parts = command.add_subparsers(
        dest="observe_command",
        required=True,
        metavar="STEP",
        help="run, list, promote or dismiss",
    )

    run = parts.add_parser(
        "run",
        help="run the durable evaluations against the package that is installed",
    )
    run.set_defaults(action=_observe)
    run.add_argument(
        "units",
        nargs="*",
        metavar="UNIT",
        help="unit names or unique suffixes (default: every unit with an evaluation file)",
    )
    run.add_argument(
        "--python",
        type=Path,
        default=None,
        help="interpreter of the environment in which the released package and pytest "
        "are installed",
    )
    run.add_argument(
        "--path",
        type=Path,
        default=None,
        metavar="DIR",
        help="a directory that holds the package, put before the environment (a copy "
        "of a release, or the source tree on purpose)",
    )
    run.add_argument(
        "--write",
        action="store_true",
        help="write one evidence record for each unit and intent item with a failed "
        "evaluation; a signal that a record holds is not written again",
    )
    run.add_argument(
        "--date",
        type=_iso_date,
        default=None,
        metavar="YYYY-MM-DD",
        help="date of the records (default: today, UTC)",
    )
    run.add_argument(
        "--review-after",
        type=_iso_date,
        default=None,
        metavar="YYYY-MM-DD",
        help="date after which the check reports the records as due",
    )
    run.add_argument(
        "--timeout",
        type=float,
        default=DEFAULT_TIMEOUT,
        help=f"seconds for the run of one unit (default: {DEFAULT_TIMEOUT:g})",
    )
    run.add_argument(
        "--format", choices=("text", "json"), default="text", help="output format"
    )

    listing = parts.add_parser(
        "list", help="the evidence records that wait for a person, oldest first"
    )
    listing.set_defaults(action=_list)
    listing.add_argument(
        "--status",
        choices=(*EVIDENCE_STATUSES, "all"),
        default="observed",
        help="which records are listed (default: observed)",
    )
    listing.add_argument("--unit", default=None, help="only the records of this unit")
    listing.add_argument(
        "--today",
        type=_iso_date,
        default=None,
        metavar="YYYY-MM-DD",
        help="the day that the ages are counted to (default: today, UTC)",
    )
    listing.add_argument(
        "--format", choices=("text", "json"), default="text", help="output format"
    )

    promote = parts.add_parser(
        "promote",
        help="mark an observed record as promoted and name what it became",
    )
    promote.set_defaults(action=_promote)
    promote.add_argument(
        "id", metavar="ID", help="the record, its file name without .toml"
    )
    promote.add_argument(
        "--became",
        required=True,
        metavar="WHAT",
        help="an intent item or an evaluation of the unit, a decision record, or the "
        "repair as commit:<sha> or url:<url>",
    )
    promote.add_argument("--reason", default=None, help="a note on the step")
    _settle_options(promote)

    dismiss = parts.add_parser(
        "dismiss", help="mark an observed record as dismissed, with the reason"
    )
    dismiss.set_defaults(action=_dismiss)
    dismiss.add_argument(
        "id", metavar="ID", help="the record, its file name without .toml"
    )
    dismiss.add_argument(
        "--reason", required=True, help="why nothing follows from the observation"
    )
    _settle_options(dismiss)
