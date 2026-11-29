# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The deletion test of one unit, as a Markdown report and a verdict.

The Markdown of the report is a stability contract. ``deletion-test`` exits 1 unless the
verdict of `deletion_test` is regenerable, which is the line ``Verdict: regenerable`` of
the report. The table of all units is `babregen.measures.measures_table`.
"""

from __future__ import annotations

from dataclasses import dataclass

from babregen.checks import Finding, check_unit
from babregen.scan import spec_importers
from babregen.spec import Consumer, IntentItem, RegenSpec, Unit, resolve_unit

__all__ = ["DeletionResult", "deletion_test"]


@dataclass(frozen=True)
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
    gaps: tuple[Finding, ...] = ()


def _blast_row(ref: str, consumer: Consumer | None, unit: Unit) -> str:
    """One row of the blast radius: a declared consumer or a file that references the unit."""
    kind = (
        consumer.kind if consumer else ("test" if ref.startswith("tests/") else "code")
    )
    own = ref in unit.evaluations or ref in unit.unit_tests
    status = "yes" if consumer or own else "NO"
    note = (
        consumer.note if consumer else ("evaluation" if ref in unit.evaluations else "")
    )
    return f"| `{ref}` | {kind} | {status} | {note} |"


def _knowledge_row(item: IntentItem) -> str:
    """One row of the knowledge outside the implementation: an intent item."""
    return (
        f"| {item.id} | {len(item.evaluations)} | {', '.join(item.decisions) or '-'} |"
    )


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
    importers = spec_importers(spec, unit)
    declared = {c.ref: c for c in unit.consumers}
    lines = [
        f"# Deletion test: {unit.name}",
        "",
        f"File `{unit.path}`, pace {unit.pace or 'none declared'}.",
        "",
    ]
    lines += [
        "## Blast radius",
        "",
        "| consumer | kind | declared | note |",
        "|---|---|---|---|",
    ]
    for ref in sorted(set(importers) | set(declared)):
        lines.append(_blast_row(ref, declared.get(ref), unit))
    lines += [
        "",
        "## Knowledge outside the implementation",
        "",
        "| intent | evaluations | decisions |",
    ]
    lines.append("|---|---|---|")
    lines += [_knowledge_row(item) for item in unit.intent]
    errors = tuple(f for f in check_unit(spec, unit) if f.level == "error")
    lines += [""]
    if errors:
        lines += ["## Gaps", ""] + [f"- {f.id}: {f.message}" for f in errors] + [""]
        lines.append(f"Verdict: NOT regenerable yet ({len(errors)} gaps).")
    else:
        lines.append(
            f"Verdict: regenerable. {len(unit.intent)} intent items, all evaluated; "
            f"{len(set(importers) | set(declared))} dependents, all declared."
        )
    return DeletionResult("\n".join(lines), not errors, errors)
