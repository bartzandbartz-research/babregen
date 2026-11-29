# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Checks for the external tools and options the commands depend on (standard library only).

The commands call ``git`` and ``lsof``, or talk to a local model server. They fail early
and clearly when one of these is missing: `ExternalToolError` for a missing executable
or an unreachable endpoint, `ConfigurationError` for an option that is refused. The
command line maps both to exit code 2.
"""

from __future__ import annotations

import os
import stat


DEFAULT_TIMEOUT = 120.0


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
        candidate = os.path.join(directory, name)
        try:
            st = os.stat(candidate)
        except FileNotFoundError:
            continue

        # Check if it is a regular file and has execute permission for the user
        if stat.S_ISREG(st.st_mode) and (st.st_mode & stat.S_IXUSR):
            return os.path.abspath(candidate)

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
    # Note: bool is a subclass of int in Python, so True/False are numbers.
    # We check for non-numbers first (like str, None) to let the comparison raise TypeError.
    # However, the spec says "A value that is not a number raises the TypeError of the
    # comparison". So we attempt the comparison directly. If it fails with TypeError, we let it pass.
    # But we need to catch the specific invalid values (0, neg, inf, nan) and raise ConfigurationError.

    # First, ensure it's comparable as a number. If not, let TypeError propagate.
    try:
        # We need to check if it is finite and > 0.
        # math.isfinite works on floats, but also on ints (True).
        # But we need to handle the case where value is not a number.
        # The spec says: "A value that is not a number raises the TypeError of the comparison"
        # So we can just try to compare. If it's not a number, the comparison (e.g., value > 0)
        # will raise TypeError.

        # Special handling for bool: True is 1, False is 0.
        # The spec says: "A bool is a number: True is returned and False is refused."
        # So we don't need to exclude bools from being numbers, they are valid numbers.

        # Check for non-finite or non-positive
        if value != value:  # NaN check (NaN != NaN)
            raise ConfigurationError(f"{option} must be positive and finite, got {value}")

        if not (0 < value):  # Covers negative numbers and zero
            raise ConfigurationError(f"{option} must be positive and finite, got {value}")

        # Check for infinity (positive or negative)
        if value == float("inf") or value == float("-inf"):
            raise ConfigurationError(f"{option} must be positive and finite, got {value}")

        # If we passed all checks, return the value.
        return value

    except TypeError:
        # If a non-number type (like str) was passed, the comparison would raise TypeError.
        # We let it propagate as per spec: "A value that is not a number raises the TypeError"
        raise

    except Exception:
        # This block should theoretically not be reached if logic is correct, but as a safeguard.
        raise


__all__ = [
    "ConfigurationError",
    "DEFAULT_TIMEOUT",
    "ExternalToolError",
    "require_executable",
    "require_timeout",
]
