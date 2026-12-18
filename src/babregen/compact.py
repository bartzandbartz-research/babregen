# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The sediment of the spec: the COMPACT findings of the checks."""

from __future__ import annotations

from collections.abc import Sequence

from babregen.checks import Finding, run_checks
from babregen.spec import RegenSpec

__all__ = ["compaction_report", "compaction_summary"]


def compaction_report(spec: RegenSpec) -> list[Finding]:
    """The sediment of the spec: what could be removed, merged or has to be re-examined.

    Compaction is a filter of the checks, not a second check: it returns exactly the
    findings of `run_checks` whose ID starts with ``COMPACT``, in their order. They are an
    allowed subpackage or edge that nothing uses (``COMPACT01``, ``COMPACT02``), a known
    cycle that is gone (``COMPACT03``), a ``depends_on`` entry the module does not import
    (``COMPACT04``), an evaluation no intent item names (``COMPACT05``), an active
    decision nobody cites (``COMPACT06``) and a consumer that no longer references its
    unit (``COMPACT07``).

    Args:
        spec: The loaded spec.

    Returns:
        list[Finding]: Warnings only. An empty list means nothing to compact.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import compaction_report, load_spec, make_sample_repo

        with TemporaryDirectory() as tmp:
            root = make_sample_repo(Path(tmp) / "demo")
            print(compaction_report(load_spec(root)))
            (root / "src/samplepkg/app/main.py").write_text("print(3)\\n")
            for finding in compaction_report(load_spec(root)):
                print(finding.format())
        ```
    """
    return [f for f in run_checks(spec) if f.id.startswith("COMPACT")]


def compaction_summary(findings: Sequence[Finding]) -> str:
    """The summary line of ``babregen check --compact``.

    Args:
        findings: The result of `compaction_report`.

    Returns:
        str: ``regen compact: N candidates``.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import compaction_report, load_spec, make_sample_repo
        from babregen.compact import compaction_summary

        with TemporaryDirectory() as tmp:
            spec = load_spec(make_sample_repo(Path(tmp) / "demo"))
            print(compaction_summary(compaction_report(spec)))
        ```
    """
    return f"regen compact: {len(findings)} candidates"
