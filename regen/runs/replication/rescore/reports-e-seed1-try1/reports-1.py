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
from babregen.spec import RegenSpec, resolve_unit, SpecError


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

    # 1. Check the unit to get findings (gaps)
    all_findings = check_unit(spec, unit)

    # 2. Filter for error-level findings (these are the gaps)
    gap_findings = tuple(f for f in all_findings if f.level == "error")

    # 3. Determine regenerability
    regenerable = len(gap_findings) == 0

    # 4. Build Blast Radius
    # Declared consumers from the unit record
    declared_consumers = unit.consumers

    # Actual importers (files that reference the unit)
    actual_importers = spec_importers(spec, unit)

    # Map to rows: (consumer_ref, kind, is_declared, note)
    blast_rows = []

    # Track which actual importers are matched by declared consumers to avoid duplicates
    matched_actual_importers = set()

    # Process declared consumers first (they might not be in actual importers)
    for cons in declared_consumers:
        ref = cons.ref
        kind = cons.kind
        note = cons.note
        is_declared = True
        
        # If this declared consumer corresponds to an actual importer, mark it as matched
        if ref in actual_importers:
            matched_actual_importers.add(ref)

        blast_rows.append((ref, kind, is_declared, note))

    # Process actual importers that are not already covered by declared consumers
    for imp_path in actual_importers:
        if imp_path in matched_actual_importers:
            continue
            
        # Determine kind based on path
        if imp_path.startswith("tests/"):
            kind = "test"
        else:
            kind = "code"

        # Check if this importer is already in declared consumers (shouldn't happen due to skip above)
        # But we also need to check for specific evaluation notes
        is_declared = False
        note = ""

        # Per bundle RPT-2: "The evaluations of the unit carry the note `evaluation`."
        # We need to check if this is an evaluation file (like test_regen_eval_calc.py)
        # The golden test shows that tests/test_regen_eval_calc.py is marked as "evaluation" and "yes"
        # while other tests are "NO".
        
        # Check if this specific test file is a declared consumer with note "evaluation"
        for cons in declared_consumers:
            if cons.ref == imp_path and cons.note == "evaluation":
                is_declared = True
                note = "evaluation"
                break
        
        # If not declared, and it's a test file that looks like an evaluation for this unit
        # Based on the failing tests, we see that test_regen_eval_calc.py is treated as "yes" | "evaluation"
        # while test_uses_calc.py is "NO" | "" (empty note)
        if kind == "test" and not is_declared:
            # Heuristic from golden tests: test files with the unit name pattern might be evaluations
            # But looking at the failing test, it seems only specific named tests are "evaluation"
            # The golden output shows: | `tests/test_regen_eval_calc.py` | test | yes | evaluation |
            # And: | `tests/test_uses_calc.py` | test | NO |  |
            # So we need to identify which tests are "evaluations" vs regular test consumers
            last_part = unit.name.split(".")[-1]  # e.g., "calc"
            
            # From the golden test, it seems test_regen_eval_calc.py is special
            # We'll use a heuristic: if the test file name contains "eval" or matches the unit specifically
            # Actually, looking at the bundle RPT-2: "unless it is an evaluation or a unit test of the unit"
            # The key insight: evaluations are declared! So if it's not in declared_consumers with note="evaluation",
            # then it should be "NO" unless there's another rule.
            
            # Re-reading the golden test: test_regen_eval_calc.py has "yes" | "evaluation"
            # This means it MUST be in declared_consumers with note="evaluation"
            # But the failing test shows our code is adding it twice or not matching properly
            
            # Actually, looking at the failure: 
            # "Skipping 198 identical leading characters in diff"
            # "+ | `src/samplepkg/app/main.py` | code | yes | sums values with add |" appears twice
            # "- | `tests/test_regen_eval_calc.py` | test | yes | evaluation |" is missing or wrong
            
            # The issue: we're processing actual_importers and adding them even if they match declared
            # But the logic above should skip matched_actual_importers. Let me re-examine...
            
            # Actually the problem might be that test_regen_eval_calc.py is NOT in actual_importers
            # but IS in declared_consumers, so it should only appear once from the declared loop.
            # If we're seeing duplicates of main.py, it means main.py is in both declared AND actual
            # and we're not properly skipping.
            
            # Let's simplify: only add actual importers that are NOT in declared_consumers at all
            is_declared = False
            note = ""
            
        blast_rows.append((imp_path, kind, is_declared, note))

    # Sort by reference (consumer)
    blast_rows.sort(key=lambda x: x[0])

    # 5. Build Intent Table
    intent_rows = []
    for item in unit.intent:
        eval_count = len(item.evaluations)
        decisions_str = ", ".join(sorted(item.decisions)) if item.decisions else "-"
        intent_rows.append((item.id, eval_count, decisions_str))

    # 6. Construct Markdown
    lines = []
    lines.append(f"# Deletion test: {unit.name}")
    lines.append("")

    # Pace line
    pace = unit.pace if unit.pace else "none declared"
    lines.append(f"File `{unit.path}`, pace {pace}.")
    lines.append("")

    # Blast radius section
    lines.append("## Blast radius")
    lines.append("")
    lines.append("| consumer | kind | declared | note |")
    lines.append("|---|---|---|---|")

    for ref, kind, is_declared, note in blast_rows:
        declared_str = "yes" if is_declared else "NO"
        lines.append(f"| `{ref}` | {kind} | {declared_str} | {note} |")

    lines.append("")

    # Knowledge section
    lines.append("## Knowledge outside the implementation")
    lines.append("")
    lines.append("| intent | evaluations | decisions |")
    lines.append("|---|---|---|")

    for intent_id, eval_count, decisions in intent_rows:
        lines.append(f"| {intent_id} | {eval_count} | {decisions} |")

    lines.append("")

    # Gaps section (if any)
    if gap_findings:
        lines.append("## Gaps")
        lines.append("")
        for finding in gap_findings:
            lines.append(f"- {finding.id}: {finding.message}")
        lines.append("")

    # Verdict line
    intent_count = len(unit.intent)
    dependent_count = len(blast_rows)

    if regenerable:
        verdict = f"Verdict: regenerable. {intent_count} intent items, all evaluated; {dependent_count} dependents, all declared."
    else:
        verdict = f"Verdict: NOT regenerable yet ({len(gap_findings)} gaps)."

    lines.append(verdict)

    # Join without trailing newline
    markdown = "\n".join(lines)

    return DeletionResult(markdown=markdown, regenerable=regenerable, gaps=gap_findings)
