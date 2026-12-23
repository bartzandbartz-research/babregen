# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of ``gate check``: what it verifies and what it names when it fails.

One test per kind of tampering. The gates are built by the commands in temporary git
repositories; a forged seal is written by hand through the file formats. Every datum is a
fixture (rater ``fixture-rater``).
"""

from __future__ import annotations

import pytest
from conftest import git
from gate_project import DIR, REPORT, Flow, sha
from review_data import refuse_reads

from babregen import __version__
from babregen._tools import ConfigurationError
from babregen.review import _engine, dump, gate, load

pytestmark = pytest.mark.regen

OTHER = {"gap": "output", "output": "equivalent", "equivalent": "gap"}


def problems(flow: Flow) -> list[str]:
    return gate.check(flow.spec, flow.dir).problems


def says(flow: Flow, *needles: str) -> None:
    found = problems(flow)
    assert any(all(n in p for n in needles) for p in found), found


def rewrite(path, kind: str, change) -> None:
    """Change the data of a file of the gate and write it again."""
    data = load(path, kind)
    change(data)
    path.write_text(dump(kind, data), encoding="utf-8")


def reseal(flow: Flow) -> None:
    """Forge the seal: give it the hashes of the sealed files as they are now."""
    rewrite(
        flow.dir / "seal.toml",
        "gate-seal",
        lambda seal: seal.update(
            {
                f"{n}_sha256": sha(flow.sealed(n))
                for n in ("proposals", "planted", "draw")
            }
        ),
    )


@pytest.fixture
def done(tmp_path):
    """A gate that is taken in: the item I2 (M003, M004) is drawn and its planted proposal
    was followed but for M004, an exception; I1 is rated ``unknown``. Nothing of it is
    committed."""
    flow = Flow(tmp_path)
    flow.prepare(drawn=["I2"])
    planted = load(flow.sealed("draw"), "gate-draw")["drawn"][0]["verdict"]
    answers = flow.export({"I2": planted, "I1": "unknown"}, apart={"M004": "unknown"})
    gate.intake(flow.spec, flow.dir, answers)
    assert problems(flow) == []
    return flow


# --- a gate in order ---------------------------------------------------------------------


def test_check_follows_the_gate_and_reads_nothing_below_sealed_before_the_intake(
    tmp_path, monkeypatch
):
    flow = Flow(tmp_path)
    with pytest.raises(gate.Failed):
        gate.prepare(flow.spec, flow.dir, [flow.root / REPORT], ["false"])
    assert gate.check(flow.spec, flow.dir) == gate.Checked([], [], "started")
    flow.prepare(drawn=["I1"])
    for name in ("proposals", "planted", "draw"):
        flow.sealed(name).write_bytes(b"\xff\xfe not a toml file \x00")
    refuse_reads(monkeypatch, "sealed")
    found = gate.check(flow.spec, flow.dir)
    assert found == gate.Checked([], ["seal.toml: not yet committed"], "sealed")


def test_a_complete_gate_is_checked_with_and_without_its_page_file(done):
    done.commit_all()
    assert gate.check(done.spec, done.dir) == gate.Checked([], [], "complete")
    (done.dir / "gate.html").unlink()
    assert problems(done) == []


def test_the_newest_files_may_wait_for_their_commit_as_a_note_and_never_as_a_problem(
    done,
):
    found = gate.check(done.spec, done.dir)
    assert found.problems == [] and found.reached == "complete"
    assert found.notes == [
        f"{name}: not yet committed"
        for name in ("seal.toml", "rating.toml", "verdicts.toml")
    ]


def test_a_directory_without_a_gate_file_is_a_usage_error(tmp_path):
    flow = Flow(tmp_path)
    flow.dir.mkdir(parents=True)
    with pytest.raises(ConfigurationError, match="gate.toml: the file is missing"):
        gate.check(flow.spec, flow.dir)


# --- the files that the seal names --------------------------------------------------------


def test_a_changed_mutation_file_or_gate_file_is_named(done):
    report = done.root / REPORT
    report.write_text(report.read_text() + "\n", encoding="utf-8")
    says(done, REPORT, "changed since the gate began")
    report.unlink()
    says(done, REPORT, "the mutation file is missing")
    manifest = done.dir / "gate.toml"
    manifest.write_text(manifest.read_text() + "\n", encoding="utf-8")
    says(done, "seal.toml: gate_sha256 is not the hash of gate.toml")
    rewrite(done.dir / "seal.toml", "gate-seal", lambda seal: seal.update(items=4))
    says(done, "seal.toml: items is 4, gate.toml holds 2")


def test_places_or_items_that_the_files_do_not_give_are_named(done):
    manifest = done.dir / "gate.toml"
    kept = manifest.read_text(encoding="utf-8")
    # a survivor moved to another place: not what the source gives
    rewrite(manifest, "gate", lambda data: data["survivor"][0].update(place="P2"))
    says(done, "gate.toml: the places and the survivors are not those")
    manifest.write_text(kept, encoding="utf-8")

    # an item split in two: not the group of one place and one honest verdict
    def split(data):
        data["item"][1]["survivors"] = ["M003"]
        data["item"].append({**data["item"][1], "id": "I3", "survivors": ["M004"]})

    rewrite(manifest, "gate", split)
    says(done, "gate.toml: the items are not the groups that the places and")
    manifest.write_text(kept, encoding="utf-8")
    rewrite(manifest, "gate", lambda data: data["item"][1].update(survivors=["M003"]))
    assert problems(done)[-1] == "gate.toml: the items do not hold each survivor once"
    # an item moved to another place, or to one that the gate does not have
    for place in ("P1", "P9"):
        manifest.write_text(kept, encoding="utf-8")
        data = load(manifest, "gate")
        data["item"][1]["place"] = place
        manifest.write_text(dump("gate", data), encoding="utf-8")
        assert problems(done)[-1] == (
            "gate.toml: the item I2 does not name the place of its survivors"
        )


@pytest.mark.parametrize("name", ["proposals", "planted", "draw"])
def test_a_changed_or_a_missing_sealed_file_is_named_after_the_intake(done, name):
    path = done.sealed(name)
    path.write_text(path.read_text() + "\n", encoding="utf-8")
    says(done, f"sealed/{name}.toml: changed since the seal")
    path.unlink()
    says(done, "sealed/: missing, but the rating is taken in")


def test_a_rating_or_verdicts_without_the_step_before_are_named(tmp_path):
    flow = Flow(tmp_path)
    flow.prepare()
    (flow.dir / "verdicts.toml").write_text("format = 1\n")
    says(flow, "verdicts.toml: exists but no rating is taken in")
    (flow.dir / "verdicts.toml").unlink()
    gate.intake(flow.spec, flow.dir, flow.export())
    (flow.dir / "verdicts.toml").unlink()
    says(flow, "verdicts.toml: missing, but the rating is taken in")
    (flow.dir / "seal.toml").unlink()
    says(flow, "rating.toml: exists but the gate is not sealed")


# --- the draw and the planted proposals --------------------------------------------------


def test_a_draw_that_its_seed_does_not_give_is_named(done):
    def one_more(draw):
        draw["drawn"].append(
            {"unit": draw["drawn"][0]["unit"], "id": "M002", "verdict": "output"}
        )

    rewrite(done.sealed("draw"), "gate-draw", one_more)
    rewrite(
        done.sealed("planted"),
        "gate-proposals",
        lambda data: data["proposal"].append(
            {**data["proposal"][0], "id": "M002", "verdict": "output"}
        ),
    )
    reseal(done)
    says(done, "sealed/draw.toml: the drawn items are not those that the seed gives")
    rewrite(done.sealed("draw"), "gate-draw", lambda draw: draw.update(probability=0.5))
    reseal(done)
    says(done, "sealed/draw.toml: probability is 0.5, the rule gives 0.1")


def test_a_planted_verdict_that_is_the_honest_one_is_named(done):
    rewrite(
        done.sealed("draw"),
        "gate-draw",
        lambda draw: draw["drawn"][0].update(verdict="gap"),
    )
    reseal(done)
    says(done, "M003: the planted verdict is the honest one")
    says(done, "sealed/planted.toml", "M003 does not argue for the verdict of the draw")


def test_planted_proposals_that_are_not_those_of_the_drawn_mutants_are_named(done):
    rewrite(
        done.sealed("planted"),
        "gate-proposals",
        lambda data: data["proposal"][0].update(id="M002"),
    )
    reseal(done)
    says(done, "planted.toml: no proposal for", "M003")
    says(done, "planted.toml", "M002 is not asked for")


def test_a_shown_proposal_that_the_sealed_files_do_not_give_is_named(done):
    """The honest proposal of a mutant that was not drawn is exchanged after the rating."""
    rewrite(
        done.sealed("proposals"),
        "gate-proposals",
        lambda data: data["proposal"][0].update(verdict="equivalent"),
    )
    reseal(done)
    says(done, "seal.toml: page_sha256 is not the hash of the page that the files give")
    says(done, "gate.html: is not the page that the files give")
    says(done, "rating.toml", "I1: proposal is not what the page showed")


# --- the page, the rating and the verdicts -----------------------------------------------


def test_a_page_file_that_is_not_the_rebuild_is_named(done):
    page = done.dir / "gate.html"
    page.write_text(page.read_text().replace("HONESTMARK-M002", "OTHER"))
    assert problems(done) == ["gate.html: is not the page that the files give"]


def test_a_rating_for_another_page_or_with_other_rows_is_named(done):
    path = done.dir / "rating.toml"
    kept = path.read_text(encoding="utf-8")
    rewrite(path, "gate-rating", lambda data: data.update(page_sha256="e" * 64))
    says(
        done, "rating.toml: page_sha256 is not the hash of the page that the seal names"
    )
    path.write_text(kept, encoding="utf-8")
    rewrite(path, "gate-rating", lambda data: data["rating"].pop())
    says(done, "rating.toml", "I2 is not rated")
    path.write_text(kept, encoding="utf-8")
    rewrite(
        path,
        "gate-rating",
        lambda data: data["rating"][0].update(shown_at="2026-01-01T00:00:00Z"),
    )
    says(done, "rating.toml", "I1: shown_at is before the seal")
    path.write_text(
        kept.replace("exported_at = ", 'exported_at = "2026-13-45T25:61:61Z" #')
    )
    says(done, "rating.toml", "not a date and time of the calendar")


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda v: v["verdict"][0].update(verdict="equivalent"), "each survivor"),
        (
            lambda v: v["verdict"][1].update(honest=v["verdict"][1]["proposal"]),
            "each survivor",
        ),
        (lambda v: v["verdict"][0].update(proposal="output"), "each survivor"),
        (lambda v: v["verdict"][2].update(reason="another reason"), "each survivor"),
        # the exception of M004 exchanged for the answer to its item
        (
            lambda v: v["verdict"][2].update(verdict=v["verdict"][2]["group"]),
            "each survivor",
        ),
        (lambda v: v["verdict"][2].update(item="I1"), "each survivor"),
        (lambda v: v["verdict"].pop(), "each survivor"),
        (lambda v: v.update(rater="someone-else"), "rater differs from the rating"),
    ],
)
def test_verdicts_that_are_not_the_ratings_with_their_proposals_are_named(
    done, change, message
):
    rewrite(done.dir / "verdicts.toml", "gate-verdicts", change)
    says(done, "verdicts.toml", message)


# --- the commits --------------------------------------------------------------------------


@pytest.mark.parametrize("name", ["seal.toml", "rating.toml", "verdicts.toml"])
def test_a_file_that_was_edited_or_committed_again_after_its_commit_is_named(
    done, name
):
    done.commit_all()
    path = done.dir / name
    kept = path.read_bytes()
    path.write_bytes(kept + b"\n")
    says(done, f"{name}: changed since its commit")
    git(done.root, "commit", "-q", "-am", "rewritten")
    path.write_bytes(kept)
    git(done.root, "commit", "-q", "-am", "and back")
    says(done, f"{name}: 3 commits changed it")
    assert gate.check(done.spec, done.dir).reached == "complete"


# --- another version ----------------------------------------------------------------------


def test_another_version_checks_all_but_the_page_and_names_the_version_for_it(
    done, monkeypatch
):
    page = done.dir / "gate.html"
    page.write_text(page.read_text().replace("HONESTMARK-M002", "OTHER"))
    rewrite(
        done.dir / "verdicts.toml",
        "gate-verdicts",
        lambda v: v["verdict"][0].update(verdict="equivalent"),
    )
    assert len(problems(done)) == 2
    monkeypatch.setattr(_engine, "__version__", "9.9.9")
    found = gate.check(done.spec, done.dir)
    assert len(found.problems) == 1 and "verdicts.toml" in found.problems[0]
    (note,) = [n for n in found.notes if "9.9.9" in n]
    assert f"check with babregen {__version__} for that" in note
    assert DIR in str(done.dir.relative_to(done.root))
