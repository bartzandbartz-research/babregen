# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of the unit babregen.scan (regen/units/scan.toml).

They bind to the unit's contract only and build every repository with
`babregen.make_sample_repo`: every import form names a consumer, a similar name does
not, re-exports and documents count, the inspected code is never run, the order of the
hits is fixed, and the helpers that checks, context, reports and scaffold read keep
their results, the marker test follows pytest, and used_names finds every name of a unit
that a consumer uses.
"""

from __future__ import annotations

import ast
import dataclasses
import textwrap
from pathlib import Path

import pytest

from babregen import load_spec, make_sample_repo
from babregen.scan import (
    defined_evaluations,
    evaluation_lines,
    find_importers,
    imports_of,
    imports_with_lines,
    is_literal,
    is_regen_marked,
    module_name,
    parse_file,
    public_names,
    spec_importers,
    top_level_names,
    used_names,
)

pytestmark = pytest.mark.regen

UNIT = "samplepkg.core.calc"
SAMPLE_HITS = ["src/samplepkg/app/main.py", "tests/test_regen_eval_calc.py"]


@pytest.fixture
def root(tmp_path: Path) -> Path:
    return make_sample_repo(tmp_path / "repo")


def put(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


IMPORT_FORMS = {
    "scripts/plain.py": "import samplepkg.core.calc\n",
    "scripts/aliased.py": "import os, samplepkg.core.calc as c\n",
    "scripts/submodule.py": "import samplepkg.core.calc.sub\n",
    "scripts/from_module.py": "from samplepkg.core.calc import add\n",
    "scripts/from_module_alias.py": "from samplepkg.core.calc import add as plus\n",
    "scripts/leaf.py": "from samplepkg.core import calc\n",
    "scripts/leaf_alias.py": "from samplepkg.core import calc as c\n",
    "scripts/leaf_among.py": "from samplepkg.core import (\n    other,\n    calc,\n)\n",
    "scripts/in_function.py": "def f():\n    import samplepkg.core.calc\n",
    "scripts/in_class.py": "class K:\n    from samplepkg.core.calc import add\n",
    "scripts/in_try.py": (
        "try:\n    from samplepkg.core import calc\nexcept ImportError:\n"
        "    calc = None\n"
    ),
    "scripts/type_checking.py": (
        "from typing import TYPE_CHECKING\n\nif TYPE_CHECKING:\n"
        "    from samplepkg.core.calc import add\n"
    ),
    "src/samplepkg/core/__init__.py": "from . import calc\n",
    "src/samplepkg/core/sibling.py": "from .calc import add\n",
    "src/samplepkg/app/upper.py": "from ..core import calc\n",
    "src/samplepkg/app/upper_module.py": "def f():\n    from ..core.calc import add\n",
    "tests/test_lazy.py": "def test_x():\n    from samplepkg.core.calc import add\n",
}

NOT_CONSUMERS = {
    "scripts/prefix.py": "import samplepkg.core.calculator\n",
    "scripts/prefix_from.py": "from samplepkg.core.calc_extra import add\n",
    "scripts/other_leaf.py": "from samplepkg.core import calculator\n",
    "scripts/same_leaf_elsewhere.py": "from samplepkg.app import calc\n",
    "scripts/relative_elsewhere.py": "from .calc import add\n",
    "src/samplepkg/app/calc_user.py": "from .calc import add\n",
}


def test_every_import_form_makes_a_consumer(root: Path):
    """SCN-1: absolute, aliased, leaf, relative, nested and guarded imports."""
    for rel, text in IMPORT_FORMS.items():
        put(root, rel, text)
    hits = find_importers(root, UNIT)
    assert set(hits) == set(IMPORT_FORMS) | set(SAMPLE_HITS)


def test_a_similar_name_is_not_a_consumer(root: Path):
    """SCN-2: a prefix, another leaf or the same leaf in another package is no hit."""
    for rel, text in NOT_CONSUMERS.items():
        put(root, rel, text)
    put(root, "docs/other.qmd", "See samplepkg.core.calculator.\n")
    assert find_importers(root, UNIT, ["add"], doc_globs=["docs/*.qmd"]) == [
        *SAMPLE_HITS,
        "docs/guide.qmd",
    ]


def test_a_reexported_public_name_makes_a_consumer(root: Path):
    """SCN-3: a package that re-exports a public name passes the dependency on."""
    put(root, "src/samplepkg/core/__init__.py", "from .calc import add\n")
    put(root, "src/samplepkg/__init__.py", "from samplepkg.core.calc import add\n")
    put(root, "tests/test_other.py", "from samplepkg.core import add\n")
    put(root, "scripts/top.py", "from samplepkg import add as plus\n")
    put(root, "scripts/unrelated.py", "from samplepkg.core import something_else\n")
    put(root, "docs/intro.qmd", "```{python}\nfrom samplepkg.core import add\n```\n")
    hits = find_importers(root, UNIT, ["add"], doc_globs=["docs/*.qmd"])
    for rel in (
        "src/samplepkg/__init__.py",
        "src/samplepkg/core/__init__.py",
        "tests/test_other.py",
        "scripts/top.py",
        "docs/intro.qmd",
    ):
        assert rel in hits, rel
    assert "scripts/unrelated.py" not in hits
    # A package that re-exports a same-named function of another module, or only a
    # private name of the unit, passes nothing on.
    put(root, "src/samplepkg/app/__init__.py", "from samplepkg.app.tools import add\n")
    put(root, "scripts/via_app.py", "from samplepkg.app import add\n")
    put(
        root,
        "src/samplepkg/other/__init__.py",
        "from samplepkg.core.calc import _helper\n",
    )
    put(root, "docs/other.qmd", "from samplepkg.other import anything\n")
    hits = find_importers(root, UNIT, ["add"], doc_globs=["docs/*.qmd"])
    assert "scripts/via_app.py" not in hits and "docs/other.qmd" not in hits
    # Without public names there is nothing to follow through the package.
    bare = find_importers(root, UNIT, [], doc_globs=["docs/*.qmd"])
    assert "tests/test_other.py" not in bare and "scripts/top.py" not in bare
    assert "docs/intro.qmd" not in bare


def test_a_reexport_through_several_packages_makes_a_consumer(root: Path):
    """SCN-3: re-exports are followed to a fixpoint, absolute or relative, in a
    document too; a cycle ends and passes nothing on unless it reaches the unit."""
    put(root, "src/samplepkg/core/__init__.py", "from .calc import add\n")
    # two levels (absolute), three levels (absolute), two levels (relative)
    put(root, "src/samplepkg/__init__.py", "from samplepkg.core import add\n")
    put(root, "src/samplepkg/top/__init__.py", "from samplepkg import add\n")
    put(root, "src/samplepkg/app/__init__.py", "from ..core import add\n")
    put(root, "scripts/two_levels.py", "from samplepkg import add\n")
    put(root, "scripts/three_levels.py", "from samplepkg.top import add as plus\n")
    put(root, "scripts/relative.py", "from samplepkg.app import add\n")
    put(root, "docs/deep.qmd", "```{python}\nfrom samplepkg.top import add\n```\n")
    # a cycle of re-exports that reaches the unit through one of its members ...
    put(root, "src/samplepkg/ring_a/__init__.py", "from samplepkg.ring_b import add\n")
    put(
        root,
        "src/samplepkg/ring_b/__init__.py",
        "from samplepkg.ring_a import add\nfrom samplepkg.core import add\n",
    )
    put(root, "scripts/ring.py", "from samplepkg.ring_a import add\n")
    # ... and one that never does, and a name that is not the public one
    put(root, "src/samplepkg/dead_a/__init__.py", "from samplepkg.dead_b import add\n")
    put(root, "src/samplepkg/dead_b/__init__.py", "from samplepkg.dead_a import add\n")
    put(root, "scripts/dead.py", "from samplepkg.dead_a import add\n")
    put(root, "scripts/other_name.py", "from samplepkg.top import other\n")
    hits = find_importers(root, UNIT, ["add"], doc_globs=["docs/*.qmd"])
    for rel in (
        "scripts/two_levels.py",
        "scripts/three_levels.py",
        "scripts/relative.py",
        "docs/deep.qmd",
        "src/samplepkg/top/__init__.py",
        "src/samplepkg/ring_a/__init__.py",
        "scripts/ring.py",
    ):
        assert rel in hits, rel
    for rel in (
        "scripts/dead.py",
        "scripts/other_name.py",
        "src/samplepkg/dead_a/__init__.py",
    ):
        assert rel not in hits, rel
    # Without public names nothing is followed, at any depth.
    bare = find_importers(root, UNIT, [], doc_globs=["docs/*.qmd"])
    assert "scripts/two_levels.py" not in bare and "docs/deep.qmd" not in bare


def test_only_the_scan_directories_are_searched(root: Path):
    """SCN-4: scan_dirs, never caches, virtualenvs or the unit's own file."""
    put(root, "tools/t.py", "from samplepkg.core import calc\n")
    put(root, "scripts/__pycache__/cached.py", "import samplepkg.core.calc\n")
    put(root, "scripts/.venv/lib/site.py", "import samplepkg.core.calc\n")
    put(
        root,
        "src/samplepkg/core/calc.py",
        "def add(a, b):\n    from samplepkg.core import calc\n    return a + b\n",
    )
    assert find_importers(root, UNIT) == SAMPLE_HITS
    assert find_importers(root, UNIT, scan_dirs=["tools", "missing"]) == ["tools/t.py"]
    assert find_importers(root, UNIT, scan_dirs=["scripts"]) == []


def test_the_inspected_code_is_never_run(root: Path):
    """SCN-5: files are read, never imported; a broken file does not stop the scan."""
    trap = (
        "from pathlib import Path\n"
        "Path(__file__).with_suffix('.ran').write_text('ran')\n"
        "raise RuntimeError('the scan must not import this')\n"
    )
    put(root, "src/samplepkg/core/calc.py", trap + "def add(a, b): ...\n")
    put(root, "scripts/trap.py", trap + "import samplepkg.core.calc\n")
    put(root, "scripts/broken.py", "def broken(:\n")
    put(root, "src/samplepkg/broken/__init__.py", "def broken(:\n")
    (root / "scripts/latin1.py").write_bytes(b"# \xe9\n")
    (root / "docs/latin1.qmd").write_bytes(b"\xe9 samplepkg.core.calc\n")
    hits = find_importers(root, UNIT, ["add"], doc_globs=["docs/*.qmd"])
    assert "scripts/trap.py" in hits and "docs/latin1.qmd" in hits
    assert not list(root.rglob("*.ran"))


def test_documents_count_by_their_text(root: Path):
    """SCN-6: the dotted name or a leaf import in the text; generated trees never."""
    put(root, "docs/a.qmd", "Run `python -m samplepkg.core.calc` here.\n")
    put(root, "docs/b.qmd", "from samplepkg.core import other, calc\n")
    put(root, "docs/c.md", "samplepkg.core.calc\n")
    put(root, "docs/reference/api.qmd", "samplepkg.core.calc\n")
    put(root, "_site/page.qmd", "samplepkg.core.calc\n")
    put(root, "_freeze/page.qmd", "samplepkg.core.calc\n")
    hits = find_importers(root, UNIT, doc_globs=["**/*.qmd", "docs/*.qmd"])
    docs = hits[len(SAMPLE_HITS) :]
    assert docs == ["docs/a.qmd", "docs/b.qmd", "docs/guide.qmd"]
    assert find_importers(root, UNIT) == SAMPLE_HITS  # no glob, no document


