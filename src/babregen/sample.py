# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""A minimal, consistent sample repository.

`make_sample_repo` is the single source of the fixtures of the test suite, of the
docstring examples and of the tutorials: one package (``samplepkg``) with two
subpackages, one regenerable unit, one decision, one marked evaluation file and one
documentation page. ``babregen check`` on it reports no finding.
"""

from __future__ import annotations

import textwrap
from pathlib import Path

__all__ = ["make_sample_repo"]

_FILES: dict[str, str] = {
    "regen/architecture.toml": """
        package = "samplepkg"
        source_dir = "src"
        decisions = []
        known_cycles = []
        doc_globs = ["docs/*.qmd"]
        conventions = ["be nice"]
        open_choices = ["helper names"]

        [allowed]
        "__init__" = []
        core = []
        app = ["core"]

        [pace]
        fast = "evals"
        slow = "review"
    """,
    "regen/units/core.calc.toml": """
        summary = "Adds numbers."
        pace = "fast"
        public = ["add"]
        depends_on = []
        evaluations = ["tests/test_regen_eval_calc.py"]

        [[intent]]
        id = "C-1"
        scope = "add"
        invariant = "add(a, b) == a + b"
        reason = "arithmetic"
        evaluations = ["test_add"]
        decisions = ["why-add"]

        [[consumers]]
        ref = "src/samplepkg/app/main.py"
        kind = "code"
        note = "sums values with add"

        [[consumers]]
        ref = "docs/guide.qmd"
        kind = "doc"
        note = "teaches add"
    """,
    "regen/decisions/why-add.toml": """
        title = "Addition is needed"
        date = 2026-01-01
        status = "active"
        driver = "a user asked"
        decision = "provide add"
        approved_by = "tester"
        evidence = ["file:src/samplepkg/core/calc.py"]
        assumes = ["integers only"]
        review_after = 2099-01-01
    """,
    "src/samplepkg/__init__.py": '"""Sample package."""\n',
    "src/samplepkg/core/__init__.py": "",
    "src/samplepkg/core/calc.py": '''
        """Calculator."""


        def add(a: int, b: int) -> int:
            """Add two numbers."""
            return a + b


        def _helper():
            return 1
    ''',
    "src/samplepkg/app/__init__.py": "",
    "src/samplepkg/app/main.py": """
        from samplepkg.core.calc import add


        def total(values):
            result = 0
            for value in values:
                result = add(result, value)
            return result
    """,
    "tests/test_regen_eval_calc.py": """
        import pytest

        from samplepkg.core.calc import add

        pytestmark = pytest.mark.regen


        def test_add():
            assert add(2, 3) == 5
    """,
    "pytest.ini": """
        [pytest]
        markers =
            regen: durable evaluations of a regenerable unit
    """,
    "docs/guide.qmd": """
        # Guide

        Use `samplepkg.core.calc` to add numbers.
    """,
}


def make_sample_repo(root: Path | str) -> Path:
    """Write a minimal, consistent repository below `root`.

    The repository holds the package ``samplepkg`` (subpackages ``core`` and ``app``),
    the unit ``samplepkg.core.calc`` with one intent item, one decision, the marked
    evaluation file ``tests/test_regen_eval_calc.py``, ``pytest.ini`` with the marker
    ``regen`` and the page ``docs/guide.qmd``. Every dependent of the unit is declared, so
    ``babregen check`` is clean. Existing files with the same names are overwritten.

    Args:
        root: Target directory. Created, with its parents, if it does not exist.

    Returns:
        Path: The resolved repository root, ready for `babregen.load_spec`.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import load_spec, make_sample_repo, run_checks

        with TemporaryDirectory() as tmp:
            root = make_sample_repo(Path(tmp) / "demo")
            print(sorted(p.name for p in (root / "regen").iterdir()))
            print(run_checks(load_spec(root)))
        ```
    """
    root = Path(root)
    for rel, text in _FILES.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(textwrap.dedent(text).lstrip(), encoding="utf-8")
    return root.resolve()
