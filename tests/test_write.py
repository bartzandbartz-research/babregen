# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Tests of write.py: the unit record drafted from the tree."""

from __future__ import annotations

import re

import pytest
from conftest import UNIT_FILE, UNIT_NAME, ids, write

from babregen import (
    SpecError,
    check_unit,
    load_spec,
    scaffold_unit,
    write_unit,
)
from babregen.spec import load_unit


def test_new_unit_drafts_a_record_from_the_tree(repo):
    (repo / UNIT_FILE).unlink()
    write(repo, "tests/test_calc.py", "from samplepkg.core.calc import add\n")
    write(repo, "docs/extra.qmd", "Use `samplepkg.core.calc` to add.\n")
    spec = load_spec(repo)
    target, text = scaffold_unit(spec, "core.calc", "slow")
    assert target == repo / UNIT_FILE
    target.write_text(text, encoding="utf-8")
    unit = load_unit(target, spec.architecture)
    assert unit.name == UNIT_NAME
    assert unit.path == "src/samplepkg/core/calc.py"
    assert unit.summary.strip() == "Calculator."
    assert unit.public == ("add",)
    assert unit.unit_tests == ("tests/test_calc.py",)
    kinds = {c.ref: c.kind for c in unit.consumers}
    assert kinds["src/samplepkg/app/main.py"] == "code"
    # The evaluation file of the unit is an evaluation of the draft, not a consumer.
    assert unit.evaluations == ("tests/test_regen_eval_calc.py",)
    assert "tests/test_regen_eval_calc.py" not in kinds
    assert kinds["docs/guide.qmd"] == "doc" and kinds["docs/extra.qmd"] == "doc"
    # Every dependent is declared; only the missing intent keeps the draft from passing the check.
    assert ids(check_unit(spec, unit)) == ["INTENT01"]


def test_the_draft_has_no_unit_path_or_risk_key(repo):
    (repo / UNIT_FILE).unlink()
    write(repo, "scripts/use_it.py", "from samplepkg.core import calc\n")
    spec = load_spec(repo)
    target, text = scaffold_unit(spec, "core.calc", "slow")
    keys = {
        line.split("=")[0].strip()
        for line in text.splitlines()
        if "=" in line and not line.startswith(("#", " "))
    }
    assert {"summary", "pace", "public"} <= keys
    assert not {"unit", "path", "risk"} & keys
    target.write_text(text, encoding="utf-8")
    unit = load_unit(target, spec.architecture)  # the strict loader accepts the draft
    assert {c.ref: c.kind for c in unit.consumers}["scripts/use_it.py"] == "code"


def test_the_package_itself_is_drafted_as_init(repo):
    spec = load_spec(repo)
    target, text = scaffold_unit(spec, "samplepkg", "slow")
    assert target == repo / "regen/units/__init__.toml"
    target.write_text(text, encoding="utf-8")
    unit = load_unit(target, spec.architecture)
    assert (unit.name, unit.path) == ("samplepkg", "src/samplepkg/__init__.py")


def test_the_draft_lists_the_evaluation_file_that_exists(repo):
    (repo / UNIT_FILE).unlink()
    _, text = scaffold_unit(load_spec(repo), "core.calc", "fast")
    assert 'evaluations = ["tests/test_regen_eval_calc.py"]' in text
    assert not re.search(r"^evaluations = \[\]", text, re.MULTILINE)
    assert 'ref = "tests/test_regen_eval_calc.py"' not in text


def test_draft_header_names_babregen_and_is_dated(repo):
    (repo / UNIT_FILE).unlink()
    (repo / "tests/test_regen_eval_calc.py").unlink()  # none to name: a comment says so
    _, text = scaffold_unit(load_spec(repo), "core.calc", "fast")
    assert re.search(
        r"^# Drafted by `babregen new-unit` on \d{4}-\d\d-\d\d\. ", text, re.MULTILINE
    )
    assert "# `babregen check` fails with INTENT01" in text
    assert "regen.py" not in text
    assert "evaluations = []  # e.g. tests/test_regen_eval_calc.py" in text
    assert '# id = "CAL-1"' in text


def test_header_copies_the_spdx_lines_of_the_architecture(repo):
    (repo / UNIT_FILE).unlink()
    arch = repo / "regen/architecture.toml"
    header = "# SPDX-" + "License-Identifier: MIT\n"  # split: not a header of this file
    arch.write_text(header + arch.read_text())
    _, text = scaffold_unit(load_spec(repo), "core.calc", "fast")
    assert text.startswith(header)


def test_public_names_come_from_all_or_from_public_definitions(repo):
    (repo / UNIT_FILE).unlink()
    write(
        repo,
        "src/samplepkg/core/calc.py",
        '"""Doc.\n\nSecond paragraph."""\n__all__ = ["only"]\n\n\ndef only(): ...\n\n\ndef other(): ...\n',
    )
    _, text = scaffold_unit(load_spec(repo), "core.calc", "fast")
    assert 'public = ["only"]' in text and 'summary = "Doc."' in text
    write(
        repo,
        "src/samplepkg/core/calc.py",
        "LIMIT = 1\nlower = 2\n\n\ndef f(): ...\n\n\ndef _g(): ...\n\n\nclass K: ...\n",
    )
    _, text = scaffold_unit(load_spec(repo), "core.calc", "fast")
    assert 'public = ["LIMIT", "f", "K"]' in text
    assert "TODO: what samplepkg.core.calc is for." in text


