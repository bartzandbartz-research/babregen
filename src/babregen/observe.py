# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Observations: the durable evaluations against the installed package, and the queue.

The third layer of the evaluation suite looks at the software that runs, not at the
source tree. This module holds the part of it that needs no model.

`observe_run` runs the durable evaluations of the units with an interpreter in which the
released package is installed. A durable evaluation imports only the public names of its
unit, so it runs against any module that has these names. A failed evaluation names its
intent items through the unit record. `write_failures` writes one evidence record for
each unit and intent item, with a statement that is built here and a stable key of the
signal, so that the same failure of the same version is written once.

`queue_document` is the list of the evidence records that a person works through:
the observed ones wait, and the counts by status say what became of the others.

An observation is no authority. Nothing here changes a unit record, and no observation
starts a regeneration. A person promotes or dismisses a record with
`babregen.write.promote_evidence` and `babregen.write.dismiss_evidence`.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path

from babregen._pytest_runner import SUMMARY
from babregen._tools import ConfigurationError
from babregen.judge import Tally, evaluate
from babregen.spec import EVIDENCE_STATUSES, RegenSpec, Unit, resolve_unit
from babregen.write import Written, add_evidence

__all__ = [
    "QUEUE_FORMAT",
    "Failure",
    "Installed",
    "Observed",
    "installed_package",
    "observe_run",
    "queue_document",
    "signal_key",
    "write_failures",
]

QUEUE_FORMAT = 1
"""The number of the layout of the document that `queue_document` returns."""

_PROBE = """
import importlib.metadata as metadata
import importlib.util as util
import json
import sys

name = sys.argv[1]
found = util.find_spec(name)
place = ""
if found is not None:
    place = found.origin or ""
    if not place or place == "namespace":
        place = next(iter(found.submodule_search_locations or []), "")
version = ""
known = getattr(metadata, "packages_distributions", dict)()
for candidate in [*known.get(name, []), name]:
    try:
        version = metadata.version(candidate)
        break
    except metadata.PackageNotFoundError:
        pass
print(json.dumps({"place": place, "version": version}))
"""

_PROBE_SECONDS = 60


@dataclass(frozen=True)
class Installed:
    """The package that an interpreter imports: where it lies and which version it has.

    Attributes:
        package: The name of the top-level package.
        place: The file of the package as the interpreter finds it.
        version: The version of the installed distribution. Empty when the package is a
            plain directory without metadata.
        in_source_tree: Whether the place lies in the source tree of the repository.

    Examples:
        ```{python}
        from babregen.observe import Installed

        seen = Installed("samplepkg", "/venv/lib/samplepkg/__init__.py", "1.2.0", False)
        print(seen.label)
        ```
    """

    package: str
    place: str
    version: str
    in_source_tree: bool

    @property
    def label(self) -> str:
        """The package with its version, or with a note that none was found."""
        return f"{self.package} {self.version or '(no version found)'}"


@dataclass(frozen=True)
class Failure:
    """The failed durable evaluations of one unit under one intent item.

    Attributes:
        unit: Dotted module name of the unit.
        intent: Id of the intent item that names the evaluations. Empty for
            evaluations that no intent item of the unit names.
        evaluations: The names of the failed evaluations, sorted.
        statement: What was observed, in one sentence that this module builds.
        signal: The stable key of the failure (`signal_key`).

    Examples:
        ```{python}
        from babregen.observe import Failure, signal_key

        key = signal_key("samplepkg.core.calc", "C-1", "1.2.0", ["test_add"])
        print(Failure("samplepkg.core.calc", "C-1", ("test_add",), "test_add failed.", key))
        ```
    """

    unit: str
    intent: str
    evaluations: tuple[str, ...]
    statement: str
    signal: str


@dataclass(frozen=True)
class Observed:
    """What one run of the durable evaluations against an installed package showed.

    Attributes:
        package: The package that was observed.
        tallies: The counts of the run of each unit, by unit name, in the order of the
            run.
        failures: The failed evaluations, one entry for each unit and intent item.
        unjudged: The units whose run had an error outside an evaluation: a collection
            error, a missing pytest, a timeout. Nothing is known about them.
        output: The output of the run of each unit, by unit name.
        from_path: Whether a directory was named for the package. False when the
            package of the environment was observed.

    Examples:
        ```{python}
        from babregen.judge import Tally
        from babregen.observe import Installed, Observed

        package = Installed("samplepkg", "/venv/lib/samplepkg/__init__.py", "1.2.0", False)
        seen = Observed(package, {"samplepkg.core.calc": Tally(1, 0, 0)}, (), (), {})
        print(seen.exit_code)
        ```
    """

    package: Installed
    tallies: dict[str, Tally]
    failures: tuple[Failure, ...]
    unjudged: tuple[str, ...]
    output: dict[str, str]
    from_path: bool = False

    @property
    def exit_code(self) -> int:
        """0 without a failure, 1 with one, 2 when a unit could not be judged."""
        if self.unjudged:
            return 2
        return 1 if self.failures else 0