def test_hits_are_python_files_then_documents_in_path_order(root: Path):
    """SCN-7: the order is fixed, whatever the order the files were written in."""
    for rel in (
        "tests/z_last.py",
        "scripts/a-b/x.py",
        "scripts/a/x.py",
        "scripts/a/b.py",
        "src/samplepkg/app/a.py",
    ):
        put(root, rel, "from samplepkg.core import calc\n")
    put(root, "docs/0.qmd", "samplepkg.core.calc\n")
    first = find_importers(root, UNIT, doc_globs=["docs/*.qmd"])
    assert first == [
        "scripts/a/b.py",
        "scripts/a/x.py",
        "scripts/a-b/x.py",
        "src/samplepkg/app/a.py",
        "src/samplepkg/app/main.py",
        "tests/test_regen_eval_calc.py",
        "tests/z_last.py",
        "docs/0.qmd",
        "docs/guide.qmd",
    ]
    assert find_importers(root, UNIT, doc_globs=["docs/*.qmd"]) == first


def test_spec_importers_use_the_settings_of_the_architecture(root: Path):
    """SCN-7, SCN-8: the scan of `babregen check` and of the deletion test."""
    spec = load_spec(root)
    assert spec_importers(spec, spec.units[UNIT]) == [*SAMPLE_HITS, "docs/guide.qmd"]


