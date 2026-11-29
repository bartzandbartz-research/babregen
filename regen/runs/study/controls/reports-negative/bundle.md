# Regeneration bundle: babregen.reports

Write `src/babregen/reports.py` from scratch. You do not get the current implementation. Keep every public name and signature of the contract below, satisfy every intent item, and import nothing outside `depends_on`.

## Purpose

Fowler's deletion test of one unit, as a Markdown report and a verdict. The report lists the blast radius (declared consumers and every file that references the unit), the intent items with their evaluation and decision counts, and a verdict. `babregen deletion-test` prints the report and exits 1 unless the verdict is regenerable, so the Markdown is a stability contract.

Pace: slow (durable evaluations (pytest -m regen), golden tests, and a decision record).

## Architecture (compilation target)

- `reports` may import from: checks, scan, spec
- this unit may import: from babregen.checks: Finding, check_unit; from babregen.scan: spec_importers; from babregen.spec: Consumer, IntentItem, RegenSpec, Unit, resolve_unit
- convention: Python >= 3.13, uv only, black/isort/ruff blocking and ty reported, SPDX header AGPL-3.0-or-later
- convention: standard library only: [project].dependencies stays empty (make guard, no-runtime-deps)
- convention: the tool never imports the modules it describes; it reads source with ast
- convention: the behaviour-stability contract of ADR 0001 decision 10 (check IDs and levels, line format and summary lines, exit codes, schema, the rule accept/1, the Markdown of deletion-test and measures, the bytes of the context bundle) changes only deliberately, with a breaking-change commit and a CHANGELOG entry
- convention: Google-style docstrings, every public symbol has a live ```{python} Examples block on make_sample_repo (quartodoc)
- convention: the local driver is non-deterministic and never runs in make guard; babregen score and mutate are deterministic but slow
- open choice: internal helper decomposition and private names
- open choice: wording of docstrings and of messages that no test pins

## Intent

### RPT-1

- scope: deletion_test
- invariant: The Markdown of the report has a fixed layout: the heading `# Deletion test: <unit>`, the line ``File `<path>`, pace <pace>.`` (`none declared` without a pace), the sections `## Blast radius` (a table with the columns consumer, kind, declared and note) and `## Knowledge outside the implementation` (a table with the columns intent, evaluations and decisions), an optional `## Gaps` section and the verdict line. Rows of the blast radius are sorted by reference. The text has no trailing newline and is identical for identical input.
- reason: Documentation, the golden files and downstream tools read the report as text, and `babregen deletion-test` prints it unchanged. A changed layout is a breaking change.
- checked by: test_the_unmodified_sample_repository_gives_the_golden_report, test_a_repository_with_a_hidden_consumer_gives_the_golden_report, test_the_report_has_no_trailing_newline_and_is_repeatable, test_a_declared_external_consumer_is_listed_and_does_not_block

### RPT-2

- scope: deletion_test
- invariant: The blast radius is the union of the declared consumers and the files that import the unit. A declared consumer is listed even when it no longer imports the unit. An undeclared importer is listed with kind `test` below `tests/` and `code` elsewhere and with declared `NO`, unless it is an evaluation or a unit test of the unit. The evaluations of the unit carry the note `evaluation`.
- reason: The blast radius shows what breaks when the unit is deleted and regenerated. A missed or mislabelled dependent hides the real size of the change.
- checked by: test_an_undeclared_consumer_is_a_gap_and_the_verdict_names_their_number, test_an_undeclared_test_file_is_listed_with_kind_test_and_declared_no, test_a_declared_consumer_that_no_longer_imports_the_unit_still_counts

### RPT-3

- scope: deletion_test
- invariant: The verdict is regenerable exactly when the unit check reports no finding of level error. The gaps are those error findings, in the order of the unit check, and the `## Gaps` section lists them as `- <id>: <message>`. The verdict line is `Verdict: regenerable. <n> intent items, all evaluated; <m> dependents, all declared.` without gaps and `Verdict: NOT regenerable yet (<k> gaps).` with them. Findings of lower levels do not change the verdict.
- reason: `babregen deletion-test` takes its exit code from the verdict, and the release is gated on it. A verdict that disagrees with the unit check lets an incomplete unit pass.
- checked by: test_the_verdict_line_of_a_regenerable_unit_counts_intent_and_dependents, test_an_undeclared_consumer_is_a_gap_and_the_verdict_names_their_number, test_a_missing_pace_is_a_gap_and_is_named_in_the_header, test_an_intent_item_without_evaluation_shows_zero_and_is_a_gap, test_the_gaps_section_lists_exactly_the_gaps_of_the_result

