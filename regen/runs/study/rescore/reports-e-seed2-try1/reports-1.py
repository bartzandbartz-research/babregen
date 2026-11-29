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

    # 1. Check the unit to get findings (gaps) and verify declared consumers
    check_findings = check_unit(spec, unit)
    error_findings = [f for f in check_findings if f.level == "error"]

    # 2. Determine blast radius
    # Declared consumers from spec
    declared_consumers = {c.ref for c in unit.consumers}

    # Undeclared importers found by scan
    undeclared_importer_paths = spec_importers(spec, unit)

    # Build the list of blast radius entries
    # We need to merge declared and undeclared, marking them appropriately.
    # A declared consumer is listed even if it doesn't import anymore (RPT-2).
    # An undeclared importer is listed with kind test/code and declared NO.

    blast_rows: list[tuple[str, str, str, str]] = []
    seen_refs = set()

    # Process declared consumers first to ensure they are listed (RPT-2)
    for cons in unit.consumers:
        if cons.ref not in seen_refs:
            # If it's an external consumer, we just list it as declared.
            # For internal ones, we note them as "yes".
            is_declared = True
            blast_rows.append((cons.ref, cons.kind, "yes", cons.note))
            seen_refs.add(cons.ref)

    # Process undeclared importers (from scan_importers)
    for path in undeclared_importer_paths:
        if path in seen_refs:
            # This is a declared consumer that also imports (or duplicate detection)
            continue

        # Determine kind: test if under tests/, else code.
        # RPT-2: "undeclared importer is listed with kind test below tests/ and code elsewhere"
        # Also exclude evaluations or unit tests of the unit?
        # The spec says: "unless it is an evaluation or a unit test of the unit."
        # However, spec_importers likely returns all importers. We need to filter out
        # the ones that are part of the unit's own test/eval files if they are "undeclared".
        # But wait, the unit has `unit_tests` and `evaluations`. If an importer is in those paths,
        # it's not a gap?
        # RPT-2: "An undeclared importer is listed... unless it is an evaluation or a unit test of the unit."
        # So if path matches one of unit.evaluations or unit.unit_tests, we skip it?
        # Actually, the scan function likely returns files that import. If a file is in unit.evaluations,
        # it's expected to import the unit. Is it a "gap"? No, because it's an evaluation.
        # But the rule says: "unless it is an evaluation or a unit test". So we don't list them as undeclared.
        # But wait, the blast radius table lists *all* dependents. The "undeclared" ones are gaps.
        # If an evaluation file imports the unit, it is a dependent. Is it declared?
        # The spec says: "An undeclared importer... unless it is an evaluation or a unit test".
        # This implies evaluations/unit_tests are NOT considered "undeclared" gaps, or they are handled separately.
        # The blast radius table lists them with "yes" if declared, or "NO" if undeclared.
        # But the exception says: "unless it is an evaluation or a unit test of the unit."
        # This suggests we should NOT list them as undeclared (NO) in the table? Or maybe they are listed but not as gaps?
        # Let's re-read RPT-2: "An undeclared importer is listed with kind test... unless it is an evaluation or a unit test of the unit."
        # This means: If path is in unit.evaluations or unit.unit_tests, we do NOT list it as an undeclared importer (kind=NO).
        # But do we list them at all? The table is "Blast radius". Evaluations are dependents.
        # Maybe they are listed as "yes" (declared) because they are part of the unit's definition?
        # Or maybe we just skip them in the "undeclared" list, meaning they are effectively declared.
        # Let's assume: If path is in unit.evaluations or unit.unit_tests, treat as declared (yes).
        # But wait, the scan returns files that import. If I have tests/test_x.py importing calc,
        # and test_x.py is in unit.unit_tests, then it's not a gap.
        # If tests/test_x.py is NOT in unit.unit_tests, it's a gap (kind=test, declared=NO).

        if path in unit.evaluations or path in unit.unit_tests:
            # It's a known test/eval, so treat as declared? Or just skip the "undeclared" logic.
            # If it's not in unit.consumers, is it declared? The spec says "unless...".
            # Let's assume if it's in unit.evaluations or unit.unit_tests, we don't flag as undeclared.
            # But do we add it to the table? The table lists "blast radius".
            # If it's not in unit.consumers, and we skip the "undeclared" logic, does it appear?
            # Maybe we should add it as declared=yes because it's a known test file.
            # Let's check the golden tests: "EVAL_ROW" is listed with "yes".
            # So we need to add evaluations and unit_tests as declared consumers if not already present.
            pass

        # Check if it's an evaluation or unit test to skip marking as undeclared
        is_internal_test = (path in unit.evaluations) or (path in unit.unit_tests)

        if not is_internal_test:
            # Determine kind
            kind = "test" if path.startswith("tests/") else "code"
            blast_rows.append((path, kind, "NO", ""))
            seen_refs.add(path)

    # Add evaluations and unit_tests to the table if not already present (as declared)
    # The golden example shows EVAL_ROW: | `tests/test_regen_eval_calc.py` | test | yes | evaluation |
    # So we need to ensure these are in the table with "yes".
    for eval_path in unit.evaluations:
        if eval_path not in seen_refs:
            blast_rows.append((eval_path, "test", "yes", "evaluation"))
            seen_refs.add(eval_path)

    for test_path in unit.unit_tests:
        if test_path not in seen_refs:
            # Unit tests are kind=test? Or code? Usually test.
            blast_rows.append((test_path, "test", "yes", "")) # Note might be empty or specific
            seen_refs.add(test_path)

    # Sort by reference (RPT-1: "Rows of the blast radius are sorted by reference")
    blast_rows.sort(key=lambda x: x[0])

    # 3. Build Knowledge table (Intent items)
    intent_rows: list[tuple[str, str, str]] = []
    for item in unit.intent:
        eval_count = len(item.evaluations)
        dec_strs = ", ".join(item.decisions) if item.decisions else "-"
        intent_rows.append((item.id, str(eval_count), dec_strs))

    # 4. Determine verdict and gaps section
    # Gaps are error findings (RPT-3)
    # Verdict is regenerable if no error findings AND all intent items evaluated?
    # RPT-3: "The verdict is regenerable exactly when the unit check reports no finding of level error."
    # The check_unit function already includes checks for missing evaluations (INTENT02, EVAL03)
    # and undeclared consumers (DELETE01). So if error_findings is empty, it's regenerable.
    # But we also need to count dependents and intent items for the message.

    is_regenerable = len(error_findings) == 0
    num_intent_items = len(unit.intent)
    # "all evaluated" is implied if no error findings (since INTENT02/EVAL03 would be errors)
    # "all declared" is implied if no DELETE errors.

    num_dependents = len(blast_rows) # Total dependents in blast radius?
    # RPT-1: "Verdict: regenerable. <n> intent items, all evaluated; <m> dependents, all declared."
    # The "dependents" count is the number of entries in the blast radius table?
    # Let's verify with golden test: "3 dependents, all declared."
    # In the clean repo: CALL_ROWS (1) + MAIN_ROW (1) + EVAL_ROW (1) = 3.
    # So yes, count of blast_rows.

    verdict_line: str
    if is_regenerable:
        verdict_line = f"Verdict: regenerable. {num_intent_items} intent items, all evaluated; {num_dependents} dependents, all declared."
    else:
        verdict_line = f"Verdict: NOT regenerable yet ({len(error_findings)} gaps)."

    # 5. Construct Markdown
    lines = []
    lines.append(f"# Deletion test: {unit.name}")
    lines.append("")

    pace_str = unit.pace if unit.pace else "none declared"
    lines.append(f"File `{unit.path}`, pace {pace_str}.")

    lines.append("")
    lines.append("## Blast radius")
    lines.append("")
    lines.append("| consumer | kind | declared | note |")
    lines.append("|---|---|---|---|")

    for ref, kind, decl, note in blast_rows:
        # Escape backticks? The example shows `ref` with backticks.
        lines.append(f"| `{ref}` | {kind} | {decl} | {note} |")

    lines.append("")
    lines.append("## Knowledge outside the implementation")
    lines.append("")
    lines.append("| intent | evaluations | decisions |")
    lines.append("|---|---|---|")

    for intent_id, evals, decs in intent_rows:
        lines.append(f"| {intent_id} | {evals} | {decs} |")

    # Gaps section (only if there are gaps)
    if error_findings:
        lines.append("")
        lines.append("## Gaps")
        lines.append("")
        for f in error_findings:
            # Format as "- <id>: <message>"
            lines.append(f"- {f.id}: {f.message}")

    lines.append("")
    lines.append(verdict_line)

    markdown = "\n".join(lines)

    return DeletionResult(
        markdown=markdown,
        regenerable=is_regenerable,
        gaps=tuple(error_findings),
    )
