# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of the unit babregen.graph (regen/units/graph.toml).

They bind to the public contract only and build every repository with
`babregen.make_sample_repo`, to which they add a second unit that imports the first.
They pin that the parts of a bundle are its nodes, that a hash changes exactly when the
text of its node changes, which units a change marks, the order of regeneration and
the three output forms.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from babregen import build_context, load_spec, make_sample_repo
from babregen.context import bundle_parts
from babregen.graph import (
    GRAPH_FORMAT,
    Edge,
    Graph,
    Node,
    Stale,
    build_graph,
    changed_nodes,
    recorded_nodes,
    regeneration_order,
    stale_units,
    to_dot,
    to_json,
    to_mermaid,
    unit_nodes,
)

pytestmark = pytest.mark.regen

CALC = "samplepkg.core.calc"
MAIN = "samplepkg.app.main"

MAIN_RECORD = """\
summary = "Sums values."
pace = "slow"
public = ["total"]
depends_on = ["samplepkg.core.calc"]
evaluations = ["tests/test_regen_eval_main.py"]

[[intent]]
id = "M-1"
scope = "total"
invariant = "total(values) is the sum"
reason = "the app adds"
evaluations = ["test_total"]
decisions = ["why-add"]
"""

MAIN_EVALUATION = """\
import pytest

from samplepkg.app.main import total

pytestmark = pytest.mark.regen


def test_total():
    assert total([1, 2]) == 3
"""


def two_units(tmp_path: Path) -> Path:
    """The sample repository with a second unit, app.main, that imports core.calc."""
    root = make_sample_repo(tmp_path / "demo")
    (root / "regen/units/app.main.toml").write_text(MAIN_RECORD, encoding="utf-8")
    (root / "tests/test_regen_eval_main.py").write_text(
        MAIN_EVALUATION, encoding="utf-8"
    )
    return root


def edit(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new), encoding="utf-8")


def test_the_parts_of_a_bundle_are_the_nodes_of_its_unit(tmp_path):
    spec = load_spec(two_units(tmp_path))
    for name in (CALC, MAIN):
        parts = bundle_parts(spec, name)
        joined = "\n".join(line for part in parts for line in part.lines) + "\n"
        assert joined == build_context(spec, name)
        nodes = unit_nodes(spec, name)
        named = [part.node for part in parts if part.node]
        assert len(named) == len(set(named))
        unit = spec.units[name]
        assert list(nodes) == named + [f"bundle:{name}", f"module:{unit.path}"]
        for part in parts:
            if part.node:
                text = "\n".join(part.lines).encode("utf-8")
                assert nodes[part.node] == hashlib.sha256(text).hexdigest()
        bundle = build_context(spec, name).encode("utf-8")
        assert nodes[f"bundle:{name}"] == hashlib.sha256(bundle).hexdigest()
        module = (spec.root / unit.path).read_bytes()
        assert nodes[f"module:{unit.path}"] == hashlib.sha256(module).hexdigest()


def test_the_nodes_of_the_sample_unit_are_pinned(tmp_path):
    spec = load_spec(make_sample_repo(tmp_path / "demo"))
    assert list(unit_nodes(spec, "core.calc")) == [
        "unit:samplepkg.core.calc",
        "pace:fast",
        "allowed:core",
        "imports:samplepkg.core.calc",
        "conventions",
        "open-choices",
        "intent:samplepkg.core.calc#C-1",
        "decision:why-add",
        "contract:samplepkg.core.calc",
        "evaluation:tests/test_regen_eval_calc.py",
        "consumers:samplepkg.core.calc",
        "bundle:samplepkg.core.calc",
        "module:src/samplepkg/core/calc.py",
    ]


def test_two_calls_give_the_same_hashes_and_the_same_bytes(tmp_path):
    root = two_units(tmp_path)
    first, second = load_spec(root), load_spec(root)
    assert unit_nodes(first, MAIN) == unit_nodes(second, MAIN)
    assert to_json(build_graph(first)) == to_json(build_graph(second))


def test_a_shared_node_has_one_hash_in_every_unit(tmp_path):
    spec = load_spec(two_units(tmp_path))
    calc, main = unit_nodes(spec, CALC), unit_nodes(spec, MAIN)
    for node in ("conventions", "open-choices", "decision:why-add"):
        assert calc[node] == main[node]
    graph = build_graph(spec)
    ids = [node.id for node in graph.nodes]
    assert ids == sorted(ids) and len(ids) == len(set(ids))
    assert ids.count("decision:why-add") == 1


