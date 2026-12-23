# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The plan of a study: the tracked file ``regen/ui.toml``, loaded strictly.

``regen/ui.toml`` belongs to the project and is committed: the default
protocol of ``run``, the study directory and the plan of a study. The command
``babregen plan`` writes it, through `write_ui`, and so does the graphical interface of the
package babregen-slm. It is not a record. It is read against a fixed table of keys: an
unknown key, a wrong type or a value out of range is a `ConfigurationError` that names the
file. `read_strict`, `strict_keys` and `write_file` are the reader and the writer of such a
file; the settings of one machine, which babregen-slm keeps below the git directory, use
them too.
"""

from __future__ import annotations

import re
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from babregen._tools import ConfigurationError, sampling_problem, write_atomic
from babregen.spec import toml_string

__all__ = [
    "DEFAULT_PROTOCOL",
    "FORMAT",
    "REASONING",
    "RESERVED",
    "SETUP_FILES",
    "SOURCES",
    "TEMPLATES",
    "VERDICTS",
    "Change",
    "Control",
    "Follows",
    "Generator",
    "StudyPlan",
    "UiConfig",
    "dump_ui",
    "load_plan",
    "load_ui",
    "plan_words",
    "read_strict",
    "strict_keys",
    "ui_path",
    "ui_unchanged",
    "write_file",
    "write_ui",
]

FORMAT = 1
"""The number both files start with, as ``format = 1``."""

DEFAULT_PROTOCOL = "regen-protocol"
"""The default ``--protocol`` of ``run``: the id of a decision record."""

RESERVED = ("mutate", "gate", "coding", "context", "schemas")
"""The directories below ``regen/runs/`` that the interface fills without a study; none of
them can be the study directory."""

_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)*")
_PROTOCOL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")


VERDICTS = ("accepted", "rejected")
"""The verdicts that a control of the plan can be expected to give."""

SETUP_FILES = ("model-sha256.txt", "pytest.log")
"""The files of the setup that the interface knows a command for: the hash of the model
file, and the log of the test suite."""

SOURCES = ("module", "docstring")
"""What the interface can make the candidate of a control from: the module of the unit
as HEAD holds it, or the docstring of that module alone."""


@dataclass(frozen=True)
class Change:
    """One change of the records after the runs, with the units it must make stale.

    A study makes the change, asks ``babregen stale`` and regenerates what it names. The
    output and the runs lie in ``<study>/change/<name>/``.

    Attributes:
        name (str): The name of the directory of the change, such as ``2-unit``.
        stale (tuple[str, ...]): The units that the protocol expects to be stale after
            the change; empty if it expects none.

    Examples:
        ```{python}
        from babregen.studyplan import Change

        print(Change("2-unit", ("mathregen.fibonacci",)))
        ```
    """

    name: str
    stale: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not _PROTOCOL.fullmatch(self.name):
            raise ValueError(
                f"plan: change {self.name!r} is not the name of a directory"
            )
        for unit in self.stale:
            if not isinstance(unit, str) or not _NAME.fullmatch(unit):
                raise ValueError(
                    f"plan: change {self.name}: {unit!r} is not a dotted name"
                )
        if len(set(self.stale)) != len(self.stale):
            raise ValueError(f"plan: change {self.name} lists a unit twice")


@dataclass(frozen=True)
class Control:
    """One control of the plan of a study.

    Attributes:
        name (str): The name of the candidate file without ``.py``, which is the name of
            the directory of the control below ``controls/``.
        unit (str): The unit that the candidate is scored for.
        expected (str): The verdict that the control must give, one of `VERDICTS`.
        source (str): What the candidate file is made from, one of `SOURCES`; ``""`` if
            the file is written by hand or is a tracked file of the project.

    """

    name: str
    unit: str
    expected: str
    source: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not _PROTOCOL.fullmatch(self.name):
            raise ValueError(f"plan: control {self.name!r} is not the name of a file")
        if not isinstance(self.unit, str) or not _NAME.fullmatch(self.unit):
            raise ValueError(f"plan: control {self.name}: unit must be a dotted name")
        if self.expected not in VERDICTS:
            raise ValueError(
                f"plan: control {self.name}: expected must be one of: "
                + ", ".join(VERDICTS)
            )
        if self.source and self.source not in SOURCES:
            raise ValueError(
                f"plan: control {self.name}: source must be one of: "
                + ", ".join(SOURCES)
            )


TEMPLATES = ("chatml", "mistral", "qwen4")
"""The prompt formats of ``babregen run``; a test keeps them equal to those of the driver."""

REASONING = ("off", "on", "none")
"""The reasoning modes of ``babregen run``."""

_SHA256 = re.compile(r"[0-9a-f]{64}")


@dataclass(frozen=True)
class Generator:
    """The generator of the runs of a study: the table ``[plan.generator]``.

    The protocol record states these values in words. The table repeats them, so that a
    tool can fill them in and compare them with the settings of a machine and with what
    a run recorded. A value that is left out is open.

    Attributes:
        model (str): The identifier of the model, as the model server names it.
        model_sha256 (str): The SHA-256 of the model file, 64 hexadecimal digits.
        context_length (int | None): The context length the model is loaded with.
        template (str): The prompt format, one of `TEMPLATES`.
        reasoning (str): The reasoning mode, one of `REASONING`.
        temperature (float | None): The sampling temperature, finite and not negative;
            ``None`` if the plan leaves it open.
        top_p (float | None): The nucleus sampling threshold, above 0 and at most 1.
        top_k (int | None): The number of most likely tokens sampled from, not negative.
        score_timeout (float | None): The seconds that one scoring call may take, the
            ``--score-timeout`` of ``run``: positive and finite.

    """

    model: str = ""
    model_sha256: str = ""
    context_length: int | None = None
    template: str = ""
    reasoning: str = ""
    temperature: float | None = None
    top_p: float | None = None
    top_k: int | None = None
    score_timeout: float | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.model, str) or "\n" in self.model:
            raise ValueError("plan: generator: model must be one line of text")
        if self.model_sha256 and not _SHA256.fullmatch(self.model_sha256):
            raise ValueError(
                "plan: generator: model_sha256 must be 64 hexadecimal digits in lower case"
            )
        _count("generator: context_length", self.context_length)
        if self.template and self.template not in TEMPLATES:
            raise ValueError(
                "plan: generator: template must be one of: " + ", ".join(TEMPLATES)
            )
        if self.reasoning and self.reasoning not in REASONING:
            raise ValueError(
                "plan: generator: reasoning must be one of: " + ", ".join(REASONING)
            )
        for key in _SAMPLING:
            value = getattr(self, key)
            if value is None:
                continue
            wanted = int if key == "top_k" else (int, float)
            if isinstance(value, bool) or not isinstance(value, wanted):
                raise ValueError(  # noqa: TRY004
                    f"plan: generator: {key} must be "
                    + ("a whole number" if key == "top_k" else "a number")
                )
            if (problem := sampling_problem(key, value)) is not None:
                raise ValueError(f"plan: generator: {key} {problem}, got {value}")

    def options(self) -> list[str]:
        """The generator as the arguments of ``babregen run``.

        The options come in the order of the help of ``run``: the model, its hash, the
        context length, the template, the reasoning mode, the time limit of a scoring
        call and the sampling. A value that is open is left out.

        Returns:
            list[str]: The option names, each followed by its value.

        Examples:
            ```{python}
            from babregen.studyplan import Generator

            print(Generator(model="m", template="qwen4", top_k=20).options())
            ```
        """
        options: list[str] = []
        for key in _OPTION_ORDER:
            if (value := getattr(self, key)) not in ("", None):
                options += ["--" + key.replace("_", "-"), str(value)]
        return options


_SAMPLING = ("score_timeout", "temperature", "top_p", "top_k")
_OPTION_ORDER = (
    "model",
    "model_sha256",
    "context_length",
    "template",
    "reasoning",
    *_SAMPLING,
)


def _count(label: str, value: object, low: int = 1) -> None:
    if value is not None and (
        isinstance(value, bool) or not isinstance(value, int) or value < low
    ):
        raise ValueError(f"plan: {label} must be a whole number of at least {low}")


@dataclass(frozen=True)
class Follows:
    """The study before this one: the table ``[plan.follows]``.

    Attributes:
        study (str): The name of the earlier study directory below ``regen/runs/``.
        improve (str): The name of the directory of `babregen improve` whose accepted
            suggestions were applied between the two studies; ``""`` for none.

    Examples:
        ```{python}
        from babregen.studyplan import Follows

        print(Follows("study", "study-improve"))
        ```
    """

    study: str
    improve: str = ""

    def __post_init__(self) -> None:
        for key, name in (("study", self.study), ("improve", self.improve)):
            if (name or key == "study") and not _PROTOCOL.fullmatch(str(name)):
                raise ValueError(
                    f"plan: follows: {key} {name!r} is not the name of a directory "
                    "below regen/runs/"
                )


@dataclass(frozen=True)
class StudyPlan:
    """The plan of a study as data: the table ``[plan]`` of ``regen/ui.toml``.

    The protocol record states the plan in words and stays the authority. This table
    repeats what the interface must count and compare: without it no page can say "2 of
    7", fill a form or refuse a value that the protocol does not name.

    Attributes:
        controls (tuple[Control, ...]): The controls, in the order they are scored.
        units (tuple[str, ...]): The units of the mutation analysis and of the runs.
        seeds (tuple[int, ...]): The seeds; each unit runs once with each seed.
        mutate_timeout (int | None): The time limit of one evaluation run of ``mutate``,
            in seconds; ``None`` if the plan leaves it open.
        attempts (int | None): The attempts of one run; ``None`` if left open.
        tries (int | None): The most tries of one unit and seed, counting the aborted
            ones; ``None`` if left open.
        setup (tuple[str, ...]): The names of the files that the study wants below
            ``<study>/setup/`` before its first run, such as `SETUP_FILES`.
        repetitions (tuple[tuple[str, int], ...]): The completed runs that the protocol
            repeats once, each as unit and seed. They come after the runs.
        generator (Generator | None): The generator of the runs; ``None`` if the plan
            leaves it open.
        changes (tuple[Change, ...]): The changes of the records that the study makes
            after its runs, each with the units that it must make stale.
        follows (Follows | None): The study before this one, with which the report
            compares the counts; ``None`` for a first study.

    """

    controls: tuple[Control, ...] = ()
    units: tuple[str, ...] = ()
    seeds: tuple[int, ...] = ()
    mutate_timeout: int | None = None
    attempts: int | None = None
    tries: int | None = None
    setup: tuple[str, ...] = ()
    repetitions: tuple[tuple[str, int], ...] = ()
    generator: Generator | None = None
    changes: tuple[Change, ...] = ()
    follows: Follows | None = None

    def __post_init__(self) -> None:
        names = [c.name for c in self.changes]
        if len(set(names)) != len(names):
            raise ValueError("plan: changes names a change twice")
        for change in self.changes:
            for unit in change.stale:
                if unit not in self.units:
                    raise ValueError(
                        f"plan: change {change.name}: {unit} is no unit of the plan"
                    )
        for name in self.setup:
            if not isinstance(name, str) or not _PROTOCOL.fullmatch(name):
                raise ValueError(f"plan: setup: {name!r} is not the name of a file")
        if len(set(self.setup)) != len(self.setup):
            raise ValueError("plan: setup lists a file twice")
        names = [c.name for c in self.controls]
        if len(set(names)) != len(names):
            raise ValueError("plan: controls names a control twice")
        for unit in self.units:
            if not isinstance(unit, str) or not _NAME.fullmatch(unit):
                raise ValueError(f"plan: unit {unit!r} is not a dotted name")
        if len(set(self.units)) != len(self.units):
            raise ValueError("plan: units lists a unit twice")
        for seed in self.seeds:
            _count("a seed", seed, 0)
        if len(set(self.seeds)) != len(self.seeds):
            raise ValueError("plan: seeds lists a seed twice")
        _count("mutate_timeout", self.mutate_timeout)
        _count("attempts", self.attempts)
        _count("tries", self.tries)
        for again in self.repetitions:
            if again not in self.runs:
                raise ValueError(
                    f"plan: the repetition of {again[0]}, seed {again[1]} repeats no "
                    "run of the plan (its unit must be one of units and its seed one "
                    "of seeds)"
                )
        if len(set(self.repetitions)) != len(self.repetitions):
            raise ValueError("plan: repetitions names a run twice")

    @property
    def runs(self) -> tuple[tuple[str, int], ...]:
        """The planned runs as (unit, seed), unit by unit, without the repetitions."""
        return tuple((unit, seed) for unit in self.units for seed in self.seeds)

    @property
    def planned(self) -> int:
        """How many completed runs the plan asks for: the runs and the repetitions."""
        return len(self.runs) + len(self.repetitions)

    def control(self, name: str) -> Control | None:
        """The control with this name, or ``None``."""
        return next((c for c in self.controls if c.name == name), None)


@dataclass(frozen=True, kw_only=True)
class UiConfig:
    """The content of ``regen/ui.toml``.

    Attributes:
        protocol (str): The default ``--protocol`` of ``run``.
        study (str): The name of the study directory below ``regen/runs/``; ``""`` if the
            project has none. With a study, the steps of the interface write into the
            places that ``babregen report`` reads.
        plan (StudyPlan | None): The plan of the study as data, or ``None`` if the file
            has no table ``[plan]``: the interface then cannot count against a plan.

    """

    protocol: str = DEFAULT_PROTOCOL
    study: str = ""
    plan: StudyPlan | None = None

    def __post_init__(self) -> None:
        if not _PROTOCOL.fullmatch(self.protocol):
            raise ValueError(f"protocol {self.protocol!r} is not a decision id")
        if self.study and (
            not _PROTOCOL.fullmatch(self.study) or self.study.lower() in RESERVED
        ):
            raise ValueError(
                f"study {self.study!r} is not the name of a study directory below "
                f"regen/runs/ (letters, digits, dot, dash and underscore; not one of "
                f"{', '.join(RESERVED)})"
            )
        if self.plan is not None and not self.study:
            raise ValueError("plan: a plan needs the study directory (key study)")

    @property
    def study_dir(self) -> str:
        """The study directory below the project root, or ``""`` without a study."""
        return f"regen/runs/{self.study}" if self.study else ""


def ui_path(root: Path) -> Path:
    """The path of ``regen/ui.toml`` of the project at `root`."""
    return root / "regen" / "ui.toml"


_TYPES: dict[type, str] = {
    int: "an integer",
    float: "a number",
    str: "a string",
    list: "an array",
    dict: "a table",
}


def read_strict(path: Path, keys: Mapping[str, type]) -> dict[str, Any]:
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise ConfigurationError(f"{path}: invalid TOML ({exc})") from exc
    except UnicodeDecodeError as exc:
        raise ConfigurationError(f"{path}: not UTF-8 text ({exc.reason})") from exc
    except OSError as exc:
        raise ConfigurationError(f"{path}: cannot read the file ({exc})") from exc
    strict_keys(path, data, {"format": int, **keys}, "")
    if data.get("format") != FORMAT:
        raise ConfigurationError(f"{path}: format must be {FORMAT}")
    return data


def strict_keys(
    path: Path, data: Mapping[str, Any], keys: Mapping[str, type], where: str
):
    for key, value in data.items():
        if key not in keys:
            allowed = ", ".join(sorted(keys))
            raise ConfigurationError(
                f"{path}: unknown key {where}{key!r}; the keys are: {allowed}"
            )
        wanted = keys[key]
        kinds = (int, float) if wanted is float else (wanted,)
        if (
            not isinstance(value, kinds)
            or isinstance(value, bool)
            and wanted is not bool
        ):
            raise ConfigurationError(f"{path}: {where}{key} must be {_TYPES[wanted]}")


def load_ui(root: Path) -> UiConfig:
    """Load ``regen/ui.toml`` of the project at `root`; the defaults if it does not exist.

    Args:
        root: The project root.

    Returns:
        UiConfig: The protocol, the study directory and the plan.

    Raises:
        ConfigurationError: If the file is not valid TOML, has no ``format = 1``, holds
            an unknown key or a value of the wrong type.

    """
    path = ui_path(root)
    if not path.is_file():
        return UiConfig()
    if re.search(r"^pilots\s*=", path.read_text(encoding="utf-8"), re.MULTILINE):
        raise ConfigurationError(
            f"{path}: pilots is no longer a key of this file since babregen 0.14; "
            f"delete the line"
        )
    data = read_strict(path, {"protocol": str, "study": str, "plan": dict})
    try:
        return UiConfig(
            protocol=data.get("protocol", DEFAULT_PROTOCOL),
            study=data.get("study", ""),
            plan=_plan(path, data["plan"]) if "plan" in data else None,
        )
    except ValueError as exc:
        raise ConfigurationError(f"{path}: {exc}") from exc


def load_plan(text: str, name: str) -> StudyPlan:
    """Read the plan of a study from the text of a plan file.

    A plan file is TOML with the one table ``[plan]``, written as it stands in
    ``regen/ui.toml``. It is read as strictly as that file.

    Args:
        text: The text of the file.
        name: How a message names the file.

    Returns:
        StudyPlan: The plan.

    Raises:
        ConfigurationError: If the text is not valid TOML, holds another key than
            ``plan``, or the table holds an unknown key or an odd value.

    """
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise ConfigurationError(f"{name}: invalid TOML ({exc})") from exc
    strict_keys(Path(name), data, {"plan": dict}, "")
    if "plan" not in data:
        raise ConfigurationError(f"{name}: the file holds no table [plan]")
    try:
        return _plan(Path(name), data["plan"])
    except ValueError as exc:
        raise ConfigurationError(f"{name}: {exc}") from exc


def plan_words(plan: StudyPlan) -> list[str]:
    """The plan in words, one line for each thing that the protocol record states too.

    The lines are for a person who compares the table with the clauses of the record:
    the controls with their verdicts, the units, the seeds and the number of runs, the
    repetitions, the limits and the files of the setup. A value that the plan leaves
    open is said to be open.
    """

    def some(n: int, one: str, many: str) -> str:
        return f"{n} {one if n == 1 else many}"

    lines = [
        f"controls: {len(plan.controls)}"
        + "".join(
            f"\n  {c.name} ({c.unit}): must be {c.expected}"
            + (f", made from the {c.source} of the unit" if c.source else "")
            for c in plan.controls
        ),
        f"units: {', '.join(plan.units) or 'none'}",
        f"seeds: {', '.join(str(x) for x in plan.seeds) or 'none'}",
        f"runs: {some(len(plan.runs), 'run', 'runs')}, one for each unit and seed"
        + (
            f", and {some(len(plan.repetitions), 'repetition', 'repetitions')}: "
            + "; ".join(f"{unit}, seed {seed}" for unit, seed in plan.repetitions)
            if plan.repetitions
            else ", no repetition"
        ),
    ]
    for key, label, unit in (
        ("mutate_timeout", "time limit of the mutation analysis", " seconds"),
        ("attempts", "attempts of a run", ""),
        ("tries", "tries of one unit and seed after an aborted run", ""),
    ):
        value = getattr(plan, key)
        lines.append(f"{label}: {'open' if value is None else f'{value}{unit}'}")
    lines.append(f"files of the setup: {', '.join(plan.setup) or 'none'}")
    made = plan.generator
    if made is None:
        lines.append("generator: open")
    else:
        lines.append(
            f"generator: model {made.model or 'open'}, SHA-256 of the model file "
            f"{made.model_sha256 or 'open'}, context length "
            f"{made.context_length or 'open'}, template {made.template or 'open'}, "
            f"reasoning {made.reasoning or 'open'}"
            + "".join(
                f", {label} {getattr(made, key)}{unit}"
                for key, label, unit in _SAMPLING_WORDS
                if getattr(made, key) is not None
            )
        )
    if plan.follows is not None:
        lines.append(
            f"follows: the study regen/runs/{plan.follows.study}"
            + (
                f", after the suggestions of regen/runs/{plan.follows.improve}"
                if plan.follows.improve
                else ""
            )
        )
    if plan.changes:
        lines.append(
            f"changes after the runs: {len(plan.changes)}: "
            + "; ".join(
                f"{change.name} makes "
                + (", ".join(change.stale) if change.stale else "no unit")
                + " stale"
                for change in plan.changes
            )
        )
    return lines


_SAMPLING_WORDS = (
    ("temperature", "temperature", ""),
    ("top_p", "top-p", ""),
    ("top_k", "top-k", ""),
    ("score_timeout", "time limit of a scoring call", " seconds"),
)

_PLAN_KEYS: dict[str, type] = {
    "controls": list,
    "units": list,
    "seeds": list,
    "mutate_timeout": int,
    "attempts": int,
    "tries": int,
    "setup": list,
    "repetitions": list,
    "generator": dict,
    "changes": list,
    "follows": dict,
}
_FOLLOWS_KEYS: dict[str, type] = {"study": str, "improve": str}
_CHANGE_KEYS: dict[str, type] = {"name": str, "stale": list}
_GENERATOR_KEYS: dict[str, type] = {
    "model": str,
    "model_sha256": str,
    "context_length": int,
    "template": str,
    "reasoning": str,
    "temperature": float,
    "top_p": float,
    "top_k": int,
    "score_timeout": float,
}
_REPETITION_KEYS: dict[str, type] = {"unit": str, "seed": int}
_CONTROL_KEYS: dict[str, type] = {"name": str, "unit": str, "expected": str}
_CONTROL_OPTIONAL: dict[str, type] = {"source": str}


def _plan(path: Path, table: Mapping[str, Any]) -> StudyPlan:
    """The table ``[plan]``, read as strictly as the rest of the file."""
    strict_keys(path, table, _PLAN_KEYS, "plan.")
    controls = []
    for entry in table.get("controls", []):
        if not isinstance(entry, dict):
            raise ConfigurationError(
                f"{path}: plan.controls must be an array of tables"
            )
        strict_keys(path, entry, _CONTROL_KEYS | _CONTROL_OPTIONAL, "plan.controls.")
        missing = [key for key in _CONTROL_KEYS if key not in entry]
        if missing:
            raise ConfigurationError(
                f"{path}: a control of plan.controls lacks {', '.join(missing)}"
            )
        controls.append(
            Control(
                entry["name"],
                entry["unit"],
                entry["expected"],
                entry.get("source", ""),
            )
        )
    repetitions = []
    for entry in table.get("repetitions", []):
        if not isinstance(entry, dict):
            raise ConfigurationError(
                f"{path}: plan.repetitions must be an array of tables"
            )
        strict_keys(path, entry, _REPETITION_KEYS, "plan.repetitions.")
        missing = [key for key in _REPETITION_KEYS if key not in entry]
        if missing:
            raise ConfigurationError(
                f"{path}: a repetition of plan.repetitions lacks {', '.join(missing)}"
            )
        repetitions.append((entry["unit"], entry["seed"]))
    changes = []
    for entry in table.get("changes", []):
        if not isinstance(entry, dict):
            raise ConfigurationError(f"{path}: plan.changes must be an array of tables")
        strict_keys(path, entry, _CHANGE_KEYS, "plan.changes.")
        missing = [key for key in _CHANGE_KEYS if key not in entry]
        if missing:
            raise ConfigurationError(
                f"{path}: a change of plan.changes lacks {', '.join(missing)}"
            )
        changes.append(Change(entry["name"], tuple(entry["stale"])))
    follows = None
    if "follows" in table:
        strict_keys(path, table["follows"], _FOLLOWS_KEYS, "plan.follows.")
        if "study" not in table["follows"]:
            raise ConfigurationError(f"{path}: plan.follows lacks study")
        follows = Follows(**table["follows"])
    return StudyPlan(
        tuple(controls),
        tuple(table.get("units", [])),
        tuple(table.get("seeds", [])),
        table.get("mutate_timeout"),
        table.get("attempts"),
        table.get("tries"),
        tuple(table.get("setup", [])),
        tuple(repetitions),
        _generator(path, table["generator"]) if "generator" in table else None,
        tuple(changes),
        follows,
    )


def _generator(path: Path, table: Mapping[str, Any]) -> Generator:
    """The table ``[plan.generator]``; a key that is there holds a value."""
    strict_keys(path, table, _GENERATOR_KEYS, "plan.generator.")
    for key in ("model", "model_sha256", "template", "reasoning"):
        if key in table and not table[key]:
            raise ConfigurationError(
                f"{path}: plan: generator: {key} must not be empty"
            )
    return Generator(
        table.get("model", ""),
        table.get("model_sha256", ""),
        table.get("context_length"),
        table.get("template", ""),
        table.get("reasoning", ""),
        table.get("temperature"),
        table.get("top_p"),
        table.get("top_k"),
        table.get("score_timeout"),
    )


def dump_ui(config: UiConfig) -> str:
    """The text of ``regen/ui.toml`` for `config`; ``study`` and the table ``[plan]`` are
    left out if not set."""
    study = f"study = {toml_string(config.study)}\n" if config.study else ""
    return (
        "# Written by `babregen plan` and by `babregen-slm start`; no line is typed by hand.\n"
        f"format = {FORMAT}\n"
        f"protocol = {toml_string(config.protocol)}\n"
        f"{study}"
        f"{_dump_plan(config.plan) if config.plan is not None else ''}"
    )


def _dump_plan(plan: StudyPlan) -> str:
    lines = [
        "",
        "# The plan of the study as data. The protocol record states it in words.",
        "[plan]",
        f"units = [{', '.join(toml_string(u) for u in plan.units)}]",
        f"seeds = [{', '.join(str(s) for s in plan.seeds)}]",
    ]
    for key in ("mutate_timeout", "attempts", "tries"):
        if (value := getattr(plan, key)) is not None:
            lines.append(f"{key} = {value}")
    if plan.setup:
        lines.append(f"setup = [{', '.join(toml_string(n) for n in plan.setup)}]")
    for control in plan.controls:
        lines += [
            "",
            "[[plan.controls]]",
            f"name = {toml_string(control.name)}",
            f"unit = {toml_string(control.unit)}",
            f"expected = {toml_string(control.expected)}",
        ]
        if control.source:
            lines.append(f"source = {toml_string(control.source)}")
    if (made := plan.generator) is not None:
        # before the arrays of tables: a table after them would belong to the last one
        at = lines.index("[plan]") + 1
        while at < len(lines) and lines[at]:
            at += 1
        table = ["", "[plan.generator]"]
        for key in _OPTION_ORDER:
            value = getattr(made, key)
            if value not in ("", None):
                shown = toml_string(value) if isinstance(value, str) else repr(value)
                table.append(f"{key} = {shown}")
        lines[at:at] = table
    if plan.follows is not None:
        # a table of its own: before the arrays of tables, as the generator
        at = next(
            (n - 1 for n, line in enumerate(lines) if line.startswith("[[")),
            len(lines),
        )
        table = ["", "[plan.follows]", f"study = {toml_string(plan.follows.study)}"]
        if plan.follows.improve:
            table.append(f"improve = {toml_string(plan.follows.improve)}")
        lines[at:at] = table
    for unit, seed in plan.repetitions:
        lines += [
            "",
            "[[plan.repetitions]]",
            f"unit = {toml_string(unit)}",
            f"seed = {seed}",
        ]
    for change in plan.changes:
        lines += [
            "",
            "[[plan.changes]]",
            f"name = {toml_string(change.name)}",
            f"stale = [{', '.join(toml_string(u) for u in change.stale)}]",
        ]
    return "\n".join(lines) + "\n"


def write_file(path: Path, text: str, mode: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    write_atomic(path, text.encode("utf-8"), mode)


def write_ui(root: Path, config: UiConfig) -> Path:
    """Write ``regen/ui.toml`` of the project at `root`; return its path.

    The file is replaced in one step, so a reader never sees half of it.
    """
    path = ui_path(root)
    if not ui_unchanged(root, config):
        write_file(path, dump_ui(config), 0o644)
    return path


def ui_unchanged(root: Path, config: UiConfig) -> bool:
    """Whether ``regen/ui.toml`` exists and says exactly what `config` says.

    `write_ui` leaves such a file as it is. The file is tracked and may be written by hand,
    with a comment or another layout, and a study freezes it: a save that changes nothing
    must not make the tree dirty.
    """
    try:
        return ui_path(root).is_file() and load_ui(root) == config
    except ConfigurationError:
        return False
