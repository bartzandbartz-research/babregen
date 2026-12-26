# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The plan of a study: the tracked file ``regen/ui.toml``, loaded strictly.

``regen/ui.toml`` belongs to the project and is committed: the default
protocol of ``run``, the study directory and the plan of a study. ``babregen`` without a
command writes it, through `write_ui`, when a study is frozen. It is not a record. It is read against a fixed table of keys: an
unknown key, a wrong type or a value out of range is a `ConfigurationError` that names the
file. `read_strict`, `strict_keys` and `write_file` are the reader and the writer of such a
file.
"""

from __future__ import annotations

import math
import re
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, NamedTuple

from babregen._tools import (
    DEFAULT_TIMEOUT,
    MAX_TOKENS,
    SESSION_TIMEOUT,
    ConfigurationError,
    sampling_problem,
    write_atomic,
)
from babregen.context import BEFORE, BUNDLES
from babregen.limits import Limits
from babregen.spec import toml_string

__all__ = [
    "DEFAULT_PROTOCOL",
    "FORMAT",
    "MACHINE",
    "RESERVED",
    "SOURCES",
    "VERDICTS",
    "Arm",
    "Change",
    "Control",
    "Follows",
    "Generator",
    "Model",
    "StudyPlan",
    "UiConfig",
    "dump_ui",
    "is_first_machine",
    "load_ui",
    "model_tag",
    "read_strict",
    "set_machine",
    "strict_keys",
    "this_machine",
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


_SHA256 = re.compile(r"[0-9a-f]{64}")


def _check_model(where: str, model: str, variant: str, sha256: str) -> None:
    for key, value in (("model", model), ("model_variant", variant)):
        if not isinstance(value, str) or "\n" in value:
            raise ValueError(f"plan: {where}: {key} must be one line of text")
    if sha256 and not _SHA256.fullmatch(sha256):
        raise ValueError(
            f"plan: {where}: model_sha256 must be 64 hexadecimal digits in lower case"
        )


def model_tag(identifier: str) -> str:
    """The short name of a model, as texts, ids and file names have it.

    Args:
        identifier: The name of the model, as the model server gives it.

    Returns:
        str: The part after the last ``/``, with ``-`` for every other sign than a
            letter, a digit, a dot, a dash or an underscore.

    Examples:
        ```{python}
        from babregen.studyplan import model_tag

        print(model_tag("publisher/name-7b"))
        ```
    """
    return re.sub(r"[^A-Za-z0-9._-]+", "-", identifier.rsplit("/", 1)[-1])


@dataclass(frozen=True)
class Model:
    """One model of a study: a table ``[[plan.models]]``.

    Attributes:
        model (str): The identifier of the model, as the model server names it.
        model_variant (str): The build of the model, such as ``publisher/name@bf16``.
        model_sha256 (str): The SHA-256 of the model file, 64 hexadecimal digits.

    Examples:
        ```{python}
        from babregen.studyplan import Model

        print(Model("publisher/name", "publisher/name@bf16"))
        ```
    """

    model: str
    model_variant: str = ""
    model_sha256: str = ""

    def __post_init__(self) -> None:
        _check_model("models", self.model, self.model_variant, self.model_sha256)
        if not model_tag(self.model):
            raise ValueError("plan: models: model must not be empty")


class Arm(NamedTuple):
    """One arm of a study: a unit that one model rebuilds from one bundle.

    Attributes:
        unit (str): The unit.
        bundle (str): The bundle, of `babregen.context.BUNDLES`.
        model (str): The identifier of the model; ``""`` if the plan names no model.

    Examples:
        ```{python}
        from babregen.studyplan import Arm

        print(Arm("calc.core", "full", "publisher/name"))
        ```
    """

    unit: str
    bundle: str
    model: str = ""


@dataclass(frozen=True)
class Generator:
    """The settings of a generator: a model and how it is asked.

    A run has all of them. In a plan the table ``[plan.generator]`` holds the settings
    that all models share, and the models stand in ``[[plan.models]]``. The protocol
    record states these values in words. The plan repeats them, so that a tool can fill
    them in and compare them with the settings of a machine and with what a run
    recorded. A value that is left out is open.

    Attributes:
        model (str): The identifier of the model, as the model server names it.
        model_variant (str): The build of the model, such as ``publisher/name@bf16``.
        model_sha256 (str): The SHA-256 of the model file, 64 hexadecimal digits.
        context_length (int | None): The context length the model is loaded with.
        max_tokens (int | None): The output budget of a code session in tokens.
        session_timeout (float | None): The seconds that the answer of a code session
            may take, positive and finite.
        temperature (float | None): The sampling temperature, finite and not negative;
            ``None`` if the plan leaves it open.
        top_p (float | None): The nucleus sampling threshold, above 0 and at most 1.
        top_k (int | None): The number of most likely tokens sampled from, not negative.
        score_timeout (float | None): The seconds that one scoring call may take, the
            ``--score-timeout`` of ``run``: positive and finite.

    """

    model: str = ""
    model_variant: str = ""
    model_sha256: str = ""
    context_length: int | None = None
    max_tokens: int | None = None
    session_timeout: float | None = None
    temperature: float | None = None
    top_p: float | None = None
    top_k: int | None = None
    score_timeout: float | None = None

    def __post_init__(self) -> None:
        _check_model("generator", self.model, self.model_variant, self.model_sha256)
        _count("generator: context_length", self.context_length)
        _count("generator: max_tokens", self.max_tokens)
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

    def filled(self) -> Generator:
        """The generator with every open setting at its default, as a run uses it.

        The model, its build, its hash and the context length have no default and stay as
        they are.

        Returns:
            Generator: The budgets, the time limits and the sampling values filled in.

        Examples:
            ```{python}
            from babregen.studyplan import Generator

            made = Generator(model="m", top_k=40).filled()
            print(made.max_tokens, made.session_timeout, made.temperature, made.top_k)
            ```
        """
        return replace(
            self,
            **{
                key: value
                for key, value in _DEFAULTS.items()
                if getattr(self, key) is None
            },
        )


_DEFAULTS: dict[str, float | int] = {
    "max_tokens": MAX_TOKENS,
    "session_timeout": SESSION_TIMEOUT,
    "temperature": 0.7,
    "top_p": 0.8,
    "top_k": 20,
    "score_timeout": DEFAULT_TIMEOUT,
}
_SAMPLING = ("score_timeout", "session_timeout", "temperature", "top_p", "top_k")
_KEY_ORDER = (
    "context_length",
    "max_tokens",
    *_SAMPLING,
)


def _count(label: str, value: object, low: int = 1) -> None:
    if value is not None and (
        isinstance(value, bool) or not isinstance(value, int) or value < low
    ):
        raise ValueError(f"plan: {label} must be a whole number of at least {low}")


_COMMIT = re.compile(r"[0-9a-f]{40}")


@dataclass(frozen=True)
class Follows:
    """The study before this one: the table ``[plan.follows]``.

    Attributes:
        study (str): The name of the earlier study directory below ``regen/runs/``.
        commit (str): The commit at which that study was frozen, 40 hexadecimal digits:
            the records of the bundle ``before``.

    Examples:
        ```{python}
        from babregen.studyplan import Follows

        print(Follows("study", "0" * 40))
        ```
    """

    study: str
    commit: str

    def __post_init__(self) -> None:
        if not _COMMIT.fullmatch(str(self.commit)):
            raise ValueError("plan: follows: commit must be a full commit hash")
        if not _PROTOCOL.fullmatch(str(self.study)):
            raise ValueError(
                f"plan: follows: study {self.study!r} is not the name of a directory "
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
        bundles (tuple[str, ...]): The bundles that each unit is rebuilt with, of
            `babregen.context.BUNDLES`. A unit with a bundle and a model is one arm.
        models (tuple[Model, ...]): The models that rebuild; none if the plan leaves
            it open, and then the default model rebuilds.
        mutate_timeout (int | None): The time limit of one evaluation run of ``mutate``,
            in seconds; ``None`` if the plan leaves it open.
        attempts (int | None): The attempts of one run; ``None`` if left open.
        tries (int | None): The most tries of one unit and seed, counting the aborted
            ones; ``None`` if left open.
        limits (Limits): The stopping rule: how many seeds an arm runs.
        generator (Generator | None): The settings of the runs, without a model;
            ``None`` if the plan leaves them open.
        changes (tuple[Change, ...]): The changes of the records that the study makes
            after its runs, each with the units that it must make stale.
        follows (Follows | None): The study before this one; ``None`` for a first
            study.
        machines (int): The machines that the seeds are split over
            (`babregen.limits.machine_of`).

    """

    controls: tuple[Control, ...] = ()
    units: tuple[str, ...] = ()
    bundles: tuple[str, ...] = ("full",)
    models: tuple[Model, ...] = ()
    mutate_timeout: int | None = None
    attempts: int | None = None
    tries: int | None = None
    limits: Limits = field(default_factory=Limits)
    generator: Generator | None = None
    changes: tuple[Change, ...] = ()
    follows: Follows | None = None
    machines: int = 1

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
        names = [c.name for c in self.controls]
        if len(set(names)) != len(names):
            raise ValueError("plan: controls names a control twice")
        for unit in self.units:
            if not isinstance(unit, str) or not _NAME.fullmatch(unit):
                raise ValueError(f"plan: unit {unit!r} is not a dotted name")
        if len(set(self.units)) != len(self.units):
            raise ValueError("plan: units lists a unit twice")
        if not self.bundles or set(self.bundles) - {*BUNDLES, BEFORE}:
            raise ValueError(
                f"plan: bundles must name one or more of: {', '.join(BUNDLES)}"
                f" (and {BEFORE} in a plan that follows a study)"
            )
        if BEFORE in self.bundles and self.follows is None:
            raise ValueError(f"plan: the bundle {BEFORE} needs the table plan.follows")
        if len(set(self.bundles)) != len(self.bundles):
            raise ValueError("plan: bundles lists a bundle twice")
        tags = [model_tag(m.model) for m in self.models]
        if len(set(tags)) != len(tags):
            raise ValueError("plan: models lists a model twice")
        made = self.generator
        if made and (made.model or made.model_variant or made.model_sha256):
            raise ValueError("plan: generator: the models stand in [[plan.models]]")
        _count("limits: failures", self.limits.failures)
        _count("limits: runs", self.limits.runs)
        _count("limits: first_seed", self.limits.first_seed, 0)
        hours = self.limits.hours
        if isinstance(hours, bool) or not 0 < hours < math.inf:
            raise ValueError("plan: limits: hours must be positive and finite")
        _count("mutate_timeout", self.mutate_timeout)
        _count("attempts", self.attempts)
        _count("tries", self.tries)
        _count("machines", self.machines)

    @property
    def arms(self) -> tuple[Arm, ...]:
        """The arms of the study, unit by unit, then bundle by bundle."""
        models = [m.model for m in self.models] or [""]
        return tuple(
            Arm(unit, b, m) for unit in self.units for b in self.bundles for m in models
        )

    def label(self, model: str) -> str:
        """The name by which texts, ids and file names tell `model` from the others:
        its `model_tag`, and ``""`` for a study of one model, which needs none."""
        return model_tag(model) if len(self.models) > 1 else ""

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
            places that the walk reads.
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


