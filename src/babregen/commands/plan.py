# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""``babregen plan [FILE]``: the plan of a study in ``regen/ui.toml``, read or written.

Without an argument the command prints the protocol record, the study directory and the
plan of ``regen/ui.toml`` in words. With a plan file, ``--protocol`` or ``--study`` it
writes these values through `babregen.studyplan.write_ui`, so a study is prepared in a
terminal without an editor. The graphical interface of the package babregen-slm reads and
writes the same file through the same function.
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import replace
from pathlib import Path

import babregen.studyplan as config
from babregen._tools import ConfigurationError
from babregen.commands import add_command, position
from babregen.commands._output import print_exact
from babregen.spec import RegenSpec, SpecError, similar

__all__ = ["register"]


def _plan_file(spec: RegenSpec, name: str) -> config.StudyPlan:
    """The plan of the file `name` (``-``: standard input), checked against the records."""
    if name == "-":
        text, shown = sys.stdin.read(), "standard input"
    else:
        shown = name
        try:
            text = Path(name).read_text(encoding="utf-8")
        except UnicodeDecodeError as exc:
            raise SpecError(f"{name} is not UTF-8 text ({exc.reason})") from exc
        except OSError as exc:
            raise SpecError(f"cannot read {name}: {exc.strerror}") from exc
    plan = config.load_plan(text, shown)
    named = [*plan.units, *(control.unit for control in plan.controls)]
    for unit in dict.fromkeys(named):
        if unit not in spec.units:
            raise SpecError(
                f"{shown}: the plan names the unit '{unit}', which has no unit record",
                suggestion=similar(unit, spec.units),
            )
    return plan


def _said(ui: config.UiConfig, spec: RegenSpec) -> list[str]:
    """The three values of a study as lines: the record, the directory and the plan."""
    missing = "" if ui.protocol in spec.decisions else " (no such decision record)"
    lines = [
        f"protocol record: {ui.protocol}{missing}",
        f"study directory: {ui.study_dir or 'none'}",
    ]
    if ui.plan is None:
        return [*lines, "plan: none (regen/ui.toml has no table [plan])"]
    words = "\n".join(config.plan_words(ui.plan))
    return [*lines, "plan:", *(f"  {line}" for line in words.splitlines())]


def _run(args: argparse.Namespace, spec: RegenSpec) -> int:
    root = spec.root
    current = config.load_ui(root)
    if args.file is None and args.protocol is None and args.study is None:
        if args.dry_run:
            raise SpecError("--dry-run needs a plan file, --protocol or --study")
        print("\n".join(_said(current, spec)))
        return 0
    plan = current.plan if args.file is None else _plan_file(spec, args.file)
    protocol = current.protocol if args.protocol is None else args.protocol
    if args.protocol is not None and protocol not in spec.decisions:
        raise SpecError(
            f"--protocol: regen/decisions/{protocol}.toml does not exist; write the "
            "record first (babregen new-decision)",
            suggestion=similar(protocol, spec.decisions),
        )
    study = current.study if args.study is None else args.study
    if plan is not None and not study:
        raise SpecError(
            "a plan needs the study directory: give --study NAME, a name below "
            "regen/runs/ such as study"
        )
    try:
        wanted = replace(current, protocol=protocol, study=study, plan=plan)
    except ValueError as exc:
        raise ConfigurationError(str(exc)) from exc
    if args.dry_run:
        print_exact(config.dump_ui(wanted))
        return 0
    same = config.ui_unchanged(root, wanted)
    path = config.write_ui(root, wanted).relative_to(root).as_posix()
    print(f"{path} says this already; it was not written" if same else f"wrote {path}")
    print("\n".join(_said(wanted, spec)))
    record = f"regen/decisions/{wanted.protocol}.toml"
    print(
        f"next: compare the plan with the clauses of {record}, which stays the "
        f"authority, and commit {path} before the first result of the study"
        if wanted.plan is not None
        else f"next: commit {path} before the first result of the study"
    )
    return 0


@position(21)
def register(sub: argparse._SubParsersAction) -> None:
    """Add the ``plan`` command."""
    command = add_command(
        sub,
        "plan",
        _run,
        help="show the plan of a study in regen/ui.toml, or write it from a plan file",
        description="Without an argument: print the protocol record, the study directory "
        "and the plan of regen/ui.toml in words. With FILE, --protocol or --study: write "
        "these values to regen/ui.toml and keep the others. The graphical interface of babregen-slm "
        "reads and writes the same file.",
    )
    command.add_argument(
        "file",
        nargs="?",
        default=None,
        metavar="FILE",
        help="a plan file: TOML with the one table [plan], as it stands in regen/ui.toml "
        "(-: standard input); it replaces the plan of regen/ui.toml",
    )
    command.add_argument(
        "--protocol",
        default=None,
        metavar="ID",
        help="the id of the decision record that fixes the protocol of the study",
    )
    command.add_argument(
        "--study",
        default=None,
        metavar="NAME",
        help="the name of the study directory below regen/runs/, such as study",
    )
    command.add_argument(
        "--dry-run",
        action="store_true",
        help="print the text of regen/ui.toml that would be written and write nothing",
    )
