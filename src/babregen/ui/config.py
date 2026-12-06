# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The two configuration files of the browser interface, loaded strictly.

``regen/ui.toml`` belongs to the project and is committed: the chosen pilots, the default
protocol of ``local``, the study directory and the plan of a study. The interface and the
command ``babregen plan`` write it, through `write_ui`. ``machine.toml`` belongs to one
clone on one machine, lives below the git directory and can never be committed: the port of
the server and the options of ``local``. Neither is a record. Both are read against a fixed
table of keys: an unknown key, a wrong type or a value out of range is a
`ConfigurationError` that names the file.
"""

from __future__ import annotations

import os
import re
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from babregen._tools import ConfigurationError
from babregen.spec import toml_string

__all__ = [
    "DEFAULT_PORT",
    "DEFAULT_PROTOCOL",
    "FORMAT",
    "REASONING",
    "RESERVED",
    "TEMPLATES",
    "VERDICTS",
    "Control",
    "LocalOptions",
    "MachineConfig",
    "StudyPlan",
    "UiConfig",
    "dump_ui",
    "load_machine",
    "load_plan",
    "load_ui",
    "machine_from_fields",
    "machine_path",
    "plan_words",
    "ui_path",
    "ui_unchanged",
    "write_machine",
    "write_ui",
]

FORMAT = 1
"""The number both files start with, as ``format = 1``."""

DEFAULT_PORT = 8765
"""The port of the server until the person changes it in the settings."""

DEFAULT_PROTOCOL = "regen-protocol"
"""The default ``--protocol`` of ``local``: the id of a decision record."""

TEMPLATES = ("chatml", "mistral", "qwen4")
"""The values of ``--template`` of ``local``. The command line is the source; a test compares."""

REASONING = ("off", "on", "none")
"""The values of ``--reasoning`` of ``local``. The command line is the source; a test compares."""

RESERVED = ("mutate", "gate", "coding", "context", "schemas")
"""The directories below ``regen/runs/`` that the interface fills without a study; none of
them can be the study directory."""

_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)*")
_PROTOCOL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
_SHA = re.compile(r"[0-9a-fA-F]{64}")
_LOCAL_HOSTS = ("127.0.0.1", "localhost", "::1")
_ENDPOINT = re.compile(
    r"http://(?P<host>[A-Za-z0-9.-]+|\[[0-9A-Fa-f:]+\])(?::(?P<port>[0-9]{1,5}))?/?"
)
"""The whole text of an endpoint, as the step ``local`` reads it (`drivers.local`): the
settings refuse what that step would refuse when it runs."""


def _oneline(label: str, value: object) -> str:
    if not isinstance(value, str) or not value.strip() or "\n" in value:
        raise ValueError(f"{label} must be one non-empty line of text")
    return value


VERDICTS = ("accepted", "rejected")
"""The verdicts that a control of the plan can be expected to give."""

SETUP_FILES = ("model-sha256.txt", "pytest.log")
"""The files of the setup that the interface knows a command for: the hash of the model
file, and the log of the test suite."""

SOURCES = ("module", "docstring")
"""What the interface can make the candidate of a control from: the module of the unit
as HEAD holds it, or the docstring of that module alone."""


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


def _count(label: str, value: object, low: int = 1) -> None:
    if value is not None and (
        isinstance(value, bool) or not isinstance(value, int) or value < low
    ):
        raise ValueError(f"plan: {label} must be a whole number of at least {low}")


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

    """

    controls: tuple[Control, ...] = ()
    units: tuple[str, ...] = ()
    seeds: tuple[int, ...] = ()
    mutate_timeout: int | None = None
    attempts: int | None = None
    tries: int | None = None
    setup: tuple[str, ...] = ()
    repetitions: tuple[tuple[str, int], ...] = ()

    def __post_init__(self) -> None:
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


