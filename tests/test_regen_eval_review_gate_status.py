# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of `babregen.review.gate.status` and `rebuild_pages`.

They run on temporary git repositories (one with a bare remote for the push state). Every
datum is a fixture.
"""

from __future__ import annotations

import pytest
from conftest import git
from gate_project import Flow
from review_data import refuse_reads

from babregen import __version__
from babregen._tools import ConfigurationError
from babregen.review import _engine, gate, vocab

pytestmark = pytest.mark.regen


@pytest.fixture
def flow(tmp_path):
    return Flow(tmp_path)


def status_of(flow: Flow) -> gate.ReviewStatus:
    return gate.status(flow.spec, flow.dir)


def refused(flow: Flow) -> str:
    """The message that `page` raises in the state of the directory."""
    with pytest.raises(ConfigurationError) as caught:
        gate.page(flow.spec, flow.dir)
    return str(caught.value)


def where(flow: Flow) -> tuple[str, str]:
    now = status_of(flow)
    return now.stage, now.next_step


def test_every_stage_of_a_gate_directory_gives_its_stage_and_next_step(flow, tmp_path):
    remote = tmp_path / "remote.git"
    git(tmp_path, "init", "-q", "--bare", str(remote))
    git(flow.root, "remote", "add", "origin", str(remote))
    flow.start()
    first = status_of(flow)
    assert (first.stage, first.next_step) == ("started", "write-first")
    assert first.blocked == "The first agent has not written its proposal yet."
    assert (first.version, first.survivors, first.drawn) == (__version__, 3, None)
    assert (first.committed, first.pushed) == (None, None)
    flow.commit("gate.toml", "BRIEF-first.md", "BRIEF-second.md", ".gitignore")
    git(flow.root, "push", "-q", "-u", "origin", "HEAD")
    flow.write_first()
    assert (
        where(flow) == ("first-written", "assign") and status_of(flow).blocked is None
    )
    gate.assign(flow.spec, flow.dir)
    now = status_of(flow)
    assert (now.stage, now.next_step) == ("assigned", "write-second")
    assert now.blocked == "The second agent has not written its proposal yet."
    flow.write_second()
    assert where(flow) == ("second-written", "seal") and status_of(flow).blocked is None
    gate.seal(flow.spec, flow.dir)
    now = status_of(flow)
    assert (now.stage, now.next_step, now.committed) == ("sealed", "commit-seal", False)
    assert now.blocked == refused(flow) and "commit it first" in now.blocked
    flow.commit("seal.toml", message="seal")
    now = status_of(flow)
    assert (now.stage, now.next_step) == ("sealed", "push-seal")
    assert (now.committed, now.pushed) == (True, False)
    assert now.blocked == refused(flow) and "not on the upstream" in now.blocked
    git(flow.root, "push", "-q")
    now = status_of(flow)
    assert (now.stage, now.next_step, now.blocked) == ("ready", "page", None)
    assert (now.committed, now.pushed, now.drawn) == (True, True, None)
    flow.page("blind")
    assert where(flow) == ("page-built", "intake")
    gate.intake(flow.spec, flow.dir, flow.export("blind"))
    now = status_of(flow)
    assert (now.stage, now.next_step, now.committed) == (
        "stage-rated",
        "commit-rating",
        False,
    )
    assert now.blocked == refused(flow) and "rating-blind.toml" in now.blocked
    assert now.drawn == 1  # the second stage is the next one: the drawn count may show
    flow.commit("rating-blind.toml")
    assert where(flow) == ("ready", "page") and status_of(flow).blocked is None
    flow.page("second")
    assert where(flow) == ("page-built", "intake")
    gate.intake(flow.spec, flow.dir, flow.export("second"))
    assert where(flow) == ("stage-rated", "commit-rating")
    assert status_of(flow).blocked == refused(flow)
    flow.commit("rating-second.toml")
    flow.page("third")
    gate.intake(flow.spec, flow.dir, flow.export("third"))
    now = status_of(flow)
    assert (now.stage, now.next_step, now.committed) == (
        "last-rated",
        "commit-last",
        False,
    )
    assert now.blocked == (
        "The last rating, verdicts.toml and sealed/ wait for their commit."
    )
    flow.commit_all()
    now = status_of(flow)
    assert (now.stage, now.next_step, now.blocked) == ("complete", "none", None)
    assert (now.committed, now.survivors, now.drawn) == (True, 3, 1)
    assert {now.stage, "started"} <= set(vocab.GATE_STATUS)
    assert now.next_step in vocab.GATE_STEPS


def test_the_drawn_count_is_reported_only_from_the_second_stage_on(flow):
    flow.sealed_session()
    assert status_of(flow).drawn is None
    flow.page("blind")
    assert status_of(flow).drawn is None
    gate.intake(flow.spec, flow.dir, flow.export("blind"))
    assert status_of(flow).drawn == 1


def test_a_gate_without_an_upstream_has_no_push_state(flow):
    flow.sealed_session()
    now = status_of(flow)
    assert (now.stage, now.committed, now.pushed) == ("ready", True, None)
    assert now.blocked is None


def test_a_directory_of_another_version_reports_the_reason_of_page(flow, monkeypatch):
    flow.sealed_session()
    monkeypatch.setattr(_engine, "__version__", "9.9.9")
    now = status_of(flow)
    assert (now.stage, now.next_step) == ("other-version", "check")
    assert now.version == __version__ and f"use babregen {__version__}" in now.blocked
    assert now.blocked == refused(flow)


def test_the_status_reads_nothing_below_sealed_and_hashes_none_of_it(flow, monkeypatch):
    flow.start()
    flow.commit("gate.toml", "BRIEF-first.md", "BRIEF-second.md", ".gitignore")
    flow.write_first()
    gate.assign(flow.spec, flow.dir)
    flow.write_second()
    gate.seal(flow.spec, flow.dir)
    flow.commit("seal.toml", message="seal")
    for name in ("first", "second", "assignment", "key", "shown"):
        flow.sealed(name).write_bytes(b"\xff\xfe not a toml file \x00")
    refuse_reads(monkeypatch, "sealed")
    now = status_of(flow)
    assert (now.stage, now.next_step, now.blocked) == ("ready", "page", None)


def test_the_status_before_the_seal_only_tests_that_the_proposals_exist(
    flow, monkeypatch
):
    flow.start()
    refuse_reads(monkeypatch, "sealed")
    assert where(flow) == ("started", "write-first")
    monkeypatch.undo()
    flow.sealed("first").write_bytes(b"\xff\xfe malformed")
    refuse_reads(monkeypatch, "sealed")
    assert where(flow) == ("first-written", "assign")
    monkeypatch.undo()
    flow.sealed("assignment").write_bytes(b"{")
    refuse_reads(monkeypatch, "sealed")
    assert where(flow) == ("assigned", "write-second")
    monkeypatch.undo()
    flow.sealed("second").write_bytes(b"")
    refuse_reads(monkeypatch, "sealed")
    assert where(flow) == ("second-written", "seal")


def test_a_missing_sealed_file_blocks_the_blind_page_with_the_text_of_page(flow):
    flow.sealed_session()
    flow.sealed("key").unlink()
    now = status_of(flow)
    assert (
        now.blocked == refused(flow)
        and "missing or changed since the seal" in now.blocked
    )
    assert (now.stage, now.next_step) == ("sealed", "check")


def test_the_status_of_a_changed_gate_file_is_the_message_of_page(flow):
    flow.sealed_session()
    (flow.dir / "gate.toml").write_text(
        (flow.dir / "gate.toml").read_text(encoding="utf-8") + "\n", encoding="utf-8"
    )
    assert (
        status_of(flow).blocked == refused(flow) == "gate.toml changed since the seal"
    )


def test_a_directory_that_is_no_gate_is_refused(flow):
    with pytest.raises(ConfigurationError, match="gate.toml"):
        gate.status(flow.spec, flow.dir)


def test_the_rebuild_equals_the_page_file_that_page_wrote_for_every_stage(
    flow, tmp_path
):
    remote = tmp_path / "remote.git"
    git(tmp_path, "init", "-q", "--bare", str(remote))
    git(flow.root, "remote", "add", "origin", str(remote))
    flow.start()
    flow.commit("gate.toml", "BRIEF-first.md", "BRIEF-second.md", ".gitignore")
    git(flow.root, "push", "-q", "-u", "origin", "HEAD")
    flow.write_first()
    gate.assign(flow.spec, flow.dir)
    flow.write_second()
    gate.seal(flow.spec, flow.dir)
    flow.commit("seal.toml", message="seal")
    git(flow.root, "push", "-q")
    for stage in ("blind", "second", "third"):
        done = flow.page(stage)
        built = gate.rebuild_pages(flow.spec, flow.dir, stage)
        assert set(built) == {True, False}
        assert done.path.read_bytes() == built[bool(done.pushed)]
        assert all(isinstance(value, bytes) for value in built.values())
        assert done.size == len(built[bool(done.pushed)])
        if stage != "blind":
            assert built[True] == built[False]
        gate.intake(flow.spec, flow.dir, flow.export(stage))
        if stage != "third":
            flow.commit(f"rating-{stage}.toml")
    blind = gate.rebuild_pages(flow.spec, flow.dir, "blind")
    assert blind[True] != blind[False]  # the blind page records pushed
    (flow.dir / "gate-second.html").write_bytes(
        (flow.dir / "gate-second.html").read_bytes() + b" "
    )
    assert (flow.dir / "gate-second.html").read_bytes() not in set(
        gate.rebuild_pages(flow.spec, flow.dir, "second").values()
    )


def test_the_rebuild_writes_nothing_and_refuses_an_unknown_stage(flow):
    flow.sealed_session()
    before = sorted(p.name for p in flow.dir.iterdir())
    assert gate.rebuild_pages(flow.spec, flow.dir, "blind")
    assert sorted(p.name for p in flow.dir.iterdir()) == before
    with pytest.raises(ConfigurationError, match="no stage fourth"):
        gate.rebuild_pages(flow.spec, flow.dir, "fourth")


def test_the_guard_of_the_reads_trips_on_a_read_below_sealed(flow, monkeypatch):
    flow.start()
    flow.write_first()
    refuse_reads(monkeypatch, "sealed")
    with pytest.raises(AssertionError, match="status must not read"):
        flow.sealed("first").read_text(encoding="utf-8")
    with pytest.raises(AssertionError, match="status must not read"):
        flow.sealed("first").read_bytes()


# -- the rebuild demands what `page` demands, with the same texts


def rebuild_refused(flow: Flow, stage: str) -> str:
    with pytest.raises(ConfigurationError) as caught:
        gate.rebuild_pages(flow.spec, flow.dir, stage)
    return str(caught.value)


def test_the_rebuild_demands_the_version_that_started_the_directory(flow, monkeypatch):
    flow.sealed_session()
    monkeypatch.setattr(_engine, "__version__", "9.9.9")
    text = rebuild_refused(flow, "blind")
    assert text == refused(flow) and f"use babregen {__version__}" in text


def test_the_rebuild_of_a_directory_that_is_not_sealed_is_refused_as_page_does(flow):
    flow.start()
    assert rebuild_refused(flow, "blind") == refused(flow)
    assert "not sealed" in rebuild_refused(flow, "blind")


def test_the_rebuild_demands_the_seal_committed(flow):
    flow.start()
    flow.commit("gate.toml", "BRIEF-first.md", "BRIEF-second.md", ".gitignore")
    flow.write_first()
    gate.assign(flow.spec, flow.dir)
    flow.write_second()
    gate.seal(flow.spec, flow.dir)  # sealed, not committed
    text = rebuild_refused(flow, "blind")
    assert text == refused(flow) and "commit it first" in text and "seal.toml" in text


def test_the_rebuild_demands_the_seal_on_the_upstream_where_there_is_one(
    flow, tmp_path
):
    remote = tmp_path / "remote.git"
    git(tmp_path, "init", "-q", "--bare", str(remote))
    git(flow.root, "remote", "add", "origin", str(remote))
    flow.start()
    flow.commit("gate.toml", "BRIEF-first.md", "BRIEF-second.md", ".gitignore")
    git(flow.root, "push", "-q", "-u", "origin", "HEAD")
    flow.write_first()
    gate.assign(flow.spec, flow.dir)
    flow.write_second()
    gate.seal(flow.spec, flow.dir)
    flow.commit("seal.toml", message="seal")  # committed, not pushed
    text = rebuild_refused(flow, "blind")
    assert text == refused(flow) and "is not on the upstream: push it first" in text
    git(flow.root, "push", "-q")
    assert set(gate.rebuild_pages(flow.spec, flow.dir, "blind")) == {True, False}


def test_the_rebuild_demands_the_rating_before_committed(flow):
    flow.sealed_session()
    flow.page("blind")
    gate.intake(flow.spec, flow.dir, flow.export("blind"))  # rated, not committed
    text = rebuild_refused(flow, "second")
    assert text == refused(flow) and "rating-blind.toml: commit it first" in text
    flow.commit("rating-blind.toml")
    assert gate.rebuild_pages(flow.spec, flow.dir, "second")


def test_the_rebuild_demands_the_files_as_the_seal_holds_them(flow):
    flow.sealed_session()
    flow.sealed("key").write_text(flow.sealed("key").read_text() + "\n")
    text = rebuild_refused(flow, "blind")
    assert text == refused(flow) and "missing or changed since the seal" in text
    flow2 = Flow(flow.tmp / "again")
    flow2.sealed_session()
    (flow2.dir / "gate.toml").write_text((flow2.dir / "gate.toml").read_text() + "\n")
    assert rebuild_refused(flow2, "blind") == "gate.toml changed since the seal"


def test_the_rebuild_of_a_complete_directory_and_the_check_of_it_still_pass(
    flow, tmp_path
):
    """A complete archive is served and checked as before: no demand of the rebuild is new for it."""
    flow.start()
    flow.commit("gate.toml", "BRIEF-first.md", "BRIEF-second.md", ".gitignore")
    flow.write_first()
    gate.assign(flow.spec, flow.dir)
    flow.write_second()
    gate.seal(flow.spec, flow.dir)
    flow.commit("seal.toml", message="seal")
    for stage in ("blind", "second", "third"):
        flow.page(stage)
        gate.intake(flow.spec, flow.dir, flow.export(stage))
        if stage != "third":
            flow.commit(f"rating-{stage}.toml")
    flow.commit_all()
    for stage in ("blind", "second", "third"):
        assert gate.rebuild_pages(flow.spec, flow.dir, stage)
    report = gate.check(flow.spec, flow.dir)
    assert not report.problems


def test_the_next_stage_follows_the_seal_and_the_ratings_that_exist(flow, tmp_path):
    flow.start()
    assert gate.next_stage(flow.spec, flow.dir) == ""  # not sealed
    one = Flow(tmp_path / "one", survivors=1)
    one.sealed_session()
    assert gate.next_stage(one.spec, one.dir) == "blind"
    one.page("blind")
    gate.intake(one.spec, one.dir, one.export("blind"))
    one.commit("rating-blind.toml")
    assert gate.next_stage(one.spec, one.dir) == "second"
    one.page("second")
    gate.intake(
        one.spec, one.dir, one.export("second")
    )  # one survivor: no mutant is drawn, no third stage
    assert (one.dir / "verdicts.toml").is_file() and gate.next_stage(
        one.spec, one.dir
    ) == ""
    many = Flow(tmp_path / "many", survivors=3)
    many.sealed_session()
    assert [gate.next_stage(many.spec, many.dir)] == ["blind"]
    many.stage("blind")
    many.stage("second")
    assert gate.next_stage(many.spec, many.dir) == "third"
