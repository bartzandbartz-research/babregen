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
    assert len(short) == 2 + 8 + 2 + 1
    assert code["unfold"] == "The whole function"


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
    failed, records, diff = item["evidence"]
    assert failed["said"].startswith("13 checks of 1 evaluation failed.")
    (row,) = failed["groups"][0]["rows"]
    assert row["cases"] == [str(n) for n in range(13)] and failed["groups"][0]["open"]
    assert (
        failed["short"].count("test_add") == 1 and "13 cases: 0, 1" in failed["short"]
    )
    assert records["kind"] == "bundle"
    assert len(diff["short"].splitlines()) == 61 and "more lines" in diff["short"]
    assert "-def add" not in diff["short"] and len(diff["text"]) > len(diff["short"])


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
    if place == "coding":
        evidence.insert(0, {"title": "What failed"})
    return {"place": place, "material": material, "evidence": evidence}


def test_the_evidence_of_an_advice_shows_the_lines_it_names():
    item = _case("coding")
    shown = advised(
        item,
        {"module": [100, 101], "original": [1, 6], "records": [106, 107]},
    )
    assert [p["title"] for p in shown] == [
        "What failed",
        "The records",
        "The rebuild (update.py); > marks the lines that the advice names",
        "The original; > marks the lines that the advice names",
    ]
    assert all(">  " in piece["short"] for piece in shown[2:])
    rows = shown[2]["short"].splitlines()
    assert rows[0].split()[0] == "92" and rows[-1].split()[0] == "109"
    assert shown[2]["unfold"] == "The whole function"
    (intent,) = [x for x in shown[1]["sections"] if x["name"] == "Intent"]
    (entry,) = intent["entries"]
    assert entry["mark"] == "named by the advice" and entry["open"]
    assert entry["at"] == "r.md:3"
    assert shown[3]["file"] == "src/cmaregen/update.py"
    changes = advised(_case("gate"), {"module": [159, 159]})
    assert ">  159  line_159 = 159" in changes[0]["text"] and changes[0]["file"]
    assert changes[1]["title"] == "The changes"  # they have no place in this code
    item = _case("gate")
    assert advised(item, {"answer": "evaluation-gap"}) == item["evidence"]


def test_a_passage_of_a_function_is_part_of_the_whole_function():
    item = _case("coding")
    body = "".join(f"    x{n} = {n}\n" for n in range(60))
    item["material"]["module"] = (
        "update.py",
        f"def f():\n{body}\n\ndef g():\n    pass\n",
    )
    piece = advised(item, {"module": [30, 31]})[2]
    signature = f"def f(\n    a,\n    b,\n):\n{body}"
    item["material"]["module"] = ("update.py", signature)
    short = advised(item, {"module": [30, 31]})[2]["short"].splitlines()
    assert [x[8:] for x in short[:4]] == [
        "def f(",
        "    a,",
        "    b,",
        "):",
    ]
    rows = piece["short"].splitlines()
    assert rows[0].endswith("def f():") and rows[1].strip() == "..."
    assert len(rows) == 2 + 8 + 2 + 8
    assert len(piece["text"].splitlines()) == 61 and "def g" not in piece["text"]


def test_a_rebuild_that_is_no_python_is_shown_as_text():
    item = _case("coding")
    item["material"]["module"] = ("update.py", "def f(:\n" + "x\n" * 30)
    piece = advised(item, {"module": [15, 15]})[2]
    assert len(piece["short"].splitlines()) == 17
    assert len(piece["text"].splitlines()) == 31


def test_the_original_is_shown_only_beside_the_rebuild():
    item = _case("coding")
    shown = advised(item, {"original": [1, 6], "records": [6, 11]})
    assert [p["title"] for p in shown] == ["What failed", "The records"]
    assert advised(item, {"original": [1, 6]}) == item["evidence"]
