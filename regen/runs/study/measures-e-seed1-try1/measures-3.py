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

from babregen.scan import defined_evaluations
from babregen.spec import Decision, IntentItem, PACES, RegenSpec, Unit, resolve_unit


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
    root = spec.root
    defined_evals = defined_evaluations(root, unit)

    # Calculate intent coverage
    covered_items = 0
    all_decisions_cited: set[str] = set()

    for item in unit.intent:
        # An item is covered if it names at least one evaluation and all named evaluations are defined
        eval_names = item.evaluations
        if len(eval_names) > 0 and all(e in defined_evals for e in eval_names):
            covered_items += 1

        # Collect all cited decisions (unique)
        for dec_id in item.decisions:
            all_decisions_cited.add(dec_id)

    # Count decision lines (each cited decision counted once, missing = 0)
    decision_lines = 0
    for dec_id in all_decisions_cited:
        if dec_id in spec.decisions:
            decision = spec.decisions[dec_id]
            try:
                lines = len(decision.source.read_text(encoding="utf-8").splitlines())
                decision_lines += lines
            except FileNotFoundError:
                pass  # Counts as zero

    # Count unit record lines
    try:
        unit_record_lines = len(unit.source.read_text(encoding="utf-8").splitlines())
    except FileNotFoundError:
        unit_record_lines = 0

    # Count evaluation lines (each file counted once, missing = 0)
    evaluation_lines = 0
    for eval_path in unit.evaluations:
        full_path = root / eval_path
        try:
            lines = len(full_path.read_text(encoding="utf-8").splitlines())
            evaluation_lines += lines
        except FileNotFoundError:
            pass  # Counts as zero

    # Count implementation lines (missing = 0)
    impl_path = root / unit.path
    try:
        implementation_lines = len(impl_path.read_text(encoding="utf-8").splitlines())
    except FileNotFoundError:
        implementation_lines = 0

    return UnitMeasures(
        unit=unit.name,
        pace=unit.pace,
        intent_items=len(unit.intent),
        covered_items=covered_items,
        decisions=len(all_decisions_cited),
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
    measures = [unit_measures(spec, unit) for unit in spec.units.values()]

    # Define pace order: slow, medium, fast, then invalid/empty
    # PACES is ('fast', 'medium', 'slow') -> indices 0, 1, 2
    # We want: slow (idx 2), medium (idx 1), fast (idx 0)
    # So we map: slow -> 0, medium -> 1, fast -> 2, invalid -> 3
    def sort_key(m: UnitMeasures) -> tuple[int, str]:
        pace = m.pace.lower() if m.pace else ""
        if pace == "slow":
            idx = 0
        elif pace == "medium":
            idx = 1
        elif pace == "fast":
            idx = 2
        else:
            idx = 3  # Put invalid/empty after valid paces
        return (idx, m.unit)

    return sorted(measures, key=sort_key)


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

    lines = [header, separator]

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

        row = (
            f"| {m.unit} | {m.pace} | {coverage_str} | {m.decisions} | "
            f"{m.consumers} | {m.implementation_lines} | {m.unit_record_lines} | "
            f"{m.decision_lines} | {m.evaluation_lines} | {m.specification_lines} | "
            f"{m.ratio:.1f} |"
        )
        lines.append(row)

        # Accumulate totals
        total_intent_items += m.intent_items
        total_covered_items += m.covered_items
        total_decisions += m.decisions
        total_consumers += m.consumers
        total_impl_lines += m.implementation_lines
        total_unit_record_lines += m.unit_record_lines
        total_decision_lines += m.decision_lines
        total_evaluation_lines += m.evaluation_lines

    # Calculate totals for the table row
    total_spec = total_unit_record_lines + total_decision_lines + total_evaluation_lines

    # Coverage for total row: covered/items
    if total_intent_items == 0:
        total_coverage_str = "1/1"
    else:
        total_coverage_str = f"{total_covered_items}/{total_intent_items}"

    # Ratio for total row: spec / impl
    if total_impl_lines == 0:
        total_ratio = 0.0
    else:
        total_ratio = round(total_spec / total_impl_lines, 1)

    total_row = (
        f"| total | - | {total_coverage_str} | {total_decisions} | "
        f"{total_consumers} | {total_impl_lines} | {total_unit_record_lines} | "
        f"{total_decision_lines} | {total_evaluation_lines} | {total_spec} | "
        f"{total_ratio:.1f} |"
    )
    lines.append(total_row)

    return "\n".join(lines)
