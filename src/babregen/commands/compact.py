# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""``babregen compact``: compaction candidates."""

from __future__ import annotations

import argparse

from babregen.commands import add_command, position
from babregen.compact import compaction_report, compaction_summary
from babregen.spec import RegenSpec

__all__ = ["register"]


def _run(args: argparse.Namespace, spec: RegenSpec) -> int:
    findings = compaction_report(spec)
    for finding in findings:
        print(finding.format())
    print(compaction_summary(findings))
    return 0


@position(4)
def register(sub: argparse._SubParsersAction) -> None:
    """Add the ``compact`` command."""
    add_command(sub, "compact", _run, help="list compaction candidates")
