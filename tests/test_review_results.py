# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Tests of ``babregen gate report`` and ``babregen coding report`` (`babregen.review.results`).

Every datum is a fixture: the rater and the coder are fixtures, and no rating by a person
is in this file.
"""

from __future__ import annotations

import pytest
from coding_project import make_project, take_in_own
from gate_project import Flow
from review_data import refuse_reads

from babregen._tools import ConfigurationError
from babregen.cli import main
from babregen.review import coding, results, vocab


def test_every_answer_of_both_vocabularies_has_an_action_and_a_known_place():
    assert tuple(results.VERDICT_ACTIONS) == vocab.names(vocab.VERDICTS)
    assert tuple(results.CATEGORY_ACTIONS) == vocab.names(vocab.CATEGORIES)
    actions = [*results.VERDICT_ACTIONS.values(), *results.CATEGORY_ACTIONS.values()]
    assert {a.place for a in actions} <= set(results.PLACES)
    assert all(a.says and a.action for a in actions)


def test_the_three_cases_of_a_second_rating():
    assert results.gate_case("gap", "gap", "gap") == "matched before"
    assert results.gate_case("equivalent", "gap", "gap") == "changed to it"
    assert results.gate_case("equivalent", "gap", "equivalent") == "not followed"
    assert results.gate_case("equivalent", "gap", "output") == "not followed"


def test_a_gate_report_needs_a_finished_gate(tmp_path):
    flow = Flow(tmp_path)
    with pytest.raises(ConfigurationError, match="no gate.toml"):
        results.gate_report(flow.root, flow.dir)
    flow.sealed_session()
    with pytest.raises(ConfigurationError, match="the gate is not finished"):
        results.gate_report(flow.root, flow.dir)


def test_a_gate_report_counts_the_verdicts_and_names_the_change(tmp_path, monkeypatch):
    flow = Flow(tmp_path, survivors=3)
    ids = [i for _, i in (flow.start() and flow.names())]
    flow = Flow(tmp_path / "again", survivors=3)
    flow.complete({ids[0]: "gap", ids[1]: "equivalent"})  # the third is rated `output`
    refuse_reads(monkeypatch, "sealed")
    text = results.gate_report(flow.root, flow.dir)
    lines = text.splitlines()
    assert lines[0].endswith("3 survivors, 1 drawn, rater fixture-rater")
    assert "`babregen gate check" in lines[1]
    unit = lines[lines.index("verdicts per unit") + 2].split()
    assert unit[-4:] == ["3", "1", "1", "1"]  # survivors, gap, output, equivalent
    start = lines.index("ratings in their order") + 2
    rows = lines[start : start + 3]
    assert all(i in r for i, r in zip(ids, rows, strict=True))
    assert sum("planted" in r for r in rows) == 1
    assert "gap (1): " in text and f"{unit[0]} {ids[0]}" in text
    assert "add a durable evaluation for the promise" in text
    assert (
        "a change is due in: specification 1, generator 0, harness 0, nowhere 2" in text
    )
    assert lines[-1].startswith("a change of the intent") and "PROV08" in lines[-1]
    assert "MARK" not in text  # no reason of a proposal is printed


def test_a_gate_report_without_a_gap_names_no_rerun(tmp_path):
    flow = Flow(tmp_path)
    flow.complete()
    text = results.gate_report(flow.root, flow.dir)
    assert text.splitlines()[-1] == (
        "a change is due in: specification 0, generator 0, harness 0, nowhere 3"
    )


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