### RPT-4

- scope: DeletionResult, deletion_test
- invariant: `deletion_test` returns a frozen `DeletionResult` with the fields `markdown` (the report), `regenerable` (a bool) and `gaps` (a tuple of `Finding`, empty exactly when `regenerable` is True). The unit is resolved with `resolve_unit`: the full dotted name or its unique suffix gives the same result, and an unknown unit raises `SpecError`.
- reason: Callers read the verdict and the gaps from the result instead of parsing the Markdown, and the command line maps an unknown unit to its own exit code.
- checked by: test_the_result_of_a_regenerable_unit_has_its_three_fields, test_the_result_is_frozen, test_the_unit_is_found_by_its_unique_suffix, test_an_unknown_unit_raises_a_spec_error_naming_it

### RPT-5

- scope: deletion_test
- invariant: The table of intent items has one row per item in record order, with the number of its evaluations and its decision ids joined by `, `, or `-` when it has none.
- reason: The table shows which knowledge outside the implementation backs every requirement, and a zero or a dash is the visible sign of a missing evaluation or provenance.
- checked by: test_an_intent_item_without_evaluation_shows_zero_and_is_a_gap, test_an_intent_item_without_decisions_shows_a_dash

## Provenance

### reports-provenance: Provenance of babregen.reports

- status: active, date 2026-11-26, approved by Thomas Bartz-Beielstein, 2026-11-26
- driver: Reports generated during the babregen development.
- decision: Keep the format.
- evidence: file:src/babregen/reports.py

## Public contract (signatures and docstrings, no bodies)

```python
"""The deletion test of one unit, as a Markdown report and a verdict.

The Markdown of the report is a stability contract. ``deletion-test`` exits 1 unless the
verdict of `deletion_test` is regenerable, which is the line ``Verdict: regenerable`` of
the report. The table of all units is `babregen.measures.measures_table`.
"""


@dataclass(frozen=True)
class DeletionResult:
    """The outcome of the deletion test of one unit.

    Attributes:
        markdown: The report, exactly what ``babregen deletion-test`` prints.
        regenerable: True if the verdict is "regenerable": every intent item has an
            evaluation, every dependent is declared and the unit check reports no error.
        gaps: The error findings of the unit check that stop the unit from being
            regenerable; empty exactly when `regenerable` is True.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import deletion_test, load_spec, make_sample_repo

        with TemporaryDirectory() as tmp:
            spec = load_spec(make_sample_repo(Path(tmp) / "demo"))
            result = deletion_test(spec, "core.calc")
            print(result.regenerable, len(result.gaps))
        ```
    """
    markdown: str
    regenerable: bool
    gaps: tuple[Finding, ...] = ...


def deletion_test(spec: RegenSpec, name: str) -> DeletionResult:
    """Fowler's deletion test for one unit: the report and the verdict.

    The report lists the blast radius (declared consumers plus every file that
    references the unit, operational and human dependents included), the intent items
    with their evaluation and provenance coverage, and a verdict. The verdict is
    "regenerable" only if every intent item has an evaluation, every dependent is
    declared and the unit check reports no error.

    Args:
        spec: The loaded spec.
        name: Dotted module name, or its unique suffix (``"forecasting.level"``).

    Returns:
        DeletionResult: The Markdown report, the verdict as a bool and the gaps behind
            it.

    Raises:
        SpecError: If `name` matches no unit or more than one.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import deletion_test, load_spec, make_sample_repo

        with TemporaryDirectory() as tmp:
            spec = load_spec(make_sample_repo(Path(tmp) / "demo"))
            result = deletion_test(spec, "core.calc")
            print(result.markdown)
            print(result.regenerable, result.gaps)
        ```
    """
    ...
```

## Contracts of dependencies

### Finding (from babregen.checks)

