# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""What a study directory holds, as one report: ``babregen report DIR``.

A study is a directory below ``regen/runs/`` in which the steps of a protocol leave their
files. `read_study` reads them by their place:

- ``DIR/<run>/run.toml``: a run of ``babregen local``; one with the protocol ``canary`` is
  a canary. Next to it, ``evaluations-<n>.txt`` names the evaluations that the candidate
  of attempt n fails, ``<module>-<n>.py`` is that candidate, ``sessions.jsonl`` holds the
  replies of the generator, and ``report.md`` is its gap report;
- ``DIR/controls/<name>/run.toml``: a control scored with ``babregen score``. A name that
  ends in ``-positive`` is expected to be accepted, one that ends in ``-negative`` to be
  rejected; another name carries no expectation. The plan of ``regen/ui.toml`` states the
  expectation before the name does, if ``DIR`` is the study of that file;
- ``DIR/mutation/<file>.toml``: a result of ``babregen mutate --out``;
- ``DIR/rescore/<run>/run.toml``: a run scored again with ``babregen rescore --out``;
- ``DIR/gate/`` and ``DIR/coding/``: the review directories of the two human steps.

A part that is missing is "not done", never an error: the report of an unfinished study
says what is left. `report_markdown` and `report_html` give the same sections: the
protocol and the freeze, the drafts of the unit records, the controls, the mutation
analysis, the runs and their reproduction, the gate, the coding, the deviations from the
protocol that the files show, the recommendations and the limits. `report_document` gives
them as data. `study_charts` gives the charts of these numbers.

The four research questions of a study are `RESEARCH_QUESTIONS`. A section that answers
one opens with a line that names it: the drafts answer RQ1, the mutation analysis and the
gate RQ2, the runs RQ3 and the coding RQ4. The report states them near its top.

Everything here is deterministic and reads only. The recommendations come from fixed
rules: the consequences of a verdict and of a category are those of
`babregen.review.results`, and every recommendation names the finding it rests on, with
its counts, what to do, and how to see that it worked. A
report is no check: it trusts the files, and ``babregen gate check``, ``babregen coding
check`` and ``babregen rescore`` verify them. `model_summary` wraps a text that a language
model wrote from the report, so that a reader sees who wrote it and which of its numbers
the report does not hold; the model is called elsewhere (``babregen.drivers``).
"""

from __future__ import annotations

import difflib
import hashlib
import json
import re
import tomllib
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from html import escape
from pathlib import Path
from typing import TypedDict, TypeGuard

import babregen._git as _git  # noqa: PLR0402 - the check reads "from babregen import" as the root package
from babregen._tools import ConfigurationError, ExternalToolError
from babregen.figures import Chart, Series, chart_svg
from babregen.redraft import (
    DraftComparison,
    redraft,
    redraft_cells,
    redraft_lines,
)
from babregen.review import vocab
from babregen.review.results import CATEGORY_ACTIONS, VERDICT_ACTIONS
from babregen.review.runs import failing_evaluations
from babregen.spec import RegenSpec, SpecError
from babregen.studyfacts import (
    expected_verdict,
    in_order,
    reproduction,
    survivor_count,
    survivors,
)
from babregen.studyplan import load_ui

__all__ = [
    "REPORT_FORMAT",
    "RESEARCH_QUESTIONS",
    "ModelSummary",
    "Recommendation",
    "Study",
    "model_summary",
    "read_study",
    "report_document",
    "report_html",
    "report_markdown",
    "study_charts",
]

REPORT_FORMAT = 1
"""The number of the JSON format of `report_document`."""

RESEARCH_QUESTIONS = {
    "RQ1": (
        "Which part of a unit record can the tool draft from the code and which part is "
        "left to the maintainer to author or approve?"
    ),
    "RQ2": (
        "Do the durable evaluations of a unit notice a wrong implementation and what do "
        "the mutants that survive mean?"
    ),
    "RQ3": (
        "Can a local open-weight language model rebuild a deleted module from the "
        "records, with up to two repairs, under a protocol fixed in advance?"
    ),
    "RQ4": "What does a rejected run show about the records and about the generator?",
}
"""The four research questions of a study, by id.

A section of the report that answers one opens with a line that names it.
"""

Row = Mapping[str, object]
"""A record as it was read from a TOML file."""


def _iterable(value: object) -> Iterable[object]:
    """`value` if it is iterable, else the TypeError that iterating it raises."""
    if isinstance(value, Iterable):
        return value
    raise TypeError(f"'{type(value).__name__}' object is not iterable")


def _float(value: object) -> float:
    """``float(value)`` for what TOML holds; a TypeError for a list or a table."""
    if isinstance(value, (str, int, float)):
        return float(value)
    raise TypeError(
        f"float() argument must be a string or a real number, not '{type(value).__name__}'"
    )


def _int(value: object) -> int:
    """``int(value)`` for what TOML holds; a TypeError for a list or a table."""
    if isinstance(value, (str, int, float)):
        return int(value)
    raise TypeError(
        f"int() argument must be a string or a real number, not '{type(value).__name__}'"
    )


def _count(table: Row, key: str) -> int | None:
    """The integer under `key`, or None if the key is missing or holds anything else."""
    value = table.get(key)
    return value if type(value) is int else None


def _counts(table: Row, *keys: str) -> tuple[int, ...] | None:
    """The integers under all of `keys`, or None if one is missing or no integer."""
    found = [_count(table, key) for key in keys]
    return None if None in found else tuple(n for n in found if n is not None)


def _passed_of_run(table: Row) -> str:
    """``passed/run`` for the keys ``evaluations_*`` of `table`, ``-`` if it lacks them.

    The evaluations that ran are the passed, the failed, the errors and the skipped ones.
    """
    found = _counts(
        table, "evaluations_passed", "evaluations_failed", "evaluations_errors"
    )
    if found is None:
        return "-"
    return f"{found[0]}/{sum(found) + (_count(table, 'evaluations_skipped') or 0)}"


def _evaluations_course(tables: Sequence[Row]) -> str:
    """The `_passed_of_run` of each attempt, joined; ``-`` without an attempt."""
    return ", ".join(_passed_of_run(t) for t in tables) or "-"


def _session_sum(record: Row, key: str, whole: bool) -> float | None:
    """The sum of `key` over the sessions of `record`; None unless every session holds it.

    With `whole` the values must be integers, else any number but a truth value.
    """
    values: list[float] = []
    for session in _tables(record, "session"):
        value = session.get(key)
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or (whole and not isinstance(value, int))
        ):
            return None
        values.append(float(value))
    return sum(values) if values else None


def _tokens(record: Row, key: str) -> int | None:
    """The tokens of `key` summed over the sessions of `record`; None if one is missing."""
    total = _session_sum(record, key, True)
    return None if total is None else int(total)


def _triple(table: Row, *keys: str) -> tuple[int, int, int] | None:
    found = _counts(table, *keys)
    return None if found is None else (found[0], found[1], found[2])


def _pair(table: Row, *keys: str) -> tuple[int, int] | None:
    found = _counts(table, *keys)
    return None if found is None else (found[0], found[1])


def _timed_out(report: Row) -> int | None:
    """The mutants that the time limit killed; None if no mutant of `report` has a detail."""
    mutants = _tables(report, "mutant")
    if not any("detail" in m for m in mutants):
        return None
    return sum(1 for m in mutants if m.get("killed") and m.get("detail") == "timeout")


def _run_key(spec: RegenSpec, name: str, record: Row) -> tuple[str, int, int, str, str]:
    """Sort key of a run: its unit, then its seed as a number, then its name."""
    seed = _table(record, "generator").get("seed", "")
    number = seed if type(seed) is int else 0
    return (
        _full_unit(spec, str(record.get("unit", ""))),
        0 if type(seed) is int else 1,
        number,
        str(seed),
        name,
    )


_Failing = tuple[str, str, str]
"""A failing evaluation: the file, the name of the test and the last line of its crash."""


class _ProtocolRow(TypedDict):
    record: str
    title: str
    approved_by: str
    status: str
    base: tuple[str, ...]
    tags: tuple[str, ...]
    versions: tuple[str, ...]
    models: tuple[tuple[str, str], ...]
    context_lengths: tuple[str, ...]
    attempts: tuple[str, ...]
    mutate_timeouts: tuple[str, ...]
    started: str
    finished: str


class _ControlRow(TypedDict):
    name: str
    unit: str
    accepted: object
    expected: bool | None
    evaluations: str


class _CanaryRow(TypedDict):
    name: str
    status: object


class _MutantRow(TypedDict):
    id: str
    line: object
    operator: str
    original: str
    mutated: str


class _MutationRow(TypedDict):
    unit: str
    planted: object
    killed: object
    baseline: int | None
    timed_out: int | None
    survivors: tuple[str, ...]
    evaluations: tuple[object, ...]
    file: str
    module: str
    details: tuple[_MutantRow, ...]


class _RunRow(TypedDict):
    name: str
    unit: str
    seed: object
    status: object
    accepted: object
    attempts: int
    reproduction: str
    evaluations: str
    seconds: float | None
    input_tokens: int | None
    output_tokens: int | None
    abort_class: str
    final_attempt: int | None
    final_sha256: str
    unit_tests: tuple[int, int, int] | None
    dependents: tuple[int, int] | None
    control_evaluations: str
    control_dependents: tuple[int, int] | None


class _VerdictRow(TypedDict):
    unit: str
    id: str
    verdict: str
    reason: str


class _CategoryRow(TypedDict):
    run: str
    unit: str
    category: str
    confidence: str
    reason: str


class _AttemptRow(TypedDict):
    run: str
    unit: str
    n: object
    scored: bool
    candidate_class: str
    failed: object
    errors: object
    failing: tuple[_Failing, ...]
    fences: tuple[int, ...]
    fence_lengths: tuple[int, ...]


class _RepairRow(TypedDict):
    run: str
    unit: str
    files: tuple[str, ...]
    removed: tuple[str, ...]
    added: tuple[str, ...]


class _GapReportRow(TypedDict):
    run: str
    unit: str
    items: tuple[str, ...]


class _IntentRow(TypedDict):
    unit: str
    id: str
    invariant: str
    evaluations: tuple[str, ...]
    at: str


@dataclass(frozen=True)
class Recommendation:
    """One thing to do after a study, and the finding it rests on.

    Attributes:
        place (str): Where the change is due: ``specification``, ``generator``,
            ``harness`` (the words of `babregen.review.results.PLACES`), ``code`` for
            the module of a unit, ``study`` for a step of the study that is left, or
            ``report`` for a statement that the written results need.
        finding (str): What the files show, with its counts.
        action (str): What the maintainer can do.
        where (str): The files or the command that the action concerns.
        priority (str): ``high`` if the finding puts a verdict of the study in doubt,
            stands behind a rejected run or names a promise that no evaluation guards;
            ``medium`` if a step of the study is left or the finding costs attempts
            without a rejected run; ``low`` if nothing is required.
        evidence (tuple[str, ...]): The facts behind the finding: a failure text, an
            intent item, the changed line of a mutant, the attempts of a run.
        check (str): How the maintainer sees that the action worked; empty if the tool
            has no such test.

    Examples:
        ```{python}
        from babregen.study import Recommendation

        item = Recommendation("study", "3 survivors have no verdict", "run the gate",
                              "babregen gate start")
        print(item.place, item.priority, item.evidence)
        ```
    """

    place: str
    finding: str
    action: str
    where: str
    priority: str = "medium"
    evidence: tuple[str, ...] = ()
    check: str = ""


@dataclass(frozen=True)
class Study:
    """The numbers of a study directory, as `read_study` found them.

    The rows are mappings with the keys named below; a value that the files do not give
    is ``""`` or None.

    Attributes:
        path (str): The directory, relative to the project root.
        protocol (Mapping[str, object]): ``record`` (the id of the protocol record of the
            runs), ``title``, ``approved_by``, ``status``, ``base`` (the base commits of
            the runs, the controls and the mutation analysis), ``tags`` (the tags on the
            first base commit), ``versions`` (the babregen versions), ``models`` (pairs of
            model and hash), ``context_lengths``, ``started`` and ``finished`` (the first
            and the last time of a run).
        controls (tuple[Mapping[str, object], ...]): ``name``, ``unit``, ``accepted``,
            ``expected`` (True, False or None) and ``evaluations`` (the evaluations that
            passed of those that ran, for each attempt, as ``10/10``; ``-`` if the
            record does not hold them).
        mutation (tuple[Mapping[str, object], ...]): ``unit``, ``planted``, ``killed``,
            ``survivors`` (the ids), ``evaluations``, ``file``, ``module`` (the path of
            the module), ``baseline`` (the evaluations that pass on the unchanged
            module, or None), ``timed_out`` (the mutants that the time limit killed, or
            None if the report holds no ``detail``) and ``details`` (one mapping for each
            survivor: ``id``, ``line``, ``operator``, ``original``, ``mutated``).
        canaries (tuple[Mapping[str, object], ...]): ``name``, ``status``.
        runs (tuple[Mapping[str, object], ...]): ``name``, ``unit``, ``seed``,
            ``status``, ``accepted`` (None without a verdict), ``attempts``,
            ``reproduction`` (``reproduced``, ``differs``, ``not done`` or ``-``),
            ``evaluations`` (the evaluations that passed of those that ran, for each
            attempt, as ``8/10, 10/10``; ``-`` for an attempt without counts),
            ``seconds``, ``input_tokens`` and ``output_tokens`` (summed over the
            sessions, None unless every session holds the key), ``abort_class`` (``""``
            unless aborted), ``final_attempt`` and ``final_sha256`` (of the final
            candidate, None or ``""`` without one), ``unit_tests`` (passed, failed,
            errors) and ``dependents`` (passed, failed) of the final candidate, and
            ``control_evaluations`` and ``control_dependents`` (the original module at
            the base, as the run records it). A value that the record does not hold is
            None or ``-``. The rows are sorted by unit, seed as a number, and name.
        gate (str): ``not done``, ``open`` or ``complete``.
        verdicts (tuple[Mapping[str, object], ...]): ``unit``, ``id``, ``verdict``,
            ``reason``.
        coding (str): ``not done``, ``open`` or ``complete``.
        categories (tuple[Mapping[str, object], ...]): ``run``, ``unit``, ``category``,
            ``confidence``, ``reason``.
        deviations (tuple[str, ...]): What the files show against the protocol.
        recommendations (tuple[Recommendation, ...]): What follows, from fixed rules, in
            the order of the report: by place, and by priority within a place.
        attempts (tuple[Mapping[str, object], ...]): One row for each attempt of a run:
            ``run``, ``unit``, ``n``, ``scored`` (a module was written and evaluated),
            ``candidate_class`` (why none was, for example ``no_module``), ``failed``
            and ``errors`` (the counts of the record), ``failing`` (for each failing
            evaluation that ``evaluations-<n>.txt`` lists: its file, its name and the
            last line of the failure), ``fences`` (for a ``no_module`` attempt, the
            number of backticks of each fence line of the reply in ``sessions.jsonl``)
            and ``fence_lengths`` (the backticks of the opening and of the closing
            fence where the record of the attempt says that they differ).
        repairs (tuple[Mapping[str, object], ...]): One row for each run whose first
            scored candidate fails and a later one passes: ``run``, ``unit``, ``files``
            (the two candidates, relative to the project root), ``removed`` and
            ``added`` (the lines of code that differ, without comments).
        gap_reports (tuple[Mapping[str, object], ...]): One row for each ``report.md``
            of a run: ``run``, ``unit`` and ``items`` (the ids of the intent items of
            the unit that the text names).
        intent (tuple[Mapping[str, object], ...]): The intent items of the units of the
            study: ``unit``, ``id``, ``invariant``, ``evaluations`` and ``at`` (``base
            commit`` if git gave the unit record of the base commit, else ``working
            tree``).
        confirmed (tuple[str, ...]): What the results confirm and what therefore needs
            no change.
        drafts (tuple[DraftComparison, ...]): The draft of each unit of the study against
            its record at the base commit, from `babregen.redraft.redraft`; empty if the
            comparison could not be made.
        drafts_note (str): One sentence that says why `drafts` is empty, and ``""``
            when it is not.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import load_spec, make_sample_repo
        from babregen.study import read_study

        with TemporaryDirectory() as tmp:
            root = make_sample_repo(Path(tmp) / "demo")
            (root / "regen" / "runs" / "study").mkdir(parents=True)
            study = read_study(load_spec(root), root / "regen" / "runs" / "study")
            print(study.path, study.gate, study.coding, len(study.runs))
        ```
    """

    path: str
    protocol: _ProtocolRow
    controls: tuple[_ControlRow, ...]
    mutation: tuple[_MutationRow, ...]
    canaries: tuple[_CanaryRow, ...]
    runs: tuple[_RunRow, ...]
    gate: str
    verdicts: tuple[_VerdictRow, ...]
    coding: str
    categories: tuple[_CategoryRow, ...]
    deviations: tuple[str, ...]
    recommendations: tuple[Recommendation, ...]
    attempts: tuple[_AttemptRow, ...] = ()
    repairs: tuple[_RepairRow, ...] = ()
    gap_reports: tuple[_GapReportRow, ...] = ()
    intent: tuple[_IntentRow, ...] = ()
    confirmed: tuple[str, ...] = ()
    drafts: tuple[DraftComparison, ...] = ()
    drafts_note: str = ""


@dataclass(frozen=True)
class ModelSummary:
    """A summary of a report that a language model wrote, with what a reader must know.

    Attributes:
        model (str): The identifier of the model.
        seed (int): The seed of the request.
        text (str): The summary as the model wrote it, without surrounding blank lines.
        report_sha256 (str): The SHA-256 of the report text that the model got.
        unknown_numbers (tuple[str, ...]): The numbers of `text` that do not occur in
            the report, in the order of their first use.

    Examples:
        ```{python}
        from babregen.study import model_summary

        summary = model_summary("# Report\\n\\n11 runs, 9 accepted.\\n",
                                "Of 11 runs 9 were accepted, that is 82%.", "m", 1)
        print(summary.unknown_numbers)
        ```
    """

    model: str
    seed: int
    text: str
    report_sha256: str
    unknown_numbers: tuple[str, ...]


# ---------------------------------------------------------------------------- reading


def _toml(path: Path) -> dict[str, object]:
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as exc:
        raise ConfigurationError(f"{path}: is not a TOML file ({exc})") from None
    except OSError as exc:
        raise ConfigurationError(f"{path}: cannot read the file ({exc})") from None


def _table(record: Row, key: str) -> Row:
    value = record.get(key)
    return value if isinstance(value, Mapping) else {}


def _tables(record: Row, key: str) -> list[Row]:
    value = record.get(key)
    if not isinstance(value, list):
        return []
    return [v for v in value if isinstance(v, Mapping)]


def _full_unit(spec: RegenSpec, name: str) -> str:
    """The dotted name of the unit that a run names by a suffix; `name` if none fits."""
    found = [u for u in spec.units if u == name or u.endswith("." + name)]
    return found[0] if len(found) == 1 else name


def _records(directory: Path) -> list[tuple[str, dict[str, object]]]:
    """The ``run.toml`` of every directory directly below `directory`, by name."""
    if not directory.is_dir():
        return []
    return [
        (path.parent.name, _toml(path)) for path in sorted(directory.glob("*/run.toml"))
    ]


def _tags(root: Path, commit: str) -> tuple[str, ...]:
    try:
        done = _git.run(root, "tag", "--points-at", commit)
    except ConfigurationError:
        return ()
    return tuple(sorted(done.stdout.split())) if done.returncode == 0 else ()


def _cited_at(root: Path, commit: str, record: str) -> bool | None:
    """Whether the records at `commit` name `record`; None if git cannot say.

    The architecture and the unit records are searched for the id as a quoted string,
    which is how a ``decisions`` array holds it.
    """
    try:
        done = _git.run(
            root,
            "grep",
            "-q",
            "-F",
            f'"{record}"',
            commit,
            "--",
            "regen/architecture.toml",
            "regen/units",
        )
    except ConfigurationError:
        return None
    return {0: True, 1: False}.get(done.returncode)


def _drafts(
    root: Path, bases: Sequence[str], units: Sequence[str]
) -> tuple[tuple[DraftComparison, ...], str]:
    """The draft of each unit at the base commit, or the sentence that says why not.

    The sentences name no path, no home directory and no message of git or of the
    comparison, so the same study gives the same report on every machine.
    """
    if not bases:
        return (), "Not done: the runs name no base commit."
    if len(bases) > 1:
        return (), (
            f"Not done: the runs name {len(bases)} base commits, and the comparison "
            "needs one."
        )
    if not units:
        return (), "Not done: the study names no unit."
    base = bases[0]
    try:
        _git.out(root, "rev-parse", "--git-dir")
    except ExternalToolError:
        return (), "Not done: git cannot be run."
    except ConfigurationError:
        return (), "Not done: the project is in no git repository."
    try:
        _git.commit_of(root, base)
    except ConfigurationError:
        return (), f"Not done: the base commit `{base}` is unknown to the repository."
    try:
        return tuple(redraft(root, units, base)), ""
    except (ConfigurationError, ExternalToolError, SpecError):
        return (), (
            f"Not done: the units of the study could not be drafted again at the base "
            f"commit `{base}`."
        )


_NODE = re.compile(r"\[.*\]$")
_CRASH = re.compile(r"^\S+:\d+: ")
_FENCE = re.compile(r"^[ \t]*(`{3,})", re.MULTILINE)


