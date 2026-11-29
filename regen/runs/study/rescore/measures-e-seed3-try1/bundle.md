# Regeneration bundle: babregen.measures

Write `src/babregen/measures.py` from scratch. You do not get the current implementation. Keep every public name and signature of the contract below, satisfy every intent item, and import nothing outside `depends_on`.

## Purpose

Two measures of a unit's specification: intent coverage (the share of intent items that name evaluations the unit defines) and specification size (the lines of the unit record, of the decision records its intent cites and of its evaluation files, against the lines of the implementation). It reads files and runs nothing. The Markdown table of `babregen measures` is a contract, because reports and golden files compare it.

Pace: slow (durable evaluations (pytest -m regen), golden tests, and a decision record).

## Architecture (compilation target)

- `measures` may import from: scan, spec
- this unit may import: from babregen.scan: defined_evaluations; from babregen.spec: Decision, IntentItem, PACES, RegenSpec, Unit, resolve_unit
- convention: Python >= 3.13, uv only, black/isort/ruff blocking and ty reported, SPDX header AGPL-3.0-or-later
- convention: standard library only: [project].dependencies stays empty (make guard, no-runtime-deps)
- convention: the tool never imports the modules it describes; it reads source with ast
- convention: the behaviour-stability contract of ADR 0001 decision 10 (check IDs and levels, line format and summary lines, exit codes, schema, the rule accept/1, the Markdown of deletion-test and measures, the bytes of the context bundle) changes only deliberately, with a breaking-change commit and a CHANGELOG entry
- convention: Google-style docstrings, every public symbol has a live ```{python} Examples block on make_sample_repo (quartodoc)
- convention: the local driver is non-deterministic and never runs in make guard; babregen score and mutate are deterministic but slow
- open choice: internal helper decomposition and private names
- open choice: wording of docstrings and of messages that no test pins

## Intent

### MSR-1

- scope: unit_measures, UnitMeasures.intent_coverage
- invariant: An intent item is covered if and only if it names at least one evaluation and every evaluation it names is defined in an evaluation file of the unit. The coverage is the covered items over all items, and 1.0 for a unit without items. A unit is found by its dotted name, by a unique suffix or as a `Unit`, and an unknown or ambiguous name raises `SpecError`. `UnitMeasures` is a frozen dataclass: setting one of its fields raises `dataclasses.FrozenInstanceError`.
- reason: Coverage must agree with the check: an item counts as covered exactly when it has no INTENT02 or EVAL03 finding. A looser rule would report a specification as tested when a named evaluation does not exist. A result is a value that callers share: the table, the total and every caller of `babregen.measure_units` read it, so it must not change in place.
- checked by: test_the_sample_unit_has_exact_counts, test_the_measures_of_a_unit_are_frozen, test_an_item_without_evaluations_is_not_covered, test_an_item_naming_an_undefined_evaluation_is_not_covered, test_one_undefined_evaluation_among_defined_ones_uncovers_the_item, test_coverage_is_the_share_of_covered_items, test_a_unit_without_intent_items_has_coverage_one, test_a_unit_is_found_by_a_unique_suffix_or_by_the_unit_object, test_an_unknown_unit_raises_spec_error

### MSR-2

- scope: unit_measures, UnitMeasures.specification_lines, UnitMeasures.ratio
- invariant: The specification lines are the lines of the unit record, of the decision records cited by the intent items, each counted once, and of the evaluation files. A file that does not exist counts zero lines and a cited decision without a record counts zero. The ratio is the specification lines per line of implementation, rounded to one decimal, and 0.0 for an implementation of no lines.
- reason: The size is the evidence that knowledge lives outside the implementation. Counting a shared decision twice, or failing on a missing file instead of reporting zero, would distort the figure that the report compares across units.
- checked by: test_the_sample_unit_has_exact_counts, test_a_decision_cited_twice_counts_once_and_its_lines_once, test_an_item_without_a_decision_adds_no_decision_lines, test_a_missing_implementation_counts_zero_lines_and_ratio_zero, test_the_ratio_is_rounded_to_one_decimal

### MSR-3

- scope: measure_units
- invariant: There is one row per unit, ordered slow, medium, fast, then units without a valid pace, and by name within a pace.
- reason: Slow units carry the most risk, so they come first in every report, and a stable order keeps the golden tables comparable between runs.
- checked by: test_rows_run_slow_then_medium_then_fast_and_by_name

### MSR-4

- scope: measures_table
- invariant: The table is Markdown with the columns unit, pace, coverage, decisions, consumers, code, record, decision lines, evaluation lines, spec and ratio, right-aligned except unit and pace, one row per unit and a last row `total`. Coverage is `covered/items`, the ratio has one decimal and the total row holds the sums of the counts, so its coverage and ratio are the shares of the sums, not the mean of the shares. The text has no trailing newline.
- reason: The table is the contract that reports and golden files compare byte for byte. A changed column, alignment or rounding silently invalidates every archived report.
- checked by: test_the_table_of_the_sample_repository_is_exact, test_the_total_row_sums_the_counts_and_takes_the_share_of_the_sums, test_the_ratio_is_rounded_to_one_decimal, test_an_item_without_evaluations_is_not_covered

## Provenance

### intent-follows-fowler: An intent item has Fowler's three parts: scope, invariant, reason; the field kind is removed

- status: active, date 2026-10-01, approved by Thomas Bartz-Beielstein, 2026-10-01
- driver: Fowler, Regenerative Software, ch. 3, gives intent three parts: scope, invariant and reason. spotregen called the second part `statement` and added a field `kind` whose values included `invariant`, so the report on spotforecast2-safe used "invariant" in two meanings. Fowler has no classification of intent items, no check read `kind`, and the records of spotregen's pilot study classified the same property (inputs are not mutated) as invariant in one unit and nonfunctional in two others. Inherited from spotregen 0.2.0 (2026-10-01); babregen starts from records that already follow it.
- decision: An intent item has the fields `scope`, `invariant` and `reason`; there is no `statement` and no `kind`. Both are rejected with exit code 2 as unknown keys, and no key gets a migration hint (spotregen renamed `statement` to `invariant` and removed `kind` in 0.2.0). The context bundle prints `- invariant:` for intent items; a decision record has no invariant key and prints `- decision:`. The deletion report heads its table `consumer`. The decision protects this: the record schema uses Fowler's term for each part of an intent item and has no field without a check or a reader.
- rejected: keep `statement` and explain the difference to Fowler in the report (the records would keep a term the source does not use)
- rejected: keep `kind` without the value `invariant` (Fowler has no such classification, no check reads it, and spotregen's pilot study applied it inconsistently)
- rejected: read `statement` as an alias for one more version (babregen has no deprecated alias (ADR 0001); an alias would be code to remove later)
- evidence: file:src/babregen/spec.py
- evidence: file:docs/schema.qmd
- evidence: file:tests/test_spec.py
- assumes: babregen starts from records in the schema of spotregen 0.15.0, which has no `statement` and no `kind`
- assumes: archived runs keep their bundles, which are valid at their recorded base

### measures-provenance: Provenance of babregen.measures

- status: active, date 2026-11-26, approved by Thomas Bartz-Beielstein, 2026-11-26
- driver: Developed during the babregen implementation.
- decision: Measure should not change.
- evidence: file:src/babregen/measures.py

## Public contract (signatures and docstrings, no bodies)

```python
"""Two measures of a unit's specification: intent coverage and specification size.

Intent coverage is the share of the intent items that are covered: an item is covered if
and only if it names at least one evaluation and every evaluation it names is defined in
an evaluation file of the unit (`babregen.scan.defined_evaluations`, the definition that
``check`` uses for ``EVAL03``), so the covered items are exactly the items without an
``INTENT02`` or ``EVAL03`` finding. Specification size is the number of lines of the
knowledge kept outside the implementation: the unit record, the decision records its
intent items cite and its evaluation files, compared with the lines of the implementation.
Both are read from the files; nothing is run. The third measure, the mutation score, runs
the evaluations against planted mutants and is the command ``babregen mutate``.
"""