```python
@dataclass(frozen=True)
class Finding:
    """One result of a check.

    Attributes:
        level: ``"error"`` (fails the check) or ``"warning"``.
        id: Stable ID, named after a primitive, for example ``"COMPILE02"``. The levels
            and conditions are in `babregen.checks.CHECKS`.
        path: Repository-relative POSIX path of the file the finding is about: a record,
            a source file, an evaluation file or a run record.
        line: 1-based line in `path`, or None when the check cannot tell.
        message: What is wrong and, where possible, how to fix it. It names the unit
            where `path` does not.
        suggestion: A similar valid name when the finding is about a name that matches
            nothing (``EVAL03``, ``PROV01``, ``PROV02``, ``COMPILE06``, ``COMPILE08``)
            and a close one exists, else None.

    All six fields take part in equality.

    Examples:
        ```{python}
        from babregen import Finding

        finding = Finding(
            "error", "COMPILE02", "src/samplepkg/core/bad.py", 1, "forbidden import"
        )
        print(finding.format())
        ```
    """
    level: str
    id: str
    path: str
    line: int | None
    message: str
    suggestion: str | None = ...

    def format(self) -> str:
        """Render the finding as one line for a terminal.

        Returns:
            str: ``{path}:{line}: {level} {id} {message}``, or
                ``{path}: {level} {id} {message}`` when `line` is None. The level is
                lower case and nothing is padded. A finding with a suggestion ends with
                ``; a similar name exists: 'X'``.

        Examples:
            ```{python}
            from babregen import Finding

            print(Finding("warning", "COMPACT04", "regen/units/u.toml", 3, "unused").format())
            print(Finding("warning", "COMPACT04", "regen/units/u.toml", None, "unused").format())
            ```
        """
        ...
```

### check_unit (from babregen.checks)

```python
def check_unit(spec: RegenSpec, unit: Unit) -> list[Finding]:
    """Check one unit against its implementation, its evaluations and its consumers.

    Args:
        spec: The loaded spec.
        unit: The unit to check.

    Returns:
        list[Finding]: ``INTENT01``/``INTENT02`` (intent), ``PACE01``, ``PACE02`` and
            ``PACE04`` (pace), ``COMPILE01`` and ``COMPILE05``–``COMPILE08`` (implementation,
            contract and dependencies), ``EVAL01``–``EVAL05`` (evaluations), ``PROV01``/``PROV07``
            (decisions the intent cites), ``DELETE01``–``DELETE03`` (consumers), plus
            the warnings ``COMPACT04``, ``COMPACT05``, ``COMPACT07``, and ``PROV08``/
            ``PROV09`` when the newest archived run under ``regen/runs/`` judged another
            bundle or module than the current one. ``INTENT02`` and ``EVAL03`` read the
            evaluations from `babregen.scan.defined_evaluations`, the definition that
            ``babregen measures`` uses for coverage. A module that is missing
            (``COMPILE05``) or does not parse (``COMPILE01``, which `check_architecture`
            reports too) ends the check of the unit after the checks of its record (pace,
            intent, coverage).

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import check_unit, load_spec, make_sample_repo

        with TemporaryDirectory() as tmp:
            root = make_sample_repo(Path(tmp) / "demo")
            spec = load_spec(root)
            unit = spec.units["samplepkg.core.calc"]
            print(check_unit(spec, unit))
            (root / "scripts").mkdir()
            (root / "scripts/use_it.py").write_text("from samplepkg.core import calc\\n")
            for finding in check_unit(spec, unit):
                print(finding.format())
        ```
    """
    ...
```

### spec_importers (from babregen.scan)

```python
def spec_importers(spec: RegenSpec, unit: Unit) -> list[str]:
    """`find_importers` with the scan settings of the spec's architecture."""
    ...
```

### Consumer (from babregen.spec)

```python
@dataclass(frozen=True)
class Consumer:
    """Something that depends on a unit and would notice its deletion.

    Attributes:
        ref: A repository-relative path, or for ``external`` a free text (written
            ``<repo>:<path>`` for a file of a downstream repository).
        kind: ``code``, ``test`` or ``doc`` (a file of this repository) or
            ``external`` (anything else: a downstream file, a scheduled run, a person).
            Only the first three are checked against the tree.
        note: What the consumer relies on.

    Examples:
        ```{python}
        from babregen import Consumer

        consumer = Consumer(ref="src/samplepkg/app/main.py", kind="code", note="sums values")
        print(consumer.ref, consumer.kind)
        ```
    """
    ref: str
    kind: str
    note: str = ...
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

`tests/test_regen_eval_reports.py`