def _replies(directory: Path) -> dict[object, str]:
    """The text of each reply in ``sessions.jsonl``, by the number of its session."""
    file = directory / "sessions.jsonl"
    found: dict[object, str] = {}
    if not file.is_file():
        return found
    for line in file.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            entry = json.loads(line)
            choice = entry["reply"]["choices"][0]
            text = choice.get("text") or choice.get("message", {}).get("content")
            if isinstance(text, str):
                found[entry["session"]["n"]] = text
        except (ValueError, KeyError, IndexError, TypeError, AttributeError):
            continue
    return found


def _attempts(directory: Path, name: str, unit: str, record: Row) -> list[_AttemptRow]:
    """The attempts of one run, each with the evaluations that its candidate fails."""
    rows: list[_AttemptRow] = []
    tables = _tables(record, "attempt")
    replies = (
        _replies(directory)
        if any(a.get("candidate_class") == "no_module" for a in tables)
        else {}
    )
    for attempt in tables:
        wrote = attempt.get("wrote_module")
        lengths = attempt.get("fence_lengths")
        lengths = lengths if isinstance(lengths, list) else []
        file = directory / f"evaluations-{attempt.get('n')}.txt"
        failing: list[tuple[str, str, str]] = []
        if wrote is True and file.is_file():
            text = file.read_text(encoding="utf-8", errors="replace")
            for failure in failing_evaluations(text):
                where, _, test = failure.nodeid.partition("::")
                crash = failure.crash[-1].strip() if failure.crash else ""
                entry = (
                    where,
                    _NODE.sub("", test.rsplit("::", 1)[-1]),
                    _CRASH.sub("", crash),
                )
                if entry[:2] not in [f[:2] for f in failing]:
                    failing.append(entry)
        rows.append(
            {
                "run": name,
                "unit": unit,
                "n": attempt.get("n", 0),
                "scored": wrote is True,
                "candidate_class": (
                    str(attempt.get("candidate_class") or "no class")
                    if wrote is False
                    else ""
                ),
                "failed": attempt.get("evaluations_failed", 0),
                "errors": attempt.get("evaluations_errors", 0),
                "failing": tuple(failing),
                "fences": (
                    tuple(
                        len(fence)
                        for fence in _FENCE.findall(
                            replies.get(attempt.get("session"), "")
                        )
                    )
                    if attempt.get("candidate_class") == "no_module"
                    else ()
                ),
                "fence_lengths": tuple(n for n in lengths if type(n) is int),
            }
        )
    return rows


def _repair(
    directory: Path, rel: str, attempts: Sequence[_AttemptRow]
) -> _RepairRow | None:
    """What the first passing candidate of a run changes in its first scored candidate."""
    scored = [a for a in attempts if a["scored"]]
    passing = [a for a in scored[1:] if not a["failed"] and not a["errors"]]
    if not passing or not (scored[0]["failed"] or scored[0]["errors"]):
        return None
    files = [sorted(directory.glob(f"*-{a['n']}.py")) for a in (scored[0], passing[0])]
    if any(len(found) != 1 for found in files):
        return None
    old, new = (
        found[0].read_text(encoding="utf-8", errors="replace").splitlines()
        for found in files
    )
    removed: list[str] = []
    added: list[str] = []
    for line in difflib.unified_diff(old, new, lineterm="", n=0):
        text = line[1:].strip()
        if line.startswith(("---", "+++", "@@")) or not text or text.startswith("#"):
            continue
        (removed if line.startswith("-") else added).append(text)
    return {
        "run": attempts[0]["run"],
        "unit": attempts[0]["unit"],
        "files": tuple(f"{rel}/{directory.name}/{found[0].name}" for found in files),
        "removed": tuple(removed),
        "added": tuple(added),
    }


def _intent(
    spec: RegenSpec, root: Path, commit: str, units: Sequence[str]
) -> list[_IntentRow]:
    """The intent items of `units`, from the unit records at `commit` where git has them."""
    rows: list[_IntentRow] = []
    for name in units:
        known = spec.units.get(name)
        if known is None:
            continue
        items = [(i.id, i.invariant, tuple(i.evaluations)) for i in known.intent]
        at = "working tree"
        try:
            rel = Path(known.source).resolve().relative_to(root).as_posix()
            done = _git.run(root, "show", f"{commit}:./{rel}") if commit else None
            if done is not None and done.returncode == 0:
                then = _tables(tomllib.loads(done.stdout), "intent")
                items = [
                    (
                        str(i.get("id", "")),
                        str(i.get("invariant", "")),
                        tuple(str(e) for e in _iterable(i.get("evaluations", ()))),
                    )
                    for i in then
                ]
                at = "base commit"
        except (ConfigurationError, ValueError, tomllib.TOMLDecodeError):
            pass
        rows += [
            {
                "unit": name,
                "id": ident,
                "invariant": " ".join(invariant.split()),
                "evaluations": evaluations,
                "at": at,
            }
            for ident, invariant, evaluations in items
        ]
    return rows


