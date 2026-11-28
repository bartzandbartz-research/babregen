# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of the unit babregen.reports (regen/units/reports.toml).

These are characterisation tests: they pin the behaviour of the module at the release
0.15 and make no claim that it is the only correct one. They bind to the public contract
(`deletion_test` and `DeletionResult`) and build every repository with
`babregen.make_sample_repo`. They fix the exact Markdown of the report on the
unmodified sample repository and on modified ones, the fields of the result and the
verdict line. The Markdown of the unmodified and of the broken sample repository is read
from the golden files of the test suite.
"""

from __future__ import annotations

import dataclasses
from pathlib import Path

import pytest

from babregen import load_spec, make_sample_repo
from babregen.reports import DeletionResult, deletion_test
from babregen.spec import SpecError

pytestmark = pytest.mark.regen

UNIT = "samplepkg.core.calc"
RECORD = "regen/units/core.calc.toml"
GOLDEN = Path(__file__).parent / "golden"

HEAD = """\
# Deletion test: samplepkg.core.calc

File `src/samplepkg/core/calc.py`, pace {pace}.

## Blast radius

| consumer | kind | declared | note |
|---|---|---|---|
"""
CALL_ROWS = """\
| `docs/guide.qmd` | doc | yes | teaches add |
"""
MAIN_ROW = "| `src/samplepkg/app/main.py` | code | yes | sums values with add |\n"
EVAL_ROW = "| `tests/test_regen_eval_calc.py` | test | yes | evaluation |\n"
KNOWLEDGE = """
## Knowledge outside the implementation

