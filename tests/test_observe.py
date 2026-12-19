# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The command ``observe`` through ``main``: run, list, promote and dismiss, and the
option ``--observation`` of ``add intent``."""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import pytest

from babregen import load_spec, make_sample_repo
from babregen.cli import main

CALC = "samplepkg.core.calc"


@pytest.fixture
def root(tmp_path: Path) -> Path:
    return make_sample_repo(tmp_path / "demo")


def run(root: Path, *args: str) -> int:
    return main(["--root", str(root), *args])


def released(root: Path) -> Path:
    place = root.parent / "released"
    shutil.copytree(root / "src", place)
    module = place / "samplepkg/core/calc.py"
    module.write_text(module.read_text().replace("a + b", "a - b"))
    return place


def test_observe_run_prints_writes_once_and_exits_with_one(root, capsys):
    place = str(released(root))
    assert run(root, "observe", "run", "--path", place) == 1
    out = capsys.readouterr().out
    assert "samplepkg.core.calc: 0 passed, 1 failed, 0 errors" in out
    assert "  C-1  test_add" in out and "nothing written" in out
    assert not (root / "regen/evidence").exists()
    assert run(root, "observe", "run", "--path", place, "--write", "--date", "2026-12-01") == 1  # fmt: skip
    out = capsys.readouterr().out
    assert "wrote regen/evidence/2026-12-01-calc-c-1.toml" in out
    assert "evidence records written: 1" in out
    assert run(root, "observe", "run", "--path", place, "--write") == 1
    out = capsys.readouterr().out
    assert "known: regen/evidence/2026-12-01-calc-c-1.toml holds this signal" in out
    assert "evidence records written: 0" in out
    assert len(list((root / "regen/evidence").iterdir())) == 1
    assert run(root, "check") == 0


def test_observe_run_exits_with_zero_and_with_two(root, capsys):
    assert run(root, "observe", "run", "--path", str(root / "src")) == 0
    assert "no evaluation failed" in capsys.readouterr().out
    assert run(root, "observe", "run") == 2
    assert "--python" in capsys.readouterr().err
    assert run(root, "observe", "run", "--python", sys.executable) == 2
    assert "does not find the package samplepkg" in capsys.readouterr().err
    place = released(root)
    (place / "samplepkg/core/calc.py").write_text("def other():\n    pass\n")
    assert run(root, "observe", "run", "--path", str(place), "--write") == 2
    out = capsys.readouterr().out
    assert "(not judged)" in out and "not judged: 1 of 1 units" in out
    assert not (root / "regen/evidence").exists()


def test_observe_run_as_json_names_the_package_the_units_and_the_failures(root, capsys):
    place = str(released(root))
    assert run(root, "observe", "run", "--path", place, "--format", "json") == 1
    document = json.loads(capsys.readouterr().out)
    assert document["package"]["name"] == "samplepkg" and document["exit_code"] == 1
    assert document["units"] == [
        {"unit": CALC, "passed": 0, "failed": 1, "errors": 0, "skipped": 0, "judged": True}
    ]  # fmt: skip
    (failure,) = document["failures"]
    assert failure["intent"] == "C-1" and failure["evaluations"] == ["test_add"]
    assert failure["record"] is None and failure["written"] is False


def test_the_queue_is_worked_through_by_commands(root, capsys):
    given = ("--origin", "a report of a user", "--date", "2026-12-01")
    for name, text in (("one", "add(2, True) returned 3."), ("two", "add('a', 'b')")):
        assert run(root, "add", "evidence", "core.calc", "--id", name, "--statement", text, *given) == 0  # fmt: skip
    assert "babregen observe promote one --became WHAT" in capsys.readouterr().out
    assert run(root, "observe", "list", "--today", "2026-12-11") == 0
    out = capsys.readouterr().out
    assert "one  samplepkg.core.calc  -  10 d" in out
    assert "    add(2, True) returned 3." in out
    assert "2 observed, 0 promoted, 0 dismissed" in out and "settle one:" in out
    assert run(root, "observe", "dismiss", "two", "--reason", "str is no number", "--dry-run") == 0  # fmt: skip
    assert capsys.readouterr().out.startswith('status = "dismissed"\n')
    assert run(root, "observe", "dismiss", "two", "--reason", "str is no number") == 0
    assert run(
        root, "add", "intent", "core.calc", "--observation", "one", "--scope", "add",
        "--invariant", "add refuses a bool", "--reason", "True is no number of items",
        "--evaluation", "test_add", "--decision", "why-add",
    ) == 0  # fmt: skip
    capsys.readouterr()
    spec = load_spec(root)
    assert spec.evidence["one"].became == "C-2" and spec.evidence["two"].reason
    assert run(root, "observe", "list") == 0
    assert capsys.readouterr().out == "0 observed, 1 promoted, 1 dismissed\n"
    assert run(root, "observe", "list", "--status", "all", "--format", "json") == 0
    queue = json.loads(capsys.readouterr().out)
    assert [(r["id"], r["status"]) for r in queue["observations"]] == [
        ("one", "promoted"),
        ("two", "dismissed"),
    ]
    assert run(root, "observe", "promote", "two", "--became", "C-1") == 2
    assert "only an observed record is settled" in capsys.readouterr().err
    assert run(root, "check") == 0


def test_observe_promote_names_what_exists(root, capsys):
    assert run(root, "add", "evidence", "core.calc", "C-1", "--id", "one", "--origin", "o", "--statement", "s") == 0  # fmt: skip
    assert run(root, "observe", "promote", "one", "--became", "test_ad") == 2
    assert "test_add" in capsys.readouterr().err
    assert run(root, "observe", "promote", "one", "--became", "commit:abc1234", "--reason", "the release was rebuilt") == 0  # fmt: skip
    seen = load_spec(root).evidence["one"]
    assert (seen.status, seen.became) == ("promoted", "commit:abc1234")
    with pytest.raises(SystemExit):
        run(root, "observe")