def read_study(spec: RegenSpec, directory: Path | str) -> Study:
    """Read a study directory (see the module text for the places of the files).

    The function reads TOML files, the lists of failing evaluations and the gap reports
    of the runs. It asks git for the tags of the base commit and for
    ``regen/architecture.toml`` and the unit records at that commit. Without git, or
    outside a repository, the tags and the citation are left out, and the intent items
    are those of the working tree. It also drafts the unit records of the study anew at
    the base commit and compares them with the records (`babregen.redraft.redraft`), in
    a temporary worktree of the repository: this is the only step that takes time, about
    6 seconds for each unit, and nothing in the project is written. If there is not
    exactly one base commit, or git does not know it, or no repository holds the project,
    `Study.drafts` is empty and `Study.drafts_note` says why. No model is called.

    The verdict that a control must give, the reproduction of a run and the survivors of
    a mutation report are the rules of `babregen.studyfacts`, which the commands and the
    pages of babregen-slm count with. If `directory` is the study of ``regen/ui.toml``,
    the plan of that file states the expectation of a control before its name does.

    Args:
        spec: The loaded spec; its root is the project.
        directory: The study directory.

    Returns:
        Study: The numbers, the deviations and the recommendations.

    Raises:
        ConfigurationError: If `directory` is no directory, a file in one of the
            places is not a TOML file, or ``regen/ui.toml`` cannot be loaded.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import load_spec, make_sample_repo
        from babregen.study import read_study

        with TemporaryDirectory() as tmp:
            root = make_sample_repo(Path(tmp) / "demo")
            runs = root / "regen" / "runs" / "study"
            (runs / "mutation").mkdir(parents=True)
            (runs / "mutation" / "calc.toml").write_text(
                'unit = "samplepkg.core.calc"\\nplanted = 2\\nkilled = 1\\n'
                '[[mutant]]\\nid = "M001"\\nkilled = true\\n'
                '[[mutant]]\\nid = "M002"\\nkilled = false\\n'
            )
            study = read_study(load_spec(root), runs)
            print(study.mutation[0]["survivors"])
            for item in study.recommendations:
                print(item.place, "-", item.finding)
        ```
    """
    path = Path(directory)
    if not path.is_dir():
        raise ConfigurationError(f"{directory}: is not a directory")
    root = spec.root.resolve()
    try:
        rel = path.resolve().relative_to(root).as_posix()
    except ValueError:
        rel = path.as_posix()

    ui = load_ui(root)
    plan = ui.plan if ui.study_dir == rel else None
    again = dict(_records(path / "rescore"))
    runs: list[_RunRow] = []
    canaries: list[_CanaryRow] = []
    raw: list[Row] = []
    attempts: list[_AttemptRow] = []
    repairs: list[_RepairRow] = []
    reports: list[tuple[str, str, str]] = []
    for name, record in sorted(_records(path), key=lambda r: _run_key(spec, *r)):
        if record.get("protocol") == "canary":
            canaries.append({"name": name, "status": record.get("status", "")})
            raw.append(record)
            continue
        if record.get("protocol") == "score":
            continue  # a candidate scored by hand is no run of the generator
        raw.append(record)
        unit = _full_unit(spec, str(record.get("unit", "")))
        final = _table(record, "final")
        mine = _attempts(path / name, name, unit, record)
        attempts += mine
        repair = _repair(path / name, rel, mine)
        if repair is not None:
            repairs.append(repair)
        if (path / name / "report.md").is_file():
            text = (path / name / "report.md").read_text("utf-8", errors="replace")
            reports.append((name, unit, text))
        runs.append(
            {
                "name": name,
                "unit": unit,
                "seed": _table(record, "generator").get("seed", ""),
                "status": record.get("status", ""),
                "accepted": record.get("accepted"),
                "attempts": len(_tables(record, "attempt")),
                "reproduction": reproduction(record, again.get(name)),
                "evaluations": _evaluations_course(_tables(record, "attempt")),
                "seconds": _session_sum(record, "seconds", False),
                "input_tokens": _tokens(record, "prompt_tokens"),
                "output_tokens": _tokens(record, "completion_tokens"),
                "abort_class": str(record.get("abort_class") or ""),
                "final_attempt": _count(final, "attempt"),
                "final_sha256": str(final.get("sha256") or ""),
                "unit_tests": _triple(
                    final, "unit_tests_passed", "unit_tests_failed", "unit_tests_errors"
                ),
                "dependents": _pair(final, "dependents_passed", "dependents_failed"),
                "control_evaluations": _passed_of_run(_table(record, "control")),
                "control_dependents": _pair(
                    _table(record, "control"), "dependents_passed", "dependents_failed"
                ),
            }
        )

    controls: list[_ControlRow] = []
    for name, record in _records(path / "controls"):
        raw.append(record)
        controls.append(
            {
                "name": name,
                "unit": _full_unit(spec, str(record.get("unit", ""))),
                "accepted": record.get("accepted"),
                "expected": _VERDICTS.get(expected_verdict(name, plan)),
                "evaluations": _evaluations_course(_tables(record, "attempt")),
            }
        )

    mutation: list[_MutationRow] = []
    dirty = []
    miscounted = []
    timeouts: set[str] = set()
    bases = Counter(str(_table(r, "base").get("commit", "")) for r in raw)
    files = sorted((path / "mutation").glob("*.toml")) if path.is_dir() else []
    for file in files:
        record = _toml(file)
        if "unit" not in record:
            continue
        bases[str(record.get("base", ""))] += 1
        if "timeout_s" in record:
            timeouts.add(f"{_float(record['timeout_s']):g} s")
        if record.get("dirty"):
            dirty.append(file.name)
        count, listed = survivor_count(record), survivors(record)
        if count is not None and count != len(listed):
            miscounted.append((file.name, count, len(listed)))
        mutation.append(
            {
                "unit": str(record["unit"]),
                "planted": record.get("planted", 0),
                "killed": record.get("killed", 0),
                "baseline": _count(record, "baseline_passed"),
                "timed_out": _timed_out(record),
                "survivors": listed,
                "evaluations": tuple(_iterable(record.get("evaluations", ()))),
                "file": f"{rel}/mutation/{file.name}",
                "module": str(record.get("module", "")),
                "details": tuple(
                    {
                        "id": str(m.get("id", "")),
                        "line": m.get("line", ""),
                        "operator": str(m.get("operator", "")),
                        "original": str(m.get("original", "")),
                        "mutated": str(m.get("mutated", "")),
                    }
                    for m in _tables(record, "mutant")
                    if not m.get("killed")
                ),
            }
        )
    bases.pop("", None)

    gate = "not done"
    verdicts: list[_VerdictRow] = []
    if (path / "gate").is_dir():
        gate = "open"
        if (path / "gate" / "verdicts.toml").is_file():
            gate = "complete"
            for verdict in _tables(_toml(path / "gate" / "verdicts.toml"), "verdict"):
                verdicts.append(
                    {
                        "unit": str(verdict.get("unit", "")),
                        "id": str(verdict.get("id", "")),
                        "verdict": str(verdict.get("verdict", "")),
                        "reason": " ".join(str(verdict.get("reason", "")).split()),
                    }
                )

    coding = "not done"
    categories: list[_CategoryRow] = []
    units_of = {str(r["name"]): str(r["unit"]) for r in runs}
    if (path / "coding").is_dir():
        coding = "open"
        if (path / "coding" / "answers-final.toml").is_file():
            coding = "complete"
            answers = _toml(path / "coding" / "answers-final.toml")
            for answer in _tables(answers, "run"):
                name = str(answer.get("name", ""))
                categories.append(
                    {
                        "run": name,
                        "unit": units_of.get(name, ""),
                        "category": str(answer.get("category", "")),
                        "confidence": str(answer.get("confidence", "")),
                        "reason": " ".join(str(answer.get("reason", "")).split()),
                    }
                )

    generators = [_table(r, "generator") for r in raw if "generator" in r]
    records = sorted(
        {str(r["protocol_record"]) for r in raw if r.get("protocol_record")}
    )
    decision = spec.decisions.get(records[0]) if len(records) == 1 else None
    first_base = bases.most_common(1)[0][0] if bases else ""
    times = sorted(str(r[k]) for r in raw for k in ("started", "finished") if r.get(k))
    protocol: _ProtocolRow = {
        "record": ", ".join(records),
        "title": decision.title if decision else "",
        "approved_by": decision.approved_by if decision else "",
        "status": decision.status if decision else "",
        "base": tuple(sorted(bases)),
        "tags": _tags(root, first_base) if first_base else (),
        "versions": tuple(
            sorted(
                {str(r["babregen_version"]) for r in raw if r.get("babregen_version")}
            )
        ),
        "models": tuple(
            sorted(
                {
                    (str(g.get("model", "")), str(g.get("model_sha256", "")))
                    for g in generators
                }
            )
        ),
        "context_lengths": tuple(
            sorted(
                {str(g["context_length"]) for g in generators if "context_length" in g}
            )
        ),
        "attempts": tuple(
            sorted(
                {
                    str(_table(r, "generator")["attempts"])
                    for r in raw
                    if r.get("protocol") != "canary"
                    and "attempts" in _table(r, "generator")
                }
            )
        ),
        "mutate_timeouts": tuple(sorted(timeouts)),
        "started": times[0] if times else "",
        "finished": times[-1] if times else "",
    }

    cited = (
        _cited_at(root, first_base, records[0])
        if first_base and len(records) == 1
        else None
    )
    cited_now = len(records) == 1 and (
        records[0] in spec.architecture.decisions
        or any(
            records[0] in item.decisions
            for unit in spec.units.values()
            for item in unit.intent
        )
    )
    units = sorted({str(r["unit"]) for r in runs} | {str(m["unit"]) for m in mutation})
    intent = _intent(spec, root, first_base, units)
    gap_reports: list[_GapReportRow] = [
        {
            "run": name,
            "unit": unit,
            "items": tuple(
                str(i["id"])
                for i in intent
                if i["unit"] == unit
                and re.search(rf"(?<![\w-]){re.escape(str(i['id']))}(?![\w-])", text)
            ),
        }
        for name, unit, text in reports
    ]
    drafts, drafts_note = _drafts(
        root,
        protocol["base"],
        sorted({_full_unit(spec, u) for u in units}),
    )
    study = Study(
        path=rel,
        protocol=protocol,
        controls=tuple(controls),
        mutation=tuple(mutation),
        canaries=tuple(canaries),
        runs=tuple(runs),
        gate=gate,
        verdicts=tuple(verdicts),
        coding=coding,
        categories=tuple(categories),
        deviations=(),
        recommendations=(),
        attempts=tuple(attempts),
        repairs=tuple(repairs),
        gap_reports=tuple(gap_reports),
        intent=tuple(intent),
        drafts=drafts,
        drafts_note=drafts_note,
    )
    deviations = _deviations(study, records, decision is not None, cited, cited_now)
    deviations += [
        f"the mutation analysis of {name} ran on a working tree with changes "
        "(dirty = true)"
        for name in dirty
    ]
    deviations += [
        f"the mutation file {name} counts {count} survivors (planted minus killed) "
        f"and lists {listed}; the gate and this report read the list"
        for name, count, listed in miscounted
    ]
    study = replace(study, deviations=tuple(deviations))
    return replace(
        study,
        recommendations=tuple(_recommendations(spec, study)),
        confirmed=tuple(_confirmed(study)),
    )


# ------------------------------------------------------------------- rules: deviations


def _verdict_runs(study: Study) -> list[_RunRow]:
    return [r for r in study.runs if r["status"] == "completed"]


def _rejected(study: Study) -> list[_RunRow]:
    return [r for r in _verdict_runs(study) if r["accepted"] is False]


def _survivors(study: Study) -> list[tuple[str, str]]:
    return [(str(m["unit"]), s) for m in study.mutation for s in m["survivors"]]


