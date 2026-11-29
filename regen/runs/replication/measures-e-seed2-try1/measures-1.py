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

import ast
from dataclasses import dataclass, field
from pathlib import Path

from babregen.scan import defined_evaluations
from babregen.spec import PACES, RegenSpec, SpecError, Unit, resolve_unit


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


def _resolve_decision_lines(spec: RegenSpec, intent_items: tuple) -> tuple[int, set[str]]:
    """Resolve decision lines and distinct decision IDs from intent items.

    Returns:
        A tuple of (total_lines, set_of_decision_ids).
    """
    seen_ids: set[str] = set()
    total_lines = 0

    for item in intent_items:
        if not hasattr(item, "decisions"):
            continue
        for dec_id in item.decisions:
            if dec_id not in seen_ids and dec_id in spec.decisions:
                decision = spec.decisions[dec_id]
                if hasattr(decision, "record") and decision.record:
                    lines = _count_lines(spec.root / decision.record)
                    total_lines += lines
                seen_ids.add(dec_id)

    return total_lines, seen_ids


def _count_evaluation_lines(root: Path, unit: Unit) -> int:
    """Count lines in all evaluation files of a unit."""
    total = 0
    for eval_path in unit.evaluations:
        full_path = root / eval_path
        total += _count_lines(full_path)
    return total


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

    # Implementation lines
    impl_path = spec.root / unit.path
    implementation_lines = _count_lines(impl_path)

    # Unit record lines
    unit_record_lines = _count_lines(unit.source)

    # Defined evaluations for this unit
    defined_evals = defined_evaluations(spec.root, unit)

    # Coverage calculation
    covered_items = 0
    for item in unit.intent:
        evals_to_check = getattr(item, "evaluations", [])
        if not evals_to_check:
            # Item without evaluations is NOT covered per MSR-1 invariant
            continue

        all_defined = True
        for eval_name in evals_to_check:
            if eval_name not in defined_evals:
                all_defined = False
                break

        if all_defined:
            covered_items += 1

    # Decision lines and count
    decision_lines, distinct_decisions = _resolve_decision_lines(spec, unit.intent)

    # Evaluation lines
    evaluation_lines = _count_evaluation_lines(spec.root, unit)

    return UnitMeasures(
        unit=unit.name,
        pace=unit.pace,
        intent_items=len(unit.intent),
        covered_items=covered_items,
        decisions=len(distinct_decisions),
        consumers=len(unit.consumers),
        implementation_lines=implementation_lines,
        unit_record_lines=unit_record_lines,
        decision_lines=decision_lines,
        evaluation_lines=evaluation_lines,
    )


def _pace_sort_key(measure: UnitMeasures) -> tuple[int, str]:
    """Generate a sort key for measures based on pace and name."""
    if measure.pace in PACES:
        pace_idx = PACES.index(measure.pace)
    else:
        # Units without valid pace or empty pace go last
        pace_idx = len(PACES)
    return (pace_idx, measure.unit)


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
    measures = measure_units(spec)

    # Header and separator
    head = "| unit | pace | coverage | decisions | consumers | code | record | decision lines | evaluation lines | spec | ratio |"
    rule = "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"

    lines = [head, rule]

    # Accumulators for total row
    total_intent_items = 0
    total_covered_items = 0
    total_decisions = 0
    total_consumers = 0
    total_impl_lines = 0
    total_unit_record_lines = 0
    total_decision_lines = 0
    total_evaluation_lines = 0

    for m in measures:
        coverage_str = f"{m.covered_items}/{m.intent_items}"
        pace_str = m.pace if m.pace in PACES else "-"

        lines.append(
            f"| {m.unit} | {pace_str} | {coverage_str} | {m.decisions} | "
            f"{m.consumers} | {m.implementation_lines} | {m.unit_record_lines} | "
            f"{m.decision_lines} | {m.evaluation_lines} | {m.specification_lines} | "
            f"{m.ratio:.1f} |"
        )

        # Accumulate sums for total row
        total_intent_items += m.intent_items
        total_covered_items += m.covered_items
        total_decisions += m.decisions
        total_consumers += m.consumers
        total_impl_lines += m.implementation_lines
        total_unit_record_lines += m.unit_record_lines
        total_decision_lines += m.decision_lines
        total_evaluation_lines += m.evaluation_lines

    # Calculate totals for the last row
    total_spec = (
        total_unit_record_lines + total_decision_lines + total_evaluation_lines
    )

    # Coverage for total row is share of sums, not mean of shares
    if total_intent_items == 0:
        total_coverage_str = "1/1" if total_covered_items == 0 else f"{total_covered_items}/{total_intent_items}"
        # Actually if no items, coverage is 1.0, but represented as covered/items?
        # Per spec: "coverage is the share of the sums". If 0 items, 1.0 -> "0/0"? No, spec says "1.0 for a unit without items"
        # But total row logic: sums of counts. If 0 items, share is undefined?
        # Re-reading spec: "total row holds the sums of the counts, so its coverage and ratio are the shares of the sums"
        # If total_intent_items is 0, we should probably show "1/1" or handle gracefully.
        # However, usually total_intent_items > 0 in a repo with units.
        # Let's assume if 0 items, we show "1/1" to represent 1.0 coverage?
        # Or strictly: covered/items -> 0/0 is bad.
        # The test `test_the_total_row_sums_the_counts_and_takes_the_share_of_the_sums` expects:
        # total[1:3] == ["-", "1/2"] for 2 units with 1 item each.
        # If total_intent_items == 0, we can't divide. But if no items exist in repo?
        # Spec says: "1.0 for a unit without items". For total, if sum of items is 0, maybe "1/1"?
        # Let's stick to the math: covered/items. If 0, we can't divide.
        # But the spec says "coverage is the share of the sums".
        # If total_intent_items == 0, we define coverage as 1.0 (1/1).
        if total_intent_items == 0:
            total_coverage_str = "1/1"
        else:
            total_coverage_str = f"{total_covered_items}/{total_intent_items}"
    else:
        total_coverage_str = f"{total_covered_items}/{total_intent_items}"

    if total_impl_lines == 0:
        total_ratio = 0.0
    else:
        total_ratio = round(total_spec / total_impl_lines, 1)

    lines.append(
        f"| total | - | {total_coverage_str} | {total_decisions} | "
        f"{total_consumers} | {total_impl_lines} | {total_unit_record_lines} | "
        f"{total_decision_lines} | {total_evaluation_lines} | {total_spec} | "
        f"{total_ratio:.1f} |"
    )

    return "\n".join(lines)
