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
        try:
            candidate = os.path.join(directory, name)
            if os.path.isfile(candidate):
                # Check execute permission
                mode = os.stat(candidate).st_mode
                if (mode & stat.S_IXUSR) or (os.name != "nt" and os.access(candidate, os.X_OK)):
                    # On Windows, os.access is sufficient; on Unix, we check the mode bits.
                    # However, os.path.isfile + os.access is robust across platforms for "executable".
                    if os.access(candidate, os.X_OK):
                        return os.path.abspath(candidate)
        except OSError:
            continue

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
    # Booleans are subclasses of int in Python, so we must check for them first if needed.
    # The spec says: "A bool is a number: True is returned and False is refused."
    # Since True == 1 and False == 0, we can rely on the numeric comparison if we handle
    # the bool type explicitly or just let the logic flow (True is 1, False is 0).
    # However, isinstance(True, int) is True. So we check if it's a bool to handle the "False" case correctly?
    # Actually, 0 is refused. False == 0. So if we pass False, it becomes 0, which is refused.
    # If we pass True, it becomes 1, which is accepted. This matches the spec "True is returned and False is refused".
    # We just need to ensure we don't accidentally treat non-numeric types as numbers.

    if not isinstance(value, (int, float)):
        # This will raise TypeError on the comparison below if we don't check first?
        # The spec says: "A value that is not a number raises the TypeError of the comparison"
        # So we let the comparison happen. But if value is a string, "5" < 0 raises TypeError.
        # So we can just try the comparison.
        pass

    try:
        # Check for NaN and Infinity first? Or just rely on the comparison logic.
        # The spec says: "Zero, negative numbers, nan and both infinities raise ConfigurationError"
        # If value is not a number (e.g. string), the comparison raises TypeError.
        if value <= 0 or not (value == value) or value == float("inf") or value == float("-inf"):
            # Note: nan != nan is True. So (value != value) checks for NaN.
            # But wait, if value is a string, "5" <= 0 raises TypeError.
            # So we need to catch the TypeError? No, the spec says "raises the TypeError of the comparison".
            # So if it's not a number, we let the TypeError bubble up.
            pass

        # Re-evaluating: The spec says "A value that is not a number raises the TypeError of the comparison"
        # So we should just do the comparison. If it fails, it raises TypeError.
        # But we also need to check for NaN and Inf.
        # Let's try:
        is_nan = value != value  # Only true for NaN (if it's a float)
        is_inf = value == float("inf") or value == float("-inf")

        # If it's not a number (e.g. string), the comparison value <= 0 will raise TypeError.
        # So we just do the check. But we need to handle the case where value is not comparable.
        # Actually, if value is a string, "5" <= 0 raises TypeError. That's exactly what we want.
        # But if value is None, "None" <= 0 raises TypeError. Good.

        # However, we must ensure that if value is a valid number but NaN or Inf, we catch it.
        # The comparison 0 <= nan is False? No, any comparison with NaN returns False.
        # So (nan <= 0) is False. But we need to detect NaN.
        # We can use math.isnan, but that requires import math and might raise TypeError for non-floats.
        # The spec says "raises the TypeError of the comparison" for non-numbers.
        # So we can't use math.isnan on a string.

        # Strategy:
        # 1. If value is not an instance of (int, float), let the comparison raise TypeError.
        # 2. If it is a number, check for <=0, inf, -inf, nan.

        if not isinstance(value, (int, float)):
            # Force the comparison to happen so it raises TypeError if unsupported.
            _ = value <= 0

        # Now we know it's a number (int or float).
        if isinstance(value, bool):
            # Booleans are ints. True is 1 (ok), False is 0 (refused).
            # The logic below handles this: False <= 0 -> True, so refused. True <= 0 -> False, ok.
            pass

        if value <= 0:
            raise ConfigurationError(f"{option} must be positive and finite, got {value}")

        if is_nan:
            raise ConfigurationError(f"{option} must be positive and finite, got {value}")

        if is_inf:
            raise ConfigurationError(f"{option} must be positive and finite, got {value}")

    except TypeError:
        # If the comparison failed (e.g. string, None), re-raise as TypeError.
        raise

    return value


__all__ = [
    "ConfigurationError",
    "DEFAULT_TIMEOUT",
    "ExternalToolError",
    "require_executable",
    "require_timeout",
]