| intent | evaluations | decisions |
|---|---|---|
"""


@pytest.fixture
def repo(tmp_path):
    return make_sample_repo(tmp_path / "repo")


def report(root: Path, name: str = UNIT) -> DeletionResult:
    return deletion_test(load_spec(root), name)


def edit_record(root: Path, old: str, new: str) -> None:
    path = root / RECORD
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new), encoding="utf-8")


def test_the_unmodified_sample_repository_gives_the_golden_report(repo):
    expected = (GOLDEN / "clean-deletion-test.txt").read_text(encoding="utf-8")
    assert report(repo).markdown + "\n" == expected


def test_a_repository_with_a_hidden_consumer_gives_the_golden_report(repo):
    (repo / "src/samplepkg/core").joinpath("bad.py").write_text(
        "from samplepkg.app import main\n", encoding="utf-8"
    )
    (repo / "scripts").mkdir(exist_ok=True)
    (repo / "scripts/use_it.py").write_text(
        "from samplepkg.core import calc\n", encoding="utf-8"
    )
    (repo / "docs/guide.qmd").write_text("nothing here\n", encoding="utf-8")
    expected = (GOLDEN / "broken-deletion-test.txt").read_text(encoding="utf-8")
    assert report(repo).markdown + "\n" == expected


def test_the_result_of_a_regenerable_unit_has_its_three_fields(repo):
    result = report(repo)
    assert isinstance(result, DeletionResult)
    assert [f.name for f in dataclasses.fields(result)] == [
        "markdown",
        "regenerable",
        "gaps",
    ]
    assert isinstance(result.markdown, str)
    assert result.regenerable is True
    assert result.gaps == ()


def test_the_result_is_frozen(repo):
    result = report(repo)
    with pytest.raises(dataclasses.FrozenInstanceError):
        result.regenerable = False  # type: ignore[misc]


def test_the_report_has_no_trailing_newline_and_is_repeatable(repo):
    first = report(repo).markdown
    assert not first.endswith("\n")
    assert first.splitlines()[-1].startswith("Verdict: ")
    assert report(repo).markdown == first


def test_the_verdict_line_of_a_regenerable_unit_counts_intent_and_dependents(repo):
    last = report(repo).markdown.splitlines()[-1]
    assert last == (
        "Verdict: regenerable. 1 intent items, all evaluated; 3 dependents, all declared."
    )


def test_the_unit_is_found_by_its_unique_suffix(repo):
    full = report(repo, UNIT)
    assert report(repo, "core.calc") == full
    assert report(repo, "calc") == full


def test_an_unknown_unit_raises_a_spec_error_naming_it(repo):
    with pytest.raises(SpecError, match="unknown unit"):
        report(repo, "nope")


def test_an_undeclared_consumer_is_a_gap_and_the_verdict_names_their_number(repo):
    (repo / "scripts").mkdir()
    (repo / "scripts/use_it.py").write_text(
        "from samplepkg.core.calc import add\n", encoding="utf-8"
    )
    result = report(repo)
    assert result.regenerable is False
    assert len(result.gaps) == 1
    gap = result.gaps[0]
    assert type(gap).__name__ == "Finding"
    assert (gap.id, gap.level) == ("DELETE01", "error")
    assert gap.message == (
        "scripts/use_it.py depends on the unit but is not a declared consumer"
    )
    expected = (
        HEAD.format(pace="fast")
        + CALL_ROWS
        + "| `scripts/use_it.py` | code | NO |  |\n"
        + MAIN_ROW
        + EVAL_ROW
        + KNOWLEDGE
        + "| C-1 | 1 | why-add |\n"
        + "\n## Gaps\n\n"
        + "- DELETE01: scripts/use_it.py depends on the unit but is not a declared "
        + "consumer\n\n"
        + "Verdict: NOT regenerable yet (1 gaps)."
    )
    assert result.markdown == expected


def test_an_undeclared_test_file_is_listed_with_kind_test_and_declared_no(repo):
    (repo / "tests/test_uses_calc.py").write_text(
        "from samplepkg.core.calc import add\n", encoding="utf-8"
    )
    result = report(repo)
    assert "| `tests/test_uses_calc.py` | test | NO |  |\n" in result.markdown
    assert [f.id for f in result.gaps] == ["DELETE01"]


def test_a_declared_external_consumer_is_listed_and_does_not_block(repo):
    with (repo / RECORD).open("a", encoding="utf-8") as fh:
        fh.write(
            '\n[[consumers]]\nref = "downstream:src/use.py"\nkind = "external"\n'
            'note = "reads add"\n'
        )
    result = report(repo)
    expected = (
        HEAD.format(pace="fast")
        + CALL_ROWS
        + "| `downstream:src/use.py` | external | yes | reads add |\n"
        + MAIN_ROW
        + EVAL_ROW
        + KNOWLEDGE
        + "| C-1 | 1 | why-add |\n"
        + "\n"
        + "Verdict: regenerable. 1 intent items, all evaluated; "
        + "4 dependents, all declared."
    )
    assert result.markdown == expected
    assert result.regenerable and result.gaps == ()


def test_a_declared_consumer_that_no_longer_imports_the_unit_still_counts(repo):
    (repo / "src/samplepkg/app/main.py").write_text("print(3)\n", encoding="utf-8")
    result = report(repo)
    assert MAIN_ROW in result.markdown
    assert result.regenerable is True
    assert result.markdown.splitlines()[-1].endswith("3 dependents, all declared.")


def test_a_missing_pace_is_a_gap_and_is_named_in_the_header(repo):
    edit_record(repo, 'pace = "fast"\n', "")
    result = report(repo)
    assert "File `src/samplepkg/core/calc.py`, pace none declared." in result.markdown
    assert result.regenerable is False
    assert [f.id for f in result.gaps] == ["PACE01"]
    assert result.markdown.endswith(
        "\n## Gaps\n\n"
        "- PACE01: declares no pace (fast, medium or slow)\n\n"
        "Verdict: NOT regenerable yet (1 gaps)."
    )


def test_an_intent_item_without_evaluation_shows_zero_and_is_a_gap(repo):
    edit_record(repo, 'evaluations = ["test_add"]\n', "evaluations = []\n")
    result = report(repo)
    assert "| C-1 | 0 | why-add |\n" in result.markdown
    assert result.regenerable is False
    assert result.gaps
    assert all(f.level == "error" for f in result.gaps)
    assert result.markdown.splitlines()[-1] == (
        f"Verdict: NOT regenerable yet ({len(result.gaps)} gaps)."
    )


def test_an_intent_item_without_decisions_shows_a_dash(repo):
    edit_record(repo, 'decisions = ["why-add"]\n', "")
    result = report(repo)
    assert "| C-1 | 1 | - |\n" in result.markdown


def test_the_gaps_section_lists_exactly_the_gaps_of_the_result(repo):
    edit_record(repo, 'pace = "fast"\n', "")
    (repo / "scripts").mkdir()
    (repo / "scripts/use_it.py").write_text(
        "from samplepkg.core.calc import add\n", encoding="utf-8"
    )
    result = report(repo)
    assert len(result.gaps) == 2
    section = result.markdown.split("## Gaps\n\n", 1)[1]
    listed = section.split("\n\nVerdict: ", 1)[0].splitlines()
    assert listed == [f"- {f.id}: {f.message}" for f in result.gaps]
    assert result.markdown.endswith("Verdict: NOT regenerable yet (2 gaps).")
