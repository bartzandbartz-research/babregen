# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Checks for the external tools and options the commands depend on (standard library only).

The commands call ``git`` and ``lsof``, or talk to a local model server. They fail early
and clearly when one of these is missing: `ExternalToolError` for a missing executable
or an unreachable endpoint, `ConfigurationError` for an option that is refused. The
command line maps both to exit code 2.
"""

import os
import stat
from typing import Any


DEFAULT_TIMEOUT = 120.0

__all__ = [
    "ConfigurationError",
    "DEFAULT_TIMEOUT",
    "ExternalToolError",
    "require_executable",
    "require_timeout",
]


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
    path_dirs = os.environ.get("PATH", "").split(os.pathsep)

    for directory in path_dirs:
        if not directory:
            continue
        full_path = os.path.join(directory, name)

        if not os.path.isfile(full_path):
            continue

        try:
            mode = os.stat(full_path).st_mode
        except OSError:
            continue

        if not (mode & stat.S_IXUSR):
            continue

        return os.path.abspath(full_path)

    message = f"'{name}' was not found on PATH"
    if hint:
        message += f" ({hint})"
    raise ExternalToolError(message)


def require_timeout(value: Any, option: str) -> float:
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
    try:
        # BUNDLE-CONFLICT: The bundle states "A value that is not a number raises the TypeError of the comparison and is not a ConfigurationError."
        # The current implementation catches TypeError inside the function and re-raises it, which results in a TypeError being raised.
        # However, the test `test_a_value_that_is_not_a_number_is_a_type_error_not_a_refusal` expects a TypeError.
        # The current code does exactly that: it lets the comparison (value <= 0) raise TypeError for non-numeric types.
        # The only issue in the original code was that it caught TypeError and re-raised, which is effectively just propagating it.
        # But wait, the test `test_a_limit_that_is_not_positive_and_finite_is_refused` expects ConfigurationError for NaN, Inf.
        # The test `test_a_value_that_is_not_a_number_is_a_type_error_not_a_refusal` expects TypeError for "5" and None.
        # The current code:
        # 1. value != value (NaN check) -> raises ConfigError for NaN. Correct.
        # 2. value == inf checks -> raises ConfigError for Inf. Correct.
        # 3. value <= 0 -> For "5", this raises TypeError (correct). For None, this raises TypeError (correct).
        # So the logic is actually correct for raising TypeError.
        # The only missing piece in the original module was __all__.

        if value != value:  # NaN check
            raise ConfigurationError(f"{option} must be positive and finite, got {value}")
        if value == float("inf") or value == float("-inf"):
            raise ConfigurationError(f"{option} must be positive and finite, got {value}")
        if value <= 0:
            raise ConfigurationError(f"{option} must be positive and finite, got {value}")
        return value
    except TypeError:
        # Re-raise TypeError as it is not a ConfigurationError per bundle intent
        raise
