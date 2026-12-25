# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""What a study directory holds, as one report: ``babregen report DIR``.

A study is a directory below ``regen/runs/`` in which the steps of a protocol leave their
files. `read_study` reads them by their place:

- ``DIR/<run>/run.toml``: a run of ``babregen run``; one with the protocol ``canary`` is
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
analysis, the runs and their reproduction, the gate, the coding, the integrity of the
archive, the deviations from the protocol, the recommendations and the limits. The
deviations are those that the files show, among them every difference from the plan of
``regen/ui.toml`` and every difference of the integrity checks. The blocks of
``deviations.toml`` that a person recorded are listed apart. `report_document` gives
them as data. `study_charts` gives the charts of these numbers.

The five research questions of a study are `RESEARCH_QUESTIONS`. A section that answers
one opens with a line that names it: the drafts answer RQ1, the mutation analysis and the
gate RQ2, the runs RQ3, the coding RQ4 and the changes after the runs RQ5.

The report opens with a summary: one headline, a table with one line for each question
and for the controls, the reproduction, the integrity of the archive and the deviations,
and a grid with one mark for each run. The recommendations and the limits follow, then
the details by question, the archive, and an appendix with the tables that hold one row
for each run. Every sentence of the summary comes from a fixed rule on the files.

Everything here is deterministic and reads only. The recommendations come from fixed
rules: the consequences of a verdict and of a category are those of
`babregen.review.results`, and every recommendation names the finding it rests on, with
its counts, what to do, and how to see that it worked. The
report recomputes the SHA-256 of the bundle, of the kept module of each attempt and of the
final candidate of each run, and compares the recorded hashes and the scoring environment
across the records. It trusts every other number of the files: ``babregen gate check``,
``babregen coding check`` and ``babregen rescore`` verify the gate, the coding and the
reproduction. `model_summary` wraps a text that a language
model wrote from the report, so that a reader sees who wrote it and which of its numbers
the report does not hold; the model is called elsewhere (``babregen.drivers``).
"""

from __future__ import annotations

import difflib
import hashlib
import json
import posixpath
import re
import tomllib
from collections import Counter
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from html import escape
from pathlib import Path, PurePosixPath
from typing import TypedDict, TypeGuard
from urllib.parse import quote

import babregen._git as _git  # noqa: PLR0402 - the check reads "from babregen import" as the root package
from babregen._tools import ConfigurationError, ExternalToolError
from babregen.checks import CHECKS
from babregen.figures import Chart, Figure, Grid, Series, Spans, Strip, chart_svg
from babregen.redraft import (
    DraftComparison,
    redraft,
    redraft_cells,
    redraft_lines,
)
from babregen.review import _engine, vocab
from babregen.review.results import (
    CATEGORY_ACTIONS,
    CODING_PLANTED_ACTION,
    CODING_UNKNOWN_ACTION,
    PLANTED_ACTION,
    SHOWN_AT_PLACE,
    SHOWN_FOR_PATTERN,
    UNKNOWN_ACTION,
    UNKNOWN_SAYS,
    VERDICT_ACTIONS,
)
from babregen.review.runs import failing_evaluations
from babregen.spec import RegenSpec, SpecError
from babregen.studyfacts import (
    DEVIATIONS,
    expected_verdict,
    in_order,
    read_deviations,
    reproduction,
    survivor_count,
    survivors,
)
from babregen.studyplan import StudyPlan, load_ui

CHANGES = "change"
"""The directory of a study that holds the changes after the runs, one directory each."""

STATUS_CLEAR, STATUS_LOOK, STATUS_OPEN = "clear", "look at this", "not done"
"""The three words of the column ``status`` of the summary of a report."""

__all__ = [
    "CHANGES",
    "DROPPED_CHARTS",
    "GRID_STATES",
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

REPORT_FORMAT = 2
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
    "RQ5": (
        "When one record changes, does the tool name exactly the units that must be "
        "regenerated, and are these units rebuilt and accepted again?"
    ),
}
"""The five research questions of a study, by id.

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
    unit_test_imports: tuple[str, ...]
    module_file: str
    module_lines: int | None
    dependents: tuple[int, int] | None
    control_evaluations: str
    control_dependents: tuple[int, int] | None


class _RepeatRow(TypedDict):
    unit: str
    seed: str
    run: str
    again: str
    prompt: str
    reply: str
    module: str
    verdict: str


class _CheckRow(TypedDict):
    check: str
    checked: int
    agree: int
    differ: int
    not_recorded: int


class _StageRow(TypedDict):
    stage: str
    records: int
    started: str
    finished: str


class _RecordedRow(TypedDict):
    id: str
    clause: int
    text: str


class _VerdictRow(TypedDict):
    unit: str
    id: str
    verdict: str
    reason: str
    proposal: str
    honest: str
    item: str
    group: str
    plantable: bool


class _CategoryRow(TypedDict):
    run: str
    unit: str
    category: str
    reason: str
    item: str
    cause: str
    proposal: str
    honest: str
    plantable: bool


class _ChangeRow(TypedDict):
    name: str
    done: bool
    expected: tuple[str, ...] | None
    stale: tuple[str, ...]
    current: tuple[str, ...]
    nodes: tuple[str, ...]
    runs: tuple[tuple[str, object], ...]


