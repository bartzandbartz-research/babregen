# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of the unit babregen.studyfacts (regen/units/studyfacts.toml).

What a study directory holds, which files of its machine part are not committed, and what
the gate and the coding wait for. Every study is built from fixture files in a project in a
subdirectory of its repository.
"""

from __future__ import annotations

import shutil

import pytest
from conftest import git
from study_help import STUDY, closed_machine_part, name_the_study, run

from babregen import studyfacts
from babregen._tools import ConfigurationError

pytestmark = pytest.mark.regen


def test_the_gate_and_the_coding_wait_for_the_runs_then_for_the_commit(sub):
    name_the_study(sub)
    assert studyfacts.reviews_wait(sub, STUDY) == ("runs", [])  # no run has a verdict
    closed_machine_part(sub, commit=False)
    on_disk = sorted(
        path.relative_to(sub).as_posix()
        for path in (sub / STUDY).rglob("*")
        if path.is_file()
    )
    assert studyfacts.reviews_wait(sub, STUDY) == ("commit", on_disk)
    git(sub, "add", STUDY)
    git(sub, "commit", "-q", "-m", "the machine part")
    assert studyfacts.reviews_wait(sub, STUDY) == ("", [])
    # a run with a verdict and without its rescored copy opens the machine part again
    shutil.rmtree(sub / STUDY / "rescore" / "core.calc-seed2-try1")
    assert studyfacts.reviews_wait(sub, STUDY) == ("runs", [])


def test_the_machine_part_leaves_out_what_commits_by_itself_and_what_is_no_result(sub):
    closed_machine_part(sub, commit=True)
    assert studyfacts.study_changes(sub, STUDY) == []
    study = sub / STUDY
    for rel in (
        "gate/gate.toml",
        "gate/sealed/proposal-a.toml",
        "coding/coding.toml",
        "coding/proposals/first.toml",
        "practice/coding/coding.toml",
        "figures/runs.svg",
        "REPORT.md",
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
    report, rejected = closed_machine_part(sub, commit=False)
    found = studyfacts.find_results(sub, STUDY)
    facts = studyfacts.study_facts(found, STUDY, sub)
    assert facts.controls == {"calc-positive": "accepted", "calc-negative": "rejected"}
    assert facts.reports == {"samplepkg.core.calc": report}
    assert facts.mutated == {"samplepkg.core.calc": 2}
    assert facts.begun and facts.closed
    assert facts.rejected == (rejected.rsplit("/", 1)[1],)
    assert set(facts.verdicts) == set(facts.kept) and len(facts.verdicts) == 2
    assert not facts.wrong and not facts.differ and not facts.empty


def test_the_facts_count_the_arms_their_outcomes_and_the_machine_hours(sub):
    closed_machine_part(sub, commit=False)
    times = {"started": "2026-01-01T10:00:00Z", "finished": "2026-01-01T10:30:00Z"}
    run(sub, "core.calc-seed3-try1", 3, status="aborted", **times)
    run(sub, "core.calc-contract-seed1-try1", 1, accepted=False,
        inputs={"bundle": "contract"}, **times)  # fmt: skip
    facts = studyfacts.study_facts(studyfacts.find_results(sub, STUDY), STUDY, sub)
    ((unit, _),) = {arm for arm in facts.arms if arm[1] == "full"}
    assert set(facts.arms) == {(unit, "full"), (unit, "contract")}
    assert list(facts.arms[(unit, "full")]) == [1, 2, 3]
    assert facts.hours == 1.0
    block = {"id": studyfacts.left_out_id(unit, "full", 3)}
    other = {"id": studyfacts.left_out_id(unit, "contract", 2)}
    full = facts.arms[(unit, "full")]
    assert studyfacts.outcomes(full, [], unit, "full") == {1: True, 2: False}
    assert studyfacts.outcomes(full, [block, other, {"id": "D1"}], unit, "full") == {
        1: True,
        2: False,
        3: None,
    }


def test_nothing_below_sealed_is_opened_and_a_corrupt_file_is_named(sub):
    closed_machine_part(sub, commit=False)
    study = sub / STUDY
    for folder in ("gate/sealed/x", "coding/sealed/x"):
        (study / folder).mkdir(parents=True)
        (study / folder / "run.toml").write_text("this is [not toml\n")
    (study / "gate" / "gate.toml").write_text("")
    (study / "core.calc-seed9-try1").mkdir()
    (study / "core.calc-seed9-try1" / "run.toml").write_text("this is [not toml\n")
    found = studyfacts.find_results(sub, STUDY)
    assert found.gates == [f"{STUDY}/gate"]
    assert [name for name, _ in found.unreadable] == [
        f"{STUDY}/core.calc-seed9-try1/run.toml"
    ]
    assert not any("sealed" in rel for rel, _ in found.runs)


def test_the_rules_of_one_record_are_functions_that_the_report_shares():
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