MACHINE = "machine.txt"
"""The file of a study directory that says which machine of the plan this one is. git
ignores it, so each machine keeps its own."""


def this_machine(study: Path, plan: StudyPlan) -> int | None:
    """The number of this machine among those of the plan.

    Args:
        study: The study directory.
        plan: The plan of the study.

    Returns:
        int | None: 1 for a plan of one machine; else the number that `set_machine`
            kept, or None if this machine has not said which one it is.

    Examples:
        ```{python}
        from pathlib import Path

        from babregen.studyplan import StudyPlan, this_machine

        print(this_machine(Path("."), StudyPlan()))
        print(this_machine(Path("."), StudyPlan(machines=4)))
        ```
    """
    if plan.machines == 1:
        return 1
    try:
        number = int((study / MACHINE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return number if 1 <= number <= plan.machines else None


def set_machine(study: Path, number: int) -> None:
    """Keep that this machine is number `number` of the machines of the study.

    Args:
        study: The study directory.
        number: The number, from 1.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen.studyplan import StudyPlan, set_machine, this_machine

        with TemporaryDirectory() as tmp:
            set_machine(Path(tmp), 3)
            print(this_machine(Path(tmp), StudyPlan(machines=4)))
        ```
    """
    write_file(study / MACHINE, f"{number}\n", 0o644)


def is_first_machine(study: Path, plan: StudyPlan) -> bool:
    """Whether this machine is number 1: the one that froze the study, runs the controls
    and the mutation analysis and asks the questions.

    Args:
        study: The study directory.
        plan: The plan of the study.

    Returns:
        bool: True for number 1, and for every machine of a plan of one machine.

    Examples:
        ```{python}
        from pathlib import Path

        from babregen.studyplan import StudyPlan, is_first_machine

        print(is_first_machine(Path("."), StudyPlan()))
        ```
    """
    return this_machine(study, plan) == 1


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
        ui = UiConfig(
            protocol=data.get("protocol", DEFAULT_PROTOCOL),
            study=data.get("study", ""),
            plan=_plan(path, data["plan"]) if "plan" in data else None,
        )
    except ValueError as exc:
        raise ConfigurationError(f"{path}: {exc}") from exc
    for change in ui.plan.changes if ui.plan else ():
        if not (root / "changes" / f"{change.name}.patch").is_file():
            raise ConfigurationError(
                f"{path}: the change {change.name} has no file "
                f"changes/{change.name}.patch"
            )
    return ui


_PLAN_KEYS: dict[str, type] = {
    "controls": list,
    "units": list,
    "bundles": list,
    "models": list,
    "limits": dict,
    "mutate_timeout": int,
    "attempts": int,
    "tries": int,
    "generator": dict,
    "changes": list,
    "follows": dict,
    "machines": int,
}
_FOLLOWS_KEYS: dict[str, type] = {"study": str, "commit": str}
_CHANGE_KEYS: dict[str, type] = {"name": str, "stale": list}
_MODEL_KEYS: dict[str, type] = {
    "model": str,
    "model_variant": str,
    "model_sha256": str,
}
_GENERATOR_KEYS: dict[str, type] = {
    "context_length": int,
    "max_tokens": int,
    "session_timeout": float,
    "temperature": float,
    "top_p": float,
    "top_k": int,
    "score_timeout": float,
}
_LIMIT_KEYS: dict[str, type] = {
    "failures": int,
    "runs": int,
    "hours": float,
    "first_seed": int,
}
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
    models = []
    for entry in table.get("models", []):
        if not isinstance(entry, dict):
            raise ConfigurationError(f"{path}: plan.models must be an array of tables")
        strict_keys(path, entry, _MODEL_KEYS, "plan.models.")
        for key, value in entry.items():
            if not value:
                raise ConfigurationError(
                    f"{path}: plan: models: {key} must not be empty"
                )
        if "model" not in entry:
            raise ConfigurationError(f"{path}: a model of plan.models lacks model")
        models.append(Model(**entry))
    limits = table.get("limits", {})
    strict_keys(path, limits, _LIMIT_KEYS, "plan.limits.")
    follows = None
    if "follows" in table:
        strict_keys(path, table["follows"], _FOLLOWS_KEYS, "plan.follows.")
        missing = [key for key in _FOLLOWS_KEYS if key not in table["follows"]]
        if missing:
            raise ConfigurationError(f"{path}: plan.follows lacks {', '.join(missing)}")
        follows = Follows(**table["follows"])
    return StudyPlan(
        controls=tuple(controls),
        units=tuple(table.get("units", [])),
        bundles=tuple(table.get("bundles", ["full"])),
        mutate_timeout=table.get("mutate_timeout"),
        attempts=table.get("attempts"),
        tries=table.get("tries"),
        limits=Limits(**limits),
        models=tuple(models),
        generator=(
            _generator(path, table["generator"]) if "generator" in table else None
        ),
        changes=tuple(changes),
        follows=follows,
        machines=table.get("machines", 1),
    )


def _generator(path: Path, table: Mapping[str, Any]) -> Generator:
    """The table ``[plan.generator]``."""
    strict_keys(path, table, _GENERATOR_KEYS, "plan.generator.")
    return Generator(**table)


def dump_ui(config: UiConfig) -> str:
    """The text of ``regen/ui.toml`` for `config`; ``study`` and the table ``[plan]`` are
    left out if not set."""
    study = f"study = {toml_string(config.study)}\n" if config.study else ""
    return (
        "# Written by `babregen`; a plan that is not frozen yet may be changed by hand.\n"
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
        f"bundles = [{', '.join(toml_string(b) for b in plan.bundles)}]",
    ]
    for key in ("mutate_timeout", "attempts", "tries"):
        if (value := getattr(plan, key)) is not None:
            lines.append(f"{key} = {value}")
    if plan.machines > 1:
        lines.append(f"machines = {plan.machines}")
    for model in plan.models:
        lines += ["", "[[plan.models]]"]
        lines += [
            f"{key} = {toml_string(value)}"
            for key in _MODEL_KEYS
            if (value := getattr(model, key))
        ]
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
        for key in _KEY_ORDER:
            value = getattr(made, key)
            if value not in ("", None):
                shown = toml_string(value) if isinstance(value, str) else repr(value)
                table.append(f"{key} = {shown}")
        lines[at:at] = table
    at = next(
        (n - 1 for n, line in enumerate(lines) if line.startswith("[[")), len(lines)
    )
    lines[at:at] = ["", "[plan.limits]"] + [
        f"{key} = {getattr(plan.limits, key)!r}" for key in _LIMIT_KEYS
    ]
    if plan.follows is not None:
        # a table of its own: before the arrays of tables, as the generator
        at = next(
            (n - 1 for n, line in enumerate(lines) if line.startswith("[[")),
            len(lines),
        )
        table = ["", "[plan.follows]"] + [
            f"{key} = {toml_string(getattr(plan.follows, key))}"
            for key in _FOLLOWS_KEYS
        ]
        lines[at:at] = table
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
