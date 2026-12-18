# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Model profiles: the tracked file ``regen/models.toml``, loaded strictly.

A profile names what ``babregen run`` needs to know about a generator: the model, the
hash of its file, the context length, the prompt format, the sampling and the protocol
record of the runs. The file belongs to the project and is committed, so a run is
started with the name of a profile in place of its options. An option on the command
line takes precedence over the profile, and the profile over the default of the option.
"""

from __future__ import annotations

import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field, fields
from pathlib import Path

from babregen._tools import ConfigurationError
from babregen.studyplan import Generator

__all__ = [
    "DEFAULTS",
    "PROFILES_FILE",
    "REQUIRED",
    "Profile",
    "choose_profile",
    "fill_options",
    "load_profiles",
    "profile_text",
]

PROFILES_FILE = "regen/models.toml"
"""The path of the profiles, relative to the root of the project."""

REQUIRED = ("model", "model_sha256", "context_length", "protocol")
"""The options of a run that have no default: a profile or the command line gives them."""

DEFAULTS: Mapping[str, object] = {
    "endpoint": "http://127.0.0.1:1234",
    "template": "chatml",
    "reasoning": "off",
    "temperature": 0.7,
    "top_p": 0.8,
    "top_k": 20,
}
"""The defaults of the options that a profile may set, by the name of the option."""

_GENERATOR_KEYS = tuple(f.name for f in fields(Generator))
_OWN_KEYS = ("protocol", "endpoint")


@dataclass(frozen=True)
class Profile:
    """One table of ``regen/models.toml``.

    Attributes:
        name: The name of the table, which ``--profile`` takes.
        generator: The model and its settings, as a study plan states them.
        protocol: The id of the decision record that fixes the protocol of the runs.
        endpoint: The URL of the model server, or empty for the default.

    Examples:
        ```{python}
        from babregen.profiles import Profile
        from babregen.studyplan import Generator

        profile = Profile("small", Generator(model="m", context_length=8192), "study-protocol")
        print(profile.values())
        ```
    """

    name: str
    generator: Generator = field(default_factory=Generator)
    protocol: str = ""
    endpoint: str = ""

    def values(self) -> dict[str, object]:
        """What the profile sets, by the name of the option; an open value is left out.

        Returns:
            dict[str, object]: For example ``{"model": "m", "context_length": 8192}``.
        """
        found: dict[str, object] = {
            key: getattr(self.generator, key) for key in _GENERATOR_KEYS
        }
        found |= {"protocol": self.protocol, "endpoint": self.endpoint}
        return {key: value for key, value in found.items() if value not in ("", None)}


def load_profiles(root: Path) -> dict[str, Profile]:
    """The profiles of the project at `root`, by name; empty if the file does not exist.

    Args:
        root: The root of the project.

    Returns:
        dict[str, Profile]: The profiles in the order of the file.

    Raises:
        ConfigurationError: If the file is no TOML, a profile is no table, a key is
            unknown or a value is out of range. The message names the file and the key.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen.profiles import load_profiles

        with TemporaryDirectory() as tmp:
            (Path(tmp) / "regen").mkdir()
            (Path(tmp) / "regen" / "models.toml").write_text(
                '[small]\\nmodel = "m"\\ncontext_length = 8192\\nprotocol = "study-protocol"\\n'
            )
            print(load_profiles(Path(tmp))["small"].values())
        ```
    """
    path = root / PROFILES_FILE
    if not path.is_file():
        return {}
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise ConfigurationError(f"{path}: {exc}") from None
    allowed = ", ".join((*_GENERATOR_KEYS, *_OWN_KEYS))
    profiles: dict[str, Profile] = {}
    for name, table in data.items():
        if not isinstance(table, dict):
            raise ConfigurationError(
                f"{path}: {name!r} must be a table, one for each profile"
            )
        for key in table:
            if key not in _GENERATOR_KEYS and key not in _OWN_KEYS:
                raise ConfigurationError(
                    f"{path}: unknown key {name}.{key}; the keys are: {allowed}"
                )
        own = {key: table.get(key, "") for key in _OWN_KEYS}
        for key, value in own.items():
            if not isinstance(value, str) or "\n" in value:
                raise ConfigurationError(
                    f"{path}: {name}.{key} must be one line of text"
                )
        try:
            generator = Generator(
                **{key: table[key] for key in _GENERATOR_KEYS if key in table}
            )
        except (ValueError, TypeError) as exc:
            message = str(exc).removeprefix("plan: generator: ")
            raise ConfigurationError(f"{path}: {name}: {message}") from None
        profiles[name] = Profile(name, generator, own["protocol"], own["endpoint"])
    return profiles


def choose_profile(root: Path, name: str | None) -> Profile | None:
    """The profile `name` of the project, or the only one when no name is given.

    Args:
        root: The root of the project.
        name: The name that ``--profile`` got, or None.

    Returns:
        Profile | None: The profile; None if no name is given and the project has no
        profile.

    Raises:
        ConfigurationError: If the named profile does not exist, or no name is given and
            the project has several profiles. The message lists the names.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen.profiles import choose_profile

        with TemporaryDirectory() as tmp:
            print(choose_profile(Path(tmp), None))
        ```
    """
    profiles = load_profiles(root)
    names = ", ".join(profiles) or "none"
    if name is not None:
        if name not in profiles:
            raise ConfigurationError(
                f"no profile {name!r} in {PROFILES_FILE}; the profiles are: {names}"
            )
        return profiles[name]
    if len(profiles) > 1:
        raise ConfigurationError(
            f"{PROFILES_FILE} holds several profiles; name one with --profile: {names}"
        )
    return next(iter(profiles.values()), None)


def fill_options(
    given: Mapping[str, object], profile: Profile | None
) -> dict[str, object]:
    """The options of a run: the command line, then the profile, then the defaults.

    Args:
        given: The options of the command line by name; None stands for "not given".
        profile: The profile, or None.

    Returns:
        dict[str, object]: `given` with every None of a key of `DEFAULTS` or `REQUIRED`
        replaced, and with ``score_timeout`` replaced if the profile sets it.

    Raises:
        ConfigurationError: If an option of `REQUIRED` is given nowhere. The message
            names every missing option and the file of the profiles.

    Examples:
        ```{python}
        from babregen.profiles import Profile, fill_options
        from babregen.studyplan import Generator

        profile = Profile("small", Generator(model="m", model_sha256="0" * 64,
                                             context_length=8192, top_k=40), "p")
        filled = fill_options({"model": None, "top_k": None, "temperature": 0.1}, profile)
        print(filled["model"], filled["top_k"], filled["temperature"], filled["top_p"])
        ```
    """
    from_profile = profile.values() if profile is not None else {}
    filled = dict(given)
    for key in (*REQUIRED, *DEFAULTS, "score_timeout"):
        if filled.get(key) is None:
            value = from_profile.get(key, DEFAULTS.get(key))
            if value is not None or key != "score_timeout":
                filled[key] = value
    missing = [key for key in REQUIRED if filled.get(key) is None]
    if missing:
        options = ", ".join("--" + key.replace("_", "-") for key in missing)
        where = (
            f"the profile {profile.name!r} leaves them open"
            if profile is not None
            else f"there is no profile in {PROFILES_FILE}"
        )
        raise ConfigurationError(
            f"a run needs {options}: give them as options or in a profile ({where}); "
            "babregen help example profile shows a profile"
        )
    return filled


def profile_text(profile: Profile) -> str:
    """The table of `profile` as it stands in ``regen/models.toml``.

    Args:
        profile: The profile.

    Returns:
        str: The TOML text, with a final newline. `load_profiles` reads it back.

    Examples:
        ```{python}
        from babregen.profiles import Profile, profile_text
        from babregen.studyplan import Generator

        print(profile_text(Profile("small", Generator(model="m", top_p=0.8), "p")), end="")
        ```
    """
    lines = [f"[{profile.name}]"]
    for key, value in profile.values().items():
        shown = f'"{value}"' if isinstance(value, str) else str(value)
        lines.append(f"{key} = {shown}")
    return "\n".join(lines) + "\n"