def test_import_statements_resolve_to_absolute_names_with_lines():
    """SCN-8: every import statement, relative ones resolved, in ast.walk order."""
    tree = ast.parse(
        "def f():\n    import a.nested\n"
        "from . import a\nfrom .b import c, d as e\nfrom ..d import e\nimport f.g, h\n"
    )
    assert imports_with_lines(tree, "pkg.sub.mod", False) == [
        ("pkg.sub", ("a",), 3),
        ("pkg.sub.b", ("c", "d"), 4),
        ("pkg.d", ("e",), 5),
        ("f.g", (), 6),
        ("h", (), 6),
        ("a.nested", (), 2),
    ]
    assert imports_of(tree, "pkg.sub.mod", False) == [
        (t, n) for t, n, _ in imports_with_lines(tree, "pkg.sub.mod", False)
    ]
    package = ast.parse("from .b import c\nfrom . import x\n")
    assert imports_of(package, "pkg.sub", True) == [
        ("pkg.sub.b", ("c",)),
        ("pkg.sub", ("x",)),
    ]


def test_module_names_and_unreadable_files(tmp_path: Path):
    """SCN-8: dotted names below the source directory; None for a broken file."""
    src = tmp_path / "src"
    (src / "pkg" / "sub").mkdir(parents=True)
    assert module_name(src / "pkg" / "__init__.py", src) == "pkg"
    assert module_name(src / "pkg" / "sub" / "__init__.py", src) == "pkg.sub"
    assert module_name(src / "pkg" / "sub" / "mod.py", src) == "pkg.sub.mod"
    good = src / "pkg" / "good.py"
    good.write_text("X = 1\n", encoding="utf-8")
    assert isinstance(parse_file(good), ast.Module)
    bad = src / "pkg" / "bad.py"
    bad.write_text("def broken(:\n", encoding="utf-8")
    assert parse_file(bad) is None
    bad.write_bytes(b"\xff\xfe\x00")
    assert parse_file(bad) is None


def test_top_level_names_and_test_functions():
    """SCN-8: what a module defines, and which tests an evaluation file holds."""
    tree = ast.parse(
        "import os\nfrom x import y\nA = 1\nB: int = 2\n(C, D) = 1, 2\nE = F = 3\n"
        "\nclass K:\n    x = 1\n\ndef f(): ...\nasync def g(): ...\n"
        "if True:\n    H = 1\n"
    )
    assert top_level_names(tree) == {"A", "B", "E", "F", "K", "f", "g"}
    assert top_level_names(ast.parse("type T = int\n")) == {"T"}
    tests = ast.parse(
        "def test_a(): ...\nasync def test_b(): ...\ndef helper(): ...\n"
        "class TestX:\n    def test_c(self): ...\n    def other(self): ...\n"
        "class Plain:\n    def test_d(self): ...\n"
        "def outer():\n    def test_inner(): ...\n"
    )
    assert evaluation_lines(tests) == {"test_a": 1, "test_b": 2, "TestX::test_c": 5}


def names_of(source: str) -> list[str]:
    return public_names(ast.parse(source))


def test_public_names_are_the_literal_all_or_the_public_definitions():
    """SCN-8: the last literal `__all__` of strings, else public defs, classes and
    UPPER_CASE constants, in module order, once each; the one rule of new-unit and context.
    """
    assert names_of('__all__ = ["b", "a"]\ndef c(): ...\n') == ["b", "a"]
    assert names_of('__all__ = ("a",)\n__all__ = ["z"]\n') == ["z"]
    assert names_of('__all__: list[str] = ["a"]\ndef c(): ...\n') == ["a"]
    assert names_of("__all__ = []\ndef c(): ...\n") == []
    # not a literal list or tuple of strings: no `__all__`, the definitions count
    for listed in ("sorted(['a'])", "['a', 1]", "{'a'}", "['a'] + ['b']"):
        assert names_of(f"__all__ = {listed}\ndef c(): ...\n") == ["c"], listed
    assert names_of(
        "A = 1\nlower = 2\nB: int = 3\n_C = 4\nD = E = 5\n(F, G) = 1, 2\n"
        "def f(): ...\nasync def g(): ...\nclass K: ...\ndef _p(): ...\ndef f(): ...\n"
        "if True:\n    H = 1\n"
    ) == ["A", "B", "D", "E", "f", "g", "K"]