def _deviations(
    study: Study,
    records: Sequence[str],
    record_found: bool,
    cited: bool | None,
    cited_now: bool,
) -> list[str]:
    found: list[str] = []
    protocol = study.protocol
    if study.runs and not records:
        found.append("no run names a protocol record")
    if len(records) > 1:
        found.append(
            f"the runs name {len(records)} protocol records: {', '.join(records)}"
        )
    if len(records) == 1 and not record_found:
        found.append(
            f"the protocol record `{records[0]}` is not in regen/decisions/ of the project"
        )
    approved = str(protocol["approved_by"])
    if record_found and (
        not approved.strip() or re.fullmatch(r"<.*>", approved.strip())
    ):
        found.append(
            f"the protocol record `{records[0]}` has no approver: approved_by is "
            f"`{approved}`, a placeholder"
        )
    if len(records) == 1 and record_found and cited is False:
        found.append(
            f"no record cited the protocol record `{records[0]}` at the base commit of "
            "the runs"
            + (
                "; it is cited now, so the citation was added later"
                if cited_now
                else ""
            )
        )
    for key, what in (
        ("base", "base commits"),
        ("versions", "versions of babregen"),
        ("models", "generators (model and hash)"),
        ("context_lengths", "context lengths"),
        ("attempts", "limits of the attempts of a run"),
        ("mutate_timeouts", "time limits of the mutation analysis"),
    ):
        values = protocol[key]
        if len(values) > 1:
            shown = ", ".join(
                v[:12] if isinstance(v, str) else " ".join(v)[:60] for v in values
            )
            found.append(f"the files name {len(values)} {what}: {shown}")
    seeds: dict[tuple[str, str], list[str]] = {}
    for run in _verdict_runs(study):
        seeds.setdefault((str(run["unit"]), str(run["seed"])), []).append(
            str(run["name"])
        )
    for (unit, seed), names in sorted(seeds.items()):
        if len(names) > 1:
            found.append(
                f"{unit}, seed {seed}: {len(names)} completed runs ({', '.join(names)}). "
                "A protocol that repeats only aborted runs must name this repetition"
            )
    if study.runs and not study.canaries:
        found.append("the runs have no canary")
    for canary in study.canaries:
        if canary["status"] != "completed":
            found.append(f"the canary {canary['name']} is {canary['status']}")
    done = [str(c["name"]) for c in study.canaries if c["status"] == "completed"]
    if len(done) > 1:
        found.append(
            f"the study has {len(done)} completed canaries ({', '.join(done)}); a "
            "protocol names one"
        )
    for control in study.controls:
        expected = control["expected"]
        if expected is not None and control["accepted"] is not expected:
            found.append(
                f"the control {control['name']} is "
                f"{_verdict(control['accepted'])}, expected was {_verdict(expected)}"
            )
        first = in_order(str(control["name"]))[0]
        if first != control["name"]:
            found.append(
                f"the control {control['name']} repeats the control "
                f"{first}; both are counted"
            )
    reports: dict[str, list[str]] = {}
    for entry in study.mutation:
        reports.setdefault(str(entry["unit"]), []).append(Path(str(entry["file"])).name)
    for unit, names in sorted(reports.items()):
        if len(names) > 1:
            found.append(
                f"the unit {unit} has {len(names)} mutation reports "
                f"({', '.join(names)}); the mutation analysis counts the survivors of "
                "each of them"
            )
    for run in study.runs:
        if run["reproduction"] == "differs":
            found.append(
                f"the run {run['name']} is not reproduced by its rescored copy"
            )
    again = [r for r in study.runs if r["reproduction"] in ("reproduced", "differs")]
    left = [str(r["name"]) for r in study.runs if r["reproduction"] == "not done"]
    if again and left:
        found.append(
            f"{len(left)} of {len(again) + len(left)} runs with a verdict are not "
            f"scored again: {', '.join(left)}. The reproduction covers a part of the runs"
        )
    if study.gate == "complete":
        judged = {(v["unit"], v["id"]) for v in study.verdicts}
        missing = [f"{u} {i}" for u, i in _survivors(study) if (u, i) not in judged]
        if missing and study.mutation:
            found.append(
                f"survivors of the mutation files have no verdict: {', '.join(missing)}"
            )
    if study.coding == "complete":
        coded = {c["run"] for c in study.categories}
        missing = [str(r["name"]) for r in _rejected(study) if r["name"] not in coded]
        if missing:
            found.append(f"rejected runs have no category: {', '.join(missing)}")
        names = {str(r["name"]) for r in study.runs}
        foreign = sorted(
            str(c["run"]) for c in study.categories if c["run"] not in names
        )
        if foreign:
            found.append(
                f"the coding holds {len(foreign)} entries that are no run of the study "
                f"({', '.join(foreign)}); a control is no run, and its category is no "
                "finding about the generator"
            )
    return found


# -------------------------------------------------------------- rules: recommendations

_PLACES = ("harness", "study", "specification", "generator", "code", "report")
"""The places of a recommendation, in the order of the report."""

_PRIORITIES = ("high", "medium", "low")

_CLASSES = {
    "no_module": "the reply held no complete fenced Python module",
    "truncated": "the reply ended at the limit of the output tokens",
    "surrogate": "the reply held characters that are not valid Unicode",
    "syntax_error": "the module of the reply does not compile",
    "unchanged": "a repair returned the module that it was shown, byte for byte",
}
"""What each ``candidate_class`` of ``babregen local`` says."""

_NEW_STUDY = (
    "new runs belong to a new protocol record; the runs of this study stay as they are"
)
_PROV08 = (
    "`babregen check` reports PROV08 after a change of the intent or the contract, "
    "until the unit is run again"
)


_VERDICTS = {"accepted": True, "rejected": False}
"""The verdict of `babregen.studyfacts.expected_verdict` as the value of ``accepted``."""


def _verdict(accepted: object) -> str:
    return {True: "accepted", False: "rejected"}.get(accepted, "without a verdict")


def _unit_files(spec: RegenSpec, unit: str, place: str) -> str:
    known = spec.units.get(unit)
    if place == "specification" and known is not None:
        files = [Path(known.source).name, *known.evaluations]
        return "regen/units/" + ", ".join(files)
    if place == "generator":
        return "the options of `babregen local` in the protocol record"
    if place == "harness":
        return "the driver or the judge (report it to babregen)"
    return "-"


def _code(lines: Sequence[str]) -> str:
    """Lines of code as inline code, joined by a slash."""
    return " / ".join("`" + line.replace("`", "'") + "`" for line in lines)


def _by_run(study: Study) -> dict[str, list[_AttemptRow]]:
    """The attempts of each run, in their order."""
    found: dict[str, list[_AttemptRow]] = {}
    for attempt in study.attempts:
        found.setdefault(str(attempt["run"]), []).append(attempt)
    return found


def _tests(attempt: _AttemptRow) -> list[str]:
    return [name or file for file, name, _ in attempt["failing"]]


def _course(attempts: Sequence[_AttemptRow]) -> str:
    """The attempts of one run as a phrase: what each of them gave."""
    parts = []
    for attempt in attempts:
        if attempt["candidate_class"]:
            what = f"gave no candidate (`{attempt['candidate_class']}`)"
        elif not attempt["scored"]:
            what = "has no record of a candidate"
        elif _tests(attempt):
            what = "fails " + ", ".join(f"`{t}`" for t in _tests(attempt))
        elif attempt["failed"]:
            what = f"fails {attempt['failed']} evaluations"
        else:
            what = "passes the evaluations"
        parts.append(f"attempt {attempt['n']} {what}")
    return ", ".join(parts)


def _mutant_lines(study: Study, unit: str, ids: Sequence[str]) -> tuple[str, ...]:
    """One line for each mutant: the change it makes and the reason of the rater."""
    details = {
        str(d["id"]): d
        for m in study.mutation
        if m["unit"] == unit
        for d in m["details"]
    }
    reasons = {
        str(v["id"]): str(v["reason"]) for v in study.verdicts if v["unit"] == unit
    }
    lines = []
    for ident in ids:
        text = ident
        if ident in details:
            d = details[ident]
            text += f", line {d['line']}: `{d['original']}` becomes `{d['mutated']}`"
        if reasons.get(ident):
            text += f". Reason of the rater: {reasons[ident]}"
        lines.append(text)
    return tuple(lines)


def _module(study: Study, spec: RegenSpec, unit: str) -> str:
    for mutation in study.mutation:
        if mutation["unit"] == unit and mutation["module"]:
            return str(mutation["module"])
    known = spec.units.get(unit)
    return known.path if known is not None else "the module of the unit"


def _first_failures(spec: RegenSpec, study: Study) -> list[Recommendation]:
    """An evaluation that the first scored candidate fails in at least half the runs."""
    found: list[Recommendation] = []
    by_run = _by_run(study)
    coded = {str(c["run"]): str(c["category"]) for c in study.categories}
    for unit in sorted({str(r["unit"]) for r in study.runs}):
        runs = [r for r in study.runs if r["unit"] == unit]
        scored = {
            str(r["name"]): [a for a in by_run.get(str(r["name"]), []) if a["scored"]]
            for r in runs
        }
        scored = {name: rows for name, rows in scored.items() if rows}
        candidates = [a for rows in scored.values() for a in rows]
        firsts = Counter(
            entry[:2] for rows in scored.values() for entry in rows[0]["failing"]
        )
        ever = Counter(e[:2] for a in candidates for e in a["failing"])
        for (file, test), count in sorted(
            firsts.items(), key=lambda kv: (-kv[1], kv[0])
        ):
            if count < 2 or 2 * count < len(scored):
                continue
            mine = [
                r
                for r in runs
                if str(r["name"]) in scored
                and (file, test)
                in [e[:2] for e in scored[str(r["name"])][0]["failing"]]
            ]
            good = sum(1 for r in mine if r["accepted"] is True)
            bad = [str(r["name"]) for r in mine if r["accepted"] is False]
            name = test or file
            finding = (
                f"the evaluation `{name}` fails in the first scored candidate of {count} "
                f"of {len(scored)} runs of {unit}: {good} of these runs were accepted "
                f"after a repair, {len(bad)} were rejected"
                + (f" ({', '.join(bad)})" if bad else "")
            )
            texts = Counter(
                e[2]
                for a in candidates
                for e in a["failing"]
                if e[:2] == (file, test) and e[2]
            )
            evidence = []
            if texts:
                text, times = texts.most_common(1)[0]
                evidence.append(
                    f"the failure, in {times} of {ever[(file, test)]} candidates that "
                    f"fail it: `{text}` ({file})"
                )
            items = [
                i
                for i in study.intent
                if i["unit"] == unit and test in i["evaluations"]
            ]
            evidence += [
                f"intent item {i['id']} names this evaluation (unit record of the "
                f"{i['at']}): {i['invariant']}"
                for i in items
            ]
            if not items:
                evidence.append("no intent item of the unit names this evaluation")
            names = {str(r["name"]) for r in mine}
            repairs = [r for r in study.repairs if r["run"] in names]
            changes = Counter((r["removed"], r["added"]) for r in repairs)
            if changes:
                (removed, added), times = changes.most_common(1)[0]
                shown = next(
                    r for r in repairs if (r["removed"], r["added"]) == (removed, added)
                )
                files = " ".join(shown["files"])
                if 0 < len(added) <= 3 and len(removed) <= 3:
                    evidence.append(
                        f"the repair that passes, in {times} of {len(repairs)} repaired "
                        "runs: "
                        + (f"{_code(removed)} becomes " if removed else "it adds ")
                        + f"{_code(added)} (`diff {files}`)"
                    )
                else:
                    evidence.append(
                        f"the repairs of the {len(repairs)} repaired runs change more "
                        f"than three lines; one of them: `diff {files}`"
                    )
            others = sorted(e for e in ever if e != (file, test))
            evidence.append(
                f"it is the only evaluation that a scored candidate of the unit fails "
                f"({len(candidates)} candidates)"
                if not others
                else "other evaluations that a scored candidate of the unit fails: "
                + ", ".join(f"`{t or f}` ({ever[(f, t)]})" for f, t in others)
            )
            categories = Counter(coded[n] for n in bad if n in coded)
            evidence += [
                f"the coding gave {times} of the rejected runs the category {word}"
                + (
                    f": {CATEGORY_ACTIONS[word].says}"
                    if word in CATEGORY_ACTIONS
                    else ""
                )
                for word, times in sorted(categories.items())
            ]
            reports = [g for g in study.gap_reports if g["unit"] == unit]
            for item in items:
                named = sum(1 for g in reports if item["id"] in g["items"])
                if named:
                    evidence.append(
                        f"the gap reports of {named} of {len(reports)} runs of the unit "
                        f"name {item['id']} (a statement of the generator, no finding)"
                    )
            action = (
                "The finding is a cost: each of these runs spends an attempt on the "
                "repair, and a run is rejected when the repair gives no better "
                "candidate. There are two ways. (1) Keep the records and plan the "
                "attempts of the protocol for one repair in every run. (2) State the "
                "case more directly where the generator reads it: "
            )
            if items:
                ids = " and ".join(str(i["id"]) for i in items)
                action += (
                    f"compare the invariant of {ids}, the docstring of the public name "
                    "and the evaluation, and add what the repairs add, as a sentence on "
                    "the case or as a refused call in the Examples block of the "
                    "docstring. "
                )
            else:
                action += (
                    "add the promise to an intent item, or remove the demand from the "
                    "evaluation. "
                )
            if categories and set(categories) == {"generator error"}:
                action += (
                    "The coding says that the records state the promise, so the "
                    "records hold no error, and way (2) is a trial. "
                )
            if "byte-level pinning" not in categories:
                action += (
                    "Keep the evaluation as it is: it is the one that tells the "
                    "candidates of this study apart"
                )
            known = spec.units.get(unit)
            where = [f"regen/units/{Path(known.source).name}"] if known else []
            found.append(
                Recommendation(
                    "specification",
                    finding,
                    action.strip(),
                    ", ".join(
                        [*where, file, f"the docstring in {_module(study, spec, unit)}"]
                    ),
                    "high" if bad else "medium",
                    tuple(evidence),
                    f"{_PROV08}. Run the unit with new seeds and compare the count with "
                    f"{count} of {len(scored)} first candidates here; {_NEW_STUDY}",
                )
            )
    return found


