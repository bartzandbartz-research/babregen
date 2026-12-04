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

import hashlib
import os
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

import babregen._git as _git  # noqa: PLR0402 - the check reads "from babregen import" as the root package
from babregen.checks import check_unit
from babregen.reports import deletion_test
from babregen.review import coding, gate
from babregen.spec import RegenSpec, SpecError
from babregen.ui.project import below_project, packages, plain, read_toml, unit_stem

__all__ = [
    "CODING_NEXT",
    "COLUMNS",
    "GATE_COMMANDS",
    "GATE_NEXT",
    "OPERATOR_STEPS",
    "Cell",
    "PilotStatus",
    "ReviewDir",
    "UnitRow",
    "find_results",
    "pilot_status",
    "review_dirs",
    "review_id",
    "study_rows",
    "waits_for_operator",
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

_AGENT_STEPS = ("write-first", "write-second")
"""The next steps of a gate that wait for an agent of the operator: nothing refuses them, so
their reason is a wait and not a block."""

GATE_COMMANDS = {
    "assign": "babregen gate assign {dir}",
    "seal": "babregen gate seal {dir}",
}
"""The command line of each next step of a gate that the operator runs in a terminal, with
``{dir}`` for the gate directory below the project root."""

OPERATOR_STEPS = (*_AGENT_STEPS, *GATE_COMMANDS)
"""The next steps of a gate that nobody can take in the interface."""

_AGENT_HINT = (
    "An operator takes this step in a terminal, not in this interface. The page of the gate "
    "shows the prompt for the agent and the command that follows."
)
_COMMAND_HINT = "An operator runs this in a terminal, in the project root:"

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
    """One cell of a unit row.

    Attributes:
        text (str): What it shows.
        kind (str): ``ok``, ``result``, ``failed`` or ``""`` for a plain state.
        step (str): The step page that opens from the cell; ``""`` if there is none.
    """

    text: str
    kind: str = ""
    step: str = ""


@dataclass(frozen=True)
class UnitRow:
    """One module of a pilot.

    Attributes:
        module (str): The dotted module name, which is also the name of its unit.
        record (str): The path of the unit record below the project root, or ``""``.
        cells (tuple[Cell, ...]): One cell per column of `COLUMNS`.
        next (str): What comes next, in plain words; ``""`` if nothing does.
        blocked (str): Why the next step cannot be taken, or why a result is stale; else ``""``.
        where (tuple[str, int | None]): A file and line that the reason is about, for an
            editor link; ``("", None)`` if none.
        go (tuple[str, ...]): The step pages that the next step may be started from; the
            overview shows each as a link.
        review (str): The address of the gate directory that the next step is in; ``""`` if
            it is in none.
        label (str): What the reason is: ``blocked`` or ``waiting for``.
        hint (str): Where the next step is taken if it is not taken in the interface, in
            plain words; ``""`` if the links of the row are the way.
        command (str): The command line that `hint` is about; ``""`` if it names none.
    """

    module: str
    record: str = ""
    cells: tuple[Cell, ...] = ()
    next: str = ""
    blocked: str = ""
    where: tuple[str, int | None] = ("", None)
    go: tuple[str, ...] = ()
    review: str = ""
    label: str = "blocked"
    hint: str = ""
    command: str = ""

    @property
    def has_record(self) -> bool:
        return bool(self.record)


def review_id(kind: str, path: str) -> str:
    """The address of a review directory: ``gate-`` or ``coding-`` and ten hex digits of the
    hash of its path below the project."""
    return f"{kind}-{hashlib.sha256(path.encode('utf-8')).hexdigest()[:10]}"


@dataclass(frozen=True)
class ReviewDir:
    """A gate or a coding directory of the project, as its ``status`` reports it.

    Attributes:
        kind (str): ``gate`` or ``coding``.
        path (str): The directory below the project root.
        units (tuple[str, ...]): The units the directory is about, as its manifest names them.
        stage (str): The stage reached; ``unreadable`` if the status could not be made.
        next (str): The next step in plain words.
        blocked (str): Why it cannot be taken; ``""`` if nothing blocks it.
        facts (tuple[str, ...]): Counts that the pages show too.
        raw (ReviewStatus | None): The status itself, for the page of the directory; ``None``
            if it could not be made.
    """

    kind: str
    path: str
    units: tuple[str, ...]
    stage: str
    next: str
    blocked: str = ""
    facts: tuple[str, ...] = ()
    raw: gate.ReviewStatus | None = None

    @property
    def id(self) -> str:
        """The address of the directory: its kind and a hash of its path. A request names a
        directory by this and never by a path."""
        return review_id(self.kind, self.path)

    @property
    def label(self) -> str:
        """What `blocked` is: ``waiting for`` if an agent of the operator acts, else
        ``blocked``."""
        waits = self.raw is not None and self.raw.next_step in _AGENT_STEPS
        return "waiting for" if waits else "blocked"


@dataclass(frozen=True)
class PilotStatus:
    """One pilot with its modules.

    Attributes:
        package (str): The dotted name of the package directory.
        path (str): Its path below the project root; ``""`` if the directory is gone.
        rows (tuple[UnitRow, ...]): One row per module.
        problem (str): A reason shown instead of rows, for a pilot that is not found.
    """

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
    unreadable: list[tuple[str, str]] = field(default_factory=list)


def _read(found: Results, root: Path, path: Path) -> dict | None:
    """A table of a file of the project, or ``None`` after noting that it cannot be read:
    one corrupt file shows as unreadable and does not stop the page."""
    try:
        return read_toml(path)
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        found.unreadable.append((path.relative_to(root).as_posix(), str(exc)))
        return None


def find_results(root: Path, study: str = "") -> Results:
    """Walk ``regen/runs/`` once: mutation reports, run records and review directories.

    A mutation report is a file of ``regen/runs/mutate/`` or, for the study directory
    `study` (a path below the project root), of its directory ``mutation/``. What lies in
    the study comes last in each list, so that the result of the study is the one that a
    row of the overview shows. A directory named ``sealed`` or ``proposals`` is never
    entered.
    """
    found = Results()
    base = root / "regen" / "runs"
    places = [base / "mutate"] + ([root / study / "mutation"] if study else [])
    for here, dirs, files in os.walk(base):
        dirs[:] = sorted(d for d in dirs if d not in ("sealed", "proposals"))
        rel = Path(here).relative_to(root).as_posix()
        if "gate.toml" in files:
            found.gates.append(rel)
        if "coding.toml" in files:
            found.codings.append(rel)
        if "run.toml" in files and (run := _read(found, root, Path(here) / "run.toml")):
            found.runs.append((rel, run))
        if Path(here) in places:
            for name in sorted(files):
                path = Path(here) / name
                if name.endswith(".toml") and (report := _read(found, root, path)):
                    found.mutations.append((f"{rel}/{name}", report))
    if study:
        prefix = study + "/"
        found.gates.sort(key=lambda rel: rel.startswith(prefix))
        found.codings.sort(key=lambda rel: rel.startswith(prefix))
        found.mutations.sort(key=lambda entry: entry[0].startswith(prefix))
    return found


def _verdict(run: dict) -> str:
    accepted = run.get("accepted")
    if accepted is True:
        return "accepted"
    return "rejected" if accepted is False else str(run.get("status", "found"))


def study_rows(found: Results, study: str) -> list[list[str]]:
    """What the study directory `study` holds, one row for each result, from `found`.

    A row is the part of the study (``control``, ``mutation``, ``canary``, ``run`` or
    ``rescore``), the name of the directory or file, the unit and the result. The parts
    are the places that ``babregen report`` reads; a run record elsewhere in the
    directory is left out, as the report leaves it out.
    """
    parts = {
        study: "run",
        f"{study}/controls": "control",
        f"{study}/rescore": "rescore",
    }
    rows: list[list[str]] = []
    for rel, data in found.mutations:
        if rel.startswith(f"{study}/mutation/"):
            killed, planted = data.get("killed"), data.get("planted")
            rows.append(
                [
                    "mutation",
                    Path(rel).name,
                    str(data.get("unit", "")),
                    f"{killed} of {planted} killed",
                ]
            )
    for rel, data in found.runs:
        part = parts.get(Path(rel).parent.as_posix())
        if part is None or (part == "run" and data.get("protocol") == "score"):
            continue
        result = _verdict(data)
        if part == "run" and data.get("protocol") == "canary":
            part = "canary"
        elif part == "run":
            seed = data.get("generator", {}).get("seed", "")
            result = f"seed {seed}: {result}"
        rows.append([part, Path(rel).name, str(data.get("unit", "")), result])
    order = ("control", "mutation", "canary", "run", "rescore")
    return sorted(rows, key=lambda row: (order.index(row[0]), row[1]))


def _names_of(found: Results, root: Path, path: Path, table: str) -> tuple[str, ...]:
    entries = (_read(found, root, path) or {}).get(table, [])
    if not isinstance(entries, list):
        return ()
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
            units = _names_of(found, spec.root, spec.root / rel / f"{kind}.toml", table)
            try:
                s = status(spec, spec.root / rel)
            except Exception as exc:  # noqa: BLE001 - shown, not fatal
                out.append(
                    ReviewDir(kind, rel, units, "unreadable", "", plain(exc, spec.root))
                )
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
                    s.blocked or "", tuple(facts), s,
                )
            )  # fmt: skip
    return tuple(out)


