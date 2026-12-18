# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The command ``trace`` and the events that ``score`` writes, on the sample repository."""

from __future__ import annotations

import json
import sys
import tomllib
from pathlib import Path

import pytest

from babregen.cli import main
from babregen.events import EVENTS_FILE, read_events

pytestmark = pytest.mark.usefixtures("git_repo")


@pytest.fixture
def scored(git_repo: Path, tmp_path: Path) -> Path:
    """The run directory of a scoring of the module of core.calc as it is."""
    out = tmp_path / "run"
    module = git_repo / "src" / "samplepkg" / "core" / "calc.py"
    status = main(
        [
            "--root",
            str(git_repo),
            "score",
            "core.calc",
            str(module),
            "--base",
            "HEAD",
            "--python",
            sys.executable,
            "--out",
            str(out),
        ]
    )
    assert status == 0
    return out


def test_score_writes_the_events_of_its_steps_and_one_for_each_test(scored, capsys):
    events = read_events(scored)
    names = [found.name for found in events]
    assert names[0] == "run" and events[0].attributes["protocol"] == "score"
    assert events[0].attributes["unit"] == "samplepkg.core.calc"
    steps = [found.name for found in events if found.parent == 1]
    assert steps == ["evaluations", "unit_tests", "dependents"]
    run = tomllib.loads((scored / "run.toml").read_text(encoding="utf-8"))
    by_id = {found.id: found for found in events}
    counted = [
        found
        for found in events
        if found.name == "evaluation"
        and by_id[by_id[found.parent].parent].name == "evaluations"
    ]
    # the events agree with the record, which stays the evidence
    passed = [found for found in counted if found.attributes["outcome"] == "passed"]
    assert len(passed) == run["attempt"][0]["evaluations_passed"] > 0
    assert all(found.seconds >= 0 for found in counted)
    dependents = next(found for found in events if found.name == "dependents")
    assert dependents.attributes["passed"] == run["final"]["dependents_passed"]
    assert (scored / EVENTS_FILE).is_file()


def test_trace_prints_the_tree_and_filters_by_depth_name_and_format(scored, capsys):
    capsys.readouterr()
    assert main(["trace", str(scored)]) == 0
    full = capsys.readouterr().out.splitlines()
    assert "run  format=1 unit=samplepkg.core.calc protocol=score" in full[0]
    assert any(line.split("s  ", 1)[1].startswith("    pytest  ") for line in full)
    assert main(["trace", str(scored), "--depth", "2"]) == 0
    assert len(capsys.readouterr().out.splitlines()) == 4
    assert main(["trace", str(scored / EVENTS_FILE), "--name", "evaluation"]) == 0
    only = capsys.readouterr().out.splitlines()
    assert only and all(" evaluation  id=" in line for line in only)
    assert main(["trace", str(scored), "--name", "run", "--format", "json"]) == 0
    (line,) = capsys.readouterr().out.splitlines()
    assert json.loads(line)["attributes"]["format"] == 1


def test_trace_of_a_run_without_events_exits_2_and_names_the_version(tmp_path, capsys):
    (tmp_path / "run.toml").write_text('unit = "core.calc"\n', encoding="utf-8")
    assert main(["trace", str(tmp_path)]) == 2
    assert "no event file" in capsys.readouterr().err
