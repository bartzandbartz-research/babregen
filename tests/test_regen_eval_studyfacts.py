# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of the unit babregen.studyfacts (regen/units/studyfacts.toml).

What a study directory holds and which files of its machine part are not committed. Every study is built from fixture files in a project in a
subdirectory of its repository.
"""

from __future__ import annotations

import pytest
from study_help import STUDY, closed_machine_part, run

from babregen import studyfacts
from babregen._tools import ConfigurationError
from babregen.limits import Limits
from babregen.studyfacts import (
    DEVIATIONS,
    DEVIATIONS_OF,
    Results,
    hours_by_host,
    machine_hours,
    past_stop,
    read_deviations,
    study_facts,
)
from babregen.studyplan import Arm, Model, StudyPlan

pytestmark = pytest.mark.regen


def test_the_machine_part_leaves_out_the_answers_and_what_is_no_result(sub):
    closed_machine_part(sub, commit=True)
    assert studyfacts.study_changes(sub, STUDY) == []
    study = sub / STUDY
    for rel in (
        "decisions.toml",
        "gate/sealed/proposal-a.toml",
        "core.calc-seed3-try1/candidate.py",  # a stopped command: no run.toml
    ):
        (study / rel).parent.mkdir(parents=True, exist_ok=True)
        (study / rel).write_text("x\n")
    assert studyfacts.study_changes(sub, STUDY) == []
    (study / "setup").mkdir()
    (study / "setup" / "pytest.log").write_text("1 passed\n")
    (study / "core.calc-seed2-try1" / "run.toml").write_text("changed = true\n")
    (study / "rescore" / "core.calc-seed1-try1" / "candidate.py").unlink()
    assert studyfacts.study_changes(sub, STUDY) == [
        f"{STUDY}/core.calc-seed2-try1/run.toml",
        f"{STUDY}/rescore/core.calc-seed1-try1/candidate.py",
        f"{STUDY}/setup/pytest.log",
    ]


def test_the_facts_count_the_controls_the_runs_and_their_copies(sub):
    report, _ = closed_machine_part(sub, commit=False)
    found = studyfacts.find_results(sub, STUDY)
    facts = studyfacts.study_facts(found, STUDY)
    assert facts.controls == {"calc-positive": "accepted", "calc-negative": "rejected"}
    assert facts.reports == {"samplepkg.core.calc": report}
    assert facts.mutated == {"samplepkg.core.calc": 2}
    assert set(facts.verdicts) == set(facts.kept) and len(facts.verdicts) == 2
    assert not facts.wrong and not facts.differ


def test_the_facts_count_the_arms_their_outcomes_and_the_machine_hours(sub):
    closed_machine_part(sub, commit=False)
    times = {"started": "2026-01-01T10:00:00Z", "finished": "2026-01-01T10:30:00Z"}
    run(sub, "core.calc-seed3-try1", 3, status="aborted", **times)
    run(sub, "core.calc-contract-seed1-try1", 1, accepted=False,
        inputs={"bundle": "contract"}, **times)  # fmt: skip
    facts = studyfacts.study_facts(studyfacts.find_results(sub, STUDY), STUDY)
    ((unit, _, _),) = {arm for arm in facts.arms if arm.bundle == "full"}
    assert set(facts.arms) == {(unit, "full", ""), (unit, "contract", "")}
    assert list(facts.arms[(unit, "full", "")]) == [1, 2, 3]
    assert facts.hours == 1.0
    block = {"id": studyfacts.left_out_id(unit, "full", 3)}
    other = {"id": studyfacts.left_out_id(unit, "contract", 2)}
    full = facts.arms[(unit, "full", "")]
    assert studyfacts.outcomes(full, [], unit, "full") == {1: True, 2: False}
    assert studyfacts.outcomes(full, [block, other, {"id": "D1"}], unit, "full") == {
        1: True,
        2: False,
        3: None,
    }


def test_the_runs_of_two_models_are_two_arms(sub):
    closed_machine_part(sub, commit=False)
    one = {"seed": 1, "model": "org/one"}
    two = {"seed": 1, "model": "org/two"}
    run(sub, "core.calc-one-seed1-try1", generator=one, accepted=True)
    run(sub, "core.calc-two-seed1-try1", generator=two, accepted=False)
    found = studyfacts.find_results(sub, STUDY)
    models = (Model("org/one"), Model("org/two"))
    plan = StudyPlan(units=("samplepkg.core.calc",), models=models)
    facts = studyfacts.study_facts(found, STUDY, plan)
    for arm, accepted in zip(plan.arms, (True, False), strict=True):
        label = plan.label(arm.model)
        mine = facts.arms[arm]
        got = studyfacts.outcomes(mine, [], arm.unit, arm.bundle, label)
        assert got == {1: accepted}
    # a seed is left out for the arm of one model, not for both
    block = {"id": studyfacts.left_out_id("calc", "full", 2, "one")}
    assert studyfacts.outcomes({}, [block], "calc", "full", "one") == {2: None}
    assert studyfacts.outcomes({}, [block], "calc", "full", "two") == {}
    assert studyfacts.outcomes({}, [block], "calc", "full") == {}


def test_nothing_below_sealed_is_opened_and_a_corrupt_file_is_named(sub):
    closed_machine_part(sub, commit=False)
    study = sub / STUDY
    for folder in ("sealed/x", "old/sealed/x"):
        (study / folder).mkdir(parents=True)
        (study / folder / "run.toml").write_text("this is [not toml\n")
    (study / "core.calc-seed9-try1").mkdir()
    (study / "core.calc-seed9-try1" / "run.toml").write_text("this is [not toml\n")
    found = studyfacts.find_results(sub, STUDY)
    assert [name for name, _ in found.unreadable] == [
        f"{STUDY}/core.calc-seed9-try1/run.toml"
    ]
    assert not any("sealed" in rel for rel, _ in found.runs)


def test_the_rules_of_one_record_are_functions():
    run = {"status": "completed", "accepted": True, "final": {"sha256": "a1"}}
    copy = {"accepted": True, "final": {"sha256": "a1"}}
    assert studyfacts.reproduction(run, None) == "not done"
    assert studyfacts.reproduction(run, copy) == "reproduced"
    assert studyfacts.reproduction(run, copy | {"accepted": False}) == "differs"
    assert studyfacts.reproduction(run, copy | {"final": {"sha256": "zz"}}) == "differs"
    assert studyfacts.reproduction(run, {"accepted": True}) == "differs"
    for no_verdict in (
        run | {"status": "aborted"},
        {"status": "completed", "final": {"sha256": "a1"}},
        {"status": "completed", "accepted": True},
        {"status": "completed", "accepted": True, "final": "a1"},
    ):
        assert studyfacts.reproduction(no_verdict, copy) == "-"

    report = {
        "planted": 3,
        "killed": 1,
        "mutant": [
            {"id": "M001", "killed": True},
            {"id": "M002", "killed": False},
            {"id": "M003"},
        ],
    }
    assert studyfacts.survivors(report) == ("M002", "M003")
    assert studyfacts.survivor_count(report) == 2
    assert studyfacts.survivors({"planted": 2, "killed": 1}) == ()
    assert studyfacts.survivors({"mutant": "M001"}) == ()
    for counts in ({"planted": "many", "killed": 1}, {"planted": 2}, {"killed": True}):
        assert studyfacts.survivor_count(counts) is None

    assert studyfacts.expected_verdict("calc-positive") == "accepted"
    assert studyfacts.expected_verdict("calc-negative-r2") == "rejected"
    assert studyfacts.expected_verdict("calc_other") == ""


def test_the_deviations_file_is_read_as_the_command_writes_it_and_a_bad_one_is_refused(
    tmp_path,
):
    path = tmp_path / studyfacts.DEVIATIONS
    assert studyfacts.read_deviations(path) == []  # no file, no block
    path.write_text(
        '[[deviation]]\nid = "D1"\nclause = 3\ntext = "The server was down."\n'
    )
    assert studyfacts.read_deviations(path) == [
        {"id": "D1", "clause": 3, "text": "The server was down."}
    ]
    for bad, why in (
        ("[[deviation]\n", "invalid TOML"),
        ('[[deviation]]\nid = "D1"\n', "lacks clause, text"),
        ('[[deviation]]\nid = "D1"\nclause = "3"\ntext = "x"\n', "must be an integer"),
        ("other = 1\n", "unknown key"),
    ):
        path.write_text(bad)
        with pytest.raises(ConfigurationError, match=why):
            studyfacts.read_deviations(path)


def test_runs_behind_a_gap_and_the_files_of_other_machines_are_counted_as_such(
    tmp_path,
):
    limits = Limits(failures=2, runs=10)
    assert past_stop({1: False, 3: False, 4: True}, limits) == {3, 4}
    head = '[[deviation]]\nid = "D{}"\nclause = 6\ntext = "t"\n'
    (tmp_path / DEVIATIONS).write_text(head.format(1))
    (tmp_path / DEVIATIONS_OF.format(2)).write_text(head.format(2))
    found = read_deviations(tmp_path / DEVIATIONS)
    assert [block["id"] for block in found] == ["D1", "D2"]
    plan = StudyPlan(units=("a.b",), machines=2)
    hour = {"started": "2026-01-01T10:00:00Z", "finished": "2026-01-01T11:00:00Z"}
    facts = study_facts(Results(), "s", plan)
    facts.arms[Arm("a.b", "full")] = {
        1: [("x", hour | {"host": "a"})],
        2: [("y", hour | {"host": "b"}), ("z", hour | {"host": "b"})],
    }
    assert machine_hours(facts, plan) == {1: 1.0, 2: 2.0}
    records = [r for tries in facts.arms.popitem()[1].values() for _, r in tries]
    assert hours_by_host(records) == {"a": 1.0, "b": 2.0}


def test_the_verdict_against_the_new_evaluations_counts():
    run = {"status": "completed", "accepted": True, "judged": {"accepted": False}}
    assert studyfacts.outcomes({4: [run]}, [], "p.calc", "before") == {4: False}