@dataclass(frozen=True)
class UiConfig:
    """The content of ``regen/ui.toml``.

    Attributes:
        pilots (tuple[str, ...]): Dotted names of the package directories where babregen
            is applied; each starts with the package of the architecture record.
        protocol (str): The default ``--protocol`` of ``local``.
        study (str): The name of the study directory below ``regen/runs/``; ``""`` if the
            project has none. With a study, the steps of the interface write into the
            places that ``babregen report`` reads.
        plan (StudyPlan | None): The plan of the study as data, or ``None`` if the file
            has no table ``[plan]``: the interface then cannot count against a plan.

    """

    pilots: tuple[str, ...] = ()
    protocol: str = DEFAULT_PROTOCOL
    study: str = ""
    plan: StudyPlan | None = None

    def __post_init__(self) -> None:
        for pilot in self.pilots:
            if not _NAME.fullmatch(pilot):
                raise ValueError(f"pilot {pilot!r} is not a dotted package name")
        if len(set(self.pilots)) != len(self.pilots):
            raise ValueError("pilots lists a package twice")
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


@dataclass(frozen=True)
class LocalOptions:
    """The options of ``local`` that belong to this machine; ``None`` means not set.

    Attributes:
        model (str | None): Model identifier of the model server.
        model_sha256 (str | None): SHA-256 of the model file, 64 hexadecimal digits.
        context_length (int | None): Context length the model was loaded with.
        endpoint (str | None): URL of the model server; only a local address.
        template (str | None): The prompt format, one of `TEMPLATES`.
        reasoning (str | None): The reasoning mode, one of `REASONING`.

    """

    model: str | None = None
    model_sha256: str | None = None
    context_length: int | None = None
    endpoint: str | None = None
    template: str | None = None
    reasoning: str | None = None

    def __post_init__(self) -> None:
        if self.model is not None:
            text = _oneline("model", self.model)
            if text.startswith("-"):
                raise ValueError("model must not start with a dash")
        if self.model_sha256 is not None and not _SHA.fullmatch(self.model_sha256):
            raise ValueError("model_sha256 must be 64 hexadecimal digits")
        if self.context_length is not None and (
            isinstance(self.context_length, bool)
            or not isinstance(self.context_length, int)
            or self.context_length < 1
        ):
            raise ValueError("context_length must be a positive integer")
        if self.endpoint is not None:
            found = _ENDPOINT.fullmatch(_oneline("endpoint", self.endpoint))
            host = found["host"].lower().strip("[]") if found else ""
            port = int(found["port"] or 80) if found else 0
            if host not in _LOCAL_HOSTS or not 0 < port < 65536:
                raise ValueError(
                    "endpoint must be an address of this machine: "
                    "http://localhost:PORT, http://127.0.0.1:PORT or http://[::1]:PORT, "
                    "with nothing after the port (no path such as /v1, no https, no "
                    "user). This is the rule of the step local"
                )
        for name, value, allowed in (
            ("template", self.template, TEMPLATES),
            ("reasoning", self.reasoning, REASONING),
        ):
            if value is not None and value not in allowed:
                raise ValueError(f"{name} must be one of: {', '.join(allowed)}")


@dataclass(frozen=True)
class MachineConfig:
    """The content of ``machine.toml``.

    Attributes:
        port (int | None): The port of the server; ``None`` means `DEFAULT_PORT`.
        local (LocalOptions): The options of ``local`` for this machine.

    """

    port: int | None = None
    local: LocalOptions = field(default_factory=LocalOptions)

    def __post_init__(self) -> None:
        if self.port is not None and (
            isinstance(self.port, bool)
            or not isinstance(self.port, int)
            or not 1 <= self.port <= 65535
        ):
            raise ValueError("port must be a number from 1 to 65535")

    @property
    def effective_port(self) -> int:
        return self.port if self.port is not None else DEFAULT_PORT


def ui_path(root: Path) -> Path:
    """The path of ``regen/ui.toml`` of the project at `root`."""
    return root / "regen" / "ui.toml"


def machine_path(state_dir: Path) -> Path:
    """The path of ``machine.toml`` in the state directory of a project."""
    return state_dir / "machine.toml"