def test_is_literal_is_what_literal_eval_accepts():
    """SCN-8: a literal, also a negative number, a tuple and a dict; not a call or a name."""
    for source in ("1", "-1.5", "'a' 'b'", "(1, [2], {3: ()})", "None", "{}", "b'x'"):
        assert is_literal(ast.parse(source, mode="eval").body), source
    for source in ("1 + 2", "f()", "x", "[i for i in y]", "f'{x}'", "10 ** 100"):
        assert not is_literal(ast.parse(source, mode="eval").body), source


def unit_of(root: Path, *evaluations: str):
    spec = load_spec(root)
    unit = spec.units[UNIT]
    return dataclasses.replace(unit, evaluations=tuple(evaluations))


def test_defined_evaluations_maps_each_name_to_its_file_and_line(root: Path):
    """SCN-10: top-level tests and the tests of Test classes, with file and line."""
    put(
        root,
        "tests/test_regen_eval_more.py",
        "def helper(): ...\n\n\ndef test_a(): ...\n\n\nclass TestK:\n"
        "    def test_k(self): ...\n\n    def other(self): ...\n\n\n"
        "class Plain:\n    def test_p(self): ...\n",
    )
    unit = unit_of(
        root, "tests/test_regen_eval_calc.py", "tests/test_regen_eval_more.py"
    )
    assert defined_evaluations(root, unit) == {
        "test_add": ("tests/test_regen_eval_calc.py", 8),
        "test_a": ("tests/test_regen_eval_more.py", 4),
        "TestK::test_k": ("tests/test_regen_eval_more.py", 8),
    }
    assert defined_evaluations(str(root), unit) == defined_evaluations(root, unit)


def test_defined_evaluations_skips_files_that_are_missing_or_do_not_parse(root: Path):
    """SCN-10: a file that does not exist, parse or decode defines nothing."""
    put(root, "tests/test_regen_eval_broken.py", "def test_x(:\n")
    (root / "tests/test_regen_eval_binary.py").write_bytes(b"\xff\xfe\x00")
    unit = unit_of(
        root,
        "tests/test_regen_eval_gone.py",
        "tests/test_regen_eval_broken.py",
        "tests/test_regen_eval_binary.py",
        "tests/test_regen_eval_calc.py",
    )
    assert defined_evaluations(root, unit) == {
        "test_add": ("tests/test_regen_eval_calc.py", 8)
    }
    assert defined_evaluations(root, unit_of(root)) == {}


def test_the_first_evaluation_file_defines_a_name_that_two_files_define(root: Path):
    """SCN-10: the order of `evaluations` decides which file a name belongs to."""
    put(root, "tests/test_regen_eval_twin.py", "\n\ndef test_add(): ...\n")
    calc, twin = "tests/test_regen_eval_calc.py", "tests/test_regen_eval_twin.py"
    assert defined_evaluations(root, unit_of(root, calc, twin))["test_add"] == (calc, 8)
    assert defined_evaluations(root, unit_of(root, twin, calc))["test_add"] == (twin, 3)


def test_a_fresh_sample_repository_has_exactly_its_two_python_consumers(tmp_path: Path):
    """SCN-1: the root may be a string and the public names any iterable."""
    root = make_sample_repo(tmp_path / "fresh")
    assert find_importers(str(root), UNIT, ("add",)) == SAMPLE_HITS


def marked(source: str) -> bool:
    return is_regen_marked(ast.parse(textwrap.dedent(source)))


def test_the_marker_is_found_the_way_pytest_sees_it():
    """SCN-8: a module-level pytestmark (single, list or tuple), or a decorator on every test."""
    assert marked("import pytest\npytestmark = pytest.mark.regen\ndef test_a(): ...\n")
    assert marked("import pytest\npytestmark: object = pytest.mark.regen()\n")
    assert marked("import pytest\npytestmark = [pytest.mark.slow, pytest.mark.regen]\n")
    assert marked("import pytest\npytestmark = (pytest.mark.slow, pytest.mark.regen)\n")
    assert marked(
        "import pytest\n@pytest.mark.regen\ndef test_a(): ...\n"
        "@pytest.mark.regen()\ndef test_b(): ...\n"
    )
    assert marked(
        "import pytest\n@pytest.mark.regen\nclass TestK:\n"
        "    def test_a(self): ...\n    def test_b(self): ...\n"
    )
    # Not every test carries it, or there is no test and no pytestmark.
    assert not marked(
        "import pytest\n@pytest.mark.regen\ndef test_a(): ...\ndef test_b(): ...\n"
    )
    assert not marked("import pytest\ndef test_a(): ...\n")
    assert not marked("import pytest\nX = 1\n")
    assert not marked("")


