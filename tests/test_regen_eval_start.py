# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of the unit `start`: only its public surface is used."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from babregen import check_architecture, load_spec, make_sample_repo
from babregen._tools import ConfigurationError
from babregen.start import (
    Step,
    draft_architecture,
    draft_evaluations,
    next_step,
    unrecorded_modules,
    write_architecture,
    write_evaluations,
)

pytestmark = pytest.mark.regen

ARCHITECTURE = "regen/architecture.toml"


@pytest.fixture
def root(tmp_path: Path) -> Path:
    return make_sample_repo(tmp_path / "demo")


def bare(root: Path) -> Path:
    """The sample repository without its records."""
    for path in sorted((root / "regen").rglob("*"), reverse=True):
        path.unlink() if path.is_file() else path.rmdir()
    (root / "regen").rmdir()
    return root


def allowed(text: str) -> dict[str, str]:
    block = text[text.index("[allowed]") : text.index("[pace]")]
    pairs = (line.split(" = ") for line in block.splitlines() if " = " in line)
    return {key.strip('"'): value for key, value in pairs}


def test_the_draft_lists_every_subpackage_with_the_imports_of_today(root):
    text = draft_architecture(bare(root))
    assert 'package = "samplepkg"' in text and 'source_dir = "src"' in text
    assert allowed(text) == {"__init__": "[]", "app": '["core"]', "core": "[]"}
    assert "known_cycles = []" in text and 'doc_globs = ["docs/*.qmd"]' in text
    # a top-level module is a key, and what it imports is listed
    (root / "src/samplepkg/tool.py").write_text(
        "from samplepkg.app import main\nfrom . import core\nimport os\n"
    )
    assert allowed(draft_architecture(root))["tool"] == '["app", "core"]'
    assert draft_architecture(root) == draft_architecture(root, "samplepkg", "src")


def test_the_written_architecture_loads_and_passes_its_check(root):
    written = write_architecture(bare(root))
    assert written == root / ARCHITECTURE
    assert (root / "regen/units").is_dir() and (root / "regen/decisions").is_dir()
    spec = load_spec(root)
    assert spec.architecture.package == "samplepkg" and spec.units == {}
    assert check_architecture(spec) == []


def test_a_cycle_between_subpackages_is_drafted_as_a_known_cycle(root):
    (root / "src/samplepkg/core/back.py").write_text("from samplepkg.app import main\n")
    text = draft_architecture(bare(root))
    assert 'known_cycles = [["app", "core"]]' in text
    write_architecture(root)
    assert [
        f.id for f in check_architecture(load_spec(root)) if f.level == "error"
    ] == []


def test_the_package_is_found_or_must_be_named(root, tmp_path):
    with pytest.raises(ConfigurationError, match="no package"):
        draft_architecture(tmp_path / "nothing")
    other = root / "src/otherpkg"
    other.mkdir()
    (other / "__init__.py").write_text("")
    with pytest.raises(ConfigurationError, match="--package: otherpkg, samplepkg"):
        draft_architecture(root)
    assert 'package = "otherpkg"' in draft_architecture(root, package="otherpkg")
    with pytest.raises(ConfigurationError, match="no package 'nope'"):
        draft_architecture(root, package="nope")
    # a package in the root, without src
    flat = tmp_path / "flat"
    (flat / "pkg").mkdir(parents=True)
    (flat / "pkg/__init__.py").write_text("")
    assert 'source_dir = "."' in draft_architecture(flat)


def test_an_architecture_file_is_never_overwritten(root):
    before = (root / ARCHITECTURE).read_bytes()
    with pytest.raises(ConfigurationError, match="not overwritten"):
        write_architecture(root)
    assert (root / ARCHITECTURE).read_bytes() == before


