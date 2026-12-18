# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Tests of measures.py: intent coverage and specification size."""

from __future__ import annotations

from conftest import UNIT_FILE, edit, write

from babregen import load_spec, measure_units, measures_table, unit_measures
from babregen.cli import main

HEAD = (
    "| unit | pace | coverage | decisions | consumers | code | record "
    "| decision lines | evaluation lines | spec | ratio |"
)


def test_sample_unit_is_covered_and_its_lines_are_counted(repo):
    spec = load_spec(repo)
    m = unit_measures(spec, "core.calc")
    assert (m.covered_items, m.intent_items, m.intent_coverage) == (1, 1, 1.0)
    assert (m.pace, m.decisions, m.consumers) == ("fast", 1, 2)
    lines = {
        rel: len((repo / rel).read_text(encoding="utf-8").splitlines())
        for rel in (
            "src/samplepkg/core/calc.py",
            UNIT_FILE,
            "regen/decisions/why-add.toml",
            "tests/test_regen_eval_calc.py",
        )
    }
    assert m.implementation_lines == lines["src/samplepkg/core/calc.py"]
    assert m.unit_record_lines == lines[UNIT_FILE]
    assert m.decision_lines == lines["regen/decisions/why-add.toml"]
    assert m.evaluation_lines == lines["tests/test_regen_eval_calc.py"]
    assert m.specification_lines == sum(lines.values()) - m.implementation_lines
    assert m.ratio == round(m.specification_lines / m.implementation_lines, 1)


def test_an_item_whose_evaluation_does_not_exist_is_not_covered(repo):
    edit(repo, UNIT_FILE, 'evaluations = ["test_add"]', 'evaluations = ["test_gone"]')
    assert unit_measures(load_spec(repo), "core.calc").covered_items == 0
    edit(repo, UNIT_FILE, 'evaluations = ["test_gone"]', "evaluations = []")
    assert unit_measures(load_spec(repo), "core.calc").intent_coverage == 0.0


def test_a_decision_cited_twice_counts_once(repo):
    path = repo / UNIT_FILE
    path.write_text(
        path.read_text(encoding="utf-8").replace(
            "[[consumers]]",
            '[[intent]]\nid = "C-2"\nscope = "add"\ninvariant = "commutative"\n'
            'reason = "algebra"\nevaluations = ["test_add"]\ndecisions = ["why-add"]\n\n'
            "[[consumers]]",
            1,
        ),
        encoding="utf-8",
    )
    m = unit_measures(load_spec(repo), "core.calc")
    assert m.intent_items == 2 and m.covered_items == 2
    assert m.decision_lines == len(
        (repo / "regen/decisions/why-add.toml").read_text().splitlines()
    )


def test_an_item_naming_a_test_method_is_covered(repo):
    write(
        repo,
        "tests/test_regen_eval_calc.py",
        """
        import pytest

        pytestmark = pytest.mark.regen


        class TestK:
            def test_k(self):
                pass

            def helper(self):
                pass
        """,
    )
    edit(
        repo, UNIT_FILE, 'evaluations = ["test_add"]', 'evaluations = ["TestK::test_k"]'
    )
    assert unit_measures(load_spec(repo), "core.calc").covered_items == 1
    edit(repo, UNIT_FILE, "TestK::test_k", "TestK::helper")  # not a test
    assert unit_measures(load_spec(repo), "core.calc").covered_items == 0
    edit(repo, UNIT_FILE, "TestK::helper", "test_k")  # a method is not a function
    assert unit_measures(load_spec(repo), "core.calc").covered_items == 0


def test_an_evaluation_file_that_does_not_parse_covers_nothing(repo):
    write(repo, "tests/test_regen_eval_calc.py", "def test_add(:\n")
    assert unit_measures(load_spec(repo), "core.calc").covered_items == 0


def add_unit(repo, stem, pace, consumers=0):
    pace_line = f'pace = "{pace}"\n' if pace else ""
    body = "".join(
        f'\n[[consumers]]\nref = "x{n}"\nkind = "external"\n' for n in range(consumers)
    )
    write(repo, f"regen/units/{stem}.toml", f'summary = "S."\n{pace_line}{body}')


