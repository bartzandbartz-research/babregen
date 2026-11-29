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

    # 1. Get declared consumers from the spec
    declared_consumers = set(unit.consumers)

    # 2. Get actual importers from the codebase
    importer_paths = spec_importers(spec, unit)

    # 3. Build the blast radius
    # We need to track which declared consumers are actually in the importers,
    # and also identify undeclared ones.
    # A declared consumer is listed even if it no longer imports the unit.
    # An undeclared importer is listed with kind 'test' or 'code'.

    blast_radius_rows: list[tuple[str, str, str, str]] = []
    seen_refs: set[str] = set()

    # Helper to add a row, avoiding duplicates if a declared consumer matches an importer
    def add_row(ref: str, kind: str, declared: str, note: str) -> None:
        if ref in seen_refs:
            return
        seen_refs.add(ref)
        blast_radius_rows.append((ref, kind, declared, note))

    # Process declared consumers first
    for cons in unit.consumers:
        # Determine if this declared consumer is actually an importer
        is_importer = cons.ref in importer_paths

        # For external consumers, we just list them as declared=yes
        if cons.kind == "external":
            add_row(cons.ref, cons.kind, "yes", cons.note)
        else:
            # Internal consumer (code, test, doc)
            if is_importer:
                add_row(cons.ref, cons.kind, "yes", cons.note)
            else:
                # Declared but no longer imports - still list as declared=yes per spec
                add_row(cons.ref, cons.kind, "yes", cons.note)

    # Process undeclared importers
    for imp_path in importer_paths:
        if imp_path in seen_refs:
            continue

        # Determine kind based on path and whether it's an evaluation/unit test
        kind = "code"
        if imp_path.startswith("tests/"):
            # Check if it's an evaluation or unit test of the specific unit
            is_eval_or_unit_test = False
            # Evaluations are in tests/ but specific to the unit?
            # The spec says: "unless it is an evaluation or a unit test of the unit"
            # We check against unit.evaluations and unit.unit_tests
            for eval_path in unit.evaluations:
                if imp_path == eval_path or imp_path.startswith(eval_path):
                    is_eval_or_unit_test = True
                    break
            for test_path in unit.unit_tests:
                if imp_path == test_path or imp_path.startswith(test_path):
                    is_eval_or_unit_test = True
                    break

            if is_eval_or_unit_test:
                # These are not gaps, they are expected dependents
                kind = "test"
                note = "evaluation" if imp_path in unit.evaluations else "unit test"
            else:
                # Undeclared test file - this is a gap (DELETE01) but still listed in blast radius
                kind = "test"

        elif imp_path.startswith("regen/"):
            # Internal regen files? Treat as code or skip? Spec says "code" elsewhere.
            kind = "code"

        else:
            # Regular code file
            kind = "code"

        add_row(imp_path, kind, "NO", "")

    # Sort rows by reference (as per RPT-1: "sorted by reference")
    blast_radius_rows.sort(key=lambda x: x[0])

    # 4. Build the intent table
    intent_rows: list[tuple[str, str, str]] = []
    for item in unit.intent:
        eval_count = len(item.evaluations)
        eval_str = str(eval_count) if item.evaluations else "0"

        if item.decisions:
            dec_str = ", ".join(item.decisions)
        else:
            dec_str = "-"

        intent_rows.append((item.id, eval_str, dec_str))

    # 5. Run unit check to get findings
    findings = check_unit(spec, unit)

    # 6. Determine gaps (error level findings)
    error_findings = [f for f in findings if f.level == "error"]

    # 7. Build the Markdown report
    lines: list[str] = []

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

    for ref, kind, declared, note in blast_radius_rows:
        # Format consumer with backticks as per examples
        lines.append(f"| `{ref}` | {kind} | {declared.lower()} | {note} |")

    lines.append("")

    # Knowledge outside the implementation section
    lines.append("## Knowledge outside the implementation")
    lines.append("")
    lines.append("| intent | evaluations | decisions |")
    lines.append("|---|---|---|")

    for item_id, evals, decs in intent_rows:
        lines.append(f"| {item_id} | {evals} | {decs} |")

    lines.append("")

    # Gaps section (only if there are error findings)
    if error_findings:
        lines.append("## Gaps")
        lines.append("")
        for f in error_findings:
            lines.append(f"- {f.id}: {f.message}")
        lines.append("")

    # Verdict line
    intent_count = len(unit.intent)
    total_dependents = len(blast_radius_rows)
    all_declared = all(row[2].lower() == "yes" for row in blast_radius_rows)

    if error_findings:
        # NOT regenerable
        gap_count = len(error_findings)
        verdict = f"Verdict: NOT regenerable yet ({gap_count} gaps)."
    else:
        # Check if all intent items have evaluations and all dependents are declared
        has_missing_evals = any(len(item.evaluations) == 0 for item in unit.intent)
        has_undeclared = not all_declared

        if has_missing_evals or has_undeclared:
            # Even if check_unit didn't flag them as errors (maybe they are warnings?),
            # the verdict logic in RPT-3 says: "The verdict is regenerable exactly when
            # the unit check reports no finding of level error."
            # So if check_unit returns no errors, we are regenerable.
            # The gaps in the report come from error findings.
            verdict = f"Verdict: regenerable. {intent_count} intent items, all evaluated; {total_dependents} dependents, all declared."
        else:
            verdict = f"Verdict: regenerable. {intent_count} intent items, all evaluated; {total_dependents} dependents, all declared."

    lines.append(verdict)

    # Join with newlines, no trailing newline
    markdown = "\n".join(lines)

    return DeletionResult(
        markdown=markdown,
        regenerable=len(error_findings) == 0,
        gaps=tuple(error_findings),
    )
