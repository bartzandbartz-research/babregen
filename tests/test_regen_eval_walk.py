# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of the walk to the next decision (`babregen.walk`).

A fake ``lms`` and a fake model server stand for LM Studio.
"""

from __future__ import annotations

import fcntl
import shutil
import tomllib

import pytest
from conftest import BAD_CALC, GOOD_CALC, git_available
from studio import studio
from walk_project import UNIT, controls, git, mutation, planned, project, run

from babregen import load_spec, run_checks
from babregen.limits import Limits
from babregen.study import read_study
from babregen.studyplan import Control, StudyPlan, UiConfig, write_ui
from babregen.walk import Answer, walk

pytestmark = [
    pytest.mark.regen,
    pytest.mark.skipif(not git_available(), reason="git is not installed"),
    pytest.mark.skipif(shutil.which("lsof") is None, reason="lsof is not installed"),
]


class Person:
    """A view that answers from a table by the id of the question and keeps the lines."""

    def __init__(self, **answers: str) -> None:
        self.answers = answers
        self.lines: list[str] = []
        self.asked: list[dict] = []

    def show(self, state):
        self.lines.append(state["headline"])

    def ask(self, decision):
        self.asked.append(decision)
        choice = self.answers.get(decision["id"].split("-")[0])
        return Answer(choice, "because") if choice else None


@pytest.fixture
def model(tmp_path, monkeypatch):
    with studio(tmp_path, monkeypatch) as fake:
        yield fake


def small(root, **limits):
    """A plan of the sample unit that the person has not approved yet."""
    write_ui(
        root,
        UiConfig(
            protocol="study-protocol",
            study="study",
            plan=StudyPlan(units=(UNIT,), limits=Limits(**limits)),
        ),
    )


def places(root):
    return sorted(p.name for p in (root / "regen/runs/study").glob("*-try*"))


def test_the_walk_goes_to_the_first_question_and_a_second_call_goes_on(tmp_path, model):
    root = project(tmp_path / "demo")
    person = Person()
    assert walk(root, person) == "plan"
    (question,) = person.asked
    assert "I propose a study of 1 unit: core.calc." in question["question"]
    assert "until 5 runs failed or 30 runs are done" in question["question"]
    assert "Model loaded" in "\n".join(person.lines)
    assert not (root / "regen/ui.toml").exists()
    assert git(root, "branch", "--show-current").strip() == "main"
    assert walk(root, person) == "plan"
    assert len(person.asked) == 2


def test_the_plan_explains_the_seed_and_counts_one_hour(tmp_path, model):
    root = project(tmp_path / "demo")
    small(root, hours=1)
    person = Person()
    walk(root, person)
    text = person.asked[0]["question"]
    assert "A seed is the number that fixes the random choices of the model" in text
    assert "at most 1 hour." in text and "fit into 1 hour I" in text


def test_a_complete_walk_leaves_a_clean_tree_and_pushes_nothing(tmp_path, model):
    root = project(tmp_path / "demo")
    remote = tmp_path / "remote.git"
    git(root, "init", "-q", "--bare", str(remote))
    git(root, "remote", "add", "origin", str(remote))
    small(root, failures=1, runs=3)
    model.modules = [GOOD_CALC, BAD_CALC]
    person = Person(plan="1", gate="gap", coding="generator")
    assert walk(root, person) == "done"
    assert places(root) == ["core.calc-full-seed1-try1", "core.calc-full-seed2-try1"]
    assert [q["id"].split("-")[0] for q in person.asked] == ["plan", "gate", "coding"]
    answers = tomllib.loads((root / "regen/runs/study/decisions.toml").read_text())
    assert [d["answer"] for d in answers["decision"]] == ["gap", "generator"]
    assert git(root, "status", "--porcelain") == ""
    assert run_checks(load_spec(root)) == []
    assert git(root, "branch", "--show-current").strip() == "babregen/study"
    assert git(root, "tag").split() == ["babregen-study-protocol"]
    assert git(remote, "for-each-ref") == ""
    assert "1 of 2 runs failed, stopped by the rule" in person.lines[-1]
    report = read_study(load_spec(root), root / "regen/runs/study")
    assert (report.gate, report.coding) == ("complete", "complete")
    assert not [r for r in report.recommendations if r.rule.endswith("-open")]
    again = Person()
    assert walk(root, again) == "done" and not again.asked


def test_an_interrupted_run_is_repeated_with_its_seed(tmp_path, model):
    root = project(tmp_path / "demo")
    planned(root, runs=1)
    controls(root)
    mutation(root)
    run(root, 1, None, abort="interrupted")
    assert walk(root, Person()) == "done"
    assert places(root) == ["core.calc-full-seed1-try1", "core.calc-full-seed1-try2"]


def test_a_seed_aborted_three_times_asks_and_can_be_left_out(tmp_path, model):
    root = project(tmp_path / "demo")
    planned(root, runs=1)
    model.status = 500
    assert walk(root, Person()) == "fault"
    assert len(places(root)) == 3
    person = Person(fault="1", gate="gap")
    model.status = 200
    assert walk(root, person) == "done"
    left = (root / "regen/runs/study/deviations.toml").read_text()
    assert "left-out-full-samplepkg_core_calc-seed1" in left


def test_a_control_with_the_wrong_verdict_stops_before_any_rebuild(tmp_path, model):
    root = project(tmp_path / "demo")
    write_ui(
        root,
        UiConfig(
            protocol="study-protocol",
            study="study",
            plan=StudyPlan(
                units=(UNIT,),
                controls=(Control("calc-negative", UNIT, "rejected", "module"),),
            ),
        ),
    )
    person = Person(plan="1")
    assert walk(root, person) == "fault"
    assert model.generated == 0 and places(root) == []
    assert "but it must be rejected" in "\n".join(person.lines)


def test_changed_files_stop_the_walk_before_the_model_is_loaded(tmp_path, model):
    root = project(tmp_path / "demo")
    (root / "docs/guide.qmd").write_text("add, changed\n")
    person = Person()
    assert walk(root, person) == "fault"
    assert "docs/guide.qmd" in person.lines[-1]
    assert "Model loaded" not in "\n".join(person.lines)


def test_only_one_walk_works_on_a_project(tmp_path, model):
    root = project(tmp_path / "demo")
    (root / "regen/runs").mkdir(parents=True)
    with (root / "regen/runs/walk.lock").open("a") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        person = Person()
        walk(root, person)
    assert "Another babregen" in person.lines[0] and not person.asked


def test_the_whole_case_is_written_and_the_question_asked_again(
    tmp_path, model, monkeypatch
):
    root = project(tmp_path / "demo")
    small(root, failures=1, runs=1)
    model.modules = [BAD_CALC]
    monkeypatch.setattr(
        shutil,
        "which",
        lambda name, which=shutil.which: (None if name == "code" else which(name)),
    )

    class Reader(Person):
        def ask(self, decision):
            first = not any(q["id"] == decision["id"] for q in self.asked)
            answer = super().ask(decision)
            if first and decision["id"].startswith(("gate", "coding")):
                assert decision["options"][-1]["label"].startswith("show the whole")
                return Answer("case")
            return answer

    person = Reader(plan="1", gate="gap", coding="generator")
    assert walk(root, person) == "done"
    ids = [q["id"].split("-")[0] for q in person.asked]
    assert ids == ["plan", "gate", "gate", "coding", "coding"]
    case = (root / "regen/runs/study/case.txt").read_text()
    assert "What failed" in case and "Why did this rebuild" in case
    assert "The whole case is in regen/runs/study/case.txt." in person.lines
    assert git(root, "status", "--porcelain") == ""
