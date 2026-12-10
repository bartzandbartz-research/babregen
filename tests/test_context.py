# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Tests of context.py: the regeneration bundle, byte for byte."""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys

import pytest
from conftest import UNIT_FILE, edit, golden, write

from babregen import build_context, load_spec, public_contract


def test_golden_bundle_is_byte_identical_to_the_pre_port_tool(repo, broken_repo):
    spec = load_spec(repo)
    bundle = build_context(spec, "core.calc")
    assert bundle == golden("clean-context.txt")
    assert (
        hashlib.sha256(bundle.encode()).hexdigest()
        == hashlib.sha256(golden("clean-context.txt").encode()).hexdigest()
    )
    assert build_context(load_spec(broken_repo), "core.calc") == golden(
        "broken-context.txt"
    )


def test_bundle_has_contract_but_no_implementation(repo):
    spec = load_spec(repo)
    bundle = build_context(spec, "core.calc")
    assert "def add(a: int, b: int) -> int:" in bundle
    assert "Add two numbers." in bundle
    assert "return a + b" not in bundle
    assert "_helper" not in public_contract(spec, "samplepkg.core.calc")
    assert "test_add" in bundle and "C-1" in bundle and "why-add" in bundle


def test_bundle_sections_follow_the_unit(repo):
    edit(repo, UNIT_FILE, 'decisions = ["why-add"]', "decisions = []")
    bundle = build_context(load_spec(repo), "samplepkg.core.calc")
    assert bundle.startswith("# Regeneration bundle: samplepkg.core.calc\n")
    assert "## Provenance" not in bundle
    assert "- `allowed`, what `core` may import: nothing inside the package" in bundle
    assert "- convention: be nice" in bundle and "- open choice: helper names" in bundle
    assert "\nPace: fast (evals).\n" in bundle and "Risk" not in bundle
    assert "- `src/samplepkg/app/main.py` (code): sums values with add" in bundle


def test_contract_stub_keeps_public_methods_attributes_and_docstrings(repo):
    write(
        repo,
        "src/samplepkg/core/calc.py",
        '''
        """Calculator."""


        class Counter:
            """Counts."""

            start = 0

            def __init__(self, n=0):
                self.n = n

            def bump(self):
                """Bump."""
                self.n += 1
                return self.n

            def _private(self):
                return 42


        def add(a, b):
            """Add."""
            return a + b


        def hidden():
            return "x"
        ''',
    )
    edit(repo, UNIT_FILE, 'public = ["add"]', 'public = ["add", "Counter"]')
    contract = public_contract(load_spec(repo), "core.calc")
    assert contract.startswith('"""Calculator."""\n\n\nclass Counter:')
    assert (
        "start = ..." in contract
        and "start = 0" not in contract
        and "def __init__(self, n=0):" in contract
    )
    assert "def bump(self):" in contract and '"""Bump."""' in contract
    assert "_private" not in contract and "hidden" not in contract
    assert "self.n += 1" not in contract and "return a + b" not in contract
    assert contract.endswith("...\n")


def test_unparsable_implementation_raises(repo):
    write(repo, "src/samplepkg/core/calc.py", "def broken(:\n")
    with pytest.raises(SyntaxError):
        public_contract(load_spec(repo), "core.calc")


def test_the_docstring_of_build_context_names_the_acceptance_rule():
    doc = build_context.__doc__
    assert "accept/1" in doc and "babregen.judge.accept" in doc
    assert "ordinary tests" not in doc


def test_the_sample_registers_the_regen_marker(repo):
    """`pytest -m regen` on the sample warns of no unknown marker."""
    run = subprocess.run(
        [sys.executable, "-m", "pytest", "-m", "regen", "-q", "-p", "no:cacheprovider"],
        cwd=repo,
        env={**os.environ, "PYTHONPATH": str(repo / "src")},
        capture_output=True,
        check=False,
        text=True,
    )
    assert run.returncode == 0, run.stdout
    assert "PytestUnknownMarkWarning" not in run.stdout
