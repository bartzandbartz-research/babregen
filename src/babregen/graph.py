# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The record graph: the nodes behind a bundle, their hashes, and what is out of date.

The graph is derived from the records and files of a project. Nothing is stored: a node
is a part of the bundle of a unit (`babregen.context.bundle_parts`), the bundle itself,
or the module of the unit, and its hash is the SHA-256 of its text. A run records the
hashes of the nodes it was given, so a later reader can name the node that changed.
"""

from __future__ import annotations

import hashlib
import json
import tomllib
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from graphlib import CycleError, TopologicalSorter

from babregen.context import build_context, bundle_parts, decision_lines
from babregen.spec import RegenSpec, resolve_unit

__all__ = [
    "GRAPH_FORMAT",
    "Edge",
    "Graph",
    "Node",
    "Stale",
    "build_graph",
    "changed_nodes",
    "of_a_change",
    "recorded_nodes",
    "regeneration_order",
    "stale_units",
    "to_dot",
    "to_json",
    "to_mermaid",
    "unit_nodes",
]

GRAPH_FORMAT = 1
"""The number of the JSON form that `to_json` writes."""


@dataclass(frozen=True)
class Node:
    """One node of the record graph.

    Attributes:
        id: The name of the node, ``<kind>:<name>`` (``decision:one-acceptance-rule``).
        kind: The part of the name before the first colon.
        sha256: The SHA-256 of the text of the node, as hex.
    """

    id: str
    kind: str
    sha256: str


@dataclass(frozen=True)
class Edge:
    """One edge of the record graph, from a node to a node it is built from or cites.

    Attributes:
        source: The id of the node that uses the other.
        target: The id of the node that is used.
        kind: ``includes`` (a bundle and one of its parts), ``cites`` (an intent item or
            the architecture and a decision), ``replaces`` (a bundle and the module that
            a candidate replaces) or ``contract-of`` (the contract of a dependency and
            the bundle of the unit that owns the module).
    """

    source: str
    target: str
    kind: str


@dataclass(frozen=True)
class Graph:
    """The record graph of a project or of some of its units.

    Attributes:
        nodes: The nodes, sorted by id.
        edges: The edges, sorted by source, target and kind.
    """

    nodes: tuple[Node, ...]
    edges: tuple[Edge, ...]


@dataclass(frozen=True)
class Stale:
    """What changed for one unit since the hashes that a run recorded.

    Attributes:
        unit: The name of the unit.
        changes: Pairs ``(node id, state)``; the state is ``changed``, ``added`` (the
            node is new) or ``removed`` (the run had it, the project does not).
    """

    unit: str
    changes: tuple[tuple[str, str], ...]


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def unit_nodes(spec: RegenSpec, name: str) -> dict[str, str]:
    """The hash of every node of one unit, by node id.

    The nodes are the parts of the bundle, the bundle itself (``bundle:<unit>``) and the
    module of the unit (``module:<path>``, the bytes of the file, absent when the file
    does not exist). The order is the order of the bundle, then bundle and module.

    Args:
        spec: The loaded spec.
        name: Dotted module name, or its unique suffix.

    Returns:
        dict[str, str]: Node id to SHA-256.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import load_spec, make_sample_repo
        from babregen.graph import unit_nodes

        with TemporaryDirectory() as tmp:
            spec = load_spec(make_sample_repo(Path(tmp) / "demo"))
            for node in unit_nodes(spec, "core.calc"):
                print(node)
        ```
    """
    unit = resolve_unit(spec, name)
    nodes: dict[str, str] = {}
    for part in bundle_parts(spec, unit.name):
        if part.node:
            nodes[part.node] = _sha("\n".join(part.lines))
    nodes[f"bundle:{unit.name}"] = _sha(build_context(spec, unit.name))
    module = spec.root / unit.path
    if module.is_file():
        nodes[f"module:{unit.path}"] = hashlib.sha256(module.read_bytes()).hexdigest()
    return nodes


def _kind(node: str) -> str:
    return node.partition(":")[0]


def build_graph(spec: RegenSpec, names: Iterable[str] | None = None) -> Graph:
    """The record graph of the given units, or of every unit.

    A node that several units share (a decision, the conventions, the contract of a
    dependency) appears once. A decision that only the architecture cites is a node as
    well, with an edge from ``architecture``; it is in no bundle.

    Args:
        spec: The loaded spec.
        names: Unit names or unique suffixes; every unit when None.

    Returns:
        Graph: Nodes and edges, sorted.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import load_spec, make_sample_repo
        from babregen.graph import build_graph

        with TemporaryDirectory() as tmp:
            spec = load_spec(make_sample_repo(Path(tmp) / "demo"))
            graph = build_graph(spec)
            print(len(graph.nodes), len(graph.edges))
        ```
    """
    units = (
        sorted(spec.units)
        if names is None
        else [resolve_unit(spec, n).name for n in names]
    )
    hashes: dict[str, str] = {}
    edges: set[Edge] = set()
    for name in units:
        unit = spec.units[name]
        bundle = f"bundle:{name}"
        for node, digest in unit_nodes(spec, name).items():
            hashes[node] = digest
            if node == bundle:
                continue
            kind = "replaces" if _kind(node) == "module" else "includes"
            edges.add(Edge(bundle, node, kind))
            if _kind(node) == "dependency":
                entry = node.partition(":")[2]
                owner = entry if entry in spec.units else entry.rpartition(".")[0]
                if owner in spec.units:
                    edges.add(Edge(node, f"bundle:{owner}", "contract-of"))
        for item in unit.intent:
            for key in item.decisions:
                if key in spec.decisions:
                    edges.add(
                        Edge(f"intent:{name}#{item.id}", f"decision:{key}", "cites")
                    )
    cited = [k for k in spec.architecture.decisions if k in spec.decisions]
    if cited:
        for key in cited:
            node = f"decision:{key}"
            hashes.setdefault(node, _sha(_decision_text(spec, key)))
            edges.add(Edge("architecture", node, "cites"))
        hashes["architecture"] = _sha("\n".join(sorted(cited)))
    nodes = tuple(Node(n, _kind(n), hashes[n]) for n in sorted(hashes))
    present = {n.id for n in nodes}
    kept = sorted(
        (e for e in edges if e.source in present and e.target in present),
        key=lambda e: (e.source, e.target, e.kind),
    )
    return Graph(nodes, tuple(kept))


def _decision_text(spec: RegenSpec, key: str) -> str:
    return "\n".join(decision_lines(spec.decisions[key]))


def changed_nodes(
    recorded: Mapping[str, str], current: Mapping[str, str]
) -> tuple[tuple[str, str], ...]:
    """The nodes whose hash differs between two tables of node hashes.

    The bundle node is left out when a part explains the difference: it changes
    whenever a part changes, and naming it then says nothing.

    Args:
        recorded: Node id to SHA-256, as a run recorded it.
        current: Node id to SHA-256, as `unit_nodes` gives it now.

    Returns:
        tuple[tuple[str, str], ...]: Pairs of node id and ``changed``, ``added`` or
        ``removed``, sorted by id.

    Examples:
        ```{python}
        from babregen.graph import changed_nodes

        print(changed_nodes({"a:x": "1", "b:y": "2"}, {"a:x": "1", "b:y": "3", "c:z": "4"}))
        ```
    """
    found: list[tuple[str, str]] = []
    for node in sorted(set(recorded) | set(current)):
        if node not in current:
            found.append((node, "removed"))
        elif node not in recorded:
            found.append((node, "added"))
        elif recorded[node] != current[node]:
            found.append((node, "changed"))
    parts = [f for f in found if _kind(f[0]) not in ("bundle", "module")]
    if parts:
        found = [f for f in found if _kind(f[0]) != "bundle"]
    return tuple(found)


def of_a_change(rel: str) -> bool:
    """Whether the run record `rel` is the rebuild of a planned change of a study.

    Such a run judged a changed copy of the project, not the branch, so it is no run of
    the unit as the records state it.

    Args:
        rel: The path of the record relative to the project root.

    Returns:
        bool: True for ``regen/runs/<study>/change/...``.

    Examples:
        ```{python}
        from babregen.graph import of_a_change

        print(of_a_change("regen/runs/study/change/2-unit/calc-try1/run.toml"))
        ```
    """
    return rel.split("/")[3:4] == ["change"]


def recorded_nodes(spec: RegenSpec) -> dict[str, tuple[str, dict[str, str]]]:
    """The node hashes that the newest run of each unit recorded.

    Every ``run.toml`` below ``regen/runs/`` is read. A run counts when its ``status``
    is ``completed`` and its table ``inputs`` has the lists ``nodes`` and
    ``nodes_sha256`` of the same length. The newest run of a unit is the one with the
    greatest ``started``; equal times go by path. A file that does not parse is skipped:
    ``babregen check`` reports it.

    Args:
        spec: The loaded spec.

    Returns:
        dict[str, tuple[str, dict[str, str]]]: Unit name to the path of the run record,
        relative to the root, and its node hashes by node id.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import load_spec, make_sample_repo
        from babregen.graph import recorded_nodes

        with TemporaryDirectory() as tmp:
            spec = load_spec(make_sample_repo(Path(tmp) / "demo"))
            print(recorded_nodes(spec))
        ```
    """
    by_stem = {unit.source.stem: name for name, unit in spec.units.items()}
    newest: dict[str, tuple[str, str, dict[str, str]]] = {}
    runs = spec.root / "regen" / "runs"
    if not runs.is_dir():
        return {}
    for path in sorted(runs.rglob("run.toml")):
        try:
            data = tomllib.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
            continue
        inputs = data.get("inputs")
        name = by_stem.get(str(data.get("unit")))
        if (
            name is None
            or data.get("status") != "completed"
            or not isinstance(inputs, dict)
            or inputs.get("bundle", "full") != "full"
        ):
            continue
        ids, digests = inputs.get("nodes"), inputs.get("nodes_sha256")
        if not (
            isinstance(ids, list)
            and isinstance(digests, list)
            and len(ids) == len(digests)
            and all(isinstance(v, str) for v in ids + digests)
        ):
            continue
        started = data.get("started")
        key = started if isinstance(started, str) else ""
        rel = path.relative_to(spec.root).as_posix()
        if of_a_change(rel):
            continue
        if name not in newest or (key, rel) >= newest[name][:2]:
            newest[name] = (key, rel, dict(zip(ids, digests, strict=True)))
    return {name: (rel, nodes) for name, (_, rel, nodes) in sorted(newest.items())}


def stale_units(
    spec: RegenSpec, recorded: Mapping[str, Mapping[str, str]]
) -> tuple[Stale, ...]:
    """The units whose nodes differ from the hashes that their newest run recorded.

    A unit without an entry in `recorded` has no run to compare with and is not listed.
    A change inside the body of a dependency changes no node of the dependent unit,
    because the bundle holds the contract of a dependency and not its body.

    Args:
        spec: The loaded spec.
        recorded: Unit name to the table ``[nodes]`` of its newest run.

    Returns:
        tuple[Stale, ...]: One entry for each unit with a difference, sorted by name.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import load_spec, make_sample_repo
        from babregen.graph import stale_units, unit_nodes

        with TemporaryDirectory() as tmp:
            spec = load_spec(make_sample_repo(Path(tmp) / "demo"))
            then = dict(unit_nodes(spec, "core.calc"))
            then["conventions"] = "0" * 64
            for stale in stale_units(spec, {"core.calc": then}):
                print(stale.unit, stale.changes)
        ```
    """
    found = []
    for name in sorted(recorded):
        if name not in spec.units:
            continue
        changes = changed_nodes(recorded[name], unit_nodes(spec, name))
        if changes:
            found.append(Stale(name, changes))
    return tuple(found)


def regeneration_order(
    spec: RegenSpec, names: Iterable[str] | None = None
) -> list[str]:
    """The given units in an order in which every unit comes after the units it imports.

    The order follows ``depends_on``: an entry that names a unit, or a name of a unit,
    puts that unit first. Units with no order between them are sorted by name, so the
    result is the same on every call. Units that import each other in a cycle have no
    such order; they come last, sorted by name.

    Args:
        spec: The loaded spec.
        names: Unit names or unique suffixes; every unit when None.

    Returns:
        list[str]: Unit names.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import load_spec, make_sample_repo
        from babregen.graph import regeneration_order

        with TemporaryDirectory() as tmp:
            spec = load_spec(make_sample_repo(Path(tmp) / "demo"))
            print(regeneration_order(spec))
        ```
    """
    wanted = (
        set(spec.units)
        if names is None
        else {resolve_unit(spec, n).name for n in names}
    )
    needs: dict[str, set[str]] = {}
    for name in sorted(wanted):
        needs[name] = set()
        for entry in spec.units[name].depends_on:
            owner = entry if entry in spec.units else entry.rpartition(".")[0]
            if owner in wanted and owner != name:
                needs[name].add(owner)
    order: list[str] = []
    sorter = TopologicalSorter(needs)
    try:
        sorter.prepare()
    except CycleError:
        pass
    # A sorter that found a cycle still hands out every node outside the cycle.
    try:
        while sorter.is_active():
            ready = sorted(sorter.get_ready())
            if not ready:
                break
            order += ready
            sorter.done(*ready)
    except ValueError:
        pass
    return order + sorted(wanted - set(order))


def to_json(graph: Graph) -> str:
    """The graph as a JSON document with the keys ``format``, ``nodes`` and ``edges``.

    Args:
        graph: The graph.

    Returns:
        str: JSON, indented, with a final newline. The same graph gives the same bytes.

    Examples:
        ```{python}
        from babregen.graph import Edge, Graph, Node, to_json

        graph = Graph((Node("a:x", "a", "00"), Node("b:y", "b", "11")), (Edge("a:x", "b:y", "includes"),))
        print(to_json(graph))
        ```
    """
    data = {
        "format": GRAPH_FORMAT,
        "nodes": [
            {"id": n.id, "kind": n.kind, "sha256": n.sha256} for n in graph.nodes
        ],
        "edges": [
            {"source": e.source, "target": e.target, "kind": e.kind}
            for e in graph.edges
        ],
    }
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def _quoted(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def to_dot(graph: Graph) -> str:
    """The graph in the DOT language of Graphviz.

    Args:
        graph: The graph.

    Returns:
        str: A ``digraph`` with one line for each node and each edge.

    Examples:
        ```{python}
        from babregen.graph import Edge, Graph, Node, to_dot

        graph = Graph((Node("a:x", "a", "00"), Node("b:y", "b", "11")), (Edge("a:x", "b:y", "includes"),))
        print(to_dot(graph))
        ```
    """
    lines = ["digraph regen {", "  rankdir=LR;"]
    lines += [f"  {_quoted(n.id)} [label={_quoted(n.id)}];" for n in graph.nodes]
    lines += [
        f"  {_quoted(e.source)} -> {_quoted(e.target)} [label={_quoted(e.kind)}];"
        for e in graph.edges
    ]
    return "\n".join(lines + ["}"]) + "\n"


def to_mermaid(graph: Graph) -> str:
    """The graph as a Mermaid flowchart.

    Args:
        graph: The graph.

    Returns:
        str: A ``flowchart LR`` with numbered node names and the ids as labels.

    Examples:
        ```{python}
        from babregen.graph import Edge, Graph, Node, to_mermaid

        graph = Graph((Node("a:x", "a", "00"), Node("b:y", "b", "11")), (Edge("a:x", "b:y", "includes"),))
        print(to_mermaid(graph))
        ```
    """
    number = {n.id: f"n{i}" for i, n in enumerate(graph.nodes)}
    lines = ["flowchart LR"]
    for n in graph.nodes:
        label = n.id.replace('"', "#quot;")
        lines.append(f'  {number[n.id]}["{label}"]')
    lines += [
        f"  {number[e.source]} -->|{e.kind}| {number[e.target]}" for e in graph.edges
    ]
    return "\n".join(lines) + "\n"
