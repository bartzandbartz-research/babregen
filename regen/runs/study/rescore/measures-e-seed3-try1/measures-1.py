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

import dataclasses
from pathlib import Path
from typing import TYPE_CHECKING

from babregen.scan import defined_evaluations
from babregen.spec import Decision, IntentItem, PACES, RegenSpec, Unit, resolve_unit

if TYPE_CHECKING:
    pass


@dataclasses.dataclass(frozen=True)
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
        if self.intent_items == 0:
            return 1.0
        return self.covered_items / self.intent_items

    @property
    def specification_lines(self) -> int:
        """int: Unit record, decision records and evaluation files together."""
        return self.unit_record_lines + self.decision_lines + self.evaluation_lines

    @property
    def ratio(self) -> float:
        """float: Specification lines per line of implementation (0.0 without code)."""
        if self.implementation_lines == 0:
            return 0.0
        return round(self.specification_lines / self.implementation_lines, 1)


def _count_lines(path: Path | str) -> int:
    """Count lines in a file, returning 0 if the file does not exist or is unreadable."""
    try:
        p = Path(path) if isinstance(path, str) else path
        return len(p.read_text(encoding="utf-8").splitlines())
    except (OSError, UnicodeDecodeError):
        return 0


def _is_covered(item: IntentItem, defined_evals: dict[str, tuple[str, int]]) -> bool:
    """Check if an intent item is covered.

    An item is covered if it names at least one evaluation and every named evaluation
    exists in the unit's defined evaluations.
    """
    if not item.evaluations:
        return False
    return all(eval_name in defined_evals for eval_name in item.evaluations)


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
    if isinstance(name, Unit):
        unit = name
    else:
        unit = resolve_unit(spec, name)

    # Get defined evaluations for this unit
    defined_evals = defined_evaluations(spec.root, unit)

    # Count covered items and collect decision IDs
    covered_count = 0
    decision_ids: set[str] = set()

    for item in unit.intent:
        if _is_covered(item, defined_evals):
            covered_count += 1
        decision_ids.update(item.decisions)

    # Count lines for unit record
    unit_record_lines = _count_lines(unit.source)

    # Count lines for decision records (each unique ID once)
    decision_lines = 0
    for dec_id in decision_ids:
        if dec_id in spec.decisions:
            decision_path = spec.decisions[dec_id].source
            decision_lines += _count_lines(decision_path)

    # Count lines for evaluation files
    evaluation_lines = 0
    for eval_path in unit.evaluations:
        # Resolve path relative to spec root
        full_path = spec.root / eval_path
        evaluation_lines += _count_lines(full_path)

    # Count implementation lines
    impl_path = spec.root / unit.path
    implementation_lines = _count_lines(impl_path)

    return UnitMeasures(
        unit=unit.name,
        pace=unit.pace,
        intent_items=len(unit.intent),
        covered_items=covered_count,
        decisions=len(decision_ids),
        consumers=len(unit.consumers),
        implementation_lines=implementation_lines,
        unit_record_lines=unit_record_lines,
        decision_lines=decision_lines,
        evaluation_lines=evaluation_lines,
    )


def _pace_sort_key(measure: UnitMeasures) -> tuple[int, str]:
    """Generate a sort key for ordering units by pace and name.

    Order: slow, medium, fast, then invalid/empty pace, then by name.
    """
    pace_order = {"slow": 0, "medium": 1, "fast": 2}
    pace_val = measure.pace
    if pace_val in pace_order:
        return (pace_order[pace_val], measure.unit)
    # Invalid or empty pace comes last, sorted by name within that group
    return (3, measure.unit)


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
    measures = [unit_measures(spec, unit_name) for unit_name in spec.units]
    return sorted(measures, key=_pace_sort_key)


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

    # Header and separator
    header = "| unit | pace | coverage | decisions | consumers | code | record | decision lines | evaluation lines | spec | ratio |"
    separator = "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"

    # Calculate totals
    total_intent_items = 0
    total_covered_items = 0
    total_decisions = 0
    total_consumers = 0
    total_impl_lines = 0
    total_unit_record_lines = 0
    total_decision_lines = 0
    total_evaluation_lines = 0

    lines: list[str] = [header, separator]

    for m in rows:
        total_intent_items += m.intent_items
        total_covered_items += m.covered_items
        total_decisions += m.decisions
        total_consumers += m.consumers
        total_impl_lines += m.implementation_lines
        total_unit_record_lines += m.unit_record_lines
        total_decision_lines += m.decision_lines
        total_evaluation_lines += m.evaluation_lines

        coverage_str = f"{m.covered_items}/{m.intent_items}"
        spec_lines = m.specification_lines
        ratio_str = f"{m.ratio:.1f}"

        row = (
            f"| {m.unit} | {m.pace} | {coverage_str} | {m.decisions} | "
            f"{m.consumers} | {m.implementation_lines} | {m.unit_record_lines} | "
            f"{m.decision_lines} | {m.evaluation_lines} | {spec_lines} | {ratio_str} |"
        )
        lines.append(row)

    # Total row
    total_spec_lines = total_unit_record_lines + total_decision_lines + total_evaluation_lines
    if total_impl_lines == 0:
        total_ratio = 0.0
    else:
        total_ratio = round(total_spec_lines / total_impl_lines, 1)

    total_coverage_str = f"{total_covered_items}/{total_intent_items}"
    total_row = (
        f"| total | - | {total_coverage_str} | {total_decisions} | "
        f"{total_consumers} | {total_impl_lines} | {total_unit_record_lines} | "
        f"{total_decision_lines} | {total_evaluation_lines} | {total_spec_lines} | "
        f"{total_ratio:.1f} |"
    )
    lines.append(total_row)

    return "\n".join(lines)
