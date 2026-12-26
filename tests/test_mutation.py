# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Tests of mutation.py: the mutant generator and the mutation score."""

from __future__ import annotations

import ast
import hashlib
import re
import sys
import tomllib
from pathlib import Path

import pytest
from conftest import flatten, git, write

from babregen import load_spec, make_sample_repo
from babregen._tools import ConfigurationError
from babregen.cli import main
from babregen.mutation import (
    generate_mutants,
    kills,
    mutation_score,
    score_markdown,
    score_toml,
)

PY = Path(sys.executable)


def ops(source):
    return [(m.operator, m.original, m.mutated) for m in generate_mutants(source)]


def test_every_operator_changes_one_node():
    source = (
        "def f(x, y):\n"
        "    if x < 0 and y:\n"
        "        raise ValueError(x)\n"
        "    while x:\n"
        "        x = x - 1\n"
        "        log(x)\n"
        "        continue\n"
        "    s = {1} & {2}\n"
        "    s |= {3}\n"
        "    if not y:\n"
        "        return True\n"
        "    return x + 1\n"
    )
    found = ops(source)
    assert ("compare", "x < 0", "x <= 0") in found
    assert ("boolean", "x < 0 and y", "x < 0 or y") in found
    assert ("raise", "raise ValueError(x)", "pass") in found
    assert ("condition", "while x", "while not x") in found
    assert ("operator", "x - 1", "x + 1") in found
    assert ("statement", "log(x)", "pass") in found
    assert ("statement", "continue", "pass") in found
    assert ("operator", "{1} & {2}", "{1} | {2}") in found
    assert ("operator", "s |= {3}", "s &= {3}") in found
    assert ("negation", "not y", "y") in found
    assert ("constant", "True", "False") in found
    assert ("return", "return x + 1", "return None") in found
    # a single comparison or a `not` is negated by its own operator, not twice
    assert ("condition", "if x < 0 and y", "if not (x < 0 and y)") in found
    assert not any(o == "condition" and m.startswith("if not not") for o, _, m in found)
    assert not any(o == "condition" and orig == "if not y" for o, orig, _ in found)
    for mutant in generate_mutants(source):
        ast.parse(mutant.source)  # every mutant is valid Python
    assert [m.id for m in generate_mutants(source)][:2] == ["M001", "M002"]


def test_annotations_docstrings_all_imports_and_type_checking_are_left_alone():
    source = (
        '"""Doc 1 < 2."""\n'
        "from typing import TYPE_CHECKING\n"
        "import os\n"
        '__all__ = ["f"]\n'
        "if TYPE_CHECKING:\n"
        "    import sys\n"
        "LIMIT: int = 3\n"
        "def f(x: int = 1) -> int:\n"
        '    """Return x."""\n'
        "    return x\n"
    )
    assert ops(source) == [
        ("constant", "3", "4"),
        ("constant", "1", "2"),
        ("return", "return x", "return None"),
    ]


def test_every_mutant_has_an_end_line_and_a_diff_that_applies_to_the_unparsed_original():
    source = "def f(x):\n    y = (\n        x +\n        1\n    )\n    return x < y\n"
    baseline = ast.unparse(ast.parse(source)).splitlines()
    for m in generate_mutants(source):
        assert m.end_line >= m.line
        lines = m.diff.splitlines()
        assert lines[:2] == ["--- original", f"+++ {m.id}"]
        assert m.diff.endswith("\n")
        removed = [x[1:] for x in lines[2:] if x[:1] in "- " and not x.startswith("@@")]
        added = [x[1:] for x in lines[2:] if x[:1] in "+ " and not x.startswith("@@")]
        # Context lines are in both; the changed lines make the two sides differ.
        assert all(r in baseline for r in removed)
        assert all(a in m.source.splitlines() for a in added)
        assert removed != added
    spanning = [m for m in generate_mutants(source) if m.end_line > m.line]
    assert spanning and spanning[0].line == 3 and spanning[0].end_line == 4


def test_two_mutants_on_one_line_are_told_apart_by_their_diff():
    source = "def f(x):\n    if x:\n        return False\n    return 1\n"
    same_line = [m for m in generate_mutants(source) if m.line == 3]
    assert [m.operator for m in same_line] == ["return", "constant"]
    assert same_line[0].line == same_line[1].line
    assert same_line[0].diff != same_line[1].diff
    assert "+        return None" in same_line[0].diff
    assert "+        return True" in same_line[1].diff


def test_generation_is_deterministic():
    source = Path(__file__).read_text(encoding="utf-8")
    assert generate_mutants(source) == generate_mutants(source)


