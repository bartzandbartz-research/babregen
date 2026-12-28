# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of the account of a study (`babregen.account`).

A fake ``lms`` and a fake model server stand for LM Studio.
"""

from __future__ import annotations

import json
import shutil
from itertools import permutations

import pytest
from conftest import BAD_CALC, GOOD_CALC, git_available
from test_regen_eval_walk import Person, model, small
from walk_project import (
    clone,
    commit_study,
    control,
    controls,
    git,
    mutation,
    planned,
    project,
    put,
    rescored,
    run,
    split,
)

from babregen import state
from babregen.account import (
    closing,
    comparisons,
    counts,
    numbers,
    text,
    write_account,
)
from babregen.decide.answers import add_decision
from babregen.limits import paired
from babregen.state import position
from babregen.studyplan import set_machine
from babregen.walk import walk

pytestmark = [
    pytest.mark.regen,
    pytest.mark.skipif(not git_available(), reason="git is not installed"),
]

_NEEDS_LSOF = pytest.mark.skipif(
    shutil.which("lsof") is None, reason="lsof is not installed"
)
__all__ = ["model"]  # the fixture of the walk


def finished(tmp_path):
    """A study made by hand: 3 rebuilds, 2 of them failed in the same way, one planted
    fault unnoticed, and the answers of a person."""
    root = project(tmp_path / "demo")
    planned(root, failures=2, runs=3)
    control(root, "calc-positive", True)
    control(root, "calc-negative", False)
    mutation(root, 2)
    names = [run(root, 1, True), run(root, 2, False), run(root, 3, False)]
    study = root / "regen/runs/study"
    who = {"decided_by": "Ada", "decided_at": "2026-01-01T00:00:00Z"}
    gate = {
        "id": "gate-calc-2",
        "place": "gate",
        "unit": "samplepkg.core.calc",
        "names": ["M001"],
        "members": ["M001"],
    }
    coding = gate | {
        "id": "coding-calc-2",
        "place": "coding",
        "names": ["test_add"],
        "members": names[1:],
    }
    add_decision(study, gate, "evaluation-gap", "no test adds", **who)
    add_decision(study, coding, "model-gap", "the records say it", **who)
    return root


def made(root):
    found = state.position(root, advises=False)
    return found, numbers(found.spec, found.ui, found.facts)


def test_the_account_has_the_numbers_of_the_files(tmp_path):
    found, n = made(finished(tmp_path))
    (unit,) = n["units"]
    assert (unit["runs"], unit["failed"], unit["stop"]) == (3, 2, "failures")
    assert unit["outcomes"] == [True, False, False]
    assert [s["minutes"] for s in unit["seeds"]] == [6.0, 6.0, 6.0]
    (entry,) = n["mutation"]
    assert entry["judged"] == {"evaluation-gap": ["M001"]} and entry["places"] == 1
    (failed,) = n["failures"]
    assert (failed["failed"], failed["kinds"]) == (2, 1)
    assert failed["answers"] == {"model-gap": {"kinds": 1, "runs": 2}}
    said = text(n)
    assert f"core.calc: {unit['sentence']}" in said
    assert "did the 3 runs in 18 minutes" in said
    assert "noticed 1 of 2 planted faults" in said
    assert "for it, Evaluation gap" in said
    assert "2 failed runs of 1 kind. By your answers: for each of the 2 runs" in said
    assert "The study is complete: 1 of 3 rebuilds were accepted." in said
    assert (
        "- Evaluation gap, core.calc, change M001 at src/samplepkg/core/calc.py:2: "
        "add a test to tests/test_regen_eval_calc.py. Suggestion: no suggestion yet."
    ) in said
    assert "For 1 answer you chose Model gap: there is nothing to change" in said
    assert "run babregen again: a follow-up study" in said
    assert "nothing left to do" not in said
    assert "What to do next" not in text(n, todo=False)
    # what was done and found stands first; what to do next is last, under its own head
    whole = text(n)
    assert whole.index("## Part 1: What the study did and found") < whole.index(
        "### 1 "
    )
    assert whole.rindex("### ") < whole.index("## Part 2: What to do next")
    assert "The study is complete" not in text(n, todo=False)
    stuck = {"answer": "undecided", "unit": "u", "about": "a", "suggestion": ""}
    line = closing(n | {"todo": [stuck]})
    assert '"Change this answer"' in line and "type c at a question" in line
    assert "decisions.toml" not in line
    assert "2 of 2 gave that result" in said
    # the counts of the state document are the counts of the account
    assert counts(found.root, found.ui, found.facts)["units"] == n["units"]


def test_the_account_is_written_again_only_from_other_files(tmp_path):
    root = finished(tmp_path)
    found, n = made(root)
    files = write_account(found.spec, found.ui, found.facts)
    md, data, svg = (
        root / f"regen/runs/study/account.{x}" for x in ("md", "json", "svg")
    )
    assert sorted(files) == sorted(str(p.relative_to(root)) for p in (md, data, svg))
    assert md.read_text() == text(n) and json.loads(data.read_text()) == n
    assert "<style>" in svg.read_text() and "2 of 3 failed" in svg.read_text()
    before = [p.stat().st_mtime_ns for p in (md, data, svg)]
    write_account(found.spec, found.ui, found.facts)
    assert [p.stat().st_mtime_ns for p in (md, data, svg)] == before


def test_two_models_are_compared_on_the_seeds_that_both_have(tmp_path):
    one = {"unit": "p.calc", "bundle": "full"}
    seeds = lambda *o: [{"seed": k, "outcome": x} for k, x in enumerate(o, 1)]
    units = [
        one | {"model": "a", "seeds": seeds(True, True, False)},
        one | {"model": "b", "seeds": seeds(False, False, False)},
    ]
    (compared,) = comparisons(units)
    assert (compared["first_only"], compared["second_only"]) == (2, 0)
    assert compared["p"] == paired({1: True, 2: True}, {1: False, 2: False}).p == 0.5
    _, n = made(finished(tmp_path))
    said = text(n | {"comparisons": [compared]})
    assert "calc: a against b, on 3 seeds." in said
    assert "only the second at 0" in said and "50 of 100 studies" in said


def test_a_follow_up_with_two_models_keeps_each_model_apart_and_says_what_it_found():
    seeds = lambda *o: [{"seed": k, "outcome": x} for k, x in enumerate(o, 5)]
    units = [
        {"unit": u, "bundle": b, "model": m, "seeds": seeds(*(m == "a",) * 2)}
        for u in ("p.calc", "p.sum")
        for b in ("before", "full")
        for m in ("a", "b")
    ]
    made_ = comparisons(units)
    pooled = {(c["differ_in"], c["same"]): c for c in made_ if not c["unit"]}
    # all units together: the two models and the two versions of the records stay apart
    assert sorted(pooled) == sorted(
        [("bundle", "a"), ("bundle", "b"), ("model", "before"), ("model", "full")]
    )
    assert (pooled["bundle", "a"]["both"], pooled["bundle", "a"]["neither"]) == (4, 0)
    assert (pooled["bundle", "b"]["both"], pooled["bundle", "b"]["neither"]) == (0, 4)
    n = {"study": "s", "units": [], "todo": [], "judged": {}, "comparisons": made_}
    said = closing(n)
    assert said.count("Did your changes help?") == 1
    assert "- a: with the records after your changes the same rebuilds were" in said
    assert "shows no difference (4 seeds of all units together)." in said
    better = pooled["bundle", "b"] | {"neither": 1, "second_only": 3}
    assert "- b: with the records after your changes 3 more and 0 fewer rebuilds" in (
        closing(n | {"comparisons": [better]})
    )


@_NEEDS_LSOF
def test_a_second_walk_leaves_the_account_as_it_is(tmp_path, model):
    root = project(tmp_path / "demo")
    small(root, failures=1, runs=3)
    model.modules = [GOOD_CALC, BAD_CALC]
    person = Person(plan="1", gate="evaluation-gap", coding="model-gap")
    assert walk(root, person) == "account", person.lines[-3:]
    study = root / "regen/runs/study"
    for name in ("account.json", "account.md", "account.svg"):
        assert git(root, "ls-files", f"regen/runs/study/{name}")
    said, head = (study / "account.md").read_text(), git(root, "rev-parse", "HEAD")
    asked = len(model.advised)
    assert walk(root, Person()) == "account"
    assert git(root, "rev-parse", "HEAD") == head and len(model.advised) == asked
    assert (study / "account.md").read_text() == said
    assert git(root, "status", "--porcelain") == ""


def test_the_fourth_kind_of_failure_is_counted_and_not_asked(tmp_path):
    root = project(tmp_path / "demo")
    planned(root, failures=9, runs=5)
    controls(root)
    mutation(root)
    # four kinds: the last has two runs and comes first, the third has one and is left out
    for seed, test in enumerate(["a", "b", "c", "d", "d"], 1):
        name = run(
            root, seed, False, failing=f"tests/test_regen_eval_calc.py::test_{test}"
        )
        rescored(root, name)
    commit_study(root)
    found = state.position(root, advises=False)
    assert found.place == "coding"
    assert [(i["names"][0][-1], len(i["members"])) for i in found.items] == [
        ("d", 2),
        ("a", 1),
        ("b", 1),
    ]
    _, n = made(root)
    assert n["failures"][0]["not_asked"] == {"kinds": 1, "runs": 1}
    assert "1 more kind with 1 run was not judged" in text(n)


def test_the_account_says_how_many_accepted_rebuilds_still_pass(tmp_path):
    root = finished(tmp_path)
    for name, accepted in (("a", "true"), ("b", "false"), ("c", "false")):
        put(
            root,
            f"regen/runs/study/recheck/{name}/run.toml",
            f'unit = "core.calc"\naccepted = {accepted}\n',
        )
    _, n = made(root)
    assert n["recheck"] == [{"unit": "samplepkg.core.calc", "rebuilds": 3, "passed": 1}]
    assert (
        "Against the new evaluations, 1 of 3 accepted rebuilds of core.calc still pass. "
        "The other 2 show that gaps were real."
    ) in text(n)


SEEDS = {1: True, 2: False, 3: True, 4: True, 5: False, 6: True, 7: False, 8: True}


def counted(found):
    keys = ("outcomes", "runs", "failed", "stop", "rate", "low", "high")
    return [{k: unit[k] for k in keys} for unit in found["units"]]


def test_four_machines_give_the_counts_of_one(tmp_path):
    one = project(tmp_path / "one")
    planned(one, runs=8, failures=3)
    for seed, accepted in SEEDS.items():
        run(one, seed, accepted)
    wanted = counted(made(one)[1])
    assert wanted[0]["runs"] == 7 and wanted[0]["stop"] == "failures"

    first = project(tmp_path / "first")
    planned(first, runs=8, failures=3)
    split(first, 4)
    shares = []
    for k in range(1, 5):
        root = clone(tmp_path, f"m{k}", first)
        for seed, accepted in SEEDS.items():
            if (seed - 1) % 4 == k - 1:
                run(root, seed, accepted)
        commit_study(root)
        shares.append(root)
    for n, order in enumerate(permutations(shares, 4)):
        merged = clone(tmp_path, f"merged{n}", first)
        for share in order:
            git(merged, "pull", "-q", "--no-rebase", "--no-edit", str(share), "main")
        set_machine(merged / "regen/runs/study", 1)
        assert counted(made(merged)[1]) == wanted, order
        assert git(merged, "status", "--porcelain") == ""


def test_going_on_without_the_other_machines_is_a_deviation(tmp_path):
    root = project(tmp_path / "demo")
    planned(root, runs=4)
    split(root, 2)
    set_machine(root / "regen/runs/study", 1)
    controls(root)
    mutation(root)
    for seed in (1, 3):
        name = run(root, seed, True)
        record = root / f"regen/runs/study/{name}/run.toml"
        record.write_text(f'host = "a"\n{record.read_text()}')
        copy = root / f"regen/runs/study/rescore/{name}/run.toml"
        copy.parent.mkdir(parents=True)
        shutil.copy(record, copy)
    commit_study(root)
    person = Person(share="2")
    walk(root, person)
    left = (root / "regen/runs/study/deviations.toml").read_text()
    assert "runs-of-other-machines-missing" in left
    assert position(root).place != "share"
    found = made(root)[1]
    (unit,) = found["units"]
    assert unit["stop"] == "missing" and unit["runs"] == 1
    assert "the runs of another machine are not here" in unit["sentence"]
    found["hosts"].append({"host": "b", "hours": 1.0})
    assert "Machine hours by host: a 0.2, b 1.0." in text(found)


def test_a_follow_up_stands_in_the_list_of_things_to_do(tmp_path):
    found = state.position(finished(tmp_path), advises=False)
    n = numbers(found.spec, found.ui, found.facts, "It rebuilds core.calc.")
    said = closing(n)
    assert "- Follow-up study: It rebuilds core.calc. babregen asks" in said
    assert "When the list is done" not in said
    ceiling = numbers(found.spec, found.ui, found.facts, ceiling="At the ceiling.")
    assert "At the ceiling." in closing(ceiling)


def test_the_closing_statement_says_each_thing_to_do_once():
    entry = {"answer": "undecided", "unit": "calc", "suggestion": ""}
    todo = [entry | {"about": f"rebuild r{n}"} for n in (1, 2)]
    said = closing({"study": "s", "units": [], "todo": todo, "judged": {}})
    assert said.count("look again") == 1
    assert "Cannot decide, 2 cases: calc, rebuild r1; calc, rebuild r2: look" in said


def test_accepted_suggestions_stand_under_done_and_the_rest_under_to_do():
    entry = {"answer": "evaluation-gap", "unit": "calc", "about": "change M1"}
    entry |= {"tests": "tests/t.py", "suggestion": "accepted and committed as abc1234"}
    n = {"study": "s", "units": [], "judged": {}, "follow": {"ceiling": "No gain."}}
    said = closing(n | {"todo": [entry]})
    assert "\nDone:\n" in said and "To do:" not in said
    open_ = closing(n | {"todo": [entry, entry | {"suggestion": "no suggestion yet"}]})
    done, todo = open_.split("\nTo do:\n")
    assert "\nDone:\n" in done and "abc1234" in done and "abc1234" not in todo
    assert "no suggestion yet" in todo
    offered = closing(n | {"todo": [entry], "follow": {"offer": "It can help."}})
    assert "It can help." in offered.split("\nTo do:\n")[1]
