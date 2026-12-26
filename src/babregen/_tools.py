# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Checks for the external tools and options the commands depend on (standard library only).

The commands call ``git`` and ``lsof``, or talk to a local model server. They fail early
and clearly when one of these is missing: `ExternalToolError` for a missing executable
or an unreachable endpoint, `ConfigurationError` for an option that is refused. The
command line maps both to exit code 2.
"""

from __future__ import annotations

import math
import os
import shutil
import tempfile
import tomllib
from pathlib import Path
from typing import Any

__all__ = [
    "ADVICE_TIMEOUT",
    "ADVICE_TOKENS",
    "CONTEXT_LENGTH",
    "DEFAULT_TIMEOUT",
    "ENDPOINT",
    "MAX_TOKENS",
    "SESSION_TIMEOUT",
    "SUMMARY_TOKENS",
    "ConfigurationError",
    "ExternalToolError",
    "read_toml",
    "require_executable",
    "require_timeout",
    "sampling_problem",
    "write_atomic",
]

DEFAULT_TIMEOUT = 120.0
"""Seconds one pytest run may take by default: the default of every ``--timeout`` of the
command line (``mutate``, ``score``) and of ``local --score-timeout``. The library
functions that run pytest have no default."""


CONTEXT_LENGTH = 131072
"""The context length, in tokens, that the model is loaded with."""

MAX_TOKENS = 65536
"""The output budget of one code session, in tokens, the reasoning of the model included."""

SESSION_TIMEOUT = 3600.0
"""Seconds that the whole answer of one code session may take."""

ADVICE_TOKENS = 16384
"""The output budget of one request for an advice, the reasoning of the model included."""

ADVICE_TIMEOUT = 900.0
"""Seconds that the whole answer of one request for an advice may take."""

ENDPOINT = "http://127.0.0.1:1234"
"""The address of the server of LM Studio on this machine."""

SUMMARY_TOKENS = 32768
"""The default of ``report --summary-tokens`` and of `babregen.drivers.summary.summarise`:
the upper bound of the reply of the model that summarises a report, its reasoning included."""


class ExternalToolError(RuntimeError):
    """A required executable is not installed or an endpoint is not reachable.

    Examples:
        ```{python}
        from babregen._tools import ExternalToolError, require_executable

        try:
            require_executable("no-such-tool-xyz", "install it first")
        except ExternalToolError as exc:
            print(exc)
        ```
    """


class ConfigurationError(ValueError):
    """A driver option is refused, for example a file outside the repository.

    Examples:
        ```{python}
        from babregen._tools import ConfigurationError

        print(issubclass(ConfigurationError, ValueError))
        ```
    """


def require_executable(name: str, hint: str = "") -> str:
    """Find an executable on ``PATH`` or fail with a clear message.

    Args:
        name: Executable name, for example ``"claude"``.
        hint: How to get it, appended to the error message. Defaults to ``""``.

    Returns:
        str: The absolute path of the executable.

    Raises:
        ExternalToolError: If the executable is not on ``PATH``.

    Examples:
        ```{python}
        from babregen._tools import require_executable

        print(require_executable("sh").endswith("sh"))
        ```
    """
    found = shutil.which(name)
    if found is None:
        suffix = f" ({hint})" if hint else ""
        raise ExternalToolError(f"'{name}' was not found on PATH{suffix}")
    return found


def require_timeout(value: float, option: str) -> float:
    """Refuse a time limit that is not positive and finite.

    Args:
        value: The limit in seconds.
        option: The option that carries it, named in the message.

    Returns:
        float: `value`, unchanged.

    Raises:
        ConfigurationError: If `value` is zero, negative, infinite or not a number.

    Examples:
        ```{python}
        from babregen._tools import ConfigurationError, require_timeout

        print(require_timeout(5, "--timeout"))
        try:
            require_timeout(float("nan"), "--timeout")
        except ConfigurationError as exc:
            print(exc)
        ```
    """
    if not (math.isfinite(value) and value > 0):
        raise ConfigurationError(f"{option} must be positive and finite, got {value}")
    return value


def sampling_problem(key: str, value: float) -> str | None:
    """What is wrong with `value` as the sampling value `key`, or ``None``.

    The one statement of the ranges: the options of ``babregen run`` and the keys of
    the table ``[plan.generator]`` of the plan of a study are refused by it, so the two
    cannot drift.

    Args:
        key: One of ``temperature``, ``top_p``, ``top_k``, ``session_timeout`` and
            ``score_timeout``.
        value: The number to check.

    Returns:
        str | None: The range that `value` misses, as ``must be ...``, or ``None``.

    Examples:
        ```{python}
        from babregen._tools import sampling_problem

        print(sampling_problem("top_p", 1.5), sampling_problem("top_p", 0.8))
        ```
    """
    if key == "temperature":
        ok = math.isfinite(value) and value >= 0
        return None if ok else "must be finite and not negative"
    if key == "top_p":
        return None if 0 < value <= 1 else "must be in (0, 1]"
    if key == "top_k":
        return None if value >= 0 else "must not be negative"
    if key in ("score_timeout", "session_timeout"):
        ok = math.isfinite(value) and value > 0
        return None if ok else "must be positive and finite"
    raise KeyError(key)


def read_toml(path: Path, what: str = "the file") -> dict[str, Any]:
    """Parse the TOML file `path`; every way this can fail is a `ConfigurationError`.

    A file that is missing or may not be read, bytes that are not UTF-8 and text that is
    not TOML all give the message ``<path>: cannot read <what> (<why>)``, so a command
    that reads a file of the user never ends in a traceback over it.

    Args:
        path: The file.
        what: What the file is, in the words of the message. Defaults to
            ``"the file"``.

    Returns:
        dict[str, Any]: The parsed document.

    Raises:
        ConfigurationError: If the file cannot be read or is not TOML.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen._tools import ConfigurationError, read_toml

        with TemporaryDirectory() as tmp:
            file = Path(tmp) / "run.toml"
            file.write_text('unit = "core.calc"\\n')
            print(read_toml(file))
            file.write_bytes(b"unit = \\xff")
            try:
                read_toml(file, "the run record")
            except ConfigurationError as error:
                print(str(error).replace(tmp, "<tmp>").split(" (")[0])
        ```
    """
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise ConfigurationError(f"{path}: cannot read {what} ({exc})") from exc


def write_atomic(path: Path, data: bytes, mode: int = 0o644) -> None:
    """Write `data` to `path` in one step: a reader sees the old file or the new one.

    The bytes go to a temporary file with a random name in the directory of `path`,
    which then replaces `path`. A failure, an interrupt included, leaves `path` as it
    was and no temporary file behind; two writers never share a temporary file.

    Args:
        path: The file to create or replace. Its directory must exist.
        data: The bytes of the file.
        mode: The permission bits of the file. Defaults to ``0o644``.

    Raises:
        OSError: If the directory is missing or may not be written.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen._tools import write_atomic

        with TemporaryDirectory() as tmp:
            write_atomic(Path(tmp) / "a.toml", b"x = 1\\n")
            print(sorted(p.name for p in Path(tmp).iterdir()))
        ```
    """
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}-")
    try:
        with os.fdopen(handle, "wb") as file:
            file.write(data)
        os.chmod(temporary, mode)  # mkstemp makes 0600
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise
