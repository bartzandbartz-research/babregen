# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of the two lists of a judgement (`babregen.decide.panels`)."""

from __future__ import annotations

import pytest
from conftest import git_available
from walk_project import UNIT, controls, mutation, planned, project, put, rescored, run

from babregen import load_spec
from babregen.decide import panels, runs

pytestmark = pytest.mark.regen


@pytest.mark.parametrize(
    ("crash", "said"),
    [
        (["t.py:3: assert 0.25 == 0.5"], "wrong value: expected 0.5, got 0.25"),
        (
            [
                "t.py:3: assert False",
                "+  where False = isclose(0.123456789, 2.0, rel=1)",
            ],
            "wrong value: expected 2, got 0.123457",
        ),
        (
            ["t.py:3: Failed: DID NOT RAISE <class 'TypeError'>"],
            "no error: TypeError was expected",
        ),
        (
            ["m.py:104: ZeroDivisionError: division by zero"],
            "error in the rebuild: ZeroDivisionError: division by zero (line 104)",
        ),
        (["t.py:3: AssertionError: odd"], "AssertionError: odd"),
    ],
)
def test_a_plain_line_says_how_an_evaluation_failed(crash, said):
    assert panels._plain(crash, "m.py") == said


@pytest.mark.skipif(not git_available(), reason="git is not installed")
def test_failures_are_grouped_by_intent_item_with_one_plain_line_each(tmp_path):
    root = project(tmp_path / "demo")
    planned(root, failures=1)
    controls(root)
    mutation(root)
    name = run(root, 1, False)
    failed = "".join(
        f"FAILED tests/test_regen_eval_calc.py::test_add[{n}]\n    one\n"
        for n in (1, 2)
    )
    failed += "FAILED tests/test_regen_eval_calc.py::test_other\n    two\n"
    put(
        root,
        f"regen/runs/study/{name}/evaluations-1.txt",
        f"babregen: failing evaluations\n{failed}",
    )
    rescored(root, name)
    spec = load_spec(root)
    case = runs.read_run(root / "regen/runs/study" / name)
    first = spec.units[UNIT].intent[0]
    assert panels.failed_ids(spec, UNIT, case) == [first.id]
    piece = panels.what_failed(spec, UNIT, case)
    assert piece["said"].startswith("3 checks of 2 evaluations failed.")
    named, rest = piece["groups"]
    assert (named["id"], rest["id"]) == (first.id, "")
    assert named["open"] and not rest["open"] and not named["named"]
    (row,) = named["rows"]
    assert row["cases"] == ["1", "2"] and row["line"] == "one"
    assert row["test"].startswith("tests/test_regen_eval_calc.py:")
    assert "def test_add" in row["code"]
    marked = panels.name_groups(piece, [first.id])
    assert marked["groups"][0]["named"] and "(the advice names it)" in marked["short"]


def test_the_records_are_the_whole_bundle_as_sections():
    bundle = (
        "Task.\n\n## Intent\n\n### CAL-1\n\n- invariant: Adds.\n\n### CAL-2\n\n"
        "- invariant: Subtracts.\n\n## Public contract\n\n```python\n## no heading\n"
        "def add(a, b): ...\n```\n"
    )
    piece = panels.records_panel(
        bundle,
        title="The records",
        said="s",
        path="r.md",
        lines={"CAL-1": 5},
        named=(17, 17),
        failed=["CAL-2"],
    )
    sections = {s["name"]: s for s in piece["sections"]}
    assert list(sections) == [
        "What the model is asked to do",
        "Intent",
        "Public contract",
    ]
    one, two = sections["Intent"]["entries"]
    assert one["fields"] == [["invariant", "Adds."]] and one["at"] == "r.md:5"
    assert not one["open"] and two["open"] and two["mark"] == "its evaluations failed"
    contract = sections["Public contract"]
    assert contract["mark"] == "named by the advice" and contract["open"]
    assert ">   17  def add(a, b): ..." in contract["window"]
    assert piece["text"] == bundle