def _no_candidate(study: Study) -> list[Recommendation]:
    """Attempts of the generator that gave no candidate to score."""
    by_run = _by_run(study)
    known = [a for a in study.attempts if a["scored"] or a["candidate_class"]]
    lost = [a for a in known if a["candidate_class"]]
    if not lost:
        return []
    classes = Counter(str(a["candidate_class"]) for a in lost)
    first = [n for n, rows in by_run.items() if rows and rows[0]["candidate_class"]]
    rejected = [
        str(r["name"])
        for r in _rejected(study)
        if any(a["candidate_class"] for a in by_run.get(str(r["name"]), []))
    ]
    evidence = [
        f"`{word}` ({times}): {_CLASSES.get(word, 'a class of `babregen local`')}"
        for word, times in sorted(classes.items(), key=lambda kv: (-kv[1], kv[0]))
    ]
    replies = [a["fences"] for a in lost if a["fences"]]
    open_ = Counter((f[0], f[-1]) for f in replies if len(f) > 1 and f[0] not in f[1:])
    if open_:
        (opening, closing), times = open_.most_common(1)[0]
        evidence.append(
            f"in {sum(open_.values())} of {len(replies)} `no_module` replies the "
            f"fences do not match ({times} of them open with {opening} backticks and "
            f"end with {closing}): the module is in the reply, and the driver of the "
            "run took none from it"
        )
    evidence.append(
        f"in {len(first)} of {len(by_run)} runs the first attempt gave no candidate"
    )
    evidence += [f"{name} (rejected): {_course(by_run[name])}" for name in rejected]
    action = (
        "An attempt without a candidate uses one of the attempts of the protocol and "
        "tests nothing. The replies are in `sessions.jsonl` of the runs. Options for "
        "the next protocol record: more attempts (`--attempts`)"
    )
    if "unchanged" in classes:
        action += ", which gives a new generation after an `unchanged` repair"
    if "truncated" in classes:
        action += ", a higher `--max-tokens` for the truncated replies"
    action += (
        ", or another generator or reasoning setting. This study does not show which "
        "of them helps"
    )
    if open_:
        action += (
            ". The fences that do not match are a habit of this generator, which the "
            "records of the package cannot change. A babregen later than 0.6.0 reads a "
            "reply that ends with a fence of another length and records it as "
            "`fence_lengths` in `run.toml`; `babregen_version` of a run says which "
            "driver made it"
        )
    return [
        Recommendation(
            "generator",
            f"{len(lost)} of {len(known)} attempts gave no candidate to score ("
            + ", ".join(f"{t} `{w}`" for w, t in sorted(classes.items()))
            + ")"
            + (
                f"; {len(rejected)} of {len(_rejected(study))} rejected runs lost an "
                "attempt this way"
                if _rejected(study)
                else ""
            ),
            action,
            "the options of `babregen local` in the protocol record; `sessions.jsonl` "
            "of the runs",
            "high" if rejected else "medium",
            tuple(evidence),
            f"the same count under the new protocol record ({len(lost)} of "
            f"{len(known)} attempts here); {_NEW_STUDY}",
        )
    ]


def _fences_read(study: Study) -> list[Recommendation]:
    """Attempts whose module was read from a reply with fences of two lengths."""
    known = [a for a in study.attempts if a["scored"] or a["candidate_class"]]
    read = [a for a in known if a["fence_lengths"]]
    if not read:
        return []
    pairs = Counter(tuple(a["fence_lengths"]) for a in read)
    evidence = [
        f"{times} replies open with {pair[0]} backticks and end with {pair[-1]}"
        for pair, times in sorted(pairs.items(), key=lambda kv: (-kv[1], kv[0]))
    ]
    runs = sorted({str(a["run"]) for a in read})
    evidence.append(f"{len(runs)} of {len(_by_run(study))} runs: {', '.join(runs)}")
    return [
        Recommendation(
            "generator",
            f"{len(read)} of {len(known)} attempts were read from a reply whose "
            "closing fence has another length than its opening fence",
            "Nothing is required: the module of such a reply is complete, and it was "
            "treated as any other. A babregen up to 0.6.0 took no module from such a "
            "reply (`no_module`), so the count belongs in a comparison with a study "
            "of that version",
            "`fence_lengths` of the attempts in `run.toml`; `sessions.jsonl` of the "
            "runs",
            "low",
            tuple(evidence),
            "the reply of the attempt in `sessions.jsonl` ends with the fence that "
            "`fence_lengths` names",
        )
    ]


def _gap_reports(spec: RegenSpec, study: Study) -> list[Recommendation]:
    """The intent items that the gap reports of a unit name, as a place to read."""
    found: list[Recommendation] = []
    for unit in sorted({str(g["unit"]) for g in study.gap_reports}):
        reports = [g for g in study.gap_reports if g["unit"] == unit]
        named = Counter(str(i) for g in reports for i in g["items"])
        often = [
            (item, times)
            for item, times in sorted(named.items(), key=lambda kv: (-kv[1], kv[0]))
            if 2 * times >= len(reports)
        ]
        if len(reports) < 2 or not often:
            continue
        rejected = [
            str(r["name"])
            for r in _rejected(study)
            if r["unit"] == unit and any(g["run"] == r["name"] for g in reports)
        ]
        known = spec.units.get(unit)
        found.append(
            Recommendation(
                "specification",
                f"the gap reports of {len(reports)} runs of {unit} name the intent "
                "items "
                + ", ".join(f"{item} ({times} reports)" for item, times in often),
                f"Read what the reports say about {often[0][0]}"
                + (", in the reports of the rejected runs first" if rejected else "")
                + ". Decide for each entry whether the bundle is silent, ambiguous or "
                "clear, and change a record only where your own reading agrees.",
                f"{study.path}/<run>/report.md"
                + (f", regen/units/{Path(known.source).name}" if known else ""),
                "low",
                (
                    (
                        "a gap report is what the generator wrote about its bundle after "
                        "the run: the statement of a model, no finding of the judge"
                    ),
                    *(
                        [f"reports of rejected runs: {', '.join(rejected)}"]
                        if rejected
                        else []
                    ),
                ),
                "",
            )
        )
    return found


def _recommendations(spec: RegenSpec, study: Study) -> list[Recommendation]:
    found: list[Recommendation] = []
    path = study.path
    by_run = _by_run(study)
    for control in study.controls:
        expected = control["expected"]
        if expected is not None and control["accepted"] is not expected:
            found.append(
                Recommendation(
                    "harness",
                    f"the control {control['name']} is {_verdict(control['accepted'])}, "
                    f"expected was {_verdict(expected)}",
                    "do not use a verdict of this study until the control behaves as "
                    "expected: the evaluations or the judge are not what the protocol "
                    "assumes",
                    f"{path}/controls/{control['name']}/",
                    "high",
                    (),
                    "`babregen score` of the control gives the expected verdict",
                )
            )
    differs = [str(r["name"]) for r in study.runs if r["reproduction"] == "differs"]
    if differs:
        found.append(
            Recommendation(
                "harness",
                f"{len(differs)} runs are not reproduced: {', '.join(differs)}",
                "do not use these verdicts; `babregen rescore` names what differs",
                f"babregen rescore {path}",
                "high",
                (),
                "`babregen rescore` reports no difference",
            )
        )
    open_runs = [str(r["name"]) for r in study.runs if r["reproduction"] == "not done"]
    if open_runs:
        found.append(
            Recommendation(
                "study",
                f"{len(open_runs)} runs with a verdict were not scored again",
                "score the final candidates again and keep the result",
                f"babregen rescore {path} --out {path}/rescore",
                check="this report then counts the runs as reproduced",
            )
        )
    survivors = _survivors(study)
    if survivors and study.gate != "complete":
        found.append(
            Recommendation(
                "study",
                f"{len(survivors)} surviving mutants have no verdict (the gate is "
                f"{study.gate})",
                "give every survivor a verdict; until then the mutation score says "
                "nothing about unguarded promises",
                (
                    f"babregen gate start {path}/gate"
                    if study.gate == "not done"
                    else f"babregen gate check {path}/gate"
                ),
                check="`babregen gate check` ends without a finding",
            )
        )
    for word in vocab.names(vocab.VERDICTS):
        members = [v for v in study.verdicts if v["verdict"] == word]
        action = VERDICT_ACTIONS.get(word)
        if not members or action is None or action.place == "nowhere":
            continue
        for unit in sorted({str(v["unit"]) for v in members}):
            ids = [str(v["id"]) for v in members if v["unit"] == unit]
            found.append(
                Recommendation(
                    action.place,
                    f"verdict {word} for {len(ids)} mutants of {unit} "
                    f"({', '.join(ids)}): {action.says}",
                    action.action
                    + ". Each mutant is a test case: an evaluation that fails with the "
                    "changed line and passes with the original guards the promise",
                    _unit_files(spec, unit, action.place),
                    "high",
                    _mutant_lines(study, unit, ids),
                    f"`babregen mutate {unit}` again: {', '.join(ids)} are killed",
                )
            )
    rejected = _rejected(study)
    if rejected and study.coding != "complete":
        found.append(
            Recommendation(
                "study",
                f"{len(rejected)} rejected runs have no category (the coding is "
                f"{study.coding})",
                "code every rejected run; a rejection without a category does not "
                "say where a change is due",
                (
                    f"babregen coding start {path}/coding RUN..."
                    if study.coding == "not done"
                    else f"babregen coding check {path}/coding"
                ),
                check="`babregen coding check` ends without a finding",
            )
        )
    checks = {
        "specification": f"{_PROV08}; {_NEW_STUDY}",
        "generator": f"runs under a protocol record that names the changed option; "
        f"{_NEW_STUDY}",
        "harness": "the controls behave as expected with `babregen score`, then the "
        "run is repeated as the protocol record allows",
    }
    for word in vocab.names(vocab.CATEGORIES):
        members = [c for c in study.categories if c["category"] == word]
        action = CATEGORY_ACTIONS.get(word)
        if not members or action is None:
            continue
        for unit in sorted({str(c["unit"]) for c in members}):
            mine = [c for c in members if c["unit"] == unit]
            names = [str(c["run"]) for c in mine]
            evidence = [
                f"{name}: {_course(by_run[name])}" for name in names if name in by_run
            ]
            evidence += [
                f"reason of the coder for {c['run']}: {c['reason']}"
                for c in mine
                if c["reason"]
            ]
            found.append(
                Recommendation(
                    action.place,
                    f"category {word} for {len(names)} rejected runs of "
                    f"{unit or 'an unknown unit'} ({', '.join(names)}): {action.says}",
                    action.action,
                    _unit_files(spec, unit, action.place),
                    "high",
                    tuple(evidence),
                    checks.get(action.place, ""),
                )
            )
    found += _first_failures(spec, study)
    found += _no_candidate(study)
    found += _fences_read(study)
    for unit in sorted({str(v["unit"]) for v in study.verdicts}):
        ids = [
            str(v["id"])
            for v in study.verdicts
            if v["unit"] == unit and v["verdict"] == "equivalent"
        ]
        if not ids:
            continue
        lines = sorted(
            {
                int(d["line"])
                for m in study.mutation
                if m["unit"] == unit
                for d in m["details"]
                if d["id"] in ids and isinstance(d["line"], int)
            }
        )
        module = _module(study, spec, unit)
        found.append(
            Recommendation(
                "code",
                f"verdict equivalent for {len(ids)} surviving mutants of {unit} "
                f"({', '.join(ids)})"
                + (
                    f", on {len(lines)} lines of {module} "
                    f"({', '.join(str(n) for n in lines)})"
                    if lines
                    else ""
                ),
                "Nothing is required: the mutation score stays as it is. Where a reason "
                "says that a line cannot be reached through the public names, no "
                "evaluation can guard the line, and it can be removed or written so "
                "that the case cannot occur. Where the mutant only behaves like the "
                "original, leave the line",
                module,
                "low",
                _mutant_lines(study, unit, ids),
                f"`babregen mutate {unit}` again: the survivors of a changed line are "
                "gone, and the evaluations still pass",
            )
        )
    found += _gap_reports(spec, study)
    if study.deviations:
        found.append(
            Recommendation(
                "report",
                f"the files show {len(study.deviations)} "
                + ("deviation" if len(study.deviations) == 1 else "deviations")
                + " from the protocol",
                "name each of them where the results are written up, with its reason; "
                "do not delete a run and do not move a tag",
                "the section Deviations of this report",
            )
        )
    order = {
        (place, priority): n
        for n, (place, priority) in enumerate(
            (place, priority) for place in _PLACES for priority in _PRIORITIES
        )
    }
    return sorted(found, key=lambda r: order.get((r.place, r.priority), len(order)))


