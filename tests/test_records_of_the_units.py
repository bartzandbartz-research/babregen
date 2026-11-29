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

import ast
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


STUDY_UNITS = [
    "babregen._tools",
    "babregen.jsonout",
    "babregen.reports",
    "babregen.measures",
    "babregen.context",
]


@pytest.mark.parametrize("unit", STUDY_UNITS)
def test_the_unit_tests_import_no_private_name_of_their_unit(unit: str):
    """A rebuild is free in private names, so a unit test that imports one collects nothing."""
    spec = load_spec(ROOT)
    for rel in spec.units[unit].unit_tests:
        tree = ast.parse((ROOT / rel).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module == unit:
                private = [a.name for a in node.names if a.name.startswith("_")]
                assert not private, (rel, private)
