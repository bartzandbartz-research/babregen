# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The first steps of a project: drafts from the tree, and the step that comes next.

`draft_architecture` drafts ``regen/architecture.toml`` from the source tree,
`draft_evaluations` a file of evaluations with one failing test for each public name of a
module, and `next_step` reads the state of a project and names the next command. A draft
is a start that a person reviews: the tests of a drafted evaluation file fail until they
are written, so a draft can never accept a candidate.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from babregen._tools import ConfigurationError
from babregen.checks import run_checks
from babregen.graph import recorded_nodes, stale_units
from babregen.scan import imports_of, module_name, parse_file, public_names
from babregen.spec import RegenSpec, SpecError, load_spec

__all__ = [
    "Step",
    "draft_architecture",
    "draft_evaluations",
    "next_step",
    "unrecorded_modules",
    "write_architecture",
    "write_evaluations",
]

_ARCHITECTURE = "regen/architecture.toml"
_SKIPPED = {"__pycache__", "tests", "test", "docs", "build", "dist"}


def _packages(directory: Path) -> list[str]:
    """The names of the packages directly in `directory`."""
    if not directory.is_dir():
        return []
    return sorted(
        child.name
        for child in directory.iterdir()
        if child.is_dir()
        and (child / "__init__.py").is_file()
        and child.name not in _SKIPPED
        and not child.name.startswith((".", "_"))
    )


def _layout(root: Path, package: str | None, source_dir: str | None) -> tuple[str, str]:
    """The source directory and the package, given or found in the tree."""
    candidates = [source_dir] if source_dir is not None else ["src", "."]
    for directory in candidates:
        found = _packages(root / directory)
        if package is not None:
            if package in found:
                return directory, package
            continue
        if len(found) == 1:
            return directory, found[0]
        if found:
            raise ConfigurationError(
                f"{root / directory} holds several packages; name one with --package: "
                + ", ".join(found)
            )
    looked = " or ".join(str(root / d) for d in candidates)
    what = f"package {package!r}" if package is not None else "package"
    raise ConfigurationError(
        f"no {what} (a directory with __init__.py) in {looked}; "
        "name it with --package and --source-dir"
    )


def _subpackage(module: str, package: str) -> str | None:
    """The key of `[allowed]` that the module belongs to, or None outside the package."""
    if module == package:
        return "__init__"
    if not module.startswith(package + "."):
        return None
    return module.split(".")[1]


