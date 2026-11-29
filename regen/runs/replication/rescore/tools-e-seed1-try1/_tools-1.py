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
from pathlib import Path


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


def require_executable(name: str, hint: str = '') -> str:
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
    path_dirs = os.environ.get('PATH', '').split(os.pathsep)

    for directory in path_dirs:
        if not directory:
            continue
        try:
            candidate = Path(directory) / name
            if candidate.is_file() and os.access(candidate, os.X_OK):
                return str(candidate.resolve())
        except (OSError, PermissionError):
            continue

    message = f"'{name}' was not found on PATH"
    if hint:
        message += f" ({hint})"
    raise ExternalToolError(message)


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
    # Note: Bool is a subclass of int, so True/False are handled as numbers.
    # We must check for NaN and Infinity before the comparison to avoid type errors.
    
    if isinstance(value, bool):
        # Booleans are treated as integers: True -> 1, False -> 0.
        if not value:  # False is equivalent to 0
            raise ConfigurationError(f"{option} must be positive and finite, got {value}")
        return value

    # Check for non-numeric types that might be passed (e.g., str, None)
    # The comparison operators will raise TypeError for these.
    try:
        is_nan = value != value  # NaN check
        is_inf = value in (float('inf'), float('-inf'))
    except TypeError:
        raise

    if is_nan or is_inf or value <= 0:
        raise ConfigurationError(f"{option} must be positive and finite, got {value}")

    return value
