# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The planned changes of a study are made on a copy and rebuilt from there."""

from __future__ import annotations

import json
import tomllib
from dataclasses import replace

import pytest
from studio import GOOD_CALC, studio
from test_regen_eval_walk import Person
from walk_project import UNIT, git, project, put

from babregen import load_spec, run_checks
from babregen._tools import ConfigurationError
from babregen.changes import apply_change, changes_left
from babregen.graph import recorded_nodes, stale_units
from babregen.limits import Limits
from babregen.studyplan import (
    Change,
    StudyPlan,
    UiConfig,
    set_machine,
    write_ui,
)
from babregen.walk import walk

pytestmark = pytest.mark.regen

NOTE = "changes/1-outside.patch"
UNIT_CHANGE = "changes/2-unit.patch"


def patches(root):
    """Two committed patches: one outside every bundle, one of an intent item."""
    record = root / "regen/units/core.calc.toml"
    put(root, "notes.txt", "a remark\n")
    git(root, "add", "notes.txt")
    put(root, NOTE, git(root, "diff", "--cached"))
    git(root, "rm", "-q", "-f", "notes.txt")
    text = record.read_text()
    record.write_text(text.replace('"add(a, b) == a + b"', '"add returns a + b."'))
    put(root, UNIT_CHANGE, git(root, "diff"))
    record.write_text(text)
    git(root, "add", "changes")
    git(root, "commit", "-q", "-m", "changes")


PLAN = StudyPlan(
    units=(UNIT,),
    changes=(Change("1-outside"), Change("2-unit", (UNIT,))),
    limits=Limits(failures=1, runs=1),
)


@pytest.mark.parametrize("folder", ["", "sub"])
def test_a_planned_change_leaves_the_branch_as_it_is(tmp_path, folder):
    """Also for a project that is a subfolder of its repository, where ``git apply``
    would skip every path of the patch without a word."""
    root = project(tmp_path / "demo")
    patches(root)
    if folder:
        top = tmp_path / "top"
        top.mkdir()
        root.rename(top / folder)
        root = top / folder
        (root / ".git").rename(top / ".git")
        git(top, "add", "-A")
        git(top, "commit", "-q", "-m", "moved")
    head, branch = git(root, "rev-parse", "HEAD"), git(root, "branch", "--show-current")
    made = {}
    for change in PLAN.changes:
        commit = apply_change(root, "regen/runs/study", PLAN, change.name)
        note = root / f"regen/runs/study/change/{change.name}/stale.json"
        made[change.name] = json.loads(note.read_text())["stale"]
        assert (
            git(root, "rev-parse", f"babregen-study-change-{change.name}").strip()
            == commit
        )
        assert apply_change(root, "regen/runs/study", PLAN, change.name) == commit
    assert made == {"1-outside": [], "2-unit": [UNIT]}
    assert git(root, "rev-parse", "HEAD") == head
    assert git(root, "branch", "--show-current") == branch
    assert git(root, "status", "--porcelain", "--", ".", ":!regen/runs") == ""
    assert len(git(root, "worktree", "list").splitlines()) == 1


def test_a_patch_that_does_not_apply_is_refused(tmp_path):
    root = project(tmp_path / "demo")
    patches(root)
    put(root, UNIT_CHANGE, (root / NOTE).read_text().replace("a remark", "x"))
    put(root, "notes.txt", "there already\n")
    git(root, "add", ".")
    git(root, "commit", "-q", "-m", "other")
    with pytest.raises(ConfigurationError, match="2-unit.patch does not apply"):
        apply_change(root, "regen/runs/study", PLAN, "2-unit")
    assert not (root / "regen/runs/study/change/2-unit/stale.json").exists()


def test_a_walk_rebuilds_from_the_changes_and_the_account_counts_them(
    tmp_path, monkeypatch
):
    root = project(tmp_path / "demo")
    patches(root)
    write_ui(root, UiConfig(protocol="study-protocol", study="study", plan=PLAN))
    with studio(tmp_path, monkeypatch) as model:
        model.modules = [GOOD_CALC, GOOD_CALC]
        person = Person(plan="1", gate="evaluation-gap")
        assert walk(root, person) == "account"
    study = root / "regen/runs/study"
    (run,) = (study / "change/2-unit").glob("*/run.toml")
    record = tomllib.loads(run.read_text())
    tag = git(root, "rev-parse", "babregen-study-change-2-unit").strip()
    assert record["base"]["commit"] == tag and record["accepted"] is True
    assert "add returns a + b." in (run.parent / "bundle.md").read_text()
    assert "add(a, b) == a + b" in (root / "regen/units/core.calc.toml").read_text()
    said = (study / "account.md").read_text()
    assert "- 1-outside: the records call no unit stale, as you expected.\n" in said
    assert (
        "- 2-unit: the records call core.calc stale, as you expected. "
        "1 of 1 rebuild accepted."
    ) in said
    assert git(root, "status", "--porcelain") == ""
    # the rebuild of a change is no run of the unit as the branch states it
    spec = load_spec(root)
    newest = recorded_nodes(spec)
    assert stale_units(spec, {u: n for u, (_, n) in newest.items()}) == ()
    assert run_checks(spec) == []
    protocol = (root / "regen/decisions/study-protocol.toml").read_text()
    assert "1-outside (no unit), 2-unit (samplepkg.core.calc)" in " ".join(
        protocol.split()
    )


def test_only_machine_1_carries_out_the_planned_changes(tmp_path):
    study = tmp_path / "regen/runs/study"
    plan = replace(PLAN, machines=2)
    names = ("1-outside", "2-unit")
    set_machine(study, 2)
    assert changes_left(tmp_path, "regen/runs/study", plan) == ()
    set_machine(study, 1)
    assert changes_left(tmp_path, "regen/runs/study", plan) == names
