# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of the unit babregen.ui.status (regen/units/ui.status.toml).

The overview rows of the pilots: one row per module, and whether a unit record exists.
"""

from __future__ import annotations

import pytest

from babregen import load_spec
from babregen.ui import status

pytestmark = pytest.mark.regen


def test_the_status_rows_say_whether_a_record_exists(repo):
    spec = load_spec(repo)
    core, app, gone = status.pilot_status(
        spec, ("samplepkg.core", "samplepkg.app", "samplepkg.gone")
    )
    assert [(r.module, r.record) for r in core.rows] == [
        ("samplepkg.core.calc", "regen/units/core.calc.toml")
    ]
    assert core.rows[0].has_record
    assert [r.has_record for r in app.rows] == [False]
    assert gone.problem and not gone.rows