def draft_architecture(
    root: Path, package: str | None = None, source_dir: str | None = None
) -> str:
    """The text of ``regen/architecture.toml`` for the tree at `root`.

    The draft names the package and its source directory, lists every subpackage and
    top-level module with the subpackages that it imports today, lists the pairs that
    import each other as known cycles, and declares the pace ``slow``.

    Args:
        root: The root of the project.
        package: The top-level package; found in the tree when None.
        source_dir: The directory that holds it; ``src`` or the root when None.

    Returns:
        str: The text of the file. It loads, and its edges match the imports exactly.

    Raises:
        ConfigurationError: If no package is found, or several and none is named.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import make_sample_repo
        from babregen.start import draft_architecture

        with TemporaryDirectory() as tmp:
            root = make_sample_repo(Path(tmp) / "demo")
            text = draft_architecture(root)
            print(text[text.index("[allowed]"):text.index("[pace]")])
        ```
    """
    directory, name = _layout(root, package, source_dir)
    src_root = root / directory
    used: dict[str, set[str]] = {}
    for path in sorted((src_root / name).rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        module = module_name(path, src_root)
        own = _subpackage(module, name)
        if own is None:
            continue
        edges = used.setdefault(own, set())
        tree = parse_file(path)
        if tree is None:
            continue
        for target, names in imports_of(tree, module, path.name == "__init__.py"):
            other = _subpackage(target, name)
            if other == "__init__" and target == name:
                # `from package import x` names a subpackage or a name of __init__
                others = {
                    x if x in used or _is_part(src_root / name, x) else "__init__"
                    for x in names
                }
            else:
                others = {other} if other is not None else set()
            edges |= {o for o in others if o != own}
    cycles = sorted(
        (a, b) for a in used for b in used[a] if a < b and a in used.get(b, set())
    )
    docs = '["docs/*.qmd"]' if (root / "docs").is_dir() else "[]"
    lines = [
        "# Drafted by `babregen init`. Review every field; `babregen check` compares the",
        "# file with the imports of the source tree. `babregen help example architecture`",
        "# shows every key with a comment.",
        "",
        f'package = "{name}"',
        f'source_dir = "{directory}"',
        "decisions = []",
        "known_cycles = [" + ", ".join(f'["{a}", "{b}"]' for a, b in cycles) + "]",
        f"doc_globs = {docs}",
        "conventions = []",
        "open_choices = []",
        "",
        "# Subpackage -> the subpackages it imports today. Remove an edge that should not",
        "# exist, and `babregen check` names the import that uses it.",
        "[allowed]",
    ]
    for own in sorted(used):
        key = f'"{own}"' if own == "__init__" else own
        targets = ", ".join(f'"{t}"' for t in sorted(used[own]))
        lines.append(f"{key} = [{targets}]")
    lines += [
        "",
        "# For every pace that a unit declares, what a change at that pace needs.",
        "[pace]",
        'slow = "durable evaluations (pytest -m regen) and a clean babregen check"',
        "",
    ]
    return "\n".join(lines)


def _is_part(package_dir: Path, name: str) -> bool:
    return (package_dir / name).is_dir() or (package_dir / f"{name}.py").is_file()


def write_architecture(
    root: Path, package: str | None = None, source_dir: str | None = None
) -> Path:
    """Write the draft of `draft_architecture`, with the directories of the records.

    Args:
        root: The root of the project.
        package: The top-level package; found in the tree when None.
        source_dir: The directory that holds it; ``src`` or the root when None.

    Returns:
        Path: The file that was written. ``regen/units`` and ``regen/decisions`` exist
        afterwards.

    Raises:
        ConfigurationError: If the file exists, which is never overwritten, or the draft
            does not load.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import load_spec, make_sample_repo
        from babregen.start import write_architecture

        with TemporaryDirectory() as tmp:
            root = make_sample_repo(Path(tmp) / "demo")
            (root / "regen/architecture.toml").unlink()
            print(write_architecture(root).relative_to(root))
            print(load_spec(root).architecture.package)
        ```
    """
    target = root / _ARCHITECTURE
    if target.exists():
        raise ConfigurationError(
            f"{target} exists and is not overwritten; babregen next names the next step"
        )
    text = draft_architecture(root, package, source_dir)
    for part in ("units", "decisions"):
        (root / "regen" / part).mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    try:
        load_spec(root)
    except SpecError as exc:
        target.unlink()
        raise ConfigurationError(f"the draft does not load: {exc}") from None
    return target


def _module_file(spec: RegenSpec, module: str) -> tuple[str, Path]:
    """The dotted name with the package prefix, and the file of the module."""
    arch = spec.architecture
    name = (
        module if module.split(".")[0] == arch.package else f"{arch.package}.{module}"
    )
    base = spec.root / arch.source_dir / Path(*name.split("."))
    for path in (base.with_suffix(".py"), base / "__init__.py"):
        if path.is_file():
            return name, path
    raise FileNotFoundError(f"{base.with_suffix('.py')}: no such module")


def draft_evaluations(spec: RegenSpec, module: str) -> tuple[Path, str]:
    """The path and the text of a first evaluation file for `module`.

    The file imports the public names of the module, carries the marker
    ``pytest.mark.regen`` and holds one test for each public name. Every test fails with
    the request to write it.

    Args:
        spec: The loaded spec.
        module: Dotted module name, with or without the package prefix.

    Returns:
        tuple[Path, str]: ``tests/test_regen_eval_<module>.py`` below the root, named
        after the last part of the module name, and its text.

    Raises:
        FileNotFoundError: If the module has no file below the source directory.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import load_spec, make_sample_repo
        from babregen.start import draft_evaluations

        with TemporaryDirectory() as tmp:
            root = make_sample_repo(Path(tmp) / "demo")
            path, text = draft_evaluations(load_spec(root), "app.main")
            print(path.relative_to(root))
            print(text)
        ```
    """
    name, source = _module_file(spec, module)
    tree = parse_file(source)
    public = public_names(tree) if tree is not None else []
    target = spec.root / "tests" / f"test_regen_eval_{name.split('.')[-1]}.py"
    lines = [
        f'"""Durable evaluations of {name}: only its public surface is used.',
        "",
        "Drafted by `babregen unit`. Each test fails until it is written: state what must",
        "hold for any implementation of the module, not what the present one does.",
        '"""',
        "",
        "import pytest",
        "",
    ]
    if public:
        lines += [f"from {name} import {', '.join(public)}  # noqa: F401", ""]
    lines += ["pytestmark = pytest.mark.regen", ""]
    for item in public or ["the_module"]:
        lines += [
            "",
            f"def test_{item.lower()}():",
            f'    pytest.fail("write this evaluation: what must hold for {item}")',
            "",
        ]
    return target, "\n".join(lines)


def write_evaluations(spec: RegenSpec, module: str) -> Path | None:
    """Write the draft of `draft_evaluations` unless the file exists.

    Args:
        spec: The loaded spec.
        module: Dotted module name, with or without the package prefix.

    Returns:
        Path | None: The file that was written, or None if it exists already; an
        existing file is never changed.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import load_spec, make_sample_repo
        from babregen.start import write_evaluations

        with TemporaryDirectory() as tmp:
            root = make_sample_repo(Path(tmp) / "demo")
            print(write_evaluations(load_spec(root), "core.calc"))
            print(write_evaluations(load_spec(root), "app.main").name)
        ```
    """
    target, text = draft_evaluations(spec, module)
    if target.exists():
        return None
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    return target


def unrecorded_modules(spec: RegenSpec) -> list[str]:
    """The modules of the package that have no unit record, as dotted names.

    Args:
        spec: The loaded spec.

    Returns:
        list[str]: Sorted. A module without a public name and an ``__init__`` are left
        out: they have no contract to record.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import load_spec, make_sample_repo
        from babregen.start import unrecorded_modules

        with TemporaryDirectory() as tmp:
            print(unrecorded_modules(load_spec(make_sample_repo(Path(tmp) / "demo"))))
        ```
    """
    arch = spec.architecture
    src_root = spec.root / arch.source_dir
    found = []
    for path in sorted((src_root / arch.package).rglob("*.py")):
        if "__pycache__" in path.parts or path.name == "__init__.py":
            continue
        name = module_name(path, src_root)
        if name in spec.units:
            continue
        tree = parse_file(path)
        if tree is not None and public_names(tree):
            found.append(name)
    return found


@dataclass(frozen=True)
class Step:
    """The next step of a project.

    Attributes:
        why: One sentence on the state that asks for the step.
        command: The command to run, or empty when nothing is to do.

    Examples:
        ```{python}
        from babregen.start import Step

        print(Step("There is no regen/architecture.toml.", "babregen init"))
        ```
    """

    why: str
    command: str


def next_step(root: Path) -> Step:
    """Read the state of the project at `root` and name the next step.

    The order is that of the work: the architecture file, a first unit record, a clean
    check, then the units whose records changed since their newest run, and last the
    observations that wait for a person.

    Args:
        root: The root of the project.

    Returns:
        Step: The reason and the command. The command is empty when the check is clean,
        no unit is stale and no observation waits.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import make_sample_repo
        from babregen.start import next_step

        with TemporaryDirectory() as tmp:
            print(next_step(Path(tmp)).command)
            print(next_step(make_sample_repo(Path(tmp) / "demo")).command)
        ```
    """
    if not (root / _ARCHITECTURE).is_file():
        return Step(f"There is no {_ARCHITECTURE}.", "babregen init")
    try:
        spec = load_spec(root)
    except SpecError as exc:
        return Step(f"The records do not load: {exc}", "babregen check")
    if not spec.units:
        modules = unrecorded_modules(spec)
        if not modules:
            return Step("The package has no module with a public name.", "")
        return Step(
            f"No unit is recorded yet. Modules with a public name: {len(modules)}.",
            f"babregen unit {modules[0]}",
        )
    findings = run_checks(spec)
    errors = [f for f in findings if f.level == "error"]
    if errors:
        first = errors[0]
        return Step(
            f"Errors of the check: {len(errors)}; the first is {first.id} "
            f"({first.message}).",
            f"babregen help {first.id}",
        )
    recorded = recorded_nodes(spec)
    stale = stale_units(spec, {name: nodes for name, (_, nodes) in recorded.items()})
    if stale:
        return Step(
            f"Units that changed since their newest run: {len(stale)}; the first is "
            f"{stale[0].unit}.",
            f"babregen run {stale[0].unit}",
        )
    without = [name for name in spec.units if name not in recorded]
    if without:
        return Step(
            f"The check is clean. Units without a run that recorded node hashes: "
            f"{len(without)}; the first is {without[0]}.",
            f"babregen run {without[0]}",
        )
    waiting = sorted(
        (seen.date, key)
        for key, seen in spec.evidence.items()
        if seen.status == "observed"
    )
    if waiting:
        return Step(
            f"The check is clean and every unit is current. Observations that wait for "
            f"a person: {len(waiting)}; the oldest is {waiting[0][1]}.",
            "babregen observe list",
        )
    return Step("The check is clean and every unit is current.", "")
