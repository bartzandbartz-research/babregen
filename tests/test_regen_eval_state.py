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
    mutation,
    planned,
    project,
    put,
    rescored,
    run,
    split,
)

from babregen import state
from babregen.state import position
from babregen.studyfacts import left_out_id
from babregen.studyplan import set_machine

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
    assert (found.place, found.run) == ("rebuilds", ((UNIT, "full", ""), 1))
    names = [run(root, 1, True), run(root, 2, False)]
    assert place(root) == "rescore"
    for name in names:
        rescored(root, name)
    assert place(root) == "archive"
    commit_study(root)
    found = state.position(root)
    assert found.place == "advice"  # one for each question, before the first
    assert [i["id"] for i in found.items] == [f"gate-{UNIT}-2", f"coding-{UNIT}-2"]
    advice = "".join(f'[[advice]]\nid = "{i["id"]}"\nn = 1\n' for i in found.items)
    put(root, "regen/runs/study/decisions.toml", f"format = 1\n{advice}")
    found = state.position(root)
    assert found.place == "gate"
    assert [i["id"] for i in found.items] == [f"gate-{UNIT}-2"]
    said = " ".join(o["label"] for o in found.items[0]["options"])
    assert "Record gap" in said and "mutant" not in said
    with (root / "regen/runs/study/decisions.toml").open("a") as file:
        file.write(f'[[decision]]\nid = "gate-{UNIT}-2"\nanswer = "evaluation-gap"\n')
    found = state.position(root)
    assert found.place == "coding"
    assert [i["id"] for i in found.items] == [f"coding-{UNIT}-2"]
    with (root / "regen/runs/study/decisions.toml").open("a") as file:
        file.write(f'[[decision]]\nid = "coding-{UNIT}-2"\nanswer = "model-gap"\n')
    assert place(root) == "done"


def test_the_answers_lead_through_account_improve_and_suggestions(tmp_path):
    root = project(tmp_path / "demo")
    planned(root, failures=1)
    controls(root)
    mutation(root, 2)
    for name in [run(root, 1, True), run(root, 2, False)]:
        rescored(root, name)
    commit_study(root)

    def append(block):
        path = root / "regen/runs/study/decisions.toml"
        old = path.read_text() if path.is_file() else "format = 1\n"
        put(root, "regen/runs/study/decisions.toml", old + block)

    for item in state.position(root).items:
        append(f'[[advice]]\nid = "{item["id"]}"\nn = 1\n')
    (gate,) = state.position(root).items
    append(
        f'[[decision]]\nid = "{gate["id"]}"\nplace = "gate"\nanswer = "evaluation-gap"\n'
        f'unit = "{UNIT}"\nmembers = ["M001"]\n'
    )
    append(
        f'[[decision]]\nid = "coding-{UNIT}-2"\nplace = "coding"\n'
        f'answer = "model-gap"\nunit = "{UNIT}"\nmembers = []\n'
    )
    found = state.position(root)
    assert found.place == "account"
    assert [i["id"] for i in found.items] == [gate["id"]]
    assert state.position(root, advises=False).place == "done"
    append('[[decision]]\nid = "after-account"\nplace = "account"\nanswer = "go"\n')
    assert place(root) == "improve"
    append(
        f'[[suggestion]]\nid = "suggest-{gate["id"]}"\nfor = "{gate["id"]}"\n'
        f'unit = "{UNIT}"\nkind = "evaluation"\nproblem = ""\nnotices = ["M001"]\n'
    )
    assert place(root) == "suggestions"
    append(f'[[decision]]\nid = "suggest-{gate["id"]}"\nanswer = "leave"\n')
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
    assert (found.place, found.run) == ("fault", ((UNIT, "full", ""), 1))
    put(
        root,
        "regen/runs/study/deviations.toml",
        f'[[deviation]]\nid = "{left_out_id(UNIT, "full", 1)}"\nclause = 6\n'
        'text = "left out"\n',
    )
    assert state.position(root).run == ((UNIT, "full", ""), 2)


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
    assert "(seed 1; 2 of 2 failed runs)" in item["question"]
    shown = {e["title"]: e["text"] for e in item["evidence"]}
    assert "test_add" in shown["What failed"]
    assert shown["The records"].startswith("## Intent")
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
        "status",
        "pid",
        "steps",
        "model",
        "running",
        "decision",
        "account",
        "results",
    }
    assert (made["format"], made["project"], made["study"]) == (2, "samplepkg", "study")
    assert made["results"]["units"][0]["outcomes"] == [True]
    assert made["results"]["controls"] == {"right": 2, "planned": 2}
    assert made["results"]["units"][0]["sentence"] == "0 of 1 runs failed so far."
    json.dumps(made)
    state.write(root, made | {"place": "done"})
    assert place(root) == "rebuilds"
    (root / "regen/runs/state.json").unlink()
    assert place(root) == "rebuilds"
    shutil.rmtree(root / "regen/runs")
    assert place(root) == "controls"


def test_the_document_keeps_the_order_of_the_runs(tmp_path):
    root = project(tmp_path / "demo")
    planned(root, failures=3)
    controls(root)
    mutation(root)
    for seed, accepted in ((2, True), (1, False), (3, False)):
        run(root, seed, accepted)
    (unit,) = state.document(state.position(root))["results"]["units"]
    assert unit["outcomes"] == [False, True, False]
    assert (unit["runs"], unit["failed"]) == (3, 2)


def test_a_machine_of_a_split_study_is_named_and_machine_1_alone_judges(tmp_path):
    root = project(tmp_path / "demo")
    planned(root, runs=2)
    split(root, 2)
    assert place(root) == "share"  # it has not said its number
    study = root / "regen/runs/study"
    set_machine(study, 2)
    assert place(root) == "rebuilds"  # no controls and no planted faults there
    assert position(root).run[1] == 2
    set_machine(study, 1)
    assert place(root) == "controls"
