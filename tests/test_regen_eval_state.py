# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of where a study stands (`babregen.state`)."""

from __future__ import annotations

import json
import shutil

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

from babregen import state
from babregen.studyfacts import left_out_id

pytestmark = [
    pytest.mark.regen,
    pytest.mark.skipif(not git_available(), reason="git is not installed"),
]


def place(root):
    return state.position(root).place


def test_a_project_without_records_is_at_setup(tmp_path):
    found = state.position(tmp_path)
    assert found.place == "setup" and "babregen init" in found.headline


def test_the_place_follows_from_the_files_alone(tmp_path):
    root = project(tmp_path / "demo")
    assert place(root) == "plan"
    planned(root, failures=1)
    assert place(root) == "controls"
    controls(root)
    assert place(root) == "mutation"
    mutation(root, 2)
    found = state.position(root)
    assert (found.place, found.run) == ("rebuilds", (UNIT, "full", 1))
    names = [run(root, 1, True), run(root, 2, False)]
    assert place(root) == "rescore"
    for name in names:
        rescored(root, name)
    assert place(root) == "archive"
    commit_study(root)
    found = state.position(root)
    assert found.place == "gate"
    assert [i["id"] for i in found.items] == [f"gate-{UNIT}-2"]
    said = " ".join(o["hint"] for o in found.items[0]["options"])
    assert "no record states" in said and "mutant" not in said
    put(
        root,
        "regen/runs/study/decisions.toml",
        f'format = 1\n[[decision]]\nid = "gate-{UNIT}-2"\nanswer = "gap"\n',
    )
    found = state.position(root)
    assert found.place == "coding"
    assert [i["id"] for i in found.items] == [f"coding-{UNIT}-2"]
    with (root / "regen/runs/study/decisions.toml").open("a") as file:
        file.write(f'[[decision]]\nid = "coding-{UNIT}-2"\nanswer = "generator"\n')
    assert place(root) == "done"


def test_a_control_with_the_wrong_verdict_is_a_fault(tmp_path):
    root = project(tmp_path / "demo")
    planned(root)
    controls(root)
    put(
        root,
        "regen/runs/study/controls/calc-negative/run.toml",
        'protocol = "score"\nstatus = "completed"\naccepted = true\n',
    )
    found = state.position(root)
    assert found.place == "fault" and "calc-negative" in found.headline


def test_a_seed_that_stays_aborted_is_a_fault_until_it_is_left_out(tmp_path):
    root = project(tmp_path / "demo")
    planned(root)
    controls(root)
    mutation(root)
    for attempt in (1, 2):
        run(root, 1, None, attempt=attempt)
    run(root, 1, None, attempt=3, abort="interrupted")
    assert place(root) == "rebuilds"
    run(root, 1, None, attempt=4)
    found = state.position(root)
    assert (found.place, found.run) == ("fault", (UNIT, "full", 1))
    put(
        root,
        "regen/runs/study/deviations.toml",
        f'[[deviation]]\nid = "{left_out_id(UNIT, "full", 1)}"\nclause = 6\n'
        'text = "left out"\n',
    )
    assert state.position(root).run == (UNIT, "full", 2)


def test_failures_of_one_kind_are_one_question_and_later_runs_are_not_asked(tmp_path):
    root = project(tmp_path / "demo")
    planned(root, failures=2)
    controls(root)
    mutation(root)
    names = [run(root, seed, False) for seed in (1, 2, 3)]
    for name in names:
        rescored(root, name)
    commit_study(root)
    (item,) = state.position(root).items
    assert item["members"] == names[:2]
    assert "2 of 2 failed runs (seeds 1, 2)" in item["question"]
    shown = {e["title"]: e["text"] for e in item["evidence"]}
    assert "test_add" in shown["What failed"]
    assert "add(a, b) == a + b" in shown["What the records demand"]
    assert "+    return a" in shown["The rebuild against the original"]


def test_the_document_holds_the_fields_and_is_never_read_for_the_place(tmp_path):
    root = project(tmp_path / "demo")
    planned(root)
    controls(root)
    mutation(root)
    run(root, 1, True)
    made = state.document(state.position(root))
    assert set(made) == {
        "format",
        "written_at",
        "babregen",
        "project",
        "study",
        "place",
        "headline",
        "pid",
        "steps",
        "model",
        "running",
        "decision",
        "results",
    }
    assert (made["format"], made["project"], made["study"]) == (1, "samplepkg", "study")
    assert made["results"]["controls"] == {"right": 2, "planned": 2}
    assert made["results"]["units"][0]["sentence"] == "0 of 1 runs failed so far."
    json.dumps(made)
    state.write(root, made | {"place": "done"})
    assert place(root) == "rebuilds"
    (root / "regen/runs/state.json").unlink()
    assert place(root) == "rebuilds"
    shutil.rmtree(root / "regen/runs")
    assert place(root) == "controls"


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
    items = state._gate_items(plan_runs.spec, plan_runs.facts, plan_runs.ui.plan, {})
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
    assert "1 of 1 failed run (seed 1)." in item["question"]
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
    assert state._changed(diff) == "-b = 2\n+b = 3"