def waits_for_operator(reviews: tuple[ReviewDir, ...]) -> bool:
    """Whether a gate waits for a step that the operator takes in a terminal: the state then
    changes without a request to the interface."""
    return any(
        r.kind == "gate" and r.raw is not None and r.raw.next_step in OPERATOR_STEPS
        for r in reviews
    )


def _about(names: tuple[str, ...], spec: RegenSpec, module: str) -> bool:
    return module in names or unit_stem(spec, module) in names


def _row(spec: RegenSpec, module: str, found: Results, reviews: tuple[ReviewDir, ...]):
    waits = Cell("waits")
    unit = spec.units.get(module)
    if unit is None:
        record = Cell("none", "result", "new-unit")
        return UnitRow(
            module, "", (record, *(waits,) * 6), f"write the unit record of {module}",
            go=("new-unit",),
        )  # fmt: skip
    rel = unit.source.resolve().relative_to(spec.root.resolve()).as_posix()
    try:
        findings = check_unit(spec, unit)
    except (OSError, KeyError, TypeError, ValueError, SpecError) as exc:
        # a record or a run file that the check cannot read: say so, and go on with the rest
        cells = (Cell("ok"), Cell("cannot run", "failed", "check"), *(waits,) * 5)
        why = f"check could not run for {module}: {type(exc).__name__}: {exc}"
        return UnitRow(
            module, rel, cells, "fix the file the check cannot read", why, go=("check",)
        )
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
    stem = unit_stem(spec, module)
    reports = [(p, d) for p, d in found.mutations if d.get("unit") == module]
    survivors, stale_report, damaged = None, "", ""
    if reports:
        path, data = reports[-1]
        counts = (data.get("planted"), data.get("killed"))
        planted, killed = 0, 0
        if (
            type(counts[0]) is int
            and type(counts[1]) is int
            and 0 <= counts[1] <= counts[0]
        ):
            planted, killed = int(counts[0]), int(counts[1])
        else:
            damaged = (
                f"{path}: planted and killed are not numbers that a report can hold"
            )
        survivors = planted - killed
        try:
            stale_report = "" if damaged else _stale_report(spec, path, data)
        except (OSError, TypeError, ValueError) as exc:
            damaged = f"{path}: {type(exc).__name__}: {exc}"
        text = f"{killed} of {planted}"
        mutated = (
            Cell("unreadable report", "failed", "mutate")
            if damaged
            else (
                Cell(f"stale: {text}", "result", "mutate")
                if stale_report
                else Cell(text, "ok" if not survivors else "result")
            )
        )
    else:
        mutated = Cell("not run", "", "mutate")
    mine = [r for r in reviews if r.kind == "gate" and _about(r.units, spec, module)]
    gated = (
        Cell(mine[-1].stage, "ok" if mine[-1].stage == "complete" else "result")
        if mine
        else Cell("none needed", "ok") if survivors == 0 else Cell("none")
    )
    runs = sorted(
        (d for p, d in found.runs if d.get("unit") in (stem, module)),
        key=lambda d: str(d.get("started", "")),
    )
    stale_run = [f for f in findings if f.id in ("PROV08", "PROV09")]
    if runs:
        accepted = runs[-1].get("accepted")
        word = (
            "accepted"
            if accepted is True
            else (
                "rejected"
                if accepted is False
                else str(runs[-1].get("status", "found"))
            )
        )
        ran = (
            Cell(f"stale: {word}", "result", "score")
            if stale_run
            else Cell(word, "ok" if accepted is True else "result")
        )
    else:
        ran = Cell("not run", "", "score")
    coded = [r for r in reviews if r.kind == "coding" and _about(r.units, spec, module)]
    coding_cell = (
        Cell(coded[-1].stage, "ok" if coded[-1].stage == "complete" else "result")
        if coded
        else Cell("none needed", "ok") if runs and ran.text == "accepted" else Cell("waits" if not runs else "none")
    )  # fmt: skip
    cells = (Cell("ok"), checked, deleted, mutated, gated, ran, coding_cell)

    def row(next_step: str, blocked: str = "", *go: str) -> UnitRow:
        return UnitRow(module, rel, cells, next_step, blocked, ("", None), go)

    if not reports:
        return row(f"run the mutation analysis of {stem}", "", "mutate")
    if damaged:
        return row(f"run the mutation analysis of {stem} again", damaged, "mutate")
    if stale_report:
        return row(f"run the mutation analysis of {stem} again", stale_report, "mutate")
    if survivors and not mine:
        return row(
            f"start the gate for the {survivors} survivors of {stem}", "", "gate-start"
        )
    if mine and mine[-1].stage != "complete":
        last = mine[-1]
        step = last.raw.next_step if last.raw is not None else ""
        command = GATE_COMMANDS.get(step, "").replace("{dir}", last.path)
        hint = _AGENT_HINT if step in _AGENT_STEPS else _COMMAND_HINT if command else ""
        return UnitRow(
            module, rel, cells, f"gate: {last.next}", last.blocked,
            review=last.id, label=last.label, hint=hint, command=command,
        )  # fmt: skip
    if not runs:
        return row(f"judge a candidate or regenerate {stem}", "", "score", "local")
    if stale_run:
        return row(
            f"judge or regenerate {stem} again", stale_run[0].message, "score", "local"
        )
    if ran.text == "rejected" and not coded:
        return row("code the failure of the rejected run", "", "coding-start")
    if coded and coded[-1].stage != "complete":
        return UnitRow(
            module, rel, cells, f"coding: {coded[-1].next}", coded[-1].blocked,
            review=coded[-1].id,
        )  # fmt: skip
    return UnitRow(module, rel, cells)


