# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of the unit babregen.measures (regen/units/measures.toml).

These are characterisation tests: they pin the behaviour of the module at the release,
not a specification derived from first principles. They bind to the public contract
only (`unit_measures`, `measure_units`, `measures_table` and the properties of
`UnitMeasures`) and build every repository with `babregen.make_sample_repo`. They pin
the exact counts of coverage and specification size, the exact Markdown table, the order
of the rows, the rounding of the ratio and the error for an unknown unit.
"""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path

import pytest

from babregen import load_spec, make_sample_repo
from babregen.measures import (
    FORMAT,
    UnitMeasures,
    measure_units,
    measures_document,
    measures_table,
    unit_measures,
)
from babregen.spec import SpecError

pytestmark = pytest.mark.regen

UNIT = "samplepkg.core.calc"
RECORD = "regen/units/core.calc.toml"
HEAD = (
    "| unit | pace | coverage | decisions | consumers | code | record "
    "| decision lines | evaluation lines | spec | ratio |"
)
RULE = "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"

# The sample repository as shipped: ten lines of code, 23 of record, 9 of decision and
# 9 of evaluation file.
SAMPLE_TABLE = (
    f"{HEAD}\n{RULE}\n"
    "| samplepkg.core.calc | fast | 1/1 | 1 | 2 | 10 | 23 | 9 | 9 | 41 | 4.1 |\n"
    "| total | - | 1/1 | 1 | 2 | 10 | 23 | 9 | 9 | 41 | 4.1 |"
)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    return make_sample_repo(tmp_path / "demo")


def _edit(root: Path, rel: str, old: str, new: str) -> None:
    path = root / rel
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


def _write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _add_item(root: Path, number: int, evaluations: str, decisions: str) -> None:
    _edit(
        root,
        RECORD,
        "[[consumers]]",
        f'[[intent]]\nid = "C-{number}"\nscope = "add"\ninvariant = "x"\n'
        f'reason = "y"\nevaluations = {evaluations}\ndecisions = {decisions}\n\n'
        "[[consumers]]",
    )


def _add_unit(root: Path, leaf: str, pace: str, code: str = "X = 1\n") -> None:
    _write(root, f"src/samplepkg/core/{leaf}.py", code)
    _write(
        root,
        f"regen/units/core.{leaf}.toml",
        f'summary = "s"\npace = "{pace}"\npublic = ["X"]\ndepends_on = []\n'
        'evaluations = []\n\n[[intent]]\nid = "I-1"\nscope = "X"\ninvariant = "i"\n'
        'reason = "r"\nevaluations = []\n',
    )


def test_the_sample_unit_has_exact_counts(repo):
    m = unit_measures(load_spec(repo), UNIT)
    assert m == UnitMeasures(
        unit=UNIT,
        pace="fast",
        intent_items=1,
        covered_items=1,
        decisions=1,
        consumers=2,
        implementation_lines=10,
        unit_record_lines=23,
        decision_lines=9,
        evaluation_lines=9,
    )
    assert m.intent_coverage == 1.0
    assert m.specification_lines == 41
    assert m.ratio == 4.1


@pytest.mark.parametrize("field", ["unit", "intent_items", "covered_items"])
def test_the_measures_of_a_unit_are_frozen(repo, field):
    m = unit_measures(load_spec(repo), UNIT)
    before = getattr(m, field)
    with pytest.raises(dataclasses.FrozenInstanceError):
        setattr(m, field, "changed")
    assert getattr(m, field) == before


def test_the_table_of_the_sample_repository_is_exact(repo):
    assert measures_table(load_spec(repo)) == SAMPLE_TABLE


SAMPLE_OBJECT = {
    "unit": UNIT,
    "pace": "fast",
    "intent_items": 1,
    "covered_items": 1,
    "decisions": 1,
    "consumers": 2,
    "implementation_lines": 10,
    "unit_record_lines": 23,
    "decision_lines": 9,
    "evaluation_lines": 9,
    "intent_coverage": 1.0,
    "specification_lines": 41,
    "ratio": 4.1,
}


def test_the_document_holds_every_value_of_every_unit_and_the_total(repo):
    document = measures_document(load_spec(repo))
    assert list(document) == ["format", "units", "total", "table"]
    assert document["format"] == FORMAT == 1
    assert document["units"] == [SAMPLE_OBJECT]
    assert list(document["units"][0]) == list(
        SAMPLE_OBJECT
    )  # the order is the contract
    assert document["total"] == {**SAMPLE_OBJECT, "unit": "total", "pace": None}
    assert json.loads(json.dumps(document)) == document


def test_the_document_orders_the_units_like_the_table_and_shares_the_sums(repo):
    _add_unit(repo, "slow1", "slow", code="X = 1\nY = 2\n")
    _add_item(repo, 2, "[]", "[]")
    document = measures_document(load_spec(repo))
    assert [u["unit"] for u in document["units"]] == [
        "samplepkg.core.slow1",
        UNIT,
    ]
    total = document["total"]
    assert total["intent_items"] == sum(u["intent_items"] for u in document["units"])
    assert total["intent_coverage"] == total["covered_items"] / total["intent_items"]
    assert total["ratio"] == round(
        total["specification_lines"] / total["implementation_lines"], 1
    )
    again = measures_document(load_spec(repo))
    assert json.dumps(again) == json.dumps(document)


def test_a_unit_without_a_pace_has_an_empty_pace_in_the_document(repo):
    _edit(repo, RECORD, 'pace = "fast"\n', "")
    (unit,) = measures_document(load_spec(repo))["units"]
    assert unit["pace"] == ""


def test_a_unit_is_found_by_a_unique_suffix_or_by_the_unit_object(repo):
    spec = load_spec(repo)
    full = unit_measures(spec, UNIT)
    assert unit_measures(spec, "core.calc") == full
    assert unit_measures(spec, "calc") == full
    assert unit_measures(spec, spec.units[UNIT]) == full


def test_an_unknown_unit_raises_spec_error(repo):
    with pytest.raises(SpecError):
        unit_measures(load_spec(repo), "nope")


def test_an_item_without_evaluations_is_not_covered(repo):
    _edit(repo, RECORD, 'evaluations = ["test_add"]', "evaluations = []")
    m = unit_measures(load_spec(repo), UNIT)
    assert (m.covered_items, m.intent_items, m.intent_coverage) == (0, 1, 0.0)
    assert "| 0/1 |" in measures_table(load_spec(repo))


def test_an_item_naming_an_undefined_evaluation_is_not_covered(repo):
    _edit(repo, RECORD, 'evaluations = ["test_add"]', 'evaluations = ["test_gone"]')
    m = unit_measures(load_spec(repo), UNIT)
    assert (m.covered_items, m.intent_items) == (0, 1)


def test_one_undefined_evaluation_among_defined_ones_uncovers_the_item(repo):
    _edit(repo, RECORD, 'evaluations = ["test_add"]', 'evaluations = ["test_add", "x"]')
    assert unit_measures(load_spec(repo), UNIT).covered_items == 0


def test_coverage_is_the_share_of_covered_items(repo):
    _add_item(repo, 2, '["test_add"]', '["why-add"]')
    _add_item(repo, 3, "[]", '["why-add"]')
    _add_item(repo, 4, '["test_gone"]', '["why-add"]')
    m = unit_measures(load_spec(repo), UNIT)
    assert (m.covered_items, m.intent_items) == (2, 4)
    assert m.intent_coverage == 0.5


def test_a_unit_without_intent_items_has_coverage_one(tmp_path):
    root = make_sample_repo(tmp_path / "demo")
    _write(
        root,
        RECORD,
        'summary = "s"\npace = "fast"\npublic = ["add"]\ndepends_on = []\n'
        'evaluations = ["tests/test_regen_eval_calc.py"]\n',
    )
    m = unit_measures(load_spec(root), UNIT)
    assert (m.intent_items, m.covered_items, m.intent_coverage) == (0, 0, 1.0)
    assert m.decisions == 0 and m.decision_lines == 0


def test_a_decision_cited_twice_counts_once_and_its_lines_once(repo):
    _add_item(repo, 2, '["test_add"]', '["why-add"]')
    m = unit_measures(load_spec(repo), UNIT)
    assert (m.intent_items, m.decisions, m.decision_lines) == (2, 1, 9)


def test_an_item_without_a_decision_adds_no_decision_lines(repo):
    _edit(repo, RECORD, 'decisions = ["why-add"]', "decisions = []")
    m = unit_measures(load_spec(repo), UNIT)
    assert (m.decisions, m.decision_lines) == (0, 0)
    assert m.specification_lines == m.unit_record_lines + m.evaluation_lines


def test_a_missing_implementation_counts_zero_lines_and_ratio_zero(repo):
    (repo / "src/samplepkg/core/calc.py").unlink()
    m = unit_measures(load_spec(repo), UNIT)
    assert m.implementation_lines == 0
    assert m.ratio == 0.0
    assert m.specification_lines == 41


def test_the_ratio_is_rounded_to_one_decimal(repo):
    # 41 specification lines over 6 lines of code is 6.8333.
    _edit(
        repo, "src/samplepkg/core/calc.py", "\n\n\ndef _helper():\n    return 1\n", ""
    )
    m = unit_measures(load_spec(repo), UNIT)
    assert m.implementation_lines == 6
    assert m.ratio == 6.8
    assert measures_table(load_spec(repo)).splitlines()[2].endswith("| 41 | 6.8 |")


def test_rows_run_slow_then_medium_then_fast_and_by_name(repo):
    _add_unit(repo, "zeta", "slow")
    _add_unit(repo, "alpha", "slow")
    _add_unit(repo, "mid", "medium")
    spec = load_spec(repo)
    assert [m.unit for m in measure_units(spec)] == [
        "samplepkg.core.alpha",
        "samplepkg.core.zeta",
        "samplepkg.core.mid",
        UNIT,
    ]


def test_the_total_row_sums_the_counts_and_takes_the_share_of_the_sums(repo):
    _add_unit(repo, "zeta", "slow", code="X = 1\nY = 2\n")
    table = measures_table(load_spec(repo)).splitlines()
    assert table[:2] == [HEAD, RULE]
    assert [line.split(" | ")[0] for line in table[2:]] == [
        "| samplepkg.core.zeta",
        "| samplepkg.core.calc",
        "| total",
    ]
    rows = [[c.strip() for c in line.strip("|").split("|")] for line in table[2:]]
    zeta, calc, total = rows
    assert zeta[1:6] == ["slow", "0/1", "0", "0", "2"]
    assert total[1:3] == ["-", "1/2"]
    for column in (3, 4, 5, 6, 7, 8, 9):
        assert int(total[column]) == int(zeta[column]) + int(calc[column])
    assert total[10] == f"{int(total[9]) / int(total[5]):.1f}"


def test_the_document_holds_the_cells_of_the_table(repo):
    spec = load_spec(repo)
    table = measures_document(spec)["table"]
    lines = [
        [cell.strip() for cell in line.strip("|").split("|")]
        for line in measures_table(spec).splitlines()
    ]
    assert table["header"] == lines[0]
    assert table["rows"] == lines[2:]
    assert table["rows"][-1][0] == "total" and len(table["rows"]) == 2
