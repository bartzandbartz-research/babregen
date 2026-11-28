# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Tests of spec.locate and of the path and line the checks put on findings (C1, C2, C5)."""

from __future__ import annotations

import sys

import pytest
from conftest import ARCH_FILE, DECISION_FILE, UNIT_FILE, UNIT_NAME, edit, write

from babregen import SpecError, load_spec, run_checks
from babregen import spec as spec_module
from babregen.checks import check_decisions, check_unit
from babregen.spec import PACES, locate


def line_of(root, rel, needle):
    """1-based line of the first line that contains `needle`."""
    for number, text in enumerate((root / rel).read_text().splitlines(), 1):
        if needle in text:
            return number
    raise AssertionError(needle)


def test_locate_finds_the_key_line_of_every_record_kind(repo):
    assert locate(repo / UNIT_FILE, "summary", "Adds numbers.") == line_of(
        repo, UNIT_FILE, "summary ="
    )
    assert locate(repo / UNIT_FILE, "id", "C-1") == line_of(repo, UNIT_FILE, "id =")
    assert locate(repo / UNIT_FILE, "ref", "src/samplepkg/app/main.py") == line_of(
        repo, UNIT_FILE, "ref ="
    )
    assert locate(repo / DECISION_FILE, "status", "active") == line_of(
        repo, DECISION_FILE, "status ="
    )
    assert locate(repo / ARCH_FILE, "core") == line_of(repo, ARCH_FILE, "core = [")
    assert locate(repo / ARCH_FILE, "__init__") == line_of(
        repo, ARCH_FILE, '"__init__"'
    )


def test_locate_returns_none_on_a_miss_or_an_ambiguity(repo, tmp_path):
    assert locate(repo / UNIT_FILE, "unit", "other.unit") is None
    assert locate(repo / UNIT_FILE, "nokey") is None
    assert locate(tmp_path / "missing.toml", "unit") is None
    twice = tmp_path / "twice.toml"
    twice.write_text('id = "A"\nid = "A"\nid = "B" # comment\n', encoding="utf-8")
    assert locate(twice, "id", "A") is None
    assert locate(twice, "id", "B") == 3
    assert locate(twice, "id") is None


def test_locate_needs_the_whole_line(tmp_path):
    path = tmp_path / "a.toml"
    path.write_text('note = "x"\nsubunit = "x"\nunit = "x y"\nunit = \'x\'\n')
    assert locate(path, "unit", "x") == 4  # not 'subunit', not the longer value


def test_findings_carry_path_and_line(broken_repo):
    findings = {f.id: f for f in run_checks(load_spec(broken_repo))}
    arch = findings["COMPILE02"]
    assert (arch.path, arch.line) == ("src/samplepkg/core/bad.py", 1)
    assert arch.format().startswith("src/samplepkg/core/bad.py:1: error COMPILE02 ")
    del_ = findings["DELETE01"]
    assert del_.path == UNIT_FILE
    assert del_.line == line_of(broken_repo, UNIT_FILE, "summary =")
    assert findings["COMPACT07"].line == line_of(broken_repo, UNIT_FILE, 'ref = "docs')
    assert all(f.path for f in findings.values())


def test_every_check_sets_a_path(repo):
    write(repo, "src/samplepkg/extra/__init__.py", "")
    write(repo, "src/samplepkg/core/broken.py", "def broken(:\n")
    edit(repo, UNIT_FILE, 'evaluations = ["test_add"]', 'evaluations = ["nope"]')
    edit(repo, UNIT_FILE, "public = [", 'public = ["ghost", ')
    edit(repo, DECISION_FILE, "2099-01-01", "2000-01-01")
    spec = load_spec(repo)
    findings = run_checks(spec) + check_unit(spec, spec.units[UNIT_NAME])
    findings += check_decisions(spec)
    assert {f.id for f in findings} >= {"COMPILE01", "COMPILE03", "COMPILE06", "EVAL03"}
    assert all(f.path and (repo / f.path).is_file() for f in findings)
    by_id = {f.id: f for f in findings}
    assert by_id["COMPILE06"].line == line_of(repo, UNIT_FILE, "public =")
    assert by_id["PROV06"].line == line_of(repo, DECISION_FILE, "review_after")


def test_spec_error_carries_the_file_and_the_line_of_a_syntax_error(repo):
    edit(repo, UNIT_FILE, 'pace = "fast"', "pace = ")
    with pytest.raises(SpecError) as caught:
        load_spec(repo)
    assert caught.value.path == repo.resolve() / UNIT_FILE
    assert str(caught.value).startswith(f"{caught.value.path}: invalid TOML")
    if sys.version_info >= (3, 14):
        assert caught.value.line == line_of(repo, UNIT_FILE, "pace =")
    else:
        assert caught.value.line is None


def test_spec_error_of_a_bad_value_names_its_file_and_line(repo):
    edit(repo, UNIT_FILE, 'kind = "code"', 'kind = "warp"')
    with pytest.raises(SpecError) as caught:
        load_spec(repo)
    assert caught.value.path == repo.resolve() / UNIT_FILE
    assert caught.value.line == line_of(repo, UNIT_FILE, 'kind = "warp"')


def test_the_vocabularies_are_public():
    assert "PACES" in spec_module.__all__ and "RISKS" not in spec_module.__all__
    assert PACES == ("fast", "medium", "slow")


def test_unit_level_keys_are_not_confused_with_intent_keys(repo):
    unit = repo / UNIT_FILE
    assert locate(unit, "evaluations") is None  # the [[intent]] item has the key too
    top = locate(unit, "evaluations", top_level=True)
    assert top == line_of(repo, UNIT_FILE, 'evaluations = ["tests/')
    assert locate(unit, "id", top_level=True) is None  # a table key is not top level
    edit(repo, UNIT_FILE, "tests/test_regen_eval_calc.py", "tests/gone.py")
    finding = next(f for f in run_checks(load_spec(repo)) if f.id == "EVAL01")
    assert (finding.path, finding.line) == (UNIT_FILE, top)