class _AttemptRow(TypedDict):
    run: str
    unit: str
    n: object
    scored: bool
    candidate_class: str
    failed: object
    errors: object
    skipped: object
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
        rule (str): The name of the rule that gave the recommendation, such as
            ``verdict``, ``first-failure`` or ``gap-reports``.
        unit (str): The unit that the finding is about; empty for none or several.
        subject (tuple[str, ...]): What the finding is about: the mutant ids of the
            rules ``verdict``, ``second-rating`` and ``equivalent``, the evaluation of
            ``first-failure``, the intent ids of ``gap-reports``, else the controls or
            runs.
        short (str): The finding in a few words, for the table of the decisions.
        todo (str): What to do in a few words, for the same table.

    Examples:
        ```{python}
        from babregen.study import Recommendation

        item = Recommendation("study", "3 survivors have no verdict", "run the gate",
                              "babregen gate prepare")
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
    rule: str = ""
    unit: str = ""
    subject: tuple[str, ...] = ()
    short: str = ""
    todo: str = ""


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
        gate (str): ``not done``, ``open``, ``complete``, or ``not read`` for a gate
            directory of an earlier babregen, from which no verdict is counted.
        gate_note (str): For a gate that is not read, the sentence that names the last
            version that reads it; else ``""``.
        verdicts (tuple[Mapping[str, object], ...]): One row for each survivor: ``unit``,
            ``id``, ``verdict`` (the rating: a verdict, or ``unknown``), ``reason``,
            ``proposal`` (the verdict of the proposal that the page showed), ``honest``
            (the verdict of the honest proposal; it differs from ``proposal`` for a
            planted proposal), ``item`` (the question that held the survivor),
            ``group`` (the answer to that item; it differs from ``verdict`` for an
            exception) and ``plantable`` (whether a draw could plant the item; False
            where its place showed every verdict).
        coding (str): ``not done``, ``open``, ``complete``, or ``not read`` for a coding
            directory of an earlier babregen, from which no category is counted.
        categories (tuple[Mapping[str, object], ...]): One row for each run of
            ``categories.toml``: ``run``, ``unit``, ``category`` (the answer to its item,
            ``unknown`` or ``tool failure``), ``reason``, ``item``, ``cause`` (the
            sentence of the suggestion that the page showed), ``proposal`` (the category
            that the page suggested; empty without a suggestion), ``honest`` (the
            category of the honest suggestion; it differs for a planted one) and
            ``plantable`` (whether a draw could plant the item).
        deviations (tuple[str, ...]): What the files show against the protocol.
        recommendations (tuple[Recommendation, ...]): What follows, from fixed rules, in
            the order of the report: by place, and by priority within a place.
        attempts (tuple[Mapping[str, object], ...]): One row for each attempt of a run:
            ``run``, ``unit``, ``n``, ``scored`` (a module was written and evaluated),
            ``candidate_class`` (why none was, for example ``no_module``), ``failed``,
            ``errors`` and ``skipped`` (the counts of the record), ``failing`` (for each failing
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
        plan_note (str): One sentence that says whether the runs were compared with the
            plan of ``regen/ui.toml``.
        repetition_note (str): One sentence that names the repetitions of the plan; ``""``
            if the runs were not compared with a plan or the plan names none.
        repeats (tuple[Mapping[str, object], ...]): One row for each run and its
            repetition (a run whose directory name holds ``-again-try``): ``unit``,
            ``seed``, ``run``, ``again`` and the cells ``prompt`` (the first prompt),
            ``reply`` (the first reply), ``module`` (the final module) and ``verdict``,
            each ``yes``, ``no`` or ``-`` if a record does not hold the value.
        integrity (tuple[Mapping[str, object], ...]): One row for each check of the
            archive that the report makes by reading and hashing files: ``check``,
            ``checked``, ``agree``, ``differ`` and ``not_recorded``.
        differences (tuple[str, ...]): One line for each difference of `integrity`, with
            the file. Each of them is also in `deviations`.
        order (tuple[Mapping[str, object], ...]): The stages in the order of the
            protocol, controls, canary, runs, reproduction and rating of the gate:
            ``stage``, ``records`` (for the gate, its ratings),
            ``started`` (the earliest time) and ``finished`` (the latest), ``-`` for a
            time that no record holds.
        order_note (str): One sentence that says whether the stages are in order.
        freeze (tuple[str, ...]): The files outside the study directory that changed
            between the base commit and HEAD, as paths below the project root.
        freeze_note (str): One sentence that says why the freeze was not checked, and
            ``""`` when it was.
        freeze_changes (tuple[tuple[str, str], ...]): The files of `freeze` that a
            change after the runs changed, as pairs of the file and the name of the
            change: the files that differ between the newest earlier commit of the
            study directory and the commit that brought ``stale.json`` of the change.
        recorded (tuple[Mapping[str, object], ...]): The deviations that a person
            recorded in ``deviations.toml`` (``babregen add deviation``): ``id``,
            ``clause`` and ``text``. They are no part of `deviations`.
        recorded_note (str): One sentence that says that ``deviations.toml`` could not be
            read, and ``""`` when it could or does not exist.
        changes (tuple[Mapping[str, object], ...]): The changes of the records after the
            runs, from ``change/<name>/`` and from the plan: ``name``, ``done`` (whether
            the directory holds a ``stale.json``), ``expected`` (the units that the plan
            expects to be stale, or None), ``stale`` and ``current`` (the units as
            ``babregen stale`` named them), ``nodes`` (the changed nodes) and ``runs``
            (pairs of the unit and the verdict of each regeneration).
        follows (Mapping[str, object] | None): For a study whose plan names the study
            before it (``[plan.follows]``): ``study`` and ``improve`` (the two
            directories, ``improve`` may be ``""``), ``note`` (why nothing is compared,
            or ``""``, and which accepted suggestions were not applied), ``counts``
            (rows of unit, what is counted, the value of the study before and the value
            of this study), ``evaluations`` (for each evaluation that came from an
            accepted suggestion and is in an evaluation file of its unit: ``function``, ``unit``,
            ``intent``, ``item``, ``candidates`` and ``failing`` (the scored candidates
            of this study and those that fail it), ``rejected`` (the rejected runs whose
            final candidate fails it) and ``alone`` (those of them that nothing else
            rejects: each evaluation that the candidate fails came from a suggestion
            for this unit, none was skipped and no dependent failed)) and ``sentences``
            (for each accepted sentence whose patch is in the files: ``unit``,
            ``intent``, ``item`` and ``path``). ``None`` for a study that follows
            none.
        targets (tuple[tuple[str, str], ...]): What a name of the report links to: pairs
            of the name (a run, a control, an evaluation, an intent item or a file) and
            a path below the project root, with ``#L<line>`` for an evaluation and an
            intent item. Every file exists, and none lies below ``sealed/``.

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
    plan_note: str = ""
    repetition_note: str = ""
    repeats: tuple[_RepeatRow, ...] = ()
    integrity: tuple[_CheckRow, ...] = ()
    differences: tuple[str, ...] = ()
    order: tuple[_StageRow, ...] = ()
    order_note: str = ""
    freeze: tuple[str, ...] = ()
    freeze_note: str = ""
    freeze_changes: tuple[tuple[str, str], ...] = ()
    recorded: tuple[_RecordedRow, ...] = ()
    recorded_note: str = ""
    changes: tuple[_ChangeRow, ...] = ()
    gate_note: str = ""
    targets: tuple[tuple[str, str], ...] = ()
    follows: Mapping[str, object] | None = None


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


def _fixed(manifest: Path, key: str, words: Sequence[object]) -> set[str]:
    """The items of a gate or a coding that no draw could plant
    (`_engine.unplantable`); none if the manifest is missing."""
    if not manifest.is_file():
        return set()
    return _engine.unplantable(_toml(manifest), key, words)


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
                "skipped": attempt.get("evaluations_skipped", 0),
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


# ------------------------------------------------- the plan, repetitions and the archive


def _n(count: int, one: str, many: str) -> str:
    return f"{count} {one if count == 1 else many}"


def _series(items: Sequence[str]) -> str:
    """The items as a list in a sentence, with a serial comma."""
    if len(items) <= 2:
        return " and ".join(items)
    return ", ".join(items[:-1]) + ", and " + items[-1]


def _plan_deviations(plan: StudyPlan, completed: Sequence[_RunRow]) -> list[str]:
    """What the completed runs show against the plan: a run that is missing, one more than
    the plan names, and a run that the plan does not name."""
    found: dict[tuple[str, str], list[str]] = {}
    for run in completed:
        found.setdefault((str(run["unit"]), str(run["seed"])), []).append(
            str(run["name"])
        )
    repeated = {(unit, str(seed)) for unit, seed in plan.repetitions}
    planned = [(unit, str(seed)) for unit, seed in plan.runs]
    deviations: list[str] = []
    for key in planned:
        unit, seed = key
        names = sorted(found.get(key, []))
        wanted = 2 if key in repeated else 1
        what = "a run and its repetition" if wanted == 2 else "a run"
        if len(names) < wanted:
            deviations.append(
                f"{unit}, seed {_seed(seed)}: the plan names {what}, but the study holds "
                f"{_n(len(names), 'completed run', 'completed runs')}"
            )
        elif len(names) > wanted:
            deviations.append(
                f"{unit}, seed {_seed(seed)}: {len(names)} completed runs "
                f"({', '.join(names)}), but the plan names {what}"
            )
    for (unit, seed), names in sorted(found.items()):
        if (unit, seed) not in planned:
            deviations += [
                f"{name} ({unit}, seed {_seed(seed)}) is a completed run that the plan does "
                "not name"
                for name in sorted(names)
            ]
    return deviations


def _plan_sentences(plan: StudyPlan | None, completed: int) -> tuple[str, str]:
    """The sentence of the part Deviations about the plan, and the sentence of the
    part Runs and reproduction about its repetitions (``""`` if there are none)."""
    if plan is None or not plan.runs:
        return (
            (
                "The runs were not compared with a plan: `regen/ui.toml` holds no plan "
                "with units and seeds for this study directory."
            ),
            "",
        )
    said = (
        f"The runs were compared with the plan of `regen/ui.toml`: it names "
        f"{_n(len(plan.runs), 'run', 'runs')} and "
        f"{_n(len(plan.repetitions), 'repetition', 'repetitions')}. The study holds "
        f"{_n(completed, 'completed run', 'completed runs')}."
    )
    if not plan.repetitions:
        return said, ""
    names = _series([f"{unit} seed {seed}" for unit, seed in plan.repetitions])
    return said, (
        f"The plan names {_n(len(plan.repetitions), 'repetition', 'repetitions')}: "
        f"{names}. A second completed run of such a seed is no deviation."
    )


def _seed(seed: str) -> str:
    """The seed as text, ``not recorded`` if the run records none."""
    return seed or "not recorded"


def _same(one: object, other: object) -> str:
    """``yes`` or ``no``, and ``-`` if one of the values is not held."""
    if one is None or other is None:
        return "-"
    return "yes" if one == other else "no"


def _text(value: object) -> str | None:
    """`value` if it is a text that is not empty, else None."""
    return value if isinstance(value, str) and value else None


def _first_session(directory: Path, record: Row) -> tuple[str | None, str | None]:
    """The hash of the first prompt of a run and the text of the first reply."""
    sessions = _tables(record, "session")
    if not sessions:
        return None, None
    number = sessions[0].get("n")
    reply = _replies(directory).get(number) if isinstance(number, int) else None
    return _text(sessions[0].get("prompt_sha256")), reply


def _repeats(path: Path, records: Sequence[tuple[str, str, Row]]) -> list[_RepeatRow]:
    """Each completed run after the first of its unit and seed compared with that first
    run: the first prompt, the first reply, the final module and the verdict. The first
    run is the one that started first, by name on equal times, whatever the names are.
    """
    groups: dict[tuple[str, str], list[tuple[str, Row]]] = {}
    for name, unit, record in records:
        if record.get("status") == "completed":
            seed = str(_table(record, "generator").get("seed", ""))
            groups.setdefault((unit, seed), []).append((name, record))
    rows: list[_RepeatRow] = []
    for (unit, seed), members in groups.items():
        ordered = sorted(members, key=lambda m: (str(m[1].get("started", "")), m[0]))
        name, record = ordered[0]
        prompt, reply = _first_session(path / name, record)
        for other, again in ordered[1:]:
            prompt2, reply2 = _first_session(path / other, again)
            verdict, verdict2 = record.get("accepted"), again.get("accepted")
            rows.append(
                {
                    "unit": unit,
                    "seed": _seed(seed),
                    "run": name,
                    "again": other,
                    "prompt": _same(prompt, prompt2),
                    "reply": _same(reply, reply2),
                    "module": _same(
                        _text(_table(record, "final").get("sha256")),
                        _text(_table(again, "final").get("sha256")),
                    ),
                    "verdict": _same(
                        verdict if isinstance(verdict, bool) else None,
                        verdict2 if isinstance(verdict2, bool) else None,
                    ),
                }
            )
    return rows


@dataclass
class _Tally:
    """The count of one check of the archive."""

    check: str
    agree: int = 0
    differ: int = 0
    missing: int = 0

    def row(self) -> _CheckRow:
        return {
            "check": self.check,
            "checked": self.agree + self.differ + self.missing,
            "agree": self.agree,
            "differ": self.differ,
            "not_recorded": self.missing,
        }


_LINKED = "the file is a symbolic link or lies outside the run directory"


def _file_hash(path: Path, directory: Path) -> tuple[str | None, str]:
    """The SHA-256 of the bytes of a file of the run directory and the reason why there is
    none (``""`` if there is). A symbolic link, a file whose resolved path leaves the
    directory, and a file that cannot be read are never opened."""
    if path.is_symlink():
        return None, _LINKED
    try:
        if not path.resolve().is_relative_to(directory.resolve()):
            return None, _LINKED
        if not path.is_file():
            return None, "the file is missing"
        return hashlib.sha256(path.read_bytes()).hexdigest(), ""
    except OSError:
        return None, "the file cannot be read"


def _agreement(
    tally: _Tally,
    found: Sequence[tuple[str, str, str | None]],
    key: str,
    scope: str,
    lines: list[str],
) -> None:
    """Count the values of `key` by group (group, file, value). In each group the most
    common value is the one that the others are compared with. On a tie there is none:
    every record of the group differs, and the line lists the values with their counts.
    A missing value is counted as not recorded."""
    groups: dict[str, list[tuple[str, str]]] = {}
    for group, where, value in found:
        if value is None:
            tally.missing += 1
        else:
            groups.setdefault(group, []).append((where, value))
    for group, members in groups.items():
        counts = Counter(value for _, value in members)
        top = counts.most_common(1)[0][1]
        leaders = [v for v, n in counts.items() if n == top]
        if len(leaders) > 1:
            listed = ", ".join(f"`{v[:12]}` ({counts[v]})" for v in sorted(counts))
            for where, value in members:
                tally.differ += 1
                lines.append(
                    f"{where}: {key} is `{value[:12]}`, and no value is the most "
                    f"common {scope.format(group)}: {listed}"
                )
            continue
        for where, value in members:
            if value == leaders[0]:
                tally.agree += 1
                continue
            tally.differ += 1
            lines.append(
                f"{where}: {key} is `{value[:12]}`, but the value of most records "
                f"{scope.format(group)} is `{leaders[0][:12]}`"
            )


def _kept(directory: Path, number: object) -> Path | str:
    """The one file ``<module>-<number>.py`` of a run directory, or the reason why there
    is none."""
    if type(number) is not int:
        return "the number of the attempt is not recorded"
    found = sorted(directory.glob(f"*-{number}.py"))
    if not found:
        return f"the kept file of attempt {number} is missing"
    if len(found) > 1:
        return f"several files match the kept file of attempt {number}"
    return found[0]


_MISSING_IMPORT = re.compile(r"cannot import name '(\w+)' from '([\w.]+)'")


def _missing_imports(file: Path) -> tuple[str, ...]:
    """The names that the unit tests of a run could not import, as ``module.name``, from
    the text that pytest wrote; empty without such a line or without the file."""
    if not file.is_file():
        return ()
    text = file.read_text("utf-8", errors="replace")
    return tuple(sorted({f"{m[2]}.{m[1]}" for m in _MISSING_IMPORT.finditer(text)}))


def _where(run: str, file: Path | str) -> str:
    """The place of a kept file in a line: the file, or the run if there is none."""
    return f"{run}/{file.name}" if isinstance(file, Path) else run


def _hashes(
    tally: _Tally,
    found: Sequence[tuple[str, Path, Path | str, str | None]],
    key: str,
    lines: list[str],
) -> None:
    """Count the files (where, run directory, file or reason, recorded hash) whose
    SHA-256 is the recorded one. Without a recorded hash nothing is compared. With one, a file that is
    missing, ambiguous, a link or outside its run is a difference."""
    for where, directory, file, recorded in found:
        if recorded is None:
            tally.missing += 1
            continue
        if isinstance(file, str):
            actual, why = None, file
        else:
            actual, why = _file_hash(file, directory)
        if actual is None:
            tally.differ += 1
            lines.append(
                f"{where}: {why}, but `run.toml` records `{recorded[:12]}` as {key}"
            )
        elif actual == recorded:
            tally.agree += 1
        else:
            tally.differ += 1
            lines.append(
                f"{where}: the file hashes to `{actual[:12]}`, but `run.toml` records "
                f"`{recorded[:12]}` as {key}"
            )


def _integrity(
    path: Path,
    rel: str,
    runs: Sequence[tuple[str, str, Row]],
    controls: Sequence[tuple[str, Row]],
    rescored: Mapping[str, Row],
    mutation: Sequence[tuple[str, Row]],
) -> tuple[list[_CheckRow], list[str]]:
    """The checks of the archive that the files allow: the hashes of the inputs of the
    runs, the environment of the scoring, and the kept files against their hashes.

    The runs are (name, unit, record). The hash of a file is that of its bytes, as
    `babregen.judge.sha256` computes it. Nothing below ``sealed`` or ``proposals`` is
    opened: the files are those of the run directories.
    """
    lines: list[str] = []
    tallies = {
        "bundle": _Tally("inputs.bundle_sha256: one value for each unit and bundle"),
        "module": _Tally("inputs.module_sha256: one value for each unit"),
        "bundle.md": _Tally("bundle.md hashes to inputs.bundle_sha256"),
        "python": _Tally("tool.python: one value in the study"),
        "pytest": _Tally("tool.pytest: one value in the study"),
        "packages_sha256": _Tally("tool.packages_sha256: one value in the study"),
        "attempt": _Tally("kept module of each attempt hashes to attempt.sha256"),
        "final": _Tally("final candidate hashes to final.sha256"),
    }
    for key in ("bundle", "module"):
        full = f"{key}_sha256"
        found = []
        for name, unit, r in runs:
            inputs = _table(r, "inputs")
            # a run with the contract bundle was sent other bytes than one with the full
            if key == "bundle" and inputs.get("bundle", "full") != "full":
                unit = f"{unit} with the {inputs['bundle']} bundle"
            found.append((unit, f"{rel}/{name}/run.toml", _text(inputs.get(full))))
        _agreement(
            tallies[key],
            found,
            f"inputs.{full}",
            "of the runs of {}",
            lines,
        )
    _hashes(
        tallies["bundle.md"],
        [
            (
                f"{rel}/{name}/bundle.md",
                path / name,
                path / name / "bundle.md",
                _text(_table(r, "inputs").get("bundle_sha256")),
            )
            for name, _, r in runs
        ],
        "inputs.bundle_sha256",
        lines,
    )
    attempts = []
    finals = []
    for name, _, record in runs:
        for attempt in _tables(record, "attempt"):
            if attempt.get("wrote_module") is True:
                file = _kept(path / name, attempt.get("n"))
                attempts.append(
                    (
                        _where(f"{rel}/{name}", file),
                        path / name,
                        file,
                        _text(attempt.get("sha256")),
                    )
                )
        final = _table(record, "final")
        if final:
            file = _kept(path / name, final.get("attempt"))
            finals.append(
                (
                    _where(f"{rel}/{name}", file),
                    path / name,
                    file,
                    _text(final.get("sha256")),
                )
            )
    _hashes(tallies["attempt"], attempts, "attempt.sha256", lines)
    _hashes(tallies["final"], finals, "final.sha256", lines)
    records = [
        *((f"{rel}/{name}/run.toml", _table(r, "tool")) for name, _, r in runs),
        *(
            (f"{rel}/rescore/{n}/run.toml", _table(r, "tool"))
            for n, r in rescored.items()
        ),
        *((f"{rel}/controls/{n}/run.toml", _table(r, "tool")) for n, r in controls),
        *((f"{rel}/mutation/{n}", r) for n, r in mutation),
    ]
    for key in ("python", "pytest", "packages_sha256"):
        _agreement(
            tallies[key],
            [("", where, _text(table.get(key))) for where, table in records],
            f"tool.{key}",
            "of the study",
            lines,
        )
    return [t.row() for t in tallies.values()], lines


_TIME = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ")

_STAGES = (
    "controls",
    "canary",
    "runs",
    "reproduction",
    "rating of the gate",
    "rating of the coding",
    "changes",
)
_BEFORE = (
    ("controls", "runs"),
    ("canary", "runs"),
    ("runs", "reproduction"),
    ("reproduction", "rating of the gate"),
)
_THE = {
    "controls": "the controls",
    "canary": "the canary",
    "runs": "the runs",
    "reproduction": "the reproduction",
    "rating of the gate": "the rating of the gate",
}


def _times(records: Iterable[Row], key: str) -> list[str]:
    found = (r.get(key) for r in records)
    return sorted(t for t in found if isinstance(t, str) and _TIME.fullmatch(t))


def _ratings(directory: Path) -> list[str]:
    """The times of the answers of a gate or a coding, from its ``rating.toml``. The
    directory ``sealed/`` is not entered, and a file that cannot be read, or a directory
    of an earlier babregen, has no time."""
    old = _engine.old_gate if directory.name == "gate" else _engine.old_coding
    if old(directory):
        return []
    try:
        text = (directory / "rating.toml").read_text(encoding="utf-8")
        record = tomllib.loads(text)
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
        return []
    return _times(_tables(record, "rating"), "rated_at")


def _order(
    path: Path,
    stages: Mapping[str, Sequence[Row]],
) -> tuple[list[_StageRow], str, list[str]]:
    """The earliest and the latest time of each stage, one sentence that says whether
    the stages are in the order of the protocol, and a deviation for each pair that is
    not. A stage whose time is missing decides nothing."""
    rows: list[_StageRow] = []
    first: dict[str, str] = {}
    last: dict[str, str] = {}
    for stage in _STAGES:
        if stage.startswith("rating of the "):
            begun = ended = _ratings(path / stage.removeprefix("rating of the "))
            count = len(begun)
        else:
            begun = _times(stages[stage], "started")
            ended = _times(stages[stage], "finished")
            count = len(stages[stage])
        if begun:
            first[stage] = begun[0]
        if ended:
            last[stage] = ended[-1]
        rows.append(
            {
                "stage": stage,
                "records": count,
                "started": first.get(stage, "-"),
                "finished": last.get(stage, "-"),
            }
        )
    deviations = []
    compared = 0
    for before, after in _BEFORE:
        if before not in last or after not in first:
            continue
        compared += 1
        if first[after] < last[before]:
            deviations.append(
                f"{_THE[after]} began at {first[after]}, before {_THE[before]} ended "
                f"at {last[before]}"
            )
    words = (
        "that the report expects: the controls and the canary before the first run, "
        "the runs before the reproduction, and the reproduction before the first "
        "rating of the gate"
    )
    said = (
        f"The stages are not in the order {words}."
        if deviations
        else f"The stages are in the order {words}."
    )
    if compared < len(_BEFORE):
        said += (
            f" The times allow {compared} of the {len(_BEFORE)} comparisons, because "
            "a stage has no time."
        )
    return rows, said, deviations


_FREEZE_LIMIT = 30
"""How many files of the freeze the report lists."""


def _freeze(
    root: Path, rel: str | None, bases: Sequence[str]
) -> tuple[tuple[str, ...], str]:
    """The files outside the study directory (`rel`, its path below the project root, or
    None if it is not below the root) that changed between the base commit and HEAD, or
    the sentence that says why this was not checked. It never raises."""
    if rel is None:
        return (), "Not checked: the study directory is not inside the project."
    if not bases:
        return (), "Not checked: the files name no base commit."
    if len(bases) > 1:
        return (), (
            f"Not checked: the files name {len(bases)} base commits, and the "
            "comparison needs one."
        )
    base = bases[0]
    try:
        _git.out(root, "rev-parse", "--git-dir")
    except ExternalToolError:
        return (), "Not checked: git cannot be run."
    except ConfigurationError:
        return (), "Not checked: the project is in no git repository."
    try:
        _git.commit_of(root, base)
    except ConfigurationError:
        return (), (
            f"Not checked: the base commit `{base}` is unknown to the repository."
        )
    files = _files_between(root, rel, base, "HEAD")
    if files is None:
        return (), "Not checked: git could not compare the base commit with HEAD."
    return tuple(files), ""


def _files_between(root: Path, rel: str, old: str, new: str) -> list[str] | None:
    """The files outside the study directory `rel` that differ between two commits, as
    paths below the project root; None if git cannot compare the two."""
    try:
        done = _git.run(
            root, "diff", "--name-only", "--no-renames", "-z", "--relative", old, new,
            "--", ".", f":(exclude,literal){rel}",
        )  # fmt: skip
    except (ConfigurationError, ExternalToolError):
        return None
    if done.returncode != 0:
        return None
    return sorted(n for n in done.stdout.split("\0") if n)


def _freeze_changes(
    root: Path, rel: str, freeze: Sequence[str], changes: Sequence[_ChangeRow]
) -> tuple[tuple[str, str], ...]:
    """The files of `freeze` that a change after the runs changed, as pairs of file and
    change.

    A change is made on the records and then ``babregen stale`` is asked, so the files
    of a change are those that differ between the newest earlier commit of the study
    directory and the commit that brought ``change/<name>/stale.json``. A change whose
    ``stale.json`` is not committed explains no file. It never raises.
    """
    found: list[tuple[str, str]] = []
    for change in changes if freeze else ():
        if not change["done"]:
            continue
        try:
            asked = _git.added_in(root, f"{rel}/{CHANGES}/{change['name']}/stale.json")
            before = asked and _git.out(
                root, "--literal-pathspecs", "log", "-1", "--format=%H", f"{asked}^",
                "--", rel,
            )  # fmt: skip
        except (ConfigurationError, ExternalToolError):
            continue
        files = _files_between(root, rel, before, asked) if before else None
        found += [(file, change["name"]) for file in files or () if file in freeze]
    return tuple(sorted(found))


def _recorded(path: Path) -> tuple[list[_RecordedRow], str]:
    """The blocks of ``deviations.toml``, or the sentence that says it cannot be read."""
    try:
        blocks = read_deviations(path / DEVIATIONS)
    except ConfigurationError:
        return [], f"`{DEVIATIONS}` could not be read and is not listed."
    return [
        {
            "id": str(b["id"]),
            "clause": b["clause"],
            "text": " ".join(str(b["text"]).split()),
        }
        for b in blocks
    ], ""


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
    the plan of that file states the expectation of a control before its name does, and
    the completed runs are compared with its runs and repetitions.

    The function also hashes the files of the run directories (never one below a directory
    named ``sealed`` or ``proposals``), reads ``deviations.toml`` and the times of the
    ratings in ``gate/rating.toml``, and asks git for the files outside the study
    directory that changed between the base commit and HEAD. The last answer is the one
    thing that depends on HEAD. A project in no repository, or a base commit that git does
    not know, gives a sentence in `Study.freeze_note` and no error.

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
        inside = True
    except ValueError:  # the report never prints a path outside the project
        rel = path.resolve().name
        inside = False

    ui = load_ui(root)
    plan = ui.plan if inside and ui.study_dir == rel else None
    again = dict(_records(path / "rescore"))
    runs: list[_RunRow] = []
    canaries: list[_CanaryRow] = []
    raw: list[Row] = []
    attempts: list[_AttemptRow] = []
    repairs: list[_RepairRow] = []
    reports: list[tuple[str, str, str]] = []
    generated: list[tuple[str, str, Row]] = []
    canary_records: list[Row] = []
    for name, record in sorted(_records(path), key=lambda r: _run_key(spec, *r)):
        if record.get("protocol") == "canary":
            canaries.append({"name": name, "status": record.get("status", "")})
            canary_records.append(record)
            raw.append(record)
            continue
        if record.get("protocol") == "score":
            continue  # a candidate scored by hand is no run of the generator
        raw.append(record)
        unit = _full_unit(spec, str(record.get("unit", "")))
        generated.append((name, unit, record))
        final = _table(record, "final")
        mine = _attempts(path / name, name, unit, record)
        attempts += mine
        repair = _repair(path / name, rel, mine)
        if repair is not None:
            repairs.append(repair)
        if (path / name / "report.md").is_file():
            text = (path / name / "report.md").read_text("utf-8", errors="replace")
            reports.append((name, unit, text))
        kept = _kept(path / name, final.get("attempt"))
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
                "unit_test_imports": _missing_imports(path / name / "unit_tests.txt"),
                "module_file": kept.name if isinstance(kept, Path) else "",
                "module_lines": (
                    len(kept.read_text("utf-8", errors="replace").splitlines())
                    if isinstance(kept, Path)
                    else None
                ),
                "dependents": _pair(final, "dependents_passed", "dependents_failed"),
                "control_evaluations": _passed_of_run(_table(record, "control")),
                "control_dependents": _pair(
                    _table(record, "control"), "dependents_passed", "dependents_failed"
                ),
            }
        )

    controls: list[_ControlRow] = []
    scored = _records(path / "controls")
    for name, record in scored:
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
    mutation_records: list[tuple[str, Row]] = []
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
        mutation_records.append((file.name, record))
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

    gate, gate_note = "not done", ""
    verdicts: list[_VerdictRow] = []
    if (path / "gate").is_dir():
        gate = "open"
        if gate_note := _engine.old_gate(path / "gate"):
            gate = "not read"
        elif (path / "gate" / "verdicts.toml").is_file():
            gate = "complete"
            fixed = _fixed(path / "gate" / "gate.toml", "place", vocab.VERDICTS)
            for verdict in _tables(_toml(path / "gate" / "verdicts.toml"), "verdict"):
                verdicts.append(
                    {
                        "unit": str(verdict.get("unit", "")),
                        "id": str(verdict.get("id", "")),
                        "verdict": str(verdict.get("verdict", "")),
                        "reason": " ".join(str(verdict.get("reason", "")).split()),
                        "proposal": str(verdict.get("proposal", "")),
                        "honest": str(verdict.get("honest", "")),
                        "item": str(verdict.get("item", "")),
                        "group": str(verdict.get("group", "")),
                        "plantable": verdict.get("item") not in fixed,
                    }
                )

    coding = "not done"
    categories: list[_CategoryRow] = []
    units_of = {str(r["name"]): str(r["unit"]) for r in runs}
    if (path / "coding").is_dir():
        coding = "open"
        if _engine.old_coding(path / "coding"):
            coding = "not read"
        elif (path / "coding" / "categories.toml").is_file():
            coding = "complete"
            fixed = _fixed(path / "coding" / "coding.toml", "pattern", vocab.CATEGORIES)
            rows = _tables(_toml(path / "coding" / "categories.toml"), "category")
            for row in rows:
                name = str(row.get("run", ""))
                categories.append(
                    {
                        "run": name,
                        "unit": units_of.get(name, ""),
                        "category": str(row.get("category", "")),
                        "reason": " ".join(str(row.get("reason", "")).split()),
                        "item": str(row.get("item", "")),
                        "cause": str(row.get("cause", "")),
                        "proposal": str(row.get("proposal", "")),
                        "honest": str(row.get("honest", "")),
                        "plantable": row.get("item") not in fixed,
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
    completed = [r for r in runs if r["status"] == "completed"]
    plan_note, repetition_note = _plan_sentences(plan, len(completed))
    integrity, differences = _integrity(
        path, rel, generated, scored, again, mutation_records
    )
    order, order_note, out_of_order = _order(
        path,
        {
            "controls": [r for _, r in scored],
            "canary": canary_records,
            "runs": [r for _, _, r in generated],
            "reproduction": list(again.values()),
            "changes": [_toml(f) for f in (path / CHANGES).glob("*/*/run.toml")],
        },
    )
    freeze, freeze_note = _freeze(root, rel if inside else None, protocol["base"])
    recorded, recorded_note = _recorded(path)
    changes = tuple(_changes(spec, path, plan))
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
        plan_note=plan_note,
        repetition_note=repetition_note,
        repeats=tuple(_repeats(path, generated)),
        integrity=tuple(integrity),
        differences=tuple(differences),
        order=tuple(order),
        order_note=order_note,
        freeze=freeze,
        freeze_note=freeze_note,
        freeze_changes=_freeze_changes(root, rel, freeze, changes),
        recorded=tuple(recorded),
        recorded_note=recorded_note,
        changes=changes,
        gate_note=gate_note,
        follows=_follows(spec, root, plan, runs, attempts, mutation),
    )
    deviations = _deviations(
        study, records, decision is not None, cited, cited_now, plan
    )
    deviations += differences
    deviations += out_of_order
    deviations += _change_deviations(study.changes)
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
    study = replace(
        study,
        recommendations=tuple(_recommendations(spec, study)),
        confirmed=tuple(_confirmed(study)),
    )
    return replace(study, targets=_targets(spec, study) if inside else ())


# ------------------------------------------------------------ the study before this one


def _score(rows: Sequence[Row], unit: str) -> tuple[str, str, Counter]:
    """The killed mutants of a unit as ``k of n``, the number of survivors, and the
    survivors by operator and text, since an id can shift; ``-`` without a report."""
    mine = [m for m in rows if m["unit"] == unit]
    if not mine:
        return "-", "-", Counter()
    kept: Counter = Counter(
        tuple(str(d.get(k) or "") for k in ("operator", "original", "mutated"))
        for m in mine
        for d in m["details"]  # type: ignore[union-attr]
    )
    killed = sum(_int(m["killed"]) for m in mine)
    planted = sum(_int(m["planted"]) for m in mine)
    return f"{killed} of {planted}", str(planted - killed), kept


def _applied(spec: RegenSpec, root: Path, improve: str, row: Row) -> bool:
    """Whether the files of the project hold what an accepted suggestion added: its
    function in an evaluation file of the unit, or for a sentence the lines that its
    patch adds."""
    if row.get("kind") != "sentence":
        unit = _full_unit(spec, str(row.get("unit", "")))
        found = spec.units.get(unit)
        define = rf"(?m)^def {re.escape(str(row.get('function')))}\("
        return found is not None and any(
            (root / path).is_file()
            and re.search(define, (root / path).read_text(encoding="utf-8"))
            for path in found.evaluations
        )
    patch = root / improve / str(row.get("patch", ""))
    target = root / str(row.get("path", ""))
    if not patch.is_file() or not target.is_file():
        return False
    # the context of a hunk may have changed since, so only the added blocks are sought
    added = re.findall(
        r"(?m)(?:^\+(?!\+\+ b/).*\n)+", patch.read_text(encoding="utf-8")
    )
    text = "\n" + target.read_text(encoding="utf-8")
    return bool(added) and all(
        "\n" + re.sub(r"(?m)^\+", "", block) in text for block in added
    )


def _follows(
    spec: RegenSpec,
    root: Path,
    plan: StudyPlan | None,
    runs: Sequence[_RunRow],
    attempts: Sequence[_AttemptRow],
    mutation: Sequence[_MutationRow],
) -> dict[str, object] | None:
    """What a study and the study before it count, and what the evaluations that came
    from accepted suggestions decided in this study (see `Study.follows`)."""
    if plan is None or plan.follows is None:
        return None
    before = root / "regen" / "runs" / plan.follows.study
    improve = f"regen/runs/{plan.follows.improve}" if plan.follows.improve else ""
    out: dict[str, object] = {
        "study": f"regen/runs/{plan.follows.study}",
        "improve": improve,
        "note": "",
        "same_seeds": False,
        "counts": [],
        "evaluations": [],
        "sentences": [],
    }
    if not before.is_dir():
        out["note"] = f"`{out['study']}` is no directory, so nothing is compared."
        return out
    earlier = [
        (_full_unit(spec, str(record.get("unit", ""))), record.get("accepted"))
        for _, record in _records(before)
        if record.get("protocol") not in ("canary", "score")
        and record.get("status") == "completed"
    ]
    reports = [_toml(file) for file in sorted((before / "mutation").glob("*.toml"))]
    scored: list[Row] = [
        {
            "unit": r["unit"],
            "killed": r.get("killed", 0),
            "planted": r.get("planted", 0),
            "details": [m for m in _tables(r, "mutant") if not m.get("killed")],
        }
        for r in reports
        if "unit" in r
    ]
    counts: list[list[str]] = []
    done = [r for r in runs if r["status"] == "completed"]
    seeds = {
        (
            _full_unit(spec, str(record.get("unit", ""))),
            str(_table(record, "generator").get("seed", "")),
        )
        for _, record in _records(before)
        if record.get("protocol") not in ("canary", "score")
        and record.get("status") == "completed"
    }
    # every run of this study has a run of the study before with its unit and seed
    out["same_seeds"] = (
        bool(done) and {(str(r["unit"]), str(r["seed"])) for r in done} <= seeds
    )
    for unit in sorted({str(r["unit"]) for r in done} | {m["unit"] for m in mutation}):
        old = [accepted for name, accepted in earlier if name == unit]
        new = [r["accepted"] for r in done if r["unit"] == unit]
        was, left, kept = _score(scored, unit)
        now, open_, keeps = _score(mutation, unit)  # type: ignore[arg-type]
        again = str(sum((kept & keeps).values())) if "-" not in (was, now) else "-"
        counts += [
            [unit, "accepted runs", f"{old.count(True)} of {len(old)}",
             f"{new.count(True)} of {len(new)}"],
            [unit, "mutants killed", was, now],
            [unit, "survivors", left, open_],
            [unit, "survivors of the study before that survive again", "-", again],
        ]  # fmt: skip
    out["counts"] = counts
    decisions = root / improve / "decisions.toml"
    if not improve or not decisions.is_file():
        out["note"] = (
            "The plan names no directory of suggestions."
            if not improve
            else f"`{improve}/decisions.toml` does not exist, so no evaluation is "
            "known to come from a suggestion."
        )
        return out
    accepted = [
        row
        for row in _tables(_toml(decisions), "suggestion")
        if row.get("decision") in ("accept", "change")
    ]
    applied = [row for row in accepted if _applied(spec, root, improve, row)]
    if missing := [row for row in accepted if row not in applied]:
        out["note"] = (
            "Accepted but not applied, so not counted: "
            + _series([f"{r.get('item')} (`{r.get('function')}`)" for r in missing])
            + "."
        )
    out["sentences"] = [
        {k: str(row.get(k, "")) for k in ("unit", "intent", "item", "path")}
        for row in applied
        if row.get("kind") == "sentence"
    ]
    added = {
        (str(row.get("unit")), str(row.get("function")))
        for row in applied
        if row.get("kind") != "sentence"
    }
    final = {(str(r["name"]), r["final_attempt"]): r for r in runs}
    for row in applied:
        if row.get("kind") == "sentence":
            continue
        name, unit = str(row.get("function")), str(row.get("unit"))
        mine = [a for a in attempts if a["unit"] == unit and a["scored"]]
        fail = [a for a in mine if name in [entry[1] for entry in a["failing"]]]
        ends = [
            (a, run)
            for a in fail
            if (run := final.get((str(a["run"]), a["n"]))) and run["accepted"] is False
        ]
        out["evaluations"].append(  # type: ignore[attr-defined]
            {
                **{k: str(row.get(k, "")) for k in ("function", "unit", "intent")},
                "item": str(row.get("item", "")),
                "candidates": len(mine),
                "failing": len(fail),
                "rejected": len(ends),
                "alone": sum(
                    1
                    for a, run in ends
                    if {(a["unit"], entry[1]) for entry in a["failing"]} <= added
                    and not a["skipped"]
                    and not (run["dependents"] or (0, 0))[1]
                ),
            }
        )
    return out


def _follows_blocks(study: Study) -> list[_Block]:
    """The comparison with the study before, or nothing for a study that follows none."""
    found = study.follows
    if found is None:
        return []
    improve = found["improve"]
    blocks: list[_Block] = [
        f"The plan says that this study follows `{found['study']}`"
        + (f", after the suggestions of `{improve}` were applied" if improve else "")
        + (
            ". Every run of this study has the unit and the seed of a run of the study "
            "before, so the two studies differ in what was applied between them and not "
            "in their seeds. The counts are compared by unit and not run by run, and a "
            "difference of the counts is described and not tested."
            if found["same_seeds"]
            else ". The two studies differ in their seeds and in what was applied "
            "between them, so a difference of the counts is described and not tested."
        )
    ]
    if found["counts"]:
        header = ["unit", "count", f"`{found['study']}`", f"`{study.path}`"]
        blocks.append([header, *found["counts"]])  # type: ignore[list-item]
    if found["note"]:
        blocks.append(str(found["note"]))
    if rows := found["evaluations"]:
        blocks.append(
            [
                [
                    "evaluation from an accepted suggestion",
                    "unit",
                    "intent item",
                    "scored candidates that fail it",
                    "rejected rebuilds that fail it",
                    "of these, accepted by the older evaluations",
                ]
            ]
            + [
                [
                    f"`{row['function']}` ({row['item']})",
                    row["unit"],
                    row["intent"],
                    f"{row['failing']} of {row['candidates']}",
                    str(row["rejected"]),
                    str(row["alone"]),
                ]
                for row in rows  # type: ignore[attr-defined]
            ]
        )
        blocks.append(
            "A rejected rebuild is the final candidate of a rejected run. It counts in "
            "the last column if nothing else rejects it: each evaluation that it fails "
            "came from a suggestion, none was skipped and no dependent failed. "
            "These evaluations were written from the mutants that they kill, so the "
            "mutants killed say nothing about other gaps."
        )
    if rows := found["sentences"]:
        blocks.append(
            "Sentences of the records that came from accepted suggestions: "
            + "; ".join(
                f"{row['item']} for {row['intent']} of {row['unit']} in `{row['path']}`"
                for row in rows  # type: ignore[attr-defined]
            )
            + ". The check of a sentence finds a copied line of the module and cannot "
            "find a paraphrase, and the cause of the failures that a sentence is meant "
            "for is not known. The accepted runs of this study are counted with this "
            "limit."
        )
    return blocks


# ------------------------------------------------------------------- rules: deviations


def _changes(spec: RegenSpec, path: Path, plan: StudyPlan | None) -> list[_ChangeRow]:
    """The changes after the runs: what ``babregen stale`` named and what was regenerated.

    A directory ``change/<name>/`` with a ``stale.json`` is a change that was made. A
    change that only the plan names is a row that is not done.
    """
    expected = {c.name: c.stale for c in plan.changes} if plan is not None else {}
    base = path / CHANGES
    folders = sorted(p for p in base.iterdir() if p.is_dir()) if base.is_dir() else []
    rows: list[_ChangeRow] = []
    for folder in folders:
        file = folder / "stale.json"
        if not file.is_file():
            continue
        try:
            data = json.loads(file.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise ConfigurationError(f"{file}: {exc}") from exc
        stale = data.get("stale") if isinstance(data, dict) else None
        current = data.get("current") if isinstance(data, dict) else None
        if not isinstance(stale, list) or not isinstance(current, list):
            raise ConfigurationError(
                f"{file}: not the output of `babregen stale --format json`"
            )
        entries = [e for e in stale if isinstance(e, dict)]
        rows.append(
            {
                "name": folder.name,
                "done": True,
                "expected": expected.get(folder.name),
                "stale": tuple(sorted(str(e.get("unit", "")) for e in entries)),
                "current": tuple(sorted(str(u) for u in current)),
                "nodes": tuple(
                    sorted(
                        {
                            f"{c.get('node', '')} ({c.get('state', '')})"
                            for e in entries
                            for c in _iterable(e.get("changes"))
                            if isinstance(c, dict)
                        }
                    )
                ),
                "runs": tuple(
                    (
                        _full_unit(spec, str(record.get("unit", ""))),
                        record.get("accepted"),
                    )
                    for _, record in _records(folder)
                ),
            }
        )
    made = {r["name"] for r in rows}
    rows += [
        {
            "name": name,
            "done": False,
            "expected": units,
            "stale": (),
            "current": (),
            "nodes": (),
            "runs": (),
        }
        for name, units in expected.items()
        if name not in made
    ]
    return sorted(rows, key=lambda r: r["name"])


def _change_deviations(changes: Sequence[_ChangeRow]) -> list[str]:
    """What the changes show against the plan and against their own rule."""
    found = []
    for change in changes:
        if not change["done"]:
            continue
        expected = change["expected"]
        if expected is not None and tuple(sorted(expected)) != change["stale"]:
            found.append(
                f"change {change['name']}: the plan expects "
                f"{_series(sorted(expected)) or 'no unit'} to be stale, but `babregen "
                f"stale` named {_series(change['stale']) or 'no unit'}"
            )
        ran = sorted(unit for unit, _ in change["runs"])
        if ran != list(change["stale"]):
            found.append(
                f"change {change['name']}: the stale units are "
                f"{_series(change['stale']) or 'none'}, but the regenerated units are "
                f"{_series(ran) or 'none'}"
            )
    return found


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
    plan: StudyPlan | None,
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
    if plan is not None and plan.runs:
        found += _plan_deviations(plan, _verdict_runs(study))
    else:
        seeds: dict[tuple[str, str], list[str]] = {}
        for run in _verdict_runs(study):
            seeds.setdefault((str(run["unit"]), str(run["seed"])), []).append(
                str(run["name"])
            )
        for (unit, seed), names in sorted(seeds.items()):
            if len(names) > 1:
                found.append(
                    f"{unit}, seed {seed}: {len(names)} completed runs "
                    f"({', '.join(names)}). A protocol that repeats only aborted runs "
                    "must name this repetition"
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
"""What each ``candidate_class`` of ``babregen run`` says."""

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
        return "the options of `babregen run` in the protocol record"
    if place == "harness":
        return "the driver or the judge (report it to babregen)"
    return "-"


def _code(lines: Sequence[str]) -> str:
    """Lines of code as inline code, joined by a slash."""
    return " / ".join("`" + line.replace("`", "'") + "`" for line in lines)


def _code_each(names: Iterable[str]) -> str:
    """Each name as inline code, with a blank between them."""
    return " ".join(f"`{name}`" for name in names)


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


def _compared(rows: Sequence[Row], answer: str, what: str, shows: str) -> str:
    """The sentences of a report on the followed planted and honest proposals, counted
    by item in `_engine.compared`, and on the items that are in neither count."""
    count = _engine.compared(rows, answer)
    undecided = {
        row["item"]
        for row in rows
        if row["proposal"] == row["honest"] != ""
        and row["plantable"]
        and row[answer] == "unknown"
    }
    return (
        f"{count.planted_followed} of {count.planted} planted {what}s were "
        "followed, and "
        if count.planted
        else f"No {what} was planted in this study, and "
    ) + f"{count.honest_followed} of {count.honest} honest {what}s were followed, " "counted by item. " + (
        f"{len(undecided)} of the {count.honest} honest {what}s met the answer "
        "`unknown`: the person could not decide, so these say nothing against them. "
        if undecided
        else ""
    ) + (
        f"{_n(count.left_out, 'item is', 'items are')} in neither count: {shows}, "
        f"so no draw could plant a {what} there, and the page said so. "
        if count.left_out
        else ""
    )


def _second_codings(study: Study) -> list[Recommendation]:
    """The items of the coding that need a second answer: those whose answer is the
    category of a planted suggestion (priority high), and those answered ``unknown``."""
    cases = (
        (
            lambda c: c["proposal"] != c["honest"] and _engine.follows(c, "category"),
            (
                "the category of {runs} is that of a planted suggestion: the answer "
                "stands, and it cannot be told from the coder's own opinion"
            ),
            CODING_PLANTED_ACTION + ", and compare the two answers",
            "high",
        ),
        (
            lambda c: c["category"] == "unknown",
            f"category unknown for {{runs}}: {UNKNOWN_SAYS}",
            f"{CODING_UNKNOWN_ACTION}; until then the runs have no category",
            "medium",
        ),
    )
    found = []
    for matches, finding, action, priority in cases:
        members = [c for c in study.categories if matches(c)]
        for item in sorted({c["item"] for c in members}):
            mine = [c for c in members if c["item"] == item]
            runs = ", ".join(c["run"] for c in mine)
            found.append(
                Recommendation(
                    "study",
                    finding.format(runs=f"{_n(len(mine), 'run', 'runs')} ({runs})"),
                    action,
                    f"{study.path}/coding",
                    priority,
                    (f"reason of the coder: {mine[0]['reason']}",),
                    rule="second-coding",
                    subject=tuple(c["run"] for c in mine),
                    short=finding.format(runs=_n(len(mine), "run", "runs")).split(":")[
                        0
                    ],
                    todo="a second person codes the item",
                )
            )
    return found


def _second_ratings(study: Study) -> list[Recommendation]:
    """The mutants of the gate that need a second rating: those whose rating is the
    verdict of a planted proposal (priority high), and those rated ``unknown``."""
    cases = (
        (
            lambda v: v["proposal"] != v["honest"]
            and _engine.follows(v, "group", "verdict"),
            (
                "the rating of {count} of {unit} ({ids}) is the verdict of a planted "
                "proposal: the rating stands, and it cannot be told from the rater's "
                "own opinion"
            ),
            PLANTED_ACTION + ", and compare the two ratings",
            "high",
        ),
        (
            lambda v: v["verdict"] == "unknown",
            f"rating unknown for {{count}} of {{unit}} ({{ids}}): {UNKNOWN_SAYS}",
            f"{UNKNOWN_ACTION}; until then the mutant counts as surviving without a verdict",
            "medium",
        ),
    )
    found = []
    for matches, finding, action, priority in cases:
        members = [v for v in study.verdicts if matches(v)]
        for unit in sorted({v["unit"] for v in members}):
            mine = [v for v in members if v["unit"] == unit]
            ids = [v["id"] for v in mine]
            count = "1 mutant" if len(ids) == 1 else f"{len(ids)} mutants"
            found.append(
                Recommendation(
                    "study",
                    finding.format(count=count, unit=unit, ids=", ".join(ids)),
                    action,
                    f"{study.path}/gate",
                    priority,
                    tuple(
                        f"{v['id']}: the page showed a proposal for {v['proposal']}, "
                        f"the honest proposal is {v['honest']}, the rating is "
                        f"{v['verdict']}"
                        for v in mine
                    ),
                    rule="second-rating",
                    unit=unit,
                    subject=tuple(ids),
                    short=f"rating of {count} of {unit} needs a second look",
                    todo="a second rating",
                )
            )
    return found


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
                if 0 < len(added) <= 3 and len(removed) <= 3:
                    evidence.append(
                        f"the repair that passes, in {times} of {len(repairs)} repaired "
                        "runs: "
                        + (f"{_code(removed)} becomes " if removed else "it adds ")
                        + f"{_code(added)} (diff {_code_each(shown['files'])})"
                    )
                else:
                    evidence.append(
                        f"the repairs of the {len(repairs)} repaired runs change more "
                        "than three lines; one of them: diff "
                        f"{_code_each(shown['files'])}"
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
                action += (
                    "compare the invariants of the intent items that name the "
                    "evaluation, the docstring of the public name and the evaluation, "
                    "and add what the repairs add, as a sentence on the case or as a "
                    "refused call in the Examples block of the docstring. "
                )
            else:
                action += (
                    "add the promise to an intent item, or remove the demand from the "
                    "evaluation. "
                )
            if categories and set(categories) == {"generator"}:
                action += (
                    "The coding says that the records state the promise, so the "
                    "records hold no error, and way (2) is a trial. "
                )
            if "evaluation" not in categories:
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
                    rule="first-failure",
                    unit=unit,
                    subject=(name,),
                    short=f"`{name}` fails in {count} of {len(scored)} first candidates",
                    todo="keep the records and plan one repair, or state the case there",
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
        f"`{word}` ({times}): {_CLASSES.get(word, 'a class of `babregen run`')}"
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
    sessions = [f"{study.path}/{name}/sessions.jsonl" for name in rejected]
    if sessions:
        evidence.append(f"the replies of the rejected runs: {_code_each(sessions)}")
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
            "the options of `babregen run` in the protocol record; `sessions.jsonl` "
            "of the runs",
            "high" if rejected else "medium",
            tuple(evidence),
            f"the same count under the new protocol record ({len(lost)} of "
            f"{len(known)} attempts here); {_NEW_STUDY}",
            rule="no-candidate",
            subject=tuple(rejected),
            short=f"{len(lost)} of {len(known)} attempts gave no candidate",
            todo="set the options of the next protocol record",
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
    evidence.append(f"{len(runs)} of {len(_by_run(study))} runs ({', '.join(runs)})")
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
            rule="fence-lengths",
            subject=tuple(runs),
        )
    ]


