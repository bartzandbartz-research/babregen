# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The overview: what is done and what is next for every unit of the pilots.

A unit row has one cell per column of the overview (record, check, deletion test, mutation,
gate, run, coding). The first step that is not done decides the line of the unit and says
what comes next; the steps after it show "waits". The overview proposes mutation and gate
before regeneration and blocks only on a real precondition: a missing or faulty record
blocks every step, and a deletion test that finds gaps blocks the regeneration run alone.

The state of a gate or coding directory comes from `babregen.review.gate.status` and
`babregen.review.coding.status` and from nothing else: this module never opens a file
below ``sealed/`` or ``proposals/`` and reads only the names that the two ``status``
functions read. The results of ``mutate`` and ``score`` are shown as they are found; whether
one is stale is judged by the step pages of a later stage.
"""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from babregen._tools import ConfigurationError
from babregen.checks import check_unit
from babregen.reports import deletion_test
from babregen.review import coding, gate
from babregen.spec import RegenSpec, SpecError
from babregen.ui.project import packages

__all__ = [
    "CODING_NEXT",
    "COLUMNS",
    "GATE_NEXT",
    "Cell",
    "PilotStatus",
    "ReviewDir",
    "UnitRow",
    "find_results",
    "pilot_status",
    "review_dirs",
]

COLUMNS = ("record", "check", "deletion", "mutation", "gate", "run", "coding")
"""The columns of the overview, in the order of the steps."""

GATE_NEXT = {
    "write-first": "waiting for the operator: the first agent writes its proposal",
    "assign": "waiting for the operator: babregen gate assign",
    "write-second": "waiting for the operator: the second agent writes its proposal",
    "seal": "waiting for the operator: babregen gate seal",
    "commit-seal": "commit seal.toml",
    "push-seal": "push the commit of seal.toml",
    "page": "build the next page",
    "intake": "rate the page and take in the answers",
    "commit-rating": "commit the rating",
    "commit-last": "commit the last rating, verdicts.toml and sealed/",
    "check": "run gate check",
    "none": "nothing: the gate is complete",
}
"""What each next step of a gate directory means, in plain words."""

CODING_NEXT = {
    "page": "build the next page",
    "intake": "answer on the page and take in the answers",
    "commit-answers": "commit answers-own.toml",
    "propose": "waiting for the agent: it writes the proposals",
    "check": "run coding check",
    "commit-final": "commit answers-final.toml",
    "none": "nothing: the coding is complete",
}
"""What each next step of a coding directory means, in plain words."""


@dataclass(frozen=True)
class Cell:
    """One cell of a unit row."""

    text: str
    kind: str = ""
    step: str = ""


@dataclass(frozen=True)
class UnitRow:
    """One module of a pilot."""

    module: str
    record: str = ""
    cells: tuple[Cell, ...] = ()
    next: str = ""
    blocked: str = ""
    where: tuple[str, int | None] = ("", None)

    @property
    def has_record(self) -> bool:
        return bool(self.record)


@dataclass(frozen=True)
class ReviewDir:
    """A gate or a coding directory of the project, as its ``status`` reports it."""

    kind: str
    path: str
    units: tuple[str, ...]
    stage: str
    next: str
    blocked: str = ""
    facts: tuple[str, ...] = ()


@dataclass(frozen=True)
class PilotStatus:
    """One pilot with its modules."""

    package: str
    path: str
    rows: tuple[UnitRow, ...] = ()
    problem: str = ""


@dataclass
class Results:
    """What lies below ``regen/runs/``: found by name, nothing read below the two bans."""

    mutations: list[tuple[str, dict]] = field(default_factory=list)
    runs: list[tuple[str, dict]] = field(default_factory=list)
    gates: list[str] = field(default_factory=list)
    codings: list[str] = field(default_factory=list)


def _toml(path: Path) -> dict:
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
        return {}


def find_results(root: Path) -> Results:
    """Walk ``regen/runs/`` once: mutation reports, run records and review directories.

    A directory named ``sealed`` or ``proposals`` is never entered.
    """
    found = Results()
    base = root / "regen" / "runs"
    for here, dirs, files in os.walk(base):
        dirs[:] = sorted(d for d in dirs if d not in ("sealed", "proposals"))
        rel = Path(here).relative_to(root).as_posix()
        if "gate.toml" in files:
            found.gates.append(rel)
        if "coding.toml" in files:
            found.codings.append(rel)
        if "run.toml" in files:
            found.runs.append((rel, _toml(Path(here) / "run.toml")))
        if Path(here) == base / "mutate":
            for name in sorted(files):
                if name.endswith(".toml"):
                    found.mutations.append((f"{rel}/{name}", _toml(Path(here) / name)))
    return found


def _names_of(path: Path, table: str) -> tuple[str, ...]:
    entries = _toml(path).get(table, [])
    return tuple(
        sorted({str(e["unit"]) for e in entries if isinstance(e, dict) and "unit" in e})
    )


def review_dirs(spec: RegenSpec, found: Results | None = None) -> tuple[ReviewDir, ...]:
    """Every gate and coding directory below ``regen/runs/`` with its status.

    The stage, the next step and the reason come from the two ``status`` functions of the
    review engine. A directory whose status cannot be made shows as ``unreadable`` with
    the reason.
    """
    found = found or find_results(spec.root)
    out = []
    for kind, paths, status, nexts, table in (
        ("gate", found.gates, gate.status, GATE_NEXT, "report"),
        ("coding", found.codings, coding.status, CODING_NEXT, "run"),
    ):
        for rel in paths:
            units = _names_of(spec.root / rel / f"{kind}.toml", table)
            try:
                s = status(spec, spec.root / rel)
            except (ConfigurationError, SpecError, gate.Failed) as exc:
                out.append(ReviewDir(kind, rel, units, "unreadable", "", str(exc)))
                continue
            facts = []
            if s.survivors is not None:
                facts.append(f"{s.survivors} survivors")
            if s.drawn is not None:
                facts.append(f"{s.drawn} drawn")
            if s.runs is not None:
                facts.append(f"{s.runs} runs")
            if s.proposals is not None:
                facts.append("a proposal is present" if s.proposals else "no proposal")
            if s.proposals_pass is not None:
                facts.append(
                    "the proposals pass" if s.proposals_pass else "the check fails"
                )
            out.append(
                ReviewDir(
                    kind, rel, units, s.stage, nexts.get(s.next_step, s.next_step),
                    s.blocked or "", tuple(facts),
                )
            )  # fmt: skip
    return tuple(out)


def _stem(spec: RegenSpec, module: str) -> str:
    return module.removeprefix(spec.architecture.package + ".")


def _about(names: tuple[str, ...], spec: RegenSpec, module: str) -> bool:
    return module in names or _stem(spec, module) in names


def _row(spec: RegenSpec, module: str, found: Results, reviews: tuple[ReviewDir, ...]):
    waits = Cell("waits")
    unit = spec.units.get(module)
    if unit is None:
        record = Cell("none", "result", "new-unit")
        return UnitRow(
            module, "", (record, *(waits,) * 6), f"write the unit record of {module}"
        )
    rel = unit.source.resolve().relative_to(spec.root.resolve()).as_posix()
    findings = check_unit(spec, unit)
    errors = [f for f in findings if f.level == "error"]
    if errors:
        first = errors[0]
        reason = (
            f"check finds {len(errors)} errors in {first.path}. The first is at line "
            f"{first.line}: {first.id} {first.message}. Fix it in VS Code, then run check."
            if first.line is not None
            else f"check finds {len(errors)} errors in {first.path}: {first.id} "
            f"{first.message}. Fix it in VS Code, then run check."
        )
        cells = (
            Cell("ok"),
            Cell(f"{len(errors)} errors", "failed", "check"),
            *(waits,) * 5,
        )
        return UnitRow(
            module, rel, cells, "fix the record", reason, (first.path, first.line)
        )
    checked = Cell(
        "ok" if not findings else f"{len(findings)} warnings",
        "ok" if not findings else "result",
        "check",
    )
    gaps = deletion_test(spec, module)
    deleted = (
        Cell("regenerable", "ok", "deletion-test")
        if gaps.regenerable
        else Cell(f"{len(gaps.gaps)} gaps", "result", "deletion-test")
    )
    stem = _stem(spec, module)
    reports = [(p, d) for p, d in found.mutations if d.get("unit") == module]
    survivors = None
    if reports:
        data = reports[-1][1]
        planted, killed = int(data.get("planted", 0)), int(data.get("killed", 0))
        survivors = planted - killed
        mutated = Cell(f"{killed} of {planted}", "ok" if not survivors else "result")
    else:
        mutated = Cell("not run")
    mine = [r for r in reviews if r.kind == "gate" and _about(r.units, spec, module)]
    gated = Cell(mine[-1].stage, "ok" if mine[-1].stage == "complete" else "result") if mine else (
        Cell("none needed", "ok") if survivors == 0 else Cell("none")
    )  # fmt: skip
    runs = [d for p, d in found.runs if d.get("unit") in (stem, module)]
    if runs:
        last = runs[-1]
        ran = (
            Cell("accepted", "ok")
            if last.get("accepted") is True
            else (
                Cell("rejected", "result")
                if last.get("accepted") is False
                else Cell(str(last.get("status", "found")))
            )
        )
    else:
        ran = Cell("not run")
    coded = [r for r in reviews if r.kind == "coding" and _about(r.units, spec, module)]
    coding_cell = (
        Cell(coded[-1].stage, "ok" if coded[-1].stage == "complete" else "result")
        if coded
        else Cell("none needed", "ok") if runs and ran.text == "accepted" else Cell("waits" if not runs else "none")
    )  # fmt: skip
    cells = (Cell("ok"), checked, deleted, mutated, gated, ran, coding_cell)
    if not reports:
        return UnitRow(
            module, rel, cells,
            f"run the mutation analysis: babregen mutate {stem} (the button comes with a later stage)",
        )  # fmt: skip
    if survivors and not mine:
        return UnitRow(
            module, rel, cells,
            f"start the gate for the {survivors} survivors of {stem}: babregen gate start "
            "(the pages of this step come with a later stage)",
        )  # fmt: skip
    if mine and mine[-1].stage != "complete":
        return UnitRow(module, rel, cells, f"gate: {mine[-1].next}", mine[-1].blocked)
    if not runs:
        return UnitRow(module, rel, cells, f"judge a candidate or regenerate {stem}: babregen score or local")  # fmt: skip
    if ran.text == "rejected" and not coded:
        return UnitRow(module, rel, cells, "code the failure of the rejected run: babregen coding start")  # fmt: skip
    if coded and coded[-1].stage != "complete":
        return UnitRow(
            module, rel, cells, f"coding: {coded[-1].next}", coded[-1].blocked
        )
    return UnitRow(module, rel, cells)


def pilot_status(
    spec: RegenSpec, pilots: tuple[str, ...], reviews: tuple[ReviewDir, ...] = (),
    found: Results | None = None,
) -> tuple[PilotStatus, ...]:  # fmt: skip
    """The status of every chosen pilot, in the order chosen."""
    found = found or find_results(spec.root)
    by_name = {package.name: package for package in packages(spec)}
    result = []
    for pilot in pilots:
        package = by_name.get(pilot)
        if package is None:
            result.append(
                PilotStatus(pilot, "", problem="this package directory was not found")
            )
            continue
        rows = tuple(_row(spec, module, found, reviews) for module in package.modules)
        result.append(PilotStatus(pilot, package.path, rows))
    return tuple(result)
