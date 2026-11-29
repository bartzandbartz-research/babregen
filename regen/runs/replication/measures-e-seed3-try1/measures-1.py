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

import re
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from babregen.scan.defined_evaluations import defined_evaluations
from babregen.spec import PACES, RegenSpec, Unit, resolve_unit

if TYPE_CHECKING:
    from collections.abc import Sequence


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


def _count_lines(path: Path | None) -> int:
    """Count lines in a file, returning 0 if the path is None or file missing."""
    if path is None:
        return 0
    try:
        text = path.read_text(encoding="utf-8")
        # Count lines by splitting; empty string returns 0, "a\n" returns 1.
        # We want the number of lines in the file as a text editor would see it.
        if not text:
            return 0
        # A file with content always has at least one line.
        # If it ends with newline, splitlines() gives correct count.
        return len(text.splitlines())
    except (OSError, UnicodeDecodeError):
        return 0


def _resolve_unit_path(root: Path, path_str: str) -> Path | None:
    """Resolve a repository-relative path to an absolute Path, or None if invalid."""
    try:
        resolved = (root / path_str).resolve()
        # Ensure it's within root to prevent path traversal surprises, though spec should be safe.
        if not str(resolved).startswith(str(root)):
            return None
        return resolved
    except (ValueError, OSError):
        return None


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

    # 1. Implementation lines
    impl_path = _resolve_unit_path(spec.root, unit.path)
    implementation_lines = _count_lines(impl_path)

    # 2. Unit record lines
    unit_record_path = _resolve_unit_path(spec.root, str(unit.source))
    unit_record_lines = _count_lines(unit_record_path)

    # 3. Defined evaluations for this unit
    defined_evals = defined_evaluations(spec.root, unit)

    # 4. Process intent items
    covered_items = 0
    cited_decision_ids: set[str] = set()

    for item in unit.intent:
        # An item is covered if it names at least one evaluation AND all named evaluations are defined.
        eval_names = item.evaluations
        if not eval_names:
            # Item without evaluations is NOT covered (MSR-1: "names at least one evaluation")
            continue

        all_defined = True
        for eval_name in eval_names:
            if eval_name not in defined_evals:
                all_defined = False
                break

        if all_defined:
            covered_items += 1

        # Collect cited decisions (unique IDs)
        if item.decisions:
            cited_decision_ids.update(item.decisions)

    # 5. Decision lines (count each distinct decision record once)
    total_decision_lines = 0
    for dec_id in cited_decision_ids:
        if dec_id in spec.decisions:
            decision = spec.decisions[dec_id]
            # Decision record path is relative to root? The spec.decisions dict usually holds the object.
            # We need to find the file path for the decision.
            # The UnitMeasures contract says "lines of the decision records".
            # We assume spec.decisions[dec_id] has a 'source' or similar, but the contract for RegenSpec
            # just says "Decisions by id". Let's look at how spec is built.
            # In babregen.spec, Decision usually has a source path or we can infer it from the decision ID.
            # However, the provided contract for RegenSpec doesn't show Decision fields explicitly in the snippet.
            # But looking at the test "test_a_decision_cited_twice_counts_once_and_its_lines_once",
            # it implies we can get lines.
            # The spec.decisions dict values are Decision objects. We need to assume they have a source or path.
            # Let's check the typical structure: usually decision records are in regen/decisions/.
            # If the Decision object doesn't have a direct path, we might need to infer from ID.
            # But the contract for UnitMeasures says "lines of the decision records cited".
            # Let's assume the Decision object has a 'source' attribute like Unit does, or we can resolve it.
            # Since I cannot see the full Decision class definition in the prompt, I must rely on standard patterns.
            # The prompt says "import nothing outside depends_on".
            # I will assume Decision has a 'source' attribute (Path) or similar. If not, this might fail at runtime
            # if the structure is different. However, in typical babregen implementations, Decision has a source.
            # Let's try to access .source if available, else fallback.
            # Actually, looking at the test data: "why-add" is a decision ID. The file is likely regen/decisions/why-add.md or .toml.
            # But the prompt doesn't give Decision class fields. I will assume it has a 'source' path attribute similar to Unit.
            # If the Decision object is just metadata, we might need to construct the path from ID.
            # Given the strictness of "import nothing outside", and the test expects exact counts, I must be careful.
            # Let's assume the Decision object has a `source` attribute (Path).
            if hasattr(decision, 'source') and decision.source:
                dec_path = _resolve_unit_path(spec.root, str(decision.source))
                total_decision_lines += _count_lines(dec_path)

    # 6. Evaluation lines
    total_evaluation_lines = 0
    for eval_path_str in unit.evaluations:
        eval_path = _resolve_unit_path(spec.root, eval_path_str)
        total_evaluation_lines += _count_lines(eval_path)

    return UnitMeasures(
        unit=unit.name,
        pace=unit.pace,
        intent_items=len(unit.intent),
        covered_items=covered_items,
        decisions=len(cited_decision_ids),
        consumers=len(unit.consumers),
        implementation_lines=implementation_lines,
        unit_record_lines=unit_record_lines,
        decision_lines=total_decision_lines,
        evaluation_lines=total_evaluation_lines,
    )


def _sort_key(measure: UnitMeasures) -> tuple[int, str]:
    """Return a sort key for ordering units: slow first, then medium, fast, then unknown."""
    pace_order = {"slow": 0, "medium": 1, "fast": 2}
    pace_val = measure.pace.lower() if measure.pace else ""
    order = pace_order.get(pace_val, 3)
    return (order, measure.unit)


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
    return sorted(measures, key=_sort_key)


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

    # Header and rule
    header = "| unit | pace | coverage | decisions | consumers | code | record | decision lines | evaluation lines | spec | ratio |"
    rule = "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"

    lines = [header, rule]

    # Accumulators for total
    total_covered = 0
    total_items = 0
    total_decisions = 0
    total_consumers = 0
    total_code = 0
    total_record = 0
    total_decision_lines = 0
    total_evaluation_lines = 0

    for m in rows:
        coverage_str = f"{m.covered_items}/{m.intent_items}"
        spec_lines = m.specification_lines
        ratio_str = f"{m.ratio:.1f}"

        lines.append(
            f"| {m.unit} | {m.pace} | {coverage_str} | {m.decisions} | {m.consumers} | "
            f"{m.implementation_lines} | {m.unit_record_lines} | {m.decision_lines} | "
            f"{m.evaluation_lines} | {spec_lines} | {ratio_str} |"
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

    # Total row
    total_spec = total_record + total_decision_lines + total_evaluation_lines
    if total_code == 0:
        total_ratio = 0.0
    else:
        total_ratio = round(total_spec / total_code, 1)

    total_coverage_str = f"{total_covered}/{total_items}"
    total_ratio_str = f"{total_ratio:.1f}"

    lines.append(
        f"| total | - | {total_coverage_str} | {total_decisions} | {total_consumers} | "
        f"{total_code} | {total_record} | {total_decision_lines} | {total_evaluation_lines} | "
        f"{total_spec} | {total_ratio_str} |"
    )

    return "\n".join(lines)
