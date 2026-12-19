# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""``babregen why UNIT [--since RUN] [--bundle [--section HEADING] [-o FILE]]``.

The nodes behind the bundle of one unit, or with ``--bundle`` the bundle itself.
"""

from __future__ import annotations

import argparse
import tomllib
from pathlib import Path

from babregen._tools import ConfigurationError
from babregen.commands import add_command, position
from babregen.commands._output import write_file
from babregen.context import build_context, bundle_section
from babregen.graph import changed_nodes, recorded_nodes, unit_nodes
from babregen.spec import RegenSpec, resolve_unit

__all__ = ["register"]


def _nodes_of_run(path: Path) -> dict[str, str]:
    """The node hashes of the run record `path` (a ``run.toml`` or its directory)."""
    file = path / "run.toml" if path.is_dir() else path
    try:
        data = tomllib.loads(file.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise ConfigurationError(
            f"{file}: cannot read the run record ({exc})"
        ) from None
    inputs = data.get("inputs")
    ids = inputs.get("nodes") if isinstance(inputs, dict) else None
    digests = inputs.get("nodes_sha256") if isinstance(inputs, dict) else None
    if not (
        isinstance(ids, list) and isinstance(digests, list) and len(ids) == len(digests)
    ):
        version = data.get("babregen_version", "an unknown version")
        raise ConfigurationError(
            f"{file}: the run record has no node hashes; it was written by babregen "
            f"{version}, and node hashes are written from 0.24.0 on"
        )
    return dict(zip(ids, digests, strict=True))


def _run(args: argparse.Namespace, spec: RegenSpec) -> int:
    if args.output and not args.bundle:
        raise ConfigurationError("-o/--output needs --bundle")
    if args.section and not args.bundle:
        raise ConfigurationError("--section needs --bundle")
    if args.bundle:
        bundle = build_context(spec, args.unit)
        if args.section:
            try:
                bundle = "".join(bundle_section(bundle, head) for head in args.section)
            except ValueError as exc:
                raise ConfigurationError(str(exc)) from None
        if args.output:
            write_file(args.output, bundle)
            print(f"wrote {args.output}")
        else:
            print(bundle, end="")
        return 0
    unit = resolve_unit(spec, args.unit)
    current = unit_nodes(spec, unit.name)
    recorded: dict[str, str] | None = None
    source = ""
    if args.since:
        recorded, source = _nodes_of_run(args.since), str(args.since)
    else:
        newest = recorded_nodes(spec).get(unit.name)
        if newest is not None:
            source, recorded = newest
    state = dict(changed_nodes(recorded, current)) if recorded is not None else {}
    print(f"{unit.name}: {len(current)} nodes")
    if recorded is None:
        print("compared with: no run with node hashes")
    else:
        print(f"compared with: {source}")
    width = max(len(node) for node in current)
    for node, digest in current.items():
        mark = state.get(node, "same" if recorded is not None else "")
        print(f"  {node:<{width}}  {digest[:12]}  {mark}".rstrip())
    for node, what in state.items():
        if what == "removed":
            print(f"  {node:<{width}}  {'-':<12}  removed")
    seen = [
        e
        for e in spec.evidence.values()
        if e.unit == unit.name and e.status == "observed"
    ]
    if seen:
        # An observation is no node: it is no part of the bundle and has no hash.
        print(f"open observations (no part of the bundle): {len(seen)}")
        for entry in sorted(seen, key=lambda e: e.id):
            # "-" stands for an observation that no intent item states.
            item = entry.intent or "-"
            print(f"  {item}  {entry.date.isoformat()}  {entry.statement}")
    drafts = sorted(
        (p for p in spec.suggestions.values() if p.unit == unit.name),
        key=lambda p: p.id,
    )
    began = [p for p in drafts if p.status == "accepted"]
    if began:
        print(f"intent items that began as a suggestion: {len(began)}")
        for entry in began:
            print(f"  {entry.became}  {entry.id}  {entry.origin}")
    waiting = [p for p in drafts if p.status == "suggested"]
    if waiting:
        # A suggestion is no node: it is no part of the bundle and has no hash.
        print(f"open suggestions (no part of the bundle): {len(waiting)}")
        for entry in waiting:
            print(f"  {entry.id}  {entry.date.isoformat()}  {entry.invariant}")
    return 0


@position(25)
def register(sub: argparse._SubParsersAction) -> None:
    """Add the ``why`` command."""
    command = add_command(
        sub,
        "why",
        _run,
        help="the nodes behind the bundle of one unit, and which changed since a run",
    )
    command.add_argument("unit", help="unit name or unique suffix, e.g. core.calc")
    command.add_argument(
        "--since",
        type=Path,
        default=None,
        metavar="RUN",
        help="a run directory or its run.toml (default: the newest run of the unit)",
    )
    command.add_argument(
        "--bundle",
        action="store_true",
        help="print the regeneration bundle of the unit, the text that the nodes form, "
        "in place of the list of nodes",
    )
    command.add_argument(
        "--section",
        action="append",
        default=[],
        metavar="HEADING",
        help="with --bundle: print only the section whose heading line starts with "
        "HEADING, up to the next heading; may be given several times",
    )
    command.add_argument(
        "-o",
        "--output",
        type=Path,
        default=None,
        metavar="FILE",
        help="with --bundle: write the bundle to FILE instead of stdout",
    )
