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
import shutil

__all__ = [
    "DEFAULT_TIMEOUT",
    "ConfigurationError",
    "ExternalToolError",
    "require_executable",
    "require_timeout",
    "sampling_problem",
]

DEFAULT_TIMEOUT = 120.0
"""Seconds one pytest run may take by default: the default of every ``--timeout`` of the
command line (``mutate``, ``score``) and of ``local --score-timeout``. The library
functions that run pytest have no default."""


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

    The one statement of the ranges: the options of ``babregen local`` and the keys of
    the table ``[plan.generator]`` of the plan of a study are refused by it, so the two
    cannot drift.

    Args:
        key: One of ``temperature``, ``top_p``, ``top_k`` and ``score_timeout``.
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
    if key == "score_timeout":
        ok = math.isfinite(value) and value > 0
        return None if ok else "must be positive and finite"
    raise KeyError(key)
