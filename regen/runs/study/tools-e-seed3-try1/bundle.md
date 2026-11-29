# Regeneration bundle: babregen._tools

Write `src/babregen/_tools.py` from scratch. You do not get the current implementation. Keep every public name and signature of the contract below, satisfy every intent item, and import nothing outside `depends_on`.

## Purpose

The early, clear failures of the commands: the exceptions for a missing executable or an unreachable endpoint (ExternalToolError) and for a refused option (ConfigurationError), the check that an executable is on PATH, the check that a time limit is positive and finite, and the default time limit of one pytest run. The command line maps both exceptions to exit code 2, and tests pin their messages, so the types and the texts are a contract.

Pace: slow (durable evaluations (pytest -m regen), golden tests, and a decision record).

## Architecture (compilation target)

- `_tools` may import from: nothing inside the package
- this unit may import: nothing inside the package
- convention: Python >= 3.13, uv only, black/isort/ruff blocking and ty reported, SPDX header AGPL-3.0-or-later
- convention: standard library only: [project].dependencies stays empty (make guard, no-runtime-deps)
- convention: the tool never imports the modules it describes; it reads source with ast
- convention: the behaviour-stability contract of ADR 0001 decision 10 (check IDs and levels, line format and summary lines, exit codes, schema, the rule accept/1, the Markdown of deletion-test and measures, the bytes of the context bundle) changes only deliberately, with a breaking-change commit and a CHANGELOG entry
- convention: Google-style docstrings, every public symbol has a live ```{python} Examples block on make_sample_repo (quartodoc)
- convention: the local driver is non-deterministic and never runs in make guard; babregen score and mutate are deterministic but slow
- open choice: internal helper decomposition and private names
- open choice: wording of docstrings and of messages that no test pins

## Intent

### TLS-1

- scope: ExternalToolError, ConfigurationError
- invariant: ExternalToolError is a RuntimeError and ConfigurationError is a ValueError, and neither is a subclass of the other. Both are importable from this module by these names.
- reason: The command line catches the two types to report a user error with exit code 2 instead of a traceback, and callers tell a missing tool from a refused option by the type. A shared base class would make one handler swallow the other case.
- checked by: test_the_public_names_are_pinned, test_the_exceptions_have_their_base_classes

### TLS-2

- scope: require_executable
- invariant: `require_executable(name, hint="")` returns the absolute path of the first executable file of that name on PATH. If there is none (also for a file without the execute bit) it raises ExternalToolError with the message `'<name>' was not found on PATH`, followed by ` (<hint>)` when the hint is not empty.
- reason: Tests and the command line show this message to the user, who must see which tool is missing and how to get it. Looking at PATH only, with the rules of the platform, keeps the check free of any process start.
- checked by: test_a_present_executable_is_returned_as_its_absolute_path, test_the_first_executable_on_path_wins, test_a_missing_executable_is_an_external_tool_error, test_the_missing_executable_message_without_a_hint, test_the_missing_executable_message_with_a_hint, test_a_file_without_the_execute_bit_is_not_found

### TLS-3

- scope: require_timeout
- invariant: `require_timeout(value, option)` returns `value` itself, of the same type, when it is greater than zero and finite. Zero, negative numbers, nan and both infinities raise ConfigurationError with the message `<option> must be positive and finite, got <value>`, the value printed as Python prints it. A bool is a number: True is returned and False is refused. A value that is not a number raises the TypeError of the comparison and is not a ConfigurationError.
- reason: A zero, negative, infinite or nan limit would make a pytest run end at once or never, and the verdict of a score or mutation run would mean nothing. The message names the option so that the user knows which flag to correct.
- checked by: test_a_positive_finite_limit_is_returned_unchanged, test_a_limit_that_is_not_positive_and_finite_is_refused, test_the_message_names_the_option_it_is_given, test_the_refusal_is_a_value_error, test_a_bool_is_taken_as_the_integer_it_is, test_a_value_that_is_not_a_number_is_a_type_error_not_a_refusal

### TLS-4

- scope: DEFAULT_TIMEOUT
- invariant: DEFAULT_TIMEOUT is the float 120.0, in seconds, and passes `require_timeout`.
- reason: It is the default of every `--timeout` of the command line and of `local --score-timeout`, and so part of the documented behaviour of score and mutate: a change would silently alter which runs end as timeouts.
- checked by: test_the_default_timeout_is_120_seconds

## Provenance

### tools-provenance: Provenance of babregen._tools

- status: active, date 2026-11-26, approved by Thomas Bartz-Beielstein, 2026-11-26
- driver: module originates from the babregen self-applied tests.
- decision: babregen package structure should be compliant with Python standards
- evidence: file:src/babregen/_tools.py

## Public contract (signatures and docstrings, no bodies)

```python
"""Checks for the external tools and options the commands depend on (standard library only).

The commands call ``git`` and ``lsof``, or talk to a local model server. They fail early
and clearly when one of these is missing: `ExternalToolError` for a missing executable
or an unreachable endpoint, `ConfigurationError` for an option that is refused. The
command line maps both to exit code 2.
"""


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


def require_executable(name: str, hint: str='') -> str:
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
    ...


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
    ...
```

## Durable evaluations

`tests/test_regen_eval__tools.py`

```python
# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of the unit babregen._tools (regen/units/_tools.toml).