def _confirmed(study: Study) -> list[str]:
    """What the results confirm: the parts of the package that need no change."""
    found: list[str] = []
    expected = [c for c in study.controls if c["expected"] is not None]
    if expected and all(c["accepted"] is c["expected"] for c in expected):
        good = sum(1 for c in expected if c["expected"] is True)
        found.append(
            f"The {len(expected)} controls with an expectation behave as expected: "
            f"{good} accepted, {len(expected) - good} rejected. The evaluations and the "
            "judge tell a correct module from a faulty one."
        )
    verdicts = [r for r in study.runs if r["reproduction"] != "-"]
    if verdicts and all(r["reproduction"] == "reproduced" for r in verdicts):
        found.append(
            f"All {len(verdicts)} runs with a verdict are reproduced: a second scoring "
            "of the final candidate gives the same verdict and the same hash."
        )
    by_run = _by_run(study)
    for unit in _units(study):
        completed = [r for r in _verdict_runs(study) if r["unit"] == unit]
        good = [r for r in completed if r["accepted"] is True]
        if good:
            found.append(
                f"{unit}: {len(good)} of {len(completed)} completed runs were accepted. "
                "For these seeds the records and the evaluations were enough to "
                "rebuild the module with this generator."
            )
        candidates = [
            a
            for r in study.runs
            if r["unit"] == unit
            for a in by_run.get(str(r["name"]), [])
            if a["scored"]
        ]
        failing = {e[:2] for a in candidates for e in a["failing"]}
        listed = all(a["failing"] or not a["failed"] for a in candidates)
        if candidates and listed:
            names = ", ".join(f"`{t or f}`" for f, t in sorted(failing))
            found.append(
                f"{unit}: "
                + (
                    f"{len(failing)} evaluation{'s' if len(failing) != 1 else ''} "
                    f"({names}) fail{'' if len(failing) != 1 else 's'} in one or more "
                    f"of the {len(candidates)} scored candidates, and every other "
                    "evaluation passes in all of them. "
                    if failing
                    else f"every evaluation passes in all {len(candidates)} scored "
                    "candidates. "
                )
                + "A passing evaluation says that the generator meets its promise, not "
                "that the evaluation is strong: the mutation analysis measures that."
            )
        for mutation in study.mutation:
            if mutation["unit"] != unit or not mutation["planted"]:
                continue
            mine = [v for v in study.verdicts if v["unit"] == unit]
            text = (
                f"{unit}: the evaluations kill {mutation['killed']} of "
                f"{mutation['planted']} mutants."
            )
            survivors: Sequence[str] = mutation["survivors"]
            judged = {str(v["id"]) for v in mine}
            if not survivors:
                text += " No mutant survives."
            elif study.gate == "complete" and set(survivors) <= judged:
                gaps = sum(1 for v in mine if v["verdict"] == "gap")
                text += (
                    f" The verdict gap was given to {gaps} of the {len(survivors)} "
                    "survivors."
                    if gaps
                    else f" None of the {len(survivors)} survivors has the verdict "
                    "gap: no survivor names a promise without an evaluation."
                )
            else:
                continue
            found.append(text)
    return found


# -------------------------------------------------------------------------- the charts


def _units(study: Study) -> tuple[str, ...]:
    names = {str(r["unit"]) for r in study.runs} | {
        str(m["unit"]) for m in study.mutation
    }
    return tuple(sorted(names))


def _short(units: Sequence[str]) -> tuple[str, ...]:
    """The last part of each dotted name, if the parts are distinct."""
    short = tuple(u.rsplit(".", 1)[-1] for u in units)
    return short if len(set(short)) == len(units) else tuple(units)


def study_charts(study: Study) -> dict[str, Chart]:
    """The charts of a study, by the name of their file.

    ``runs`` counts the runs of each unit as accepted, rejected and aborted. ``attempts``
    counts the completed runs by the number of attempts they made. ``mutation`` counts
    the mutants of each unit as killed and surviving. ``verdicts`` counts the verdicts of
    the gate and ``categories`` the categories of the coding, by unit. A chart of a part
    that is not done has no bar and says "no data".

    Args:
        study: The study.

    Returns:
        dict[str, Chart]: The five charts, in the order of the report.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import load_spec, make_sample_repo
        from babregen.study import read_study, study_charts

        with TemporaryDirectory() as tmp:
            root = make_sample_repo(Path(tmp) / "demo")
            (root / "regen" / "runs" / "study").mkdir(parents=True)
            study = read_study(load_spec(root), root / "regen" / "runs" / "study")
            for name, chart in study_charts(study).items():
                print(name, "-", chart.title)
        ```
    """
    units = _units(study)
    short = _short(units)

    def count(rows: Sequence[Row], unit: str, **where: object) -> int:
        return sum(
            1
            for r in rows
            if r["unit"] == unit and all(r[k] == v for k, v in where.items())
        )

    completed = _verdict_runs(study)
    most = max([int(r["attempts"]) for r in completed] or [0])
    tries = tuple(range(1, most + 1))
    verdict_words = tuple(vocab.names(vocab.VERDICTS))
    category_words = tuple(vocab.names(vocab.CATEGORIES))
    return {
        "runs": Chart(
            "Runs of the generator by verdict",
            "unit",
            "runs",
            short,
            (
                Series(
                    "accepted",
                    tuple(count(completed, u, accepted=True) for u in units),
                ),
                Series(
                    "rejected",
                    tuple(count(completed, u, accepted=False) for u in units),
                ),
                Series(
                    "aborted or without a module",
                    tuple(
                        sum(
                            1
                            for r in study.runs
                            if r["unit"] == u
                            and (r["status"] != "completed" or r["accepted"] is None)
                        )
                        for u in units
                    ),
                ),
            ),
        ),
        "attempts": Chart(
            "Completed runs by the attempts they made",
            "attempts",
            "runs",
            tuple(str(n) for n in tries),
            (
                Series(
                    "accepted",
                    tuple(
                        sum(
                            1 for r in completed if r["attempts"] == n and r["accepted"]
                        )
                        for n in tries
                    ),
                ),
                Series(
                    "rejected",
                    tuple(
                        sum(
                            1
                            for r in completed
                            if r["attempts"] == n and r["accepted"] is False
                        )
                        for n in tries
                    ),
                ),
            ),
        ),
        "mutation": Chart(
            "Mutants by outcome",
            "unit",
            "mutants",
            _short([str(m["unit"]) for m in study.mutation]),
            (
                Series("killed", tuple(_int(m["killed"]) for m in study.mutation)),
                Series(
                    "survived",
                    tuple(len(m["survivors"]) for m in study.mutation),
                ),
            ),
        ),
        "verdicts": Chart(
            "Verdicts of the gate on the surviving mutants",
            "verdict",
            "survivors",
            verdict_words,
            tuple(
                Series(
                    name,
                    tuple(count(study.verdicts, u, verdict=w) for w in verdict_words),
                )
                for u, name in zip(units, short, strict=True)
            ),
        ),
        "categories": Chart(
            "Categories of the coding of the rejected runs",
            "category",
            "rejected runs",
            category_words,
            tuple(
                Series(
                    name,
                    tuple(
                        count(study.categories, u, category=w) for w in category_words
                    ),
                )
                for u, name in zip(units, short, strict=True)
            ),
        ),
    }


# -------------------------------------------------------------------------- the report


@dataclass(frozen=True)
class _Heading:
    """The heading of a part of a section."""

    text: str


_Block = str | list[str] | list[list[str]] | tuple[str, str] | _Heading
"""A paragraph, a list of items, a table (the first row is the header), a figure as the
pair of its chart name and its caption, or the heading of a part of a section."""


def _is_table(block: list[str] | list[list[str]]) -> TypeGuard[list[list[str]]]:
    """Whether `block` is a table: its first row is a list."""
    return bool(block) and isinstance(block[0], list)


@dataclass(frozen=True)
class _Section:
    """A section of the report: its title, the question it answers and its blocks."""

    title: str
    question: str | None
    blocks: list[_Block]


def _asked(question: str) -> str:
    """The line that opens a section and names the research question it answers."""
    return f"Research question {question}: {RESEARCH_QUESTIONS[question]}"


_PLACE_TITLES = {
    "harness": "Harness: the driver and the judge",
    "study": "Study: the steps that are left",
    "specification": "Specification: the records and the durable evaluations",
    "generator": "Generator and protocol",
    "code": "Code: the module of a unit",
    "report": "Report: where the results are written up",
}


def _stop(text: str) -> str:
    """`text` as a sentence: with a full stop unless it ends with one."""
    return text if text.endswith((".", "?", "!")) else text + "."


def _capital(text: str) -> str:
    return text[:1].upper() + text[1:]


def _percent(part: int, whole: int) -> str:
    return f"{100 * part / whole:.1f}%" if whole else "-"


def _shown(value: float | None) -> str:
    """A number of a record for a cell: ``-`` for what the record does not hold."""
    if value is None:
        return "-"
    return f"{value:.1f}" if isinstance(value, float) else str(value)


def _total(values: Iterable[float | None]) -> float | None:
    """The sum of the values that are held; None if none is."""
    held = [v for v in values if v is not None]
    return sum(held) if held else None


def _pair_cells(value: tuple[int, ...] | None, width: int) -> list[str]:
    return [str(n) for n in value] if value is not None else ["-"] * width


def _outcome_table(study: Study) -> list[list[str]]:
    """The outcome of the runs of each unit and of all of them, by attempt."""
    rows = [
        [
            "unit",
            "accepted at the first attempt",
            "accepted after a repair",
            "rejected",
            "no module",
            "aborted tries",
            "attempts in total",
            "seconds in total",
            "input tokens",
            "output tokens",
            "distinct final modules",
        ]
    ]
    groups = [
        (unit, [r for r in study.runs if r["unit"] == unit]) for unit in _units(study)
    ]
    for unit, mine in [*groups, ("all", list(study.runs))]:
        if not mine:
            continue
        done = [r for r in mine if r["status"] == "completed"]
        good = [r for r in done if r["accepted"] is True]
        first = [r for r in good if (r["final_attempt"] or r["attempts"]) == 1]
        aborted = Counter(
            str(r["abort_class"] or "unknown")
            for r in mine
            if r["status"] != "completed"
        )
        finals = [str(r["final_sha256"]) for r in mine if r["final_sha256"]]
        rows.append(
            [
                unit,
                str(len(first)),
                str(len(good) - len(first)),
                str(sum(1 for r in done if r["accepted"] is False)),
                str(sum(1 for r in done if not isinstance(r["accepted"], bool))),
                ", ".join(f"{k} {v}" for k, v in sorted(aborted.items())) or "-",
                str(sum(r["attempts"] for r in mine)),
                _shown(_total(r["seconds"] for r in mine)),
                _shown(_total(r["input_tokens"] for r in mine)),
                _shown(_total(r["output_tokens"] for r in mine)),
                f"{len(set(finals))} of {len(finals)}",
            ]
        )
    return rows


def _opinion_tables(study: Study, accepted: Sequence[_RunRow]) -> list[_Block]:
    """The unit tests, the dependents and the control of each run, and their sum by unit."""
    header = [
        "run",
        "unit",
        "unit tests passed",
        "unit tests failed",
        "unit tests errors",
        "dependents passed",
        "dependents failed",
        "control evaluations passed",
        "control dependents passed",
        "control dependents failed",
    ]
    per_run = [header] + [
        [
            str(r["name"]),
            str(r["unit"]),
            *_pair_cells(r["unit_tests"], 3),
            *_pair_cells(r["dependents"], 2),
            r["control_evaluations"],
            *_pair_cells(r["control_dependents"], 2),
        ]
        for r in study.runs
    ]
    per_unit = [
        [
            "unit",
            "accepted runs",
            "accepted runs with failing or erroring unit tests",
            "accepted runs with failing dependents",
        ]
    ]
    for unit, mine in [
        *((u, [r for r in accepted if r["unit"] == u]) for u in _units(study)),
        ("all", list(accepted)),
    ]:
        tests = [r["unit_tests"] for r in mine if r["unit_tests"] is not None]
        deps = [r["dependents"] for r in mine if r["dependents"] is not None]
        per_unit.append(
            [
                unit,
                str(len(mine)),
                f"{sum(1 for t in tests if t[1] or t[2])} of {len(tests)}",
                f"{sum(1 for d in deps if d[1])} of {len(deps)}",
            ]
        )
    return [
        (
            "Unit tests, dependents and the control of each run. The counts are those of "
            "the final candidate. The control is the original module at the base commit. "
            "A value that the record does not hold is shown as `-`."
        ),
        per_run,
        per_unit,
        (
            "Unit tests never affect acceptance. A run is accepted if its evaluations "
            "pass without failure, error or skip and no dependent of the final candidate "
            "fails."
        ),
    ]


