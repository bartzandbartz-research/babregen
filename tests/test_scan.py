# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Tests of scan.py: import resolution and consumer discovery."""

from __future__ import annotations

import ast

from conftest import UNIT_NAME, write

from babregen import find_importers, load_spec
from babregen.scan import (
    evaluation_lines,
    imports_of,
    module_name,
    parse_file,
    spec_importers,
    top_level_names,
)


def test_relative_imports_resolve_against_the_module(tmp_path):
    tree = ast.parse(
        "from . import a\nfrom .b import c\nfrom ..d import e\nimport f.g\n"
    )
    assert imports_of(tree, "pkg.sub.mod", False) == [
        ("pkg.sub", ("a",)),
        ("pkg.sub.b", ("c",)),
        ("pkg.d", ("e",)),
        ("f.g", ()),
    ]
    # In an __init__.py the module is itself the package.
    assert imports_of(ast.parse("from .b import c\n"), "pkg.sub", True) == [
        ("pkg.sub.b", ("c",))
    ]


def test_module_name_and_unparsable_files(tmp_path):
    src = tmp_path / "src"
    (src / "pkg").mkdir(parents=True)
    assert module_name(src / "pkg" / "__init__.py", src) == "pkg"
    assert module_name(src / "pkg" / "mod.py", src) == "pkg.mod"
    bad = src / "pkg" / "bad.py"
    bad.write_text("def broken(:\n", encoding="utf-8")
    assert parse_file(bad) is None
    bad.write_bytes(b"\xff\xfe\x00")
    assert parse_file(bad) is None


def test_top_level_names_and_test_collection():
    tree = ast.parse(
        "import os\nA = 1\nB: int = 2\n(C, D) = 1, 2\n\nclass K:\n    x = 1\n\n"
        "def f(): ...\nasync def g(): ...\n"
    )
    assert top_level_names(tree) == {"A", "B", "K", "f", "g"}
    tests = ast.parse(
        "def test_a(): ...\ndef helper(): ...\nclass TestX:\n"
        "    def test_b(self): ...\n    def other(self): ...\n"
        "class Plain:\n    def test_c(self): ...\n"
    )
    assert set(evaluation_lines(tests)) == {"test_a", "TestX::test_b"}


def test_reexport_and_documents_count_as_consumers(repo):
    write(repo, "src/samplepkg/core/__init__.py", "from .calc import add\n")
    write(repo, "tests/test_other.py", "from samplepkg.core import add\n")
    write(repo, "docs/intro.qmd", "```{python}\nfrom samplepkg.core import add\n```\n")
    hits = find_importers(repo, UNIT_NAME, ["add"], doc_globs=["docs/*.qmd"])
    assert {
        "src/samplepkg/app/main.py",
        "src/samplepkg/core/__init__.py",
        "tests/test_other.py",
        "docs/intro.qmd",
        "docs/guide.qmd",
    } <= set(hits)
    assert hits.index("tests/test_other.py") < hits.index("docs/intro.qmd")


def test_unit_file_itself_and_generated_directories_are_skipped(repo):
    write(repo, "docs/reference/api.qmd", "samplepkg.core.calc\n")
    write(repo, "_site/page.qmd", "samplepkg.core.calc\n")
    write(repo, "_freeze/page.qmd", "samplepkg.core.calc\n")
    hits = find_importers(repo, UNIT_NAME, [], doc_globs=["**/*.qmd"])
    assert "src/samplepkg/core/calc.py" not in hits
    assert not [h for h in hits if h.startswith(("docs/reference", "_site", "_freeze"))]


def test_scan_dirs_and_leaf_import_from_parent(repo):
    write(repo, "tools/t.py", "from samplepkg.core import calc\n")
    assert "tools/t.py" not in find_importers(repo, UNIT_NAME)
    assert "tools/t.py" in find_importers(repo, UNIT_NAME, scan_dirs=["tools"])


def test_unparsable_python_files_are_ignored(repo):
    write(repo, "scripts/broken.py", "def broken(:\n")
    assert "scripts/broken.py" not in find_importers(repo, UNIT_NAME)


def test_spec_importers_use_the_architecture_settings(repo):
    spec = load_spec(repo)
    hits = spec_importers(spec, spec.units[UNIT_NAME])
    assert hits == [
        "src/samplepkg/app/main.py",
        "tests/test_regen_eval_calc.py",
        "docs/guide.qmd",
    ]
