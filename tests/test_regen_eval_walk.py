# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of the walk to the next decision (`babregen.walk`).

A fake ``lms`` and a fake model server stand for LM Studio.
"""

from __future__ import annotations

import contextlib
import fcntl
import io
import json
import re
import shutil
import signal
import threading
import time
import tomllib

import pytest
from conftest import BAD_CALC, GOOD_CALC, git_available
from studio import advice_reply, studio
from test_regen_eval_drivers_lms import KEY, SMALL
from walk_project import (
    UNIT,
    clone,
    controls,
    git,
    mutation,
    planned,
    project,
    run,
)

from babregen import load_spec, run_checks, state
from babregen.decide import words
from babregen.desk import stop_like_ctrl_c
from babregen.drivers import lms
from babregen.limits import Limits
from babregen.state import position
from babregen.studyfacts import study_changes
from babregen.studyplan import (
    Change,
    Control,
    Model,
    StudyPlan,
    UiConfig,
    load_ui,
    model_tag,
    write_ui,
)
from babregen.talk import Terminal
from babregen.ui.render import panel_html
from babregen.walk import (
    Answer,
    advice_said,
    change,
    check,
    ids_said,
    progress_said,
    runs_said,
    second_said,
    thinks_said,
    walk,
)

pytestmark = [
    pytest.mark.regen,
    pytest.mark.skipif(not git_available(), reason="git is not installed"),
    pytest.mark.skipif(shutil.which("lsof") is None, reason="lsof is not installed"),
]


class Person:
    """A view that answers from a table by the id of the question and keeps the lines."""

    go_on = "type babregen again"
    stay_open = "this terminal open"
    sides = "Above your choices."
    change = "you delete the block {id} there"

    def __init__(self, **answers: str) -> None:
        self.answers = answers
        self.lines: list[str] = []
        self.asked: list[dict] = []
        self.opened: list = []
        self.doing: list[str] = []  # what the progress line names, where it does

    def open(self, path, line=0):
        self.opened.append(path)
        return True

    @contextlib.contextmanager
    def heeding(self):
        stop = threading.Event()
        yield stop

    def show(self, state):
        said = state.get("account")
        self.lines.append(state["headline"] + (f"\n{said['text']}" if said else ""))
        if doing := (state.get("running") or {}).get("doing"):
            self.doing.append(doing)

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


def test_the_first_judgement_is_introduced_and_every_place_has_its_status(
    tmp_path, model
):
    root = project(tmp_path / "demo")
    small(root, failures=1, runs=3)
    model.modules = [GOOD_CALC, BAD_CALC]
    person = Person(plan="1", gate="evaluation-gap", coding="model-gap")
    assert walk(root, person) == "account"
    (opening,) = [x for x in person.lines if x.startswith("Now I need you")]
    assert (
        "planted 4 small faults" in opening
        and "noticed 2 (mutation testing)." in opening
    )
    assert "1 of 2 rebuilds passed." in opening
    assert "2 questions come: 1 about such changes, then 1 about failed" in opening
    assert (
        "A change that no evaluation noticed (a surviving mutant) is a planted fault"
        in opening
    )
    assert "Above your choices." in opening and "a Record gap" in opening
    gate, coding = questions(person)
    assert (
        gate["status"]
        == "Part 1, mutation testing (gate): surviving mutants are judged: 0 of 1 answered"
    )
    assert (
        coding["status"]
        == "Part 2, regeneration (coding): failed rebuilds are judged: 0 of 1 answered"
    )
    assert person.asked[0]["status"] == "The plan of the study is proposed"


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
    # the plan stays in view while the units are chosen
    chooser = Person(plan="2")
    walk(root, chooser)
    plan, units = chooser.asked
    assert units["question"] == "Which units?" and units["plan"] == plan["plan"]


def test_the_plan_names_its_planned_changes(tmp_path, model):
    root = project(tmp_path / "demo")
    (root / "changes").mkdir()
    (root / "changes/1-note.patch").write_text("")
    git(root, "add", "changes")
    git(root, "commit", "-q", "-m", "chore: a planned change")
    plan = StudyPlan(units=(UNIT,), changes=(Change("1-note", ()),))
    write_ui(root, UiConfig(protocol="study-protocol", study="study", plan=plan))
    person = Person()
    walk(root, person)
    said = "After the rebuilds I try your planned changes (1-note) on a copy: I apply"
    assert said in person.asked[0]["question"]


def test_a_complete_walk_leaves_a_clean_tree_and_pushes_nothing(tmp_path, model):
    root = project(tmp_path / "demo")
    remote = tmp_path / "remote.git"
    git(root, "init", "-q", "--bare", str(remote))
    git(root, "remote", "add", "origin", str(remote))
    small(root, failures=1, runs=3)
    model.modules = [GOOD_CALC, BAD_CALC]
    person = Person(plan="1", gate="evaluation-gap", coding="model-gap")
    assert walk(root, person) == "account"
    assert places(root) == ["core.calc-full-seed1-try1", "core.calc-full-seed2-try1"]
    asked = [q["id"].split("-")[0] for q in person.asked]
    assert asked == ["plan", "gate", "coding", "after"]
    answers = tomllib.loads((root / "regen/runs/study/decisions.toml").read_text())
    assert [d["answer"] for d in answers["decision"]] == ["evaluation-gap", "model-gap"]
    assert [d["followed"] for d in answers["decision"]] == [True, True]
    assert git(root, "status", "--porcelain") == ""
    assert run_checks(load_spec(root)) == []
    assert git(root, "branch", "--show-current").strip() == "babregen/study"
    assert git(root, "tag").split() == ["babregen-study-protocol"]
    assert git(remote, "for-each-ref") == ""
    assert "1 of 2 runs failed. It stopped because" in person.lines[-1]
    again = Person()
    assert walk(root, again) == "account"
    assert [q["id"] for q in again.asked] == ["after-account"]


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
    person = Person(fault="1", gate="evaluation-gap")
    model.status = 200
    assert walk(root, person) == "account"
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
        assert walk(root, person) == "busy"
    assert "Another babregen" in person.lines[0] and not person.asked


def test_the_whole_case_is_written_and_the_question_asked_again(tmp_path, model):
    root = project(tmp_path / "demo")
    small(root, failures=1, runs=1)
    model.modules = [BAD_CALC]

    class Reader(Person):
        def ask(self, decision):
            first = not any(q["id"] == decision["id"] for q in self.asked)
            answer = super().ask(decision)
            if first and decision["id"].startswith(("gate", "coding")):
                assert decision["options"][-1]["label"].startswith("show the whole")
                return Answer("case")
            return answer

    person = Reader(plan="1", gate="evaluation-gap", coding="model-gap")
    assert walk(root, person) == "account"
    ids = [q["id"].split("-")[0] for q in person.asked]
    assert ids == ["plan", "gate", "gate", "coding", "coding", "after"]
    case = (root / "regen/runs/study/case.txt").read_text()
    assert "What failed" in case and "Why did this rebuild" in case
    assert "The whole case is in regen/runs/study/case.txt." in person.lines
    assert person.opened == [root / "regen/runs/study/case.txt"] * 2
    assert git(root, "status", "--porcelain") == ""


def answers(root):
    return tomllib.loads((root / "regen/runs/study/decisions.toml").read_text())


def questions(person):
    return [q for q in person.asked if q["id"].startswith(("gate", "coding"))]


def test_every_advice_is_there_before_the_first_question(tmp_path, model):
    root = project(tmp_path / "demo")
    small(root, failures=1, runs=3)
    model.modules = [GOOD_CALC, BAD_CALC]
    person = Person(plan="1")
    assert walk(root, person) == "gate"
    (first,) = questions(person)
    assert len(model.advised) == 2 and len(answers(root)["advice"]) == 2
    assert [a["n"] for a in answers(root)["advice"]] == [1, 1]
    assert (
        first["advice"]["answer"] == "evaluation-gap" and first["advice"]["seed"] == 1
    )
    assert "material" not in first
    assert git(root, "status", "--porcelain") == ""
    assert (root / "regen/runs/study/advice.jsonl").is_file()
    said = "\n".join(person.lines)
    assert "Advice 1 of 2: the changes of core.calc (M0" in said
    assert "Advice 2 of 2: the failed rebuild of core.calc, seed " in said
    (root / "regen/runs/study/advice.jsonl").write_text("{}\n")
    assert study_changes(root, "regen/runs/study") == []
    assert walk(root, Person()) == "gate" and len(model.advised) == 2


def test_a_stopped_walk_asks_for_no_advice_that_it_has(tmp_path, model):
    root = project(tmp_path / "demo")
    small(root, failures=1, runs=3)
    model.modules = [GOOD_CALC, BAD_CALC]
    model.advice = [advice_reply("evaluation-gap"), 500]
    person = Person(plan="1", gate="evaluation-gap")
    assert walk(root, person) == "fault"
    assert "the model server does not answer" in person.lines[-1]
    assert [a["id"].split("-")[0] for a in answers(root)["advice"]] == ["gate"]
    model.advice = [advice_reply("model-gap")]
    model.advised.clear()
    assert walk(root, Person(gate="evaluation-gap", coding="record-gap")) == "account"
    assert len(model.advised) == 1
    assert [d["followed"] for d in answers(root)["decision"]] == [True, False]


def test_an_unusable_reply_is_asked_once_more_and_then_recorded(tmp_path, model):
    root = project(tmp_path / "demo")
    small(root, failures=1, runs=1)
    model.modules = [BAD_CALC]
    model.advice = ["no", "no", "no", advice_reply("model-gap")]
    person = Person(plan="1", gate="evaluation-gap", coding="model-gap")
    assert walk(root, person) == "account"
    assert [body["seed"] for body in model.advised] == [1, 2, 1, 2]
    gate, coding = answers(root)["advice"]
    assert (gate["answer"], gate["seed"]) == ("", 2)
    assert gate["problem"] == "the reply holds no JSON object"
    assert (coding["answer"], coding["seed"]) == ("model-gap", 2)
    first, second = questions(person)
    assert first["advice"] is None and first["evidence"]
    assert second["advice"]["answer"] == "model-gap"
    assert "followed" not in answers(root)["decision"][0]


def test_the_advice_comes_from_the_default_model_whatever_rebuilt(tmp_path, model):
    root = project(tmp_path / "demo")
    write_ui(
        root,
        UiConfig(
            protocol="study-protocol",
            study="study",
            plan=StudyPlan(
                units=(UNIT,),
                limits=Limits(failures=1, runs=1),
                models=(Model(SMALL),),
            ),
        ),
    )
    model.modules = [BAD_CALC]
    person = Person(plan="1", gate="evaluation-gap", coding="model-gap")
    assert walk(root, person) == "account", person.lines[-3:]
    assert set(model.built) == {SMALL}
    assert {body["model"] for body in model.advised} == {KEY}
    assert answers(root)["advice"][0]["model"] == KEY + "@bf16"


def test_a_study_of_two_models_rebuilds_each_and_names_them(tmp_path, model):
    """Each unit is rebuilt by both models with the same seeds, the default one advises,
    and every text that shows an arm names its model."""
    root = project(tmp_path / "demo")
    write_ui(
        root,
        UiConfig(
            protocol="study-protocol",
            study="study",
            plan=StudyPlan(
                units=(UNIT,),
                limits=Limits(failures=1, runs=1),
                models=(Model(KEY), Model(SMALL)),
            ),
        ),
    )
    model.modules = [GOOD_CALC, BAD_CALC]
    person = Person(plan="1", gate="evaluation-gap", coding="model-gap")
    assert walk(root, person) == "account", person.lines[-3:]
    first, second = model_tag(KEY), model_tag(SMALL)
    assert list(dict.fromkeys(model.built)) == [KEY, SMALL]
    assert sorted(places(root)) == sorted(
        f"core.calc-full-{name}-seed1-try1" for name in (first, second)
    )
    assert {body["model"] for body in model.advised} == {KEY}
    plan = next(q["question"] for q in person.asked if q["id"] == "plan")
    assert f"by each of 2 models: {first}, {second}." in plan
    coding = next(q for q in person.asked if q["id"].startswith("coding"))
    assert coding["id"] == f"coding-{UNIT}-1-{second}"
    assert f"seed 1 of {second}" in coding["question"]
    assert f"calc ({second}): 1 of 1 runs failed" in person.lines[-1]
    units = state.document(state.position(root))["results"]["units"]
    assert [u["model"] for u in units] == [first, second]
    assert git(root, "status", "--porcelain") == ""
    assert run_checks(load_spec(root)) == []


def test_a_study_of_one_model_does_not_name_it_in_its_runs(tmp_path, model):
    root = project(tmp_path / "demo")
    small(root, failures=1, runs=1)
    model.modules = [BAD_CALC]
    person = Person(plan="1", gate="evaluation-gap", coding="model-gap")
    assert walk(root, person) == "account", person.lines[-3:]
    assert places(root) == ["core.calc-full-seed1-try1"]
    tag = model_tag(KEY)
    arms = [q["question"] for q in person.asked if q["id"] != "plan"]
    ran = [line for line in person.lines[:-1] if "calc" in line]
    assert "\n- core.calc: " in person.lines[-1]  # the account names no arm
    assert arms and ran and not [text for text in arms + ran if tag in text]
    assert state.document(state.position(root))["results"]["units"][0]["model"] == ""


def test_a_machine_without_the_default_model_asks_without_advice(
    tmp_path, model, monkeypatch
):
    monkeypatch.setattr(lms, "_memory_gb", lambda: 64.0)
    root = project(tmp_path / "demo")
    small(root, failures=1, runs=3)
    model.modules = [GOOD_CALC, BAD_CALC]
    person = Person(plan="1", model="1")  # yes to the weaker model that rebuilds
    assert walk(root, person) == "gate"
    plan = next(q["question"] for q in person.asked if q["id"] == "plan")
    assert "so I ask you my questions without advice." in plan
    later = Person(gate="evaluation-gap", coding="model-gap")  # loads no model at all
    assert walk(root, later) == "done", later.lines[-3:]
    assert model.advised == [] and "advice" not in answers(root)
    assert [q["id"].split("-")[0] for q in later.asked] == ["gate", "coding"]
    for question in later.asked:
        assert question["advice"] is None and question["evidence"]
        assert "again" not in [o["key"] for o in question["options"]]
    assert sum("without advice" in line for line in later.lines) == 1
    assert "no window for questions" in "\n".join(later.lines)
    assert not any("window" in question for question in later.asked)
    # the account holds what to do next once, and the walk says it once
    shown = "\n".join(later.lines)
    assert shown.count("The study is complete:") == 1 and "What to do next" not in shown
    assert "What to do next" in (root / "regen/runs/study/account.md").read_text()
    assert "followed the advice" not in later.lines[-1]


def test_a_change_asked_singly_shows_the_advice_of_its_place(tmp_path, model):
    root = project(tmp_path / "demo")
    small(root, failures=1, runs=3)
    model.modules = [GOOD_CALC, BAD_CALC]

    class Singly(Person):
        def ask(self, decision):
            answer = super().ask(decision)
            several = decision["id"].startswith("gate") and len(decision["names"]) > 1
            return Answer("one by one") if several else answer

    person = Singly(plan="1", gate="evaluation-gap", coding="model-gap")
    assert walk(root, person) == "account"
    assert len(model.advised) == 2  # no advice for the single changes
    singles = [q for q in questions(person) if "group" in q]
    assert [q["advice"]["group"] for q in singles] == [2, 2]
    given = answers(root)["decision"]
    assert [d["answer"] for d in given][:1] == ["one by one"]
    assert [d.get("followed") for d in given] == [None, None, None, True]


class Again(Person):
    """Asks for a second answer where a question offers one, then answers."""

    def ask(self, decision):
        answer = super().ask(decision)
        offered = [o["key"] for o in decision["options"]]
        return Answer("again") if "again" in offered else answer


def test_a_second_answer_is_asked_once_and_stored_beside_the_first(tmp_path, model):
    root = project(tmp_path / "demo")
    small(root, failures=1, runs=3)
    model.modules = [GOOD_CALC, BAD_CALC]
    model.advice = [
        advice_reply("evaluation-gap"),
        advice_reply("model-gap"),
        advice_reply("evaluation-gap"),  # the same at the gate
        advice_reply("record-gap"),  # another one for the failed rebuild
    ]
    person = Again(plan="1", gate="evaluation-gap", coding="model-gap")
    assert walk(root, person) == "account"
    assert [body["seed"] for body in model.advised] == [1, 1, 2, 2]
    gate, gate_again, _, coding_again = questions(person)
    assert gate["second"] is None and gate["differ"] is None
    assert gate["options"][-2]["label"] == ("ask the model a second time (about 1 min)")
    assert (gate_again["differ"], coding_again["differ"]) == (False, True)
    assert coding_again["second"]["answer"] == "record-gap"
    assert "again" not in [o["key"] for o in coding_again["options"]]
    assert [a["n"] for a in answers(root)["advice"]] == [1, 1, 2, 2]
    assert [d["followed"] for d in answers(root)["decision"]] == [True, True]
    closing = person.lines[-1]
    assert "You followed the advice in 2 of 2 questions." in closing
    assert "asked for a second answer 2 times, and 1 differed." in closing
    assert "do not show whether the advice was right" in closing
    advice = state.document(state.position(root))["results"]["advice"]
    assert (advice["followed"], advice["differ"]) == (2, 1)


def test_after_an_unusable_advice_the_model_can_be_asked_again(tmp_path, model):
    root = project(tmp_path / "demo")
    small(root, failures=1, runs=1)
    model.modules = [BAD_CALC]
    model.advice = [  # every advice is given before the first question
        *("no", "no", advice_reply("model-gap")),
        *(advice_reply("evaluation-gap"), advice_reply("model-gap")),
    ]
    person = Again(plan="1", gate="evaluation-gap", coding="model-gap")
    assert walk(root, person) == "account"
    first, again, *_ = questions(person)
    assert first["advice"] is None
    assert first["options"][-2]["label"].startswith("ask the model again (about")
    # the answer that came then is the advice, and the choice is not offered again
    assert again["advice"]["answer"] == "evaluation-gap" and again["second"] is None
    assert "again" not in [o["key"] for o in again["options"]]


def test_a_change_asked_singly_can_get_an_advice_of_its_own(tmp_path, model):
    root = project(tmp_path / "demo")
    small(root, failures=1, runs=3)
    model.modules = [GOOD_CALC, BAD_CALC]

    class Singly(Person):
        def ask(self, decision):
            answer = super().ask(decision)
            gate = decision["id"].startswith("gate")
            if gate and len(decision["names"]) > 1:
                return Answer("one by one")
            if gate and decision["advice"].get("group") and decision["position"] == 1:
                return Answer("again")
            return answer

    person = Singly(plan="1", gate="undecided", coding="record-gap")
    assert walk(root, person) == "account"
    single = [q for q in questions(person) if "group" in q]
    assert single[0]["options"][-2]["label"].startswith(
        "ask the model about this change alone"
    )
    assert "group" not in single[1]["advice"]  # its own advice now
    assert len(model.advised) == 3 and model.advised[-1]["seed"] == 1
    closing = person.lines[-1]
    # one by one is no answer, and only the change with an advice of its own counts
    assert "You followed the advice in 0 of 2 questions" in closing
    assert "answered otherwise in 1 and could not decide in 1." in closing


def test_one_run_is_written_in_the_singular_and_a_split_asks_no_reason(tmp_path, model):
    root = project(tmp_path / "demo")
    small(root, failures=1, runs=1)
    person = Person()
    walk(root, person)
    assert "until 1 run failed or 1 run is done." in person.asked[0]["question"]
    assert walk(root, Person(plan="1")) == "gate"
    model.advised.clear()
    person = Person()
    walk(root, person)
    (split,) = [o for o in person.asked[0]["options"] if o["key"] == "one by one"]
    assert split["reason"] is False


def test_the_view_opens_the_files_and_says_how_to_go_on(tmp_path, model):
    root = project(tmp_path / "demo")

    class Page(Person):
        go_on = "choose go on"
        stay_open = "babregen running"
        sides = "On the right."

    person = Page(plan="3")
    assert walk(root, person) == "plan"
    assert person.opened == [root / "regen/ui.toml"]
    assert "Keep this machine on and babregen running." in person.asked[0]["question"]
    said = "\n".join(person.lines)
    assert "then choose go on." in said and "type babregen" not in said
    later = Page()  # the plan that was opened is not committed yet
    assert walk(root, later) == "plan"
    assert walk(root, Page(plan="4")) == "plan"


def test_an_answer_is_checked_against_the_question():
    options = [{"key": "evaluation-gap"}, {"key": "one by one", "reason": False}]
    asked = {"options": options, "needs_reason": True}
    assert check(asked, Answer("evaluation-gap", "no test")) == ""
    assert check(asked, Answer("one by one")) == ""
    assert "reason" in check(asked, Answer("evaluation-gap", "  "))
    assert "not one of" in check(asked, Answer("no", "x"))
    assert "not one of" in check(
        asked, Answer("evaluation-gap", "x", ("evaluation-gap", "no"))
    )
    assert "Choose one" in check(
        asked, Answer("evaluation-gap", "x", ("evaluation-gap", "one by one"))
    )
    assert (
        check(
            asked | {"multiple": True},
            Answer("evaluation-gap", "x", ("evaluation-gap",)),
        )
        == ""
    )


def test_a_closed_terminal_records_the_run_as_interrupted(tmp_path, model):
    root = project(tmp_path / "demo")
    planned(root, runs=1)
    main = threading.get_ident()

    def close() -> None:
        signal.pthread_kill(main, signal.SIGHUP)
        time.sleep(1)

    model.on_build = close
    restore = stop_like_ctrl_c()
    try:
        with pytest.raises(KeyboardInterrupt):
            walk(root, Person())
    finally:
        restore()
    record = next((root / "regen/runs/study").glob("*-try1/run.toml"))
    assert tomllib.loads(record.read_text())["abort_class"] == "interrupted"


def test_a_question_holds_the_whole_case_and_the_files_to_open(tmp_path, model):
    root = project(tmp_path / "demo")
    small(root, failures=1, runs=3)
    model.modules = [GOOD_CALC, BAD_CALC]
    person = Person(plan="1", gate="evaluation-gap", coding="model-gap")
    assert walk(root, person) == "account"
    gate, coding = questions(person)
    for question in (gate, coding):
        opened = [p["path"] for p in question["evidence"] if p["path"]]
        assert opened and all((root / path).is_file() for path in opened)
    assert gate["whole"] != gate["evidence"]
    (against,) = [p for p in coding["whole"] if p.get("against")]
    assert (root / against["path"]).read_text() == BAD_CALC
    assert (root / against["against"]).is_file()


def test_the_sentences_of_the_views_are_made_in_one_place(tmp_path, model):
    root = project(tmp_path / "demo")
    small(root, failures=1, runs=3)
    model.modules = [GOOD_CALC, BAD_CALC]

    class Watching(Person):
        def show(self, state):
            super().show(state)
            if running := state.get("running"):
                self.kinds.add(running["what"])

    person = Watching(plan="1", gate="evaluation-gap", coding="model-gap")
    person.kinds = set()
    assert walk(root, person) == "account"
    assert person.kinds == {"mutation", "rebuild", "advice"}
    plan = dict(person.asked[0]["plan"])
    assert plan["Units"] == "core.calc" and plan["Time limit"] == "8 hours"
    assert plan["Stopping rule"] == "1 failed run or 3 runs of a unit"
    given = {"answer": "evaluation-gap", "reason": "No call.", "group": 3}
    assert advice_said(given) == (
        "Advice for the 3 changes of this place together: Evaluation gap. No call."
    )
    assert "no usable advice" in advice_said(None)
    assert "weak support" in second_said(given, False)
    asking = {"what": "advice", "started": "2026-01-01T10:00:00Z"}
    assert (
        progress_said(asking, 1767261960.0) == "The model is working: 6 min 0 s so far."
    )
    loading = asking | {"doing": "Loading the model"}
    assert (
        progress_said(loading, 1767261975.0) == "Loading the model: 6 min 15 s so far."
    )


def test_every_choice_of_a_judgement_says_what_it_means(tmp_path, model):
    root = project(tmp_path / "demo")
    small(root, failures=1, runs=3)
    model.modules = [GOOD_CALC, BAD_CALC]
    person = Person(plan="1", gate="evaluation-gap", coding="model-gap")
    assert walk(root, person) == "account"
    gate, coding = questions(person)
    for question in (gate, coding):
        hints = {o["key"]: o["hint"] for o in question["options"]}
        assert all(hints.values()) and {"undecided", "case", "again"} <= set(hints)
    assert "model suggest such a test" in gate["options"][0]["hint"]
    asked, answers, guide = coding["steps"]
    assert asked == "Which verdict fits?" and len(guide) == 3
    assert [key for _, key in answers] == [t.name for t in words.CATEGORIES]
    assert all(
        label.startswith(f"{t.choice}: ")
        for (label, _), t in zip(answers, words.CATEGORIES)
    )
    assert gate["needs_reason"] and not coding["needs_reason"]


def test_an_answer_says_what_it_is_for_and_how_to_change_it(tmp_path, model):
    root = project(tmp_path / "demo")
    small(root, failures=1, runs=3)
    model.modules = [GOOD_CALC, BAD_CALC]
    person = Person(plan="1", gate="evaluation-gap", coding="model-gap")
    assert walk(root, person) == "account"
    said = [line for line in person.lines if line.startswith("babregen stored")]
    gate, coding = questions(person)
    assert said[0] == (
        'babregen stored your answer "Evaluation gap" in regen/runs/study/decisions.toml.'
        f" To change it, you delete the block {gate['id']} there; babregen then asks "
        "you again."
    )
    assert '"Model gap"' in said[1] and len(said) == 2
    # what the sentence says is true: without its block a question is asked again
    path = root / "regen/runs/study/decisions.toml"
    blocks = path.read_text().split("[[")
    kept = [b for b in blocks if not (b.startswith("decision") and coding["id"] in b)]
    path.write_text("[[".join(kept))
    person = Person(coding="record-gap")
    assert walk(root, person) == "account"
    assert [q["id"] for q in questions(person)] == [coding["id"]]
    assert answers(root)["decision"][-1]["answer"] == "record-gap"
    assert git(root, "status", "--porcelain") == ""


class Curious(Person):
    """Asks the model one question at each judgement and then answers it; at the second
    one the model never ends and the person stops it."""

    @contextlib.contextmanager
    def heeding(self):
        stop = threading.Event()
        if self.fake.slow.is_set():
            threading.Timer(0.5, stop.set).start()
        yield stop

    def ask(self, decision):
        answer = super().ask(decision)
        if "window" not in decision or decision["window"]["said"]:
            return answer
        if decision["place"] == "coding":
            self.fake.slow.set()
        return Answer("ask", "What does  this change?")


def test_a_question_of_the_person_is_answered_stored_and_counted(tmp_path, model):
    root = project(tmp_path / "demo")
    small(root, failures=1, runs=3)
    model.modules = [GOOD_CALC, BAD_CALC]
    person = Curious(plan="1", gate="evaluation-gap", coding="model-gap")
    person.fake = model
    assert walk(root, person) == "account"
    answered_, stopped = answers(root)["question"]
    assert answered_["question"] == "What does this change?" and answered_["n"] == 1
    assert (answered_["answer"], answered_["problem"]) == (model.reply, "")
    assert answered_["reasoning_effort"] == "low" and answered_["tokens"] == 30
    assert (stopped["answer"], stopped["problem"]) == ("", "stopped")
    # the material is that of the advice, unchanged, and the question stands below it
    first = model.asked[0]
    assert first["reasoning_effort"] == "low" and first["stream"] is True
    advised_case = model.advised[0]["messages"][1]["content"]
    assert first["messages"][1]["content"] == (
        f"{advised_case}\n## The question of the developer\n\nWhat does this change?\n"
    )
    assert "Do not give or hint at a verdict" in first["messages"][0]["content"]
    said = [q["window"]["said"] for q in questions(person)]
    assert [len(s) for s in said] == [0, 1, 0, 1]
    account = (root / "regen/runs/study/account.md").read_text()
    assert "You asked the model 2 questions in 2 of 2 judgements." in account
    assert "Questions without an answer: 1." in account
    assert model.reply not in account
    assert git(root, "status", "--porcelain") == ""
    # an answer that is taken back keeps the questions about it
    change(root, str(answered_["id"]))
    assert len(answers(root)["question"]) == 2


def test_the_runs_say_what_they_are_and_what_to_do_next(tmp_path, model):
    for stop, start in (("open", "nothing."), ("runs", "answer the questions")):
        said = runs_said([{"stop": stop}])
        assert said[0].startswith("A run is one attempt")
        assert said[-1].startswith(f"What to do now: {start}")
    assert "description" in runs_said([{"stop": "time"}])[1]


def test_the_walk_ends_with_the_account(tmp_path, model):
    root = project(tmp_path / "demo")
    small(root, failures=1, runs=3)
    model.modules = [GOOD_CALC, BAD_CALC]
    printed = io.StringIO()
    view = Terminal(read=lambda _: "", out=printed, interactive=False)
    person = Person(plan="1", gate="evaluation-gap", coding="model-gap")
    states = []
    person.show = states.append
    assert walk(root, person) == "account"
    closing = states[-1]
    assert closing["headline"].startswith("This is the account of your study")
    said = (root / "regen/runs/study/account.md").read_text()
    assert closing["account"] == {"text": said}
    assert all(state["account"] is None for state in states[:-1])
    view.show(closing)
    out = printed.getvalue()
    assert 'The account of the study "study" of samplepkg' in out and "##" not in out
    assert "1 The rebuilds" in out and "account.md holds the text" in " ".join(
        out.split()
    )
    html = panel_html(closing, 0.0)
    assert "<svg" in html and "The account of the study" in html
    assert "<h4>1 The rebuilds</h4>" in html and "<li>core.calc: " in html


def test_the_protocol_names_the_person_who_started_the_study(tmp_path, model):
    root = project(tmp_path / "demo")
    person = Person(plan="1")
    walk(root, person)
    assert "put your name (Ada) on it" in person.asked[0]["question"]
    record = (root / "regen/decisions/study-protocol.toml").read_text()
    assert 'approved_by = "Ada, ' in record


# --- the suggestions ----------------------------------------------------------------

LIMITED = '''"""Calculator."""

LIMIT = 100


def add(a: int, b: int) -> int:
    """Add two numbers."""
    if a > LIMIT:
        raise ValueError("too large")
    return a + b
'''


def limited(tmp_path, model, **limits):
    """A project whose evaluation does not notice the limit, and a model whose second
    rebuild fails."""
    root = project(tmp_path / "demo")
    (root / "src/samplepkg/core/calc.py").write_text(LIMITED)
    git(root, "commit", "-qam", "a limit")
    small(root, failures=1, runs=3, **limits)
    model.modules = [LIMITED, LIMITED.replace("a + b", "a - b")]
    return root


def committed(root, ref):
    names = git(root, "show", "--name-only", "--format=%s", ref).split("\n")
    return names[0], sorted(filter(None, names[1:]))


def test_each_accepted_suggestion_is_one_commit(tmp_path, model):
    root = limited(tmp_path, model)
    person = Person(
        plan="1",
        gate="evaluation-gap",
        coding="record-gap",
        after="1",
        say="1",
        suggest="accept",
    )
    assert walk(root, person) == "done"
    asked = [q for q in person.asked if q["id"].startswith("suggest-")]
    first, second = asked
    # one test notices all three gaps, so two of them need none of their own
    assert first["question"].startswith("Suggestion 1 of 2. A new test (an evaluation)")
    assert "C-1, a sentence of the records" in first["question"]
    assert second["question"].startswith("Suggestion 2 of 2. A new wording")
    assert [o["key"] for o in first["options"]] == [
        "accept",
        "leave",
        "another",
        "case",
    ]
    assert "It notices these changes" in first["evidence"][3]["text"]
    assert "ValueError" in first["evidence"][3]["text"]
    # beside the test: the answer it follows, the sentence of the records, the change
    # first what the records say and the answer, then the test, then the change
    (says, answer), code = first["evidence"][:2], first["evidence"][4]
    assert answer["title"] == "Your answer, which this suggestion follows"
    assert answer["text"].startswith("Evaluation gap.")
    assert says["title"] == "What the records say (C-1)" and says["text"]
    assert code["kind"] in ("change", "code") and "LIMIT" in code["text"]
    assert first["focus"] is True
    assert len(model.suggested) == 2
    # a suggestion is asked for with short thinking, so that the reply fits its budget
    assert all(r["reasoning_effort"] == "low" for r in model.suggested)
    # the headline counts the suggestions that were tried and those still to write; the
    # total falls here because the first test also serves two other answers
    assert [x for x in person.lines if x.startswith("Suggestion ")] == [
        "Suggestion 1 of 4: a test for core.calc.",
        "Suggestion 2 of 2: a new sentence of the records for core.calc.",
    ]
    log = [committed(root, ref) for ref in git(root, "log", "--format=%H").split()]
    accepted = [c for c in log if c[0].startswith(("test:", "docs(records):"))]
    assert [c[0] for c in accepted] == [
        "docs(records): reword C-1 of core.calc",
        "test: add test_the_limit_is_the_largest_first_summand (C-1)",
    ]
    assert accepted[0][1] == [
        "regen/runs/study/decisions.toml",
        "regen/units/core.calc.toml",
    ]
    assert accepted[1][1] == [
        "regen/runs/study/decisions.toml",
        "regen/units/core.calc.toml",
        "tests/test_regen_eval_calc.py",
    ]
    assert git(root, "status", "--porcelain") == ""
    assert not [f for f in run_checks(load_spec(root)) if f.level == "error"]
    said = (root / "regen/runs/study/account.md").read_text()
    assert "A model wrote 2 suggestions for your answers. You accepted 2" in said
    wrote = [x for x in person.doing if x.startswith("The model writes suggestion")]
    assert wrote == ["The model writes suggestion 1", "The model writes suggestion 2"]
    # a count of zero is left out
    assert "did not accept" not in said and "did not pass the check" not in said
    assert said.count("Suggestion: accepted and committed as ") == 2
    assert "no suggestion yet" not in said
    assert "Write tests for the changes" not in said
    assert any(x.startswith("Applied and committed: test:") for x in person.lines)
    head = git(root, "rev-parse", "HEAD")
    again = Person()
    assert walk(root, again) == "done"
    # the follow-up is offered again at each start until it exists
    assert [q["id"] for q in again.asked] == ["follow"] and len(model.suggested) == 2
    assert git(root, "rev-parse", "HEAD") == head


def test_the_person_is_asked_what_the_records_should_say(tmp_path, model):
    root = limited(tmp_path, model)
    person = Person(plan="1", gate="harmless", coding="record-gap", after="1", say="1")
    assert walk(root, person) == "suggestions"
    (asked,) = [q for q in person.asked if q["id"].startswith("say-")]
    assert 'Your reason "because" names no value' in asked["question"]
    assert asked["prompt"] == "What should the records say? One line:"
    user = model.suggested[0]["messages"][1]["content"]
    assert "What the records should say: because" in user
    assert [q["id"] for q in person.asked].index(asked["id"]) < len(person.asked) - 1
    # a new sentence shows the old one once, after the answer and the line of the person
    answer, old = person.asked[-1]["evidence"][:2]
    assert answer["text"].endswith("You wrote for the records: because")
    assert old["title"].startswith("The old sentence (")


def test_a_suggestion_that_is_not_accepted_changes_no_file(tmp_path, model):
    root = limited(tmp_path, model)
    person = Person(plan="1", gate="evaluation-gap", coding="model-gap", after="1")
    assert walk(root, person) == "suggestions"
    (go,) = [q for q in person.asked if q["id"] == "after-account"]
    assert "(about 15 minutes" in go["options"][0]["label"]  # 5 for each of 3
    base = git(root, "rev-parse", "HEAD").strip()
    person = Person(suggest="leave")
    walk(root, person)
    changed = git(root, "diff", "--name-only", base).split()
    assert not [f for f in changed if f.startswith(("tests/", "regen/units/"))]
    left, *_ = [x for x in person.lines if x.startswith("Left out, and nothing was")]
    assert "delete the block" not in left  # such an answer cannot be taken back
    first = next(q for q in person.asked if q["id"].startswith("suggest-"))
    assert ids_said(first).startswith(f"{first['explain']} is an intent item")
    # the gaps that the first test covered come back, one after another
    assert [q["id"] for q in person.asked][1].startswith("suggest-gate-")


def test_another_suggestion_is_offered_once(tmp_path, model):
    root = limited(tmp_path, model)
    person = Person(plan="1", gate="evaluation-gap", coding="model-gap", after="1")
    person.answers["suggest"] = "another"

    class Once(Person):
        def ask(self, decision):
            keys = [o["key"] for o in decision["options"]]
            if decision["id"].startswith("suggest-") and "another" not in keys:
                self.asked.append(decision)
                return None
            return super().ask(decision)

    person = Once(
        plan="1",
        gate="evaluation-gap",
        coding="model-gap",
        after="1",
        suggest="another",
    )
    assert walk(root, person) == "suggestions"
    last = person.asked[-1]
    assert last["id"].endswith("-2")
    assert [o["key"] for o in last["options"]] == ["accept", "leave", "case"]
    assert len(model.suggested) == 2


def test_a_suggestion_shows_the_sentence_that_stands_now(tmp_path, model):
    root = limited(tmp_path, model)
    person = Person(plan="1", gate="harmless", coding="record-gap", after="1", say="1")
    assert walk(root, person) == "suggestions"
    record = root / "regen/units/core.calc.toml"
    text = record.read_text()
    assert "add(a, b) == a + b" in text
    record.write_text(text.replace("add(a, b) == a + b", "add returns the sum."))
    git(root, "commit", "-qam", "reword by hand")
    again = Person()
    walk(root, again)
    (question,) = again.asked
    assert "has changed since the model wrote" in question["question"]
    assert "[-add returns-] the [-sum.-]" == question["evidence"][1]["text"]


def test_the_person_can_stop_at_the_account(tmp_path, model):
    root = limited(tmp_path, model)
    person = Person(plan="1", gate="evaluation-gap", coding="model-gap", after="3")
    assert walk(root, person) == "account"
    last = person.asked[-1]
    assert [o["key"] for o in last["options"]] == ["1", "2", "3"]
    assert "suggest a change for 3 of your answers" in last["options"][0]["label"]
    assert model.suggested == []
    assert (root / "regen/runs/study/account.md").is_file()


def test_a_machine_without_the_default_model_suggests_nothing(
    tmp_path, model, monkeypatch
):
    monkeypatch.setattr(lms, "_memory_gb", lambda: 64.0)
    root = limited(tmp_path, model)
    person = Person(plan="1", model="1", gate="evaluation-gap", coding="model-gap")
    assert walk(root, person) == "done", person.lines[-3:]
    assert any("so I suggest no change" in line for line in person.lines)
    assert model.suggested == []


def test_accepted_rebuilds_are_scored_against_the_new_evaluations(tmp_path, model):
    root = limited(tmp_path, model)
    unlimited = LIMITED.replace('        raise ValueError("too large")', "        pass")
    model.modules = [LIMITED, unlimited, LIMITED.replace("a + b", "a - b")]
    person = Person(
        plan="1", gate="evaluation-gap", coding="model-gap", after="1", suggest="accept"
    )
    assert walk(root, person) == "done", person.lines[-3:]
    study = root / "regen/runs/study"
    before = json.loads((study / "account.json").read_text())
    assert before["recheck"] == [{"unit": UNIT, "rebuilds": 2, "passed": 1}]
    # the counts of the study stay
    assert before["units"][0]["outcomes"] == [True, True, False]
    assert len(list((study / "recheck").iterdir())) == 2
    # the person sees how far the scoring has come
    assert [d for d in person.doing if d.startswith("Scoring")] == [
        "Scoring rebuild 1 of 2",
        "Scoring rebuild 2 of 2",
    ]
    said = (study / "account.md").read_text()
    assert (
        "Against the new evaluations, 1 of 2 accepted rebuilds of core.calc still pass. "
        "The other one shows that a gap was real."
    ) in said
    assert git(root, "status", "--porcelain") == ""
    head = git(root, "rev-parse", "HEAD")
    assert walk(root, Person()) == "done"
    assert git(root, "rev-parse", "HEAD") == head


def test_an_answer_taken_back_is_asked_again(tmp_path, model):
    root = project(tmp_path / "demo")
    small(root, failures=1, runs=3)
    model.modules = [GOOD_CALC, BAD_CALC]

    class Changes(Person):
        def ask(self, decision):
            given = decision["answered"]
            if decision["place"] == "coding" and given and not self.opened:
                self.opened.append(decision)
                return Answer("change", "", (given[0]["id"],))
            return super().ask(decision)

    person = Changes(plan="1", gate="evaluation-gap", coding="model-gap")
    assert walk(root, person) == "account"
    gate = [q for q in questions(person) if q["place"] == "gate"]
    assert len(gate) == 2 and gate[0]["id"] == gate[1]["id"]
    assert gate[1]["answered"] == [] and "advice" in gate[1]
    (shown,) = person.opened[0]["answered"]
    assert shown["said"] == "the changes M003, M004 of core.calc: Evaluation gap"
    assert [b["id"] for b in answers(root)["decision"]] == [
        gate[0]["id"],
        questions(person)[-1]["id"],
    ]


def test_a_finished_study_closes_with_one_statement(tmp_path, model):
    root = project(tmp_path / "demo")
    small(root, failures=1, runs=3)
    model.modules = [GOOD_CALC, BAD_CALC]
    person = Person(plan="1", gate="harmless", coding="model-gap", after="3")
    assert walk(root, person) == "done"
    (told,) = [x for x in person.lines if x.startswith("The study is complete: ")]
    said = (root / "regen/runs/study/account.md").read_text()
    assert told.split("\n")[0] in said
    assert "The study is complete: 1 of 2 rebuilds were accepted." in said
    assert "For 2 answers you chose Harmless change or Model gap" in said
    assert "There is nothing left to do" in said and "To do:" not in said


def test_two_answers_for_one_item_get_one_new_sentence(tmp_path, model):
    root = limited(tmp_path, model)
    person = Person(
        plan="1", gate="record-gap", coding="record-gap", after="1", say="1"
    )
    assert walk(root, person) == "suggestions"
    blocks = answers(root)["suggestion"]
    others = {b["for"] for b in blocks[:-1]}
    assert others == set(blocks[-1]["also"])
    (asked,) = [q for q in person.asked if q["place"] == "suggestions"]
    assert asked["total"] == 1
    answer, old, new = asked["evidence"]
    assert answer["text"].startswith("Record gap.")
    assert "[-" in old["text"] and "{+" in new["text"]
    # each of the two reasons names nothing, and the first question offers to leave both
    said = [q for q in person.asked if q["id"].startswith("say-")]
    assert len(said) == 4 and len(said[-1]["options"]) == 2
    assert said[0]["options"][2]["label"] == (
        "leave all 4 answers of this kind to the model"
    )


def test_one_choice_leaves_every_new_sentence_to_the_model(tmp_path, model):
    root = limited(tmp_path, model)
    person = Person(
        plan="1", gate="record-gap", coding="record-gap", after="1", say="3"
    )
    assert walk(root, person) == "suggestions"
    assert len([q for q in person.asked if q["id"].startswith("say-")]) == 1
    left = [b for b in answers(root)["decision"] if b["id"].startswith("say-")]
    assert [b["answer"] for b in left] == ["model"] * 4


def test_each_machine_runs_its_share_and_machine_1_alone_asks(tmp_path, model):
    first = project(tmp_path / "first")
    write_ui(
        first,
        UiConfig(
            protocol="study-protocol",
            study="study",
            plan=StudyPlan(
                units=(UNIT,), limits=Limits(failures=3, runs=4), machines=2
            ),
        ),
    )
    model.modules = [BAD_CALC, GOOD_CALC]
    person = Person(plan="1")
    assert walk(first, person) == "share", person.lines[-3:]
    plan = person.asked[0]["question"]
    assert "The seeds are split over 2 machines" in plan
    record = (first / "regen/decisions/study-protocol.toml").read_text()
    assert "over 2 machines" in record
    asked = person.asked[-1]["question"]
    assert "Up to 2 runs of the other machines" in asked
    assert "git pull --no-rebase --no-edit <ssh>:<project> babregen/study" in asked

    # a clone as it is made right after the start of the study
    second = clone(tmp_path, "second", first)
    git(second, "reset", "-q", "--hard", "babregen-study-protocol")
    assert position(second).place == "share"
    other = Person(machine="2")
    model.modules = [GOOD_CALC]
    assert walk(second, other) == "share", other.lines[-3:]
    assert [q["id"] for q in other.asked] == ["machine"]
    assert "Fetch it on machine 1 with: git pull" in other.lines[-1]
    names = sorted(p.name for p in (second / "regen/runs/study").glob("*-try*"))
    assert names == ["core.calc-full-seed2-try1", "core.calc-full-seed4-try1"]
    assert not (second / "regen/runs/study/mutation").exists()
    assert not (second / "regen/runs/study/controls").exists()

    git(
        first,
        "pull",
        "-q",
        "--no-rebase",
        "--no-edit",
        str(second),
        "babregen/study",
    )
    again = Person(gate="evaluation-gap", coding="model-gap")
    assert walk(first, again) == "account", again.lines[-3:]
    assert "Machine hours" not in again.lines[-1]  # both clones have one host
    assert git(first, "status", "--porcelain") == ""


def test_a_run_from_the_old_records_is_judged_by_the_new_evaluations(tmp_path, model):
    root = limited(tmp_path, model)
    unlimited = LIMITED.replace('        raise ValueError("too large")', "        pass")
    # the first study, then seed 4 from before and seed 4 from the records of now
    bad = LIMITED.replace("a + b", "a - b")  # three attempts of the second run
    model.modules = [LIMITED, bad, bad, bad, unlimited, LIMITED]
    person = Person(
        plan="1",
        gate="evaluation-gap",
        coding="model-gap",
        after="1",
        suggest="accept",
        follow="1",
    )
    walk(root, person)
    (offer,) = [q for q in person.asked if q["id"] == "follow"]
    assert offer["question"] == "Shall I propose the follow-up study now?"
    # the question is on top and says what the first answer starts
    assert offer["focus"] is True
    assert "Nothing runs before you agree to it." in offer["options"][0]["hint"]
    # the offer stands once, in the one closing statement
    (told,) = [x for x in person.lines if x.startswith("The study is complete: ")][:1]
    assert "- Follow-up study: You accepted 1 change." in told
    assert "from the records before and after your changes" in told
    upto = person.lines[: person.lines.index(told) + 1]
    assert sum(x.count("A follow-up study can show") for x in upto) == 1
    study = root / "regen/runs/study-2"
    record = tomllib.loads((study / "core.calc-before-seed4-try1/run.toml").read_text())
    # the old evaluations accept the module without the limit, the new test does not
    assert record["accepted"] and not record["judged"]["accepted"]
    assert record["base"]["commit"] != record["judged"]["commit"]
    assert record["inputs"]["bundle"] == "before"
    n = json.loads((study / "account.json").read_text())
    before, after = n["units"]
    assert (before["outcomes"], after["outcomes"][:1]) == ([False], [True])
    assert n["checks"]["same_result"] == n["checks"]["scored_again"]
    (compared,) = n["comparisons"]
    assert (compared["first"], compared["second_only"]) == ("before", 1)
    said = (study / "account.md").read_text()
    assert "the records before your changes against the records after them" in said


def test_a_follow_up_keeps_the_machines_and_splits_both_arms(tmp_path, model):
    first = project(tmp_path / "first")
    write_ui(
        first,
        UiConfig(
            protocol="study-protocol",
            study="study",
            plan=StudyPlan(
                units=(UNIT,), limits=Limits(failures=3, runs=4), machines=2
            ),
        ),
    )
    # three attempts, so that seed 1 fails
    model.modules = [BAD_CALC, BAD_CALC, BAD_CALC, GOOD_CALC]
    assert walk(first, Person(plan="1")) == "share"
    second = clone(tmp_path, "second", first)
    assert walk(second, Person(machine="2")) == "share"
    pull = ("pull", "-q", "--no-rebase", "--no-edit")
    git(first, *pull, str(second), "babregen/study")
    person = Person(gate="harmless", coding="model-gap", after="3")
    assert walk(first, person) == "done", person.lines[-3:]

    record = first / "regen/units/core.calc.toml"
    record.write_text(record.read_text().replace("Adds numbers.", "Adds integers."))
    git(first, "commit", "-qam", "docs(records): integers")
    person = Person(follow="1", plan="1")
    assert walk(first, person) == "share", person.lines[-3:]
    ui = load_ui(first)
    assert (ui.study, ui.plan.machines) == ("study-2", 2)
    # the plan says what a follow-up study compares; that of a first study does not
    (asked,) = [q for q in person.asked if q["id"] == "plan"]
    assert dict(asked["plan"])["Compares"].startswith("each unit is rebuilt twice")
    assert (
        '(the study "study") and from its records now'
        in dict(asked["plan"])["Compares"]
    )

    def runs(root):
        return sorted(p.name for p in (root / "regen/runs/study-2").glob("*-try*"))

    def both_arms(*seeds):
        return sorted(
            f"core.calc-{arm}-seed{seed}-try1"
            for arm in ("before", "full")
            for seed in seeds
        )

    assert runs(first) == both_arms(5, 7)
    git(second, *pull, str(first), "babregen/study")
    assert walk(second, Person(machine="2")) == "share"
    assert runs(second) == sorted(both_arms(5, 7) + both_arms(6, 8))


def test_the_second_part_opens_short_and_each_answer_says_what_follows(tmp_path, model):
    root = project(tmp_path / "demo")
    small(root, failures=1, runs=3)
    model.modules = [GOOD_CALC, BAD_CALC]
    person = Person(plan="1", gate="evaluation-gap", coding="model-gap")
    assert walk(root, person) == "account"
    (opening,) = [x for x in person.lines if x.startswith("Part 2:")]
    assert (
        len(re.findall(r"\.(?:\s|$)", opening)) <= 4 and "1 rebuild failed" in opening
    )
    (said,) = [x for x in person.lines if 'answer "Model gap"' in x]
    assert "your records stay as they are" in said and "To change it" in said
    _, coding = questions(person)
    assert coding["evidence"][0]["kind"] == "facts" and coding["steps"]
    assert thinks_said(coding).startswith("The model thinks: ")