These are characterisation tests: they pin the behaviour of the module at the release,
through its public contract only. They fix the exception types and their hierarchy, the
exact messages that the command line prints, the default time limit and the boundary
inputs of `require_timeout`. The executables are scripts in a temporary directory that
replaces PATH, so no external tool and no network is used.
"""

from __future__ import annotations

import os
import stat

import pytest

from babregen import _tools
from babregen._tools import (
    DEFAULT_TIMEOUT,
    ConfigurationError,
    ExternalToolError,
    require_executable,
    require_timeout,
)

pytestmark = pytest.mark.regen


def _make_executable(directory, name):
    path = directory / name
    path.write_text("#!/bin/sh\nexit 0\n")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return path


def test_the_public_names_are_pinned():
    assert sorted(_tools.__all__) == [
        "ConfigurationError",
        "DEFAULT_TIMEOUT",
        "ExternalToolError",
        "require_executable",
        "require_timeout",
    ]


def test_the_default_timeout_is_120_seconds():
    assert DEFAULT_TIMEOUT == 120.0
    assert isinstance(DEFAULT_TIMEOUT, float)
    assert require_timeout(DEFAULT_TIMEOUT, "--timeout") == DEFAULT_TIMEOUT


def test_the_exceptions_have_their_base_classes():
    assert issubclass(ExternalToolError, RuntimeError)
    assert issubclass(ConfigurationError, ValueError)
    assert not issubclass(ExternalToolError, ConfigurationError)
    assert not issubclass(ConfigurationError, ExternalToolError)


def test_a_present_executable_is_returned_as_its_absolute_path(tmp_path, monkeypatch):
    tool = _make_executable(tmp_path, "regen-tool")
    monkeypatch.setenv("PATH", str(tmp_path))
    found = require_executable("regen-tool")
    assert os.path.isabs(found)
    assert os.path.samefile(found, tool)


def test_the_first_executable_on_path_wins(tmp_path, monkeypatch):
    first, second = tmp_path / "a", tmp_path / "b"
    first.mkdir()
    second.mkdir()
    tool = _make_executable(first, "regen-tool")
    _make_executable(second, "regen-tool")
    monkeypatch.setenv("PATH", os.pathsep.join([str(first), str(second)]))
    assert os.path.samefile(require_executable("regen-tool"), tool)


def test_a_missing_executable_is_an_external_tool_error(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path))
    with pytest.raises(ExternalToolError):
        require_executable("lsof")


def test_the_missing_executable_message_without_a_hint(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path))
    with pytest.raises(ExternalToolError) as info:
        require_executable("lsof")
    assert str(info.value) == "'lsof' was not found on PATH"


def test_the_missing_executable_message_with_a_hint(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path))
    with pytest.raises(ExternalToolError) as info:
        require_executable("lsof", "because")
    assert str(info.value) == "'lsof' was not found on PATH (because)"


def test_a_file_without_the_execute_bit_is_not_found(tmp_path, monkeypatch):
    (tmp_path / "plain").write_text("data\n")
    monkeypatch.setenv("PATH", str(tmp_path))
    with pytest.raises(ExternalToolError, match="'plain' was not found on PATH"):
        require_executable("plain")


@pytest.mark.parametrize("value", [0.001, 1, 5, 120.0, 1e9])
def test_a_positive_finite_limit_is_returned_unchanged(value):
    result = require_timeout(value, "--timeout")
    assert result == value
    assert type(result) is type(value)


@pytest.mark.parametrize(
    ("value", "shown"),
    [
        (0, "0"),
        (0.0, "0.0"),
        (-1, "-1"),
        (-2.5, "-2.5"),
        (float("nan"), "nan"),
        (float("inf"), "inf"),
        (float("-inf"), "-inf"),
    ],
)
def test_a_limit_that_is_not_positive_and_finite_is_refused(value, shown):
    with pytest.raises(ConfigurationError) as info:
        require_timeout(value, "--timeout")
    assert str(info.value) == f"--timeout must be positive and finite, got {shown}"


def test_the_message_names_the_option_it_is_given():
    with pytest.raises(
        ConfigurationError, match="^--score-timeout must be positive and finite, got 0$"
    ):
        require_timeout(0, "--score-timeout")


def test_the_refusal_is_a_value_error():
    with pytest.raises(ValueError, match="must be positive and finite"):
        require_timeout(-1.0, "--timeout")


def test_a_bool_is_taken_as_the_integer_it_is():
    assert require_timeout(True, "--timeout") is True
    with pytest.raises(ConfigurationError, match="got False$"):
        require_timeout(False, "--timeout")


def test_a_value_that_is_not_a_number_is_a_type_error_not_a_refusal():
    with pytest.raises(TypeError):
        require_timeout("5", "--timeout")  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        require_timeout(None, "--timeout")  # type: ignore[arg-type]
```

## Consumers (must keep working)

- `src/babregen/cli.py` (code): maps ConfigurationError and ExternalToolError to exit code 2; the default of every --timeout is DEFAULT_TIMEOUT
- `src/babregen/drivers/local.py` (code): checks its options with require_timeout and its executables with require_executable
- `src/babregen/judge.py` (code): refuses a bad time limit with require_timeout before running pytest
- `src/babregen/mutation.py` (code): refuses a bad time limit with require_timeout and raises ConfigurationError for a refused option
- `tests/test_cli.py` (test): pins the exit code 2 for both exceptions
- `tests/test_judge.py` (test): pins the refusal of a bad time limit
- `tests/test_local.py` (test): pins the messages of require_executable (lines 625-628) and of the refused timeouts
- `tests/test_mutation.py` (test): pins ConfigurationError for a refused option
- `tests/test_regen_eval_judge.py` (test): imports both exceptions to judge the behaviour of score
- `src/babregen/commands/score.py` (code): takes the default of --timeout from DEFAULT_TIMEOUT
