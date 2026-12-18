# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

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

from __future__ import annotations

from collections.abc import Container, Iterable
from dataclasses import asdict, dataclass
from pathlib import Path

from babregen.scan import defined_evaluations
from babregen.spec import PACES, Decision, IntentItem, RegenSpec, Unit, resolve_unit

__all__ = [
    "FORMAT",
    "UnitMeasures",
    "measure_units",
    "measures_document",
    "measures_table",
    "unit_measures",
]

FORMAT = 1
"""The number of the JSON format of `measures_document`."""

_HEADER = (
    "unit",
    "pace",
    "coverage",
    "decisions",
    "consumers",
    "code",
    "record",
    "decision lines",
    "evaluation lines",
    "spec",
    "ratio",
)  # the columns of the table of `measures_table`

_PACE_ORDER = {pace: rank for rank, pace in enumerate(reversed(PACES))}  # slow first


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
        return self.covered_items / self.intent_items if self.intent_items else 1.0

    @property
    def specification_lines(self) -> int:
        """int: Unit record, decision records and evaluation files together."""
        return self.unit_record_lines + self.decision_lines + self.evaluation_lines

    @property
    def ratio(self) -> float:
        """float: Specification lines per line of implementation (0.0 without code)."""
        if not self.implementation_lines:
            return 0.0
        return round(self.specification_lines / self.implementation_lines, 1)


def _lines(path: Path) -> int:
    if not path.is_file():
        return 0
    with path.open(encoding="utf-8") as handle:
        return sum(1 for _ in handle)


def _is_covered(item: IntentItem, defined: Container[str]) -> bool:
    """Whether the item names an evaluation and every evaluation it names is defined."""
    return bool(item.evaluations) and all(e in defined for e in item.evaluations)


def _decision_lines(decision: Decision) -> int:
    """The lines of the file a decision record was read from.

    The helper exists for its annotation: `Decision` is in `depends_on` so that a rebuild
    sees the type whose `source` it reads, and `check` (COMPACT04) wants every entry
    imported, which a type that is only read through an attribute is not.
    """
    return _lines(decision.source)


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
    unit = name if isinstance(name, Unit) else resolve_unit(spec, name)
    root = spec.root
    defined = defined_evaluations(root, unit)
    covered = sum(_is_covered(item, defined) for item in unit.intent)
    cited = {d for item in unit.intent for d in item.decisions}
    return UnitMeasures(
        unit=unit.name,
        pace=unit.pace,
        intent_items=len(unit.intent),
        covered_items=covered,
        decisions=len(cited),
        consumers=len(unit.consumers),
        implementation_lines=_lines(root / unit.path),
        unit_record_lines=_lines(unit.source),
        decision_lines=sum(
            _decision_lines(spec.decisions[d])
            for d in sorted(cited)
            if d in spec.decisions
        ),
        evaluation_lines=sum(_lines(root / rel) for rel in unit.evaluations),
    )


def _total_measures(rows: Iterable[UnitMeasures]) -> UnitMeasures:
    """Add the measures of several units into one row named ``total``.

    Args:
        rows: The measures of the units, for example from `unit_measures`.

    Returns:
        UnitMeasures: The sums of every count under the unit name ``total``. Its
            `UnitMeasures.intent_coverage` and `UnitMeasures.ratio` are the shares of
            the sums, not the mean of the shares.
    """
    rows = list(rows)
    return UnitMeasures(
        unit="total",
        pace="-",
        intent_items=sum(m.intent_items for m in rows),
        covered_items=sum(m.covered_items for m in rows),
        decisions=sum(m.decisions for m in rows),
        consumers=sum(m.consumers for m in rows),
        implementation_lines=sum(m.implementation_lines for m in rows),
        unit_record_lines=sum(m.unit_record_lines for m in rows),
        decision_lines=sum(m.decision_lines for m in rows),
        evaluation_lines=sum(m.evaluation_lines for m in rows),
    )


def measure_units(spec: RegenSpec) -> list[UnitMeasures]:
    """The measures of every unit, the rows of ``babregen check --measures``.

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
    units = sorted(
        spec.units.values(),
        key=lambda unit: (_PACE_ORDER.get(unit.pace, len(_PACE_ORDER)), unit.name),
    )
    return [unit_measures(spec, unit) for unit in units]


def _measure_cells(measures: UnitMeasures) -> tuple[str, ...]:
    """The cells of one row of the measures table, as ``babregen check --measures`` prints them.

    Args:
        measures: One unit from `unit_measures`, or the sum from `_total_measures`.

    Returns:
        tuple[str, ...]: Unit, pace, coverage, decisions, consumers, code, record,
            decision lines, evaluation lines, spec and ratio, all as text.
    """
    return (
        measures.unit,
        measures.pace or "none",
        f"{measures.covered_items}/{measures.intent_items}",
        str(measures.decisions),
        str(measures.consumers),
        str(measures.implementation_lines),
        str(measures.unit_record_lines),
        str(measures.decision_lines),
        str(measures.evaluation_lines),
        str(measures.specification_lines),
        f"{measures.ratio:.1f}",
    )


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
    rows = measure_units(spec)
    head = "| " + " | ".join(_HEADER) + " |"
    lines = [head, "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for row in [*rows, _total_measures(rows)]:
        lines.append("| " + " | ".join(_measure_cells(row)) + " |")
    return "\n".join(lines)


def _measure_object(measures: UnitMeasures) -> dict[str, object]:
    """Every value of `UnitMeasures`, the fields and the three derived ones, by name."""
    return {
        **asdict(measures),
        "intent_coverage": measures.intent_coverage,
        "specification_lines": measures.specification_lines,
        "ratio": measures.ratio,
    }


def measures_document(spec: RegenSpec) -> dict[str, object]:
    """The measures of every unit as the document of ``babregen check --measures --format json``.

    Args:
        spec: The loaded spec.

    Returns:
        dict[str, object]: ``format`` (the integer `FORMAT`), ``units`` (one object for
            each unit, in the order of `measure_units`) and ``total``. Each object has
            the keys ``unit``, ``pace`` (``""`` if the record declares none), the
            counts ``intent_items``, ``covered_items``, ``decisions``, ``consumers``,
            ``implementation_lines``, ``unit_record_lines``, ``decision_lines`` and
            ``evaluation_lines``, and the derived values ``intent_coverage`` (a number
            from 0 to 1), ``specification_lines`` and ``ratio``. The object ``total``
            has the unit name ``total``, the pace None, the sums of the counts and the
            shares of the sums. ``table`` holds the table of `measures_table` as data:
            ``header`` (the names of the columns) and ``rows`` (the cells as that table
            prints them, one row for each unit and the row ``total``).

    Examples:
        ```{python}
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import load_spec, make_sample_repo
        from babregen.measures import measures_document

        with TemporaryDirectory() as tmp:
            spec = load_spec(make_sample_repo(Path(tmp) / "demo"))
            document = measures_document(spec)
            print(list(document), json.dumps(document["total"]))
        ```
    """
    rows = measure_units(spec)
    total = _measure_object(_total_measures(rows))
    total["pace"] = None
    return {
        "format": FORMAT,
        "units": [_measure_object(row) for row in rows],
        "total": total,
        "table": {
            "header": list(_HEADER),
            "rows": [
                list(_measure_cells(row)) for row in [*rows, _total_measures(rows)]
            ],
        },
    }
