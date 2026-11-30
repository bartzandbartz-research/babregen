# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The overview: what is done and what is next for every unit of the pilots.

This is the seam for the full status model. Today a unit row knows whether the unit has a
record. The states of the check, the deletion test, the mutation report, the gate, the
run and the coding, each with the reason it shows when blocked, extend `UnitRow` and
`pilot_status`; `routes` and `html` render whatever the rows hold.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from babregen.spec import RegenSpec
from babregen.ui.project import packages

__all__ = ["PilotStatus", "UnitRow", "pilot_status"]


@dataclass(frozen=True)
class UnitRow:
    """One module of a pilot.

    Attributes:
        module (str): The dotted module name, which is also the name of its unit.
        record (str): The path of the unit record below the project root, or ``""`` if
            the unit has none.
    """

    module: str
    record: str = ""

    @property
    def has_record(self) -> bool:
        """Whether a unit record exists."""
        return bool(self.record)


@dataclass(frozen=True)
class PilotStatus:
    """One pilot with its modules.

    Attributes:
        package (str): The dotted name of the package directory.
        path (str): Its path below the project root; ``""`` if the directory is gone.
        rows (tuple[UnitRow, ...]): One row per module.
        problem (str): A reason shown instead of rows, for a pilot that is not found.
    """

    package: str
    path: str
    rows: tuple[UnitRow, ...] = ()
    problem: str = ""


def pilot_status(spec: RegenSpec, pilots: tuple[str, ...]) -> tuple[PilotStatus, ...]:
    """The status of every chosen pilot, in the order chosen.

    Args:
        spec: The loaded records.
        pilots: The dotted names of the pilots.

    Returns:
        tuple[PilotStatus, ...]: One entry per pilot; a pilot that is not a package
        directory any more has a `PilotStatus.problem`.
    """
    by_name = {package.name: package for package in packages(spec)}
    result = []
    for pilot in pilots:
        package = by_name.get(pilot)
        if package is None:
            result.append(
                PilotStatus(pilot, "", problem="this package directory was not found")
            )
            continue
        rows = []
        for module in package.modules:
            unit = spec.units.get(module)
            record = ""
            if unit is not None:
                record = _relative(unit.source, spec.root)
            rows.append(UnitRow(module, record))
        result.append(PilotStatus(pilot, package.path, tuple(rows)))
    return tuple(result)


def _relative(path: Path, root: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return path.as_posix()
