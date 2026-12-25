# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Helpers for the tests of a study: a study directory built from fixture files of reports
and runs, in a project that names the study in ``regen/ui.toml``."""

from __future__ import annotations

import hashlib
from dataclasses import replace
from pathlib import Path

from conftest import git

from babregen import studyplan
from babregen.mutation import generate_mutants
from babregen.spec import toml_string

STUDY = "regen/runs/study"
UNIT = "samplepkg.core.calc"
MODULE = "src/samplepkg/core/calc.py"


def mutation_report(root: Path, survivors: int = 3) -> dict:
    """The data of a mutation file in which the last `survivors` of 4 mutants survived.
    With 5 survivors the last mutant stands twice, as M004 and as M005."""
    source = (root / MODULE).read_text(encoding="utf-8")
    mutants = generate_mutants(source)
    mutants += [replace(mutants[-1], id="M005")] * (survivors > len(mutants))
    rows = [
        {
            "id": m.id,
            "line": m.line,
            "end_line": m.end_line,
            "operator": m.operator,
            "original": m.original,
            "mutated": m.mutated,
            "diff": m.diff,
            "killed": index < len(mutants) - survivors,
            "detail": "1 failed" if index < len(mutants) - survivors else "survived",
        }
        for index, m in enumerate(mutants)
    ]
    return {
        "unit": UNIT,
        "module": MODULE,
        "module_sha256": hashlib.sha256(source.encode("utf-8")).hexdigest(),
        "babregen_version": "0.2.0",
        "base": (
            git(root, "rev-parse", "HEAD") if (root / ".git").exists() else "0" * 40
        ),
        "dirty": False,
        "python": "3.14.0",
        "pytest": "9.0.0",
        "packages_sha256": "0" * 64,
        "timeout_s": 120.0,
        "evaluations": ["tests/test_regen_eval_calc.py"],
        "baseline_passed": 1,
        "planted": len(mutants),
        "killed": len(mutants) - survivors,
        "mutant": rows,
    }


def _toml(value: object) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, list):
        return f"[{', '.join(map(_toml, value))}]"
    return str(value) if isinstance(value, int | float) else toml_string(str(value))


def _mutation_toml(data: dict) -> str:
    head = ["format = 1"]
    head += [f"{k} = {_toml(v)}" for k, v in data.items() if k != "mutant"]
    for row in data["mutant"]:
        head += ["", "[[mutant]]", *(f"{k} = {_toml(v)}" for k, v in row.items())]
    return "\n".join(head) + "\n"


def fixture_report(
    sub,
    name="regen/runs/mutate/2026-01-01-core.calc-abcdef123456.toml",
    survivors=2,
    **change,
):
    data = (
        mutation_report(sub, survivors)
        | {"base": git(sub, "rev-parse", "HEAD")}
        | change
    )
    path = sub / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_mutation_toml(data), encoding="utf-8")
    return path


def _run_toml(directory: Path, **top) -> None:
    directory.mkdir(parents=True)
    head = {
        "unit": "core.calc",
        "protocol": "score",
        "status": "completed",
        "accepted": False,
        "rule": "accept/1",
    } | top
    lines = [
        f"{k} = {v!r}".replace("True", "true")
        .replace("False", "false")
        .replace("'", '"')
        for k, v in head.items()
    ]
    lines += [
        "",
        "[[attempt]]",
        "n = 1",
        "wrote_module = true",
        "evaluations_passed = 3",
        "evaluations_failed = 1",
        "evaluations_errors = 0",
    ]
    lines += [
        "",
        "[final]",
        "attempt = 1",
        "unit_tests_passed = 2",
        "unit_tests_failed = 0",
        "unit_tests_errors = 0",
        "dependents_passed = 1",
        "dependents_failed = 0",
    ]
    (directory / "run.toml").write_text("\n".join(lines) + "\n")
    (directory / "candidate.py").write_text("x = 1\n")


def run_toml(directory: Path, **top) -> None:
    """`_run_toml` with tables: ``generator={"seed": 1}``, ``base={...}``."""
    tables = {k: top.pop(k) for k in list(top) if isinstance(top[k], dict)}
    _run_toml(directory, **top)
    path = directory / "run.toml"
    text = path.read_text()
    if top.get("status") == "aborted":
        # an aborted run has no verdict: `drivers.local._abort` drops these keys
        text = text.split("\n[final]")[0]
        text = "".join(
            line + "\n"
            for line in text.splitlines()
            if not line.startswith(("accepted =", "rule ="))
        )
    for name, table in tables.items():
        text += f"\n[{name}]\n" + "".join(
            f"{k} = {v!r}\n".replace("'", '"') for k, v in table.items()
        )
    path.write_text(text)


def run(sub: Path, name: str, seed: int = 1, **top) -> Path:
    """A run of the generator directly below the study directory."""
    where = sub / STUDY / name
    run_toml(
        where,
        **({"protocol": "regeneration", "generator": {"seed": seed}} | top),
    )
    return where


def name_the_study(sub: Path) -> None:
    studyplan.write_ui(sub, studyplan.UiConfig(study="study"))


def closed_machine_part(sub, commit: bool) -> tuple[str, str]:
    """A study with two controls, a mutation report with survivors, an accepted
    and a rejected run and their rescored copies; named in regen/ui.toml. Returns the
    mutation report and the rejected run."""
    base = {"commit": git(sub, "rev-parse", "HEAD")}
    run_toml(sub / STUDY / "controls" / "calc-positive", accepted=True, base=base)
    run_toml(sub / STUDY / "controls" / "calc-negative", accepted=False, base=base)
    fixture_report(sub, f"{STUDY}/mutation/core.calc.toml")
    run(sub, "core.calc-seed1-try1", 1, accepted=True, base=base)
    run(sub, "core.calc-seed2-try1", 2, accepted=False, base=base)
    run_toml(sub / STUDY / "rescore" / "core.calc-seed1-try1", accepted=True)
    run_toml(sub / STUDY / "rescore" / "core.calc-seed2-try1", accepted=False)
    name_the_study(sub)
    git(sub, "add", "regen/ui.toml")
    git(sub, "commit", "-q", "-m", "the study is named")
    if commit:
        git(sub, "add", "-A")
        git(sub, "commit", "-q", "-m", "the machine part")
    return f"{STUDY}/mutation/core.calc.toml", f"{STUDY}/core.calc-seed2-try1"