def _survivor_table(study: Study) -> list[_Block]:
    """The surviving mutants with their change, or the sentence that there is none."""
    rows = [
        [
            str(m["unit"]),
            str(d["id"]),
            str(d["line"]) if d["line"] != "" else "-",
            d["operator"] or "-",
            _code([d["original"]]) if d["original"] else "-",
            _code([d["mutated"]]) if d["mutated"] else "-",
        ]
        for m in study.mutation
        for d in m["details"]
    ]
    if not rows:
        return ["No mutant survives, so there is no table of survivors."]
    table = [["unit", "mutant", "line", "operator", "original", "changed"]] + rows
    return [table]


def _sections(study: Study) -> list[_Section]:
    protocol = study.protocol
    completed = _verdict_runs(study)
    accepted = [r for r in completed if r["accepted"] is True]
    rejected = _rejected(study)
    other = [r for r in study.runs if r not in accepted and r not in rejected]
    units = _units(study)

    def joined(
        values: Sequence[str | tuple[str, str]], empty: str = "not known"
    ) -> str:
        texts = [
            f"`{v}`" if isinstance(v, str) else f"`{v[0]}`, SHA-256 `{v[1]}`"
            for v in values
        ]
        return "; ".join(texts) if texts else empty

    head: list[_Block] = [
        [
            ["item", "value"],
            ["study directory", f"`{study.path}`"],
            ["protocol record", f"`{protocol['record']}`" if protocol["record"] else "none"],
            ["title of the record", str(protocol["title"]) or "not known"],
            ["approved by", str(protocol["approved_by"]) or "not known"],
            ["base commit", joined(protocol["base"])],
            ["tags on the base commit", joined(protocol["tags"], "none found")],
            ["babregen", joined(protocol["versions"])],
            ["generator", joined(protocol["models"], "no run of a generator")],
            ["context length", joined(protocol["context_lengths"])],
            ["first and last time of a run", (f"{protocol['started'] or '-'} to "
             f"{protocol['finished'] or '-'}")],
        ]
    ]  # fmt: skip

    controls: list[_Block] = (
        [
            [
                [
                    "control",
                    "unit",
                    "expected",
                    "observed",
                    "as expected",
                    "evaluations passed of run",
                ]
            ]
            + [
                [
                    str(c["name"]),
                    str(c["unit"]),
                    (
                        "no expectation in the name"
                        if c["expected"] is None
                        else _verdict(c["expected"])
                    ),
                    _verdict(c["accepted"]),
                    (
                        "-"
                        if c["expected"] is None
                        else "yes" if c["accepted"] is c["expected"] else "NO"
                    ),
                    c["evaluations"],
                ]
                for c in study.controls
            ],
            (
                "A control whose name ends in `-positive` must be accepted and one whose "
                "name ends in `-negative` must be rejected. For any other control the "
                "protocol record states the expectation."
            ),
        ]
        if study.controls
        else [f"Not done: `{study.path}/controls/` holds no scored control."]
    )

    mutation: list[_Block] = (
        [
            [
                [
                    "unit",
                    "mutants",
                    "killed",
                    "survived",
                    "mutation score",
                    "survivors",
                    "baseline evaluations passed",
                    "killed by the time limit",
                ]
            ]
            + [
                [
                    str(m["unit"]),
                    str(m["planted"]),
                    str(m["killed"]),
                    str(len(m["survivors"])),
                    _percent(_int(m["killed"]), _int(m["planted"])),
                    ", ".join(m["survivors"]) or "-",
                    _shown(m["baseline"]),
                    _shown(m["timed_out"]),
                ]
                for m in study.mutation
            ],
            ("mutation", "Mutants of each unit, killed and surviving."),
            *_survivor_table(study),
        ]
        if study.mutation
        else [
            f"Not done: `{study.path}/mutation/` holds no result of `babregen mutate`."
        ]
    )

    runs: list[_Block]
    if study.runs:
        per_unit = [["unit", "runs", "accepted", "rejected", "aborted or no module",
                     "accepted of completed"]]  # fmt: skip
        for unit in units:
            mine = [r for r in study.runs if r["unit"] == unit]
            if not mine:
                continue
            good = sum(1 for r in mine if r in accepted)
            bad = sum(1 for r in mine if r in rejected)
            per_unit.append(
                [unit, str(len(mine)), str(good), str(bad), str(len(mine) - good - bad),
                 f"{good} of {good + bad}"]
            )  # fmt: skip
        per_unit.append(
            ["all", str(len(study.runs)), str(len(accepted)), str(len(rejected)),
             str(len(other)), f"{len(accepted)} of {len(completed)}"]
        )  # fmt: skip
        reproduced = Counter(str(r["reproduction"]) for r in study.runs)
        runs = [
            per_unit,
            (
                "Outcome of the runs of each unit by attempt. An aborted try has no "
                "verdict. Seconds and tokens are summed over the sessions of the runs "
                "that record them, and `-` stands for a unit none of whose runs records "
                "them."
            ),
            _outcome_table(study),
            ("runs", "Runs of the generator for each unit, by verdict."),
            ("attempts", "Completed runs by the number of attempts they made."),
            "Canary: "
            + (
                ", ".join(f"`{c['name']}` {c['status']}" for c in study.canaries)
                or "none"
            )
            + ". Reproduction of the runs with a verdict: "
            + f"{reproduced['reproduced']} reproduced, {reproduced['differs']} differ, "
            + f"{reproduced['not done']} not scored again.",
            [
                [
                    "run",
                    "unit",
                    "seed",
                    "status",
                    "verdict",
                    "attempts",
                    "evaluations passed of run",
                    "seconds",
                    "input tokens",
                    "output tokens",
                    "reproduction",
                ]
            ]
            + [
                [
                    str(r["name"]),
                    str(r["unit"]),
                    str(r["seed"]),
                    str(r["status"]),
                    _verdict(r["accepted"]),
                    str(r["attempts"]),
                    r["evaluations"],
                    _shown(r["seconds"]),
                    _shown(r["input_tokens"]),
                    _shown(r["output_tokens"]),
                    str(r["reproduction"]),
                ]
                for r in study.runs
            ],
            *_opinion_tables(study, accepted),
        ]
    else:
        runs = [f"Not done: `{study.path}/` holds no run of `babregen local`."]

    gate: list[_Block]
    if study.gate == "complete":
        words = vocab.names(vocab.VERDICTS)
        gate = [
            [["unit", *words]]
            + [
                [
                    unit,
                    *(
                        str(
                            sum(
                                1
                                for v in study.verdicts
                                if v["unit"] == unit and v["verdict"] == w
                            )
                        )
                        for w in words
                    ),
                ]
                for unit in sorted({str(v["unit"]) for v in study.verdicts})
            ],
            ("verdicts", "Verdicts of the gate, by unit."),
            [["survivor", "verdict", "what it says"]]
            + [
                [
                    f"{v['unit']} {v['id']}",
                    str(v["verdict"]),
                    (
                        VERDICT_ACTIONS[str(v["verdict"])].says
                        if v["verdict"] in VERDICT_ACTIONS
                        else "-"
                    ),
                ]
                for v in study.verdicts
            ],
            (
                f"`babregen gate report {study.path}/gate` prints every rating in its "
                f"order, and `babregen gate check {study.path}/gate` verifies the files."
            ),
        ]
    elif study.gate == "open":
        gate = [
            (
                f"Open: `{study.path}/gate/` exists and has no `verdicts.toml` yet. "
                f"`babregen gate check {study.path}/gate` prints the stage that is reached."
            )
        ]
    else:
        gate = [
            f"Not done: there is no `{study.path}/gate/`. "
            + (
                f"{len(_survivors(study))} surviving mutants wait for a verdict."
                if _survivors(study)
                else "No mutation file names a survivor."
            )
        ]

    coding: list[_Block]
    if study.coding == "complete":
        coding = [
            [["run", "unit", "category", "confidence", "what it says"]]
            + [
                [
                    str(c["run"]),
                    str(c["unit"]) or "-",
                    str(c["category"]),
                    str(c["confidence"]) or "-",
                    (
                        CATEGORY_ACTIONS[str(c["category"])].says
                        if c["category"] in CATEGORY_ACTIONS
                        else "-"
                    ),
                ]
                for c in study.categories
            ],
            ("categories", "Categories of the coding, by unit."),
            (
                f"`babregen coding report {study.path}/coding` prints the answers of both "
                "stages, and `babregen coding check` verifies the files."
            ),
        ]
    elif study.coding == "open":
        coding = [
            f"Open: `{study.path}/coding/` exists and has no `answers-final.toml` yet."
        ]
    else:
        coding = [
            f"Not done: there is no `{study.path}/coding/`. "
            + (
                f"{len(rejected)} rejected runs wait for a category."
                if rejected
                else "No run was rejected, so the study has no coding."
            )
        ]

    deviations: list[_Block] = (
        [
            (
                "The files show the following against the protocol. The report cannot know "
                "whether the protocol record allows a case; the record decides."
            ),
            list(study.deviations),
        ]
        if study.deviations
        else ["The rules of this report found no deviation in the files."]
    )

    recommendations: list[_Block]
    if study.recommendations:
        numbered = list(enumerate(study.recommendations, start=1))
        recommendations = [
            (
                "Each recommendation comes from a fixed rule and names the finding it "
                "rests on, with counts from the files. The priority is a rule too: high "
                "if the finding puts a verdict of this study in doubt, stands behind a "
                "rejected run or names a promise that no evaluation guards; medium if a "
                "step of the study is left or the finding costs attempts without a "
                "rejected run; low if nothing is required. The tool acts on none of "
                "them: every change is a decision of the maintainer. A change of the "
                "records or of the generator is tested by a new study under a new "
                "protocol record, and the runs of this study stay as they are."
            ),
            [["no.", "priority", "where a change is due", "files or command"]]
            + [
                [f"R{n}", r.priority, r.place, r.where]
                for n, r in sorted(
                    numbered,
                    key=lambda item: (_PRIORITIES.index(item[1].priority), item[0]),
                )
            ],
            "The table lists the recommendations by priority, the parts below by place.",
        ]
        for place in _PLACES:
            mine = [(n, r) for n, r in numbered if r.place == place]
            if not mine:
                continue
            recommendations.append(_Heading(_PLACE_TITLES[place]))
            for n, r in mine:
                recommendations.append(
                    _stop(f"R{n}, priority {r.priority}: {r.finding}")
                )
                recommendations.append(
                    [_stop(f"Evidence: {e}") for e in r.evidence]
                    + [_stop(f"What to do: {_capital(r.action)}")]
                    + ([_stop(f"How to check: {_capital(r.check)}")] if r.check else [])
                    + [f"Files or command: {r.where}"]
                )
        empty = [p for p in _PLACES if all(r.place != p for r in study.recommendations)]
        if empty:
            recommendations.append(
                "No rule of this report names a finding for: " + ", ".join(empty) + "."
            )
    else:
        recommendations = [
            (
                "No rule of this report asks for a change: no step is left, and no verdict "
                "and no category names a change in the specification, the generator or the "
                "harness."
            )
        ]
    if study.confirmed:
        recommendations.append(_Heading("What the results confirm"))
        recommendations.append(
            "These parts need no change. Each line is a count of this study and holds "
            "for its units, its seeds and its generator."
        )
        recommendations.append(list(study.confirmed))

    models = protocol["models"]
    limits: list[_Block] = [
        [
            f"The study has {len(completed)} completed "
            + ("run" if len(completed) == 1 else "runs")
            + f" of {len(units)} "
            + ("unit" if len(units) == 1 else "units")
            + (
                f" with {len(models)} generator" + ("" if len(models) == 1 else "s")
                if models
                else ""
            )
            + ". These are counts, not rates: they say nothing about another model, "
            "another unit or another setting of the generator.",
            (
                "An accepted run passed the durable evaluations of its unit. It says that "
                "the records and the evaluations were enough for this generator and this "
                "seed, not that the module is correct beyond the evaluations."
            ),
            (
                "The mutation score counts the mutants that the tool planted. A survivor "
                "with the verdict `equivalent` or `output` is no gap, and a score below "
                "100% is no defect by itself."
            ),
            (
                "The verdicts of the gate and the categories of the coding are the "
                "judgement of one person. The proposals of a model are proposals."
            ),
            (
                "This report reads the files and trusts them. `babregen gate check`, "
                "`babregen coding check` and `babregen rescore` verify them."
            ),
        ]
    ]
    drafted: list[_Block]
    if study.drafts:
        drafted = [
            (
                "The record of each unit is deleted on a temporary checkout of the base "
                "commit, `babregen new-unit` drafts it anew, and the draft is compared "
                "with the record field by field. No model and no person takes part, and "
                "the working tree is not changed."
            ),
            redraft_cells(study.drafts),
            (
                "A cell gives what the draft holds out of what the record holds. The "
                "lines below list the check IDs of each draft by level, with the number "
                "of findings in brackets, and the files that the draft misses or lists "
                "without the record."
            ),
            redraft_lines(study.drafts),
        ]
    else:
        drafted = [
            study.drafts_note or "Not done: no comparison of the drafts was made."
        ]

    sections = [
        _Section("Protocol and freeze", None, head),
        _Section("Drafts of the unit records", "RQ1", drafted),
        _Section("Controls", None, controls),
        _Section("Mutation analysis", "RQ2", mutation),
        _Section("Runs and reproduction", "RQ3", runs),
        _Section("Gate on the surviving mutants", "RQ2", gate),
        _Section("Coding of the rejected runs", "RQ4", coding),
        _Section("Deviations", None, deviations),
        _Section("Recommendations", None, recommendations),
        _Section("Limits", None, limits),
    ]
    for section in sections:
        if section.question:
            section.blocks.insert(0, _asked(section.question))
    sections[0].blocks.append(
        "The study answers four research questions. Each section below that answers one "
        "opens with a line that names it."
    )
    sections[0].blocks.append(
        [
            f"{question}: {text} Answered in: "
            + ", ".join(f"`{s.title}`" for s in sections if s.question == question)
            + "."
            for question, text in RESEARCH_QUESTIONS.items()
        ]
    )
    return sections


