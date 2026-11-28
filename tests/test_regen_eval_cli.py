# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of the unit babregen.cli (regen/units/cli.toml)."""

from __future__ import annotations

import argparse
import json
import os

import pytest

from babregen import make_sample_repo
from babregen.cli import build_parser, main
from babregen.commands import add_command, registrars
from babregen.schema import schema_text

pytestmark = pytest.mark.regen


def subparsers(parser: argparse.ArgumentParser) -> dict[str, argparse.ArgumentParser]:
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            return dict(action.choices)
    raise AssertionError("no sub-parsers")


def test_a_command_that_needs_no_tree_runs_without_regen(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)  # no regen/ here or above
    assert main(["schema", "unit"]) == 0
    assert capsys.readouterr().out == schema_text("unit")


def test_a_command_that_needs_the_tree_fails_without_it(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert main(["check"]) == 2
    assert "no regen/architecture.toml" in capsys.readouterr().err


def test_every_command_of_the_parser_has_a_handler_and_says_whether_it_needs_the_tree():
    commands = subparsers(build_parser())
    assert "check" in commands and "schema" in commands
    for name, parser in commands.items():
        defaults = parser._defaults
        assert callable(defaults["handler"]), name
        assert isinstance(defaults["needs_spec"], bool), name
    assert commands["schema"]._defaults["needs_spec"] is False
    assert commands["check"]._defaults["needs_spec"] is True


def test_a_module_of_the_commands_package_is_registered_without_a_list():
    names = []
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command")
    for register in registrars():
        register(sub)
    names = list(sub.choices)
    assert "schema" in names
    add_command(sub, "extra", lambda args, spec: 0, needs_spec=False)
    assert parser.parse_args(["extra"]).needs_spec is False


def test_the_schema_command_prints_the_schema_text(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    for kind in ("architecture", "unit", "decision"):
        assert main(["schema", kind]) == 0
        assert capsys.readouterr().out == schema_text(kind)


def test_the_schema_command_writes_a_file_with_o(tmp_path, capsys):
    target = tmp_path / "unit.schema.json"
    assert main(["schema", "unit", "-o", str(target)]) == 0
    assert target.read_text(encoding="utf-8") == schema_text("unit")
    assert f"wrote {target}" in capsys.readouterr().out
    assert json.loads(target.read_text(encoding="utf-8"))["type"] == "object"


def test_an_unknown_kind_is_an_argument_error(capsys):
    with pytest.raises(SystemExit) as exc:
        main(["schema", "run"])
    assert exc.value.code == 2
    assert "invalid choice" in capsys.readouterr().err


def test_a_command_with_a_tree_still_gets_its_records(tmp_path, capsys):
    root = make_sample_repo(tmp_path / "demo")
    assert main(["--root", str(root), "check"]) == 0
    assert os.path.isdir(root / "regen")
