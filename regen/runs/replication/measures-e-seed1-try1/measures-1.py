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

import math
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from babregen.scan import defined_evaluations
from babregen.spec import PACES, RegenSpec, Unit, resolve_unit

if TYPE_CHECKING:
    pass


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
        return (
            self.unit_record_lines + self.decision_lines + self.evaluation_lines
        )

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


def _get_decision_lines(
    root: Path, unit: Unit, spec: RegenSpec
) -> tuple[int, set[str]]:
    """Get total lines of cited decisions and the set of cited decision IDs.

    Each distinct decision record is counted once, even if cited multiple times.
    Missing records count as zero lines.
    """
    seen_ids: set[str] = set()
    total_lines = 0

    for intent_item in unit.intent:
        if not hasattr(intent_item, "decisions"):
            continue
        for dec_id in intent_item.decisions:
            if dec_id not in seen_ids and dec_id in spec.decisions:
                seen_ids.add(dec_id)
                decision = spec.decisions[dec_id]
                if hasattr(decision, "source") and isinstance(decision.source, Path):
                    total_lines += _count_lines(decision.source)

    return total_lines, seen_ids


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
    unit_record_path = spec.root / unit.source
    unit_record_lines = _count_lines(unit_record_path)

    # Defined evaluations for this unit
    defined_evals = defined_evaluations(spec.root, unit)

    # Process intent items for coverage and decision citations
    covered_items = 0
    cited_decisions: set[str] = set()

    for item in unit.intent:
        evals = getattr(item, "evaluations", []) or []

        # Check if item has at least one evaluation
        if not evals:
            continue

        # Check if ALL named evaluations are defined in this unit
        all_defined = True
        for eval_name in evals:
            if eval_name not in defined_evals:
                all_defined = False
                break

        if all_defined:
            covered_items += 1

        # Collect cited decisions from this item
        if hasattr(item, "decisions"):
            for dec_id in item.decisions:
                cited_decisions.add(dec_id)

    # Decision lines (only for decisions that exist in spec)
    decision_lines = 0
    for dec_id in cited_decisions:
        if dec_id in spec.decisions:
            decision = spec.decisions[dec_id]
            if hasattr(decision, "source") and isinstance(decision.source, Path):
                decision_lines += _count_lines(decision.source)

    # Evaluation lines
    evaluation_lines = 0
    for eval_path in unit.evaluations:
        full_path = spec.root / eval_path
        evaluation_lines += _count_lines(full_path)

    return UnitMeasures(
        unit=unit.name,
        pace=unit.pace,
        intent_items=len(unit.intent),
        covered_items=covered_items,
        decisions=len(cited_decisions & set(spec.decisions.keys())),
        consumers=len(unit.consumers),
        implementation_lines=implementation_lines,
        unit_record_lines=unit_record_lines,
        decision_lines=decision_lines,
        evaluation_lines=evaluation_lines,
    )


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

    # Sort by pace (slow, medium, fast, then invalid/empty), then by name
    def sort_key(m: UnitMeasures) -> tuple[int, str]:
        pace_order = {PACES[2]: 0, PACES[1]: 1, PACES[0]: 2}
        # If pace is not in valid list or empty, assign high order (3)
        return (pace_order.get(m.pace, 3), m.unit)

    measures.sort(key=sort_key)
    return measures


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

    # Initialize totals
    total_covered = 0
    total_items = 0
    total_decisions = 0
    total_consumers = 0
    total_code = 0
    total_record = 0
    total_decision_lines = 0
    total_evaluation_lines = 0

    lines = [
        "| unit | pace | coverage | decisions | consumers | code | record | "
        "decision lines | evaluation lines | spec | ratio |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]

    for m in measures:
        coverage_str = f"{m.covered_items}/{m.intent_items}"
        spec_lines = m.unit_record_lines + m.decision_lines + m.evaluation_lines

        lines.append(
            f"| {m.unit} | {m.pace} | {coverage_str} | {m.decisions} | "
            f"{m.consumers} | {m.implementation_lines} | {m.unit_record_lines} | "
            f"{m.decision_lines} | {m.evaluation_lines} | {spec_lines} | {m.ratio} |"
        )

        # Accumulate totals
        total_covered += m.covered_items
        total_items += m.intent_items
        total_decisions += m.decisions
        total_consumers += m.consumers
        total_code += m.implementation_lines
        total_record += m.unit_record_lines
        total_decision_lines += m.decision_lines
        total_evaluation_lines += m.evaluation_lines

    # Calculate total coverage and ratio from sums
    if total_items == 0:
        total_coverage_str = "1/1"  # Per spec, no items means coverage 1.0
    else:
        total_coverage_str = f"{total_covered}/{total_items}"

    total_spec = total_record + total_decision_lines + total_evaluation_lines
    if total_code == 0:
        total_ratio = 0.0
    else:
        total_ratio = round(total_spec / total_code, 1)

    lines.append(
        f"| total | - | {total_coverage_str} | {total_decisions} | "
        f"{total_consumers} | {total_code} | {total_record} | "
        f"{total_decision_lines} | {total_evaluation_lines} | {total_spec} | {total_ratio} |"
    )

    return "\n".join(lines)
