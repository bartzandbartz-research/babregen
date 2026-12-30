# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of the questions of a study (`babregen.decide.items`)."""

from __future__ import annotations

import pytest
from conftest import git_available
from walk_project import (
    UNIT,
    commit_study,
    controls,
    git,
    mutation,
    planned,
    project,
    put,
    rescored,
    run,
)

from babregen import load_spec, state
from babregen._tools import read_toml
from babregen.decide import items, panels, place
from babregen.decide.items import advised, gate_items

pytestmark = [
    pytest.mark.regen,
    pytest.mark.skipif(not git_available(), reason="git is not installed"),
]


def test_the_code_is_shown_around_the_changed_lines(tmp_path):
    root = project(tmp_path / "demo")
    doc = "".join(f"    Line {n} of the docstring.\n" for n in range(40))
    body = "".join(f"    x{n} = {n}\n" for n in range(20))
    module = (
        f'def add(a, b):\n    """Add.\n\n{doc}    """\n{body}'
        "    y = (a\n         + b)\n    return y\n"
    )
    put(root, "src/samplepkg/core/calc.py", module)
    git(root, "commit", "-q", "-am", "long")
    planned(root)
    controls(root)
    lines = module.splitlines()
    first = lines.index("    y = (a") + 1
    mutation(root, first)
    report = root / f"regen/runs/study/mutation/{UNIT}.toml"
    report.write_text(report.read_text() + f"end_line = {first + 1}\n")
    run(root, 1, True)
    rescored(root, "core.calc-full-seed1-try1")
    for _ in range(4):
        run(root, 2, True)
    rescored(root, "core.calc-full-seed2-try1")
    plan_runs = state.position(root)
    assert plan_runs.place == "rebuilds"
    items = gate_items(load_spec(root), {UNIT: read_toml(report)}, {})
    code = items[0]["evidence"][0]
    short = code["short"].splitlines()
    assert short[0].endswith("def add(a, b):") and short[1].strip() == "..."
    assert "docstring" not in code["short"] and "docstring" in code["text"]
    assert [line[0] for line in short].count(">") == 2
    assert len(short) == 2 + 4 + 2 + 1
    assert code["unfold"] == "The whole function"
    # the records know the function of the change, to mark the intent items about it
    assert items[0]["material"]["about"]["function"] == "add"


def test_a_long_failed_case_has_a_short_form(tmp_path):
    root = project(tmp_path / "demo")
    planned(root, failures=1)
    controls(root)
    mutation(root)
    name = run(root, 1, False)
    failed = "".join(
        f"FAILED tests/test_regen_eval_calc.py::test_add[{n}]\n    one\n    two\n"
        for n in range(13)
    )
    put(
        root,
        f"regen/runs/study/{name}/evaluations-1.txt",
        f"babregen: failing evaluations\n{failed}",
    )
    module = (root / "src/samplepkg/core/calc.py").read_text()
    rebuilt = module.replace("\n", "\n\n") + "".join(f"v{n} = 0\n" for n in range(90))
    put(root, f"regen/runs/study/{name}/calc-1.py", rebuilt)
    rescored(root, name)
    commit_study(root)
    (item,) = state.position(root).items
    assert "(seed 1; 1 of 1 failed run)" in item["question"]
    facts, printed, near, failed, records, whole = item["evidence"]
    assert printed["unfold"] == "Show the messages" and "test_add" in printed["text"]
    assert printed["brief"].startswith("pytest printed ") and "behind" not in printed
    assert failed["behind"] and records["behind"] and whole["behind"]
    assert near["title"].endswith("the intent items closest to this failure")
    assert [s["name"] for s in near["sections"]] == ["Intent"]
    assert {e["name"] for e in near["sections"][0]["entries"]} <= set(facts["items"])
    assert failed["said"].startswith("13 checks of 1 evaluation failed.")
    (row,) = failed["groups"][0]["rows"]
    assert row["cases"] == [str(n) for n in range(13)] and failed["groups"][0]["open"]
    assert (
        failed["short"].count("test_add") == 1 and "13 cases: 0, 1" in failed["short"]
    )
    assert facts["kind"] == "facts" and facts["rows"][0][1] == "add"
    assert records["kind"] == "bundle" and records["more"] and failed["more"]
    assert whole["title"] == "The whole rebuild" and whole["against"]
    assert item["steps"] and not item["needs_reason"]