def test_the_table_lists_slow_medium_fast_then_no_pace_then_by_name(repo):
    add_unit(repo, "app.main", "slow")
    add_unit(repo, "app.b", "fast")
    add_unit(repo, "app.a", "medium")
    add_unit(repo, "core.nopace", None)
    add_unit(repo, "core.warp", "warp")
    assert [m.unit for m in measure_units(load_spec(repo))] == [
        "samplepkg.app.main",
        "samplepkg.app.a",
        "samplepkg.app.b",
        "samplepkg.core.calc",
        "samplepkg.core.nopace",
        "samplepkg.core.warp",
    ]
    rows = [
        line.split(" | ")[:2] for line in measures_table(load_spec(repo)).splitlines()
    ]
    assert [(r[0].removeprefix("| "), r[1]) for r in rows[2:-1]] == [
        ("samplepkg.app.main", "slow"),
        ("samplepkg.app.a", "medium"),
        ("samplepkg.app.b", "fast"),
        ("samplepkg.core.calc", "fast"),
        ("samplepkg.core.nopace", "none"),
        ("samplepkg.core.warp", "warp"),
    ]


def test_the_table_has_the_columns_of_the_adr_and_a_total_row(repo, capsys):
    add_unit(repo, "app.main", "slow", consumers=3)
    table = measures_table(load_spec(repo))
    lines = table.splitlines()
    assert lines[0] == HEAD and lines[1].count("|") == lines[0].count("|")
    assert (
        lines[2]
        == "| samplepkg.app.main | slow | 0/0 | 0 | 3 | 8 | 14 | 0 | 0 | 14 | 1.8 |"
    )
    assert (
        lines[3]
        == "| samplepkg.core.calc | fast | 1/1 | 1 | 2 | 10 | 23 | 9 | 9 | 41 | 4.1 |"
    )
    assert lines[4] == "| total | - | 1/1 | 1 | 5 | 18 | 37 | 9 | 9 | 55 | 3.1 |"
    # the table is a section of check, after its output and with its exit code
    code = main(["--root", str(repo), "check"])
    check = capsys.readouterr().out
    assert main(["--root", str(repo), "check", "--measures"]) == code
    assert capsys.readouterr().out == check + "\nmeasures:\n" + table + "\n"


def test_the_table_has_a_total_row_for_one_unit_too(repo):
    lines = measures_table(load_spec(repo)).splitlines()
    assert (
        lines[2].replace("samplepkg.core.calc", "total").replace("fast", "-")
        == lines[3]
    )


def cells(line):
    """The cells of one row of the table."""
    return [cell.strip() for cell in line.strip("|").split("|")]


def test_the_total_row_sums_the_counts_of_the_rows_and_divides_the_sums(repo):
    add_unit(repo, "app.main", "slow", consumers=3)
    add_unit(repo, "app.b", "fast", consumers=1)
    spec = load_spec(repo)
    rows = measure_units(spec)
    assert len(rows) == 3
    lines = measures_table(spec).splitlines()
    total = cells(lines[-1])
    assert total[:2] == ["total", "-"]
    assert total[2] == (
        f"{sum(m.covered_items for m in rows)}/{sum(m.intent_items for m in rows)}"
    )
    sums = [
        sum(getattr(m, field) for m in rows)
        for field in (
            "decisions",
            "consumers",
            "implementation_lines",
            "unit_record_lines",
            "decision_lines",
            "evaluation_lines",
            "specification_lines",
        )
    ]
    assert total[3:10] == [str(n) for n in sums]
    # The ratio is that of the sums, not the mean of the ratios.
    assert total[10] == f"{sums[-1] / sums[2]:.1f}"
    assert total[10] != f"{sum(m.ratio for m in rows) / len(rows):.1f}"


def test_a_repository_without_units_has_a_total_row_of_zeros(repo):
    (repo / UNIT_FILE).unlink()
    spec = load_spec(repo)
    assert measure_units(spec) == []
    lines = measures_table(spec).splitlines()
    assert cells(lines[-1]) == ["total", "-", "0/0", *["0"] * 7, "0.0"]


def test_the_rows_of_the_table_are_the_measures_of_the_units(repo):
    spec = load_spec(repo)
    rows = measure_units(spec)
    assert [m.unit for m in rows] == ["samplepkg.core.calc"]
    row = cells(measures_table(spec).splitlines()[2])
    m = rows[0]
    assert row == [
        m.unit,
        m.pace,
        f"{m.covered_items}/{m.intent_items}",
        str(m.decisions),
        str(m.consumers),
        str(m.implementation_lines),
        str(m.unit_record_lines),
        str(m.decision_lines),
        str(m.evaluation_lines),
        str(m.specification_lines),
        f"{m.ratio:.1f}",
    ]
