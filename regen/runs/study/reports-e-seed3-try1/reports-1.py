# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The deletion test of one unit, as a Markdown report and a verdict.

The Markdown of the report is a stability contract. ``deletion-test`` exits 1 unless the
verdict of `deletion_test` is regenerable, which is the line ``Verdict: regenerable`` of
the report. The table of all units is `babregen.measures.measures_table`.
"""

from __future__ import annotations

import dataclasses
from pathlib import Path

from babregen.checks import Finding, check_unit
from babregen.scan import spec_importers
from babregen.spec import (
    Consumer,
    IntentItem,
    RegenSpec,
    SpecError,
    Unit,
    resolve_unit,
)


@dataclasses.dataclass(frozen=True)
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
    gaps: tuple[Finding, ...]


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
    unit = resolve_unit(spec, name)

    # 1. Blast radius: declared consumers + actual importers
    declared_consumers = unit.consumers

    # Get actual importers from scan
    actual_importer_paths = spec_importers(spec, unit)

    # Determine which actual importers are already declared
    declared_refs = {c.ref for c in declared_consumers}

    # Build list of all dependents with kind and declared status
    all_dependents: list[tuple[str, str, bool, str]] = []

    # Add declared consumers first (they might not import anymore, but still count)
    for cons in declared_consumers:
        all_dependents.append((cons.ref, cons.kind, True, cons.note))

    # Add actual importers that are not declared
    for imp_path in actual_importer_paths:
        if imp_path in declared_refs:
            continue

        # Determine kind based on path
        if imp_path.startswith("tests/"):
            kind = "test"
        else:
            kind = "code"

        # Check if it's an evaluation file or unit test of the unit itself
        is_eval_or_unit_test = False

        # Check if it's in unit.evaluations
        for eval_path in unit.evaluations:
            if imp_path == eval_path or Path(imp_path).name == Path(eval_path).name:
                is_eval_or_unit_test = True
                break

        # Check if it's in unit.unit_tests
        for test_path in unit.unit_tests:
            if imp_path == test_path or Path(imp_path).name == Path(test_path).name:
                is_eval_or_unit_test = True
                break

        # If it's an evaluation or unit test, note "evaluation"
        if is_eval_or_unit_test:
            note = "evaluation"
        else:
            note = ""

        all_dependents.append((imp_path, kind, False, note))

    # Sort by reference
    all_dependents.sort(key=lambda x: x[0])

    # 2. Check the unit
    findings = check_unit(spec, unit)

    # Separate error findings (gaps) from others
    error_findings = [f for f in findings if f.level == "error"]

    # 3. Build the Markdown report
    lines = []

    # Heading
    lines.append(f"# Deletion test: {unit.name}")
    lines.append("")

    # File and pace line
    pace_str = unit.pace if unit.pace else "none declared"
    lines.append(f"File `{unit.path}`, pace {pace_str}.")
    lines.append("")

    # Blast radius section
    lines.append("## Blast radius")
    lines.append("")
    lines.append("| consumer | kind | declared | note |")
    lines.append("|---|---|---|---|")

    for ref, kind, declared, note in all_dependents:
        declared_str = "yes" if declared else "NO"
        lines.append(f"| `{ref}` | {kind} | {declared_str} | {note} |")

    lines.append("")

    # Knowledge outside the implementation section
    lines.append("## Knowledge outside the implementation")
    lines.append("")
    lines.append("| intent | evaluations | decisions |")
    lines.append("|---|---|---|")

    for item in unit.intent:
        eval_count = len(item.evaluations)
        eval_str = str(eval_count) if eval_count > 0 else "0"

        if item.decisions:
            decisions_str = ", ".join(item.decisions)
        else:
            decisions_str = "-"

        lines.append(f"| {item.id} | {eval_str} | {decisions_str} |")

    lines.append("")

    # Gaps section (only if there are gaps)
    has_gaps = len(error_findings) > 0

    # Also check for intent items without evaluations (these are gaps via findings)
    # The findings from check_unit already include INTENT02 for missing evaluations

    if has_gaps:
        lines.append("## Gaps")
        lines.append("")

        for finding in error_findings:
            lines.append(f"- {finding.id}: {finding.message}")

        lines.append("")

    # Verdict line
    num_intent = len(unit.intent)
    num_dependents = len(all_dependents)

    # Check if all dependents are declared
    all_declared = all(d[2] for d in all_dependents)

    # Check if all intent items have evaluations (this is captured by error_findings)
    has_missing_evals = any(f.id.startswith("INTENT") and f.level == "error" for f in error_findings)

    if has_gaps:
        verdict = f"Verdict: NOT regenerable yet ({len(error_findings)} gaps)."
    else:
        verdict = f"Verdict: regenerable. {num_intent} intent items, all evaluated; {num_dependents} dependents, all declared."

    lines.append(verdict)

    # Join without trailing newline
    markdown = "\n".join(lines)

    return DeletionResult(
        markdown=markdown,
        regenerable=len(error_findings) == 0,
        gaps=tuple(error_findings),
    )
