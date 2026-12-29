# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of the two lists of a judgement (`babregen.decide.panels`)."""

from __future__ import annotations

import pytest
from conftest import git_available
from walk_project import (
    UNIT,
    controls,
    git,
    mutation,
    planned,
    project,
    put,
    rescored,
    run,
)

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
    assert named["open"] and not rest["open"]
    (row,) = named["rows"]
    assert row["cases"] == ["1", "2"] and row["line"] == "one"
    assert row["test"].startswith("tests/test_regen_eval_calc.py:")
    assert "def test_add" in row["code"]


def test_the_items_about_the_changed_function_are_marked():
    bundle = (
        "Task.\n\n## Intent\n\n### CAL-1\n\n- scope: add, total\n- invariant: Adds.\n\n"
        "### CAL-2\n\n- scope: address\n- invariant: Finds.\n"
    )
    about = {"title": "t", "said": "s", "path": "r.md", "lines": {}, "function": "add"}
    (intent,) = [
        s for s in panels.records_panel(bundle, **about)["sections"] if s.get("entries")
    ]
    one, two = intent["entries"]
    # the whole name counts, and without an advice the marked item is open
    assert (one["mark"], two["mark"]) == ("about the changed function", "")
    assert one["open"] and not two["open"] and intent["open"]
    (intent,) = [
        s
        for s in panels.records_panel(bundle, named=(13, 13), **about)["sections"]
        if s.get("entries")
    ]
    one, two = intent["entries"]  # an advice that names a passage opens that one alone
    assert one["mark"] and not one["open"] and two["open"]


def test_a_change_is_judged_by_the_sentences_and_tests_of_its_function():
    bundle = (
        "Task.\n\n## Intent\n\n### CAL-1\n\n- scope: add, total\n- invariant: Adds.\n"
        "- evaluations: test_add, test_total\n\n### CAL-2\n\n- scope: address\n"
        "- invariant: Finds.\n- evaluations: test_address\n\n## Durable evaluations\n\n"
        "`tests/test_calc.py`\n\n```python\ndef test_total():\n    assert total([1]) == 1\n"
        "\n\ndef test_add():\n    assert add(1, 2) == 3\n\n\ndef test_address():\n"
        "    assert add(0, 0) == 0\n```\n"
    )
    about = {"title": "t", "said": "s", "path": "r.md", "lines": {"CAL-1": 7}}
    piece = panels.records_panel(bundle, function="add", **about)
    demand, check = panels.guide(piece, "add")
    # only the sentence about the function, and of its tests only the one that calls it
    assert demand["text"].split("\n") == [panels.DEMAND_SAID, "- CAL-1: Adds."]
    assert (demand["path"], demand["line"]) == ("r.md", 7)
    assert "def test_add()" in check["text"] and "test_total" not in check["text"]
    assert "test_address" not in check["text"]
    assert (check["path"], check["line"]) == ("tests/test_calc.py", 5)
    assert check["text"].endswith(panels.VERDICT_SAID)
    # the item that an advice names goes before the items of the function
    named = panels.records_panel(bundle, function="add", named=(14, 14), **about)
    demand, check = panels.guide(named, "add")
    assert demand["text"].endswith("- CAL-2: Finds.") and "CAL-1" not in demand["text"]
    # without a sentence and without a test the two steps say so
    other = panels.records_panel(bundle, function="divide", **about)
    demand, check = panels.guide(other, "divide")
    assert demand["text"] == (
        "No sentence of the records names the place of this change, `divide`."
    )
    assert "None of their tests call `divide`." in check["text"]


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
    assert not one["open"] and two["open"]  # the item whose evaluations failed
    assert two["mark"] == "its evaluations failed"
    contract = sections["Public contract"]
    assert contract["mark"] == "named by the advice" and contract["open"]
    assert ">   17  def add(a, b): ..." in contract["window"]
    assert piece["text"] == bundle


_TESTS = (
    "from samplepkg.core.calc import add\n\n\n"
    "def test_add():\n    assert add(1, 2) == 3\n\n\n"
    "def test_other():\n    assert add(0, 0) == 0\n"
)


