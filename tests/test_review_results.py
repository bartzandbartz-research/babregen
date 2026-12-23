# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Tests of ``babregen gate report`` and ``babregen coding report`` (`babregen.review.results`).

Every datum is a fixture: the rater and the coder are fixtures, and no rating by a person
is in this file.
"""

from __future__ import annotations

import json

import pytest
from coding_project import Flow as Coding
from gate_project import Flow
from review_data import refuse_reads

from babregen._tools import ConfigurationError
from babregen.cli import main
from babregen.review import dump, gate, load, results, vocab


def test_every_answer_of_both_vocabularies_has_an_action_and_a_known_place():
    assert tuple(results.VERDICT_ACTIONS) == vocab.names(vocab.VERDICTS)
    assert tuple(results.CATEGORY_ACTIONS) == (
        *vocab.names(vocab.CATEGORIES),
        vocab.TOOL_FAILURE,
    )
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
    """The verdict that the draw planted for its one drawn item."""
    return load(flow.sealed("draw"), "gate-draw")["drawn"][0]["verdict"]


def test_a_gate_report_counts_the_questions_the_survivors_and_the_exceptions(
    tmp_path, monkeypatch
):
    flow = Flow(tmp_path)
    flow.prepare(drawn=["I2"])
    planted = planted_verdict(flow)
    answers = flow.export({"I1": "gap", "I2": planted}, apart={"M004": "unknown"})
    gate.intake(flow.spec, flow.dir, answers)
    refuse_reads(monkeypatch, "sealed")
    text = results.gate_report(flow.root, flow.dir)
    lines = text.splitlines()
    assert lines[0].endswith(
        ": 2 questions for 3 survivors, 1 exception, rater fixture-rater"
    )
    assert "`babregen gate check" in lines[1]
    # the verdicts are counted by survivor
    head, unit = (lines[lines.index("verdicts per unit") + n].split() for n in (1, 2))
    assert head[-4:] == ["gap", "output", "equivalent", "unknown"]
    assert sum(int(n) for n in unit[-4:]) == 3 and unit[-1] == "1"
    start = lines.index("ratings") + 2
    drawn = ["planted", "(honest:", "gap)"]
    assert [r.split()[1:] for r in lines[start : start + 3]] == [
        ["M002", "I1", "gap", "gap", "yes"],
        ["M003", "I2", planted, planted, "yes,", *drawn],
        ["M004", "I2", planted, "unknown", "no,", *drawn[:2], "gap),", "exception"]
        + ["(item:", f"{planted})"],
    ]
    # the planted and the followed proposals are counted by item
    at = lines.index("planted proposals, by item")
    assert lines[at + 1 : at + 3] == [
        "1 of 1 planted proposals were followed",
        "1 of 1 honest proposals were followed",
    ]
    assert lines[at + 3] == (
        "each item is drawn with probability 0.1, so 2 questions hold fewer planted "
        "proposals than 3 would"
    )
    assert "support no estimate" in lines[at + 4]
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
    assert "0 of 2 honest proposals were followed" in text
    assert "unknown (" not in text and "planted (" not in text


def test_a_coding_report_needs_a_finished_coding(tmp_path, monkeypatch):
    flow = Coding(tmp_path)
    with pytest.raises(ConfigurationError, match="no coding.toml"):
        results.coding_report(flow.root, flow.dir)
    flow.prepare()
    with pytest.raises(ConfigurationError, match="the coding is not finished"):
        results.coding_report(flow.root, flow.dir)
    flow.complete({"I1": "records", "I2": "unknown"})
    refuse_reads(monkeypatch, "sealed")
    text = results.coding_report(flow.root, flow.dir)
    lines = text.splitlines()
    assert lines[0].endswith("coding: 5 runs in 2 items, rater fixture-rater")
    assert "records (3): the records are silent" in text and "  for: a1, a2, a3" in text
    assert "tool failure (1): the run says nothing about the records" in text
    assert (
        "a change is due in: specification 3, generator 0, harness 1, nowhere 0" in text
    )
    assert "unknown (1): the rater could not decide" in text
    assert "  change: a second person codes the item\n  for: b1" in text


def test_both_commands_print_the_report_and_exit_0_or_2(tmp_path, capsys):
    flow = Flow(tmp_path)
    flow.complete()
    assert main(["--root", str(flow.root), "gate", "report", str(flow.dir)]) == 0
    assert capsys.readouterr().out.startswith("gate regen/runs/")
    coding = Coding(tmp_path / "c")
    argv = ["--root", str(coding.root), "coding", "report", str(coding.dir)]
    assert main(argv) == 2
    assert main([*argv, "--format", "json"]) == 0
    assert json.loads(capsys.readouterr().out)["exists"] is False


def test_a_gate_document_exists_at_every_stage(tmp_path, monkeypatch):
    flow = Flow(tmp_path)
    empty = results.gate_document(flow.root, flow.dir)
    assert (empty["exists"], empty["missing"]) == (False, list(results.GATE_RESULTS))
    assert set(empty) == {"directory", "exists", "missing"}
    flow.prepare(drawn=["I1"])
    planted = planted_verdict(flow)
    refuse_reads(monkeypatch, "sealed", "proposals")
    sealed = results.gate_document(flow.root, flow.dir)
    assert sealed["exists"] and sealed["missing"] == ["rating.toml", "verdicts.toml"]
    assert len(sealed["survivors"]) == 3 and "drawn" not in sealed["seal"]
    assert sealed["seal"]["items"] == 2
    assert not {"rows", "rater", "planted", "items"} & set(sealed)
    monkeypatch.undo()
    answers = flow.export({"I1": "gap", "I2": "unknown"}, apart={"M004": "output"})
    gate.intake(flow.spec, flow.dir, answers)
    refuse_reads(monkeypatch, "sealed", "proposals")
    done = results.gate_document(flow.root, flow.dir)
    assert done["missing"] == [] and done["rater"] == "fixture-rater"
    assert [[r["unit"], r["id"]] for r in done["rows"]] == done["survivors"]
    assert done["verdicts"] == {"gap": 1, "output": 1, "unknown": 1}
    assert [
        (r["id"], r["item"], r["proposal"], r["drawn"], r["verdict"], r["group"])
        for r in done["rows"]
    ] == [
        ("M002", "I1", planted, True, "gap", "gap"),
        ("M003", "I2", "gap", False, "unknown", "unknown"),
        ("M004", "I2", "gap", False, "output", "unknown"),
    ]
    assert [(i["item"], i["survivors"], i["drawn"]) for i in done["items"]] == [
        ("I1", ["M002"], True),
        ("I2", ["M003", "M004"], False),
    ]
    assert done["exceptions"] == 1
    assert done["planted"] == {"shown": 1, "followed": 0}
    assert done["honest"] == {"shown": 1, "followed": 0}
    assert json.loads(json.dumps(done)) == done  # plain data


@pytest.mark.parametrize(
    ("name", "old", "new", "message"),
    [
        ("gate.toml", "format = 1", "format = 1\n", "the seal names another gate.toml"),
        ("rating.toml", 'page_sha256 = "', 'page_sha256 = "0000', "does not match"),
        ("verdicts.toml", "fixture-rater", "someone-else", "more than one rater"),
        (
            "verdicts.toml",
            'verdict = "output"',
            'verdict = "gap"',
            "M002: the verdict is not the answer to its item or its exception",
        ),
        ("verdicts.toml", 'id = "M004"', 'id = "M009"', "the items and the survivors"),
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


def test_a_gate_document_refuses_a_verdict_under_an_item_that_does_not_hold_it(
    tmp_path,
):
    flow = Flow(tmp_path)
    flow.prepare()
    data = load(flow.export(), "gate-rating")
    for row in data["rating"]:
        row["reason"] = "one reason for both items"
    file = flow.tmp / "same.toml"
    file.write_text(dump("gate-rating", data), encoding="utf-8")
    gate.intake(flow.spec, flow.dir, file)
    path = flow.dir / "verdicts.toml"
    text = path.read_text(encoding="utf-8")
    path.write_text(text.replace('item = "I2"', 'item = "I1"', 1), encoding="utf-8")
    with pytest.raises(ConfigurationError, match="the items and the survivors"):
        results.gate_document(flow.root, flow.dir)


def test_an_exception_that_equals_a_planted_verdict_follows_no_proposal(tmp_path):
    """An item is followed if its answer is the verdict that it showed. A member with a
    verdict of its own is an exception and nothing else, whatever that verdict is."""
    flow = Flow(tmp_path)
    flow.prepare(drawn=["I2"])
    planted = planted_verdict(flow)
    answers = flow.export({"I1": "gap", "I2": "unknown"}, apart={"M004": planted})
    done = gate.intake(flow.spec, flow.dir, answers)
    assert [p["followed"] for p in done.planted] == [False]
    document = results.gate_document(flow.root, flow.dir)
    assert [r["followed"] for r in document["rows"]] == [True, False, False]
    assert [i["followed"] for i in document["items"]] == [True, False]
    assert document["planted"] == {"shown": 1, "followed": 0}
    text = results.gate_report(flow.root, flow.dir)
    assert "0 of 1 planted proposals were followed" in text
    assert "no, planted (honest: gap), exception (item: unknown)" in text
    assert "yes, planted" not in text and "\nplanted (" not in text


def test_a_coding_document_exists_at_every_stage(tmp_path, monkeypatch):
    flow = Coding(tmp_path)
    empty = results.coding_document(flow.root, flow.dir)
    assert (empty["exists"], empty["missing"]) == (False, list(results.CODING_RESULTS))
    flow.prepare(drawn=["I1"])
    planted = load(flow.sealed("draw"), "coding-draw")["drawn"][0]["category"]
    with monkeypatch.context() as patch:
        refuse_reads(patch, "sealed")
        sealed = results.coding_document(flow.root, flow.dir)
    assert sealed["runs"] == ["a1", "a2", "a3", "b1", "t1"] and "rows" not in sealed
    assert sealed["seal"]["items"] == 2
    flow.complete({"I1": planted})
    refuse_reads(monkeypatch, "sealed")
    done = results.coding_document(flow.root, flow.dir)
    assert done["missing"] == [] and done["rater"] == "fixture-rater"
    assert [r["category"] for r in done["rows"]] == [
        *[planted] * 3,
        "records",
        "tool failure",
    ]
    assert done["items"][0] == {
        "item": "I1",
        "runs": ["a1", "a2", "a3"],
        "proposal": planted,
        "honest": "generator",
        "planted": True,
        "plantable": True,
        "category": planted,
        "followed": True,
        "reason": "RATING-I1 fixture reason",
    }
    assert done["planted"] == {"shown": 1, "followed": 1}
    assert done["honest"] == {"shown": 1, "followed": 0}
    assert json.loads(json.dumps(done)) == done
    path = flow.dir / "categories.toml"
    path.write_text(path.read_text().replace(f'"{planted}"', '"unknown"', 1))
    with pytest.raises(ConfigurationError, match="a1: the category is not the answer"):
        results.coding_document(flow.root, flow.dir)


def test_both_commands_print_the_document_with_format_json(tmp_path, capsys):
    flow = Flow(tmp_path)
    flow.complete()
    argv = ["--root", str(flow.root), "gate", "report", str(flow.dir)]
    assert main([*argv, "--format", "json"]) == 0
    printed = json.loads(capsys.readouterr().out)
    assert printed == results.gate_document(flow.root, flow.dir)
