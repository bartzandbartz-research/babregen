# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The checks: architecture, units, decisions and runs against the source tree.

Each check returns `Finding` objects. A finding has a stable ID whose prefix names the
primitive it guards (``INTENT``, ``COMPILE``, ``EVAL``, ``PROV``, ``PACE``, ``DELETE``,
``COMPACT``) and a level; `CHECKS` is the one table of IDs, levels and conditions. The IDs,
their levels and the rendered line format are a stability contract: archived runs and
release scripts depend on them.
"""

from __future__ import annotations

import hashlib
import re
import tomllib
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from functools import partial
from pathlib import Path

import babregen._git as _git  # noqa: PLR0402 - the check reads "from babregen import" as the root package
from babregen._tools import ConfigurationError, ExternalToolError
from babregen.context import build_context, dependency_stubs
from babregen.graph import changed_nodes, unit_nodes
from babregen.scan import (
    defined_evaluations,
    imports_with_lines,
    is_regen_marked,
    module_name,
    parse_file,
    spec_importers,
    top_level_names,
    used_names,
)
from babregen.spec import (
    EVIDENCE_PREFIXES,
    FIELDS,
    PACES,
    Decision,
    RegenSpec,
    SpecError,
    Unit,
    hint,
    locate,
    locate_name,
    module_path,
    similar,
)

__all__ = [
    "Finding",
    "check_architecture",
    "check_decisions",
    "check_evidence",
    "check_suggestions",
    "check_unit",
    "exit_code",
    "run_checks",
    "summary_line",
]

CHECKS: tuple[tuple[str, str, str], ...] = (
    ("INTENT01", "error", "a unit record declares no intent item"),
    ("INTENT02", "error", "an intent item names no evaluation"),
    ("COMPILE01", "error", "a Python file of the package does not parse"),
    (
        "COMPILE02",
        "error",
        "a subpackage imports a subpackage that `[allowed]` does not permit",
    ),
    ("COMPILE03", "error", "a subpackage of the package is missing from `[allowed]`"),
    (
        "COMPILE04",
        "error",
        "an import cycle between subpackages is not listed in `known_cycles`",
    ),
    ("COMPILE05", "error", "the module file of a unit does not exist"),
    (
        "COMPILE06",
        "error",
        "a name in `public` is not defined at the top level of the module",
    ),
    (
        "COMPILE07",
        "error",
        "the module imports a package module that is not in `depends_on`",
    ),
    (
        "COMPILE08",
        "error",
        "a `depends_on` entry names no module of the package, or a name its module does not define",
    ),
    (
        "EVAL01",
        "error",
        "an evaluation file named in `evaluations` does not exist",
    ),
    ("EVAL02", "error", "an evaluation file does not parse"),
    (
        "EVAL03",
        "error",
        "an evaluation named by an intent item is not defined in the unit's evaluation files",
    ),
    (
        "EVAL04",
        "error",
        (
            "an evaluation file is not marked `pytest.mark.regen`: no module-level "
            "`pytestmark` is, or contains, the marker, and not every test carries it "
            "as a decorator (or the file has no test)"
        ),
    ),
    (
        "EVAL05",
        "error",
        "an evaluation file imports a name of the unit that is not in `public`",
    ),
    ("PROV01", "error", "an intent item cites a decision that does not exist"),
    ("PROV02", "error", "`architecture.toml` cites a decision that does not exist"),
    ("PROV03", "error", "`file:` evidence does not exist in the repository"),
    (
        "PROV04",
        "error",
        "`commit:` evidence is not a commit of the repository (not reported when `git` is missing)",
    ),
    (
        "PROV05",
        "error",
        "evidence has a prefix other than `file:`, `commit:`, `KB:`, `url:`",
    ),
    ("PROV06", "warning", "an active decision is past `review_after`"),
    (
        "PROV07",
        "warning",
        "an intent item cites a decision whose status is not `active`",
    ),
    (
        "PROV08",
        "warning",
        "the newest archived run of the unit judged a different bundle (`bundle_sha256`)",
    ),
    (
        "PROV09",
        "warning",
        "the newest archived run of the unit replaced a different module (`module_sha256`)",
    ),
    ("PROV10", "warning", "a `run.toml` under `regen/runs/` does not parse"),
    (
        "PROV11",
        "error",
        "an evidence record names a unit or an intent item that does not exist",
    ),
    (
        "PROV12",
        "warning",
        "an observed evidence record is past `review_after`",
    ),
    (
        "PROV13",
        "error",
        "a promoted evidence record does not say what it became",
    ),
    ("PROV14", "error", "a suggestion record names a unit that does not exist"),
    (
        "PROV15",
        "error",
        "the status and `became` of a suggestion record disagree",
    ),
    (
        "PROV16",
        "error",
        "the status of an evidence record disagrees with `settled`, `reason` or `became`",
    ),
    ("PACE01", "error", "a unit record declares no `pace`"),
    ("PACE02", "error", "a unit's `pace` is not `fast`, `medium` or `slow`"),
    (
        "PACE03",
        "error",
        "`[pace]` has no policy for a pace that a unit declares",
    ),
    (
        "PACE04",
        "warning",
        "a unit lists in `depends_on` a unit (or a name of it) whose pace is faster than its own",
    ),
    (
        "DELETE01",
        "error",
        "a file depends on the unit but is not declared (consumer, `unit_tests` or `evaluations`)",
    ),
    (
        "DELETE02",
        "error",
        "a declared consumer of kind `code`, `test` or `doc` does not exist",
    ),
    (
        "DELETE03",
        "error",
        "a consumer outside `unit_tests` and `evaluations` uses a name of the unit that is not in `public`",
    ),
    ("COMPACT01", "warning", "`[allowed]` lists a subpackage that does not exist"),
    (
        "COMPACT02",
        "warning",
        "an allowed edge of `[allowed]` is not used by any import",
    ),
    ("COMPACT03", "warning", "a pair in `known_cycles` is no longer a cycle"),
    ("COMPACT04", "warning", "an entry of `depends_on` is not imported by the module"),
    (
        "COMPACT05",
        "warning",
        "a test function in an evaluation file is named by no intent item",
    ),
    (
        "COMPACT06",
        "warning",
        "an active decision is cited by no intent item and not by `architecture.toml`",
    ),
    (
        "COMPACT07",
        "warning",
        "a declared consumer of kind `code`, `test` or `doc` no longer references the unit",
    ),
)
"""Every check ID with its level and the one condition that reports it. The IDs are the
seven families named after the primitives; the table is what `docs/schema.qmd` renders and
what the evaluations of this unit pin."""

_LEVEL = {identifier: level for identifier, level, _ in CHECKS}

# slow < medium < fast: a unit that depends on a unit of a faster pace is reported (PACE04).
_PACE_RANK = {pace: rank for rank, pace in enumerate(reversed(PACES))}


@dataclass(frozen=True)
class Finding:
    """One result of a check.

    Attributes:
        level: ``"error"`` (fails the check) or ``"warning"``.
        id: Stable ID, named after a primitive, for example ``"COMPILE02"``. The levels
            and conditions are in `babregen.checks.CHECKS`.
        path: Repository-relative POSIX path of the file the finding is about: a record,
            a source file, an evaluation file or a run record.
        line: 1-based line in `path`, or None when the check cannot tell.
        message: What is wrong and, where possible, how to fix it. It names the unit
            where `path` does not.
        suggestion: A similar valid name when the finding is about a name that matches
            nothing (``EVAL03``, ``PROV01``, ``PROV02``, ``COMPILE06``, ``COMPILE08``)
            and a close one exists, else None.

    All six fields take part in equality.

    Examples:
        ```{python}
        from babregen import Finding

        finding = Finding(
            "error", "COMPILE02", "src/samplepkg/core/bad.py", 1, "forbidden import"
        )
        print(finding.format())
        ```
    """

    level: str
    id: str
    path: str
    line: int | None
    message: str
    suggestion: str | None = None

    def format(self) -> str:
        """Render the finding as one line for a terminal.

        Returns:
            str: ``{path}:{line}: {level} {id} {message}``, or
                ``{path}: {level} {id} {message}`` when `line` is None. The level is
                lower case and nothing is padded. A finding with a suggestion ends with
                ``; a similar name exists: 'X'``.

        Examples:
            ```{python}
            from babregen import Finding

            print(Finding("warning", "COMPACT04", "regen/units/u.toml", 3, "unused").format())
            print(Finding("warning", "COMPACT04", "regen/units/u.toml", None, "unused").format())
            ```
        """
        where = self.path if self.line is None else f"{self.path}:{self.line}"
        return f"{where}: {self.level} {self.id} {self.message}{hint(self.suggestion)}"


def _finding(
    id_: str,
    path: str,
    line: int | None,
    message: str,
    suggestion: str | None = None,
) -> Finding:
    """The finding of check `id_`: the level comes from `CHECKS`, so it cannot disagree."""
    return Finding(_LEVEL[id_], id_, path, line, message, suggestion)


def _table_line(path: Path, name: str) -> int | None:
    """The line of the table header ``[name]`` in a TOML file, or None if it is not unique."""
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return None
    header = re.compile(rf"[ \t]*\[{re.escape(name)}\][ \t]*(#.*)?")
    hits = [n for n, text in enumerate(lines, 1) if header.fullmatch(text)]
    return hits[0] if len(hits) == 1 else None


def _unparsable(rel: str) -> Finding:
    """The ``COMPILE01`` finding of a Python file of the package that does not parse."""
    return _finding("COMPILE01", rel, None, "file does not parse")


def _subpackage(module: str, package: str) -> str | None:
    parts = module.split(".")
    if parts[0] != package:
        return None
    return parts[1] if len(parts) > 1 else "__init__"


def check_architecture(spec: RegenSpec) -> list[Finding]:
    """Check every package import under the source directory against the allowed dependencies.

    Args:
        spec: The loaded spec.

    Returns:
        list[Finding]: ``COMPILE01`` errors for files that do not parse, ``COMPILE02`` for
            forbidden imports, ``COMPILE03`` for subpackages the architecture does not
            list, ``COMPILE04`` for import cycles not in ``known_cycles`` and ``PACE03``
            for a pace that units declare and ``[pace]`` has no policy for; ``COMPACT01``
            warnings for listed subpackages that no longer exist, ``COMPACT02`` for
            allowed edges nobody uses and ``COMPACT03`` for known cycles that have
            disappeared.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import check_architecture, load_spec, make_sample_repo

        with TemporaryDirectory() as tmp:
            root = make_sample_repo(Path(tmp) / "demo")
            spec = load_spec(root)
            print(check_architecture(spec))
            (root / "src/samplepkg/core/bad.py").write_text("from samplepkg.app import main\\n")
            for finding in check_architecture(spec):
                print(finding.format())
        ```
    """
    arch = spec.architecture
    src_root = spec.root / arch.source_dir
    package_dir = src_root / arch.package
    arch_path = arch.source.relative_to(spec.root).as_posix()
    findings: list[Finding] = []
    used: dict[str, set[str]] = {}
    for path in sorted(package_dir.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        where = path.relative_to(spec.root).as_posix()
        tree = parse_file(path)
        if tree is None:
            findings.append(_unparsable(where))
            continue
        module = module_name(path, src_root)
        own = _subpackage(module, arch.package)
        if own is None:
            continue
        if own not in arch.allowed:
            findings.append(
                _finding(
                    "COMPILE03",
                    where,
                    None,
                    f"subpackage '{own}' is not listed in [allowed] of architecture.toml",
                )
            )
            continue
        used.setdefault(own, set())
        for target, _names, line in imports_with_lines(
            tree, module, path.name == "__init__.py"
        ):
            other = _subpackage(target, arch.package)
            if other is None or other == own:
                continue
            used[own].add(other)
            if other not in arch.allowed[own]:
                findings.append(
                    _finding(
                        "COMPILE02",
                        where,
                        line,
                        f"'{own}' imports '{target}', but architecture.toml allows only {list(arch.allowed[own])}",
                    )
                )
    for pace in PACES:
        declaring = sorted(u.name for u in spec.units.values() if u.pace == pace)
        if declaring and not arch.pace_policy.get(pace):
            findings.append(
                _finding(
                    "PACE03",
                    arch_path,
                    _table_line(arch.source, "pace"),
                    f"[pace] has no policy for '{pace}', which {', '.join(declaring)} "
                    f"{'declares' if len(declaring) == 1 else 'declare'}",
                )
            )
    for sub, targets in arch.allowed.items():
        if sub not in used:
            findings.append(
                _finding(
                    "COMPACT01",
                    arch_path,
                    locate(arch.source, sub),
                    f"'{sub}' is listed but not found",
                )
            )
            continue
        for target in sorted(set(targets) - used[sub]):
            findings.append(
                _finding(
                    "COMPACT02",
                    arch_path,
                    locate(arch.source, sub),
                    f"allowed edge {sub} -> {target} is unused",
                )
            )
    cycles = _cycles(used)
    for pair in sorted(cycles - set(arch.known_cycles)):
        findings.append(
            _finding(
                "COMPILE04",
                arch_path,
                locate(arch.source, pair[0]),
                f"new import cycle between '{pair[0]}' and '{pair[1]}' (not in known_cycles)",
            )
        )
    for pair in sorted(set(arch.known_cycles) - cycles):
        findings.append(
            _finding(
                "COMPACT03",
                arch_path,
                locate(arch.source, "known_cycles"),
                f"known cycle {pair[0]} <-> {pair[1]} is gone: remove it from known_cycles",
            )
        )
    return findings


def _cycles(edges: dict[str, set[str]]) -> set[tuple[str, str]]:
    """Every pair of distinct subpackages that can reach each other through imports."""

    def reach(start: str) -> set[str]:
        seen: set[str] = set()
        stack = [start]
        while stack:
            for nxt in edges.get(stack.pop(), ()):
                if nxt not in seen:
                    seen.add(nxt)
                    stack.append(nxt)
        return seen

    reachable = {node: reach(node) for node in edges}
    return {
        (a, b)
        for a in edges
        for b in reachable[a]
        if a < b and b in reachable and a in reachable[b]
    }


def _declared_refs(unit: Unit) -> set[str]:
    return (
        {c.ref for c in unit.consumers} | set(unit.evaluations) | set(unit.unit_tests)
    )


# Keys of a unit record that stand above its [[intent]] and [[consumers]] tables.
_UNIT_TOP_KEYS = frozenset(f.key for f in FIELDS["unit"] if f.kind != "tables")

_OLDEST = datetime.min.replace(tzinfo=UTC)

# One parsed run.toml: its repository-relative path and its data.
_Run = tuple[str, dict]


def _read_runs(root: Path) -> tuple[list[_Run], list[tuple[str, str]]]:
    """Parse every ``run.toml`` under ``regen/runs/`` once.

    Returns:
        The parsed runs, and the files that do not parse with the reason. Neither list
        is attributed to a unit here: a run names its unit in its data, and a file that
        cannot be parsed names nothing.
    """
    runs = root / "regen" / "runs"
    parsed: list[_Run] = []
    unreadable: list[tuple[str, str]] = []
    if not runs.is_dir():
        return parsed, unreadable
    for path in sorted(runs.rglob("run.toml")):
        rel = path.relative_to(root).as_posix()
        try:
            parsed.append((rel, tomllib.loads(path.read_text(encoding="utf-8"))))
        except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
            unreadable.append((rel, str(exc)))
    return parsed, unreadable


def _toml_error_line(reason: str) -> int | None:
    """The line of a ``tomllib`` error, from its message (``... (at line 2, column 5)``)."""
    found = re.search(r"\(at line (\d+)", reason)
    return int(found[1]) if found else None


def _started(data: dict) -> datetime | None:
    """``started`` of a run record as a UTC time, or None when it is not readable.

    A run record is read as babregen writes it: ``started`` is the string
    ``YYYY-MM-DDTHH:MM:SSZ``. Any other value or spelling is not read.
    """
    value = data.get("started")
    if not isinstance(value, str):
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
    except ValueError:
        return None


def _latest_run(runs: list[_Run], unit: Unit) -> _Run | None:
    """The newest run of `unit` that judged it against a hash, by its ``started`` field.

    A run belongs to the unit whose record stem equals its ``unit`` value (``core.calc``).
    A run is read only as babregen writes it: ``status`` is ``completed`` (an aborted run,
    or a record without a ``status``, is ignored), ``inputs`` is a table with a
    ``bundle_sha256`` or a ``module_sha256`` string (a canary has none), its bundle is
    the full one (a run with the contract bundle says nothing about the records) and
    ``started`` is
    ``YYYY-MM-DDTHH:MM:SSZ`` (a run without a readable ``started`` is the oldest).
    """
    candidates = []
    for run in runs:
        data = run[1]
        inputs = data.get("inputs")
        if (
            data.get("unit") == unit.source.stem
            and data.get("status") == "completed"
            and isinstance(inputs, dict)
            and inputs.get("bundle", "full") == "full"
            and (
                isinstance(inputs.get("bundle_sha256"), str)
                or isinstance(inputs.get("module_sha256"), str)
            )
        ):
            candidates.append(run)
    # A run without a readable `started` is the oldest; equal times go by path, and a
    # later path is a later run (the directories begin with their date).
    return max(
        candidates, key=lambda run: (_started(run[1]) or _OLDEST, run[0]), default=None
    )


def _changed_parts(spec: RegenSpec, unit: Unit, inputs: dict) -> str:
    """The nodes of the bundle that differ from those the run recorded, as a clause.

    Empty for a run that recorded no nodes (a run made before 0.24.0).
    """
    ids, digests = inputs.get("nodes"), inputs.get("nodes_sha256")
    if not (
        isinstance(ids, list)
        and isinstance(digests, list)
        and len(ids) == len(digests)
        and ids
    ):
        return ""
    recorded = dict(zip(ids, digests, strict=True))
    changes = [
        f"{node} ({state})"
        for node, state in changed_nodes(recorded, unit_nodes(spec, unit.name))
        if not node.startswith(("module:", "bundle:"))
    ]
    return f" (differs in: {', '.join(changes)})" if changes else ""


def _stale_run(spec: RegenSpec, unit: Unit, runs: list[_Run]) -> list[Finding]:
    """``PROV08`` and ``PROV09`` when the newest archived run judged another bundle or module.

    A run records the SHA-256 of the bundle it was given (``bundle_sha256``) and of the
    module it replaced (``module_sha256``). A verdict is bound
    to those hashes: once the records or the module change, the run is evidence of its
    day only, and the unit has to be regenerated again before its verdict can be cited.
    """
    run = _latest_run(runs, unit)
    if run is None:
        return []
    rel, data = run
    inputs = data["inputs"]
    when = _started(data)
    raw = data.get("started")
    started = (
        "an unknown date"
        if when is None
        else raw if isinstance(raw, str) else when.isoformat()
    )
    findings = []
    bundle_hash = inputs.get("bundle_sha256")
    if isinstance(bundle_hash, str):
        try:
            current = hashlib.sha256(
                build_context(spec, unit.name).encode("utf-8")
            ).hexdigest()
        except (OSError, SyntaxError, SpecError):
            # An evaluation file is missing (EVAL01), a dependency does not parse
            # (COMPILE01) or a `depends_on` entry names nothing (COMPILE08): the finding
            # of that cause reports it, not this run.
            current = bundle_hash
        if bundle_hash != current:
            findings.append(
                _finding(
                    "PROV08",
                    rel,
                    locate(spec.root / rel, "bundle_sha256"),
                    f"{unit.name}: the newest archived run (started {started}) judged a "
                    "different bundle: its verdict is evidence of that day only"
                    + _changed_parts(spec, unit, inputs),
                )
            )
    module_hash = inputs.get("module_sha256")
    impl = spec.root / unit.path
    if (
        isinstance(module_hash, str)
        and impl.is_file()
        and module_hash != hashlib.sha256(impl.read_bytes()).hexdigest()
    ):
        findings.append(
            _finding(
                "PROV09",
                rel,
                locate(spec.root / rel, "module_sha256"),
                f"{unit.name}: the newest archived run (started {started}) replaced a "
                "different module: its verdict is evidence of that day only",
            )
        )
    return findings


def _is_submodule(spec: RegenSpec, unit: Unit, name: str) -> bool:
    """Whether `name` is a module file or package below the package that `unit` is."""
    base = spec.root / spec.architecture.source_dir / Path(*unit.name.split("."))
    return (base / f"{name}.py").is_file() or (base / name / "__init__.py").is_file()


def check_unit(spec: RegenSpec, unit: Unit) -> list[Finding]:
    """Check one unit against its implementation, its evaluations and its consumers.

    Args:
        spec: The loaded spec.
        unit: The unit to check.

    Returns:
        list[Finding]: ``INTENT01``/``INTENT02`` (intent), ``PACE01``, ``PACE02`` and
            ``PACE04`` (pace), ``COMPILE01`` and ``COMPILE05``–``COMPILE08`` (implementation,
            contract and dependencies), ``EVAL01``–``EVAL05`` (evaluations), ``PROV01``/``PROV07``
            (decisions the intent cites), ``DELETE01``–``DELETE03`` (consumers), plus
            the warnings ``COMPACT04``, ``COMPACT05``, ``COMPACT07``, and ``PROV08``/
            ``PROV09`` when the newest archived run under ``regen/runs/`` judged another
            bundle or module than the current one. ``INTENT02`` and ``EVAL03`` read the
            evaluations from `babregen.scan.defined_evaluations`, the definition that
            ``babregen check --measures`` uses for coverage. A module that is missing
            (``COMPILE05``) or does not parse (``COMPILE01``, which `check_architecture`
            reports too) ends the check of the unit after the checks of its record (pace,
            intent, coverage).

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import check_unit, load_spec, make_sample_repo

        with TemporaryDirectory() as tmp:
            root = make_sample_repo(Path(tmp) / "demo")
            spec = load_spec(root)
            unit = spec.units["samplepkg.core.calc"]
            print(check_unit(spec, unit))
            (root / "scripts").mkdir()
            (root / "scripts/use_it.py").write_text("from samplepkg.core import calc\\n")
            for finding in check_unit(spec, unit):
                print(finding.format())
        ```
    """
    return _check_unit(spec, unit, _read_runs(spec.root)[0])


def _wrong_name(
    declared_at: Callable[..., Finding],
    id_: str,
    message: str,
    in_array: tuple[str, str, str],
    fallback: tuple[str, str],
    suggestion: str | None,
) -> Finding:
    """A finding about a name inside an array of an intent item, at the line of the name.

    When the name cannot be found the finding stays at `fallback`, the key and value of
    the item's ``id`` line.
    """
    key, name, item_id = in_array
    found = declared_at(
        id_, message, key, name=name, item_id=item_id, suggestion=suggestion
    )
    if found.line is not None:
        return found
    return declared_at(id_, message, *fallback, suggestion=suggestion)


def _modules_of(spec: RegenSpec) -> list[str]:
    """The dotted names of the modules of the package, from the files under its directory."""
    src = spec.root / spec.architecture.source_dir
    package = src / spec.architecture.package
    return sorted(module_name(path, src) for path in package.rglob("*.py"))


def _similar_dependency(spec: RegenSpec, entry: str) -> str | None:
    """The `depends_on` entry that a wrong one most likely meant, or None.

    When the module part of a ``module.name`` entry exists, a top-level name of that
    module close to the name; when it does not, a module of the package close to it, with
    the name kept; otherwise a module of the package close to the whole entry.
    """
    modules = _modules_of(spec)
    module, _, name = entry.rpartition(".")
    if module in modules:
        path = spec.root / module_path(
            spec.root, spec.architecture.source_dir, spec.architecture.package, module
        )
        tree = parse_file(path)
        close = similar(name, top_level_names(tree)) if tree is not None else None
        if close:
            return f"{module}.{close}"
        return similar(entry, set(modules) - {module})
    close = similar(module, modules)
    if close and module:
        return f"{close}.{name}"
    return similar(entry, modules)


def _check_unit(spec: RegenSpec, unit: Unit, runs: list[_Run]) -> list[Finding]:
    root = spec.root
    findings: list[Finding] = []
    impl = root / unit.path
    toml = unit.source.relative_to(root).as_posix()

    def declared_at(
        id_: str,
        message: str,
        key: str,
        value: str | None = None,
        *,
        name: str | None = None,
        item_id: str | None = None,
        suggestion: str | None = None,
    ) -> Finding:
        """A finding about the unit record, placed at the line of `key`.

        With `name` the finding is about a name inside the array of `key` (of the intent
        item `item_id`, when given) and is placed at the line of that name.
        """
        line = None
        if name is not None:
            line = locate_name(unit.source, key, name, item_id)
        if line is None:
            line = locate(unit.source, key, value, top_level=key in _UNIT_TOP_KEYS)
        return _finding(id_, toml, line, message, suggestion)

    if not unit.pace:
        findings.append(
            declared_at("PACE01", "declares no pace (fast, medium or slow)", "summary")
        )
    elif unit.pace not in _PACE_RANK:
        findings.append(
            declared_at(
                "PACE02",
                f"pace '{unit.pace}' is not one of {', '.join(PACES)}",
                "pace",
            )
        )
    if not unit.intent:
        findings.append(
            declared_at(
                "INTENT01",
                "declares no intent item (a unit without intent cannot be regenerated)",
                "summary",
            )
        )
    available = defined_evaluations(root, unit)
    for item in unit.intent:
        # Coverage needs the record and the evaluation files, not the module: the unit
        # is covered when `measures` says so, whatever state the module is in.
        if not item.evaluations:
            findings.append(
                declared_at(
                    "INTENT02", f"intent {item.id} names no evaluation", "id", item.id
                )
            )
        for name in item.evaluations:
            if name not in available:
                findings.append(
                    _wrong_name(
                        declared_at,
                        "EVAL03",
                        f"intent {item.id}: evaluation '{name}' not found",
                        ("evaluations", name, item.id),
                        ("id", item.id),
                        similar(name, available),
                    )
                )
    if unit.pace in _PACE_RANK:
        for dep in unit.depends_on:
            # The unit that the entry names most specifically (`a.b` before `a`).
            named = [
                other
                for other in spec.units.values()
                if dep == other.name or dep.startswith(other.name + ".")
            ]
            other = max(named, key=lambda u: len(u.name), default=None)
            if (
                other is not None
                and other.pace in _PACE_RANK
                and _PACE_RANK[other.pace] > _PACE_RANK[unit.pace]
            ):
                findings.append(
                    declared_at(
                        "PACE04",
                        f"pace {unit.pace} depends on '{dep}' of {other.name}, "
                        f"whose pace {other.pace} is faster",
                        "depends_on",
                    )
                )
    for dep in unit.depends_on:
        try:
            dependency_stubs(spec, dep)
        except (FileNotFoundError, SpecError) as exc:
            findings.append(
                declared_at(
                    "COMPILE08",
                    f"{unit.name}: {exc}",
                    "depends_on",
                    name=dep,
                    suggestion=_similar_dependency(spec, dep),
                )
            )
        except SyntaxError:
            pass  # the dependency does not parse: COMPILE01 reports that file
    if not impl.is_file():
        return findings + [
            declared_at(
                "COMPILE05", f"implementation {unit.path} does not exist", "summary"
            )
        ]
    tree = parse_file(impl)
    if tree is None:  # no tree to check; run_checks keeps one copy of this finding
        return findings + [_unparsable(unit.path)]

    defined = top_level_names(tree)
    for name in unit.public:
        if name not in defined:
            findings.append(
                declared_at(
                    "COMPILE06",
                    f"public name '{name}' is not defined in {unit.path}",
                    "public",
                    name=name,
                    suggestion=similar(name, defined),
                )
            )

    triples = [
        (t, n, line)
        for t, n, line in imports_with_lines(
            tree, unit.name, impl.name == "__init__.py"
        )
        if t.split(".")[0] == spec.architecture.package
    ]
    for target, names, line in triples:
        candidates = {target} | {f"{target}.{n}" for n in names}
        if not candidates & set(unit.depends_on):
            findings.append(
                _finding(
                    "COMPILE07",
                    unit.path,
                    line,
                    f"{unit.name}: imports '{target}' which is not in depends_on",
                )
            )
    imported = {t for t, _, _ in triples} | {
        f"{t}.{n}" for t, ns, _ in triples for n in ns
    }
    for dep in unit.depends_on:
        if dep not in imported:
            findings.append(
                declared_at(
                    "COMPACT04", f"depends_on '{dep}' is not imported", "depends_on"
                )
            )

    for rel in unit.evaluations:
        path = root / rel
        if not path.is_file():
            findings.append(
                declared_at(
                    "EVAL01", f"evaluation file {rel} does not exist", "evaluations"
                )
            )
            continue
        etree = parse_file(path)
        if etree is None:
            findings.append(
                _finding(
                    "EVAL02", rel, None, f"{unit.name}: evaluation file does not parse"
                )
            )
            continue
        if not is_regen_marked(etree):
            findings.append(
                _finding(
                    "EVAL04",
                    rel,
                    None,
                    f"{unit.name}: evaluation file is not marked pytest.mark.regen "
                    "(a module-level pytestmark, or a decorator on every test)",
                )
            )
        for target, names, line in imports_with_lines(etree, path.stem, False):
            if target == unit.name:
                for name in names:
                    if name not in unit.public:
                        findings.append(
                            _finding(
                                "EVAL05",
                                rel,
                                line,
                                f"{unit.name}: imports '{name}', which is not in the unit's "
                                "public contract (an evaluation must bind to the boundary)",
                            )
                        )
    for item in unit.intent:

        def at_item(id_: str, message: str, item_id: str = item.id) -> Finding:
            return declared_at(id_, message, "id", item_id)

        for decision in item.decisions:
            if decision not in spec.decisions:
                findings.append(
                    _wrong_name(
                        declared_at,
                        "PROV01",
                        f"intent {item.id}: unknown decision '{decision}'",
                        ("decisions", decision, item.id),
                        ("id", item.id),
                        similar(decision, spec.decisions),
                    )
                )
            elif spec.decisions[decision].status != "active":
                findings.append(
                    at_item(
                        "PROV07",
                        f"intent {item.id} rests on decision '{decision}' with status "
                        f"'{spec.decisions[decision].status}'",
                    )
                )
    referenced = {name for item in unit.intent for name in item.evaluations}
    for name in sorted(set(available) - referenced):
        rel, line = available[name]
        findings.append(
            _finding(
                "COMPACT05",
                rel,
                line,
                f"{unit.name}: evaluation '{name}' is not linked to any intent item",
            )
        )

    declared = _declared_refs(unit)
    importers = spec_importers(spec, unit)
    for rel in importers:
        if rel not in declared:
            findings.append(
                declared_at(
                    "DELETE01",
                    f"{rel} depends on the unit but is not a declared consumer",
                    "summary",
                )
            )
    src_root = root / spec.architecture.source_dir
    own = {unit.path, *unit.unit_tests, *unit.evaluations}
    for rel in importers:
        if not rel.endswith(".py") or rel in own:
            continue  # a document, the module itself, a unit test or an evaluation
        path = root / rel
        consumer = parse_file(path)
        if consumer is None:
            continue
        module = module_name(path, src_root) if src_root in path.parents else path.stem
        for name, line in used_names(
            consumer, module, path.name == "__init__.py", unit.name
        ):
            if name not in unit.public and not _is_submodule(spec, unit, name):
                findings.append(
                    _finding(
                        "DELETE03",
                        rel,
                        line,
                        f"{unit.name}: uses '{name}', which is not in its public contract",
                    )
                )
    for consumer in unit.consumers:
        if consumer.kind == "external":
            continue
        if not (root / consumer.ref).exists():
            findings.append(
                declared_at(
                    "DELETE02",
                    f"consumer {consumer.ref} does not exist",
                    "ref",
                    consumer.ref,
                )
            )
        elif consumer.ref not in importers:
            findings.append(
                declared_at(
                    "COMPACT07",
                    f"consumer {consumer.ref} no longer references the unit",
                    "ref",
                    consumer.ref,
                )
            )
    findings.extend(_stale_run(spec, unit, runs))
    return findings


def _at_key(
    decision: Decision, where: str, id_: str, message: str, key: str
) -> Finding:
    """A finding about a decision record, placed at the line of `key`."""
    return _finding(id_, where, locate(decision.source, key, top_level=True), message)


def _commit_exists(root: Path, sha: str) -> bool | None:
    """Whether `sha` is a commit of the repository; ``None`` if git cannot be asked."""
    try:
        result = _git.run(root, "cat-file", "-e", f"{sha}^{{commit}}")
    except (ConfigurationError, ExternalToolError, OSError):
        return None
    return result.returncode == 0


def check_decisions(spec: RegenSpec, today: date | None = None) -> list[Finding]:
    """Check every provenance record: evidence resolves, review dates, orphans.

    Evidence prefixes: ``file:`` must exist in the repository, ``commit:`` must be a
    commit of the repository, ``KB:`` and ``url:`` entries are recorded and never
    resolved.

    Args:
        spec: The loaded spec.
        today: Reference date for review deadlines. Defaults to today.

    Returns:
        list[Finding]: ``PROV02`` errors for decisions the architecture cites and that do
            not exist, ``PROV03`` to ``PROV05`` errors for evidence that does not resolve
            (a missing file, a commit that is not in the repository, an unknown prefix),
            ``PROV06`` warnings for active records past ``review_after`` and
            ``COMPACT06`` warnings for active records neither a unit nor the architecture
            cites.

    Examples:
        ```{python}
        from datetime import date
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import check_decisions, load_spec, make_sample_repo

        with TemporaryDirectory() as tmp:
            spec = load_spec(make_sample_repo(Path(tmp) / "demo"))
            print(check_decisions(spec, today=date(2026, 10, 1)))
            for finding in check_decisions(spec, today=date(2100, 1, 1)):
                print(finding.format())
        ```
    """
    today = today or datetime.now(UTC).date()
    used = {
        d
        for unit in spec.units.values()
        for item in unit.intent
        for d in item.decisions
    }
    used |= set(spec.architecture.decisions)
    findings: list[Finding] = []
    arch = spec.architecture
    for key in arch.decisions:
        if key not in spec.decisions:
            findings.append(
                _finding(
                    "PROV02",
                    arch.source.relative_to(spec.root).as_posix(),
                    locate_name(arch.source, "decisions", key)
                    or locate(arch.source, "decisions"),
                    f"unknown decision '{key}'",
                    similar(key, spec.decisions),
                )
            )
    for decision in spec.decisions.values():
        where = decision.source.relative_to(spec.root).as_posix()

        at = partial(_at_key, decision, where)

        for ref in decision.evidence:
            kind, _, value = ref.partition(":")
            if kind == "file":
                if not (spec.root / value).exists():
                    findings.append(
                        at(
                            "PROV03",
                            f"evidence file {value} does not exist",
                            "evidence",
                        )
                    )
            elif kind == "commit":
                if _commit_exists(spec.root, value) is False:
                    findings.append(
                        at(
                            "PROV04",
                            f"evidence commit {value} is not in the repo",
                            "evidence",
                        )
                    )
            elif kind not in EVIDENCE_PREFIXES:
                findings.append(
                    at(
                        "PROV05",
                        f"evidence '{ref}' has an unknown prefix",
                        "evidence",
                    )
                )
        if (
            decision.status == "active"
            and decision.review_after
            and decision.review_after < today
        ):
            findings.append(
                at(
                    "PROV06",
                    f"review was due {decision.review_after.isoformat()}: do the assumptions still hold? "
                    f"{list(decision.assumes)}",
                    "review_after",
                )
            )
        if decision.status == "active" and decision.id not in used:
            findings.append(
                at(
                    "COMPACT06",
                    "no intent item references this decision",
                    "title",
                )
            )
    return findings


def check_evidence(spec: RegenSpec, today: date | None = None) -> list[Finding]:
    """Check every evidence record: what it names, its review date and its promotion.

    An evidence record is an observation. It enters no regeneration bundle, so these
    checks keep the records in order and do not judge the code.

    Args:
        spec: The loaded spec.
        today: Reference date for review deadlines. Defaults to today.

    Returns:
        list[Finding]: ``PROV11`` errors for a unit or an intent item that does not
            exist, ``PROV12`` warnings for observed records past ``review_after``,
            ``PROV13`` errors for promoted records without ``became`` and ``PROV16``
            errors for a settled record without the date ``settled``, a dismissed
            record without a reason, and an observed record that names ``settled`` or
            ``became``.

    Examples:
        ```{python}
        from datetime import date
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import load_spec, make_sample_repo
        from babregen.checks import check_evidence
        from babregen.explain import example_text

        with TemporaryDirectory() as tmp:
            root = make_sample_repo(Path(tmp) / "demo")
            (root / "regen/evidence").mkdir()
            record = root / "regen/evidence/2026-12-18-calc-c-1.toml"
            record.write_text(example_text("evidence"), encoding="utf-8")
            for finding in check_evidence(load_spec(root), today=date(2099, 1, 1)):
                print(finding.id, finding.message)
        ```
    """
    today = today or datetime.now(UTC).date()
    findings: list[Finding] = []
    for key in sorted(spec.evidence):
        seen = spec.evidence[key]
        where = seen.source.relative_to(spec.root).as_posix()

        def at(id_: str, message: str, field: str, close: str | None = None):
            line = locate(seen.source, field, top_level=True)  # noqa: B023
            return _finding(id_, where, line, message, close)  # noqa: B023

        unit = spec.units.get(seen.unit)
        if unit is None:
            findings.append(
                at(
                    "PROV11",
                    f"unknown unit '{seen.unit}'",
                    "unit",
                    similar(seen.unit, spec.units),
                )
            )
        elif seen.intent and seen.intent not in {item.id for item in unit.intent}:
            findings.append(
                at(
                    "PROV11",
                    f"unit '{seen.unit}' has no intent item '{seen.intent}'",
                    "intent",
                    similar(seen.intent, [item.id for item in unit.intent]),
                )
            )
        if seen.status == "promoted" and not seen.became.strip():
            findings.append(
                at(
                    "PROV13",
                    "the record is promoted and names nothing in `became`",
                    "status",
                )
            )
        if (
            seen.status == "observed"
            and seen.review_after
            and seen.review_after < today
        ):
            findings.append(
                at(
                    "PROV12",
                    f"review was due {seen.review_after.isoformat()}: promote the "
                    "observation, dismiss it, or move the date",
                    "review_after",
                )
            )
        if seen.status == "observed":
            for key, value in (("settled", seen.settled), ("became", seen.became)):
                if value:
                    findings.append(
                        at(
                            "PROV16",
                            f"the record is observed and names `{key}`: only a "
                            "settled record does",
                            key,
                        )
                    )
        else:
            if seen.settled is None:
                findings.append(
                    at(
                        "PROV16",
                        f"the record is {seen.status} and has no date `settled`",
                        "status",
                    )
                )
            if seen.status == "dismissed" and not seen.reason.strip():
                findings.append(
                    at(
                        "PROV16",
                        "the record is dismissed and gives no `reason`",
                        "status",
                    )
                )
    return findings


def check_suggestions(spec: RegenSpec) -> list[Finding]:
    """Check every suggestion record: the unit it names and what an accepted one became.

    A suggestion is no authority. It enters no regeneration bundle, so these checks keep
    the records in order and do not judge the code.

    Args:
        spec: The loaded spec.

    Returns:
        list[Finding]: ``PROV14`` errors for a unit that does not exist and ``PROV15``
            errors for an accepted record whose ``became`` names no intent item of the
            unit, and for a record that names one without being accepted.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import load_spec, make_sample_repo
        from babregen.checks import check_suggestions
        from babregen.explain import example_text

        with TemporaryDirectory() as tmp:
            root = make_sample_repo(Path(tmp) / "demo")
            (root / "regen/suggestions").mkdir()
            record = root / "regen/suggestions/2026-12-18-calc.toml"
            text = example_text("suggestion") + 'status = "accepted"\\n'
            record.write_text(text, encoding="utf-8")
            for finding in check_suggestions(load_spec(root)):
                print(finding.id, finding.message)
        ```
    """
    findings: list[Finding] = []
    for key in sorted(spec.suggestions):
        draft = spec.suggestions[key]
        where = draft.source.relative_to(spec.root).as_posix()

        def at(id_: str, message: str, field: str, close: str | None = None):
            line = locate(draft.source, field, top_level=True)  # noqa: B023
            return _finding(id_, where, line, message, close)  # noqa: B023

        unit = spec.units.get(draft.unit)
        if unit is None:
            findings.append(
                at(
                    "PROV14",
                    f"unknown unit '{draft.unit}'",
                    "unit",
                    similar(draft.unit, spec.units),
                )
            )
            continue
        ids = [item.id for item in unit.intent]
        became = draft.became.strip()
        if draft.status == "accepted" and not became:
            findings.append(
                at(
                    "PROV15",
                    "the record is accepted and names no intent item in `became`",
                    "status",
                )
            )
        elif draft.status == "accepted" and became not in ids:
            findings.append(
                at(
                    "PROV15",
                    f"unit '{draft.unit}' has no intent item '{became}'",
                    "became",
                    similar(became, ids),
                )
            )
        elif draft.status != "accepted" and became:
            findings.append(
                at(
                    "PROV15",
                    f"the record is {draft.status} and names '{became}' in `became`: "
                    "only an accepted suggestion became an intent item",
                    "became",
                )
            )
    return findings


def run_checks(spec: RegenSpec, today: date | None = None) -> list[Finding]:
    """Run every check: architecture, all units, all decisions, all archived runs.

    Every ``run.toml`` under ``regen/runs/`` is parsed once, for all units together;
    one that does not parse is reported once, as ``PROV10``, at its own path.

    Args:
        spec: The loaded spec.
        today: Reference date for review deadlines. Defaults to today.

    Returns:
        list[Finding]: Errors first, then warnings. Within a level: the architecture,
            the units sorted by name, the decisions, the evidence records, the suggestion
            records, the run records.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import load_spec, make_sample_repo, run_checks

        with TemporaryDirectory() as tmp:
            root = make_sample_repo(Path(tmp) / "demo")
            spec = load_spec(root)
            print(len(run_checks(spec)), "findings")
            (root / "regen/units/core.calc.toml").unlink()
            print(len(run_checks(load_spec(root))), "findings without the unit")
        ```
    """
    runs, unreadable = _read_runs(spec.root)
    findings = check_architecture(spec)
    for name in sorted(spec.units):
        findings.extend(_check_unit(spec, spec.units[name], runs))
    findings.extend(check_decisions(spec, today))
    findings.extend(check_evidence(spec, today))
    findings.extend(check_suggestions(spec))
    findings.extend(
        _finding(
            "PROV10",
            path,
            _toml_error_line(reason),
            f"run record does not parse ({reason})",
        )
        for path, reason in unreadable
    )
    # A module of a unit that does not parse is COMPILE01 from the architecture and from
    # the unit check, which is the same finding: one copy stays, the first.
    findings = list(dict.fromkeys(findings))
    return [f for f in findings if f.level == "error"] + [
        f for f in findings if f.level != "error"
    ]


def exit_code(findings: list[Finding], strict: bool = False) -> int:
    """The exit code of ``babregen check`` for a list of findings.

    Args:
        findings: The findings of `run_checks`.
        strict: Also fail on warnings.

    Returns:
        int: 1 if there is an error, or a warning and `strict` is set, else 0.

    Examples:
        ```{python}
        from babregen import Finding
        from babregen.checks import exit_code

        warning = Finding(
            "warning", "COMPACT07", "regen/units/core.calc.toml", 12, "no longer referenced"
        )
        print(exit_code([warning]), exit_code([warning], strict=True))
        ```
    """
    errors = sum(f.level == "error" for f in findings)
    warnings = len(findings) - errors
    return 1 if errors or (strict and warnings) else 0


def summary_line(spec: RegenSpec, findings: list[Finding]) -> str:
    """The last line of ``babregen check``: units, errors and warnings.

    Args:
        spec: The loaded spec.
        findings: The findings of `run_checks`.

    Returns:
        str: ``regen check: N units, E errors, W warnings``.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import load_spec, make_sample_repo, run_checks
        from babregen.checks import summary_line

        with TemporaryDirectory() as tmp:
            spec = load_spec(make_sample_repo(Path(tmp) / "demo"))
            print(summary_line(spec, run_checks(spec)))
        ```
    """
    errors = sum(f.level == "error" for f in findings)
    warnings = len(findings) - errors
    return f"regen check: {len(spec.units)} units, {errors} errors, {warnings} warnings"
