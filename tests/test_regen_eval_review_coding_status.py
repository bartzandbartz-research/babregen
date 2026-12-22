# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of `babregen.review.coding.status` and `rebuild_page`.

They run on a copy of the fixture run ``fibonacci-score-binet`` in a temporary git
repository. Every datum is a fixture.
"""

from __future__ import annotations

import pytest
from coding_project import (
    RUN_NAME,
    Project,
    download,
    make_project,
    own_answers,
    page_hash,
    take_in_final,
    valid_proposal,
    write_proposal,
)
from review_data import refuse_reads

from babregen import __version__
from babregen._tools import ConfigurationError
from babregen.review import _engine, coding, vocab
from babregen.review._engine import ReviewStatus
from babregen.spec import load_spec


@pytest.fixture
def project(tmp_path) -> Project:
    made = make_project(tmp_path)
    coding.start(made.root, made.coding, [made.run])
    return made


def status_of(project: Project) -> ReviewStatus:
    return coding.status(load_spec(project.root), project.coding)


def where(project: Project) -> tuple[str, str]:
    now = status_of(project)
    return now.stage, now.next_step


def refusal(project: Project) -> str:
    """What `page` says in the state: the message it raises, or its problems joined."""
    try:
        done, problems = coding.page(project.root, project.coding)
    except ConfigurationError as exc:
        return str(exc)
    assert done is None, "page builds a page: nothing blocks it"
    return "; ".join(p.format() for p in problems)


def take_own_in(project: Project, tmp_path) -> None:
    data = own_answers(project, page_hash(project, "own"))
    problems, taken = coding.intake(
        project.root, project.coding, download(tmp_path, data)
    )
    assert problems == [] and taken is not None


pytestmark = pytest.mark.regen


def test_every_stage_of_a_coding_directory_gives_its_stage_and_next_step(
    project, tmp_path
):
    now = status_of(project)
    assert (now.stage, now.next_step, now.blocked) == ("started", "page", None)
    assert (now.runs, now.proposals, now.proposals_pass) == (1, False, None)
    assert (now.committed, now.version) == (None, __version__)
    page_hash(project, "own")
    assert where(project) == ("own-page", "intake")
    take_own_in(project, tmp_path)
    now = status_of(project)
    assert (now.stage, now.next_step, now.committed) == (
        "own-taken",
        "commit-answers",
        False,
    )
    assert now.blocked == refusal(project) and "commit it first" in now.blocked
    project.commit("answers-own.toml")
    now = status_of(project)
    assert (now.stage, now.next_step, now.committed) == (
        "proposals-pending",
        "propose",
        True,
    )
    assert now.blocked == refusal_of_missing(project)
    assert now.proposals is False and now.proposals_pass is None
    path = write_proposal(project)
    path.write_text("format = 1\nnot = [valid", encoding="utf-8")
    now = status_of(project)
    assert (now.stage, now.next_step) == ("proposals-pending", "check")
    assert (now.proposals, now.proposals_pass) == (True, False)
    assert now.blocked == refusal(project) and RUN_NAME in now.blocked
    proposal = write_proposal(project)
    now = status_of(project)
    assert (now.stage, now.next_step, now.blocked) == ("ready", "page", None)
    assert (now.proposals, now.proposals_pass) == (True, True)
    page_hash(project, "final")
    assert where(project) == ("ready", "intake")
    problems, taken = take_in_final(project, tmp_path, proposal)
    assert problems == [] and taken is not None
    now = status_of(project)
    assert (now.stage, now.next_step, now.committed) == ("ready", "commit-final", False)
    project.commit("answers-final.toml")
    now = status_of(project)
    assert (now.stage, now.next_step, now.blocked) == ("complete", "none", None)
    assert now.committed is True
    assert now.stage in vocab.CODING_STATUS and now.next_step in vocab.CODING_STEPS


def refusal_of_missing(project: Project) -> str:
    """What `page` raises when no run has a proposal."""
    with pytest.raises(ConfigurationError) as caught:
        coding.page(project.root, project.coding)
    return str(caught.value)


def test_a_run_that_changed_blocks_with_the_problems_that_page_returns(project):
    run_toml = project.run / "run.toml"
    run_toml.write_text(
        run_toml.read_text(encoding="utf-8") + "\n# changed\n", encoding="utf-8"
    )
    now = status_of(project)
    assert now.blocked == refusal(project) and "changed since the start" in now.blocked


def test_a_directory_of_another_version_reports_the_reason_of_page(
    project, monkeypatch
):
    monkeypatch.setattr(_engine, "__version__", "9.9.9")
    now = status_of(project)
    assert (now.stage, now.next_step) == ("other-version", "check")
    assert now.version == __version__ and f"use babregen {__version__}" in now.blocked
    with pytest.raises(ConfigurationError) as caught:
        coding.page(project.root, project.coding)
    assert now.blocked == str(caught.value)
    assert (now.runs, now.proposals) == (1, False)


def test_the_proposals_are_not_read_before_the_own_answers_are_committed(
    project, tmp_path, monkeypatch
):
    (project.coding / "proposals" / f"{RUN_NAME}.toml").write_bytes(b"\xff\xfe \x00 {")
    refuse_reads(monkeypatch, "proposals")
    now = status_of(project)
    assert (now.stage, now.proposals, now.proposals_pass) == ("started", True, None)
    page_hash(project, "own")
    assert status_of(project).proposals_pass is None
    take_own_in(project, tmp_path)
    now = status_of(project)
    assert (now.stage, now.proposals, now.proposals_pass) == ("own-taken", True, None)


def test_malformed_proposals_after_the_commit_give_a_status_not_an_error(
    project, tmp_path
):
    take_own_in(project, tmp_path)
    project.commit("answers-own.toml")
    (project.coding / "proposals" / f"{RUN_NAME}.toml").write_bytes(b"\xff\xfe \x00 {")
    (project.coding / "proposals" / "stray.txt").write_text("x", encoding="utf-8")
    now = status_of(project)
    assert (now.stage, now.proposals, now.proposals_pass) == (
        "proposals-pending",
        True,
        False,
    )
    assert now.blocked and now.blocked == refusal(project)


def test_a_directory_that_is_no_coding_is_refused(tmp_path):
    made = make_project(tmp_path)
    with pytest.raises(ConfigurationError, match="no coding.toml"):
        coding.status(load_spec(made.root), made.coding)


def test_the_rebuild_equals_the_page_file_that_page_wrote_for_every_stage(
    project, tmp_path
):
    spec = load_spec(project.root)
    page_hash(project, "own")
    own = coding.rebuild_page(spec, project.coding, "own")
    assert isinstance(own, bytes)
    assert (project.coding / "coding-own.html").read_bytes() == own
    take_own_in(project, tmp_path)
    project.commit("answers-own.toml")
    with pytest.raises(ConfigurationError, match="no run has a proposal"):
        coding.rebuild_page(spec, project.coding, "final")
    write_proposal(project, valid_proposal(project))
    page_hash(project, "final")
    final = coding.rebuild_page(spec, project.coding, "final")
    assert (project.coding / "coding-final.html").read_bytes() == final != own
    (project.coding / "coding-final.html").write_bytes(final + b" ")
    assert (project.coding / "coding-final.html").read_bytes() != final
    with pytest.raises(ConfigurationError, match="not a stage of a coding"):
        coding.rebuild_page(spec, project.coding, "third")


def test_the_rebuild_of_the_final_page_needs_the_own_answers(project):
    with pytest.raises(ConfigurationError, match="own answers are not taken in"):
        coding.rebuild_page(load_spec(project.root), project.coding, "final")


def test_the_rebuild_of_the_final_page_needs_the_own_answers_committed(
    project, tmp_path
):
    page_hash(project, "own")
    take_own_in(project, tmp_path)
    write_proposal(project, valid_proposal(project))
    with pytest.raises(ConfigurationError, match="commit it first"):
        coding.rebuild_page(load_spec(project.root), project.coding, "final")


def test_the_rebuild_demands_the_version_that_started_the_directory(
    project, monkeypatch
):
    spec = load_spec(project.root)
    assert coding.rebuild_page(spec, project.coding, "own")
    monkeypatch.setattr(_engine, "__version__", "9.9.9")
    with pytest.raises(ConfigurationError) as rebuilt:
        coding.rebuild_page(spec, project.coding, "own")
    with pytest.raises(ConfigurationError) as paged:
        coding.page(project.root, project.coding)
    assert str(rebuilt.value) == str(
        paged.value
    ) and f"use babregen {__version__}" in str(rebuilt.value)


def test_the_next_stage_of_a_coding_follows_the_answers_that_exist(project, tmp_path):
    assert coding.next_stage(project.root, project.coding) == "own"
    take_own_in(project, tmp_path)
    project.commit("answers-own.toml")
    assert coding.next_stage(project.root, project.coding) == "final"
    write_proposal(project, valid_proposal(project))
    proposal = project.coding / "proposals" / "fibonacci-score-binet.toml"
    problems, taken = take_in_final(project, tmp_path, proposal)
    assert problems == [] and taken is not None
    assert coding.next_stage(project.root, project.coding) == ""
    with pytest.raises(ConfigurationError, match="no coding.toml"):
        coding.next_stage(project.root, project.root / "regen" / "runs" / "nowhere")
