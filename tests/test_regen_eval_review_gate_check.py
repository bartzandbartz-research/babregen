# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of ``gate check``: what it verifies and what it names when it fails.

One test per kind of tampering. The sessions are built by the commands in temporary git
repositories; a forged seal is written by hand through the file formats. Every datum is a
fixture (rater ``fixture-rater``).
"""

from __future__ import annotations

import re
import secrets
from pathlib import Path

import pytest
from conftest import git
from gate_project import DIR, REPORT, Flow, sha

import babregen._git as _git  # noqa: PLR0402 - the check reads "from babregen import" as the root package
from babregen import __version__
from babregen.review import _engine, dump, formats, gate, load

pytestmark = pytest.mark.regen

OTHER = {"gap": "output", "output": "equivalent", "equivalent": "gap"}


def problems(flow: Flow) -> list[str]:
    return gate.check(flow.spec, flow.dir).problems


def says(flow: Flow, *needles: str) -> None:
    found = problems(flow)
    assert any(all(n in p for n in needles) for p in found), found


@pytest.fixture
def done(tmp_path):
    """A complete session in which the second and the third rating of the drawn mutant differ,
    committed together with ``sealed/`` and the verdicts."""
    flow = Flow(tmp_path)
    flow.sealed_session()
    flow.stage("blind", {"M002": "gap", "M003": "gap", "M004": "gap"})
    flow.stage("second", {"M002": "output", "M003": "output", "M004": "output"})
    (drawn,) = flow.drawn()
    flow.page("third")
    gate.intake(flow.spec, flow.dir, flow.export("third", {drawn: "equivalent"}))
    flow.commit_all()
    return flow


# --- a session in order, before and after the reveal -------------------------------------


def test_check_follows_the_session_stage_by_stage_and_never_reads_sealed_before_the_reveal(
    tmp_path, monkeypatch
):
    opened = []
    real = formats.load

    def spy(path, kind):
        opened.append(Path(path))
        return real(path, kind)

    monkeypatch.setattr(formats, "load", spy)
    flow = Flow(tmp_path)
    reached = []

    def now() -> None:
        opened.clear()
        done = gate.check(flow.spec, flow.dir)
        assert done.problems == [], done.problems
        sealed_read = [p for p in opened if "sealed" in p.parts]
        assert not sealed_read or done.reached == "complete"
        reached.append(done.reached)

    flow.start()
    flow.commit("gate.toml", "BRIEF-first.md", "BRIEF-second.md", ".gitignore")
    now()
    flow.write_first()
    gate.assign(flow.spec, flow.dir)
    flow.write_second()
    gate.seal(flow.spec, flow.dir)
    flow.commit("seal.toml")
    now()
    flow.stage("blind")
    now()
    flow.stage("second")
    now()
    flow.page("third")
    gate.intake(flow.spec, flow.dir, flow.export("third"))
    now()  # complete, sealed/ present on disk but not committed yet
    flow.commit_all()
    now()  # after the reveal, committed
    assert reached == [
        "started",
        "sealed",
        "blind rated",
        "second rated",
        "complete",
        "complete",
    ]
    assert gate.check(flow.spec, flow.dir).notes == []


def test_before_the_reveal_a_missing_sealed_is_a_note_after_it_a_failure(tmp_path):
    flow = Flow(tmp_path)
    flow.sealed_session()
    flow.stage("blind")
    for name in ("key", "shown", "first", "second", "assignment"):
        flow.sealed(name).unlink()
    result = gate.check(flow.spec, flow.dir)
    assert result.problems == []
    assert "sealed/ is not here: its hashes could not be verified" in result.notes


def test_a_complete_session_is_checked_without_the_page_files(done):
    for name in ("blind", "second", "third"):
        (done.dir / f"gate-{name}.html").unlink()
    assert gate.check(done.spec, done.dir).problems == []


# --- tampering with the public files and the sealed ones ----------------------------------


def test_a_changed_sealed_file_is_named(done):
    path = done.sealed("first")
    path.write_text(path.read_text() + "\n", encoding="utf-8")
    says(done, "sealed/first.toml", "changed since the seal")


def test_a_changed_gate_file_is_named(done):
    (done.dir / "gate.toml").write_text(
        (done.dir / "gate.toml").read_text() + "\n", encoding="utf-8"
    )
    says(done, "seal.toml: gate_sha256")


def test_a_changed_mutation_file_is_named(done):
    path = done.root / REPORT
    path.write_text(path.read_text() + "\n", encoding="utf-8")
    says(done, REPORT, "changed since the session began")


def test_a_missing_sealed_directory_after_the_reveal_is_named(done):
    for path in done.sealed("key").parent.iterdir():
        path.unlink()
    says(done, "sealed/: missing, but the session is complete")


def test_a_seal_that_is_committed_with_the_blind_rating_is_named(done):
    start = git(done.root, "log", "--format=%H", "--grep=^start$")
    git(done.root, "reset", "-q", "--soft", start)
    git(done.root, "commit", "-q", "-m", "all at once")
    says(done, "rating-blind.toml: committed together with seal.toml")


def test_a_blind_rating_committed_before_the_seal_is_named(done):
    log = git(done.root, "log", "--format=%H %s").splitlines()
    commit = {msg: sha_ for sha_, msg in (line.split(" ", 1) for line in log)}
    git(done.root, "checkout", "-q", "--detach", commit["start"])
    git(done.root, "checkout", commit["rating blind"], "--", f"{DIR}/rating-blind.toml")
    git(done.root, "commit", "-q", "-m", "blind first")
    git(done.root, "checkout", commit["seal"], "--", f"{DIR}/seal.toml")
    git(done.root, "commit", "-q", "-m", "seal later")
    git(done.root, "checkout", commit["complete"], "--", ".")
    git(done.root, "commit", "-q", "-m", "rest")
    says(
        done,
        "rating-blind.toml: its commit does not descend from the commit of seal.toml",
    )


def test_a_rating_without_a_committed_seal_is_named(done):
    git(done.root, "rm", "-q", "--cached", f"{DIR}/seal.toml")
    git(done.root, "commit", "-q", "-m", "forget the seal")
    says(done, "seal.toml: not committed (or changed since), but a rating exists")


def test_a_rating_that_was_changed_after_the_next_stage_began_breaks_the_chain(done):
    path = done.dir / "rating-blind.toml"
    path.write_text(
        path.read_text().replace("fixture reason", "a changed reason"), encoding="utf-8"
    )
    says(
        done,
        "rating-second.toml",
        "previous_sha256 is not the hash of the rating file before it",
    )


def test_a_second_rating_for_another_seal_is_named(done):
    path = done.dir / "rating-second.toml"
    path.write_text(
        re.sub(
            r'seal_sha256 = "[0-9a-f]+"',
            'seal_sha256 = "' + "d" * 64 + '"',
            path.read_text(),
        ),
        encoding="utf-8",
    )
    says(done, "rating-second.toml", "seal_sha256 is not the hash of seal.toml")


@pytest.mark.parametrize("stage", ["blind", "second", "third"])
def test_a_rating_for_another_page_is_named(done, stage):
    path = done.dir / f"rating-{stage}.toml"
    path.write_text(
        re.sub(
            r'page_sha256 = "[0-9a-f]+"',
            'page_sha256 = "' + "e" * 64 + '"',
            path.read_text(),
        ),
        encoding="utf-8",
    )
    says(
        done,
        f"rating-{stage}.toml",
        "page_sha256 is not the hash of the page that the files give",
    )


def test_a_page_file_that_is_not_the_rebuild_is_named(done):
    path = done.dir / "gate-second.html"
    path.write_text(
        path.read_text().replace("Save rating", "Save it"), encoding="utf-8"
    )
    says(done, "gate-second.html", "is not the page that the files give")


def test_a_proposal_that_the_rater_did_not_see_is_named(done):
    path = done.dir / "rating-second.toml"
    text = path.read_text(encoding="utf-8")
    verdict = re.search(r'proposal_shown = "(\w+)"', text)[1]
    path.write_text(
        text.replace(
            f'proposal_shown = "{verdict}"', f'proposal_shown = "{OTHER[verdict]}"', 1
        ),
        encoding="utf-8",
    )
    says(done, "rating-second.toml", "proposal_shown is not what the page showed")


def test_a_rating_that_skips_a_stage_is_named(tmp_path):
    flow = Flow(tmp_path)
    flow.sealed_session()
    flow.stage("blind")
    (flow.dir / "rating-blind.toml").rename(flow.dir / "rating-second.toml")
    says(flow, "rating-second.toml", "a stage before it is not taken in")


def test_ratings_before_a_seal_are_named(tmp_path):
    flow = Flow(tmp_path)
    flow.start()
    (flow.dir / "rating-blind.toml").write_text("x", encoding="utf-8")
    says(flow, "rating-blind.toml", "the session is not sealed")


def test_times_that_are_out_of_order_are_named(tmp_path):
    flow = Flow(tmp_path)
    flow.sealed_session()
    flow.stage("blind")
    path = flow.dir / "rating-blind.toml"
    text = path.read_text(encoding="utf-8")
    stamp = re.search(r'shown_at = "([^"]+)"', text)[1]
    path.write_text(
        text.replace(f'shown_at = "{stamp}"', 'shown_at = "2999-01-01T00:00:00Z"', 1),
        encoding="utf-8",
    )
    says(flow, "not in order")
    path.write_text(
        text.replace(f'shown_at = "{stamp}"', 'shown_at = "2001-01-01T00:00:00Z"'),
        encoding="utf-8",
    )
    says(flow, "shown_at is before the step that the page needed")


def test_a_second_stage_shown_before_the_blind_rating_was_taken_in_is_named(tmp_path):
    flow = Flow(tmp_path)
    flow.sealed_session()
    flow.stage("blind")
    flow.stage("second")
    path = flow.dir / "rating-second.toml"
    text = path.read_text(encoding="utf-8")
    path.write_text(
        re.sub(r'shown_at = "[^"]+"', 'shown_at = "2001-01-01T00:00:00Z"', text),
        encoding="utf-8",
    )
    says(flow, "rating-second.toml", "shown_at is before the step that the page needed")


# --- tampering with the plant -------------------------------------------------------------


def forge(
    flow: Flow,
    *,
    drawn: list[str],
    assigned: dict[str, str] | None = None,
    shown_from: dict[str, str] | None = None,
    sealed_drawn: int | None = None,
) -> None:
    """A seal that a dishonest operator wrote by hand: consistent hashes, a broken rule."""
    flow.start()
    flow.commit(
        "gate.toml", "BRIEF-first.md", "BRIEF-second.md", ".gitignore", message="start"
    )
    flow.write_first("gap")
    gate.assign(flow.spec, flow.dir)
    if assigned:
        rows = [{"unit": u, "id": i, "verdict": assigned[i]} for u, i in flow.names()]
        flow.sealed("assignment").write_text(
            dump(
                "gate-assignment", {"salt": secrets.token_hex(32), "assignment": rows}
            ),
            encoding="utf-8",
        )
    flow.write_second()
    first = {
        r["id"]: r for r in load(flow.sealed("first"), "gate-proposals")["proposal"]
    }
    second = {
        r["id"]: r for r in load(flow.sealed("second"), "gate-proposals")["proposal"]
    }
    for name in ("first", "second"):
        data = load(flow.sealed(name), "gate-proposals")
        flow.sealed(name).write_text(
            dump("gate-proposals", {**data, "salt": secrets.token_hex(32)}),
            encoding="utf-8",
        )
    source = {"first": first, "second": second}
    shown = []
    for _, ident in flow.names():
        row = source[
            (shown_from or {}).get(ident, "second" if ident in drawn else "first")
        ][ident]
        shown.append({k: row[k] for k in ("unit", "id", "verdict", "reason")})
    key_rows = [
        {
            "unit": second[i]["unit"],
            "id": i,
            "shown_verdict": second[i]["verdict"],
            "shown_reason": second[i]["reason"],
            "honest_verdict": first[i]["verdict"],
            "honest_reason": first[i]["reason"],
        }
        for i in drawn
    ]
    count = len(drawn) if sealed_drawn is None else sealed_drawn
    flow.sealed("shown").write_text(
        dump("gate-shown", {"salt": secrets.token_hex(32), "proposal": shown}),
        encoding="utf-8",
    )
    flow.sealed("key").write_text(
        dump(
            "gate-key",
            {
                "salt": secrets.token_hex(32),
                "survivors": 3,
                "drawn_mutant": key_rows,
            },
        ),
        encoding="utf-8",
    )
    hashes = {
        f"{n}_sha256": sha(flow.sealed(n))
        for n in ("key", "shown", "first", "second", "assignment")
    }
    (flow.dir / "seal.toml").write_text(
        dump(
            "gate-seal",
            {
                "sealed_at": "2026-01-01T00:00:00Z",
                "gate_sha256": sha(flow.dir / "gate.toml"),
                "survivors": 3,
                "drawn": count,
                **hashes,
            },
        ),
        encoding="utf-8",
    )
    flow.commit("seal.toml", message="seal")


def finish(flow: Flow) -> None:
    for stage in ("blind", "second", "third"):
        if (flow.dir / "verdicts.toml").exists():
            break
        flow.stage(stage)
    flow.commit_all()


def test_an_assignment_that_equals_the_first_proposal_is_named(tmp_path):
    flow = Flow(tmp_path)
    forge(
        flow,
        drawn=["M003"],
        assigned={"M002": "gap", "M003": "output", "M004": "output"},
    )
    finish(flow)
    says(flow, "sealed/assignment.toml", "M002", "equals the first proposal")


def test_a_shown_proposal_that_is_not_the_second_for_a_drawn_mutant_is_named(tmp_path):
    flow = Flow(tmp_path)
    forge(flow, drawn=["M003"], shown_from={"M003": "first"})
    finish(flow)
    says(flow, "sealed/shown.toml", "M003", "must be the second proposal")


def test_a_shown_proposal_that_is_not_the_first_for_an_undrawn_mutant_is_named(
    tmp_path,
):
    flow = Flow(tmp_path)
    forge(flow, drawn=["M003"], shown_from={"M002": "second"})
    finish(flow)
    says(flow, "sealed/shown.toml", "M002", "must be the first proposal")


def test_a_drawn_count_that_the_rule_does_not_give_is_named(tmp_path):
    flow = Flow(tmp_path)
    forge(flow, drawn=["M002", "M003"])
    finish(flow)
    says(flow, "seal.toml: drawn is 2, the rule gives 1")
    says(flow, "sealed/key.toml", "drawn_mutant holds 2 mutants, the rule gives 1")


def test_a_key_that_holds_other_rows_than_the_seal_says_is_named(done):
    data = load(done.sealed("key"), "gate-key")
    data["drawn_mutant"] = [*data["drawn_mutant"], *data["drawn_mutant"]]
    done.sealed("key").write_text(dump("gate-key", data), encoding="utf-8")
    says(done, "sealed/key.toml", "drawn_mutant holds 2 mutants, seal.toml says 1")
    says(done, "sealed/key.toml", "drawn_mutant names a mutant twice")


def test_a_second_proposal_that_does_not_argue_for_the_assignment_is_named(tmp_path):
    flow = Flow(tmp_path)
    forge(flow, drawn=["M003"])
    finish(flow)
    # the hashes were published; a second.toml that was changed later shows as changed
    path = flow.sealed("second")
    text = path.read_text(encoding="utf-8")
    verdict = re.search(r'verdict = "(\w+)"', text)[1]
    path.write_text(text.replace(verdict, OTHER[verdict], 1), encoding="utf-8")
    says(flow, "sealed/second.toml", "changed since the seal")


def test_a_time_that_is_no_date_of_the_calendar_in_an_archived_rating_is_a_problem(
    done,
):
    path = done.dir / "rating-blind.toml"
    path.write_text(
        re.sub(
            r'exported_at = "[^"]+"',
            'exported_at = "2026-13-45T25:61:61Z"',
            path.read_text(),
        ),
        encoding="utf-8",
    )
    says(done, "rating-blind.toml", "exported_at", "not a date and time")
    path.write_text(
        path.read_text().replace("2026-13-45T25:61:61Z", "2026-02-31T00:00:00Z")
    )
    says(done, "rating-blind.toml", "exported_at", "not a date and time")


# --- committed and unchanged ------------------------------------------------------------


def test_a_rating_or_the_verdicts_edited_after_their_commit_are_named(done):
    for name in ("rating-blind.toml", "rating-third.toml", "verdicts.toml"):
        path = done.dir / name
        before = path.read_text(encoding="utf-8")
        path.write_text(before.replace("fixture reason", "edited reason"))
        says(done, name, "changed since its commit")
        path.write_text(before)
        assert problems(done) == []


def test_the_newest_files_may_wait_for_their_commit_as_a_note_and_never_as_a_problem(
    tmp_path,
):
    flow = Flow(tmp_path)
    flow.start()
    flow.commit("gate.toml", "BRIEF-first.md", "BRIEF-second.md", ".gitignore")
    flow.write_first()
    gate.assign(flow.spec, flow.dir)
    flow.write_second()
    gate.seal(flow.spec, flow.dir)
    result = gate.check(flow.spec, flow.dir)  # sealed, not yet committed
    assert result.problems == [] and result.notes == ["seal.toml: not yet committed"]
    flow.commit("seal.toml")
    assert gate.check(flow.spec, flow.dir).notes == []
    flow.page("blind")
    gate.intake(flow.spec, flow.dir, flow.export("blind"))
    result = gate.check(flow.spec, flow.dir)
    assert result.problems == []
    assert result.notes == ["rating-blind.toml: not yet committed"]
    flow.commit("rating-blind.toml")
    flow.stage("second")
    flow.page("third")
    gate.intake(flow.spec, flow.dir, flow.export("third"))
    result = gate.check(flow.spec, flow.dir)  # complete, not yet committed
    assert result.problems == [] and result.reached == "complete"
    assert result.notes == [
        "rating-third.toml: not yet committed",
        "verdicts.toml: not yet committed",
    ]
    flow.commit_all()
    assert gate.check(flow.spec, flow.dir) == gate.Checked([], [], "complete")


def test_a_rating_that_was_never_committed_but_is_followed_by_another_is_named(done):
    git(done.root, "rm", "-q", "--cached", f"{DIR}/rating-blind.toml")
    git(done.root, "commit", "-q", "-m", "forget the blind rating")
    says(done, "rating-blind.toml", "not committed, but rating-second.toml exists")


def test_a_file_that_no_commit_is_found_to_have_added_is_named(done, monkeypatch):
    real = _git.added_in
    monkeypatch.setattr(
        _git,
        "added_in",
        lambda root, path: "" if "rating-second" in path else real(root, path),
    )
    says(done, "rating-second.toml", "no commit that added it was found")


# --- another version of babregen ---------------------------------------------------------


def reworded(monkeypatch) -> None:
    """The wording of every page changed after the session: another hash, another file."""
    monkeypatch.setattr(gate, "page_sha256", lambda spec: "0" * 64)
    monkeypatch.setattr(gate, "build_page", lambda spec, root=None: "<p>reworded</p>")


def test_the_same_version_names_a_page_that_is_not_the_rebuild(done, monkeypatch):
    reworded(monkeypatch)
    says(done, "rating-blind.toml", "page_sha256 is not the hash of the page")
    says(done, "gate-blind.html", "is not the page that the files give")


def test_another_version_checks_all_but_the_pages_and_names_the_version_for_those(
    done, monkeypatch
):
    reworded(monkeypatch)
    monkeypatch.setattr(_engine, "__version__", "9.9.9")
    result = gate.check(done.spec, done.dir)
    assert result.problems == [] and result.reached == "complete"
    (note,) = result.notes
    assert f"started with babregen {__version__}" in note
    assert "this is babregen 9.9.9" in note
    assert f"check with babregen {__version__} for that" in note


def test_another_version_still_checks_hashes_chain_rules_and_commits(done, monkeypatch):
    monkeypatch.setattr(_engine, "__version__", "9.9.9")
    text = done.sealed("first").read_text(encoding="utf-8")
    done.sealed("first").write_text(text + "# x\n", encoding="utf-8")
    says(done, "sealed/first.toml", "changed since the seal")
    path = done.dir / "rating-second.toml"
    path.write_text(
        path.read_text(encoding="utf-8").replace(
            sha(done.dir / "rating-blind.toml"), "0" * 64
        )
    )
    says(done, "rating-second.toml", "previous_sha256")
    rewrite_verdicts(done, lambda row: row.update(drawn=not row["drawn"]))
    says(done, "verdicts.toml", "must come from the")


def test_another_version_has_nothing_to_note_before_a_rating_exists(
    tmp_path, monkeypatch
):
    flow = Flow(tmp_path)
    flow.sealed_session()
    monkeypatch.setattr(_engine, "__version__", "9.9.9")
    assert gate.check(flow.spec, flow.dir) == gate.Checked([], [], "sealed")


# --- tampering with the verdicts -----------------------------------------------------------


def verdict_rows(flow: Flow) -> dict:
    return {
        v["id"]: v for v in load(flow.dir / "verdicts.toml", "gate-verdicts")["verdict"]
    }


def rewrite_verdicts(flow: Flow, change) -> None:
    data = load(flow.dir / "verdicts.toml", "gate-verdicts")
    for row in data["verdict"]:
        change(row)
    (flow.dir / "verdicts.toml").write_text(
        dump("gate-verdicts", data), encoding="utf-8"
    )


def test_a_verdict_of_a_drawn_mutant_that_comes_from_the_second_rating_is_named(done):
    (drawn,) = done.drawn()
    rows = {
        r["id"]: r
        for r in load(done.dir / "rating-second.toml", "gate-rating")["rating"]
    }

    def change(row):
        if row["id"] == drawn:
            row.update(
                verdict=rows[drawn]["verdict"],
                reason=rows[drawn]["reason"],
                drawn=False,
            )

    rewrite_verdicts(done, change)
    says(done, "verdicts.toml", drawn, "must come from the third rating")


def test_a_verdict_of_an_undrawn_mutant_that_comes_from_the_third_stage_is_named(done):
    (drawn,) = done.drawn()
    other = next(i for i in ("M002", "M003", "M004") if i != drawn)

    def change(row):
        if row["id"] == other:
            row["drawn"] = True

    rewrite_verdicts(done, change)
    says(done, "verdicts.toml", other, "must come from the second rating")


def test_a_verdict_that_is_a_proposal_and_not_a_rating_is_named(done):
    shown = {p["id"]: p for p in load(done.sealed("shown"), "gate-shown")["proposal"]}

    def change(row):
        row["verdict"], row["reason"] = (
            shown[row["id"]]["verdict"],
            shown[row["id"]]["reason"],
        )

    rewrite_verdicts(done, change)
    says(done, "verdicts.toml", "is not the")


def test_a_verdict_file_that_misses_a_survivor_or_has_another_rater_is_named(done):
    data = load(done.dir / "verdicts.toml", "gate-verdicts")
    data["verdict"] = data["verdict"][:2]
    data["rater"] = "fixture-rater-2"
    (done.dir / "verdicts.toml").write_text(
        dump("gate-verdicts", data), encoding="utf-8"
    )
    says(done, "verdicts.toml: it does not hold exactly one verdict for every survivor")
    says(done, "verdicts.toml: rater differs from the ratings")


def test_verdicts_that_exist_before_every_stage_is_taken_in_are_named(tmp_path):
    flow = Flow(tmp_path)
    flow.sealed_session()
    flow.stage("blind")
    (flow.dir / "verdicts.toml").write_text(
        dump(
            "gate-verdicts",
            {
                "rater": "fixture-rater",
                "written_at": "2026-01-01T00:00:00Z",
                "verdict": [
                    {
                        "unit": "u",
                        "id": "M002",
                        "verdict": "gap",
                        "reason": "r",
                        "drawn": False,
                    }
                ],
            },
        ),
        encoding="utf-8",
    )
    says(flow, "verdicts.toml: exists but not every stage is taken in")


def test_missing_verdicts_after_the_last_stage_are_named(done):
    (done.dir / "verdicts.toml").unlink()
    says(done, "verdicts.toml: missing, but every stage is taken in")


def test_a_directory_without_a_gate_file_is_a_usage_error(tmp_path):
    from babregen._tools import ConfigurationError

    flow = Flow(tmp_path)
    flow.dir.mkdir(parents=True)
    with pytest.raises(ConfigurationError, match="missing"):
        gate.check(flow.spec, flow.dir)


def test_a_rating_that_a_second_commit_changed_is_named_whatever_it_holds_now(done):
    """A rating is committed once. One that was changed and committed again equals its
    committed version, so "changed since its commit" does not see it."""
    path = done.dir / "rating-blind.toml"
    before = path.read_text(encoding="utf-8")
    rel = path.relative_to(done.root).as_posix()
    path.write_text(before.replace("fixture reason", "edited reason"), encoding="utf-8")
    git(done.root, "commit", "-q", "-m", "the blind rating, again", "--", rel)
    says(done, "rating-blind.toml", "2 commits changed it")
    assert not any("changed since its commit" in p for p in problems(done))
    # the old text in a third commit does not take the two commits back
    path.write_text(before, encoding="utf-8")
    git(done.root, "commit", "-q", "-m", "the blind rating, as it was", "--", rel)
    says(done, "rating-blind.toml", "3 commits changed it")
    assert [p for p in problems(done) if "rating-second.toml" in p] == []