@pytest.mark.skipif(not git_available(), reason="git is not installed")
@pytest.mark.parametrize(
    ("first", "crash", "expected", "did"),
    [
        (
            "test_add",
            "tests/test_regen_eval_calc.py:5: assert -1 == 3",
            "add: `add(1, 2)` is 3",
            "`add(1, 2)` was -1",
        ),
        (
            "test_add",
            "src/samplepkg/core/calc.py:2: TypeError: no",
            "",
            "",
        ),
    ],
)
def test_the_first_failure_is_told_in_three_facts_with_its_two_passages(
    tmp_path, first, crash, expected, did
):
    root = project(tmp_path / "demo")
    put(root, "tests/test_regen_eval_calc.py", _TESTS)
    git(root, "commit", "-q", "-am", "tests")
    planned(root, failures=1)
    controls(root)
    mutation(root)
    name = run(root, 1, False)
    printed = "tests/test_regen_eval_calc.py:5: in test_add\n"
    failed = f"FAILED tests/test_regen_eval_calc.py::{first}\n    {crash}\n"
    failed += "FAILED tests/test_regen_eval_calc.py::test_other\n    two\n"
    put(
        root,
        f"regen/runs/study/{name}/evaluations-1.txt",
        f"___ test_add ___\n{printed}{crash}\n=== end ===\n"
        f"babregen: failing evaluations\n{failed}",
    )
    put(
        root, f"regen/runs/study/{name}/calc-1.py", "def add(a, b):\n    return a - b\n"
    )
    rescored(root, name)
    spec = load_spec(root)
    case = runs.read_run(root / "regen/runs/study" / name)
    listed = panels.what_failed(spec, UNIT, case)
    records = {"sections": [], "path": "r.md"}
    facts, *parts = panels.facts(spec, UNIT, case, listed, records)
    test, rebuild = parts[:: -1 if facts["crash"] else 1]  # a crash: the rebuild first
    told = {label: text for label, text, *_ in facts["rows"]}
    item = spec.units[UNIT].intent[0]
    assert facts["crash"] == (not expected)
    if facts["crash"]:  # the test never reached its check: no test and no item is told
        assert told["The rebuild stopped"] == "TypeError: no, at line 2: `return a - b`"
        assert told[""] == "So 1 test could not check anything."
        assert "The test expected" not in told
        assert told["The records say"] == f"The intent items about add: {item.id}."
        assert " ".join(item.invariant.split()) not in facts["text"]
    else:
        assert told["The test expected"] == expected
        assert told["The rebuild did"] == f"{did} (1 more check failed too)"
        said = f"{item.id}: {' '.join(item.invariant.split())}"
        assert told["The records say"] == said
    assert test["more"] and ">    5      assert add(1, 2) == 3" in test["text"]
    assert "return a - b" in rebuild["text"] and rebuild["path"].endswith("calc-1.py")


@pytest.mark.skipif(not git_available(), reason="git is not installed")
def test_a_failure_without_an_item_or_a_line_still_gives_three_facts(tmp_path):
    root = project(tmp_path / "demo")
    planned(root, failures=1)
    controls(root)
    mutation(root)
    name = run(root, 1, False, failing="tests/test_regen_eval_calc.py::test_lost_one")
    rescored(root, name)
    spec = load_spec(root)
    case = runs.read_run(root / "regen/runs/study" / name)
    listed = panels.what_failed(spec, UNIT, case)
    (facts,) = panels.facts(spec, UNIT, case, listed, {"sections": [], "path": "r"})
    told = {label: text for label, text, *_ in facts["rows"]}
    assert told["The test expected"].startswith("lost one")
    assert told["The rebuild did"]
    assert told["The records say"] == "No intent item says anything about this."


@pytest.mark.skipif(not git_available(), reason="git is not installed")
@pytest.mark.parametrize(
    ("module", "error", "mistake"),
    [
        ("def add(a, b):\n    return a - c\n", "NameError: no c", True),
        ("def add(a, b):\n    return a / 0\n", "ZeroDivisionError: none", False),
        ("def add(a, b):\n    raise ValueError(a)\n", "ValueError: 1", None),
    ],
)
def test_an_error_of_the_rebuild_is_told_without_a_test_as_the_fact(
    tmp_path, module, error, mistake
):
    root = project(tmp_path / "demo")
    put(root, "tests/test_regen_eval_calc.py", _TESTS)
    git(root, "commit", "-q", "-am", "tests")
    planned(root, failures=1)
    controls(root)
    mutation(root)
    name = run(root, 1, False)
    crash = f"src/samplepkg/core/calc.py:2: {error}"
    nodes = [f"tests/test_regen_eval_calc.py::{n}" for n in ("test_add", "test_other")]
    failed = "".join(f"FAILED {node}\n    {crash}\n" for node in nodes)
    put(
        root,
        f"regen/runs/study/{name}/evaluations-1.txt",
        f"babregen: failing evaluations\n{failed}",
    )
    put(root, f"regen/runs/study/{name}/calc-1.py", module)
    rescored(root, name)
    spec = load_spec(root)
    case = runs.read_run(root / "regen/runs/study" / name)
    listed = panels.what_failed(spec, UNIT, case)
    facts = panels.facts(spec, UNIT, case, listed, {"sections": [], "path": "r"})[0]
    assert facts["crash"] == (mistake is not None)  # a raise statement is behaviour
    if facts["crash"]:
        assert "So 2 tests could not check anything." in facts["text"]
        assert ("a mistake in the code itself" in facts["text"]) == mistake
