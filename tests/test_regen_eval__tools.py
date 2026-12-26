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
        "ADVICE_TIMEOUT",
        "ADVICE_TOKENS",
        "CONTEXT_LENGTH",
        "ConfigurationError",
        "DEFAULT_TIMEOUT",
        "ENDPOINT",
        "ExternalToolError",
        "MAX_TOKENS",
        "SESSION_TIMEOUT",
        "SUMMARY_TOKENS",
        "read_toml",
        "require_executable",
        "require_timeout",
        "sampling_problem",
        "write_atomic",
    ]


def test_the_default_timeout_is_120_seconds():
    assert DEFAULT_TIMEOUT == 120.0
    assert isinstance(DEFAULT_TIMEOUT, float)
    assert require_timeout(DEFAULT_TIMEOUT, "--timeout") == DEFAULT_TIMEOUT


def test_the_sizes_for_a_new_study_are_named_once():
    sizes = (_tools.CONTEXT_LENGTH, _tools.MAX_TOKENS, _tools.SUMMARY_TOKENS)
    assert sizes == (131072, 65536, 32768)
    assert _tools.SESSION_TIMEOUT == 3600
    assert _tools.ENDPOINT == "http://127.0.0.1:1234"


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


def test_the_ranges_of_the_sampling_values():
    from babregen._tools import sampling_problem

    nan = float("nan")
    inf = float("inf")
    good = {
        "temperature": (0, 0.7),
        "top_p": (0.1, 1),
        "top_k": (0, 20),
        "score_timeout": (0.5, 120),
    }
    for key, values in good.items():
        assert [sampling_problem(key, v) for v in values] == [None, None]
    assert sampling_problem("temperature", -0.1) == "must be finite and not negative"
    assert sampling_problem("temperature", inf) == "must be finite and not negative"
    assert sampling_problem("top_p", 0) == "must be in (0, 1]"
    assert sampling_problem("top_p", 1.5) == "must be in (0, 1]"
    assert sampling_problem("top_k", -1) == "must not be negative"
    assert sampling_problem("score_timeout", 0) == "must be positive and finite"
    assert sampling_problem("score_timeout", inf) == "must be positive and finite"
    for key in good:
        assert sampling_problem(key, nan) is not None
    with pytest.raises(KeyError):
        sampling_problem("seed", 1)


# --- TLS-6: one reader and one writer of files ------------------------------------------


@pytest.mark.parametrize(
    "content",
    [None, b"unit = \xff\n", b"unit = = 1\n"],
    ids=["missing", "not UTF-8", "not TOML"],
)
def test_a_toml_file_that_cannot_be_read_is_a_configuration_error(tmp_path, content):
    file = tmp_path / "run.toml"
    if content is not None:
        file.write_bytes(content)
    with pytest.raises(ConfigurationError) as caught:
        _tools.read_toml(file, "the run record")
    assert str(caught.value).startswith(f"{file}: cannot read the run record (")
    with pytest.raises(ConfigurationError, match="cannot read the file"):
        _tools.read_toml(tmp_path / "taken.toml")
    file.write_text('unit = "core.calc"\n[tool]\nn = 1\n', encoding="utf-8")
    assert _tools.read_toml(file) == {"unit": "core.calc", "tool": {"n": 1}}


def test_an_atomic_write_replaces_the_file_in_one_step(tmp_path, monkeypatch):
    file = tmp_path / "a.toml"
    _tools.write_atomic(file, b"x = 1\n")
    assert file.read_bytes() == b"x = 1\n"
    assert stat.S_IMODE(file.stat().st_mode) == 0o644
    _tools.write_atomic(file, b"x = 2\n", 0o600)
    assert file.read_bytes() == b"x = 2\n"
    assert stat.S_IMODE(file.stat().st_mode) == 0o600
    assert [p.name for p in tmp_path.iterdir()] == ["a.toml"]

    def refuse(source, target):
        raise OSError("no replace today")

    monkeypatch.setattr(os, "replace", refuse)
    with pytest.raises(OSError, match="no replace today"):
        _tools.write_atomic(file, b"x = 3\n")
    # the old file stands, and no temporary file is left
    assert file.read_bytes() == b"x = 2\n"
    assert [p.name for p in tmp_path.iterdir()] == ["a.toml"]