def test_the_first_evaluation_file_has_a_failing_test_for_each_public_name(root):
    spec = load_spec(root)
    path, text = draft_evaluations(spec, "app.main")
    assert path == root / "tests/test_regen_eval_main.py"
    assert draft_evaluations(spec, "samplepkg.app.main") == (path, text)
    assert "pytestmark = pytest.mark.regen" in text
    assert (
        "from samplepkg.app.main import total" in text and "def test_total():" in text
    )
    assert write_evaluations(spec, "app.main") == path
    done = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", str(path)],
        cwd=root,
        env={"PYTHONPATH": str(root / "src"), "PATH": "/usr/bin:/bin"},
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 1 and "1 failed" in done.stdout
    assert "write this evaluation" in done.stdout
    with pytest.raises(FileNotFoundError, match="no such module"):
        draft_evaluations(spec, "app.nope")


def test_an_evaluation_file_that_exists_is_never_changed(root):
    existing = root / "tests/test_regen_eval_calc.py"
    before = existing.read_bytes()
    assert write_evaluations(load_spec(root), "core.calc") is None
    assert existing.read_bytes() == before


def test_next_step_follows_the_order_of_the_work(root, tmp_path):
    assert next_step(tmp_path / "empty") == Step(
        "There is no regen/architecture.toml.", "babregen init"
    )
    # the sample repository is clean and its unit has no run
    assert next_step(root).command == "babregen run samplepkg.core.calc"
    files = sorted(p for p in root.rglob("*") if p.is_file())
    state = [p.read_bytes() for p in files]
    (root / "regen/units/core.calc.toml").unlink()
    (root / ARCHITECTURE).unlink()
    write_architecture(root)
    spec = load_spec(root)
    assert unrecorded_modules(spec) == ["samplepkg.app.main", "samplepkg.core.calc"]
    step = next_step(root)
    assert step.command == "babregen unit samplepkg.app.main" and "2" in step.why
    # reading the state wrote nothing
    del files, state
    before = sorted(p for p in root.rglob("*") if p.is_file())
    next_step(root)
    assert sorted(p for p in root.rglob("*") if p.is_file()) == before


def test_next_step_names_the_observations_that_wait_when_nothing_else_is_due(root):
    from babregen.graph import unit_nodes

    name = "samplepkg.core.calc"
    nodes = unit_nodes(load_spec(root), name)
    out = root / "regen/runs/2026-12-01-calc"
    out.mkdir(parents=True)
    (out / "run.toml").write_text(
        'unit = "core.calc"\nstarted = "2026-12-01T00:00:00Z"\nstatus = "completed"\n'
        f"\n[inputs]\nnodes = {json.dumps(list(nodes))}\n"
        f"nodes_sha256 = {json.dumps(list(nodes.values()))}\n",
        encoding="utf-8",
    )
    assert next_step(root) == Step("The check is clean and every unit is current.", "")
    seen = (
        'unit = "samplepkg.core.calc"\ndate = {day}\norigin = "a report"\n'
        'statement = "add(2, True) returned 3."\n'
    )
    (root / "regen/evidence").mkdir()
    for key, day in (("late", "2026-12-09"), ("early", "2026-12-02")):
        record = root / f"regen/evidence/{key}.toml"
        record.write_text(seen.format(day=day), encoding="utf-8")
    step = next_step(root)
    assert step.command == "babregen observe list"
    assert "2" in step.why and "early" in step.why
    # an observation is no node: the unit stays current
    for key in ("late", "early"):
        record = root / f"regen/evidence/{key}.toml"
        record.write_text(
            record.read_text(encoding="utf-8")
            + 'status = "dismissed"\nsettled = 2026-12-10\nreason = "no promise"\n',
            encoding="utf-8",
        )
    assert next_step(root).command == ""


def test_next_step_names_the_first_error_of_the_check(root):
    record = root / "regen/units/core.calc.toml"
    text = record.read_text(encoding="utf-8")
    record.write_text(text[: text.index("[[intent]]")], encoding="utf-8")
    step = next_step(root)
    assert step.command == "babregen help INTENT01" and "INTENT01" in step.why
    (root / ARCHITECTURE).write_text("package = \n", encoding="utf-8")
    broken = next_step(root)
    assert broken.command == "babregen check" and "do not load" in broken.why
