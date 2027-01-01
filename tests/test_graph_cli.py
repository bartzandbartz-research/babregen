# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The commands ``graph``, ``why`` and ``stale`` on the sample repository."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from babregen import load_spec, make_sample_repo
from babregen.cli import main
from babregen.graph import unit_nodes

UNIT = "samplepkg.core.calc"


@pytest.fixture
def root(tmp_path: Path) -> Path:
    return make_sample_repo(tmp_path / "demo")


def run(root: Path, *args: str) -> int:
    return main(["--root", str(root), *args])


def archive(root: Path, name: str = "2026-10-01-a", **changed: str) -> Path:
    """A completed run of core.calc that recorded the current nodes, or `changed` ones."""
    nodes = {**unit_nodes(load_spec(root), UNIT), **changed}
    out = root / "regen" / "runs" / name
    out.mkdir(parents=True)
    (out / "run.toml").write_text(
        'unit = "core.calc"\nbabregen_version = "0.24.0"\n'
        'started = "2026-10-01T10:00:00Z"\nstatus = "completed"\n\n[inputs]\n'
        f"nodes = {json.dumps(list(nodes))}\n"
        f"nodes_sha256 = {json.dumps(list(nodes.values()))}\n",
        encoding="utf-8",
    )
    return out


def test_graph_prints_json_by_default_and_the_other_forms_on_request(root, capsys):
    assert run(root, "graph") == 0
    document = json.loads(capsys.readouterr().out)
    assert document["format"] == 1
    assert f"bundle:{UNIT}" in [node["id"] for node in document["nodes"]]
    assert run(root, "graph", "core.calc", "--format", "dot") == 0
    assert capsys.readouterr().out.startswith("digraph regen {")
    assert run(root, "graph", "--format", "mermaid") == 0
    assert capsys.readouterr().out.startswith("flowchart LR\n")


def test_graph_writes_a_file(root, tmp_path, capsys):
    out = tmp_path / "graph.json"
    assert run(root, "graph", "-o", str(out)) == 0
    assert capsys.readouterr().out == f"wrote {out}\n"
    assert json.loads(out.read_text(encoding="utf-8"))["format"] == 1


def test_why_lists_the_nodes_and_says_when_there_is_no_run(root, capsys):
    assert run(root, "why", "core.calc") == 0
    printed = capsys.readouterr().out.splitlines()
    assert printed[0] == f"{UNIT}: 13 nodes"
    assert printed[1] == "compared with: no run with node hashes"
    assert printed[2].split()[0] == f"unit:{UNIT}"
    assert len(printed) == 15


def test_why_marks_the_nodes_against_the_newest_run_and_against_a_given_run(
    root, capsys
):
    then = {"conventions": "0" * 64, "gone:x": "1" * 64, f"bundle:{UNIT}": "2" * 64}
    archive(root, **then)
    assert run(root, "why", "core.calc") == 0
    printed = capsys.readouterr().out
    assert "compared with: regen/runs/2026-10-01-a/run.toml" in printed
    lines = {line.split()[0]: line.split()[-1] for line in printed.splitlines()[2:]}
    assert lines["conventions"] == "changed"
    assert lines[f"bundle:{UNIT}"] == "changed"  # a changed part changes the bundle
    assert lines["gone:x"] == "removed"
    assert lines["open-choices"] == "same"
    other = archive(root, "2026-10-02-b")
    assert run(root, "why", "core.calc", "--since", str(other)) == 0
    assert "changed" not in capsys.readouterr().out


def test_why_refuses_a_run_record_without_node_hashes_and_names_its_version(
    root, capsys
):
    out = root / "regen" / "runs" / "old"
    out.mkdir(parents=True)
    (out / "run.toml").write_text(
        'unit = "core.calc"\nbabregen_version = "0.23.1"\n\n[inputs]\nbundle_sha256 = "0"\n',
        encoding="utf-8",
    )
    assert run(root, "why", "core.calc", "--since", str(out)) == 2
    error = capsys.readouterr().err
    assert "no node hashes" in error and "0.23.1" in error and "0.24.0" in error


def test_stale_counts_the_units_and_names_the_changed_nodes(root, capsys):
    assert run(root, "stale") == 0
    assert capsys.readouterr().out == (
        "stale: 0, current: 0, no run with node hashes: 1\n"
    )
    archive(root)
    assert run(root, "stale") == 0
    assert capsys.readouterr().out == (
        "stale: 0, current: 1, no run with node hashes: 0\n"
    )
    path = root / "regen/decisions/why-add.toml"
    path.write_text(
        path.read_text(encoding="utf-8").replace("provide add", "provide add, always"),
        encoding="utf-8",
    )
    assert run(root, "stale", "--order") == 0
    assert capsys.readouterr().out == (
        f"{UNIT}  (newest run: regen/runs/2026-10-01-a/run.toml)\n"
        "  changed: decision:why-add\n"
        "stale: 1, current: 0, no run with node hashes: 0\n"
    )
    assert run(root, "stale", "--format", "json") == 0
    assert json.loads(capsys.readouterr().out) == {
        "format": 1,
        "stale": [
            {
                "unit": UNIT,
                "run": "regen/runs/2026-10-01-a/run.toml",
                "changes": [{"node": "decision:why-add", "state": "changed"}],
            }
        ],
        "current": [],
        "no_run": [],
    }