def test_a_change_is_shown_at_its_place_in_the_code():
    source = "def f(a):\n    if a < 1:\n        raise ValueError(a)\n    return a\n"
    rows = place.numbered(source.splitlines(), [2], 1, 4)
    one = {
        "id": "M1",
        "line": 2,
        "end_line": 2,
        "diff": "--- a\n+++ b\n@@ -2 +2 @@\n-    if a < 1:\n+    if a <= 1:",
    }
    two = one | {
        "id": "M2",
        "diff": "--- a\n+++ b\n@@ -2 +2 @@\n-    if a < 1:\n+    if a < 2:",
    }
    shown = items._as_diff(rows, source, [one, two]).splitlines()
    assert [line[0] for line in shown] == [" ", "-", "+", "+", " ", " "]
    assert shown[2].split() == ["+", "if", "a", "<=", "1:", "#", "M1"]
    assert shown[2].index("if") == shown[1].index("if")
    far = one | {"diff": one["diff"] + "\n@@ -9 +9 @@\n-c\n+d"}
    assert items._as_diff(rows, source, [far]) is None


def _case(place: str) -> dict:
    """A question of the size of a real one: long texts, many changes and failures."""
    numbered = "".join(f"line_{n} = {n}\n" for n in range(1, 301))
    records = "## Intent\n\n### UPD-4\n\n" + numbered
    change = {"line": 159, "original": "1", "mutated": "2", "diff": "-1\n+2"}
    material = {"records": records, "module": ("update.py", numbered)}
    if place == "gate":
        material["changes"] = [change | {"id": f"M{n:03d}"} for n in range(11)]
    else:
        material["original"] = ("src/cmaregen/update.py", numbered)
    lines = {"UPD-4": 3}
    material["about"] = {
        "title": "The records",
        "said": "s",
        "path": "r.md",
        "lines": lines,
    }
    evidence = [panels.records_panel(records, **material["about"])]
    return {"place": place, "material": material, "evidence": evidence}


def test_the_evidence_of_an_advice_shows_the_lines_it_names():
    item = _case("coding")
    named = {"module": [100, 101], "records": [106, 107]}
    # the facts stay as they are, and the passage that the advice names is added
    *facts, passage = advised(item, named)
    assert facts == item["evidence"] and passage["more"]
    assert passage["title"] == "The records: the passage that the advice names"
    ((entry,),) = [s["entries"] for s in passage["sections"]]
    assert entry["name"] == "UPD-4" and "named by the advice" in entry["mark"]
    assert advised(item, {"module": [100, 101]}) == item["evidence"]
    for part in item["evidence"][0]["sections"]:  # the item is in view already
        part["entries"] = [e | {"open": True} for e in part.get("entries", ())]
    assert advised(item, named) == item["evidence"]
    # a change is judged in three steps, and all the records stand closed behind them
    changes, listed, demand, check, bundle = advised(
        _case("gate"), {"module": [159, 159]}
    )
    assert ">  159  line_159 = 159" in changes["text"] and changes["file"]
    assert changes["title"].startswith("1. The change")
    assert listed["title"] == "The changes"  # they have no place in this code
    assert demand["title"] == "2. What the records demand"
    assert check["title"] == "3. What the tests check"
    assert not any(part["open"] for part in bundle["sections"])
    *_, demand, check, bundle = advised(_case("gate"), {"records": [106, 107]})
    assert "- UPD-4: " in demand["text"] and (demand["path"], demand["line"]) == (
        "r.md",
        3,
    )
    (intent,) = [x for x in bundle["sections"] if x["name"] == "Intent"]
    (entry,) = intent["entries"]
    assert entry["mark"] == "named by the advice" and entry["open"]
    assert bundle["title"] == "All the records, if you need more"
