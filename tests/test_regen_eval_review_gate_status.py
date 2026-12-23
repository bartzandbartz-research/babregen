# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of `babregen.review.gate.status`.

They run on temporary git repositories. Every datum is a fixture.
"""

from __future__ import annotations

import pytest
from gate_project import REPORT, Flow
from review_data import refuse_reads

from babregen import __version__
from babregen._tools import ConfigurationError
from babregen.review import _engine, _sealed, gate, vocab
from babregen.review._engine import ReviewStatus

pytestmark = pytest.mark.regen


@pytest.fixture
def flow(tmp_path):
    return Flow(tmp_path)


def status_of(flow: Flow) -> ReviewStatus:
    return gate.status(flow.spec, flow.dir)


def test_every_state_of_a_gate_directory_gives_its_stage_and_next_step(flow):
    with pytest.raises(gate.Failed):
        gate.prepare(flow.spec, flow.dir, [flow.root / REPORT], ["false"])
    seen = [status_of(flow)]
    assert seen[0] == ReviewStatus("started", "prepare", None, __version__, 3)
    flow.prepare(drawn=["M002"])
    seen.append(status_of(flow))
    assert seen[1] == ReviewStatus("sealed", "intake", None, __version__, 3)
    (flow.dir / "gate.html").unlink()
    now = status_of(flow)
    assert (now.stage, now.next_step) == ("sealed", "prepare")
    assert (
        now.blocked == "gate.html is missing: `babregen gate prepare` writes it again"
    )
    flow.prepare()
    gate.intake(flow.spec, flow.dir, flow.export())
    seen.append(status_of(flow))
    assert (seen[2].stage, seen[2].next_step, seen[2].committed) == (
        "rated",
        "commit",
        False,
    )
    assert (
        seen[2].blocked
        == "The rating, verdicts.toml and sealed/ wait for their commit."
    )
    flow.commit_all()
    seen.append(status_of(flow))
    assert seen[3] == ReviewStatus(
        "complete", "none", None, __version__, 3, committed=True
    )
    (flow.dir / "verdicts.toml").write_text("changed\n")
    assert status_of(flow).stage == "rated"
    assert {s.stage for s in seen} <= set(vocab.GATE_STATUS)
    assert {s.next_step for s in seen} <= set(vocab.GATE_STEPS)
    assert vocab.GATE_STATUS == (
        "started",
        "sealed",
        "rated",
        "complete",
        "other-version",
    )
    assert vocab.GATE_STEPS == ("prepare", "intake", "commit", "check", "none")


def test_the_status_reads_nothing_below_sealed_and_names_no_drawn_mutant(
    flow, monkeypatch
):
    flow.prepare(drawn=["M002", "M004"])
    for name in ("proposals", "planted", "draw"):
        flow.sealed(name).write_bytes(b"\xff\xfe not a toml file \x00")
    refuse_reads(monkeypatch, "sealed")
    now = status_of(flow)
    assert (now.stage, now.next_step, now.blocked) == ("sealed", "intake", None)
    assert not hasattr(now, "drawn") and "2" not in repr(now).replace(__version__, "")
    with pytest.raises(AssertionError, match="status must not read"):
        flow.sealed("draw").read_bytes()  # the guard trips on a read below sealed/


def test_a_changed_gate_file_blocks_the_intake_with_the_text_of_intake(flow):
    flow.prepare()
    manifest = flow.dir / "gate.toml"
    manifest.write_text(manifest.read_text() + "\n", encoding="utf-8")
    now = status_of(flow)
    assert (now.stage, now.next_step) == ("sealed", "check")
    with pytest.raises(ConfigurationError) as caught:
        gate.intake(flow.spec, flow.dir, flow.export())
    assert now.blocked == str(caught.value) == "gate.toml changed since the seal"


def test_a_directory_of_another_version_reports_the_reason_of_intake(flow, monkeypatch):
    flow.prepare()
    file = flow.export()
    monkeypatch.setattr(_engine, "__version__", "9.9.9")
    now = status_of(flow)
    assert (now.stage, now.next_step, now.version) == (
        "other-version",
        "check",
        __version__,
    )
    with pytest.raises(ConfigurationError) as caught:
        gate.intake(flow.spec, flow.dir, file)
    assert now.blocked == str(caught.value)


def test_a_directory_that_is_no_gate_is_refused(flow):
    flow.dir.mkdir(parents=True)
    with pytest.raises(ConfigurationError, match="gate.toml: the file is missing"):
        status_of(flow)
    with pytest.raises(ConfigurationError, match="below regen/runs"):
        gate.status(flow.spec, flow.root / "elsewhere")


def test_page_problem_names_a_missing_and_a_changed_page_and_writes_nothing(
    flow, monkeypatch
):
    with pytest.raises(gate.Failed):
        gate.prepare(flow.spec, flow.dir, [flow.root / REPORT], ["false"])
    with pytest.raises(ConfigurationError, match="seal.toml: the file is missing"):
        gate.page_problem(flow.spec, flow.dir)
    flow.prepare(drawn=["M002"], rater="Ada")
    page = flow.dir / "gate.html"
    assert 'value="Ada"' in page.read_text(encoding="utf-8")
    before = {p: p.read_bytes() for p in flow.dir.rglob("*") if p.is_file()}

    def no_proposer(*args, **kwargs):
        raise AssertionError("page_problem runs no proposer")

    monkeypatch.setattr(_sealed, "_propose", no_proposer)
    assert gate.page_problem(flow.spec, flow.dir) is None
    kept = page.read_text(encoding="utf-8")
    page.write_text(
        kept.replace("Survivor 1 of 3", "Survivor 1 of 4"), encoding="utf-8"
    )
    assert kept != page.read_text(encoding="utf-8")
    said = gate.page_problem(flow.spec, flow.dir)
    assert said == "gate.html: is not the page that the files give"
    page.unlink()
    assert gate.page_problem(flow.spec, flow.dir) == "gate.html: the file is missing"
    assert not page.exists()
    page.write_text(kept, encoding="utf-8")
    assert before == {p: p.read_bytes() for p in flow.dir.rglob("*") if p.is_file()}
    # the answer holds for a rated gate too, and a changed sealed file is refused
    gate.intake(flow.spec, flow.dir, flow.export())
    assert gate.page_problem(flow.spec, flow.dir) is None
    sealed = flow.sealed("planted")
    sealed.write_text(sealed.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    with pytest.raises(ConfigurationError, match="changed since the seal"):
        gate.page_problem(flow.spec, flow.dir)
    (flow.dir / "rating-blind.toml").write_text("format = 1\n", encoding="utf-8")
    with pytest.raises(ConfigurationError, match="earlier babregen"):
        gate.page_problem(flow.spec, flow.dir)
