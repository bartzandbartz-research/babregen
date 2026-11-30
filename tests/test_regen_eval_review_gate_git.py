# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The two git calls and the salt that the gate added to the engine."""

from __future__ import annotations

import pytest
from conftest import git

import babregen._git as _git  # noqa: PLR0402 - the check reads "from babregen import" as the root package
from babregen.review import dump, load
from babregen.review.formats import validate

pytestmark = pytest.mark.regen


def test_added_in_is_the_oldest_commit_that_added_the_file_and_commit_time_is_its_time(
    repo,
):
    git(repo, "init", "-q")
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "one")
    (repo / "new.txt").write_text("a\n", encoding="utf-8")
    git(repo, "add", "new.txt")
    git(repo, "commit", "-q", "-m", "two")
    (repo / "new.txt").write_text("b\n", encoding="utf-8")
    git(repo, "commit", "-q", "-am", "three")
    two = git(repo, "rev-parse", "HEAD~1")
    assert _git.added_in(repo, "new.txt") == two
    assert _git.added_in(repo, "missing.txt") == ""
    assert _git.commit_time(repo, two) == int(
        git(repo, "show", "-s", "--format=%ct", two)
    )


def test_added_in_is_the_commit_that_brought_the_path_also_by_rename_or_copy(repo):
    git(repo, "init", "-q")
    git(
        repo, "config", "log.follow", "true"
    )  # a user setting that follows the old name
    git(repo, "config", "diff.renames", "copies")
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "one")
    (repo / "old.txt").write_text("a long enough line to be recognised\n" * 5)
    git(repo, "add", "old.txt")
    git(repo, "commit", "-q", "-m", "two")
    git(repo, "mv", "old.txt", "renamed.txt")
    git(repo, "commit", "-q", "-m", "three")
    (repo / "copy.txt").write_text((repo / "renamed.txt").read_text())
    git(repo, "add", "copy.txt")
    git(repo, "commit", "-q", "-m", "four")
    three, four = git(repo, "rev-parse", "HEAD~1"), git(repo, "rev-parse", "HEAD")
    assert _git.added_in(repo, "renamed.txt") == three
    assert _git.added_in(repo, "copy.txt") == four
    assert _git.state(repo, "copy.txt") == "clean"


def test_state_tells_clean_modified_and_never_committed_files_apart(repo):
    git(repo, "init", "-q")
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "one")
    (repo / "regen" / "architecture.toml").write_text("# changed\n")
    (repo / "new.txt").write_text("x\n")
    assert _git.state(repo, "regen/architecture.toml") == "modified"
    assert _git.state(repo, "new.txt") == "untracked"
    git(repo, "add", "new.txt")  # staged is not committed
    assert _git.state(repo, "new.txt") == "untracked"
    assert _git.state(repo, "regen/units/core.calc.toml") == "clean"
    assert _git.state(repo, "missing.txt") == "untracked"


def test_a_proposals_file_may_carry_a_salt_after_format(tmp_path):
    data = {
        "proposed_by": "fixture-agent",
        "proposal": [
            {"unit": "u.v", "id": "M001", "verdict": "gap", "reason": "fixture reason"}
        ],
    }
    assert "salt" not in dump("gate-proposals", data)
    text = dump("gate-proposals", {**data, "salt": "a" * 64})
    assert text.startswith(f'format = 1\nsalt = "{"a" * 64}"\nproposed_by =')
    path = tmp_path / "first.toml"
    path.write_text(text, encoding="utf-8")
    assert load(path, "gate-proposals")["salt"] == "a" * 64
    with pytest.raises(Exception, match="salt"):
        validate("gate-proposals", {**data, "salt": "xyz"})
