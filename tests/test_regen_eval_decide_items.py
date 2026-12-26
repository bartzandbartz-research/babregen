# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of the questions of a study (`babregen.decide.items`)."""

from __future__ import annotations

import io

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
from babregen.decide import items, words
from babregen.decide.items import advised, gate_items
from babregen.talk import Terminal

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
    assert len(short) == 2 + 5 + 2 + 1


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
    rebuilt = module.replace("\n", "\n\n") + "".join(f"v{n} = 0\n" for n in range(60))
    put(root, f"regen/runs/study/{name}/calc-1.py", rebuilt)
    rescored(root, name)
    commit_study(root)
    (item,) = state.position(root).items
    assert "(seed 1; 1 of 1 failed run)" in item["question"]
    shown = {e["title"]: e for e in item["evidence"]}
    failures = shown["What failed"]["short"].splitlines()
    assert failures[-1] == "and 10 more failed evaluations" and len(failures) == 7
    assert shown["What failed"]["text"].count("test_add") == 13
    assert shown["What the records demand"]["wrap"] == 2
    diff = shown["The rebuild against the original"]
    assert len(diff["short"].splitlines()) == 31 and "more lines" in diff["short"]
    assert "-def add" not in diff["short"] and len(diff["text"]) > len(diff["short"])


def test_a_change_is_shown_by_its_removed_and_added_lines():
    diff = "--- original\n+++ M001\n@@ -1,3 +1,3 @@\n a = 1\n\n-b = 2\n+b = 3\n c = 4"
    assert items._changed(diff) == "-b = 2\n+b = 3"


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
        material["failed"] = [(f"tests/t.py::test_{n}[1]", []) for n in range(3)]
    terms = words.GATE if place == "gate" else words.CODING
    options = [{"key": t.name, "label": t.choice, "hint": ""} for t in terms]
    extra = 3 if place == "gate" else 2  # one by one, second answer, whole case
    options += [{"key": f"x{n}", "label": "x", "hint": ""} for n in range(extra)]
    question = "The evaluations of update did not notice these 11 changes of one place."
    item = {"place": place, "material": material, "evidence": [], "options": options}
    return item | {"question": question, "position": 4, "total": 4}


def _lines(item: dict, ranges: dict) -> list[str]:
    advice = {"answer": "gap" if item["place"] == "gate" else "generator"}
    advice["reason"] = "The changes move the limit at which a switch turns. " * 4
    out = io.StringIO()
    view = Terminal(lambda prompt: "1", out, True)
    view.ask(item | {"advice": advice, "evidence": advised(item, advice | ranges)})
    return out.getvalue().strip().splitlines()


@pytest.mark.parametrize("place", ["gate", "coding"])
def test_a_question_with_advice_fits_on_one_screen(place, monkeypatch):
    monkeypatch.setenv("COLUMNS", "88")
    short = {"module": [159, 160], "records": [3, 4]}
    longest = {"module": [159, 164], "records": [10, 15]}
    if place == "coding":
        short["original"], longest["original"] = [171, 172], [171, 176]
    assert len(_lines(_case(place), short)) <= 25
    assert len(_lines(_case(place), longest)) <= 32


def test_the_evidence_of_an_advice_shows_the_lines_it_names():
    item = _case("coding")
    shown = advised(
        item,
        {"module": [8, 13], "original": [1, 6], "records": [6, 11]},
    )
    assert [p["title"] for p in shown] == [
        "The rebuild (update.py, first 4 of 6 lines)",
        "The original, first 4 of 6 lines",
        "The records (UPD-4, first 4 of 6 lines)",
        "What failed",
    ]
    assert shown[0]["text"].splitlines()[0::3] == [
        "     8  line_8 = 8",
        "    11  line_11 = 11",
    ]
    assert shown[1]["file"] == "src/cmaregen/update.py"
    assert shown[3]["text"] == "test_0 and 2 more"
    changes = advised(_case("gate"), {"module": [159, 159]})
    assert changes[0]["text"] == ">  159  line_159 = 159" and changes[0]["file"]
    assert changes[1]["text"].splitlines() == [
        "M000, line 159: 1 becomes 2",
        "M001, line 159: 1 becomes 2",
        "and 9 more",
    ]
    item = _case("gate") | {"evidence": ["the evidence of the item"]}
    assert advised(item, {"answer": "gap"}) == ["the evidence of the item"]


def test_the_original_is_shown_only_beside_the_rebuild():
    item = _case("coding")
    shown = advised(item, {"original": [1, 6], "records": [6, 11]})
    assert [p["title"] for p in shown] == [
        "The records (UPD-4)",
        "What failed",
    ]
    assert advised(item, {"original": [1, 6]}) == item["evidence"]
