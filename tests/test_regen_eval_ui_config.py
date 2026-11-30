# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of the unit babregen.ui.config (regen/units/ui.config.toml).

The strict loading and writing of regen/ui.toml and machine.toml. They bind to the
public contract and build every file below a temporary directory.
"""

from __future__ import annotations

import stat

import pytest

from babregen._tools import ConfigurationError
from babregen.ui import config

SHA = "ab" * 32

pytestmark = pytest.mark.regen


def test_a_missing_file_gives_the_defaults(tmp_path):
    assert config.load_ui(tmp_path) == config.UiConfig()
    assert config.load_machine(tmp_path) == config.MachineConfig()
    assert config.MachineConfig().effective_port == config.DEFAULT_PORT == 8765


def test_ui_toml_round_trips(tmp_path):
    chosen = config.UiConfig(("samplepkg", "samplepkg.core"), "my-protocol")
    path = config.write_ui(tmp_path, chosen)
    assert path == tmp_path / "regen" / "ui.toml"
    assert path.read_text().splitlines()[1] == "format = 1"
    assert config.load_ui(tmp_path) == chosen


def test_machine_toml_round_trips_and_is_private(tmp_path):
    chosen = config.MachineConfig(
        9000,
        config.LocalOptions(
            "qwen/qwen3-coder-30b", SHA, 32768, "http://127.0.0.1:1234"
        ),
    )
    path = config.write_machine(tmp_path, chosen)
    assert config.load_machine(tmp_path) == chosen
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert not list(tmp_path.glob(".*.tmp"))


def test_unset_keys_are_left_out(tmp_path):
    config.write_machine(tmp_path, config.MachineConfig())
    assert (tmp_path / "machine.toml").read_text() == "format = 1\n"


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("format = 1\nport = 1\nsurprise = 2\n", "unknown key 'surprise'"),
        ("format = 1\n[local]\nmodle = 'x'\n", "unknown key local.'modle'"),
        ("port = 8765\n", "format must be 1"),
        ("format = 2\n", "format must be 1"),
        ("format = 1\nport = '80'\n", "port must be an integer"),
        ("format = 1\nport = true\n", "port must be an integer"),
        ("format = 1\nport = 70000\n", "port must be a number from 1 to 65535"),
        ("format = 1\n[local]\nmodel_sha256 = 'abc'\n", "64 hexadecimal digits"),
        ("format = 1\n[local]\ncontext_length = 0\n", "positive integer"),
        ("format = 1\n[local]\nendpoint = 'http://example.org'\n", "of this machine"),
        ("format = 1\n[local]\nendpoint = 'file:///x'\n", "of this machine"),
        ("format = 1\nport = \n", "invalid TOML"),
    ],
)
def test_machine_toml_is_strict_and_names_the_file(tmp_path, text, message):
    (tmp_path / "machine.toml").write_text(text)
    with pytest.raises(ConfigurationError) as caught:
        config.load_machine(tmp_path)
    assert str(tmp_path / "machine.toml") in str(caught.value)
    assert message in str(caught.value)


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("format = 1\nprojects = []\n", "unknown key 'projects'"),
        ("format = 1\npilots = 'a'\n", "pilots must be an array"),
        ("format = 1\npilots = [1]\n", "array of strings"),
        ("format = 1\npilots = ['a/b']\n", "not a dotted package name"),
        ("format = 1\npilots = ['a', 'a']\n", "twice"),
        ("format = 1\nprotocol = '../x'\n", "not a decision id"),
    ],
)
def test_ui_toml_is_strict_and_names_the_file(tmp_path, text, message):
    (tmp_path / "regen").mkdir()
    (tmp_path / "regen" / "ui.toml").write_text(text)
    with pytest.raises(ConfigurationError) as caught:
        config.load_ui(tmp_path)
    assert str(tmp_path / "regen" / "ui.toml") in str(caught.value)
    assert message in str(caught.value)


def test_the_settings_form_means_not_set_by_an_empty_field():
    fields = {"port": "", "model": " m ", "context_length": "4096", "endpoint": ""}
    machine = config.machine_from_fields(fields)
    assert machine.port is None
    assert machine.local == config.LocalOptions("m", None, 4096, None)


@pytest.mark.parametrize(
    "fields",
    [{"port": "abc"}, {"port": "0"}, {"port": "-1"}, {"context_length": "1.5"}],
)
def test_the_settings_form_refuses_a_value_that_is_not_in_range(fields):
    with pytest.raises(ConfigurationError):
        config.machine_from_fields(fields)


def test_a_model_that_starts_with_a_dash_is_refused_because_it_becomes_an_argument():
    with pytest.raises(ValueError, match="must not start with a dash"):
        config.LocalOptions(model="--help")
    assert config.LocalOptions(model="qwen/x").model == "qwen/x"