@dataclass(frozen=True)
class UnitMeasures:
    """The pace, the coverage and the size of the specification of one unit.

    Attributes:
        unit: Dotted module name.
        pace: ``fast``, ``medium`` or ``slow`` as the record declares it (empty if it
            declares none, the value as written if that is no pace).
        intent_items: Number of intent items.
        covered_items: Intent items that name at least one evaluation, all of which
            the unit's evaluation files define.
        decisions: Number of distinct decision records the intent items cite.
        consumers: Number of declared consumers.
        implementation_lines: Lines of the implementation.
        unit_record_lines: Lines of the unit record (``regen/units/<unit>.toml``).
        decision_lines: Lines of the decision records cited by the intent items, each
            counted once.
        evaluation_lines: Lines of the evaluation files.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import load_spec, make_sample_repo, unit_measures

        with TemporaryDirectory() as tmp:
            spec = load_spec(make_sample_repo(Path(tmp) / "demo"))
            m = unit_measures(spec, "core.calc")
            print(m.pace, m.covered_items, m.intent_items, m.specification_lines, m.ratio)
        ```
    """
    unit: str
    pace: str
    intent_items: int
    covered_items: int
    decisions: int
    consumers: int
    implementation_lines: int
    unit_record_lines: int
    decision_lines: int
    evaluation_lines: int

    @property
    def intent_coverage(self) -> float:
        """float: Covered items as a share of all items (1.0 without items)."""
        ...

    @property
    def specification_lines(self) -> int:
        """int: Unit record, decision records and evaluation files together."""
        ...

    @property
    def ratio(self) -> float:
        """float: Specification lines per line of implementation (0.0 without code)."""
        ...


