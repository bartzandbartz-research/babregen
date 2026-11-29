# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The two git calls and the salt that the gate added to the engine."""

from __future__ import annotations

import pytest
from conftest import git

from babregen.review import _git, dump, load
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