_OBJECT = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
"""A full object name: the only form of ``base`` that a mutation report may name."""


def _stale_report(spec: RegenSpec, path: str, data: dict) -> str:
    """Why a mutation report no longer describes its module, or ``""`` if it still does.

    A report is stale when it was made from a tree with uncommitted changes, when the
    module no longer has the recorded hash, or when the module or its evaluations differ
    from the recorded commit. The reason is worded for the person.

    A report is a file of the project, so nothing in it is trusted: the module and the
    evaluations must be plain paths below the project, and ``base`` a full object name that
    git resolves to a commit (it reaches git behind ``--end-of-options``, the paths behind
    ``--`` as literal paths). Anything else is reported as a stale report with that reason.
    """
    module = data.get("module", "")
    evaluations = data.get("evaluations", [])
    day = Path(path).name[:10]
    when = f" of {day}" if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", day) else ""
    named = [module, *(evaluations if isinstance(evaluations, list) else [None])]
    if not all(below_project(x) for x in named):
        return (
            f"The mutation report{when} names a module or an evaluation that is not a "
            "path below the project, so it cannot be compared. Run mutate again."
        )
    name = Path(module).name
    if data.get("dirty"):
        return (
            f"The mutation report{when} was made from a tree with uncommitted changes. "
            "Commit first, then run mutate again."
        )
    target = spec.root / module
    recorded = data.get("module_sha256")
    if target.is_file() and recorded != hashlib.sha256(target.read_bytes()).hexdigest():
        return (
            f"The mutation report{when} was made from another {name}. Run mutate again."
        )
    base = data.get("base", "")
    if base:
        if not isinstance(base, str) or not _OBJECT.fullmatch(base):
            return (
                f"The mutation report{when} names a base that is not a commit id, so it "
                "cannot be compared. Run mutate again."
            )
        found = _git.run(
            spec.root, "rev-parse", "--verify", "--end-of-options", f"{base}^{{commit}}"
        )
        if found.returncode != 0:
            return (
                f"The mutation report{when} was made from the commit {base[:12]}, which "
                "this repository does not have. Run mutate again."
            )
        changed = _git.run(
            spec.root, "--literal-pathspecs", "diff", "--quiet", found.stdout.strip(),
            "--", module, *evaluations,
        )  # fmt: skip
        if changed.returncode == 1:
            return (
                f"The module or its evaluations changed since the commit {base[:12]} that "
                f"the mutation report{when} was made from. Run mutate again."
            )
    return ""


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