def unit_measures(spec: RegenSpec, name: str | Unit) -> UnitMeasures:
    """Measure the intent coverage and the specification size of one unit.

    Args:
        spec: The loaded spec.
        name: The unit, as a dotted module name, its unique suffix
            (``"core.calc"``) or a `babregen.Unit`.

    Returns:
        UnitMeasures: The counts. Files that do not exist count zero lines; the check
            reports them (``COMPILE05``, ``EVAL01``, ``PROV01``).

    Raises:
        SpecError: If `name` matches no unit or more than one.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import load_spec, make_sample_repo, unit_measures

        with TemporaryDirectory() as tmp:
            spec = load_spec(make_sample_repo(Path(tmp) / "demo"))
            print(unit_measures(spec, "core.calc"))
        ```
    """
    ...


def measure_units(spec: RegenSpec) -> list[UnitMeasures]:
    """The measures of every unit, the rows of ``babregen measures``.

    Args:
        spec: The loaded spec.

    Returns:
        list[UnitMeasures]: One entry per unit, ordered by pace from slow to fast, then
            units without a valid pace, and by name within a pace.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import load_spec, make_sample_repo, measure_units

        with TemporaryDirectory() as tmp:
            spec = load_spec(make_sample_repo(Path(tmp) / "demo"))
            print([m.unit for m in measure_units(spec)])
        ```
    """
    ...


def measures_table(spec: RegenSpec) -> str:
    """Pace, intent coverage and specification size of every unit, as a Markdown table.

    Args:
        spec: The loaded spec.

    Returns:
        str: The columns ``unit | pace | coverage | decisions | consumers | code | record |
            decision lines | evaluation lines | spec | ratio``, one row per unit, ordered
            slow, medium, fast, then units without a valid pace, and by name within a
            pace, and a ``total`` row of the sums. ``coverage`` is covered items out of
            all items; ``decisions`` is the number of decision records the intent items
            cite and ``consumers`` the number of declared consumers; ``code``, ``record``,
            ``decision lines`` and ``evaluation lines`` are lines; ``spec`` is the sum of
            the last three and ``ratio`` is ``spec`` per line of ``code``.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import load_spec, make_sample_repo, measures_table

        with TemporaryDirectory() as tmp:
            spec = load_spec(make_sample_repo(Path(tmp) / "demo"))
            print(measures_table(spec))
        ```
    """
    ...
