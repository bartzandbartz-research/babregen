# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""A project for the tests of ``babregen coding``: a git repository with a rejected run.

Everything here is a FIXTURE. The run is a copy of ``tests/fixtures/review/
fibonacci-score-binet`` whose base commit is a real commit of the temporary repository,
so that quotes of ``tests/`` and ``src/`` files can be read at that commit. The rater is
always ``fixture-rater``; the proposals are written by the tests.
"""

from __future__ import annotations

import shutil
from dataclasses import dataclass
from pathlib import Path

from conftest import git, write
from review_data import FIXTURES, T0, T1, T2, T3

from babregen import make_sample_repo
from babregen.review import dump
from babregen.review.runs import evaluation_failures, read_run

RUN_NAME = "fibonacci-score-binet"
EVAL_FILE = "tests/test_regen_eval_fibonacci.py"
EVAL_TEXT = "".join(f"# line {n}\n" for n in range(1, 21)) + (
    "def test_a_large_value_is_an_exact_int():\n"
    "    assert fibonacci(100) == 354224848179261915075\n"
)


@dataclass
class Project:
    """A project root, the copied run directory and the commit the run names as base."""

    root: Path
    run: Path
    base: str

    @property
    def coding(self) -> Path:
        return self.root / "regen" / "runs" / "study" / "coding"

    def lines(self, name: str) -> list[str]:
        return (self.run / name).read_text(encoding="utf-8").splitlines()

    def line_of(self, name: str, needle: str) -> int:
        """The number of the first line of a run file that contains `needle`."""
        for number, line in enumerate(self.lines(name), 1):
            if needle in line:
                return number
        raise AssertionError(f"{needle!r} not in {name}")

    def copy_run(self, name: str) -> Path:
        """A second copy of the run under another name."""
        target = self.run.parent / name
        shutil.copytree(self.run, target)
        return target


def make_project(tmp_path: Path) -> Project:
    """A committed repository with the evaluation file and a run that names its commit."""
    root = make_sample_repo(tmp_path / "proj")
    write(root, EVAL_FILE, EVAL_TEXT)
    git(root, "init", "-q")
    git(root, "add", ".")
    git(root, "commit", "-q", "-m", "base")
    base = git(root, "rev-parse", "HEAD")
    run = root / "regen" / "runs" / "study" / RUN_NAME
    shutil.copytree(FIXTURES / RUN_NAME, run)
    record = (run / "run.toml").read_text(encoding="utf-8")
    old = "044b1390883b0d58c385dacd9295c4eaad594b20"
    (run / "run.toml").write_text(record.replace(old, base), encoding="utf-8")
    return Project(root, run, base)


def valid_proposal(project: Project) -> dict:
    """A proposal that passes `check` for the fixture run (all quotes are real lines)."""
    run = read_run(project.run)
    nodes = [f.nodeid for f in evaluation_failures(run)]
    assert len(nodes) == 5
    score = "evaluations-1.txt"
    return {
        "run": RUN_NAME,
        "proposed_by": "fixture-agent",
        "final_attempt": 1,
        "category": "generator error",
        "confidence": "medium",
        "dominant_group": 2,
        "dominant_cause": "The records demand a TypeError for a float or a bool index.",
        "reason": "The records say it in a decision, and the rebuild does not do it.",
        "evaluations_failed": 5,
        "evaluations_total": 10,
        "group": [
            {
                "title": "floats are inexact",
                "category": "generator error",
                "evaluations": 2,
                "tests": nodes[:2],
                "expected": "Exact integers for every index.",
                "delivered": "A float result that is inexact from n = 71.",
                "records_searched": "",
                "quote": [
                    {
                        "role": "score",
                        "file": score,
                        "line": project.line_of(score, "py:26: assert"),
                        "text": "tests/test_regen_eval_fibonacci.py:26: assert "
                        "354224848179263111168 == 354224848179261915075",
                    },
                    {
                        "role": "records",
                        "file": "bundle.md",
                        "line": project.line_of("bundle.md", "no floating-point"),
                        "text": "- convention: arguments and results are Python ints; "
                        "no floating-point arithmetic",
                    },
                    {
                        "role": "rebuild",
                        "file": "fibonacci-1.py",
                        "line": project.line_of("fibonacci-1.py", "PHI = "),
                        "text": "PHI = (1 + 5**0.5) / 2",
                    },
                    {
                        "role": "evaluation",
                        "file": EVAL_FILE,
                        "line": 22,
                        "text": "    assert fibonacci(100) == 354224848179261915075",
                    },
                ],
            },
            {
                "title": "float and bool indices are not refused",
                "category": "generator error",
                "evaluations": 3,
                "tests": nodes[2:],
                "expected": "A TypeError for an index that is not an int.",
                "delivered": "The closed formula accepts floats and bools.",
                "records_searched": "",
                "quote": [
                    {
                        "role": "records",
                        "file": "bundle.md",
                        "line": project.line_of("bundle.md", "refuse everything else"),
                        "text": "refuse everything else with TypeError",
                    },
                    {
                        "role": "score",
                        "file": score,
                        "line": project.line_of(
                            score,
                            "FAILED tests/test_regen_eval_fibonacci.py::test_a_bool",
                        ),
                        "text": "FAILED tests/test_regen_eval_fibonacci.py::"
                        "test_a_bool_index_raises_type_error",
                    },
                    {
                        "role": "rebuild",
                        "file": "fibonacci-1.py",
                        "line": project.line_of("fibonacci-1.py", "if n < 0"),
                        "text": "if n < 0:",
                    },
                ],
            },
        ],
    }


def valid_second(project: Project, proposal_sha256: str, agrees: bool = True) -> dict:
    return {
        "run": RUN_NAME,
        "checked_by": "fixture-checker",
        "proposal_sha256": proposal_sha256,
        "agrees": agrees,
        "category": "generator error" if agrees else "missing knowledge",
        "comment": "Checked the quotes and the grouping.",
    }


def write_proposal(
    project: Project, data: dict | None = None, name: str = RUN_NAME
) -> Path:
    path = project.coding / "proposals" / f"{name}.toml"
    path.write_text(dump("proposal", data or valid_proposal(project)), encoding="utf-8")
    return path


def answers(project: Project, page_sha256: str, proposal: str = "", **row) -> dict:
    """An answers file for the fixture run; ``row`` overrides keys of the run table."""
    table = {
        "name": RUN_NAME,
        "run_sha256": read_run(project.run).run_sha256,
        "proposal_sha256": proposal,
        "started_at": T0,
        "own_saved_at": T1,
        "own_category": "ambiguous knowledge",
        "own_confidence": "high",
        "own_gap_report": "",
        "own_reason": "fixture reason",
        "final_saved_at": T2 if proposal else "",
        "final_category": "generator error" if proposal else "",
        "final_confidence": "medium" if proposal else "",
        "final_reason": "fixture change" if proposal else "",
        "revisions": 0,
        "note": "",
    }
    table.update(row)
    return {
        "page_sha256": page_sha256,
        "coder": "fixture-rater",
        "exported_at": T3,
        "run": [table],
    }
