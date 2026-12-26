# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The facts of a study: what its directory below ``regen/runs/`` holds, counted against the plan.

`find_results` finds the results by name, and `study_facts` counts them against the plan of
``regen/ui.toml``: the controls, the mutation analyses, the runs and their
reproduction. `expected_verdict`, `reproduction`, `survivors` and `survivor_count` are the
rules of one record. `study_changes` lists the files of the machine part that are not
committed. Nothing below ``sealed/`` is opened.
"""

from __future__ import annotations

import json
import os
import re
import tomllib
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import babregen._git as _git  # noqa: PLR0402 - the check reads "from babregen import" as the root package
from babregen._tools import ConfigurationError, read_toml
from babregen.limits import Limits, course, machine_of
from babregen.studyplan import Arm, StudyPlan, strict_keys

__all__ = [
    "ACCOUNT",
    "CHANGE_DIR",
    "DEVIATIONS",
    "DEVIATIONS_OF",
    "MISSING",
    "Results",
    "StudyFacts",
    "expected_verdict",
    "failed_runs",
    "find_results",
    "hours_by_host",
    "hours_used",
    "in_order",
    "left_out_id",
    "machine_hours",
    "outcomes",
    "past_stop",
    "planned_changes",
    "read_deviations",
    "read_found",
    "reproduction",
    "study_changes",
    "study_facts",
    "survivor_count",
    "survivors",
    "verdict_of",
]


@dataclass
class Results:
    """What lies below ``regen/runs/``: found by name, nothing read below the two bans."""

    mutations: list[tuple[str, dict]] = field(default_factory=list)
    runs: list[tuple[str, dict]] = field(default_factory=list)
    unreadable: list[tuple[str, str]] = field(default_factory=list)


def read_found(found: Results, root: Path, path: Path) -> dict | None:
    """A table of a file of the project, or ``None`` after noting that it cannot be read:
    one corrupt file shows as unreadable and does not stop the page."""
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        found.unreadable.append((path.relative_to(root).as_posix(), str(exc)))
        return None


_REPEATED = re.compile(r"^(?P<stem>.+)-r(?P<k>[0-9]+)(?P<suffix>\.[^.]+)?$")


def in_order(name: str) -> tuple[str, int]:
    """The key that sorts ``primes.toml`` before ``primes-r2.toml`` and that before
    ``primes-r10.toml``: a repeated result has the name of the first one with ``-r2``,
    ``-r3`` and so on, which the order of the characters puts first. A repeated directory
    is ordered in the same way."""
    found = _REPEATED.match(name)
    if found is None:
        return name, 1
    return found["stem"] + (found["suffix"] or ""), int(found["k"])


_RUN_TABLES = ("generator", "base", "final", "judge", "judged")
"""The keys of a run record that hold a table. A record that was edited by hand and holds
a text or a list there is listed with the files that cannot be read."""


def find_results(root: Path, study: str = "") -> Results:
    """Walk ``regen/runs/`` once: mutation reports and run records.

    A mutation report is a file of ``regen/runs/mutate/`` or, for the study directory
    `study` (a path below the project root), of its directory ``mutation/``. What lies in
    the study comes last in each list, and a repeated report (``-r2``, ``-r3``) comes after
    the one that it repeats, so that the newest result of the study is the one that a row
    of the overview shows. A directory named ``sealed`` or ``proposals`` is never entered.
    """
    found = Results()
    base = root / "regen" / "runs"
    places = [base / "mutate"] + ([root / study / "mutation"] if study else [])
    for here, dirs, files in os.walk(base):
        dirs[:] = sorted(d for d in dirs if d != "sealed")
        rel = Path(here).relative_to(root).as_posix()
        if "run.toml" in files and (
            run := read_found(found, root, Path(here) / "run.toml")
        ):
            odd = [k for k in _RUN_TABLES if k in run and not isinstance(run[k], dict)]
            if odd:
                found.unreadable.append(
                    (f"{rel}/run.toml", f"{', '.join(odd)}: no table, as a run has it")
                )
            else:
                found.runs.append((rel, run))
        if Path(here) in places:
            for name in sorted(files, key=in_order):
                path = Path(here) / name
                if name.endswith(".toml") and (report := read_found(found, root, path)):
                    found.mutations.append((f"{rel}/{name}", report))
    if study:
        prefix = study + "/"
        found.mutations.sort(key=lambda entry: entry[0].startswith(prefix))
    return found


def verdict_of(run: dict) -> str:
    if run.get("status", "completed") != "completed":
        return str(run["status"])  # an aborted run has no verdict
    accepted = run.get("accepted")
    if accepted is True:
        return "accepted"
    return "rejected" if accepted is False else str(run.get("status", "found"))


_RUN_NAME = re.compile(r"-try[0-9]+$")


def expected_verdict(name: str, plan: StudyPlan | None = None) -> str:
    """The verdict that the control `name` must give: what the plan says, else what the
    name states by ``-positive`` or ``-negative``, else ``""``. A repeated control
    (``-r2``) has the expectation of the one it repeats."""
    stem = in_order(name)[0]
    planned = plan.control(stem) if plan is not None else None
    if planned is not None:
        return planned.expected
    if stem.endswith("-positive"):
        return "accepted"
    return "rejected" if stem.endswith("-negative") else ""


@dataclass(frozen=True)
class StudyFacts:
    """What the study directory holds, counted for the walk. Every name is the name of a
    directory or file of the study.

    Attributes:
        controls (dict[str, str]): The verdict of each scored control.
        wrong (tuple[str, ...]): One sentence for each control against its expectation.
        mutated (dict[str, int]): The survivors of each unit, from its newest report.
        reports (dict[str, str]): That report of each unit, as a path below the root.
        arms (dict[Arm, dict[int, list[tuple[str, dict]]]]): The run directories with a
            record, by arm (`babregen.studyplan.Arm`) and then by seed, each list in the
            order of its tries. Without a model in the plan every arm has the model
            ``""``.
        hours (float): The machine hours of all these runs (`hours_used`).
        verdicts (tuple[str, ...]): The runs that have a verdict to reproduce.
        kept (tuple[str, ...]): Those of them that have a rescored copy.
        differ (tuple[str, ...]): Those whose rescored copy gives another result.
    """

    controls: dict[str, str]
    wrong: tuple[str, ...]
    mutated: dict[str, int]
    reports: dict[str, str]
    arms: dict[Arm, dict[int, list[tuple[str, dict]]]]
    hours: float
    verdicts: tuple[str, ...]
    kept: tuple[str, ...]
    differ: tuple[str, ...]


def left_out_id(unit: str, bundle: str, seed: int | str, model: str = "") -> str:
    """The id of the deviation that leaves a seed of an arm out of the study.

    Args:
        unit: The unit of the arm.
        bundle: The bundle of the arm.
        seed: The seed that is left out.
        model: The `babregen.studyplan.StudyPlan.label` of the model of the arm.

    Returns:
        str: An id that ``babregen add deviation --id`` accepts.

    Examples:
        ```{python}
        from babregen.studyfacts import left_out_id

        print(left_out_id("calc.core", "full", 3))
        ```
    """
    which = f"-{model}" if model else ""
    return f"left-out-{bundle}-{unit.replace('.', '_')}{which}-seed{seed}"


def outcomes(
    seeds: Mapping[int, Sequence[object]],
    deviations: Sequence[Mapping[str, object]],
    unit: str,
    bundle: str,
    model: str = "",
) -> dict[int, bool | None]:
    """What the runs of one arm give to the stopping rule (`babregen.limits.course`).

    Args:
        seeds: The runs of the arm by seed: each run a record, or a pair of its
            directory name and its record.
        deviations: The blocks of ``deviations.toml`` (`read_deviations`).
        unit: The unit of the arm.
        bundle: The bundle of the arm.
        model: The `babregen.studyplan.StudyPlan.label` of the model of the arm.

    Returns:
        dict[int, bool | None]: Whether the completed run of each seed was accepted (by
            the table ``judged`` if the record has one), and
            None for a seed that a deviation leaves out (`left_out_id`). A seed with
            neither is missing.

    Examples:
        ```{python}
        from babregen.studyfacts import left_out_id, outcomes

        seeds = {1: [{"status": "completed", "accepted": True}]}
        left = [{"id": left_out_id("calc.core", "full", 2)}]
        print(outcomes(seeds, left, "calc.core", "full"))
        ```
    """
    head = left_out_id(unit, bundle, "", model)
    found: dict[int, bool | None] = {}
    for block in deviations:
        identifier = str(block.get("id", ""))
        tail = identifier.removeprefix(head)
        if tail != identifier and tail.isdigit():
            found[int(tail)] = None
    for seed, runs in seeds.items():
        for run in runs:
            record = run[1] if isinstance(run, tuple) else run
            assert isinstance(record, Mapping)
            judged = record.get("judged")
            accepted = (judged if isinstance(judged, Mapping) else record).get(
                "accepted"
            )
            if record.get("status") == "completed" and isinstance(accepted, bool):
                found[seed] = accepted
                break
    return found


def past_stop(results: Mapping[int, bool | None], limits: Limits) -> frozenset[int]:
    """The seeds whose runs are archived and not counted: those after the stop of an arm,
    and those after a seed that is missing.

    Args:
        results: The outcomes of the arm, as `outcomes` gives them.
        limits: The limits of the rule.

    Returns:
        frozenset[int]: The seeds after the one at which the number of failures or of
            runs stopped the arm, or after the first seed without an outcome.

    Examples:
        ```{python}
        from babregen.limits import Limits
        from babregen.studyfacts import past_stop

        print(sorted(past_stop({1: False, 2: False, 3: True}, Limits(failures=2))))
        ```
    """
    seen: dict[int, bool | None] = {}
    end = limits.first_seed
    while end in results and course(seen, limits).stop == "open":
        seen[end] = results[end]
        end += 1
    return frozenset(seed for seed in results if seed >= end)


def failed_runs(
    study: Path, facts: StudyFacts, plan: StudyPlan
) -> dict[str, list[tuple[int, Path, str]]]:
    """The failed runs of the full bundle that a person can be asked about, by unit.

    The records that a model never saw cannot be blamed, so a run of another bundle is
    not among them; nor is a run after the stop of its arm.

    Args:
        study: The study directory.
        facts: What it holds.
        plan: The plan of the study.

    Returns:
        dict[str, list[tuple[int, Path, str]]]: The seed, the run directory and the label
            of the model of each failed run, in the order of the seeds.

    Raises:
        ConfigurationError: If ``deviations.toml`` cannot be read.

    Examples:
        ```{python}
        from pathlib import Path

        from babregen.studyfacts import Results, failed_runs, study_facts
        from babregen.studyplan import StudyPlan

        plan = StudyPlan()
        print(failed_runs(Path("."), study_facts(Results(), "s", plan), plan))
        ```
    """
    blocks = read_deviations(study / DEVIATIONS)
    failed: dict[str, list[tuple[int, Path, str]]] = {}
    for arm in plan.arms:
        if arm.bundle != "full":
            continue
        seeds = facts.arms.get(arm, {})
        results = outcomes(seeds, blocks, arm.unit, arm.bundle, plan.label(arm.model))
        past = past_stop(results, plan.limits)
        failed.setdefault(arm.unit, []).extend(
            (seed, study / name, plan.label(arm.model))
            for seed, tries in sorted(seeds.items())
            if seed not in past and results.get(seed) is False
            for name, record in tries
            if record.get("accepted") is False
        )
    for mine in failed.values():
        mine.sort(key=lambda run: run[0])
    return failed


def hours_used(records: Iterable[Mapping[str, object]]) -> float:
    """The machine hours of the runs of these records, from ``started`` to ``finished``.

    Args:
        records: The run records; one without both times counts nothing.

    Returns:
        float: The hours.

    Examples:
        ```{python}
        from babregen.studyfacts import hours_used

        run = {"started": "2026-01-01T10:00:00Z", "finished": "2026-01-01T11:30:00Z"}
        print(hours_used([run, {}]))
        ```
    """
    seconds = 0.0
    for record in records:
        try:
            start = datetime.fromisoformat(str(record.get("started", "")))
            end = datetime.fromisoformat(str(record.get("finished", "")))
            seconds += max((end - start).total_seconds(), 0.0)
        except (TypeError, ValueError):
            continue
    return seconds / 3600


def hours_by_host(records: Iterable[Mapping[str, object]]) -> dict[str, float]:
    """The machine hours of these run records for each ``host`` that they name.

    Args:
        records: The run records.

    Returns:
        dict[str, float]: The hours of each host, sorted by name.

    Examples:
        ```{python}
        from babregen.studyfacts import hours_by_host

        run = {"host": "a", "started": "2026-01-01T10:00:00Z",
               "finished": "2026-01-01T11:30:00Z"}
        print(hours_by_host([run]))
        ```
    """
    made: dict[str, list[Mapping[str, object]]] = {}
    for record in records:
        made.setdefault(str(record.get("host", "")), []).append(record)
    return {host: hours_used(mine) for host, mine in sorted(made.items())}


def machine_hours(facts: StudyFacts, plan: StudyPlan) -> dict[int, float]:
    """The hours of the runs of each machine of the plan; a seed says which machine ran.

    Args:
        facts: What the study directory holds.
        plan: The plan of the study.

    Returns:
        dict[int, float]: The hours by the number of the machine, for all machines.

    Examples:
        ```{python}
        from babregen.studyfacts import Results, machine_hours, study_facts
        from babregen.studyplan import StudyPlan

        plan = StudyPlan(machines=2)
        print(machine_hours(study_facts(Results(), "s", plan), plan))
        ```
    """
    if plan.machines == 1:
        return {1: facts.hours}
    mine: dict[int, list[dict]] = {k: [] for k in range(1, plan.machines + 1)}
    for seeds in facts.arms.values():
        for seed, tries in seeds.items():
            number = machine_of(seed, plan.limits, plan.machines)
            mine[number] += [record for _, record in tries]
    return {number: hours_used(records) for number, records in mine.items()}


def _has_verdict(run: Mapping[str, object]) -> bool:
    return (
        run.get("status") == "completed"
        and "accepted" in run
        and isinstance(run.get("final"), Mapping)
    )


def reproduction(run: Mapping[str, object], again: Mapping[str, object] | None) -> str:
    """What the rescored copy `again` says about the run record `run`.

    ``"-"`` if the run has no verdict to reproduce (it is not completed, or has no key
    ``accepted`` or no table ``final``), ``"not done"`` without a copy, ``"reproduced"``
    if the copy has the same verdict and the same ``sha256`` of the final module, else
    ``"differs"``."""
    if not _has_verdict(run):
        return "-"
    if again is None:
        return "not done"
    final, mine = again.get("final"), run["final"]
    same = (
        again.get("accepted") == run["accepted"]
        and isinstance(final, Mapping)
        and isinstance(mine, Mapping)  # _has_verdict made sure of it
        and final.get("sha256") == mine.get("sha256")
    )
    return "reproduced" if same else "differs"


ACCOUNT = ("account.json", "account.md", "account.svg")
"""The files of the account of a study, directly below the study directory."""

CHANGE_DIR = "change"
"""The directory of the planned changes and their rebuilds, below the study directory."""


def planned_changes(study: Path, plan: StudyPlan) -> list[dict]:
    """The planned changes of a study with what was found when they were carried out.

    Args:
        study: The study directory.
        plan: The plan of the study.

    Returns:
        list[dict]: One for each change, with ``name``, the units ``expected`` to be
            stale, the units ``stale`` after the change (None before it is made) and the
            ``rebuilds`` that have a result, each with ``unit`` and ``accepted``; that is
            None for a unit whose every try was aborted.

    Raises:
        ConfigurationError: If a run record cannot be read.

    Examples:
        ```{python}
        from pathlib import Path

        from babregen.studyfacts import planned_changes
        from babregen.studyplan import Change, StudyPlan

        print(planned_changes(Path("s"), StudyPlan(changes=(Change("1-outside"),))))
        ```
    """
    made = []
    for change in plan.changes:
        directory = study / CHANGE_DIR / change.name
        note = directory / "stale.json"
        stale = (
            json.loads(note.read_text(encoding="utf-8"))["stale"]
            if note.is_file()
            else None
        )
        runs: dict[str, list[dict]] = {}
        for path in sorted(directory.glob("*/run.toml")):
            record = read_toml(path)
            runs.setdefault(str(record.get("unit")), []).append(record)
        rebuilds = []
        for unit in change.stale:
            listed = runs.get(unit.split(".", 1)[-1], [])
            done = [r for r in listed if r.get("status") == "completed"]
            aborted = sum(
                r.get("status") == "aborted" and r.get("abort_class") != "interrupted"
                for r in listed
            )
            if done or aborted >= (plan.tries or 3):
                accepted = done[0].get("accepted") is True if done else None
                rebuilds.append({"unit": unit, "accepted": accepted})
        made.append(
            {
                "name": change.name,
                "expected": list(change.stale),
                "stale": stale,
                "rebuilds": rebuilds,
            }
        )
    return made


DEVIATIONS = "deviations.toml"
"""The file of the deviations that a person recorded, directly below the study directory."""

DEVIATIONS_OF = "deviations-machine-{}.toml"
"""That file of a machine other than number 1, one of its own so that branches merge."""

MISSING = "runs-of-other-machines-missing"
"""The id of the deviation that goes on without the runs of other machines."""

_DEVIATION_KEYS: dict[str, type] = {"id": str, "clause": int, "text": str}


def read_deviations(path: Path) -> list[dict]:
    """The ``[[deviation]]`` blocks of the file `path`, as ``babregen add deviation`` writes them.

    For ``deviations.toml`` the blocks of the other machines (`DEVIATIONS_OF`) follow.

    Args:
        path: The file, usually ``<study>/deviations.toml``; it need not exist.

    Returns:
        list[dict]: The blocks in the order of the file, each with ``id``, ``clause`` and
            ``text``; empty if the file does not exist.

    Raises:
        ConfigurationError: If the file is not valid TOML, holds a key that the command
            does not write, or a block lacks one of the three keys or has a value of
            another type. The message names the file.
    """
    if path.name == DEVIATIONS:
        others = sorted(path.parent.glob(DEVIATIONS_OF.format("*")))
    else:
        others = []
    more = [block for other in others for block in read_deviations(other)]
    if not path.exists():
        return more
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError, UnicodeDecodeError) as exc:
        raise ConfigurationError(f"{path}: invalid TOML ({exc})") from exc
    strict_keys(path, data, {"deviation": list}, "")
    blocks = data.get("deviation", [])
    for block in blocks:
        if not isinstance(block, dict):
            raise ConfigurationError(f"{path}: deviation must be an array of tables")
        strict_keys(path, block, _DEVIATION_KEYS, "deviation.")
        missing = [key for key in _DEVIATION_KEYS if key not in block]
        if missing:
            raise ConfigurationError(
                f"{path}: a block [[deviation]] lacks {', '.join(missing)}"
            )
    return blocks + more


def survivors(report: Mapping[str, object]) -> tuple[str, ...]:
    """The ids of the mutants that the mutation report `report` lists as not killed, in
    the order of the report. These are the mutants that the gate asks a verdict for."""
    listed = report.get("mutant")
    return tuple(
        str(m.get("id", ""))
        for m in (listed if isinstance(listed, list) else ())
        if isinstance(m, Mapping) and not m.get("killed")
    )


def survivor_count(report: Mapping[str, object]) -> int | None:
    """The number of survivors that the mutation report `report` counts: ``planted``
    minus ``killed``, or ``None`` if one of the two is no integer. A report that
    ``babregen mutate`` wrote lists as many (`survivors`)."""
    planted, killed = report.get("planted"), report.get("killed")
    if type(planted) is int and type(killed) is int:
        return planted - killed
    return None


def _planned(unit: str, plan: StudyPlan | None) -> str:
    """The unit of the plan that a run record means: a record names a unit without the
    package, a plan with it."""
    found = [u for u in (plan.units if plan else ()) if u.split(".", 1)[-1] == unit]
    return found[0] if len(found) == 1 else unit


def study_facts(
    found: Results, study: str, plan: StudyPlan | None = None
) -> StudyFacts:
    """Count what the study directory `study` holds, from `found`."""
    here: dict[str, dict[str, dict]] = {"run": {}, "control": {}, "rescore": {}}
    parts = {
        study: "run",
        f"{study}/controls": "control",
        f"{study}/rescore": "rescore",
    }
    for rel, data in found.runs:
        part = parts.get(Path(rel).parent.as_posix())
        if part is not None:
            here[part][Path(rel).name] = data
    controls = {name: verdict_of(data) for name, data in here["control"].items()}
    wrong = tuple(
        f"{name} is {got}, expected was {want}"
        for name, got in sorted(controls.items())
        if (want := expected_verdict(name, plan)) and got != want
    )
    mutated: dict[str, int] = {}
    reports: dict[str, str] = {}
    for rel, data in found.mutations:
        if not rel.startswith(f"{study}/mutation/"):
            continue
        count = survivor_count(data)
        if count is not None:
            mutated[str(data.get("unit", ""))] = count
            reports[str(data.get("unit", ""))] = rel
    arms: dict[Arm, dict[int, list[tuple[str, dict]]]] = {}
    runs: dict[str, dict] = {}
    for name, data in sorted(here["run"].items()):
        if data.get("protocol") == "score":
            continue  # a candidate scored by hand is no run of the generator
        runs[name] = data
        generator, inputs = data.get("generator"), data.get("inputs")
        seed = generator.get("seed") if isinstance(generator, dict) else None
        if type(seed) is not int:
            continue
        bundle = inputs.get("bundle", "full") if isinstance(inputs, dict) else "full"
        # a plan that names no model cannot tell the runs of two models apart
        model = str(generator.get("model", "")) if plan and plan.models else ""
        arm = Arm(_planned(str(data.get("unit", "")), plan), str(bundle), model)
        arms.setdefault(arm, {}).setdefault(seed, []).append((name, data))
    verdicts = tuple(name for name, data in runs.items() if _has_verdict(data))
    kept = tuple(name for name in verdicts if name in here["rescore"])
    return StudyFacts(
        controls=controls,
        wrong=wrong,
        mutated=mutated,
        reports=reports,
        arms=arms,
        hours=hours_used(runs.values()),
        verdicts=verdicts,
        kept=kept,
        differ=tuple(
            name
            for name in kept
            if reproduction(runs[name], here["rescore"][name]) == "differs"
        ),
    )


def study_changes(root: Path, study: str, inside: str | None = None) -> list[str]:
    """The files of the machine part of the study that are not committed as they are.

    The machine part is everything below the study directory but the answers of a person,
    the advice of the model and the account, and a run directory that a stopped command left without a
    ``run.toml``, which is no result. A file counts if it is on disk and new or changed against ``HEAD``; a file that git
    ignores does not.

    Args:
        root: The project root.
        study: The study directory below the project root.
        inside: The path of the project inside its repository, with a trailing slash, if
            the caller knows it; asked of git otherwise.

    Returns:
        list[str]: Paths below the project root, sorted.

    Raises:
        ConfigurationError: If git fails.
    """
    where = _git.prefix(root) if inside is None else inside
    names = []
    for state, listed in _git.status_entries(root, [study]):
        if not listed.startswith(where):
            continue
        rel = listed[len(where) :]
        parts = Path(rel).relative_to(study).parts
        if {"sealed", "proposals"} & set(parts):
            continue
        if len(parts) == 1 and parts[0] in ("decisions.toml", "advice.jsonl", *ACCOUNT):
            continue  # written after the runs, and committed by themselves
        if (
            _RUN_NAME.search(parts[0])
            and not (root / study / parts[0] / "run.toml").is_file()
        ):
            continue  # a stopped command left it without a record: no result
        if (root / rel).is_file() and not (root / rel).is_symlink():
            names.append(rel)
        elif "D" in state and not (root / rel).exists():
            names.append(
                rel
            )  # a committed file that was removed: the commit removes it
    return sorted(names)