```

## Contracts of dependencies

### defined_evaluations (from babregen.scan)

```python
def defined_evaluations(root: Path | str, unit: Unit) -> dict[str, tuple[str, int]]:
    """The evaluations a unit defines, by name, with the file and the line of each.

    This is the one definition of "an evaluation the unit defines": ``check`` (``EVAL03``,
    ``COMPACT05``) and ``measures`` (coverage) both read it. An evaluation is a top-level
    ``test*`` function or a ``test*`` method of a top-level ``Test*`` class (named
    ``Class::name``) in one of the unit's evaluation files. A file that does not exist,
    cannot be read or does not parse defines nothing, and a name that two files define
    belongs to the first of them in the order of `unit.evaluations`. The files are read,
    never run.

    Args:
        root: Repository root.
        unit: The unit whose ``evaluations`` files are read.

    Returns:
        dict[str, tuple[str, int]]: Evaluation name to ``(file as written in the record,
            1-based line of the definition)``, in the order of the files.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import load_spec, make_sample_repo
        from babregen.scan import defined_evaluations

        with TemporaryDirectory() as tmp:
            root = make_sample_repo(Path(tmp) / "demo")
            unit = load_spec(root).units["samplepkg.core.calc"]
            print(defined_evaluations(root, unit))
        ```
    """
    ...
```

### Decision (from babregen.spec)

```python
@dataclass(frozen=True)
class Decision:
    """A provenance record: why the system has a particular shape.

    Attributes:
        id: File stem in ``regen/decisions/``.
        title: One line.
        date: When the decision was taken.
        status: ``active``, ``superseded`` or ``expired``.
        driver: What forced the decision (incident, requirement, measurement).
        decision: What was decided, and what it protects.
        approved_by: Who stands behind it.
        alternatives: Rejected options.
        evidence: References, each ``KB:<entry>``, ``commit:<sha>``, ``file:<path>`` or ``url:<url>``.
        assumes: Conditions the decision rests on. When one of them changes the record
            is suspect.
        review_after: Date after which `check` reports the record as due for review.
        source: Path of the TOML file.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import load_spec, make_sample_repo

        with TemporaryDirectory() as tmp:
            spec = load_spec(make_sample_repo(Path(tmp) / "demo"))
            decision = spec.decisions["why-add"]
            print(decision.id, decision.status, decision.date)
        ```
    """
    id: str
    title: str
    date: date
    status: str
    driver: str
    decision: str
    approved_by: str
    alternatives: tuple[Alternative, ...]
    evidence: tuple[str, ...]
    assumes: tuple[str, ...]
    review_after: date | None
    source: Path
```

### IntentItem (from babregen.spec)

```python
@dataclass(frozen=True)
class IntentItem:
    """One intent item of a unit, in the three parts of Fowler, *Regenerative Software*, ch. 3.

    Attributes:
        id: Stable identifier, for example ``"LVL-1"``.
        scope: Where the requirement applies.
        invariant: What must remain true, independent of any implementation.
        reason: Why the invariant matters. Mandatory, because intent without a reason
            cannot be revisited honestly.
        evaluations: Names of test functions in the unit's evaluation files that check
            the invariant.
        decisions: Ids of decision records in ``regen/decisions/`` behind the invariant.

    Examples:
        ```{python}
        from babregen import IntentItem

        item = IntentItem(
            id="C-1",
            scope="add",
            invariant="add(a, b) == a + b",
            reason="Callers rely on plain arithmetic.",
            evaluations=("test_add",),
        )
        print(item.id, item.invariant, item.evaluations)
        ```
    """
    id: str
    scope: str
    invariant: str
    reason: str
    evaluations: tuple[str, ...] = ...
    decisions: tuple[str, ...] = ...
```

### PACES (from babregen.spec)

```python
PACES = ('fast', 'medium', 'slow')
```

### RegenSpec (from babregen.spec)

```python
@dataclass
class RegenSpec:
    """Everything under ``regen/``: the architecture, the units and the decisions.

    Attributes:
        root: Repository root.
        architecture: The compilation target.
        units: Units by dotted module name.
        decisions: Decisions by id.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import load_spec, make_sample_repo

        with TemporaryDirectory() as tmp:
            spec = load_spec(make_sample_repo(Path(tmp) / "demo"))
            print(sorted(spec.units), sorted(spec.decisions))
        ```
    """
    root: Path
    architecture: Architecture
    units: dict[str, Unit] = ...
    decisions: dict[str, Decision] = ...