def _cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


_NOTE = (
    "This section was written by the language model `{model}` (seed {seed}) from the "
    "text of the report above (SHA-256 `{sha}`). It is not part of the deterministic "
    "report and it may be wrong: where it differs from the sections above, they hold."
)


def _summary_tail(summary: ModelSummary) -> str:
    if summary.unknown_numbers:
        return (
            "Numbers of this summary that do not occur in the report: "
            + ", ".join(summary.unknown_numbers)
            + ". Check each of them before it is used."
        )
    return "Every number of this summary occurs in the report."


def report_markdown(
    study: Study, figures: str | None = None, summary: ModelSummary | None = None
) -> str:
    """The report of a study as Markdown.

    The text holds no time of its writing and no absolute path, and it is a function of
    `study` alone: `read_study` has made the one comparison that takes git (the drafts of
    the unit records) and kept it in the study. For the same `study` the bytes are the
    same. Two reads of the same files give the same bytes if the base commit and the
    version of the tool that drafts and checks the records are the same, because a
    newer tool may draft other records or raise other findings. With `figures` each chart is shown from ``<figures>/<name>.svg``, a
    path relative to the report. With `summary` a last section holds the text of the
    model between a note that names the model and a line that lists the numbers that the
    report does not hold.

    Args:
        study: The study.
        figures: The directory of the figure files relative to the report, or None to
            show the tables only.
        summary: The summary of a model, or None.

    Returns:
        str: The Markdown text, ending with a line break.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import load_spec, make_sample_repo
        from babregen.study import read_study, report_markdown

        with TemporaryDirectory() as tmp:
            root = make_sample_repo(Path(tmp) / "demo")
            (root / "regen" / "runs" / "study").mkdir(parents=True)
            study = read_study(load_spec(root), root / "regen" / "runs" / "study")
            text = report_markdown(study)
            print("\\n".join(line for line in text.splitlines() if line.startswith("#")))
        ```
    """
    out = [f"# Report of the study `{study.path}`", ""]
    for section in _sections(study):
        out += [f"## {section.title}", ""]
        for block in section.blocks:
            if isinstance(block, _Heading):
                out += [f"### {block.text}", ""]
            elif isinstance(block, str):
                out += [block, ""]
            elif isinstance(block, tuple):
                if figures is not None:
                    out += [f"![{block[1]}]({figures}/{block[0]}.svg)", ""]
            elif _is_table(block):
                rows = block
                out.append("| " + " | ".join(_cell(c) for c in rows[0]) + " |")
                out.append("|" + "|".join(":--" for _ in rows[0]) + "|")
                out += [
                    "| " + " | ".join(_cell(c) for c in row) + " |" for row in rows[1:]
                ]
                out.append("")
            else:
                out += [f"- {item}" for item in block] + [""]
    if summary is not None:
        out += [
            "## Summary written by a model",
            "",
            _NOTE.format(
                model=summary.model, seed=summary.seed, sha=summary.report_sha256
            ),
            "",
            summary.text,
            "",
            _summary_tail(summary),
            "",
        ]
    return "\n".join(out)


def _block_data(block: _Block) -> dict[str, object]:
    """One block of a section as data, by the kind that `report_markdown` shows it as."""
    if isinstance(block, _Heading):
        return {"type": "heading", "text": block.text}
    if isinstance(block, str):
        return {"type": "text", "text": block}
    if isinstance(block, tuple):
        return {"type": "chart", "name": block[0], "caption": block[1]}
    if _is_table(block):
        rows = block
        return {
            "type": "table",
            "header": list(rows[0]),
            "rows": [list(r) for r in rows[1:]],
        }
    return {"type": "list", "items": [str(item) for item in block]}


def report_document(study: Study) -> dict[str, object]:
    """The report of a study as the document of ``babregen report --format json``.

    The document holds what `report_markdown` shows, as data: the same sections in the
    same order, and in each section the same blocks. A chart is a reference by name, as
    in `study_charts`, whether or not a figure directory is given. Like the Markdown, the
    document is a function of the study alone: the same study gives the same bytes, and the
    drafts in it depend on the base commit and on the version of the tool.
    There is no summary of a model in it.

    Args:
        study: The study.

    Returns:
        dict[str, object]: ``format`` (the integer `REPORT_FORMAT`), ``study`` (the
            directory), ``research_questions`` (`RESEARCH_QUESTIONS`) and ``sections``,
            a list of ``title``, ``question`` (an id of the questions, or None) and
            ``blocks``. A block has the key ``type``: ``text`` and ``heading`` carry
            ``text``, ``list`` carries ``items``, ``table`` carries ``header`` and
            ``rows`` (lists of strings, not escaped for Markdown) and ``chart`` carries
            ``name`` and ``caption``.

    Examples:
        ```{python}
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import load_spec, make_sample_repo
        from babregen.study import read_study, report_document

        with TemporaryDirectory() as tmp:
            root = make_sample_repo(Path(tmp) / "demo")
            (root / "regen" / "runs" / "study").mkdir(parents=True)
            study = read_study(load_spec(root), root / "regen" / "runs" / "study")
            document = report_document(study)
            print([(s["title"], s["question"]) for s in document["sections"]][:3])
            print(json.dumps(document["research_questions"])[:60])
        ```
    """
    return {
        "format": REPORT_FORMAT,
        "study": study.path,
        "research_questions": dict(RESEARCH_QUESTIONS),
        "sections": [
            {
                "title": section.title,
                "question": section.question,
                "blocks": [_block_data(block) for block in section.blocks],
            }
            for section in _sections(study)
        ],
    }


_STYLE = """
body { font: 15px/1.5 -apple-system, "Segoe UI", Helvetica, Arial, sans-serif;
       color: #111; background: #fff; max-width: 60rem; margin: 2rem auto; padding: 0 1rem; }
h1 { font-size: 1.5rem; } h2 { font-size: 1.15rem; margin-top: 2.2rem;
       border-bottom: 1px solid #999; padding-bottom: .2rem; }
h3 { font-size: 1rem; margin-top: 1.6rem; }
table { border-collapse: collapse; margin: .8rem 0; font-size: .9rem; }
th, td { border: 1px solid #999; padding: .25rem .55rem; text-align: left;
       vertical-align: top; }
th { background: #eee; }
code { font: .88em ui-monospace, Menlo, Consolas, monospace; background: #f2f2f2;
       padding: 0 .2em; }
figure { margin: 1rem 0; } figcaption { font-size: .88rem; color: #333; }
svg { max-width: 100%; height: auto; border: 1px solid #ccc; }
.model { border-left: 4px solid #666; padding-left: 1rem; }
.note { font-size: .9rem; color: #333; }
"""


def _inline(text: str) -> str:
    """Escaped text in which a span between backquotes is code."""
    parts = escape(text).split("`")
    return "".join(
        f"<code>{part}</code>" if i % 2 else part for i, part in enumerate(parts)
    )


def report_html(study: Study, summary: ModelSummary | None = None) -> str:
    """The report of a study as one HTML page with the charts inside.

    The page holds the sections of `report_markdown`, each chart as an SVG element above
    its caption, and the tables with the numbers of the charts. It loads nothing: there
    is no script, no link to a style sheet, a font or an image, so the page can be opened
    from a disk without a network and archived as one file.

    Args:
        study: The study.
        summary: The summary of a model, or None.

    Returns:
        str: The HTML document.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import load_spec, make_sample_repo
        from babregen.study import read_study, report_html

        with TemporaryDirectory() as tmp:
            root = make_sample_repo(Path(tmp) / "demo")
            (root / "regen" / "runs" / "study").mkdir(parents=True)
            study = read_study(load_spec(root), root / "regen" / "runs" / "study")
            page = report_html(study)
            print(page.count("<svg"), "charts,", "<script" in page)
        ```
    """
    charts = study_charts(study)
    title = f"Report of the study {study.path}"
    out = [
        "<!DOCTYPE html>",
        '<html lang="en">',
        "<head>",
        '<meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        f"<title>{escape(title)}</title>",
        f"<style>{_STYLE}</style>",
        "</head>",
        "<body>",
        f"<h1>{_inline(f'Report of the study `{study.path}`')}</h1>",
    ]
    for section in _sections(study):
        out.append(f"<h2>{escape(section.title)}</h2>")
        for block in section.blocks:
            if isinstance(block, _Heading):
                out.append(f"<h3>{_inline(block.text)}</h3>")
            elif isinstance(block, str):
                out.append(f"<p>{_inline(block)}</p>")
            elif isinstance(block, tuple):
                out.append(
                    f"<figure>\n{chart_svg(charts[block[0]])}"
                    f"<figcaption>{_inline(block[1])}</figcaption>\n</figure>"
                )
            elif _is_table(block):
                rows = block
                out.append("<table>")
                out.append(
                    "<tr>"
                    + "".join(f"<th>{_inline(c)}</th>" for c in rows[0])
                    + "</tr>"
                )
                for row in rows[1:]:
                    out.append(
                        "<tr>"
                        + "".join(f"<td>{_inline(c)}</td>" for c in row)
                        + "</tr>"
                    )
                out.append("</table>")
            else:
                out.append("<ul>")
                out += [f"<li>{_inline(str(item))}</li>" for item in block]
                out.append("</ul>")
    if summary is not None:
        note = _NOTE.format(
            model=summary.model, seed=summary.seed, sha=summary.report_sha256
        )
        out.append("<h2>Summary written by a model</h2>")
        out.append(f'<p class="note">{_inline(note)}</p>')
        out.append('<div class="model">')
        for paragraph in re.split(r"\n\s*\n", summary.text):
            out.append(f"<p>{_inline(paragraph)}</p>")
        out.append("</div>")
        out.append(f'<p class="note">{_inline(_summary_tail(summary))}</p>')
    out += ["</body>", "</html>", ""]
    return "\n".join(out)


_NUMBER = re.compile(r"(?<![\w.])\d+(?:[.,]\d+)*(?![\w]|\.\d)")


def model_summary(report: str, text: str, model: str, seed: int) -> ModelSummary:
    """Wrap the summary that a model wrote from `report`.

    The function calls no model. It records the hash of the report that the model got
    and compares the numbers: every number of `text` (digits, with ``.`` or ``,`` inside)
    that does not stand as a number in `report` is listed, so that a reader sees a figure
    that the model made up or computed itself. A number inside a word or an identifier
    (``M003``, ``seed1``) is not looked at.

    Args:
        report: The report text that the model got, without a summary section.
        text: What the model wrote.
        model: The identifier of the model.
        seed: The seed of the request.

    Returns:
        ModelSummary: The summary for `report_markdown` and `report_html`.

    Examples:
        ```{python}
        from babregen.study import model_summary

        report = "| all | 12 | 10 | 2 |\\n28 of 31 mutants were killed (90.3%).\\n"
        summary = model_summary(report, "10 of 12 runs (83%) were accepted.\\n", "m", 3)
        print(summary.unknown_numbers, summary.report_sha256[:8])
        ```
    """
    known = set(_NUMBER.findall(report))
    unknown: list[str] = []
    for number in _NUMBER.findall(text):
        if number not in known and number not in unknown:
            unknown.append(number)
    return ModelSummary(
        model=model,
        seed=seed,
        text=text.strip(),
        report_sha256=hashlib.sha256(report.encode("utf-8")).hexdigest(),
        unknown_numbers=tuple(unknown),
    )
