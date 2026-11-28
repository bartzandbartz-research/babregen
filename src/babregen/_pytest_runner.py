# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Run pytest in the target environment and record its scoring results."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import pytest

SUMMARY = "babregen: failing evaluations"
"""The line that opens the list of failing evaluations the runner prints at the end."""

_CRASH_LINES = 10
_CRASH_WIDTH = 240


def _place(path: object) -> str:
    """`path` relative to the worktree if it lies in it, else as it is.

    The line is cut after this, so its length must not depend on where the worktree is.
    """
    here = Path.cwd().resolve()
    try:
        return str(Path(str(path)).resolve().relative_to(here))
    except ValueError:
        return str(path)


def _crash(report: pytest.TestReport | pytest.CollectReport) -> list[str]:
    """Where and why `report` failed: at most 10 lines of at most 240 characters."""
    crash = getattr(report.longrepr, "reprcrash", None)
    if crash is not None:
        text = f"{_place(crash.path)}:{crash.lineno}: {crash.message}"
        lines = text.splitlines()
    else:
        full = report.longreprtext.splitlines()
        lines = [line for line in full if line.startswith("E ")] or full[-1:]
    return [line[:_CRASH_WIDTH] for line in lines[:_CRASH_LINES]]


class _Scores:
    def __init__(self) -> None:
        self.counts = {"passed": 0, "failed": 0, "error": 0}
        self.failing: list[tuple[str, str, list[str]]] = []

    def pytest_configure(self, config: pytest.Config) -> None:
        self.config = config

    def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
        status = self.config.hook.pytest_report_teststatus(
            report=report, config=self.config
        )
        if status is not None:
            category, _, _ = status
            self._count(category, report)

    def pytest_collectreport(self, report: pytest.CollectReport) -> None:
        if report.failed:
            self._count("error", report)

    def _count(
        self, category: str, report: pytest.TestReport | pytest.CollectReport
    ) -> None:
        if category in self.counts and getattr(report, "count_towards_summary", True):
            self.counts[category] += 1
            if category != "passed":
                word = "FAILED" if category == "failed" else "ERROR"
                self.failing.append((word, report.nodeid, _crash(report)))


def _main() -> int:
    report = Path(sys.argv.pop(1))
    # Match the import resolution of `python -m pytest` in the worktree.
    sys.path[0] = str(Path.cwd())
    import pytest

    scores = _Scores()
    status = pytest.main(plugins=[scores])
    report.write_text(" ".join(map(str, scores.counts.values())), encoding="ascii")
    if scores.failing:
        print(SUMMARY)
        for word, nodeid, crash in scores.failing:
            print(f"{word} {nodeid}")
            for line in crash:
                print(f"    {line}")
    return status


if __name__ == "__main__":
    raise SystemExit(_main())