@pytest.mark.parametrize("warn", [False, True])
def test_sample_score_names_the_survivors(git_repo, warn):
    if warn:
        write(
            git_repo,
            "tests/test_regen_eval_calc.py",
            """
            import warnings
            from samplepkg.core.calc import add

            def test_add():
                warnings.warn('2 errors in sample data')
                assert add(2, 3) == 5
            """,
        )
    report = mutation_score(load_spec(git_repo), "core.calc", python=PY, timeout=60)
    assert (report.baseline_passed, report.planted, report.killed) == (1, 4, 2)
    assert [r.detail for r in report.results][:2] == ["1 failed", "1 failed"]
    text = score_markdown(report)
    assert "| M003 | 10 | return | `return 1` | `return None` |" in text
    assert text.endswith("Mutation score: 2/4 (50 %).")
    data = tomllib.loads(score_toml(report))
    assert (data["planted"], data["killed"]) == (4, 2)
    assert [m["killed"] for m in data["mutant"]] == [True, True, False, False]


def test_a_stronger_evaluation_kills_the_survivors(git_repo):
    write(
        git_repo,
        "tests/test_regen_eval_calc.py",
        """
        import pytest
        from samplepkg.core import calc
        from samplepkg.core.calc import add

        pytestmark = pytest.mark.regen

        def test_add():
            assert add(2, 3) == 5

        def test_helper():
            assert calc._helper() == 1
        """,
    )
    report = mutation_score(load_spec(git_repo), "core.calc", python=PY, timeout=60)
    assert report.killed == report.planted == 4
    assert score_markdown(report).endswith("Mutation score: 4/4 (100 %).")
    assert "Surviving" not in score_markdown(report)


def test_the_markdown_names_the_base_commit_the_dirty_state_and_the_versions(git_repo):
    spec = load_spec(git_repo)
    report = mutation_score(spec, "core.calc", python=PY, max_mutants=1, timeout=60)
    sha = git(git_repo, "rev-parse", "HEAD")
    text = score_markdown(report)
    assert f"Base commit `{sha}`, working tree clean; Python " in text
    assert f"pytest {report.pytest}." in text
    write(git_repo, "src/samplepkg/core/calc.py", "def add(a, b):\n    return a + b\n")
    report = mutation_score(spec, "core.calc", python=PY, max_mutants=1, timeout=60)
    assert "working tree dirty (the mutants were made from it)" in score_markdown(
        report
    )


def test_max_limits_the_number_of_mutants(git_repo):
    write(
        git_repo,
        "src/samplepkg/core/calc.py",
        "def add(a, b):\n    return a + b\n_X = [1][0]\n",
    )
    report = mutation_score(
        load_spec(git_repo), "core.calc", python=PY, max_mutants=1, timeout=60
    )
    assert report.planted == 1


def test_a_hanging_mutant_counts_as_killed(git_repo):
    write(
        git_repo,
        "src/samplepkg/core/calc.py",
        "def add(a, b):\n    while False:\n        pass\n    return a + b\n",
    )
    write(
        git_repo,
        "tests/test_regen_eval_calc.py",
        """
        import pytest
        from samplepkg.core.calc import add

        pytestmark = pytest.mark.regen

        def test_add():
            assert add(2, 3) == 5
        """,
    )
    report = mutation_score(load_spec(git_repo), "core.calc", python=PY, timeout=5)
    details = {r.mutant.operator: r.detail for r in report.results}
    assert details["constant"] == "timeout"  # while False -> while True never ends


def test_refuses_without_evaluations_or_with_failing_ones(git_repo, capsys):
    write(
        git_repo, "tests/test_regen_eval_calc.py", "def test_add():\n    assert False\n"
    )
    with pytest.raises(ConfigurationError, match="do not pass on the unchanged module"):
        mutation_score(load_spec(git_repo), "core.calc", python=PY, timeout=60)
    assert (
        main(["--root", str(git_repo), "mutate", "core.calc", "--python", str(PY)]) == 2
    )
    assert "do not pass" in capsys.readouterr().err


def test_a_flat_layout_is_copied_and_scored(repo):
    """With ``source_dir = "."`` the sources are the package directory, not the root."""
    flatten(repo)
    git(repo, "init", "-q")
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "init")
    assert main(["--root", str(repo), "check"]) == 0
    report = mutation_score(
        load_spec(repo), "core.calc", python=PY, max_mutants=1, timeout=60
    )
    assert report.module == "samplepkg/core/calc.py" and len(report.results) == 1


def test_a_baseline_that_runs_into_the_time_limit_is_refused(git_repo):
    write(
        git_repo,
        "tests/test_regen_eval_calc.py",
        "def test_add():\n    while True:\n        pass\n",
    )
    with pytest.raises(ConfigurationError, match="0 passed, 0 failed, 1 errors"):
        mutation_score(load_spec(git_repo), "core.calc", python=PY, timeout=1)


