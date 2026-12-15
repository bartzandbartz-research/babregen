# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""A cross-check of the schema files with taplo, where taplo is installed.

It is a unit test and no durable evaluation of the unit babregen.schema: an evaluation
runs to a verdict in every scoring, and the rule accept/2 rejects a rebuild for one that
is skipped. This test is skipped on a machine without taplo, which is no statement about
the unit.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent


@pytest.mark.skipif(shutil.which("taplo") is None, reason="taplo is not installed")
def test_taplo_lint_accepts_the_records_when_taplo_is_installed():
    done = subprocess.run(
        ["taplo", "lint", "regen/architecture.toml", "regen/units/*.toml"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
