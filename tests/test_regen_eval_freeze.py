# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of proposing and freezing a study (`babregen.freeze`)."""

from __future__ import annotations

from dataclasses import replace

import pytest
from conftest import git_available
from walk_project import UNIT, git, project, put

from babregen import load_spec, run_checks
from babregen.freeze import freeze, propose
from babregen.limits import Limits
from babregen.studyplan import Generator, load_ui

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