```

### Unit (from babregen.spec)

```python
@dataclass(frozen=True)
class Unit:
    """A regenerable unit: one module plus the knowledge needed to rebuild it.

    Attributes:
        name: Dotted module name, ``<package>.<stem of the record>`` (the stem
            ``__init__`` names the package itself; a dotted stem is a nested module),
            for example ``"samplepkg.core.calc"``.
        path: Repository-relative POSIX path of the implementation, derived from `name`
            and normalised: ``<source_dir>/<package>/<a>/<b>/__init__.py`` if that file
            exists (a package directory wins over a module of the same name), else
            ``<source_dir>/<package>/<a>/<b>.py``.
        summary: One-paragraph purpose of the unit.
        pace: ``fast``, ``medium`` or ``slow``, see ``[pace]`` in ``architecture.toml``.
            The loader does not check it: it is empty when the record declares none and
            holds the value as written when that is not a pace, and ``check`` reports both
            (``PACE01``, ``PACE02``).
        public: Public names the unit must define (its contract).
        depends_on: Modules of the package the unit may import.
        evaluations: Repository-relative paths of the durable evaluation files.
        unit_tests: Repository-relative paths of the implementation-coupled tests
            (the ephemeral layer, regenerated with the code).
        intent: The intent items.
        consumers: Known dependents.
        source: Path of the TOML file the unit was read from.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import load_spec, make_sample_repo

        with TemporaryDirectory() as tmp:
            spec = load_spec(make_sample_repo(Path(tmp) / "demo"))
            unit = spec.units["samplepkg.core.calc"]
            print(unit.name, unit.path, unit.pace, unit.public)
        ```
    """
    name: str
    path: str
    summary: str
    pace: str
    public: tuple[str, ...]
    depends_on: tuple[str, ...]
    evaluations: tuple[str, ...]
    unit_tests: tuple[str, ...]
    intent: tuple[IntentItem, ...]
    consumers: tuple[Consumer, ...]
    source: Path
```

### resolve_unit (from babregen.spec)

```python
def resolve_unit(spec: RegenSpec, name: str) -> Unit:
    """Find a unit by its dotted name or by a unique suffix of it.

    Args:
        spec: The loaded spec.
        name: Dotted module name (``"samplepkg.core.calc"``), or a suffix that
            identifies exactly one unit (``"core.calc"``, ``"calc"``).

    Returns:
        Unit: The matching unit.

    Raises:
        SpecError: If `name` matches no unit or more than one.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import SpecError, load_spec, make_sample_repo, resolve_unit

        with TemporaryDirectory() as tmp:
            spec = load_spec(make_sample_repo(Path(tmp) / "demo"))
            print(resolve_unit(spec, "core.calc").name)
            try:
                resolve_unit(spec, "nope")
            except SpecError as exc:
                print("SpecError:", exc)
        ```
    """
    ...
```

## Durable evaluations

`tests/test_regen_eval_measures.py`

```python
# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of the unit babregen.measures (regen/units/measures.toml).

