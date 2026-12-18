# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Run pytest in the target environment and record every outcome for the judge.

The runner counts nothing and decides nothing. It writes one line for each outcome, and
a last line with the exit status of pytest, to a descriptor that the judge opened and
passed on; the judge, a process that never loads the candidate, forms the counts from
these lines and checks them against the exit status of this process. The candidate runs
in this process, so it can reach whatever the runner holds: the runner therefore holds
no counts and no path, only the descriptor.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable

    import pytest

SUMMARY = "babregen: failing evaluations"
"""The line that opens the list of failing evaluations at the end of a scoring output."""

SKIPPED = "babregen: skipped evaluations"
"""The line that opens the list of the tests that did not run to a verdict."""

OUTCOMES = ("passed", "failed", "error", "skipped")
"""The outcomes a line of the record can carry, besides the last line ``end``."""

_UNJUDGED = ("skipped", "xfailed", "xpassed")
"""The categories of pytest that are counted as skipped: no pass and no failure."""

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


def _why(category: str, report: pytest.TestReport | pytest.CollectReport) -> str:
    """The category and the reason of a test that did not run to a verdict, in one line."""
    reason = getattr(report, "wasxfail", "")
    if not reason and isinstance(report.longrepr, tuple):
        reason = str(report.longrepr[2]).removeprefix("Skipped: ")
    line = " ".join(f"{category}: {reason}".split()) if reason else category
    return line[:_CRASH_WIDTH]


def _recorder(descriptor: int) -> Callable[..., None]:
    """A function that appends one line to the record behind `descriptor`.

    Everything it needs is bound here, before pytest or the candidate is imported, and
    the descriptor is a copy that no child process inherits; the number that came on
    the command line is closed.
    """
    own = os.dup(descriptor)
    os.close(descriptor)
    write, dumps = os.write, json.dumps

    def record(**entry: object) -> None:
        write(own, (dumps(entry) + "\n").encode("ascii"))

    return record


class _Scores:
    def __init__(self, record: Callable[..., None]) -> None:
        self.record = record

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
        elif report.skipped:  # a module that skips itself: none of its tests ran
            self._count("skipped", report)

    def pytest_deselected(self, items: list[pytest.Item]) -> None:
        for item in items:
            self.record(kind="skipped", id=item.nodeid, detail=["deselected"])

    def _count(
        self, category: str, report: pytest.TestReport | pytest.CollectReport
    ) -> None:
        if not getattr(report, "count_towards_summary", True):
            return
        # The seconds are what pytest measured for the phase that gave the outcome. They
        # are a report of this process, like the outcome: the judge counts neither.
        seconds = round(float(getattr(report, "duration", 0.0) or 0.0), 3)
        if category in _UNJUDGED:
            detail = [_why(category, report)]
            self.record(
                kind="skipped", id=report.nodeid, detail=detail, seconds=seconds
            )
        elif category == "passed":
            self.record(kind="passed", id=report.nodeid, detail=[], seconds=seconds)
        elif category in OUTCOMES:
            self.record(
                kind=category, id=report.nodeid, detail=_crash(report), seconds=seconds
            )


def _main() -> int:
    record = _recorder(int(sys.argv.pop(1)))
    # Match the import resolution of `python -m pytest` in the worktree.
    sys.path[0] = str(Path.cwd())
    import pytest

    status = int(pytest.main(plugins=[_Scores(record)]))
    record(kind="end", status=status)
    return status


if __name__ == "__main__":
    raise SystemExit(_main())
