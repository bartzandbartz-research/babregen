# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The project of the interface: its git directory, its state directory and its pilots.

A project is a directory with a ``regen/`` tree inside a git repository. The server keeps
everything it writes for this clone below the git directory, in
``<git-dir>/babregen-ui/<key>/``, where git never tracks it. The package directories that
the person may choose as pilots are listed by the server itself; a request never names a
path, it names one of these.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import babregen._git as _git  # noqa: PLR0402 - the check reads "from babregen import" as the root package
from babregen._tools import ConfigurationError
from babregen.spec import RegenSpec, SpecError, load_spec

__all__ = ["Loaded", "Package", "Project", "load", "packages", "pilot_modules"]


@dataclass(frozen=True)
class Project:
    """A project inside a git repository."""

    root: Path
    git_dir: Path
    key: str

    @property
    def name(self) -> str:
        return self.root.name

    @property
    def state_dir(self) -> Path:
        return self.git_dir / "babregen-ui" / self.key

    @classmethod
    def open(cls, root: Path) -> Project:
        """The project at `root`.

        Raises:
            ConfigurationError: If `root` is not inside a git repository, or git is
                missing.
        """
        root = root.resolve()
        done = _git.run(root, "rev-parse", "--absolute-git-dir")
        if done.returncode != 0:
            raise ConfigurationError(
                f"babregen ui needs a git repository: {root} is not inside one"
            )
        git_dir = Path(done.stdout.strip())
        shown = _git.prefix(root).strip("/")
        key = re.sub(r"[^A-Za-z0-9._-]", "_", shown.replace("/", "-")) or "root"
        return cls(root, git_dir, key)


@dataclass(frozen=True)
class Package:
    """A package directory that can be a pilot."""

    name: str
    path: str
    modules: tuple[str, ...]
    recorded: tuple[str, ...]


@dataclass(frozen=True)
class Loaded:
    """The records of a project, or the reason they could not be read."""

    spec: RegenSpec | None
    problem: str = ""
    missing: bool = False


def load(root: Path) -> Loaded:
    """Load the records of the project at `root` without raising."""
    try:
        return Loaded(load_spec(root))
    except FileNotFoundError:
        return Loaded(None, "regen/architecture.toml was not found", missing=True)
    except SpecError as exc:
        return Loaded(None, str(exc))


def packages(spec: RegenSpec) -> tuple[Package, ...]:
    """The package of the architecture record and its subpackages, in path order.

    A subpackage is a directory with an ``__init__.py`` whose name is an identifier.
    Links to directories are not followed.
    """
    architecture = spec.architecture
    base = (spec.root / architecture.source_dir / architecture.package).resolve()
    top = spec.root.resolve()
    if top not in base.parents or not base.is_dir():
        return ()
    directories = [base]
    directories += sorted(
        found.parent
        for found in base.rglob("__init__.py")
        if found.parent != base
        and all(part.isidentifier() for part in found.parent.relative_to(base).parts)
    )
    found_packages = []
    for directory in directories:
        parts = (architecture.package, *directory.relative_to(base).parts)
        modules = tuple(
            ".".join((*parts, path.stem))
            for path in sorted(directory.glob("*.py"))
            if path.is_file() and path.stem.isidentifier() and path.stem != "__init__"
        )
        found_packages.append(
            Package(
                ".".join(parts),
                directory.relative_to(top).as_posix(),
                modules,
                tuple(name for name in modules if name in spec.units),
            )
        )
    return tuple(found_packages)


def pilot_modules(spec: RegenSpec, pilots: tuple[str, ...]) -> tuple[str, ...]:
    """The modules of the chosen pilots, each package listed once, in the order chosen.

    A pilot that is no longer a package directory contributes nothing.
    """
    by_name = {package.name: package for package in packages(spec)}
    return tuple(
        module
        for pilot in dict.fromkeys(pilots)
        if pilot in by_name
        for module in by_name[pilot].modules
    )