def test_a_mention_of_the_marker_is_not_a_marker():
    """SCN-8: a comment, a docstring, a string and another marker do not mark a file."""
    for body in (
        "# pytest.mark.regen\n",
        '"""pytest.mark.regen"""\n',
        'NOTE = "pytest.mark.regen"\n',
        "pytestmark = pytest.mark.slow  # pytest.mark.regen\n",
        "pytestmark = pytest.mark.slow\n",
        "mark = pytest.mark.regen\n",
    ):
        assert not marked("import pytest\n" + body + "def test_a(): ...\n"), body


def test_the_limits_of_the_marker_match_are_pinned():
    """SCN-8: the match is syntactic on the name `pytest`; an `if` is not followed."""
    assert not marked(
        "import pytest as pt\npytestmark = pt.mark.regen\ndef test_a(): ...\n"
    )
    assert not marked(
        "from pytest import mark\npytestmark = mark.regen\ndef test_a(): ...\n"
    )
    assert not marked(
        "import pytest\nif True:\n    pytestmark = pytest.mark.regen\n"
        "def test_a(): ...\n"
    )


def uses(
    source: str,
    module: str = "pkg.other",
    is_package: bool = False,
    unit: str = "pkg.core.calc",
):
    return used_names(
        ast.parse(textwrap.dedent(source).lstrip("\n")), module, is_package, unit
    )


def test_used_names_lists_every_form_of_use():
    """SCN-9: `from` imports at their line, `<alias>.X` at the line of the use."""
    source = """
        from pkg.core.calc import add, _helper as h
        import pkg.core.calc
        import pkg.core.calc as c
        from pkg.core import calc
        from pkg.core import calc as k
        pkg.core.calc._plain()
        c._aliased()
        calc._leaf()
        k.value
        def f():
            from pkg.core.calc import _nested
            return _nested
    """
    assert uses(source) == [
        ("_helper", 1),
        ("add", 1),
        ("_plain", 6),
        ("_aliased", 7),
        ("_leaf", 8),
        ("value", 9),
        ("_nested", 11),
    ]
    # Each pair once, in line order and by name within a line.
    twice = "from pkg.core import calc\nx = calc.b + calc.a + calc.b\n"
    assert uses(twice) == [("a", 2), ("b", 2)]


def test_used_names_resolves_relative_imports_and_aliases():
    """SCN-9: relative imports are resolved against the module, as imports_with_lines does."""
    assert uses("from .calc import _h\n", module="pkg.core.sibling") == [("_h", 1)]
    assert uses("from .calc import _h\n", module="pkg.core", is_package=True) == [
        ("_h", 1)
    ]
    assert uses("from ..core import calc as c2\nc2._x\n", module="pkg.app.upper") == [
        ("_x", 2)
    ]
    assert uses("from . import calc\ncalc._y\n", module="pkg.core.sibling") == [
        ("_y", 2)
    ]
    # A relative import that resolves elsewhere is no use of the unit.
    assert uses("from .calc import _h\n", module="pkg.app.other") == []


def test_used_names_ignores_dunders_star_and_names_of_other_modules():
    """SCN-9: dunders, the star import, resembling names and deeper attributes."""
    source = """
        from pkg.core.calc import *
        from pkg.core.calc import __version__
        from pkg.core.calc_extra import x
        from pkg.core import other, calculator
        from pkg.app import calc
        import pkg.core.calculator
        from pkg.core import calc as unit
        unit.__doc__
        other.thing
        calc.thing
        unit.add.__name__
    """
    assert uses(source) == [("add", 11)]
    assert uses("x = 1\n") == []