```python
# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of the unit babregen.reports (regen/units/reports.toml).

These are characterisation tests: they pin the behaviour of the module at the release
0.15 and make no claim that it is the only correct one. They bind to the public contract
(`deletion_test` and `DeletionResult`) and build every repository with
`babregen.make_sample_repo`. They fix the exact Markdown of the report on the
unmodified sample repository and on modified ones, the fields of the result and the
verdict line. The Markdown of the unmodified and of the broken sample repository is read
from the golden files of the test suite.
"""

from __future__ import annotations

import dataclasses
from pathlib import Path

import pytest

from babregen import load_spec, make_sample_repo
from babregen.reports import DeletionResult, deletion_test
from babregen.spec import SpecError

pytestmark = pytest.mark.regen

UNIT = "samplepkg.core.calc"
RECORD = "regen/units/core.calc.toml"
GOLDEN = Path(__file__).parent / "golden"

HEAD = """\
# Deletion test: samplepkg.core.calc

File `src/samplepkg/core/calc.py`, pace {pace}.

## Blast radius

| consumer | kind | declared | note |
|---|---|---|---|
"""
CALL_ROWS = """\
| `docs/guide.qmd` | doc | yes | teaches add |
"""
MAIN_ROW = "| `src/samplepkg/app/main.py` | code | yes | sums values with add |\n"
EVAL_ROW = "| `tests/test_regen_eval_calc.py` | test | yes | evaluation |\n"
KNOWLEDGE = """
## Knowledge outside the implementation

| intent | evaluations | decisions |
|---|---|---|
"""


@pytest.fixture
def repo(tmp_path):
    return make_sample_repo(tmp_path / "repo")


def report(root: Path, name: str = UNIT) -> DeletionResult:
    return deletion_test(load_spec(root), name)


def edit_record(root: Path, old: str, new: str) -> None:
    path = root / RECORD
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new), encoding="utf-8")


def test_the_unmodified_sample_repository_gives_the_golden_report(repo):
    expected = (GOLDEN / "clean-deletion-test.txt").read_text(encoding="utf-8")
    assert report(repo).markdown + "\n" == expected


def test_a_repository_with_a_hidden_consumer_gives_the_golden_report(repo):
    (repo / "src/samplepkg/core").joinpath("bad.py").write_text(
        "from samplepkg.app import main\n", encoding="utf-8"
    )
    (repo / "scripts").mkdir(exist_ok=True)
    (repo / "scripts/use_it.py").write_text(
        "from samplepkg.core import calc\n", encoding="utf-8"
    )
    (repo / "docs/guide.qmd").write_text("nothing here\n", encoding="utf-8")
    expected = (GOLDEN / "broken-deletion-test.txt").read_text(encoding="utf-8")
    assert report(repo).markdown + "\n" == expected


def test_the_result_of_a_regenerable_unit_has_its_three_fields(repo):
    result = report(repo)
    assert isinstance(result, DeletionResult)
    assert [f.name for f in dataclasses.fields(result)] == [
        "markdown",
        "regenerable",
        "gaps",
    ]
    assert isinstance(result.markdown, str)
    assert result.regenerable is True
    assert result.gaps == ()


def test_the_result_is_frozen(repo):
    result = report(repo)
    with pytest.raises(dataclasses.FrozenInstanceError):
        result.regenerable = False  # type: ignore[misc]


def test_the_report_has_no_trailing_newline_and_is_repeatable(repo):
    first = report(repo).markdown
    assert not first.endswith("\n")
    assert first.splitlines()[-1].startswith("Verdict: ")
    assert report(repo).markdown == first


def test_the_verdict_line_of_a_regenerable_unit_counts_intent_and_dependents(repo):
    last = report(repo).markdown.splitlines()[-1]
    assert last == (
        "Verdict: regenerable. 1 intent items, all evaluated; 3 dependents, all declared."
    )


def test_the_unit_is_found_by_its_unique_suffix(repo):
    full = report(repo, UNIT)
    assert report(repo, "core.calc") == full
    assert report(repo, "calc") == full


def test_an_unknown_unit_raises_a_spec_error_naming_it(repo):
    with pytest.raises(SpecError, match="unknown unit"):
        report(repo, "nope")


def test_an_undeclared_consumer_is_a_gap_and_the_verdict_names_their_number(repo):
    (repo / "scripts").mkdir()
    (repo / "scripts/use_it.py").write_text(
        "from samplepkg.core.calc import add\n", encoding="utf-8"
    )
    result = report(repo)
    assert result.regenerable is False
    assert len(result.gaps) == 1
    gap = result.gaps[0]
    assert type(gap).__name__ == "Finding"
    assert (gap.id, gap.level) == ("DELETE01", "error")
    assert gap.message == (
        "scripts/use_it.py depends on the unit but is not a declared consumer"
    )
    expected = (
        HEAD.format(pace="fast")
        + CALL_ROWS
        + "| `scripts/use_it.py` | code | NO |  |\n"
        + MAIN_ROW
        + EVAL_ROW
        + KNOWLEDGE
        + "| C-1 | 1 | why-add |\n"
        + "\n## Gaps\n\n"
        + "- DELETE01: scripts/use_it.py depends on the unit but is not a declared "
        + "consumer\n\n"
        + "Verdict: NOT regenerable yet (1 gaps)."
    )
    assert result.markdown == expected


def test_an_undeclared_test_file_is_listed_with_kind_test_and_declared_no(repo):
    (repo / "tests/test_uses_calc.py").write_text(
        "from samplepkg.core.calc import add\n", encoding="utf-8"
    )
    result = report(repo)
    assert "| `tests/test_uses_calc.py` | test | NO |  |\n" in result.markdown
    assert [f.id for f in result.gaps] == ["DELETE01"]


def test_a_declared_external_consumer_is_listed_and_does_not_block(repo):
    with (repo / RECORD).open("a", encoding="utf-8") as fh:
        fh.write(
            '\n[[consumers]]\nref = "downstream:src/use.py"\nkind = "external"\n'
            'note = "reads add"\n'
        )
    result = report(repo)
    expected = (
        HEAD.format(pace="fast")
        + CALL_ROWS
        + "| `downstream:src/use.py` | external | yes | reads add |\n"
        + MAIN_ROW
        + EVAL_ROW
        + KNOWLEDGE
        + "| C-1 | 1 | why-add |\n"
        + "\n"
        + "Verdict: regenerable. 1 intent items, all evaluated; "
        + "4 dependents, all declared."
    )
    assert result.markdown == expected
    assert result.regenerable and result.gaps == ()


def test_a_declared_consumer_that_no_longer_imports_the_unit_still_counts(repo):
    (repo / "src/samplepkg/app/main.py").write_text("print(3)\n", encoding="utf-8")
    result = report(repo)
    assert MAIN_ROW in result.markdown
    assert result.regenerable is True
    assert result.markdown.splitlines()[-1].endswith("3 dependents, all declared.")


def test_a_missing_pace_is_a_gap_and_is_named_in_the_header(repo):
    edit_record(repo, 'pace = "fast"\n', "")
    result = report(repo)
    assert "File `src/samplepkg/core/calc.py`, pace none declared." in result.markdown
    assert result.regenerable is False
    assert [f.id for f in result.gaps] == ["PACE01"]
    assert result.markdown.endswith(
        "\n## Gaps\n\n"
        "- PACE01: declares no pace (fast, medium or slow)\n\n"
        "Verdict: NOT regenerable yet (1 gaps)."
    )


def test_an_intent_item_without_evaluation_shows_zero_and_is_a_gap(repo):
    edit_record(repo, 'evaluations = ["test_add"]\n', "evaluations = []\n")
    result = report(repo)
    assert "| C-1 | 0 | why-add |\n" in result.markdown
    assert result.regenerable is False
    assert result.gaps
    assert all(f.level == "error" for f in result.gaps)
    assert result.markdown.splitlines()[-1] == (
        f"Verdict: NOT regenerable yet ({len(result.gaps)} gaps)."
    )


def test_an_intent_item_without_decisions_shows_a_dash(repo):
    edit_record(repo, 'decisions = ["why-add"]\n', "")
    result = report(repo)
    assert "| C-1 | 1 | - |\n" in result.markdown


def test_the_gaps_section_lists_exactly_the_gaps_of_the_result(repo):
    edit_record(repo, 'pace = "fast"\n', "")
    (repo / "scripts").mkdir()
    (repo / "scripts/use_it.py").write_text(
        "from samplepkg.core.calc import add\n", encoding="utf-8"
    )
    result = report(repo)
    assert len(result.gaps) == 2
    section = result.markdown.split("## Gaps\n\n", 1)[1]
    listed = section.split("\n\nVerdict: ", 1)[0].splitlines()
    assert listed == [f"- {f.id}: {f.message}" for f in result.gaps]
    assert result.markdown.endswith("Verdict: NOT regenerable yet (2 gaps).")
```

## Consumers (must keep working)

- `src/babregen/__init__.py` (code): re-exports DeletionResult and deletion_test
- `src/babregen/commands/deletion_test.py` (code): the deletion-test command prints the report and exits by the verdict
- `tests/test_regen_eval_checks.py` (test): asserts on `deletion_test`
