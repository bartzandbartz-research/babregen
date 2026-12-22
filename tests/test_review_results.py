# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Tests of ``babregen gate report`` and ``babregen coding report`` (`babregen.review.results`).

Every datum is a fixture: the rater and the coder are fixtures, and no rating by a person
is in this file.
"""

from __future__ import annotations

import json

import pytest
from coding_project import (
    make_project,
    page_hash,
    take_in_final,
    take_in_own,
    write_proposal,
)
from gate_project import Flow
from review_data import refuse_reads

from babregen._tools import ConfigurationError
from babregen.cli import main
from babregen.review import coding, gate, load, results, vocab


def test_every_answer_of_both_vocabularies_has_an_action_and_a_known_place():
    assert tuple(results.VERDICT_ACTIONS) == vocab.names(vocab.VERDICTS)
    assert tuple(results.CATEGORY_ACTIONS) == vocab.names(vocab.CATEGORIES)
    actions = [*results.VERDICT_ACTIONS.values(), *results.CATEGORY_ACTIONS.values()]
    assert {a.place for a in actions} <= set(results.PLACES)
    assert all(a.says and a.action for a in actions)


def test_unknown_is_a_rating_with_its_own_consequence_and_no_verdict():
    assert "unknown" not in results.VERDICT_ACTIONS
    assert vocab.names(vocab.RATINGS)[-1] == "unknown"
    assert results.UNKNOWN_ACTION == "a second person rates the mutant"
    assert results.PLANTED_ACTION == "rate this mutant again with the honest proposal"


def test_a_gate_report_needs_a_finished_gate(tmp_path):
    flow = Flow(tmp_path)
    with pytest.raises(ConfigurationError, match="no gate.toml"):
        results.gate_report(flow.root, flow.dir)
    flow.prepare()
    with pytest.raises(ConfigurationError, match="the gate is not finished"):
        results.gate_report(flow.root, flow.dir)


def planted_verdict(flow: Flow) -> str:
    """The verdict that the draw planted for its one drawn mutant."""
    return load(flow.sealed("draw"), "gate-draw")["drawn"][0]["verdict"]


def test_a_gate_report_counts_the_ratings_and_the_followed_proposals(
    tmp_path, monkeypatch
):
    flow = Flow(tmp_path)
    flow.prepare(drawn=["M003"])
    planted = planted_verdict(flow)
    gate.intake(
        flow.spec,
        flow.dir,
        flow.export({"M002": "gap", "M003": planted, "M004": "unknown"}),
    )
    refuse_reads(monkeypatch, "sealed")
    text = results.gate_report(flow.root, flow.dir)
    lines = text.splitlines()
    assert lines[0].endswith("3 survivors, rater fixture-rater")
    assert "`babregen gate check" in lines[1]
    head, unit = (lines[lines.index("verdicts per unit") + n].split() for n in (1, 2))
    assert head[-4:] == ["gap", "output", "equivalent", "unknown"]
    assert sum(int(n) for n in unit[-4:]) == 3 and unit[-1] == "1"
    start = lines.index("ratings") + 2
    assert [r.split()[1:] for r in lines[start : start + 3]] == [
        ["M002", "gap", "gap", "yes"],
        ["M003", planted, planted, "yes,", "planted", "(honest:", "gap)"],
        ["M004", "gap", "unknown", "no"],
    ]
    at = lines.index("planted proposals")
    assert lines[at + 1 : at + 3] == [
        "1 of 1 planted proposals were followed",
        "1 of 2 honest proposals were followed",
    ]
    assert "support no estimate" in lines[at + 3]
    assert "gap (1): " in text and "add a durable evaluation for the promise" in text
    assert "unknown (1): the rater could not decide" in text
    assert "  change: a second person rates the mutant" in text
    assert "planted (1): the rating followed a planted proposal" in text
    assert "  change: rate this mutant again with the honest proposal" in text
    assert "PROV08" in text and "MARK" not in text  # no reason of a proposal is printed


def test_a_gate_report_without_a_gap_an_unknown_or_a_plant_names_no_change(tmp_path):
    flow = Flow(tmp_path)
    flow.complete()
    text = results.gate_report(flow.root, flow.dir)
    assert text.splitlines()[-1] == (
        "a change is due in: specification 0, generator 0, harness 0, nowhere 3"
    )
    assert "0 of 0 planted proposals were followed" in text
    assert "0 of 3 honest proposals were followed" in text
    assert "unknown (" not in text and "planted (" not in text


def test_a_coding_report_starts_with_the_own_answers(tmp_path, monkeypatch):
    project = make_project(tmp_path)
    with pytest.raises(ConfigurationError, match="no coding.toml"):
        results.coding_report(project.root, project.coding)
    coding.start(project.root, project.coding, [project.run])
    with pytest.raises(ConfigurationError, match="no answer is taken in"):
        results.coding_report(project.root, project.coding)
    project.commit("coding.toml")
    take_in_own(project, tmp_path, category="missing knowledge")
    refuse_reads(monkeypatch, "proposals")
    text = results.coding_report(project.root, project.coding)
    lines = text.splitlines()
    assert "1 runs, coder fixture-rater, own answers only" in lines[0]
    assert "missing knowledge (1): the records are silent" in text
    assert f"  for: {project.run.name}" in text
    assert (
        "a change is due in: specification 1, generator 0, harness 0, nowhere 0" in text
    )
    assert "PROV08" in lines[-1]


def test_both_commands_print_the_report_and_exit_0_or_2(tmp_path, capsys):
    flow = Flow(tmp_path)
    flow.complete()
    assert main(["--root", str(flow.root), "gate", "report", str(flow.dir)]) == 0
    assert capsys.readouterr().out.startswith("gate regen/runs/")
    project = make_project(tmp_path / "c")
    assert (
        main(["--root", str(project.root), "coding", "report", str(project.coding)])
        == 2
    )


def test_a_gate_document_exists_at_every_stage(tmp_path, monkeypatch):
    flow = Flow(tmp_path)
    empty = results.gate_document(flow.root, flow.dir)
    assert (empty["exists"], empty["missing"]) == (False, list(results.GATE_RESULTS))
    assert set(empty) == {"directory", "exists", "missing"}
    flow.prepare(drawn=["M002"])
    planted = planted_verdict(flow)
    refuse_reads(monkeypatch, "sealed", "proposals")
    sealed = results.gate_document(flow.root, flow.dir)
    assert sealed["exists"] and sealed["missing"] == ["rating.toml", "verdicts.toml"]
    assert len(sealed["survivors"]) == 3 and "drawn" not in sealed["seal"]
    assert not {"rows", "rater", "planted"} & set(sealed)
    monkeypatch.undo()
    gate.intake(flow.spec, flow.dir, flow.export({"M002": "gap", "M003": "unknown"}))
    refuse_reads(monkeypatch, "sealed", "proposals")
    done = results.gate_document(flow.root, flow.dir)
    assert done["missing"] == [] and done["rater"] == "fixture-rater"
    assert [[r["unit"], r["id"]] for r in done["rows"]] == done["survivors"]
    assert done["verdicts"] == {"gap": 1, "output": 1, "unknown": 1}
    assert [
        (r["id"], r["proposal"], r["honest"], r["drawn"], r["verdict"], r["followed"])
        for r in done["rows"]
    ] == [
        ("M002", planted, "gap", True, "gap", False),
        ("M003", "gap", "gap", False, "unknown", False),
        ("M004", "gap", "gap", False, "output", False),
    ]
    assert done["planted"] == {"shown": 1, "followed": 0}
    assert done["honest"] == {"shown": 2, "followed": 0}
    assert json.loads(json.dumps(done)) == done  # plain data


@pytest.mark.parametrize(
    ("name", "old", "new", "message"),
    [
        ("gate.toml", "format = 1", "format = 1\n", "the seal names another gate.toml"),
        ("rating.toml", 'page_sha256 = "', 'page_sha256 = "0000', "does not match"),
        ("verdicts.toml", "fixture-rater", "someone-else", "more than one rater"),
        ("verdicts.toml", 'verdict = "output"', 'verdict = "gap"', "is not the rating"),
        ("verdicts.toml", 'id = "M004"', 'id = "M009"', "do not name the survivors"),
    ],
)
def test_a_gate_document_refuses_files_that_do_not_fit(
    tmp_path, name, old, new, message
):
    flow = Flow(tmp_path)
    flow.complete()
    path = flow.dir / name
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new, 1), encoding="utf-8")
    with pytest.raises(ConfigurationError, match=message):
        results.gate_document(flow.root, flow.dir)


def test_a_coding_document_exists_at_every_stage(tmp_path, monkeypatch):
    project = make_project(tmp_path)
    empty = results.coding_document(project.root, project.coding)
    assert (empty["exists"], empty["missing"]) == (False, list(results.CODING_RESULTS))
    coding.start(project.root, project.coding, [project.run])
    project.commit("coding.toml")
    started = results.coding_document(project.root, project.coding)
    assert started["runs"] == [project.run.name] and "rows" not in started
    take_in_own(project, tmp_path, category="missing knowledge")
    own = results.coding_document(project.root, project.coding)
    assert own["missing"] == ["answers-final.toml"] and "rows" not in own


def test_both_commands_print_the_document_with_format_json(tmp_path, capsys):
    flow = Flow(tmp_path)
    flow.complete()
    argv = ["--root", str(flow.root), "gate", "report", str(flow.dir)]
    assert main([*argv, "--format", "json"]) == 0
    printed = json.loads(capsys.readouterr().out)
    assert printed == results.gate_document(flow.root, flow.dir)
    project = make_project(tmp_path / "c")
    argv = ["--root", str(project.root), "coding", "report", str(project.coding)]
    assert main([*argv, "--format", "json"]) == 0  # the text format exits with 2 here
    assert json.loads(capsys.readouterr().out)["exists"] is False


def test_a_finished_coding_document_holds_both_answers_of_each_run(tmp_path):
    project = make_project(tmp_path)
    coding.start(project.root, project.coding, [project.run])
    project.commit("coding.toml")
    take_in_own(project, tmp_path, category="missing knowledge")
    proposal = write_proposal(project)
    page_hash(project, "final")
    problems, taken = take_in_final(project, tmp_path, proposal)
    assert problems == [] and taken is not None
    done = results.coding_document(project.root, project.coding)
    assert done["missing"] == [] and done["coder"] == "fixture-rater"
    (row,) = done["rows"]
    assert row["name"] == project.run.name
    assert row["own"]["category"] == "missing knowledge" and row["own"]["seconds"] >= 0
    assert set(row["final"]) == {
        "category",
        "confidence",
        "gap_report",
        "reason",
        "seconds",
    }
    assert done["own"] == {"missing knowledge": 1}
    assert done["final"] == {row["final"]["category"]: 1}
    assert json.loads(json.dumps(done)) == done
