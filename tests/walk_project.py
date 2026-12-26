# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""A small project under git, and the files that a study leaves in it."""

from __future__ import annotations

import subprocess
from dataclasses import replace
from pathlib import Path

from babregen import load_spec, make_sample_repo, new_decision
from babregen.limits import Limits
from babregen.studyplan import Control, StudyPlan, UiConfig, load_ui, write_ui

UNIT = "samplepkg.core.calc"
MODULE = "src/samplepkg/core/calc.py"


def git(root: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-c", "user.name=Ada", "-c", "user.email=a@example.org", *args],
        cwd=root,
        check=True,
        capture_output=True,
        text=True,
    ).stdout


def project(root: Path) -> Path:
    """The sample repository with one commit and the name of its author."""
    made = make_sample_repo(root)
    git(made, "init", "-q", "-b", "main")
    git(made, "config", "user.name", "Ada")
    git(made, "config", "user.email", "a@example.org")
    git(made, "add", ".")
    git(made, "commit", "-q", "-m", "init")
    return made


def put(root: Path, rel: str, text: str) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def planned(root: Path, **limits: float) -> UiConfig:
    """A committed plan of one unit with its protocol record."""
    plan = StudyPlan(
        units=(UNIT,),
        controls=(
            Control("calc-positive", UNIT, "accepted", "module"),
            Control("calc-negative", UNIT, "rejected", "docstring"),
        ),
        limits=Limits(**limits),  # type: ignore[arg-type]
    )
    ui = UiConfig(protocol="study-protocol", study="study", plan=plan)
    write_ui(root, ui)
    new_decision(
        load_spec(root),
        ui.protocol,
        title="Protocol",
        driver="A study.",
        decision="Do it.",
        approved_by="tester",
    )
    git(root, "add", ".")
    git(root, "commit", "-q", "-m", "plan")
    return ui


def control(root: Path, name: str, accepted: bool) -> None:
    put(
        root,
        f"regen/runs/study/controls/{name}/run.toml",
        f'unit = "core.calc"\nprotocol = "score"\nstatus = "completed"\n'
        f"accepted = {str(accepted).lower()}\n[base]\ncommit = \"{'0' * 40}\"\n",
    )


def controls(root: Path) -> None:
    control(root, "calc-positive", True)
    control(root, "calc-negative", False)


def mutation(root: Path, *survivors: int) -> None:
    """A mutation report whose survivors stand at the lines `survivors`."""
    mutants = "".join(
        f'[[mutant]]\nid = "M{n:03d}"\nline = {line}\nkilled = false\ndiff = "-a\\n+b"\n'
        for n, line in enumerate(survivors, 1)
    )
    base = git(root, "rev-parse", "HEAD").strip()
    put(
        root,
        f"regen/runs/study/mutation/{UNIT}.toml",
        f'unit = "{UNIT}"\nmodule = "{MODULE}"\nbase = "{base}"\n'
        f"planted = {len(survivors) + 1}\nkilled = 1\n{mutants}",
    )


def run(
    root: Path,
    seed: int,
    accepted: bool | None,
    *,
    attempt: int = 1,
    abort: str = "network",
    failing: str = "tests/test_regen_eval_calc.py::test_add",
) -> str:
    """The record of one rebuild; `accepted` None for an aborted one."""
    name = f"core.calc-full-seed{seed}-try{attempt}"
    base = git(root, "rev-parse", "HEAD").strip()
    head = (
        'unit = "core.calc"\nprotocol = "regeneration"\n'
        'protocol_record = "study-protocol"\n'
        'started = "2026-01-01T10:00:00Z"\nfinished = "2026-01-01T10:06:00Z"\n'
    )
    if accepted is None:
        rest = (
            f'status = "aborted"\nabort_class = "{abort}"\n'
            f'abort_reason = "the server went away"\n[base]\ncommit = "{base}"\n'
            f"[generator]\nseed = {seed}\n"
        )
    else:
        rest = (
            f'status = "completed"\naccepted = {str(accepted).lower()}\n'
            f'[base]\ncommit = "{base}"\n[generator]\nseed = {seed}\n'
            f"[final]\nattempt = 1\n[[attempt]]\nn = 1\nwrote_module = true\n"
        )
        put(
            root, f"regen/runs/study/{name}/calc-1.py", "def add(a, b):\n    return a\n"
        )
        put(root, f"regen/runs/study/{name}/bundle.md", "## Intent\n\nAdd.\n")
        put(
            root,
            f"regen/runs/study/{name}/evaluations-1.txt",
            (
                ""
                if accepted
                else f"babregen: failing evaluations\nFAILED {failing}\n    calc.py:1: assert 1 == 3\n"
            ),
        )
    put(root, f"regen/runs/study/{name}/run.toml", head + rest)
    return name


def rescored(root: Path, name: str) -> None:
    record = root / f"regen/runs/study/{name}/run.toml"
    put(root, f"regen/runs/study/rescore/{name}/run.toml", record.read_text())


def commit_study(root: Path) -> None:
    git(root, "add", "regen/runs/study")
    git(root, "commit", "-q", "-m", "study")


def clone(tmp_path: Path, name: str, source: Path) -> Path:
    """A clone of `source`, which stands for another machine of a study."""
    git(tmp_path, "clone", "-q", str(source), name)
    made = tmp_path / name
    git(made, "config", "user.name", "Ada")
    git(made, "config", "user.email", "a@example.org")
    return made


def split(root: Path, machines: int) -> None:
    """Split the committed plan over `machines`."""
    ui = load_ui(root)
    assert ui.plan is not None
    write_ui(root, replace(ui, plan=replace(ui.plan, machines=machines)))
    put(root, "regen/runs/.gitignore", "machine.txt\n")
    git(root, "add", "regen/ui.toml", "regen/runs/.gitignore")
    git(root, "commit", "-q", "-m", "split")