def signal_key(unit: str, intent: str, version: str, evaluations: Sequence[str]) -> str:
    """The stable key of failed evaluations of one unit under one intent item.

    The key depends on the unit, the intent item, the version of the package and the
    names of the failed evaluations, and on nothing else. The same failure of the same
    version has the same key on every machine and every day.

    Args:
        unit: Dotted module name of the unit.
        intent: Id of the intent item, or empty.
        version: The version of the package, or empty.
        evaluations: The names of the failed evaluations, in any order.

    Returns:
        str: ``run:`` and 16 hexadecimal digits.

    Examples:
        ```{python}
        from babregen.observe import signal_key

        print(signal_key("samplepkg.core.calc", "C-1", "1.2.0", ["test_add"]))
        ```
    """
    parts = [unit, intent, version, *sorted(set(evaluations))]
    digest = hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()
    return f"run:{digest[:16]}"


def installed_package(
    spec: RegenSpec, python: Path, path: Path | None = None
) -> Installed:
    """Ask an interpreter where it imports the package of the project from.

    The interpreter is started in an empty directory, with `path` as its only
    ``PYTHONPATH``, so the answer does not depend on the directory of the caller.

    Args:
        spec: The loaded spec.
        python: The interpreter of the environment that is observed.
        path: A directory that holds the package, put before the environment. ``None``
            observes what is installed in the environment.

    Returns:
        Installed: The place and the version of the package.

    Raises:
        ConfigurationError: If the interpreter cannot be started or does not find the
            package.

    Examples:
        ```{python}
        import sys
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import load_spec, make_sample_repo
        from babregen.observe import installed_package

        with TemporaryDirectory() as tmp:
            root = make_sample_repo(Path(tmp) / "demo")
            seen = installed_package(load_spec(root), Path(sys.executable), root / "src")
            print(seen.package, seen.in_source_tree)
        ```
    """
    package = spec.architecture.package
    env = {
        "PYTHONPATH": str(path.resolve()) if path is not None else "",
        "PATH": "/usr/bin:/bin",
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    try:
        with tempfile.TemporaryDirectory(prefix="babregen-") as empty:
            done = subprocess.run(
                [str(python), "-c", _PROBE, package],
                cwd=empty,
                env=env,
                capture_output=True,
                text=True,
                check=False,
                timeout=_PROBE_SECONDS,
            )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ConfigurationError(f"cannot start {python}: {exc}") from exc
    try:
        found = json.loads(done.stdout)
        place, version = str(found["place"]), str(found["version"])
    except (ValueError, KeyError, TypeError):
        detail = (done.stderr or done.stdout).strip().splitlines()[-1:]
        raise ConfigurationError(
            f"{python} could not look for the package {package}"
            + (f": {detail[0]}" if detail else "")
        ) from None
    if not place:
        where = f"{python} with {path}" if path is not None else str(python)
        raise ConfigurationError(
            f"{where} does not find the package {package}: install the released "
            "package into this environment, or name a directory that holds it with "
            "--path"
        )
    tree = (spec.root / spec.architecture.source_dir / package).resolve()
    return Installed(
        package, place, version, Path(place).resolve().is_relative_to(tree)
    )


def _failed_names(output: str) -> list[str]:
    """The names of the evaluations that the output of the judge lists as failed."""
    names: list[str] = []
    _, found, listing = output.partition(f"{SUMMARY}\n")
    for line in listing.splitlines() if found else ():
        if not line.startswith("FAILED "):
            continue
        _, _, name = line.removeprefix("FAILED ").partition("::")
        name = name.split("[", 1)[0]
        if name and name not in names:
            names.append(name)
    return names


def _failures(unit: Unit, names: Sequence[str], package: Installed) -> list[Failure]:
    """The failed `names` of `unit`, grouped by the intent items that name them."""
    found: list[Failure] = []
    left = list(names)
    for item in unit.intent:
        failed = sorted(name for name in names if name in item.evaluations)
        if not failed:
            continue
        left = [name for name in left if name not in failed]
        statement = (
            f"Failed against {package.label}: {', '.join(failed)} ({len(failed)} of "
            f"{len(item.evaluations)} durable evaluations of {item.id})."
        )
        key = signal_key(unit.name, item.id, package.version, failed)
        found.append(Failure(unit.name, item.id, tuple(failed), statement, key))
    if left:
        failed = sorted(left)
        statement = (
            f"Failed against {package.label}: {', '.join(failed)} (no intent item of "
            "the unit names them)."
        )
        key = signal_key(unit.name, "", package.version, failed)
        found.append(Failure(unit.name, "", tuple(failed), statement, key))
    return found


def observe_run(
    spec: RegenSpec,
    units: Sequence[str],
    python: Path,
    *,
    timeout: float,
    path: Path | None = None,
) -> Observed:
    """Run the durable evaluations of `units` against the package that is installed.

    The evaluation files and the records are those of the repository. The package is the
    one that `python` imports: the released package of its environment, or the
    directory `path`. A record names the version of the package and no path of the
    machine. The source tree of the repository is not on the path of the run,
    and a ``pythonpath`` setting of pytest is switched off. A ``conftest.py`` that
    changes the path can still put the source tree first.

    Args:
        spec: The loaded spec.
        units: Unit names or unique suffixes. Empty for every unit that lists an
            evaluation file.
        python: The interpreter of the environment that is observed. It needs pytest.
        timeout: Seconds that the run of one unit may take.
        path: A directory that holds the package, put before the environment.

    Returns:
        Observed: The package, the counts, the failures and the units that could not be
            judged.

    Raises:
        ConfigurationError: If the interpreter does not find the package, or finds it
            in the source tree of the repository while `path` does not name that place.
        SpecError: If a unit is unknown.

    Examples:
        ```{python}
        import shutil
        import sys
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import load_spec, make_sample_repo
        from babregen.observe import observe_run

        with TemporaryDirectory() as tmp:
            root = make_sample_repo(Path(tmp) / "demo")
            released = Path(tmp) / "released"
            shutil.copytree(root / "src", released)
            module = released / "samplepkg/core/calc.py"
            module.write_text(module.read_text().replace("a + b", "a - b"))
            seen = observe_run(
                load_spec(root), [], Path(sys.executable), timeout=120, path=released
            )
            for failure in seen.failures:
                print(failure.intent, failure.statement)
        ```
    """
    chosen = [resolve_unit(spec, name) for name in units] or [
        unit for unit in spec.units.values() if unit.evaluations
    ]
    package = installed_package(spec, python, path)
    if package.in_source_tree and path is None:
        raise ConfigurationError(
            f"{python} imports {package.package} from the source tree of the repository "
            f"({package.place}): install the released package into a fresh environment, "
            "or name the place on purpose with --path"
        )
    place = str(path.resolve()) if path is not None else ""
    tallies: dict[str, Tally] = {}
    output: dict[str, str] = {}
    failures: list[Failure] = []
    unjudged: list[str] = []
    for unit in chosen:
        tally, text = evaluate(
            spec.root,
            unit.evaluations,
            python,
            place,
            timeout,
            requires=unit.requires,
            options=("-o", "pythonpath="),
        )
        tallies[unit.name], output[unit.name] = tally, text
        if tally.errors:
            unjudged.append(unit.name)
        failures += _failures(unit, _failed_names(text), package)
    return Observed(
        package,
        tallies,
        tuple(failures),
        tuple(unjudged),
        output,
        path is not None,
    )


def write_failures(
    spec: RegenSpec,
    observed: Observed,
    *,
    observed_on: date | None = None,
    review_after: date | None = None,
    dry_run: bool = False,
) -> list[tuple[Failure, Written | None, str]]:
    """Write one evidence record for each failure whose signal no record holds.

    A signal that an evidence record holds is not written again, whatever the status of
    that record: a dismissed failure of one version does not come back every night. A
    new version of the package gives a new signal.

    Args:
        spec: The loaded spec.
        observed: What `observe_run` returned.
        observed_on: The date of the records. Defaults to today (UTC).
        review_after: Date after which the check reports the records as due.
        dry_run: Build the records and write nothing.

    Returns:
        list[tuple[Failure, Written | None, str]]: For every failure, in the order of
            `observed`, what was written and the id of the record that holds the signal.
            The written part is ``None`` for a signal that a record held before.

    Examples:
        ```{python}
        import shutil
        import sys
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import load_spec, make_sample_repo
        from babregen.observe import observe_run, write_failures

        with TemporaryDirectory() as tmp:
            root = make_sample_repo(Path(tmp) / "demo")
            released = Path(tmp) / "released"
            shutil.copytree(root / "src", released)
            module = released / "samplepkg/core/calc.py"
            module.write_text(module.read_text().replace("a + b", "a - b"))
            spec = load_spec(root)
            seen = observe_run(spec, [], Path(sys.executable), timeout=120, path=released)
            for failure, written, record in write_failures(spec, seen):
                print(failure.intent, written is not None)
            for failure, written, record in write_failures(load_spec(root), seen):
                print(failure.intent, written is not None)
        ```
    """
    held = {seen.signal: key for key, seen in spec.evidence.items() if seen.signal}
    origin = (
        f"babregen observe run: the durable evaluations against {observed.package.label}, "
        + (
            "in a directory that was named for the run"
            if observed.from_path
            else "installed in the environment of the run"
        )
    )
    done: list[tuple[Failure, Written | None, str]] = []
    for failure in observed.failures:
        if failure.signal in held:
            done.append((failure, None, held[failure.signal]))
            continue
        written = add_evidence(
            spec,
            failure.unit,
            failure.intent or None,
            origin=origin,
            statement=failure.statement,
            observed_on=observed_on,
            review_after=review_after,
            signal=failure.signal,
            dry_run=dry_run,
        )
        held[failure.signal] = written.path.stem
        done.append((failure, written, written.path.stem))
    return done


def queue_document(
    spec: RegenSpec,
    *,
    status: str | None = "observed",
    unit: str | None = None,
    today: date | None = None,
) -> dict[str, object]:
    """The evidence records as the queue that a person works through.

    Args:
        spec: The loaded spec.
        status: The status of the records that are listed: ``observed``, ``promoted``
            or ``dismissed``. ``None`` lists every record.
        unit: List and count only the records of this unit, by its name or a unique
            suffix.
        today: The day that the ages are counted to. Defaults to today (UTC).

    Returns:
        dict[str, object]: The keys ``format``, ``today``, ``counts`` (the number of
            records for each status, whatever `status` says) and ``observations``. An
            observation holds the keys of its record, its ``id`` and ``path``,
            ``days`` (from the date of the observation to the day it was settled, or to
            `today` for an observed record) and ``due`` (observed and past
            ``review_after``). The observations are sorted by date, then by id.

    Raises:
        SpecError: If the unit is unknown.

    Examples:
        ```{python}
        from datetime import date
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import load_spec, make_sample_repo
        from babregen.observe import queue_document
        from babregen.write import add_evidence

        with TemporaryDirectory() as tmp:
            root = make_sample_repo(Path(tmp) / "demo")
            add_evidence(
                load_spec(root),
                "core.calc",
                origin="a report of a user",
                statement="add(2, True) returned 3.",
                observed_on=date(2026, 12, 18),
            )
            queue = queue_document(load_spec(root), today=date(2026, 12, 20))
            print(queue["counts"])
            print(queue["observations"][0]["days"])
        ```
    """
    today = today or datetime.now(UTC).date()
    name = resolve_unit(spec, unit).name if unit else None
    records = [
        seen
        for _, seen in sorted(spec.evidence.items())
        if name is None or seen.unit == name
    ]
    counts = {
        known: sum(1 for seen in records if seen.status == known)
        for known in EVIDENCE_STATUSES
    }
    listed = []
    for seen in sorted(records, key=lambda seen: (seen.date, seen.id)):
        if status is not None and seen.status != status:
            continue
        end = seen.settled or today
        listed.append(
            {
                "id": seen.id,
                "path": seen.source.relative_to(spec.root).as_posix(),
                "unit": seen.unit,
                "intent": seen.intent,
                "date": seen.date.isoformat(),
                "origin": seen.origin,
                "statement": seen.statement,
                "status": seen.status,
                "review_after": (
                    seen.review_after.isoformat() if seen.review_after else None
                ),
                "became": seen.became,
                "signal": seen.signal,
                "settled": seen.settled.isoformat() if seen.settled else None,
                "reason": seen.reason,
                "days": max((end - seen.date).days, 0),
                "due": bool(
                    seen.status == "observed"
                    and seen.review_after
                    and seen.review_after < today
                ),
            }
        )
    return {
        "format": QUEUE_FORMAT,
        "today": today.isoformat(),
        "counts": counts,
        "observations": listed,
    }
