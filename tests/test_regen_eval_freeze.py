# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of proposing and freezing a study (`babregen.freeze`)."""

from __future__ import annotations

from dataclasses import replace

import pytest
from conftest import git_available
from walk_project import (
    UNIT,
    controls,
    git,
    mutation,
    planned,
    project,
    put,
    rescored,
    run,
)

from babregen import load_spec, run_checks, state
from babregen.freeze import follow_up, freeze, propose
from babregen.judge import base_inputs
from babregen.limits import Limits
from babregen.studyplan import Generator, load_ui, write_ui

pytestmark = [
    pytest.mark.regen,
    pytest.mark.skipif(not git_available(), reason="git is not installed"),
]

TAG = "babregen-study-protocol"


def proposed(root):
    return propose(load_spec(root), [Generator(model="m", model_sha256="0" * 64)])


def test_the_proposal_has_every_unit_its_controls_and_the_default_limits(tmp_path):
    ui = proposed(project(tmp_path / "demo"))
    assert (ui.study, ui.protocol) == ("study", "study-protocol")
    assert ui.plan.units == (UNIT,) and ui.plan.limits == Limits()
    assert [(c.name, c.expected) for c in ui.plan.controls] == [
        ("core.calc-positive", "accepted"),
        ("core.calc-negative", "rejected"),
    ]
    assert (ui.plan.attempts, ui.plan.tries) == (3, 3)


def test_the_clauses_state_the_numbers_of_the_plan(tmp_path):
    root = project(tmp_path / "demo")
    ui = proposed(root)
    plan = replace(ui.plan, limits=Limits(7, 40, 2.5, 11), tries=4)
    freeze(root, replace(ui, plan=plan), "Ada")
    text = load_spec(root).decisions["study-protocol"].decision
    text = " ".join(text.split())
    for said in ("7 failed runs", "40 runs", "2.5 machine hours", "from seed 11"):
        assert said in text
    assert "at most 4 tries" in text and UNIT in text and "0" * 64 in text
    assert "(10) A deviation" in text


def test_the_freeze_commits_plan_and_record_on_a_branch_and_tags_it(tmp_path):
    root = project(tmp_path / "demo")
    put(root, "other.txt", "not part of it\n")
    git(root, "add", "other.txt")
    assert freeze(root, proposed(root), "Ada") == TAG
    assert git(root, "branch", "--show-current").strip() == "babregen/study"
    assert sorted(git(root, "show", "--name-only", "--format=", TAG).split()) == [
        "regen/architecture.toml",
        "regen/decisions/study-protocol.toml",
        "regen/runs/.gitignore",
        "regen/ui.toml",
    ]
    assert git(root, "status", "--porcelain").split() == ["A", "other.txt"]
    assert run_checks(load_spec(root)) == []
    assert load_spec(root).decisions["study-protocol"].approved_by == "Ada"


def test_a_stop_between_commit_and_tag_is_repaired_by_the_next_call(tmp_path):
    root = project(tmp_path / "demo")
    freeze(root, proposed(root), "Ada")
    head = git(root, "rev-parse", "HEAD")
    git(root, "tag", "-d", TAG)
    freeze(root, load_ui(root), "")
    assert git(root, "rev-parse", TAG) == head == git(root, "rev-parse", "HEAD")


def studied(tmp_path, *verdicts):
    """A finished study of the sample unit with these verdicts, frozen and tagged."""
    root = project(tmp_path / "demo")
    planned(root, failures=2, runs=3)
    git(root, "tag", TAG)
    controls(root)
    mutation(root)
    for seed, accepted in enumerate(verdicts, 1):
        rescored(root, run(root, seed, accepted))
    return root


def followed(root):
    found = state.position(root, advises=False)
    return follow_up(load_spec(root), found.ui, found.facts)


def change_the_records(root):
    record = root / "regen/units/core.calc.toml"
    text = record.read_text()
    assert "Adds numbers." in text
    record.write_text(text.replace("Adds numbers.", "Adds integers."))
    git(root, "add", "regen")
    git(root, "commit", "-qm", "docs(records): say integers")


def test_the_next_study_uses_new_seeds_and_two_versions_of_the_records(tmp_path):
    root = studied(tmp_path, True, False)
    assert followed(root).ui is None and not followed(root).said  # nothing changed
    frozen = git(root, "rev-parse", TAG).strip()
    change_the_records(root)
    follow = followed(root)
    plan = follow.ui.plan
    assert (follow.ui.study, plan.units, plan.bundles) == (
        "study-2",
        (UNIT,),
        ("before", "full"),
    )
    assert plan.limits.first_seed == 4 and plan.follows.commit == frozen
    assert [a.bundle for a in plan.arms] == ["before", "full"]
    assert "with seeds 4, 5, ... in both arms" in follow.said
    then = base_inputs(root, frozen, UNIT, "before")
    now = base_inputs(root, "HEAD", UNIT, "full")
    assert then.bundle == base_inputs(root, frozen, UNIT).bundle != now.bundle
    write_ui(root, follow.ui)
    assert load_ui(root) == follow.ui
    ui = propose(load_spec(root), [Generator(model="m", model_sha256="0" * 64)])
    freeze(root, ui, "Ada")
    text = " ".join(load_spec(root).decisions["study-2-protocol"].decision.split())
    assert f"at commit {frozen} (before)" in text
    assert "pooled over all units" in text and "from seed 4" in text


def test_no_study_follows_when_every_rebuild_of_the_changed_units_passed(tmp_path):
    root = studied(tmp_path, True, True, True)
    change_the_records(root)
    follow = followed(root)
    assert follow.ui is None
    assert "could not show an improvement" in follow.said
