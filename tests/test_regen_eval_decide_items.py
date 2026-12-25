# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of the questions of a study (`babregen.decide.items`)."""

from __future__ import annotations

import pytest
from conftest import git_available
from walk_project import (
    UNIT,
    commit_study,
    controls,
    git,
    mutation,
    planned,
    project,
    put,
    rescored,
    run,
)

from babregen import state
from babregen._tools import read_toml
from babregen.decide import items
from babregen.decide.items import gate_items

pytestmark = [
    pytest.mark.regen,
    pytest.mark.skipif(not git_available(), reason="git is not installed"),
]


def test_the_code_is_shown_around_the_changed_lines(tmp_path):
    root = project(tmp_path / "demo")
    doc = "".join(f"    Line {n} of the docstring.\n" for n in range(40))
    body = "".join(f"    x{n} = {n}\n" for n in range(20))
    module = (
        f'def add(a, b):\n    """Add.\n\n{doc}    """\n{body}'
        "    y = (a\n         + b)\n    return y\n"
    )
    put(root, "src/samplepkg/core/calc.py", module)
    git(root, "commit", "-q", "-am", "long")
    planned(root)
    controls(root)
    lines = module.splitlines()
    first = lines.index("    y = (a") + 1
    mutation(root, first)
    report = root / f"regen/runs/study/mutation/{UNIT}.toml"
    report.write_text(report.read_text() + f"end_line = {first + 1}\n")
    run(root, 1, True)
    rescored(root, "core.calc-full-seed1-try1")
    for _ in range(4):
        run(root, 2, True)
    rescored(root, "core.calc-full-seed2-try1")
    plan_runs = state.position(root)
    assert plan_runs.place == "rebuilds"
    items = gate_items(root, {UNIT: read_toml(report)}, {})
    code = items[0]["evidence"][0]
    short = code["short"].splitlines()
    assert short[0].endswith("def add(a, b):") and short[1].strip() == "..."
    assert "docstring" not in code["short"] and "docstring" in code["text"]
    assert [line[0] for line in short].count(">") == 2
    assert len(short) == 2 + 5 + 2 + 1


def test_a_long_failed_case_has_a_short_form(tmp_path):
    root = project(tmp_path / "demo")
    planned(root, failures=1)
    controls(root)
    mutation(root)
    name = run(root, 1, False)
    failed = "".join(
        f"FAILED tests/test_regen_eval_calc.py::test_add[{n}]\n    one\n    two\n"
        for n in range(13)
    )
    put(
        root,
        f"regen/runs/study/{name}/evaluations-1.txt",
        f"babregen: failing evaluations\n{failed}",
    )
    module = (root / "src/samplepkg/core/calc.py").read_text()
    rebuilt = module.replace("\n", "\n\n") + "".join(f"v{n} = 0\n" for n in range(60))
    put(root, f"regen/runs/study/{name}/calc-1.py", rebuilt)
    rescored(root, name)
    commit_study(root)
    (item,) = state.position(root).items
    assert "1 of 1 failed run (seed 1)." in item["question"]
    shown = {e["title"]: e for e in item["evidence"]}
    failures = shown["What failed"]["short"].splitlines()
    assert failures[-1] == "and 10 more failed evaluations" and len(failures) == 7
    assert shown["What failed"]["text"].count("test_add") == 13
    assert shown["What the records demand"]["wrap"] == 2
    diff = shown["The rebuild against the original"]
    assert len(diff["short"].splitlines()) == 31 and "more lines" in diff["short"]
    assert "-def add" not in diff["short"] and len(diff["text"]) > len(diff["short"])


def test_a_change_is_shown_by_its_removed_and_added_lines():
    diff = "--- original\n+++ M001\n@@ -1,3 +1,3 @@\n a = 1\n\n-b = 2\n+b = 3\n c = 4"
    assert items._changed(diff) == "-b = 2\n+b = 3"