_TYPES: dict[type, str] = {
    int: "an integer",
    str: "a string",
    list: "an array",
    dict: "a table",
}


def _read(path: Path, keys: Mapping[str, type]) -> dict[str, Any]:
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise ConfigurationError(f"{path}: invalid TOML ({exc})") from exc
    except UnicodeDecodeError as exc:
        raise ConfigurationError(f"{path}: not UTF-8 text ({exc.reason})") from exc
    _strict(path, data, {"format": int, **keys}, "")
    if data.get("format") != FORMAT:
        raise ConfigurationError(f"{path}: format must be {FORMAT}")
    return data


def _strict(path: Path, data: Mapping[str, Any], keys: Mapping[str, type], where: str):
    for key, value in data.items():
        if key not in keys:
            allowed = ", ".join(sorted(keys))
            raise ConfigurationError(
                f"{path}: unknown key {where}{key!r}; the keys are: {allowed}"
            )
        wanted = keys[key]
        if not isinstance(value, wanted) or (wanted is int and isinstance(value, bool)):
            raise ConfigurationError(f"{path}: {where}{key} must be {_TYPES[wanted]}")


def load_ui(root: Path) -> UiConfig:
    """Load ``regen/ui.toml`` of the project at `root`; the defaults if it does not exist.

    Args:
        root: The project root.

    Returns:
        UiConfig: The pilots, the protocol and the study directory.

    Raises:
        ConfigurationError: If the file is not valid TOML, has no ``format = 1``, holds
            an unknown key or a value of the wrong type.

    """
    path = ui_path(root)
    if not path.is_file():
        return UiConfig()
    data = _read(path, {"pilots": list, "protocol": str, "study": str, "plan": dict})
    pilots = data.get("pilots", [])
    if not all(isinstance(p, str) for p in pilots):
        raise ConfigurationError(f"{path}: pilots must be an array of strings")
    try:
        return UiConfig(
            tuple(pilots),
            data.get("protocol", DEFAULT_PROTOCOL),
            data.get("study", ""),
            _plan(path, data["plan"]) if "plan" in data else None,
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
    _strict(Path(name), data, {"plan": dict}, "")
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
    return lines


_PLAN_KEYS: dict[str, type] = {
    "controls": list,
    "units": list,
    "seeds": list,
    "mutate_timeout": int,
    "attempts": int,
    "tries": int,
    "setup": list,
    "repetitions": list,
}
_REPETITION_KEYS: dict[str, type] = {"unit": str, "seed": int}
_CONTROL_KEYS: dict[str, type] = {"name": str, "unit": str, "expected": str}
_CONTROL_OPTIONAL: dict[str, type] = {"source": str}


def _plan(path: Path, table: Mapping[str, Any]) -> StudyPlan:
    """The table ``[plan]``, read as strictly as the rest of the file."""
    _strict(path, table, _PLAN_KEYS, "plan.")
    controls = []
    for entry in table.get("controls", []):
        if not isinstance(entry, dict):
            raise ConfigurationError(
                f"{path}: plan.controls must be an array of tables"
            )
        _strict(path, entry, _CONTROL_KEYS | _CONTROL_OPTIONAL, "plan.controls.")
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
        _strict(path, entry, _REPETITION_KEYS, "plan.repetitions.")
        missing = [key for key in _REPETITION_KEYS if key not in entry]
        if missing:
            raise ConfigurationError(
                f"{path}: a repetition of plan.repetitions lacks {', '.join(missing)}"
            )
        repetitions.append((entry["unit"], entry["seed"]))
    return StudyPlan(
        tuple(controls),
        tuple(table.get("units", [])),
        tuple(table.get("seeds", [])),
        table.get("mutate_timeout"),
        table.get("attempts"),
        table.get("tries"),
        tuple(table.get("setup", [])),
        tuple(repetitions),
    )


def load_machine(state_dir: Path) -> MachineConfig:
    """Load ``machine.toml`` from `state_dir`; the defaults if it does not exist.

    Args:
        state_dir: The state directory of the project below the git directory.

    Returns:
        MachineConfig: The port and the options of ``local``.

    Raises:
        ConfigurationError: If the file is not valid TOML, has no ``format = 1``, holds
            an unknown key (also in ``[local]``) or a value out of range.

    """
    path = machine_path(state_dir)
    if not path.is_file():
        return MachineConfig()
    data = _read(path, {"port": int, "local": dict})
    local = data.get("local", {})
    _strict(
        path,
        local,
        {
            "model": str,
            "model_sha256": str,
            "context_length": int,
            "endpoint": str,
            "template": str,
            "reasoning": str,
        },
        "local.",
    )
    try:
        return MachineConfig(data.get("port"), LocalOptions(**local))
    except ValueError as exc:
        raise ConfigurationError(f"{path}: {exc}") from exc


def machine_from_fields(fields: Mapping[str, str]) -> MachineConfig:
    """Build the machine configuration from the text fields of the settings form.

    An empty field means not set.

    Args:
        fields: ``port``, ``model``, ``model_sha256``, ``context_length``,
            ``endpoint``, ``template`` and ``reasoning`` as typed.

    Returns:
        MachineConfig: The validated configuration.

    Raises:
        ConfigurationError: If a field is not a number, out of range or not one of
            the values of its option.

    """

    def get(name: str) -> str | None:
        return fields.get(name, "").strip() or None

    def number(name: str) -> int | None:
        text = get(name)
        if text is None:
            return None
        if not text.isascii() or not text.isdigit():
            raise ConfigurationError(f"{name} must be a whole number")
        return int(text)

    try:
        return MachineConfig(
            number("port"),
            LocalOptions(
                get("model"),
                get("model_sha256"),
                number("context_length"),
                get("endpoint"),
                get("template"),
                get("reasoning"),
            ),
        )
    except ValueError as exc:
        raise ConfigurationError(str(exc)) from exc


def dump_ui(config: UiConfig) -> str:
    """The text of ``regen/ui.toml`` for `config`; ``study`` and the table ``[plan]`` are
    left out if not set."""
    pilots = ", ".join(toml_string(p) for p in config.pilots)
    study = f"study = {toml_string(config.study)}\n" if config.study else ""
    return (
        "# Written by `babregen ui` and `babregen plan`; no line is typed by hand.\n"
        f"format = {FORMAT}\n"
        f"pilots = [{pilots}]\n"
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
    for unit, seed in plan.repetitions:
        lines += [
            "",
            "[[plan.repetitions]]",
            f"unit = {toml_string(unit)}",
            f"seed = {seed}",
        ]
    return "\n".join(lines) + "\n"


def dump_machine(config: MachineConfig) -> str:
    """The text of ``machine.toml`` for `config`; keys that are not set are left out."""
    lines = [f"format = {FORMAT}"]
    if config.port is not None:
        lines.append(f"port = {config.port}")
    local = config.local
    options = [
        (key, value)
        for key, value in (
            ("model", local.model),
            ("model_sha256", local.model_sha256),
            ("context_length", local.context_length),
            ("endpoint", local.endpoint),
            ("template", local.template),
            ("reasoning", local.reasoning),
        )
        if value is not None
    ]
    if options:
        lines += ["", "[local]"]
        for key, value in options:
            shown = toml_string(value) if isinstance(value, str) else str(value)
            lines.append(f"{key} = {shown}")
    return "\n".join(lines) + "\n"


def _write(path: Path, text: str, mode: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp")
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    os.replace(temporary, path)


def write_ui(root: Path, config: UiConfig) -> Path:
    """Write ``regen/ui.toml`` of the project at `root`; return its path.

    The file is replaced in one step, so a reader never sees half of it.
    """
    path = ui_path(root)
    if not ui_unchanged(root, config):
        _write(path, dump_ui(config), 0o644)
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


def write_machine(state_dir: Path, config: MachineConfig) -> Path:
    """Write ``machine.toml`` in `state_dir`, readable by the user only; return its path."""
    path = machine_path(state_dir)
    _write(path, dump_machine(config), 0o600)
    return path