def test_a_changed_decision_marks_exactly_the_units_that_cite_it(tmp_path):
    root = two_units(tmp_path)
    spec = load_spec(root)
    then = {name: unit_nodes(spec, name) for name in (CALC, MAIN)}
    assert stale_units(spec, then) == ()
    edit(
        root / "regen/units/app.main.toml", 'decisions = ["why-add"]', "decisions = []"
    )
    spec = load_spec(root)
    then = {name: unit_nodes(spec, name) for name in (CALC, MAIN)}
    edit(root / "regen/decisions/why-add.toml", "provide add", "provide add, always")
    stale = stale_units(load_spec(root), then)
    assert stale == (Stale(CALC, (("decision:why-add", "changed"),)),)


def test_a_change_inside_a_body_of_a_dependency_marks_no_dependent(tmp_path):
    root = two_units(tmp_path)
    spec = load_spec(root)
    then = {name: unit_nodes(spec, name) for name in (CALC, MAIN)}
    edit(root / "src/samplepkg/core/calc.py", "return a + b", "return b + a")
    stale = stale_units(load_spec(root), then)
    assert stale == (Stale(CALC, (("module:src/samplepkg/core/calc.py", "changed"),)),)
    edit(
        root / "src/samplepkg/core/calc.py", "(a: int, b: int)", "(a: int, b: int = 0)"
    )
    stale = {s.unit: s.changes for s in stale_units(load_spec(root), then)}
    assert stale[MAIN] == (("dependency:samplepkg.core.calc", "changed"),)
    assert ("contract:samplepkg.core.calc", "changed") in stale[CALC]


def test_changed_nodes_names_changed_added_and_removed_parts():
    then = {"a:x": "1", "b:y": "2", "bundle:u": "9", "c:z": "3"}
    now = {"a:x": "1", "b:y": "5", "bundle:u": "8", "d:w": "4"}
    assert changed_nodes(then, now) == (
        ("b:y", "changed"),
        ("c:z", "removed"),
        ("d:w", "added"),
    )
    assert changed_nodes(then, then) == ()
    # A bundle that differs with no part that explains it is named itself.
    assert changed_nodes({"bundle:u": "9"}, {"bundle:u": "8"}) == (
        ("bundle:u", "changed"),
    )


def test_a_unit_without_recorded_hashes_is_not_listed(tmp_path):
    spec = load_spec(two_units(tmp_path))
    assert stale_units(spec, {}) == ()
    assert stale_units(spec, {"no.such.unit": {"a:x": "1"}}) == ()


def test_the_order_puts_a_unit_after_the_units_it_imports(tmp_path):
    root = two_units(tmp_path)
    spec = load_spec(root)
    assert regeneration_order(spec) == [CALC, MAIN]
    assert regeneration_order(spec, ["app.main"]) == [MAIN]
    # Two units that import each other have no order: both are listed, sorted by name.
    edit(
        root / "regen/units/core.calc.toml",
        "depends_on = []",
        f'depends_on = ["{MAIN}"]',
    )
    assert regeneration_order(load_spec(root)) == [MAIN, CALC]


def run_record(
    root: Path, name: str, started: str, nodes: dict[str, str], **more
) -> None:
    out = root / "regen" / "runs" / name
    out.mkdir(parents=True)
    lines = [
        f'unit = "{more.get("unit", "core.calc")}"',
        f'started = "{started}"',
        f'status = "{more.get("status", "completed")}"',
        "",
        "[inputs]",
        f"nodes = {json.dumps(list(nodes))}",
        f"nodes_sha256 = {json.dumps(list(nodes.values()))}",
    ]
    (out / "run.toml").write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_recorded_nodes_reads_the_newest_completed_run_of_each_unit(tmp_path):
    root = two_units(tmp_path)
    spec = load_spec(root)
    assert recorded_nodes(spec) == {}
    run_record(root, "a", "2026-01-01T00:00:00Z", {"a:x": "1"})
    run_record(root, "b", "2026-01-02T00:00:00Z", {"a:x": "2"})
    run_record(root, "c", "2026-01-03T00:00:00Z", {"a:x": "3"}, status="aborted")
    run_record(root, "d", "2026-01-04T00:00:00Z", {"a:x": "4"}, unit="other")
    (root / "regen/runs/e").mkdir()
    (root / "regen/runs/e/run.toml").write_text("not toml =", encoding="utf-8")
    (root / "regen/runs/f").mkdir()
    (root / "regen/runs/f/run.toml").write_text(
        'unit = "core.calc"\nstarted = "2026-01-05T00:00:00Z"\nstatus = "completed"\n'
        '\n[inputs]\nbundle_sha256 = "0"\n',
        encoding="utf-8",
    )
    assert recorded_nodes(spec) == {CALC: ("regen/runs/b/run.toml", {"a:x": "2"})}