def test_used_names_does_not_take_a_rebound_alias_for_the_unit():
    """SCN-9: inside a function that binds the alias as a parameter or a local name, it is not the unit."""
    header = "from pkg.core import calc\n"
    # Parameters of every kind, a lambda, a comprehension variable.
    for rebinding in (
        "def f(calc): return calc.size",
        "def f(*calc): return calc.size",
        "def f(**calc): return calc.size",
        "def f(x, *, calc=None): return calc.size",
        "async def f(calc): return calc.size",
        "g = lambda calc: calc.size",
        "g = [calc.size for calc in xs]",
        "g = {calc.size for calc in xs}",
        "g = (calc.size for calc in xs)",
        "g = {k: calc.size for k, calc in xs}",
    ):
        assert uses(header + rebinding + "\n") == [], rebinding
    # Names bound in the body of the function: assignment, loop, with, except, walrus,
    # import, a nested def or class.
    for binding in (
        "calc = other()",
        "calc: int = 1",
        "calc += 1",
        "for calc in xs: pass",
        "with open(p) as calc: pass",
        "(calc := other())",
        "import calc",
        "from m import calc",
        "from m import z as calc",
        "def calc(): pass",
        "class calc: pass",
    ):
        source = f"{header}def f():\n    {binding}\n    return calc.size\n"
        assert uses(source) == [], binding
    try_except = (
        header + "def f():\n    try:\n        pass\n    except E as calc:\n"
        "        return calc.size\n"
    )
    assert uses(try_except) == []
    # The shadow ends with the function, and a nested function inherits it.
    source = (
        header + "def f(calc):\n    def inner():\n        return calc.hidden\n"
        "    return inner\n\ndef g():\n    return calc.seen\n\ncalc.also_seen\n"
    )
    assert uses(source) == [("seen", 8), ("also_seen", 10)]
    # A decorator, a default and an annotation are read in the enclosing scope.
    outer = header + "@calc.deco\ndef f(x=calc.dflt, calc=1) -> calc.ret: pass\n"
    assert uses(outer) == [("deco", 2), ("dflt", 3), ("ret", 3)]
    # A name that the function only reads, or binds in another function, is the alias.
    assert uses(header + "def f(): return calc.size\ndef g(calc): pass\n") == [
        ("size", 2)
    ]


def test_used_names_sees_an_alias_that_a_function_imports():
    """SCN-9: the import that creates the alias is not a rebinding; an import of something else is."""
    lazy = "def f():\n    {} \n    return {}._x\n"
    assert uses(lazy.format("import pkg.core.calc as c", "c")) == [("_x", 3)]
    assert uses(lazy.format("import pkg.core.calc", "pkg.core.calc")) == [("_x", 3)]
    assert uses(lazy.format("from pkg.core import calc", "calc")) == [("_x", 3)]
    assert uses(lazy.format("from pkg.core import calc as c", "c")) == [("_x", 3)]
    # An import of something else under the same name hides the unit.
    header = "import pkg.core.calc as c\n"
    assert uses(header + lazy.format("import other as c", "c")) == []
    assert uses(header + lazy.format("from other import c", "c")) == []
    # The lazy import is read inside a nested function, and the other functions are free.
    nested = (
        "def f():\n    import pkg.core.calc as c\n    def g():\n        return c._x\n"
    )
    assert uses(nested) == [("_x", 4)]


def test_used_names_reads_global_and_nonlocal_names_as_the_enclosing_alias():
    """SCN-9: a name declared global or nonlocal is not local, whatever the function assigns to it."""
    header = "import pkg.core.calc as c\n"
    glob = "def f():\n    global c\n    c = c\n    return c._x\n"
    assert uses(header + glob) == [("_x", 5)]
    nonloc = (
        "def g():\n    import pkg.core.calc as c\n    def f():\n"
        "        nonlocal c\n        c = c\n        return c._x\n"
    )
    assert uses(nonloc) == [("_x", 6)]
    # `global` reaches the module even when an enclosing function has its own local.
    outer = (
        header + "def g():\n    c = 1\n    def f():\n        global c\n"
        "        return c._x\n"
    )
    assert uses(outer) == [("_x", 6)]
    # Without the declaration the assignment makes the name local.
    assert uses(header + "def f():\n    c = c\n    return c._x\n") == []


def test_used_names_treats_an_except_star_name_as_local():
    """SCN-9: `except* E as c` binds c in the function like `except E as c`."""
    source = (
        "from pkg.core import calc\ndef f():\n    try:\n        pass\n"
        "    except* ValueError as calc:\n        pass\n    return calc._x\n"
    )
    assert uses(source) == []