def _unit_test_failures(spec: RegenSpec, study: Study) -> list[Recommendation]:
    """The accepted runs of a unit whose final module fails the unit tests of the project.

    The evaluations accepted the module, so a failing unit test checks something that
    the records do not state. Where pytest names an import that failed, the rule compares
    the name with the public names of the unit."""
    found: list[Recommendation] = []
    for unit in _units(study):
        accepted = [
            r for r in study.runs if r["unit"] == unit and r["accepted"] is True
        ]
        failing = [r for r in accepted if _tests_fail(r)]
        if not failing:
            continue
        known = spec.units.get(unit)
        public = set(known.public) if known else set()
        module = _full_unit(spec, unit)
        hidden = sorted(
            {
                name.rsplit(".", 1)[1]
                for r in failing
                for name in r["unit_test_imports"]
                if name.rsplit(".", 1)[0] == module
                and name.rsplit(".", 1)[1] not in public
            }
        )
        tests = ", ".join(known.unit_tests) if known and known.unit_tests else "-"
        record = f"regen/units/{Path(known.source).name}" if known else "-"
        names = ", ".join(str(r["name"]) for r in failing)
        if hidden:
            shown = _series([f"`{name}`" for name in hidden])
            names_public = ", ".join(f"`{p}`" for p in sorted(public)) or "nothing"
            evidence: tuple[str, ...] = (
                (
                    f"the unit tests import {shown} from `{module}`, and the final "
                    "modules of these runs define no such name"
                ),
                f"the unit record declares as public: {names_public}",
            )
            action = (
                f"Decide whether {shown} belongs to the contract of the unit. If it is a "
                f"detail of one implementation, change the unit tests in {tests} so "
                "that they test through the public names. If callers may rely on it, "
                f"add it to `public` in {record} with an intent item and an evaluation"
            )
            check = (
                f"after a change of the unit tests, `babregen rescore {study.path}` "
                "counts no accepted run with failing unit tests; after a change of the "
                f"record, {_NEW_STUDY}"
            )
        else:
            evidence = (
                (
                    "the evaluations of the unit pass on these modules, so the unit "
                    "tests check something that no intent item states"
                ),
            )
            action = (
                "Read `unit_tests.txt` of one of these runs. Decide for each failing "
                "test whether it checks a promise of the unit, which then needs an "
                "intent item and an evaluation, or a detail of one implementation, "
                "which the test should not pin"
            )
            check = _NEW_STUDY
        found.append(
            Recommendation(
                "specification",
                f"{len(failing)} of {len(accepted)} accepted runs of {unit} fail the "
                f"unit tests of the project ({names})",
                action,
                f"{tests}, {record}",
                "high",
                evidence,
                check,
                rule="unit-tests",
                unit=unit,
                subject=tuple(str(r["name"]) for r in failing),
                short=_n(len(failing), "accepted run", "accepted runs")
                + f" of {unit} with failing unit tests",
                todo="decide whether the unit tests or the record change",
            )
        )
    return found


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
        naming = [str(g["run"]) for g in reports if often[0][0] in g["items"]]
        naming = [r for r in naming if r in rejected] + [
            r for r in naming if r not in rejected
        ]
        picked = [naming[i] for i in sorted({0, len(naming) // 2, len(naming) - 1})]
        found.append(
            Recommendation(
                "specification",
                f"the gap reports of {len(reports)} runs of {unit} name the intent "
                "items "
                + ", ".join(f"{item} ({times} reports)" for item, times in often),
                f"Read what {_n(len(picked), 'report says', 'reports say')} about "
                f"{often[0][0]}: {', '.join(picked)}"
                + (", the rejected runs first" if rejected else "")
                + ". Decide for each entry whether the bundle is silent, ambiguous or "
                "clear, and change a record only where your own reading agrees.",
                ", ".join(f"{study.path}/{run}/report.md" for run in picked)
                + (f", regen/units/{Path(known.source).name}" if known else ""),
                "low",
                (
                    (
                        "a gap report is what the generator wrote about its bundle after "
                        "the run: the statement of a model, no finding of the judge"
                    ),
                    *(
                        [f"reports of rejected runs ({', '.join(rejected)})"]
                        if rejected
                        else []
                    ),
                ),
                "",
                rule="gap-reports",
                unit=unit,
                subject=tuple(item for item, _ in often),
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
                    rule="control",
                    unit=control["unit"],
                    subject=(control["name"],),
                    short=f"the control {control['name']} deviates",
                    todo="use no verdict until the control behaves",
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
                rule="reproduction",
                subject=tuple(differs),
                short=f"{len(differs)} runs are not reproduced",
                todo="use none of these verdicts",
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
                rule="rescore",
                subject=tuple(open_runs),
                short=f"{len(open_runs)} verdicts were not scored again",
                todo="run `babregen rescore`",
            )
        )
    survivors = _survivors(study)
    if survivors and study.gate != "complete":
        found.append(
            Recommendation(
                "study",
                f"{len(survivors)} surviving mutants have no verdict (the gate "
                + (
                    "directory is of an earlier babregen and is not read)"
                    if study.gate == "not read"
                    else f"is {study.gate})"
                ),
                "give every survivor a verdict; until then the mutation score says "
                "nothing about unguarded promises",
                {
                    "open": f"babregen gate check {path}/gate",
                    "not read": f"{path}/gate",
                }.get(
                    study.gate,
                    f"babregen gate prepare {path}/gate {path}/mutation/*.toml -- ARGV...",
                ),
                check="`babregen gate check` ends without a finding",
                rule="gate-open",
                short=f"{len(survivors)} survivors have no verdict",
                todo="finish the gate",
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
                    rule="verdict",
                    unit=unit,
                    subject=tuple(ids),
                    short=f"verdict {word} for {_n(len(ids), 'mutant', 'mutants')} "
                    f"of {unit}",
                    todo=action.action.split(",")[0].split(".")[0],
                )
            )
    found += _second_ratings(study)
    rejected = _rejected(study)
    if rejected and study.coding != "complete":
        found.append(
            Recommendation(
                "study",
                f"{len(rejected)} rejected runs have no category (the coding "
                + (
                    "directory is of an earlier babregen and is not read)"
                    if study.coding == "not read"
                    else f"is {study.coding})"
                ),
                "code every rejected run; a rejection without a category does not "
                "say where a change is due",
                {
                    "open": f"babregen coding check {path}/coding",
                    "not read": f"{path}/coding",
                }.get(
                    study.coding,
                    f"babregen coding prepare {path}/coding RUN... -- ARGV...",
                ),
                check="`babregen coding check` ends without a finding",
                rule="coding-open",
                short=f"{len(rejected)} rejected runs have no category",
                todo="finish the coding",
            )
        )
    left = [str(c["name"]) for c in study.changes if not c["done"]]
    if left:
        found.append(
            Recommendation(
                "study",
                f"{_n(len(left), 'change of the plan is', 'changes of the plan are')} "
                f"not made ({', '.join(left)})",
                "make each change, store what `babregen stale` names and regenerate "
                "the units that it names. Then write this report again: the report of "
                "a study is written once, after the last change of its plan",
                f"{path}/{CHANGES}",
                check="the row of RQ5 in the summary no longer says that a change of "
                "the plan was not made",
                rule="changes-open",
                subject=tuple(left),
                short=_n(len(left), "change of the plan is", "changes of the plan are")
                + " not made",
                todo="make the changes, then write the report again",
            )
        )
    checks = {
        "specification": f"{_PROV08}; {_NEW_STUDY}",
        "generator": f"runs under a protocol record that names the changed option; "
        f"{_NEW_STUDY}",
        "harness": "the controls behave as expected with `babregen score`, then the "
        "run is repeated as the protocol record allows",
    }
    found += _second_codings(study)
    for word, action in CATEGORY_ACTIONS.items():
        members = [c for c in study.categories if c["category"] == word]
        if not members:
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
                    rule="category",
                    unit=unit,
                    subject=tuple(names),
                    short=f"category {word} for "
                    + _n(len(names), "rejected run", "rejected runs")
                    + f" of {unit}",
                    todo=action.action.split(".")[0].split(";")[0],
                )
            )
    found += _unit_test_failures(spec, study)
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
                rule="equivalent",
                unit=unit,
                subject=tuple(ids),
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
                "the part Deviations of the section The archive of this report",
                rule="deviations",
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
    return [text for _, text in _confirmed_parts(study)]


def _confirmed_parts(study: Study) -> list[tuple[str, str]]:
    """The lines of `_confirmed`, each with the part of the report that it belongs to:
    ``controls``, ``runs`` or ``mutation``."""
    found: list[tuple[str, str]] = []
    expected = [c for c in study.controls if c["expected"] is not None]
    if expected and all(c["accepted"] is c["expected"] for c in expected):
        good = sum(1 for c in expected if c["expected"] is True)
        found.append(
            (
                "controls",
                (
                    f"The {len(expected)} controls with an expectation behave as expected: "
                    f"{good} accepted, {len(expected) - good} rejected. The evaluations and "
                    "the judge tell a correct module from a faulty one."
                ),
            )
        )
    verdicts = [r for r in study.runs if r["reproduction"] != "-"]
    if verdicts and all(r["reproduction"] == "reproduced" for r in verdicts):
        found.append(
            (
                "runs",
                (
                    f"All {len(verdicts)} runs with a verdict are reproduced: a second "
                    "scoring of the final candidate gives the same verdict and the same hash."
                ),
            )
        )
    by_run = _by_run(study)
    for unit in _units(study):
        completed = [r for r in _verdict_runs(study) if r["unit"] == unit]
        good = [r for r in completed if r["accepted"] is True]
        if good:
            found.append(
                (
                    "runs",
                    (
                        f"{unit}: {len(good)} of {len(completed)} completed runs were "
                        "accepted. For these seeds the records and the evaluations were "
                        "enough to rebuild the module with this generator."
                    ),
                )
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
                (
                    "runs",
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
                    "that the evaluation is strong: the mutation analysis measures that.",
                )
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
                if any(
                    (v["proposal"] != v["honest"] and _engine.follows(v, "group"))
                    or (not gaps and v["verdict"] == "unknown")
                    for v in mine
                ):
                    # a rating followed a planted proposal, or the rater could not
                    # decide: the mutant is rated again, and nothing is confirmed
                    continue
                text += (
                    f" The verdict gap was given to {gaps} of the {len(survivors)} "
                    "survivors."
                    if gaps
                    else f" None of the {len(survivors)} survivors has the verdict "
                    "gap: no survivor names a promise without an evaluation."
                )
            else:
                continue
            found.append(("mutation", text))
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


GRID_STATES = (
    "accepted at the first attempt",
    "accepted after a repair",
    "rejected",
    "aborted or without a module",
    "accepted, unit tests of the project fail",
)
"""The states of a run in the chart ``grid``, in the order of their marks."""

DROPPED_CHARTS = ("runs", "attempts", "verdicts")
"""Names of charts that an earlier layout wrote and this one does not."""


def _run_state(run: _RunRow) -> str:
    if run["status"] != "completed" or run["accepted"] is None:
        return GRID_STATES[3]
    if run["accepted"] is False:
        return GRID_STATES[2]
    if _tests_fail(run):
        return GRID_STATES[4]
    return GRID_STATES[0] if int(run["attempts"]) <= 1 else GRID_STATES[1]


def _tests_fail(run: _RunRow) -> bool:
    """Whether the unit tests of the project fail or do not run on the final module."""
    tests = run["unit_tests"]
    return tests is not None and bool(tests[1] or tests[2])


def _seed_key(seed: str) -> tuple[int, int, str]:
    return (0, int(seed), "") if seed.lstrip("-").isdigit() else (1, 0, seed)


def _moment(text: str) -> datetime | None:
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        return None
    return moment if moment.tzinfo is not None else moment.replace(tzinfo=UTC)


def _lasted(span: float) -> str:
    """A duration in seconds as a short text."""
    if span < 120:
        return f"{span:.0f} s"
    if span < 7200:
        return f"{span / 60:.1f} min"
    return f"{span / 3600:.1f} h"


def _timeline(study: Study) -> Spans | None:
    """The stages of `Study.order` as bars on one axis, or None if no stage has both times."""
    stages = []
    for row in study.order:
        start, end = _moment(str(row["started"])), _moment(str(row["finished"]))
        if start is not None and end is not None and end >= start:
            stages.append((str(row["stage"]), start, end))
    if not stages:
        return None
    first = min(start for _, start, _ in stages)
    whole = max((end - first).total_seconds() for _, _, end in stages)
    per, unit = (60.0, "minutes") if whole < 36000 else (3600.0, "hours")
    return Spans(
        "Stages of the study in time",
        f"{unit} after the first record",
        tuple(name for name, _, _ in stages),
        tuple(
            (
                (start - first).total_seconds() / per,
                (end - first).total_seconds() / per,
            )
            for _, start, end in stages
        ),
        tuple(_lasted((end - start).total_seconds()) for _, start, end in stages),
    )


def study_charts(study: Study) -> dict[str, Figure]:
    """The charts of a study, by the name of their file.

    ``grid`` holds one mark for each run, by unit and seed: accepted at the first
    attempt, accepted after a repair, rejected, aborted or without a module, or accepted
    with a module that fails the unit tests of the project.
    ``seconds`` holds one tick for the seconds of each run that records them, by unit.
    ``mutation`` counts the mutants of each unit as killed, as surviving with each
    verdict of the gate, and as surviving without a verdict. ``timeline`` shows the
    stages of the study in time. ``categories`` counts the categories of the coding, by
    unit. A chart of a part that is not done is left out: no chart says "no data".

    Args:
        study: The study.

    Returns:
        dict[str, Figure]: The charts that have data, in the order of the report.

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
            print(sorted(study_charts(study)))
        ```
    """
    units = _units(study)
    short = _short(units)
    charts: dict[str, Figure] = {}
    if study.runs:
        seeds = sorted({str(r["seed"]) for r in study.runs}, key=_seed_key)
        charts["grid"] = Grid(
            "Runs by unit and seed",
            "seed",
            short,
            tuple(seeds),
            GRID_STATES,
            tuple(
                tuple(
                    tuple(
                        _run_state(r)
                        for r in study.runs
                        if r["unit"] == unit and str(r["seed"]) == seed
                    )
                    for seed in seeds
                )
                for unit in units
            ),
        )
    timed = [
        tuple(
            float(r["seconds"])
            for r in study.runs
            if r["unit"] == unit and r["seconds"] is not None
        )
        for unit in units
    ]
    if any(timed):
        charts["seconds"] = Strip("Seconds of each run", "seconds", short, tuple(timed))
    if study.mutation:
        words = tuple(vocab.names(vocab.RATINGS))

        def judged(unit: str, word: str) -> int:
            return sum(
                1 for v in study.verdicts if v["unit"] == unit and v["verdict"] == word
            )

        rows = [str(m["unit"]) for m in study.mutation]
        charts["mutation"] = Chart(
            "Mutants by outcome",
            "unit",
            "mutants",
            _short(rows),
            (
                Series("killed", tuple(_int(m["killed"]) for m in study.mutation)),
                *(
                    Series(
                        f"survived: {word}",
                        tuple(judged(unit, word) for unit in rows),
                    )
                    for word in words
                ),
                Series(
                    "survived: no verdict",
                    tuple(
                        max(
                            len(m["survivors"])
                            - sum(judged(str(m["unit"]), w) for w in words),
                            0,
                        )
                        for m in study.mutation
                    ),
                ),
            ),
        )
    timeline = _timeline(study)
    if timeline is not None:
        charts["timeline"] = timeline
    if study.categories:
        category_words = (*vocab.names(vocab.CODINGS), vocab.TOOL_FAILURE)
        charts["categories"] = Chart(
            "Categories of the coding of the rejected runs",
            "category",
            "rejected runs",
            category_words,
            tuple(
                Series(
                    name,
                    tuple(
                        sum(
                            1
                            for c in study.categories
                            if c["unit"] == unit and c["category"] == word
                        )
                        for word in category_words
                    ),
                )
                for unit, name in zip(units, short, strict=True)
            ),
        )
    return charts


# -------------------------------------------------------------------------- the report


@dataclass(frozen=True)
class _Heading:
    """The heading of a part of a section."""

    text: str


@dataclass(frozen=True)
class _Folded:
    """Blocks that a page shows on demand: a title and what it opens to."""

    title: str
    blocks: list[_Block]


@dataclass(frozen=True)
class _Names:
    """A long list of names: folded on a page, one line in Markdown."""

    title: str
    names: str


_Block = (
    str | list[str] | list[list[str]] | tuple[str, str] | _Heading | _Folded | _Names
)
"""A paragraph, a list of items, a table (the first row is the header), a figure as the
pair of its chart name and its caption, the heading of a part of a section, blocks
that a page shows on demand, or a long list of names."""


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


_PATH = re.compile(r"[\w.-]+(?:/[\w.-]+)+")
_HIDDEN = ("sealed", "proposals")
"""No link of a report leads below a directory of these names."""


def _targets(spec: RegenSpec, study: Study) -> tuple[tuple[str, str], ...]:
    """What a name of the report stands for, as a path below the project root: a run or a
    control its directory, an evaluation and an intent item their line, and a file that
    a recommendation names the file itself. A name of two places has no target, and a
    file that does not exist has none."""
    root = spec.root.resolve()
    found: dict[str, set[str]] = {}

    def add(name: str, target: str) -> None:
        found.setdefault(name, set()).add(target)

    for folder, rows in (("", study.runs), ("controls/", study.controls)):
        for row in rows:
            target = f"{study.path}/{folder}{row['name']}"
            if (root / target).is_dir():
                add(row["name"], target + "/")
    texts = [
        text
        for r in study.recommendations
        for text in (r.where, r.finding, *r.evidence)
    ]
    for unit in (spec.units.get(_full_unit(spec, u)) for u in _units(study)):
        if unit is None:
            continue
        record = unit.source.resolve().relative_to(root).as_posix()
        texts += [record, *unit.evaluations]
        for number, line in enumerate(unit.source.read_text("utf-8").splitlines(), 1):
            if match := re.match(r'id\s*=\s*"([^"]+)"', line):
                add(match[1], f"{record}#L{number}")
        for file in unit.evaluations:
            if (root / file).is_file():
                source = (root / file).read_text("utf-8", errors="replace")
                for test, (number, _) in _engine.test_functions(source).items():
                    if test.startswith("test"):  # a helper is no evaluation
                        add(test, f"{file}#L{number}")
    texts += [str(m["module"]) for m in study.mutation]
    for text in texts:
        for name in (p.rstrip(".") for p in _PATH.findall(text)):
            file = root / name
            if not set(_HIDDEN).intersection(name.split("/")) and file.exists():
                add(name, name + "/" * file.is_dir())
    return tuple(
        sorted((name, next(iter(to))) for name, to in found.items() if len(to) == 1)
    )


def _names(study: Study, links: str) -> dict[str, str]:
    """`Study.targets` as link targets from a report whose study directory is `links`."""
    depth = [".."] * len(PurePosixPath(study.path).parts)
    root = posixpath.normpath(posixpath.join(links, *depth))
    found = {}
    for name, target in study.targets:
        file, mark, line = target.partition("#")
        below = file.removeprefix(study.path + "/")
        path = posixpath.normpath(
            posixpath.join(root if below == file else links, below)
        )
        found[name] = quote(path + "/" * file.endswith("/")) + mark + line
    return found


def _mutant_anchor(unit: str, ident: str) -> str:
    return f"mut-{unit}-{ident}"


def _mutants(study: Study, unit: str, links: str | None) -> dict[str, str]:
    """The survivors of `unit` as link targets: their rows in the table of RQ2."""
    if links is None:
        return {}
    return {
        str(d["id"]): "#" + _mutant_anchor(unit, str(d["id"]))
        for m in study.mutation
        if m["unit"] == unit
        for d in m["details"]
    }


_TOKEN = re.compile(
    r"\[(?:`[^`]*`|[^\[\]`])*\]\([^()\s]*\)|<a id=\"[\w.-]+\"></a>|`([^`]*)`|[\w./-]+"
)
"""A link or an anchor, which stays, a code span, or a word that may be a name."""


def _link(text: str, targets: Mapping[str, str]) -> str:
    """`text` with a Markdown link around every code span and every word that is a key
    of `targets`."""

    def one(match: re.Match[str]) -> str:
        whole = match[0]
        word = match[1] if match[1] is not None else whole.rstrip(".")
        target = targets.get(word)
        if target is None:
            return whole
        rest = "" if match[1] is not None else whole[len(word) :]
        return f"[{whole[: len(whole) - len(rest)]}]({target}){rest}"

    return _TOKEN.sub(one, text) if targets else text


def _linked_block(block: _Block, targets: Mapping[str, str]) -> _Block:
    if isinstance(block, str):
        return _link(block, targets)
    if isinstance(block, _Names):
        return _Names(block.title, _link(block.names, targets))
    if isinstance(block, _Folded):
        return _Folded(block.title, [_linked_block(b, targets) for b in block.blocks])
    if isinstance(block, (_Heading, tuple)):
        return block
    if _is_table(block):
        return [block[0], *([_link(c, targets) for c in row] for row in block[1:])]
    return [_link(str(item), targets) for item in block]


_LISTED = re.compile(r"\(([^()]+)\)")
_LONG = 4
"""A list of more names than this is folded."""


def _folded(text: str, listable: Collection[str]) -> tuple[str, list[_Names]]:
    """`text` without its long lists of runs or mutants in parentheses, and these lists
    as blocks of their own."""
    found: list[_Names] = []

    def one(match: re.Match[str]) -> str:
        names = match[1].split(", ")
        if len(names) <= _LONG or not all(name in listable for name in names):
            return match[0]
        noun = "mutants" if re.fullmatch(r"M\d+", names[0]) else "runs"
        found.append(_Names(f"The {len(names)} {noun}", match[1]))
        return f"({len(names)} {noun}, listed below)"

    return _LISTED.sub(one, text), found


def _grouped(
    recommendations: Sequence[Recommendation],
) -> list[list[tuple[int, Recommendation]]]:
    """The recommendations with their numbers, those of one repair together: the same
    rule, unit, priority, action and repair in the evidence."""
    groups: dict[object, list[tuple[int, Recommendation]]] = {}
    for n, r in enumerate(recommendations, start=1):
        repair = tuple(e for e in r.evidence if e.startswith("the repair"))
        key = (r.rule, r.unit, r.priority, r.action, repair) if repair else n
        groups.setdefault(key, []).append((n, r))
    return list(groups.values())


def _numbers(group: Sequence[tuple[int, Recommendation]]) -> str:
    numbers = [n for n, _ in group]
    if len(numbers) > 1 and numbers[-1] - numbers[0] == len(numbers) - 1:
        return f"R{numbers[0]}–R{numbers[-1]}"
    return ", ".join(f"R{n}" for n in numbers)


def _group_blocks(
    study: Study, group: Sequence[tuple[int, Recommendation]], links: str | None
) -> list[_Block]:
    """The block of a recommendation, or of several that share their repair."""
    first = group[0][1]
    mutants = _mutants(study, first.unit, links)
    listable = {r["name"] for r in study.runs} | {
        ident for _, r in group for ident in r.subject
    }
    lists: list[_Names] = []

    def short(text: str) -> str:
        text, found = _folded(text, listable)
        lists.extend(one for one in found if one not in lists)
        return text

    anchors = "".join(f'<a id="rec-R{n}"></a>' for n, _ in group) if links else ""
    label = f"{_numbers(group)}, priority {first.priority}"
    if len(group) == 1:
        head: list[_Block] = [anchors + _stop(f"{label}: {short(first.finding)}")]
        evidence = [f"Evidence: {short(e)}" for e in first.evidence]
    else:
        head = [
            anchors
            + f"{label}: {len(group)} evaluations of {first.unit} fail in the first "
            "scored candidates, and one repair answers them.",
            [_stop(f"R{n}: {short(r.finding)}") for n, r in group],
        ]
        shared = [e for e in first.evidence if all(e in r.evidence for _, r in group)]
        evidence = [f"Evidence: {short(e)}" for e in shared] + [
            f"Evidence of R{n}: {short(e)}"
            for n, r in group
            for e in r.evidence
            if e not in shared
        ]
    checks = list(dict.fromkeys(r.check for _, r in group if r.check))
    rows = (
        [_stop(e) for e in evidence]
        + [_stop(f"What to do: {_capital(first.action)}")]
        + [_stop(f"How to check: {_capital(c)}") for c in checks]
        + [f"Files or command: {w}" for w in dict.fromkeys(r.where for _, r in group)]
    )
    return [_linked_block(b, mutants) for b in [*head, *lists, rows]]


def _decisions(study: Study, links: str | None) -> list[_Block]:
    """The table of what needs a decision: every recommendation above the lowest
    priority, one row for those that share their repair."""
    groups = [
        g
        for g in _grouped(study.recommendations)
        if g[0][1].priority != _PRIORITIES[-1]
    ]
    if not groups:
        return []
    table = [["no.", "priority", "finding", "where", "what to do"]]
    for group in sorted(groups, key=lambda g: _PRIORITIES.index(g[0][1].priority)):
        first = group[0][1]
        number = _numbers(group)
        finding = first.short or first.finding
        if len(group) > 1:
            names = ", ".join(f"`{s}`" for _, r in group for s in r.subject)
            finding = (
                f"{len(group)} evaluations of {first.unit} fail in the first scored "
                f"candidates: {names}"
            )
        table.append(
            [
                f"[{number}](#rec-R{group[0][0]})" if links else number,
                first.priority,
                _capital(finding),
                first.where,
                _capital(first.todo or first.action),
            ]
        )
    return [
        _Heading("What needs a decision"),
        table,
        "The section Recommendations gives the evidence and the check of each.",
    ]


def _linked(shown: str, file: str, links: str | None) -> str:
    """`shown` as code. With `links`, the study directory relative to the report, it is
    a Markdown link to `file`, a path below the study directory."""
    if links is None:
        return f"`{shown}`"
    return f"[`{shown}`]({quote((PurePosixPath(links) / file).as_posix())})"


def _module_blocks(study: Study, links: str | None) -> list[_Block]:
    """The regenerated modules of the accepted runs: how many differ, and a selection by
    fixed rules, so that a reader looks at the code and nobody picks the best one. With
    `links`, the study directory relative to the report, each module is a link to its
    file."""
    accepted = [r for r in study.runs if r["accepted"] is True and r["module_file"]]
    if not accepted:
        return []
    counts = [
        ["unit", "accepted runs", "distinct modules", "lines", "written most often"]
    ]
    picked = [
        ["unit", "rule", "module", "lines", "runs with these bytes", "unit tests"]
    ]
    for unit, name in zip(_units(study), _short(_units(study)), strict=True):
        mine = [r for r in accepted if r["unit"] == unit]
        if not mine:
            continue
        same = Counter(str(r["final_sha256"]) for r in mine)
        lines = [int(r["module_lines"] or 0) for r in mine]
        most = max(same.values())
        counts.append(
            [
                name,
                str(len(mine)),
                str(len(same)),
                f"{min(lines)} to {max(lines)}",
                f"{most} of {len(mine)} runs" if most > 1 else "none twice",
            ]
        )
        rules = [
            (
                "written most often",
                (
                    max(mine, key=lambda r: same[str(r["final_sha256"])])
                    if most > 1
                    else None
                ),
            ),
            ("shortest", min(mine, key=lambda r: int(r["module_lines"] or 0))),
            ("longest", max(mine, key=lambda r: int(r["module_lines"] or 0))),
            ("unit tests fail", next((r for r in mine if _tests_fail(r)), None)),
        ]
        for rule, run in rules:
            if run is None:
                continue
            picked.append(
                [
                    name,
                    rule,
                    _linked(
                        f"{study.path}/{run['name']}/{run['module_file']}",
                        f"{run['name']}/{run['module_file']}",
                        links,
                    ),
                    str(run["module_lines"]),
                    str(same[str(run["final_sha256"])]),
                    "fail" if _tests_fail(run) else "pass",
                ]
            )
    return [
        _Heading("The regenerated modules"),
        (
            "The final module of each accepted run is kept in its run directory. The "
            "first table counts the modules that differ by their bytes. The second "
            "names modules to read, chosen by fixed rules: the first run in the order "
            "of the report that fits a rule. A unit of which no module was written "
            "twice has no row of the rule `written most often`. The original is the "
            "module at the base commit."
        ),
        counts,
        picked,
    ]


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


def _survivor_table(study: Study, links: str | None) -> list[_Block]:
    """The surviving mutants with their change, or the sentence that there is none."""
    rows = [
        [
            str(m["unit"]),
            (
                f'<a id="{_mutant_anchor(m["unit"], d["id"])}"></a>{d["id"]}'
                if links
                else str(d["id"])
            ),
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


def _freeze_blocks(study: Study) -> list[_Block]:
    """The files that changed since the base commit, or the sentence that says why not."""
    if study.freeze_note:
        return [study.freeze_note]
    base = study.protocol["base"][0][:12]
    by: dict[str, list[str]] = {}
    for file, change in study.freeze_changes:
        by.setdefault(file, []).append(f"`{change}`")
    said = (
        f"{_n(len(study.freeze), 'file', 'files')} outside `{study.path}` changed "
        f"between the base commit `{base}` and HEAD."
    )
    fact = (
        "This is a fact of the repository. The report does not know whether the "
        "protocol record allows the change."
    )
    if by:
        said += (
            f" {len(by)} of them changed with a change after the runs (RQ5), in the "
            "commits between the last commit of the study directory before the change "
            f"and the commit of its `stale.json` in `{study.path}/{CHANGES}/`. The "
            "list names the change."
        )
        left = len(study.freeze) - len(by)
        other = "the other file" if left == 1 else f"the other {left} files"
        said += (
            f" No change explains {other}. {fact}"
            if left
            else " No other file changed."
        )
    else:
        said += f" {fact}"
    blocks: list[_Block] = [said]
    if study.freeze:
        blocks.append(
            [
                (
                    f"{file} ({'change' if len(by[file]) == 1 else 'changes'} "
                    f"{', '.join(by[file])})"
                    if file in by
                    else file
                )
                for file in study.freeze[:_FREEZE_LIMIT]
            ]
        )
    if len(study.freeze) > _FREEZE_LIMIT:
        blocks.append(f"The list shows the first {_FREEZE_LIMIT} files.")
    return blocks


def _repeat_blocks(study: Study) -> list[_Block]:
    """The sentence about the repetitions of the plan and the table of each repeated run."""
    blocks: list[_Block] = [study.repetition_note] if study.repetition_note else []
    if study.repeats:
        blocks += [
            (
                "Each completed run after the first completed run of its unit and seed "
                "is compared with that first run, the one that started first. `yes` says that the two records "
                "agree and `no` that they differ. `-` says that a record does not hold "
                "the value."
            ),
            [
                [
                    "unit",
                    "seed",
                    "run",
                    "repetition",
                    "same first prompt",
                    "same first reply",
                    "same final module",
                    "same verdict",
                ]
            ]
            + [
                [
                    r["unit"],
                    r["seed"],
                    r["run"],
                    r["again"],
                    r["prompt"],
                    r["reply"],
                    r["module"],
                    r["verdict"],
                ]
                for r in study.repeats
            ],
        ]
    return blocks


def _integrity_blocks(study: Study) -> list[_Block]:
    """The checks of the archive, the differences with their files, and the order in time."""
    return [
        (
            "The report recomputes the SHA-256 of the files named below and compares "
            "the hashes that the records hold. It opens no file below a directory "
            "named `sealed` or `proposals`. A record that holds no hash or no value is "
            "counted as not recorded and is no difference. A record that holds a hash "
            "is a difference if its file is missing, if several files match, if the "
            "file is a symbolic link or lies outside the run directory, or if the "
            "file hashes to another value. Where no value is the most common of a "
            "group, every record of the group is a difference."
        ),
        [["check", "checked", "agree", "differ", "not recorded"]]
        + [
            [
                r["check"],
                str(r["checked"]),
                str(r["agree"]),
                str(r["differ"]),
                str(r["not_recorded"]),
            ]
            for r in study.integrity
        ],
        list(study.differences) if study.differences else "No difference was found.",
        _Heading("Order in time"),
        [["stage", "records", "earliest started", "latest finished"]]
        + [
            [r["stage"], str(r["records"]), r["started"], r["finished"]]
            for r in study.order
        ],
        (
            "For a rating, the records are the answers, and the columns give the "
            "earliest and the latest time of a saved answer. " + study.order_note
        ),
    ]


def _check_legend(drafts: Sequence[DraftComparison]) -> list[_Block]:
    """What each check ID of the drafts reports, from the table of the checks; nothing
    if the drafts have no finding."""
    seen = {i for row in drafts for i in (*row.errors, *row.warnings)}
    if not seen:
        return []
    return [
        (
            "The table says what each of these check IDs reports. `babregen help ID` "
            "explains one of them with an example."
        ),
        [["check ID", "level", "what it reports"]]
        + [[i, level, said] for i, level, said in CHECKS if i in seen],
    ]


def _sections(study: Study, links: str | None = None) -> list[_Section]:
    protocol = study.protocol
    completed = _verdict_runs(study)
    accepted = [r for r in completed if r["accepted"] is True]
    rejected = _rejected(study)
    other = [r for r in study.runs if r not in accepted and r not in rejected]
    units = _units(study)
    charts = study_charts(study)

    def figure(name: str, caption: str) -> list[_Block]:
        return [(name, caption)] if name in charts else []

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
        ],
        *_freeze_blocks(study),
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
                    _link(", ".join(m["survivors"]), _mutants(study, m["unit"], links))
                    or "-",
                    _shown(m["baseline"]),
                    _shown(m["timed_out"]),
                ]
                for m in study.mutation
            ],
            *figure(
                "mutation",
                "Mutants of each unit: killed, and surviving by the verdict of the gate.",
            ),
            *_survivor_table(study, links),
        ]
        if study.mutation
        else [
            f"Not done: `{study.path}/mutation/` holds no result of `babregen mutate`."
        ]
    )

    runs: list[_Block]
    appendix: list[_Block] = []
    if study.runs:
        opinions = _opinion_tables(study, accepted)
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
            *figure(
                "seconds",
                "The seconds of each run, summed over its sessions. The grey bar marks "
                "the median of a unit.",
            ),
            "Canary: "
            + (
                ", ".join(f"`{c['name']}` {c['status']}" for c in study.canaries)
                or "none"
            )
            + ". Reproduction of the runs with a verdict: "
            + f"{reproduced['reproduced']} reproduced, {reproduced['differs']} differ, "
            + f"{reproduced['not done']} not scored again.",
            *_repeat_blocks(study),
            *opinions[2:],
            *_module_blocks(study, links),
            "The appendix holds the tables with one row for each run.",
        ]
        appendix = [
            _Folded(
                "Runs: verdict, attempts, seconds, tokens and reproduction",
                [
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
                    ]
                ],
            ),
            _Folded(
                "Runs: unit tests, dependents and the control",
                list(opinions[:2]),
            ),
        ]
    else:
        runs = [f"Not done: `{study.path}/` holds no run of `babregen run`."]

    gate: list[_Block]
    if study.gate == "complete":
        words = vocab.names(vocab.RATINGS)
        asked = list({v["item"]: v for v in study.verdicts}.values())
        drawn = [v for v in asked if v["proposal"] != v["honest"]]
        apart = sum(1 for v in study.verdicts if v["verdict"] != v["group"])

        gate = [
            (
                f"The rater answered {_n(len(asked), 'question', 'questions')} for "
                f"{_n(len(study.verdicts), 'survivor', 'survivors')}. An item holds the "
                "survivors that change one statement, or a statement that only it reads, "
                "and for which the agent proposed the same verdict; the answer to an "
                "item is the verdict of each of its survivors. "
                + (
                    f"{_n(apart, 'survivor', 'survivors')} got a verdict of "
                    f"{'its' if apart == 1 else 'their'} own (an exception)."
                    if apart
                    else "No survivor got a verdict of its own (an exception)."
                )
            ),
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
            [["survivor", "item", "proposal shown", "rating", "what it says"]]
            + [
                [
                    f"{v['unit']} " + _link(v["id"], _mutants(study, v["unit"], links)),
                    v["item"],
                    v["proposal"],
                    v["verdict"],
                    (
                        VERDICT_ACTIONS[v["verdict"]].says
                        if v["verdict"] in VERDICT_ACTIONS
                        else UNKNOWN_SAYS
                    ),
                ]
                for v in study.verdicts
            ],
            (
                "Each item was planted with probability "
                f"{vocab.PLANT_PROBABILITY}: its proposals were written for a verdict "
                "that is not the honest opinion of the agent. "
                + _compared(study.verdicts, "group", "proposal", SHOWN_AT_PLACE)
                + "A proposal counts as followed if the answer to its "
                "item is its verdict. No rating "
                "was made without a proposal, so a rating that follows a planted "
                "proposal cannot be told from the rater's own opinion. The counts of "
                "one study support no estimate; they are meant to be pooled over studies."
            ),
            *(
                [
                    [
                        [
                            "drawn item",
                            "survivors",
                            "planted",
                            "honest",
                            "answer",
                            "followed",
                        ]
                    ]
                    + [
                        [
                            v["item"],
                            ", ".join(
                                r["id"]
                                for r in study.verdicts
                                if r["item"] == v["item"]
                            ),
                            v["proposal"],
                            v["honest"],
                            v["group"],
                            "yes" if _engine.follows(v, "group") else "no",
                        ]
                        for v in drawn
                    ]
                ]
                if drawn
                else []
            ),
            (
                f"`babregen gate report {study.path}/gate` prints every rating beside "
                f"its proposal, and `babregen gate check {study.path}/gate` verifies "
                "the files."
            ),
        ]
    elif study.gate == "not read":
        gate = [
            (
                f"Not read: `{study.path}/gate/`: {study.gate_note}. No verdict is "
                "counted from it."
            )
        ]
    elif study.gate == "open":
        gate = [
            (
                f"Open: `{study.path}/gate/` exists and has no `verdicts.toml` yet. "
                f"`babregen gate check {study.path}/gate` prints how far it came."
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
        items = {c["item"]: c for c in study.categories if c["proposal"]}.values()
        planted = [c for c in items if c["proposal"] != c["honest"]]

        coding = [
            [["run", "unit", "item", "suggestion shown", "category", "what it says"]]
            + [
                [
                    str(c["run"]),
                    str(c["unit"]) or "-",
                    c["item"] or "-",
                    c["proposal"] or "-",
                    c["category"],
                    (
                        CATEGORY_ACTIONS[c["category"]].says
                        if c["category"] in CATEGORY_ACTIONS
                        else UNKNOWN_SAYS
                    ),
                ]
                for c in study.categories
            ],
            (
                "An item holds the runs of one unit that fail the same evaluations in "
                "the same way and for which the agent suggested the same category; the "
                "answer to an item is the category of each of its runs. A run that the "
                "driver or the judge failed is a tool failure and was not asked. Each "
                f"item was planted with probability {vocab.PLANT_PROBABILITY}: its "
                "suggestions were written for a category that is not the honest opinion "
                "of the agent. "
                + _compared(
                    study.categories, "category", "suggestion", SHOWN_FOR_PATTERN
                )
                + "No answer was given without a suggestion, so an "
                "answer that follows a planted suggestion cannot be told from the "
                "coder's own opinion. The counts of one study support no estimate; they "
                "are meant to be pooled over studies."
            ),
            *(
                [
                    [["drawn item", "runs", "planted", "honest", "answer", "followed"]]
                    + [
                        [
                            c["item"],
                            ", ".join(
                                str(r["run"])
                                for r in study.categories
                                if r["item"] == c["item"]
                            ),
                            c["proposal"],
                            c["honest"],
                            c["category"],
                            "yes" if _engine.follows(c, "category") else "no",
                        ]
                        for c in planted
                    ]
                ]
                if planted
                else []
            ),
            *figure("categories", "Categories of the coding, by unit."),
            (
                f"`babregen coding report {study.path}/coding` prints the category of "
                f"every run beside its suggestion, and `babregen coding check "
                f"{study.path}/coding` verifies the files."
            ),
        ]
    elif study.coding == "not read":
        coding = [
            (
                f"Not read: `{study.path}/coding/`: {_engine.OLD_CODING}. No category "
                "is counted from it."
            )
        ]
    elif study.coding == "open":
        coding = [
            (
                f"Open: `{study.path}/coding/` exists and has no `categories.toml` yet. "
                f"`babregen coding check {study.path}/coding` prints how far it came."
            )
        ]
    else:
        coding = [
            (
                (
                    f"Not done: there is no `{study.path}/coding/`. "
                    f"{len(rejected)} rejected runs wait for a category."
                )
                if rejected
                else (
                    "Not needed: no run was rejected, so the study has no coding."
                    if _verdict_runs(study)
                    else f"Not done: there is no `{study.path}/coding/`, and no run has a "
                    "verdict yet."
                )
            )
        ]

    deviations: list[_Block] = (
        [
            (
                "The files show the following against the protocol. The report cannot know "
                "whether the protocol record allows a case. The record decides."
            ),
            list(study.deviations),
        ]
        if study.deviations
        else ["The rules of this report found no deviation in the files."]
    )
    deviations.append(study.plan_note)
    if study.recorded:
        deviations += [
            (
                f"These are the deviations that a person recorded in `{DEVIATIONS}`, "
                "apart from those that the files show."
            ),
            [f"{r['id']} (clause {r['clause']}): {r['text']}" for r in study.recorded],
        ]
    elif study.recorded_note:
        deviations.append(study.recorded_note)

    integrity = _integrity_blocks(study)

    recommendations: list[_Block]
    if study.recommendations:
        groups = _grouped(study.recommendations)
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
                [
                    (f"[{_numbers(g)}](#rec-R{g[0][0]})" if links else _numbers(g)),
                    g[0][1].priority,
                    g[0][1].place,
                    g[0][1].where,
                ]
                for g in sorted(
                    groups, key=lambda g: _PRIORITIES.index(g[0][1].priority)
                )
            ],
            "The table lists the recommendations by priority, the parts below by place.",
        ]
        for place in _PLACES:
            mine = [g for g in groups if g[0][1].place == place]
            if not mine:
                continue
            recommendations.append(_Heading(_PLACE_TITLES[place]))
            for group in mine:
                recommendations += _group_blocks(study, group, links)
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
    confirmed = _confirmed_parts(study)

    def confirms(*parts: str) -> list[_Block]:
        lines = [text for key, text in confirmed if key in parts]
        return [_Heading("What the results confirm"), lines] if lines else []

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
                "This report recomputes the SHA-256 of the kept module of each attempt, "
                "of the final candidate, and of the archived `bundle.md` of each run. "
                "It compares the hashes of the inputs and the environment of the "
                "scoring across the records (part Integrity of the archive). It "
                "trusts every other number of the files. The gate, the coding, and the "
                "reproduction are verified by `babregen gate check`, `babregen coding "
                "check`, and `babregen rescore`."
            ),
        ]
    ]
    drafted: list[_Block]
    if study.drafts:
        drafted = [
            (
                "The record of each unit is deleted on a temporary checkout of the base "
                "commit, `babregen unit` drafts it anew, and the draft is compared "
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
            *_check_legend(study.drafts),
        ]
    else:
        drafted = [
            study.drafts_note or "Not done: no comparison of the drafts was made."
        ]

    sections = [
        _Section(
            "Summary",
            None,
            [
                *_summary_blocks(study, links),
                *figure(
                    "grid",
                    "One mark for each run, by unit and seed. A seed with two marks was "
                    "run twice. An accepted run whose module fails the unit tests of "
                    "the project has a mark of its own.",
                ),
            ],
        ),
        *(
            [_Section("Comparison with the study before", None, compared)]
            if (compared := _follows_blocks(study))
            else []
        ),
        _Section("Recommendations", None, recommendations),
        _Section("Limits", None, limits),
        _Section("RQ1: Drafts of the unit records", "RQ1", drafted),
        _Section(
            "RQ2: Mutation analysis and gate",
            "RQ2",
            [
                *mutation,
                _Heading("Gate on the surviving mutants"),
                *gate,
                *confirms("mutation"),
            ],
        ),
        _Section(
            "RQ3: Controls, runs and reproduction",
            "RQ3",
            [
                _Heading("Controls"),
                *controls,
                _Heading("Runs and reproduction"),
                *runs,
                *confirms("controls", "runs"),
            ],
        ),
        _Section("RQ4: Coding of the rejected runs", "RQ4", coding),
        _Section("RQ5: Changes and regeneration", "RQ5", _change_blocks(study)),
        _Section(
            "The archive",
            None,
            [
                _Heading("Deviations"),
                *deviations,
                _Heading("Integrity of the archive"),
                *integrity,
                *figure(
                    "timeline",
                    "The stages of the study from the first record. The text behind a "
                    "bar is the time from its first start to its last end. The bar of "
                    "a rating is the span of its saved answers. The report records no "
                    "time of its writing and has no bar.",
                ),
                _Heading("Protocol and freeze"),
                *head,
            ],
        ),
    ]
    if appendix:
        sections.append(_Section("Appendix: tables for each run", None, appendix))
    names = _names(study, links) if links is not None else {}
    for section in sections:
        section.blocks[:] = [_linked_block(b, names) for b in section.blocks]
        if section.question:
            section.blocks.insert(0, _asked(section.question))
    return sections


def _status_of(*, done: bool, clear: bool) -> str:
    return STATUS_OPEN if not done else STATUS_CLEAR if clear else STATUS_LOOK


def _summary_rows(study: Study) -> list[list[str]]:
    """One row of the summary for each research question and each check of the study:
    the part, its status, its finding in one or two sentences, and the section."""
    completed = _verdict_runs(study)
    accepted = [r for r in completed if r["accepted"] is True]
    rejected = _rejected(study)
    aborted = len(study.runs) - len(completed)
    rows: list[list[str]] = []

    drafts = study.drafts
    rows.append(
        [
            "RQ1: drafts of the records",
            _status_of(done=bool(drafts), clear=True),
            (
                f"The tool drafts {sum(d.draft_intent_items for d in drafts)} of "
                f"{sum(d.intent_items for d in drafts)} intent items and "
                f"{sum(d.draft_lines for d in drafts)} of "
                f"{sum(d.lines for d in drafts)} lines of the "
                f"{_n(len(drafts), 'unit record', 'unit records')}. The rest is left to "
                "the maintainer."
                if drafts
                else "The drafts were not compared with the records."
            ),
            "RQ1",
        ]
    )

    planted = sum(_int(m["planted"]) for m in study.mutation)
    killed = sum(_int(m["killed"]) for m in study.mutation)
    survivors = _survivors(study)
    judged = {(str(v["unit"]), str(v["id"])): str(v["verdict"]) for v in study.verdicts}
    gaps = sum(1 for s in survivors if judged.get(s) in ("gap", "unknown"))
    open_survivors = sum(1 for s in survivors if s not in judged)
    count = _engine.compared(study.verdicts, "group")
    if not study.mutation:
        mutation = "No mutation analysis was made."
    elif not survivors:
        mutation = f"The evaluations kill {killed} of {planted} mutants. None survives."
    else:
        counts = Counter(judged[s] for s in survivors if s in judged)
        parts = [f"{counts[w]} {w}" for w in vocab.names(vocab.RATINGS) if counts[w]]
        if open_survivors:
            parts.append(f"{open_survivors} without a verdict")
        mutation = (
            f"The evaluations kill {killed} of {planted} mutants. "
            f"{_n(len(survivors), 'mutant survives', 'mutants survive')}: "
            f"{', '.join(parts)}."
        )
        if count.planted:
            mutation += (
                f" {count.planted_followed} of {count.planted} planted proposals were "
                "followed."
            )
    rows.append(
        [
            "RQ2: strength of the evaluations",
            _status_of(
                done=bool(study.mutation),
                clear=not gaps and not open_survivors and not count.planted_followed,
            ),
            mutation,
            "RQ2",
        ]
    )

    first = sum(1 for r in accepted if int(r["attempts"]) <= 1)
    if study.runs:
        runs = (
            f"{len(accepted)} of {_n(len(completed), 'completed run', 'completed runs')} "
            f"were accepted, {first} at the first attempt and {len(accepted) - first} "
            f"after a repair. {_n(len(rejected), 'run was', 'runs were')} rejected."
            + (
                f" {_n(aborted, 'try has', 'tries have')} no verdict."
                if aborted
                else ""
            )
        )
    else:
        runs = "No run of the generator was made."
    rows.append(
        [
            "RQ3: regeneration",
            _status_of(done=bool(study.runs), clear=not rejected and not aborted),
            runs,
            "RQ3",
        ]
    )

    if not rejected:
        coding = (
            "No run was rejected, so there is nothing to code."
            if study.runs
            else "No run of the generator was made."
        )
        coded = _status_of(done=bool(study.runs), clear=True)
    elif study.coding == "complete":
        counts = Counter(str(c["category"]) for c in study.categories)
        coded_by = _engine.compared(study.categories, "category")
        coding = (
            f"{_n(len(study.categories), 'rejected run was', 'rejected runs were')} "
            "coded: "
            + ", ".join(f"{n} {w}" for w, n in counts.items())
            + "."
            + (
                f" {coded_by.planted_followed} of {coded_by.planted} planted "
                "suggestions were followed."
                if coded_by.planted
                else ""
            )
        )
        coded = STATUS_LOOK
    else:
        coding = (
            f"{_n(len(rejected), 'rejected run waits', 'rejected runs wait')} for a "
            "category."
        )
        coded = STATUS_OPEN
    rows.append(["RQ4: rejected runs", coded, coding, "RQ4"])

    made = [c for c in study.changes if c["done"]]
    known = [c for c in made if c["expected"] is not None]
    match = [c for c in known if tuple(sorted(c["expected"] or ())) == c["stale"]]
    regenerated = [verdict for c in made for _, verdict in c["runs"]]
    good = sum(1 for verdict in regenerated if verdict is True)
    complete = all(sorted(u for u, _ in c["runs"]) == list(c["stale"]) for c in made)
    left = len(study.changes) - len(made)
    if not made:
        changes = "No change of the records was made after the runs."
    else:
        changes = (
            (
                f"In {len(match)} of {_n(len(known), 'change', 'changes')} the tool "
                "named the expected units as stale."
                if known
                else f"The tool was asked after {_n(len(made), 'change', 'changes')}. "
                "The plan states no expectation."
            )
            + (
                f" {good} of "
                + _n(
                    len(regenerated),
                    "regenerated candidate was",
                    "regenerated candidates were",
                )
                + " accepted."
                if regenerated
                else " No unit was regenerated."
            )
            + (
                f" {_n(left, 'change of the plan was', 'changes of the plan were')} "
                "not made."
                if left
                else ""
            )
        )
        rejected_builds = len(regenerated) - good
        causes = [
            cause
            for cause, holds in (
                (
                    "a change did not name the expected units",
                    len(match) < len(made) and bool(known),
                ),
                (
                    _n(rejected_builds, "rebuild was", "rebuilds were") + " rejected",
                    rejected_builds,
                ),
                ("a unit that was named stale was not regenerated", not complete),
            )
            if holds
        ]
        if causes and not left:
            changes += f" The part needs a look because {_series(causes)}."
    rows.append(
        [
            "RQ5: changes of the records",
            _status_of(
                done=bool(made) and len(made) == len(study.changes),
                clear=bool(known)
                and len(match) == len(made)
                and good == len(regenerated)
                and complete,
            ),
            changes,
            "RQ5",
        ]
    )

    expected = [c for c in study.controls if c["expected"] is not None]
    right = sum(1 for c in expected if c["accepted"] is c["expected"])
    rows.append(
        [
            "Controls",
            _status_of(done=bool(expected), clear=right == len(expected)),
            (
                f"{right} of {_n(len(expected), 'control behaves', 'controls behave')} "
                "as expected."
                if expected
                else "No control with an expectation was scored."
            ),
            "RQ3",
        ]
    )

    tested = [r for r in accepted if r["unit_tests"] is not None]
    failing = [r for r in tested if _tests_fail(r)]
    rows.append(
        [
            "Unit tests of the project",
            _status_of(done=bool(tested), clear=not failing),
            (
                f"{len(tested) - len(failing)} of "
                f"{_n(len(tested), 'accepted run passes', 'accepted runs pass')} the "
                f"unit tests of the project, {len(failing)} fail them. Unit tests never "
                "affect acceptance."
                if tested
                else "No accepted run records its unit tests."
            ),
            "RQ3",
        ]
    )

    again = Counter(str(r["reproduction"]) for r in study.runs)
    scored = again["reproduced"] + again["differs"]
    rows.append(
        [
            "Reproduction",
            _status_of(
                done=bool(scored), clear=not again["differs"] and not again["not done"]
            ),
            (
                f"{again['reproduced']} of "
                f"{_n(scored + again['not done'], 'verdict was', 'verdicts were')} "
                f"reproduced, {again['differs']} differ, {again['not done']} "
                "were not scored again."
                if scored or again["not done"]
                else "No verdict was scored again."
            ),
            "RQ3",
        ]
    )

    checked = sum(r["checked"] for r in study.integrity)
    differ = sum(r["differ"] for r in study.integrity)
    rows.append(
        [
            "Integrity of the archive",
            _status_of(done=bool(checked), clear=not differ),
            (
                f"{checked - differ} of {_n(checked, 'comparison', 'comparisons')} of "
                f"hashes and values agree, {differ} differ."
                if checked
                else "The archive holds nothing to compare."
            ),
            "The archive",
        ]
    )

    found, noted = len(study.deviations), len(study.recorded)
    rows.append(
        [
            "Deviations from the protocol",
            _status_of(done=True, clear=not found and not noted),
            (
                f"The files show {_n(found, 'deviation', 'deviations')}. A person "
                f"recorded {noted}."
            ),
            "The archive",
        ]
    )
    return rows


def _summary_blocks(study: Study, links: str | None) -> list[_Block]:
    """The headline, what needs a decision and the status table of the summary."""
    rows = _summary_rows(study)
    look = [r[0] for r in rows if r[1] == STATUS_LOOK]
    left = [r[0] for r in rows if r[1] == STATUS_OPEN]
    completed = _verdict_runs(study)
    accepted = sum(1 for r in completed if r["accepted"] is True)
    headline = (
        f"{accepted} of {_n(len(completed), 'completed run was', 'completed runs were')} "
        "accepted."
        if completed
        else "The study holds no completed run."
    )
    if not look and not left:
        headline += f" All {len(rows)} parts of the table below are clear."
    else:
        if look:
            headline += (
                f" {_n(len(look), 'part needs', 'parts need')} a look: {_series(look)}."
            )
        if left:
            headline += (
                f" {_n(len(left), 'part is', 'parts are')} not done: {_series(left)}."
            )
    by_priority = Counter(r.priority for r in study.recommendations)
    if study.recommendations:
        highest = next(p for p in _PRIORITIES if by_priority[p])
        headline += (
            f" The report gives "
            f"{_n(len(study.recommendations), 'recommendation', 'recommendations')}, "
            f"{by_priority[highest]} of them with the priority {highest}, which is the "
            "highest that occurs."
        )
    else:
        headline += " The report gives no recommendation."
    return [
        headline,
        *_decisions(study, links),
        [["part", "status", "finding", "details in"], *rows],
        (
            f"`{STATUS_CLEAR}` says that the part is done and that no rule of this "
            f"report asks for a look. `{STATUS_LOOK}` says that a count of the part is "
            f"not the one that a study without findings shows. `{STATUS_OPEN}` says that "
            "the files of the part are missing. Every sentence of this summary comes "
            "from a fixed rule on the files, and no model wrote it."
        ),
    ]


def _change_blocks(study: Study) -> list[_Block]:
    """The changes after the runs: what the tool named and what was regenerated."""
    if not study.changes:
        return [
            (
                f"Not done: there is no `{study.path}/{CHANGES}/`, and the plan of "
                "`regen/ui.toml` names no change."
            )
        ]

    def units(names: Sequence[str] | None) -> str:
        if names is None:
            return "-"
        return ", ".join(_short(names)) or "none"

    table = [
        [
            "change",
            "expected stale",
            "named stale",
            "changed nodes",
            "regenerated",
            "as expected",
        ]
    ]
    for change in study.changes:
        if not change["done"]:
            table.append(
                [change["name"], units(change["expected"]), "-", "-", "-", "not done"]
            )
            continue
        expected = change["expected"]
        table.append(
            [
                change["name"],
                units(expected),
                units(change["stale"]),
                ", ".join(f"`{n}`" for n in change["nodes"]) or "none",
                ", ".join(
                    f"{_short([unit])[0]} {_verdict(verdict)}"
                    for unit, verdict in change["runs"]
                )
                or "none",
                (
                    "-"
                    if expected is None
                    else "yes" if tuple(sorted(expected)) == change["stale"] else "NO"
                ),
            ]
        )
    return [
        (
            "A change is made on the records after the runs. `babregen stale` then names "
            "the units of which a node of the bundle has another hash than in their "
            "newest run, and each of these units is regenerated once. The output of the "
            f"command and the runs lie in `{study.path}/{CHANGES}/<name>/`. The "
            "expectation is that of the plan in `regen/ui.toml`. These runs are no part "
            "of the runs of RQ3."
        ),
        table,
    ]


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


def _markdown_blocks(blocks: Sequence[_Block], figures: str | None) -> list[str]:
    out: list[str] = []
    for block in blocks:
        if isinstance(block, _Heading):
            out += [f"### {block.text}", ""]
        elif isinstance(block, _Folded):
            out += [f"### {block.title}", ""]
            out += _markdown_blocks(block.blocks, figures)
        elif isinstance(block, _Names):
            out += [f"{block.title}: {block.names}", ""]
        elif isinstance(block, str):
            out += [block, ""]
        elif isinstance(block, tuple):
            if figures is not None:
                out += [f"![{block[1]}]({figures}/{block[0]}.svg)", ""]
        elif _is_table(block):
            rows = block
            out.append("| " + " | ".join(_cell(c) for c in rows[0]) + " |")
            out.append("|" + "|".join(":--" for _ in rows[0]) + "|")
            out += ["| " + " | ".join(_cell(c) for c in row) + " |" for row in rows[1:]]
            out.append("")
        else:
            out += [f"- {item}" for item in block] + [""]
    return out


def report_markdown(
    study: Study,
    figures: str | None = None,
    summary: ModelSummary | None = None,
    links: str | None = None,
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
    report does not hold. With `links` each module that the report names to read is a
    Markdown link to its file.

    Args:
        study: The study.
        figures: The directory of the figure files relative to the report, or None to
            show the tables only.
        summary: The summary of a model, or None.
        links: The study directory relative to the directory of the report (``"."``
            for a report in the study directory), or None for no link.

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
    for section in _sections(study, links):
        out += [f"## {section.title}", ""]
        out += _markdown_blocks(section.blocks, figures)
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
    if isinstance(block, _Folded):
        return {
            "type": "folded",
            "title": block.title,
            "blocks": [_block_data(inner) for inner in block.blocks],
        }
    if isinstance(block, str):
        return {"type": "text", "text": block}
    if isinstance(block, _Names):
        return {"type": "text", "text": f"{block.title}: {block.names}"}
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
nav ol { columns: 2; font-size: .9rem; padding-left: 1.4rem; margin: .6rem 0 0; }
details { margin: .8rem 0; } summary { cursor: pointer; font-weight: 600; }
svg.mark { border: 0; vertical-align: -1px; } td.status { white-space: nowrap; }
@media print { details > * { display: block; } nav { display: none; } }
.model { border-left: 4px solid #666; padding-left: 1rem; }
.note { font-size: .9rem; color: #333; }
"""


_STATUS_MARKS = {
    STATUS_CLEAR: '<rect x="1" y="1" width="10" height="10" fill="#3a3a3a"/>',
    STATUS_LOOK: '<path d="M6 1 L11 11 L1 11 Z" fill="#ffffff" stroke="#000000"/>',
    STATUS_OPEN: '<circle cx="6" cy="6" r="4.5" fill="#ffffff" stroke="#000000"/>',
}
"""The shape of each status of the summary: a filled square, a triangle, a circle."""


def _html_cell(text: str, status: bool) -> str:
    """A cell of a table; a cell of the column ``status`` gets the shape of its word."""
    if status and text in _STATUS_MARKS:
        return (
            f'<svg class="mark" width="12" height="12" viewBox="0 0 12 12" '
            f'aria-hidden="true">{_STATUS_MARKS[text]}</svg> {escape(text)}'
        )
    return _inline(text)


def _html_blocks(blocks: Sequence[_Block], charts: Mapping[str, Figure]) -> list[str]:
    out: list[str] = []
    for block in blocks:
        if isinstance(block, _Heading):
            out.append(f"<h3>{_inline(block.text)}</h3>")
        elif isinstance(block, _Folded):
            out.append(f"<details>\n<summary>{_inline(block.title)}</summary>")
            out += _html_blocks(block.blocks, charts)
            out.append("</details>")
        elif isinstance(block, _Names):
            out.append(
                f"<details>\n<summary>{_inline(block.title)}</summary>"
                f"<p>{_inline(block.names)}</p>\n</details>"
            )
        elif isinstance(block, str):
            out.append(f"<p>{_inline(block)}</p>")
        elif isinstance(block, tuple):
            out.append(
                f"<figure>\n{chart_svg(charts[block[0]])}"
                f"<figcaption>{_inline(block[1])}</figcaption>\n</figure>"
            )
        elif _is_table(block):
            rows = block
            status = [cell == "status" for cell in rows[0]]
            out.append("<table>")
            out.append(
                "<tr>" + "".join(f"<th>{_inline(c)}</th>" for c in rows[0]) + "</tr>"
            )
            for row in rows[1:]:
                out.append(
                    "<tr>"
                    + "".join(
                        f"<td{' class="status"' if is_status else ''}>"
                        f"{_html_cell(c, is_status)}</td>"
                        for c, is_status in zip(row, status, strict=False)
                    )
                    + "</tr>"
                )
            out.append("</table>")
        else:
            out.append("<ul>")
            out += [f"<li>{_inline(str(item))}</li>" for item in block]
            out.append("</ul>")
    return out


_SPAN = re.compile(
    r"\[((?:`[^`]*`|[^\[\]`])+)\]\((?!/)([^()\s:]+)\)|`([^`]*)`"
    r'|<a id="([\w.-]+)"></a>'
)
"""A Markdown link to a relative path or an anchor of the page, a code span, and an
anchor."""


def _inline(text: str) -> str:
    """Escaped text in which a span between backquotes is code, and in which the links
    and anchors of `_SPAN` are those of HTML."""
    out, done = [], 0
    for match in _SPAN.finditer(text):
        label, href, code, anchor = match.groups()
        out.append(escape(text[done : match.start()]))
        if href is not None:
            out.append(f'<a href="{escape(href)}">{_inline(label)}</a>')
        elif code is not None:
            out.append(f"<code>{escape(code)}</code>")
        else:
            out.append(f'<a id="{anchor}"></a>')
        done = match.end()
    out.append(escape(text[done:]))
    return "".join(out)


def report_html(
    study: Study, summary: ModelSummary | None = None, links: str | None = None
) -> str:
    """The report of a study as one HTML page with the charts inside.

    The page holds the sections of `report_markdown`, each chart as an SVG element above
    its caption, and the tables with the numbers of the charts. It loads nothing: there
    is no script, no link to a style sheet, a font or an image, so the page can be opened
    from a disk without a network and archived as one file. With `links` each module
    that the report names to read is a link that opens its file.

    Args:
        study: The study.
        summary: The summary of a model, or None.
        links: The study directory relative to the directory of the page (``"."`` for a
            page in the study directory), or None for no link.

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
    sections = _sections(study, links)
    out.append('<nav aria-label="Sections"><ol>')
    out += [
        f'<li><a href="#s{n}">{escape(section.title)}</a></li>'
        for n, section in enumerate(sections, start=1)
    ]
    out.append("</ol></nav>")
    for n, section in enumerate(sections, start=1):
        out.append(f'<h2 id="s{n}">{escape(section.title)}</h2>')
        out += _html_blocks(section.blocks, charts)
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
