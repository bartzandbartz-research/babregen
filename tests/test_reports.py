# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Tests of reports.py and compact.py, with golden Markdown from the pre-port tool."""

from __future__ import annotations

import pytest
from conftest import UNIT_FILE, edit, golden, write

from babregen import (
    SpecError,
    compaction_report,
    deletion_test,
    load_spec,
    measures_table,
)
from babregen.compact import compaction_summary


def test_golden_measures_and_deletion_report_on_the_clean_sample(repo):
    spec = load_spec(repo)
    assert measures_table(spec) + "\n" == golden("clean-measures.txt")
    assert deletion_test(spec, "core.calc").markdown + "\n" == golden(
        "clean-deletion-test.txt"
    )


def test_golden_reports_on_the_broken_sample(broken_repo):
    spec = load_spec(broken_repo)
    assert measures_table(spec) + "\n" == golden("broken-measures.txt")
    assert deletion_test(spec, "core.calc").markdown + "\n" == golden(
        "broken-deletion-test.txt"
    )


def test_deletion_report_verdict_follows_gaps(repo):
    assert (
        "Verdict: regenerable" in deletion_test(load_spec(repo), "core.calc").markdown
    )
    write(repo, "scripts/use_it.py", "from samplepkg.core.calc import add\n")
    report = deletion_test(load_spec(repo), "core.calc").markdown
    assert "NOT regenerable" in report
    assert "| `scripts/use_it.py` | code | NO |" in report
    assert "Verdict: NOT regenerable yet (1 gaps)." in report
    assert "## Gaps" in report and "- DELETE01:" in report


def test_deletion_test_returns_the_report_the_verdict_and_the_gaps(repo):
    spec = load_spec(repo)
    clean = deletion_test(spec, "core.calc")
    assert clean.regenerable and clean.gaps == ()
    assert clean.markdown == deletion_test(spec, "core.calc").markdown
    write(repo, "scripts/use_it.py", "from samplepkg.core.calc import add\n")
    gap = deletion_test(load_spec(repo), "core.calc")
    assert not gap.regenerable and [f.id for f in gap.gaps] == ["DELETE01"]
    assert "Verdict: NOT regenerable yet (1 gaps)." in gap.markdown


def test_deletion_report_lists_external_consumers_and_unknown_unit(repo):
    with (repo / UNIT_FILE).open("a", encoding="utf-8") as fh:
        fh.write('\n[[consumers]]\nref = "downstream:src/use.py"\nkind = "external"\n')
    report = deletion_test(load_spec(repo), "core.calc").markdown
    assert "| `downstream:src/use.py` | external | yes |" in report
    with pytest.raises(SpecError, match="unknown unit"):
        deletion_test(load_spec(repo), "nope")


def test_compaction_reports_stale_consumer(repo):
    write(repo, "src/samplepkg/app/main.py", "print(3)\n")
    findings = compaction_report(load_spec(repo))
    # The edge app -> core is unused now as well: compaction is every COMPACT finding.
    assert [f.id for f in findings] == ["COMPACT02", "COMPACT07"]
    assert {f.level for f in findings} == {"warning"}


def test_compaction_reports_orphan_decisions_but_not_review_dates(repo):
    write(
        repo,
        "regen/decisions/orphan.toml",
        (repo / "regen/decisions/why-add.toml").read_text(),
    )
    findings = compaction_report(load_spec(repo))
    assert [f.id for f in findings] == ["COMPACT06"]
    edit(repo, "regen/decisions/why-add.toml", "2099-01-01", "2020-01-01")
    assert [f.id for f in compaction_report(load_spec(repo))] == ["COMPACT06"]


def test_compaction_summary_counts_the_candidates(broken_repo):
    assert compaction_summary([]) == "regen compact: 0 candidates"
    findings = compaction_report(load_spec(broken_repo))
    assert compaction_summary(findings) == f"regen compact: {len(findings)} candidates"


def test_a_missing_or_invalid_pace_is_listed_and_reported_not_a_traceback(repo):
    edit(repo, UNIT_FILE, 'pace = "fast"\n', "")
    spec = load_spec(repo)
    assert "pace none declared." in deletion_test(spec, "core.calc").markdown
    edit(
        repo,
        UNIT_FILE,
        'summary = "Adds numbers."',
        'summary = "Adds numbers."\npace = "warp"',
    )
    spec = load_spec(repo)
    result = deletion_test(spec, "core.calc")
    assert not result.regenerable and [f.id for f in result.gaps] == ["PACE02"]