def test_cli_exit_code_and_archive(git_repo, tmp_path, capsys):
    out = tmp_path / "mutants.toml"
    argv = ["--root", str(git_repo), "mutate", "core.calc", "--python", str(PY)]
    assert main([*argv, "--out", str(out)]) == 1  # two survivors
    captured = capsys.readouterr()
    assert "Mutation score: 2/4 (50 %)." in captured.out
    assert f"wrote {out}" in captured.out
    assert "M003 SURVIVED (survived)" in captured.err
    assert tomllib.loads(out.read_text())["killed"] == 2
    assert main([*argv, "--max", "2"]) == 0  # the first two are killed


def test_out_creates_the_directories_above_the_file(git_repo, tmp_path, capsys):
    out = tmp_path / "not" / "yet" / "mutants.toml"
    argv = ["--root", str(git_repo), "mutate", "core.calc", "--python", str(PY)]
    assert main([*argv, "--max", "2", "--out", str(out)]) == 0
    assert f"wrote {out}" in capsys.readouterr().out
    assert tomllib.loads(out.read_text())["killed"] == 2


def test_score_toml_has_exactly_the_keys_of_adr_0003_and_the_facts_of_the_run(
    git_repo, tmp_path
):
    from importlib.metadata import version

    out = tmp_path / "mutants.toml"
    argv = ["--root", str(git_repo), "mutate", "core.calc", "--python", str(PY)]
    assert main([*argv, "--timeout", "90", "--out", str(out)]) == 1
    data = tomllib.loads(out.read_text())
    assert sorted(
        k
        for k, v in data.items()
        if not isinstance(v, list) or not v or not isinstance(v[0], dict)
    ) == sorted(
        [
            "format",
            "unit",
            "module",
            "module_sha256",
            "babregen_version",
            "base",
            "dirty",
            "python",
            "pytest",
            "packages_sha256",
            "timeout_s",
            "evaluations",
            "baseline_passed",
            "planted",
            "killed",
        ]
    )
    assert data["unit"] == "samplepkg.core.calc"
    assert (
        data["base"] == git(git_repo, "rev-parse", "HEAD") and len(data["base"]) == 40
    )
    assert data["dirty"] is False
    assert data["python"] == sys.version.split()[0] and data["pytest"] == version(
        "pytest"
    )
    assert re.fullmatch(r"[0-9a-f]{64}", data["packages_sha256"])
    assert data["timeout_s"] == 90.0 and data["babregen_version"] == version("babregen")
    assert list(data)[:4] == ["format", "unit", "module", "module_sha256"]
    assert data["format"] == 1 and data["module"] == "src/samplepkg/core/calc.py"
    assert (
        data["module_sha256"]
        == hashlib.sha256((git_repo / data["module"]).read_bytes()).hexdigest()
    )
    assert list(data["mutant"][0]) == [
        "id",
        "line",
        "end_line",
        "operator",
        "original",
        "mutated",
        "diff",
        "killed",
        "detail",
    ]
    # The mutants are made from the working tree: a change of it is recorded as dirty.
    write(git_repo, "scratch.txt", "x\n")
    assert main([*argv, "--out", str(out)]) == 1
    data = tomllib.loads(out.read_text())
    assert data["dirty"] is True and data["timeout_s"] == 120.0


def test_a_repository_that_is_not_under_git_cannot_be_scored_for_its_base(tmp_path):
    root = make_sample_repo(tmp_path / "plain")
    with pytest.raises(ConfigurationError, match="not inside a git repository"):
        mutation_score(load_spec(root), "core.calc", python=PY, timeout=60)


def test_one_test_function_runs_on_the_module_on_mutants_and_on_other_modules(tmp_path):
    spec = load_spec(make_sample_repo(tmp_path / "demo"))
    ids = [
        m.id
        for m in generate_mutants(
            (spec.root / spec.units["samplepkg.core.calc"].path).read_text()
        )
    ]
    found = kills(
        spec,
        "core.calc",
        ids,
        "tests/test_regen_eval_calc.py::test_more",
        code="def test_more():\n    assert add(4, 1) == 5\n",
        modules={"other": "def add(a, b):\n    return 0\n"},
        python=Path(sys.executable),
        timeout=60,
    )
    assert found["original"] == "" and found["other"]
    assert any(found[ident] for ident in ids)
    with pytest.raises(ConfigurationError, match="no mutant M999"):
        kills(
            spec,
            "core.calc",
            ["M999"],
            "tests/test_regen_eval_calc.py::test_add",
            timeout=60,
        )