def test_the_graph_has_an_edge_for_every_part_and_every_citation(tmp_path):
    spec = load_spec(two_units(tmp_path))
    graph = build_graph(spec)
    edges = set(graph.edges)
    assert list(graph.edges) == sorted(
        edges, key=lambda e: (e.source, e.target, e.kind)
    )
    for name in (CALC, MAIN):
        for node in unit_nodes(spec, name):
            if node.startswith("bundle:"):
                continue
            kind = "replaces" if node.startswith("module:") else "includes"
            assert Edge(f"bundle:{name}", node, kind) in edges
    assert Edge(f"intent:{CALC}#C-1", "decision:why-add", "cites") in edges
    assert Edge(f"dependency:{CALC}", f"bundle:{CALC}", "contract-of") in edges
    present = {node.id for node in graph.nodes}
    assert all(e.source in present and e.target in present for e in edges)
    assert {node.kind for node in graph.nodes} == {
        n.id.partition(":")[0] for n in graph.nodes
    }
    one = build_graph(spec, ["app.main"])
    assert f"bundle:{CALC}" not in {node.id for node in one.nodes}


def test_a_decision_that_only_the_architecture_cites_is_a_node_outside_every_bundle(
    tmp_path,
):
    root = two_units(tmp_path)
    edit(
        root / "regen/units/core.calc.toml", 'decisions = ["why-add"]', "decisions = []"
    )
    edit(
        root / "regen/units/app.main.toml", 'decisions = ["why-add"]', "decisions = []"
    )
    edit(root / "regen/architecture.toml", "decisions = []", 'decisions = ["why-add"]')
    spec = load_spec(root)
    assert "decision:why-add" not in unit_nodes(spec, CALC)
    graph = build_graph(spec)
    assert Edge("architecture", "decision:why-add", "cites") in graph.edges
    assert not [
        e
        for e in graph.edges
        if e.target == "decision:why-add" and e.kind == "includes"
    ]


GRAPH = Graph(
    (Node("a:x", "a", "00"), Node('b:"y"', "b", "11")),
    (Edge("a:x", 'b:"y"', "includes"),),
)


def test_the_json_form_is_pinned():
    assert GRAPH_FORMAT == 1
    assert json.loads(to_json(GRAPH)) == {
        "format": 1,
        "nodes": [
            {"id": "a:x", "kind": "a", "sha256": "00"},
            {"id": 'b:"y"', "kind": "b", "sha256": "11"},
        ],
        "edges": [{"source": "a:x", "target": 'b:"y"', "kind": "includes"}],
    }
    assert to_json(GRAPH).endswith("}\n")


def test_the_dot_and_mermaid_forms_are_pinned():
    assert to_dot(GRAPH) == (
        "digraph regen {\n"
        "  rankdir=LR;\n"
        '  "a:x" [label="a:x"];\n'
        '  "b:\\"y\\"" [label="b:\\"y\\""];\n'
        '  "a:x" -> "b:\\"y\\"" [label="includes"];\n'
        "}\n"
    )
    assert to_mermaid(GRAPH) == (
        "flowchart LR\n"
        '  n0["a:x"]\n'
        '  n1["b:#quot;y#quot;"]\n'
        "  n0 -->|includes| n1\n"
    )


def test_recorded_nodes_skips_a_run_with_the_contract_bundle(tmp_path):
    root = two_units(tmp_path)
    spec = load_spec(root)
    run_record(root, "a", "2026-01-01T00:00:00Z", {"a:x": "1"})
    run_record(root, "b", "2026-01-02T00:00:00Z", {"a:x": "2"})
    path = root / "regen/runs/b/run.toml"
    text = path.read_text(encoding="utf-8")
    path.write_text(text.replace("[inputs]\n", '[inputs]\nbundle = "contract"\n'))
    assert recorded_nodes(spec) == {CALC: ("regen/runs/a/run.toml", {"a:x": "1"})}


def test_recorded_nodes_skips_the_rebuild_of_a_planned_change(tmp_path):
    root = two_units(tmp_path)
    spec = load_spec(root)
    run_record(root, "a", "2026-01-01T00:00:00Z", {"a:x": "1"})
    run_record(root, "study/change/c/b", "2026-01-02T00:00:00Z", {"a:x": "2"})
    assert recorded_nodes(spec) == {CALC: ("regen/runs/a/run.toml", {"a:x": "1"})}
