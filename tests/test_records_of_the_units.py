# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The bundles of babregen's own units show the types the modules read.

A generator that gets the bundle alone guesses every attribute of an object it receives
unless the contract of its type is in the bundle (`depends_on`). The table below is the
result of reading the modules: for each unit, the types whose attributes the module reads
through an argument, and the module that defines them. A type missing from `depends_on`
shows as a missing heading in the bundle.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from babregen import build_context, load_spec

ROOT = Path(__file__).resolve().parents[1]

READS = {
    "babregen.reports": {
        "babregen.checks": ["Finding"],
        "babregen.spec": ["Consumer", "IntentItem", "RegenSpec", "Unit"],
    },
    "babregen.measures": {
        "babregen.spec": ["Decision", "IntentItem", "RegenSpec", "Unit"],
    },
    "babregen.jsonout": {
        "babregen.checks": ["Finding"],
        "babregen.spec": ["RegenSpec", "SpecError"],
    },
}


@pytest.mark.parametrize("unit", sorted(READS))
def test_the_bundle_shows_the_type_of_every_object_the_module_reads(unit: str):
    """The stub of each type that the module reads is in the bundle, under its module."""
    bundle = build_context(load_spec(ROOT), unit)
    for module, names in READS[unit].items():
        for name in names:
            assert f"### {name} (from {module})\n" in bundle, (unit, module, name)
            assert f"\nclass {name}" in bundle, (unit, module, name)
