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

from dataclasses import dataclass, field
from pathlib import Path
from typing import Union

from babregen.scan import defined_evaluations
from babregen.spec import Decision, IntentItem, PACES, RegenSpec, Unit, resolve_unit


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


def _count_lines(path: Path) -> int:
    """Count lines in a file, returning 0 if the file does not exist."""
    try:
        return len(path.read_text(encoding="utf-8").splitlines())
    except FileNotFoundError:
        return 0


def _get_decision_lines(spec: RegenSpec, decision_ids: set[str]) -> tuple[int, int]:
    """Get the number of distinct decisions and their total lines.

    Returns:
        A tuple of (count of distinct decisions, sum of their lines).
        Missing decision records count as 0 lines.
    """
    distinct_decisions = set()
    total_lines = 0

    for dec_id in decision_ids:
        if dec_id not in spec.decisions:
            # Missing record counts as 0 lines, but we still count the citation?
            # MSR-2 says: "A cited decision without a record counts zero."
            # It implies the line count is 0, but does it count as a "decision" in the column?
            # The contract says: "decisions: Number of distinct decision records the intent items cite."
            # If it doesn't exist, is it a record? No. So we only count existing ones.
            continue

        decision = spec.decisions[dec_id]
        distinct_decisions.add(decision.id)
        total_lines += _count_lines(decision.source)

    return len(distinct_decisions), total_lines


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
    intent_items = len(unit.intent)
    covered_items = 0
    all_decision_ids: set[str] = set()

    for item in unit.intent:
        # An item is covered if it names at least one evaluation AND all named evals are defined
        if not item.evaluations:
            # "An intent item is covered if and only if it names at least one evaluation"
            continue

        all_decisions = set(item.decisions)
        if not all_decisions.issubset(all_decision_ids):
            # We need to track unique decisions across all items, but first check coverage
            pass
        
        # Check if all evaluations in this item are defined
        is_covered = True
        for eval_name in item.evaluations:
            if eval_name not in defined_evals:
                is_covered = False
                break
        
        if is_covered:
            covered_items += 1
        
        all_decision_ids.update(item.decisions)

    # Get decision lines
    decision_count, decision_lines = _get_decision_lines(spec, all_decision_ids)

    # Count implementation lines
    impl_path = spec.root / unit.path
    implementation_lines = _count_lines(impl_path)

    # Count evaluation lines
    evaluation_lines = 0
    for eval_path in unit.evaluations:
        full_path = spec.root / eval_path
        evaluation_lines += _count_lines(full_path)

    # Count unit record lines
    unit_record_lines = _count_lines(unit.source)

    return UnitMeasures(
        unit=unit.name,
        pace=unit.pace,
        intent_items=intent_items,
        covered_items=covered_items,
        decisions=decision_count,
        consumers=len(unit.consumers),
        implementation_lines=implementation_lines,
        unit_record_lines=unit_record_lines,
        decision_lines=decision_lines,
        evaluation_lines=evaluation_lines,
    )


def _pace_sort_key(measure: UnitMeasures) -> tuple[int, str]:
    """Generate a sort key for measures ordered by pace (slow to fast) then name."""
    pace_order = {"slow": 0, "medium": 1, "fast": 2}
    pace_val = measure.pace if measure.pace in pace_order else 3
    return (pace_val, measure.unit)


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
    measures = [unit_measures(spec, unit) for unit in spec.units.values()]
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

    # Header
    header = "| unit | pace | coverage | decisions | consumers | code | record | decision lines | evaluation lines | spec | ratio |"
    rule = "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"

    lines = [header, rule]

    # Accumulators for total
    total_intent_items = 0
    total_covered_items = 0
    total_decisions = 0
    total_consumers = 0
    total_impl_lines = 0
    total_unit_record_lines = 0
    total_decision_lines = 0
    total_evaluation_lines = 0

    for m in rows:
        coverage_str = f"{m.covered_items}/{m.intent_items}"
        line = (
            f"| {m.unit} | {m.pace} | {coverage_str} | "
            f"{m.decisions} | {m.consumers} | {m.implementation_lines} | "
            f"{m.unit_record_lines} | {m.decision_lines} | {m.evaluation_lines} | "
            f"{m.specification_lines} | {m.ratio:.1f} |"
        )
        lines.append(line)

        # Accumulate sums
        total_intent_items += m.intent_items
        total_covered_items += m.covered_items
        total_decisions += m.decisions
        total_consumers += m.consumers
        total_impl_lines += m.implementation_lines
        total_unit_record_lines += m.unit_record_lines
        total_decision_lines += m.decision_lines
        total_evaluation_lines += m.evaluation_lines

    # Total row
    total_spec = (
        total_unit_record_lines + total_decision_lines + total_evaluation_lines
    )
    
    if total_impl_lines == 0:
        total_ratio = 0.0
    else:
        total_ratio = round(total_spec / total_impl_lines, 1)

    total_coverage_str = f"{total_covered_items}/{total_intent_items}"
    
    total_line = (
        "| total | - | "
        f"{total_coverage_str} | {total_decisions} | {total_consumers} | "
        f"{total_impl_lines} | {total_unit_record_lines} | {total_decision_lines} | "
        f"{total_evaluation_lines} | {total_spec} | {total_ratio:.1f} |"
    )
    lines.append(total_line)

    return "\n".join(lines)