def test_a_draft_without_spdx_lines_has_no_leading_blank_line(repo):
    (repo / UNIT_FILE).unlink()
    arch = repo / "regen/architecture.toml"
    arch.write_text(
        "".join(
            line
            for line in arch.read_text(encoding="utf-8").splitlines(keepends=True)
            if not line.startswith("# SPDX-")
        ),
        encoding="utf-8",
    )
    _, text = scaffold_unit(load_spec(repo), "core.calc", "fast")
    assert text.startswith("# Drafted by `babregen new-unit`")
    assert "SPDX" not in text


def test_a_long_summary_closes_on_its_last_text_line(repo):
    (repo / UNIT_FILE).unlink()
    words = " ".join(f"word{i}" for i in range(40))
    write(repo, "src/samplepkg/core/calc.py", f'"""{words}."""\n\n\ndef f(): ...\n')
    spec = load_spec(repo)
    target, text = scaffold_unit(spec, "core.calc", "fast")
    block = text.split('summary = """\n', 1)[1].split('"""', 1)[0]
    assert not block.endswith("\n") and block.count("\n") >= 1
    assert " ".join(block.split()) == f"{words}."
    target.write_text(text, encoding="utf-8")
    assert load_unit(target, spec.architecture).summary == f"{words}."


def test_long_lists_wrap_one_item_per_line(repo):
    (repo / UNIT_FILE).unlink()
    names = [f"function_with_a_long_name_{i}" for i in range(8)]
    write(
        repo,
        "src/samplepkg/core/calc.py",
        "".join(f"def {n}(): ...\n\n\n" for n in names),
    )
    _, text = scaffold_unit(load_spec(repo), "core.calc", "fast")
    assert 'public = [\n    "function_with_a_long_name_0",\n' in text


def test_new_unit_refuses_known_or_missing_modules(repo):
    spec = load_spec(repo)
    with pytest.raises(SpecError, match="already defined"):
        scaffold_unit(spec, "samplepkg.core.calc", "fast")
    with pytest.raises(FileNotFoundError):
        scaffold_unit(spec, "core.nope", "fast")
    with pytest.raises(SpecError, match="pace"):
        scaffold_unit(spec, "app.main", "glacial")


def test_new_unit_refuses_an_existing_target_file(repo):
    spec = load_spec(repo)
    (repo / "regen/units/app.main.toml").write_text("junk", encoding="utf-8")
    with pytest.raises(SpecError, match="already exists"):
        scaffold_unit(spec, "app.main", "fast")


def test_unparsable_module_is_a_spec_error(repo):
    (repo / UNIT_FILE).unlink()
    write(repo, "src/samplepkg/core/calc.py", "def broken(:\n")
    with pytest.raises(SpecError, match="does not parse"):
        scaffold_unit(load_spec(repo), "core.calc", "fast")


def test_write_unit_writes_the_draft_and_returns_its_findings(repo):
    (repo / UNIT_FILE).unlink()
    spec = load_spec(repo)
    expected_target, text = scaffold_unit(spec, "core.calc", "slow")
    done = write_unit(spec, "core.calc", "slow")
    target, findings = done.path, list(done.findings)
    assert done.created and done.written and done.text == text
    assert target == expected_target == repo / UNIT_FILE
    assert target.read_text(encoding="utf-8") == text
    assert ids(findings) == ["INTENT01"]
    assert [f.id for f in check_unit(spec, load_unit(target, spec.architecture))] == [
        f.id for f in findings
    ]


def test_write_unit_refuses_what_scaffold_unit_refuses(repo):
    spec = load_spec(repo)
    with pytest.raises(SpecError, match="already defined"):
        write_unit(spec, "core.calc", "fast")
    with pytest.raises(FileNotFoundError):
        write_unit(spec, "core.nope", "fast")
    assert not (repo / "regen/units/core.nope.toml").exists()


def test_scaffold_unit_accepts_a_module_of_the_tree_that_has_no_record(repo):
    write(repo, "src/samplepkg/extra.py", '"""Extra."""\n')
    target, _ = scaffold_unit(load_spec(repo), "samplepkg.extra", "fast")
    assert target == repo / "regen/units/extra.toml"


def test_write_unit_never_overwrites_a_file_that_appeared_meanwhile(repo, monkeypatch):
    spec = load_spec(repo)
    target = repo / "regen/units/app.main.toml"
    target.write_text("mine", encoding="utf-8")
    monkeypatch.setattr(
        "babregen.write.scaffold_unit", lambda *a: (target, "new text\n")
    )
    with pytest.raises(SpecError, match="already exists"):
        write_unit(spec, "app.main", "fast")
    assert target.read_text(encoding="utf-8") == "mine"