These are characterisation tests: they pin the behaviour of the module at the release,
not a specification derived from first principles. They bind to the public contract
only (`unit_measures`, `measure_units`, `measures_table` and the properties of
`UnitMeasures`) and build every repository with `babregen.make_sample_repo`. They pin
the exact counts of coverage and specification size, the exact Markdown table, the order
of the rows, the rounding of the ratio and the error for an unknown unit.
"""

from __future__ import annotations

import dataclasses
from pathlib import Path

import pytest

from babregen import load_spec, make_sample_repo
from babregen.measures import (
    UnitMeasures,
    measure_units,
    measures_table,
    unit_measures,
)
from babregen.spec import SpecError

pytestmark = pytest.mark.regen

UNIT = "samplepkg.core.calc"
RECORD = "regen/units/core.calc.toml"
HEAD = (
    "| unit | pace | coverage | decisions | consumers | code | record "
    "| decision lines | evaluation lines | spec | ratio |"
)
RULE = "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"

# The sample repository as shipped: ten lines of code, 23 of record, 9 of decision and
# 9 of evaluation file.
SAMPLE_TABLE = (
    f"{HEAD}\n{RULE}\n"
    "| samplepkg.core.calc | fast | 1/1 | 1 | 2 | 10 | 23 | 9 | 9 | 41 | 4.1 |\n"
    "| total | - | 1/1 | 1 | 2 | 10 | 23 | 9 | 9 | 41 | 4.1 |"
)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    return make_sample_repo(tmp_path / "demo")


def _edit(root: Path, rel: str, old: str, new: str) -> None:
    path = root / rel
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


def _write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _add_item(root: Path, number: int, evaluations: str, decisions: str) -> None:
    _edit(
        root,
        RECORD,
        "[[consumers]]",
        f'[[intent]]\nid = "C-{number}"\nscope = "add"\ninvariant = "x"\n'
        f'reason = "y"\nevaluations = {evaluations}\ndecisions = {decisions}\n\n'
        "[[consumers]]",
    )


def _add_unit(root: Path, leaf: str, pace: str, code: str = "X = 1\n") -> None:
    _write(root, f"src/samplepkg/core/{leaf}.py", code)
    _write(
        root,
        f"regen/units/core.{leaf}.toml",
        f'summary = "s"\npace = "{pace}"\npublic = ["X"]\ndepends_on = []\n'
        'evaluations = []\n\n[[intent]]\nid = "I-1"\nscope = "X"\ninvariant = "i"\n'
        'reason = "r"\nevaluations = []\n',
    )


def test_the_sample_unit_has_exact_counts(repo):
    m = unit_measures(load_spec(repo), UNIT)
    assert m == UnitMeasures(
        unit=UNIT,
        pace="fast",
        intent_items=1,
        covered_items=1,
        decisions=1,
        consumers=2,
        implementation_lines=10,
        unit_record_lines=23,
        decision_lines=9,
        evaluation_lines=9,
    )
    assert m.intent_coverage == 1.0
    assert m.specification_lines == 41
    assert m.ratio == 4.1


@pytest.mark.parametrize("field", ["unit", "intent_items", "covered_items"])
def test_the_measures_of_a_unit_are_frozen(repo, field):
    m = unit_measures(load_spec(repo), UNIT)
    before = getattr(m, field)
    with pytest.raises(dataclasses.FrozenInstanceError):
        setattr(m, field, "changed")
    assert getattr(m, field) == before


def test_the_table_of_the_sample_repository_is_exact(repo):
    assert measures_table(load_spec(repo)) == SAMPLE_TABLE


def test_a_unit_is_found_by_a_unique_suffix_or_by_the_unit_object(repo):
    spec = load_spec(repo)
    full = unit_measures(spec, UNIT)
    assert unit_measures(spec, "core.calc") == full
    assert unit_measures(spec, "calc") == full
    assert unit_measures(spec, spec.units[UNIT]) == full


def test_an_unknown_unit_raises_spec_error(repo):
    with pytest.raises(SpecError):
        unit_measures(load_spec(repo), "nope")


def test_an_item_without_evaluations_is_not_covered(repo):
    _edit(repo, RECORD, 'evaluations = ["test_add"]', "evaluations = []")
    m = unit_measures(load_spec(repo), UNIT)
    assert (m.covered_items, m.intent_items, m.intent_coverage) == (0, 1, 0.0)
    assert "| 0/1 |" in measures_table(load_spec(repo))


def test_an_item_naming_an_undefined_evaluation_is_not_covered(repo):
    _edit(repo, RECORD, 'evaluations = ["test_add"]', 'evaluations = ["test_gone"]')
    m = unit_measures(load_spec(repo), UNIT)
    assert (m.covered_items, m.intent_items) == (0, 1)


def test_one_undefined_evaluation_among_defined_ones_uncovers_the_item(repo):
    _edit(repo, RECORD, 'evaluations = ["test_add"]', 'evaluations = ["test_add", "x"]')
    assert unit_measures(load_spec(repo), UNIT).covered_items == 0


def test_coverage_is_the_share_of_covered_items(repo):
    _add_item(repo, 2, '["test_add"]', '["why-add"]')
    _add_item(repo, 3, "[]", '["why-add"]')
    _add_item(repo, 4, '["test_gone"]', '["why-add"]')
    m = unit_measures(load_spec(repo), UNIT)
    assert (m.covered_items, m.intent_items) == (2, 4)
    assert m.intent_coverage == 0.5


def test_a_unit_without_intent_items_has_coverage_one(tmp_path):
    root = make_sample_repo(tmp_path / "demo")
    _write(
        root,
        RECORD,
        'summary = "s"\npace = "fast"\npublic = ["add"]\ndepends_on = []\n'
        'evaluations = ["tests/test_regen_eval_calc.py"]\n',
    )
    m = unit_measures(load_spec(root), UNIT)
    assert (m.intent_items, m.covered_items, m.intent_coverage) == (0, 0, 1.0)
    assert m.decisions == 0 and m.decision_lines == 0


def test_a_decision_cited_twice_counts_once_and_its_lines_once(repo):
    _add_item(repo, 2, '["test_add"]', '["why-add"]')
    m = unit_measures(load_spec(repo), UNIT)
    assert (m.intent_items, m.decisions, m.decision_lines) == (2, 1, 9)


def test_an_item_without_a_decision_adds_no_decision_lines(repo):
    _edit(repo, RECORD, 'decisions = ["why-add"]', "decisions = []")
    m = unit_measures(load_spec(repo), UNIT)
    assert (m.decisions, m.decision_lines) == (0, 0)
    assert m.specification_lines == m.unit_record_lines + m.evaluation_lines


def test_a_missing_implementation_counts_zero_lines_and_ratio_zero(repo):
    (repo / "src/samplepkg/core/calc.py").unlink()
    m = unit_measures(load_spec(repo), UNIT)
    assert m.implementation_lines == 0
    assert m.ratio == 0.0
    assert m.specification_lines == 41


def test_the_ratio_is_rounded_to_one_decimal(repo):
    # 41 specification lines over 6 lines of code is 6.8333.
    _edit(
        repo, "src/samplepkg/core/calc.py", "\n\n\ndef _helper():\n    return 1\n", ""
    )
    m = unit_measures(load_spec(repo), UNIT)
    assert m.implementation_lines == 6
    assert m.ratio == 6.8
    assert measures_table(load_spec(repo)).splitlines()[2].endswith("| 41 | 6.8 |")


def test_rows_run_slow_then_medium_then_fast_and_by_name(repo):
    _add_unit(repo, "zeta", "slow")
    _add_unit(repo, "alpha", "slow")
    _add_unit(repo, "mid", "medium")
    spec = load_spec(repo)
    assert [m.unit for m in measure_units(spec)] == [
        "samplepkg.core.alpha",
        "samplepkg.core.zeta",
        "samplepkg.core.mid",
        UNIT,
    ]


def test_the_total_row_sums_the_counts_and_takes_the_share_of_the_sums(repo):
    _add_unit(repo, "zeta", "slow", code="X = 1\nY = 2\n")
    table = measures_table(load_spec(repo)).splitlines()
    assert table[:2] == [HEAD, RULE]
    assert [line.split(" | ")[0] for line in table[2:]] == [
        "| samplepkg.core.zeta",
        "| samplepkg.core.calc",
        "| total",
    ]
    rows = [[c.strip() for c in line.strip("|").split("|")] for line in table[2:]]
    zeta, calc, total = rows
    assert zeta[1:6] == ["slow", "0/1", "0", "0", "2"]
    assert total[1:3] == ["-", "1/2"]
    for column in (3, 4, 5, 6, 7, 8, 9):
        assert int(total[column]) == int(zeta[column]) + int(calc[column])
    assert total[10] == f"{int(total[9]) / int(total[5]):.1f}"
```

## Consumers (must keep working)

- `src/babregen/__init__.py` (code): re-exports the four public names
- `src/babregen/commands/measures.py` (code): the command `babregen measures` prints the table
- `tests/test_regen_eval_checks.py` (test): 
- `tests/test_reports.py` (test): golden tables of the clean and the broken repository
