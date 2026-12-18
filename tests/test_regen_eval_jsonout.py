# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of the unit babregen.jsonout (regen/units/jsonout.toml)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from babregen import Finding, load_spec, make_sample_repo, run_checks
from babregen.checks import summary_line
from babregen.jsonout import (
    FORMAT,
    PROSE_LENGTH,
    check_document,
    clauses,
    error_document,
    records_document,
)
from babregen.spec import SpecError

pytestmark = pytest.mark.regen

KEYS = ["path", "line", "level", "id", "message", "suggestion"]


@pytest.fixture()
def root(tmp_path: Path) -> Path:
    return make_sample_repo(tmp_path / "demo")


def broken(root: Path):
    unit = root / "regen/units/core.calc.toml"
    text = unit.read_text(encoding="utf-8")
    unit.write_text(
        text.replace('evaluations = ["test_add"]', 'evaluations = ["test_ad"]'),
        encoding="utf-8",
    )
    spec = load_spec(root)
    return spec, run_checks(spec)


def more_errors_than_warnings(root: Path):
    """`broken` has one error and one warning, so that a swapped count looks right.
    This repository has four errors and one warning."""
    (root / "src/samplepkg/core/bad.py").write_text(
        "from samplepkg.app import main\n", encoding="utf-8"
    )
    (root / "scripts").mkdir()
    (root / "scripts/use_it.py").write_text(
        "from samplepkg.core import calc\n", encoding="utf-8"
    )
    return broken(root)


DOCUMENT_OF_THE_BROKEN_REPOSITORY = """\
{
  "format": 1,
  "summary": {
    "units": 1,
    "errors": 4,
    "warnings": 1
  },
  "findings": [
    {
      "path": "src/samplepkg/core/bad.py",
      "line": 1,
      "level": "error",
      "id": "COMPILE02",
      "message": "'core' imports 'samplepkg.app', but architecture.toml allows only []",
      "suggestion": null
    },
    {
      "path": "regen/architecture.toml",
      "line": 12,
      "level": "error",
      "id": "COMPILE04",
      "message": "new import cycle between 'app' and 'core' (not in known_cycles)",
      "suggestion": null
    },
    {
      "path": "regen/units/core.calc.toml",
      "line": 12,
      "level": "error",
      "id": "EVAL03",
      "message": "intent C-1: evaluation 'test_ad' not found",
      "suggestion": "test_add"
    },
    {
      "path": "regen/units/core.calc.toml",
      "line": 1,
      "level": "error",
      "id": "DELETE01",
      "message": "scripts/use_it.py depends on the unit but is not a declared consumer",
      "suggestion": null
    },
    {
      "path": "tests/test_regen_eval_calc.py",
      "line": 8,
      "level": "warning",
      "id": "COMPACT05",
      "message": "samplepkg.core.calc: evaluation 'test_add' is not linked to any intent item",
      "suggestion": null
    }
  ]
}"""

DOCUMENT_OF_THE_ERROR = """\
{
  "format": 1,
  "error": {
    "path": "regen/units/core.calc.toml",
    "line": 2,
    "message": "unknown key 'pase' in a unit record",
    "suggestion": "pace"
  }
}"""


def test_errors_and_warnings_are_counted_apart(root: Path):
    spec, findings = more_errors_than_warnings(root)
    assert [f.level for f in findings].count("error") == 4
    assert check_document(spec, findings)["summary"] == {
        "units": 1,
        "errors": 4,
        "warnings": 1,
    }
    by_hand = [
        Finding("error", "EVAL01", "regen/units/u.toml", 3, "gone"),
        *[Finding("warning", "COMPACT04", "regen/units/u.toml", 4, "w")] * 3,
    ]
    assert check_document(spec, by_hand)["summary"] == {
        "units": 1,
        "errors": 1,
        "warnings": 3,
    }


def test_the_whole_document_of_a_broken_repository_is_pinned(root: Path):
    """The expected text holds the messages of `checks`, so a change of one of them
    changes this pin as well; the pin is of the printed document of that repository."""
    spec, findings = more_errors_than_warnings(root)
    document = check_document(spec, findings)
    assert json.dumps(document, indent=2) == DOCUMENT_OF_THE_BROKEN_REPOSITORY
    assert document == json.loads(DOCUMENT_OF_THE_BROKEN_REPOSITORY)


def test_the_whole_error_document_is_pinned(root: Path):
    unit = root / "regen/units/core.calc.toml"
    unit.write_text(
        unit.read_text(encoding="utf-8").replace('pace = "fast"', 'pase = "fast"'),
        encoding="utf-8",
    )
    with pytest.raises(SpecError) as caught:
        load_spec(root)
    document = error_document(caught.value, root)
    assert json.dumps(document, indent=2) == DOCUMENT_OF_THE_ERROR


def test_the_document_of_a_clean_repository_has_the_three_keys_in_order(root: Path):
    spec = load_spec(root)
    document = check_document(spec, run_checks(spec))
    assert FORMAT == 1
    assert list(document) == ["format", "summary", "findings"]
    assert document["format"] == 1 and document["findings"] == []
    assert document["summary"] == {"units": 1, "errors": 0, "warnings": 0}


def test_the_summary_counts_are_those_of_the_summary_line(root: Path):
    spec, findings = broken(root)
    summary = check_document(spec, findings)["summary"]
    assert list(summary) == ["units", "errors", "warnings"]
    assert summary_line(spec, findings) == (
        f"regen check: {summary['units']} units, {summary['errors']} errors, "
        f"{summary['warnings']} warnings"
    )
    assert summary["errors"] >= 1


def test_the_findings_keep_the_order_of_the_text_output_and_their_six_keys(root: Path):
    spec, findings = broken(root)
    listed = check_document(spec, findings)["findings"]
    assert [list(item) for item in listed] == [KEYS] * len(findings)
    assert [(i["path"], i["id"]) for i in listed] == [(f.path, f.id) for f in findings]
    assert [i["level"] for i in listed] == [f.level for f in findings]


def test_line_and_suggestion_are_null_when_there_are_none(root: Path):
    spec = load_spec(root)
    document = check_document(
        spec, [Finding("warning", "COMPACT04", "regen/units/u.toml", None, "unused")]
    )
    (item,) = document["findings"]
    assert item["line"] is None and item["suggestion"] is None
    assert json.loads(json.dumps(document)) == document


def test_the_message_does_not_repeat_the_suggestion(root: Path):
    spec, findings = broken(root)
    (item,) = [
        i for i in check_document(spec, findings)["findings"] if i["id"] == "EVAL03"
    ]
    assert item["suggestion"] == "test_add"
    assert item["message"] == "intent C-1: evaluation 'test_ad' not found"
    assert isinstance(item["line"], int)


def test_the_error_document_has_the_path_line_message_and_suggestion(root: Path):
    unit = root / "regen/units/core.calc.toml"
    unit.write_text(
        unit.read_text(encoding="utf-8").replace('pace = "fast"', 'pase = "fast"'),
        encoding="utf-8",
    )
    with pytest.raises(SpecError) as caught:
        load_spec(root)
    document = error_document(caught.value, root)
    assert list(document) == ["format", "error"]
    assert document["format"] == 1
    error = document["error"]
    assert list(error) == ["path", "line", "message", "suggestion"]
    assert error["path"] == "regen/units/core.calc.toml" and error["line"] == 2
    assert error["suggestion"] == "pace"
    assert error["message"] == "unknown key 'pase' in a unit record"


def test_an_error_without_a_file_has_a_null_path(tmp_path: Path):
    error = error_document(
        FileNotFoundError("no regen/architecture.toml above /x"), tmp_path
    )
    assert error["error"] == {
        "path": None,
        "line": None,
        "message": "no regen/architecture.toml above /x",
        "suggestion": None,
    }
    plain = error_document(SpecError("unknown unit 'u'"), tmp_path)["error"]
    assert plain["path"] is None and plain["message"] == "unknown unit 'u'"


def test_the_path_is_relative_to_the_root_when_it_lies_below_it(tmp_path: Path):
    inside = SpecError("boom", path=tmp_path / "a/b.toml")
    assert error_document(inside, tmp_path)["error"]["path"] == "a/b.toml"
    assert error_document(inside, tmp_path)["error"]["message"] == "boom"
    outside = SpecError("boom", path=Path("/else/c.toml"), line=3)
    error = error_document(outside, tmp_path)["error"]
    assert error["path"] == "/else/c.toml" and error["line"] == 3
    assert error["message"] == "boom"


def test_the_message_of_a_syntax_error_has_no_path(root: Path):
    unit = root / "regen/units/core.calc.toml"
    unit.write_text("summary = 'x'\nber = [\n", encoding="utf-8")
    with pytest.raises(SpecError) as caught:
        load_spec(root)
    error = error_document(caught.value, root)["error"]
    assert error["path"] == "regen/units/core.calc.toml"
    assert (
        error["message"].startswith("invalid TOML (")
        and str(root) not in error["message"]
    )
    unit.write_bytes(b'summary = "\xff"\n')
    with pytest.raises(SpecError) as caught:
        load_spec(root)
    error = error_document(caught.value, root)["error"]
    assert (
        error["message"].startswith("not UTF-8 text (")
        and str(root) not in error["message"]
    )


def test_the_clauses_of_a_text_begin_with_a_number_a_title_and_a_colon():
    text = (
        "A study on two units.\n(1) Freeze: the tag v1. (2) Units: both; the model of\n"
        "clause (3) through a script. (3) Generator: one model, see (1)."
    )
    found = clauses(text)
    assert found["preamble"] == "A study on two units."
    assert [(c["n"], c["title"]) for c in found["clauses"]] == [
        (1, "Freeze"),
        (2, "Units"),
        (3, "Generator"),
    ]
    # a number inside a sentence begins no clause, and line breaks count as one blank
    assert found["clauses"][1]["text"] == (
        "(2) Units: both; the model of clause (3) through a script."
    )
    assert found["clauses"][2]["text"] == "(3) Generator: one model, see (1)."
    assert " ".join(
        [found["preamble"], *(c["text"] for c in found["clauses"])]
    ) == " ".join(text.split())


def test_a_text_without_a_first_clause_is_all_preamble():
    assert clauses("No numbers here. (2) Later: not counted.") == {
        "preamble": "No numbers here. (2) Later: not counted.",
        "clauses": [],
    }
    assert clauses("") == {"preamble": "", "clauses": []}


def test_the_records_document_holds_every_record_as_its_file_states_it(root: Path):
    import tomllib

    spec = load_spec(root)
    document = records_document(spec)
    assert list(document) == [
        "format",
        "package",
        "source_dir",
        "architecture",
        "units",
        "decisions",
    ]
    assert (document["format"], document["package"], document["source_dir"]) == (
        FORMAT,
        "samplepkg",
        "src",
    )
    assert list(document["units"]) == ["core.calc"]
    assert list(document["decisions"]) == sorted(spec.decisions)
    unit = document["units"]["core.calc"]
    file = root / "regen/units/core.calc.toml"
    text = file.read_text(encoding="utf-8")
    assert unit["unit"] == "samplepkg.core.calc"
    assert unit["module"] == "src/samplepkg/core/calc.py"
    assert unit["path"] == "regen/units/core.calc.toml"
    assert unit["values"] == tomllib.loads(text)  # as written, not folded
    assert (unit["lines"], unit["characters"]) == (len(text.splitlines()), len(text))
    for key, record in document["decisions"].items():
        loaded = tomllib.loads((root / record["path"]).read_text(encoding="utf-8"))
        assert record["path"] == f"regen/decisions/{key}.toml"
        assert record["values"]["date"] == loaded["date"].isoformat()
        assert record["values"]["decision"] == loaded["decision"]
        assert record["preamble"] == " ".join(loaded["decision"].split())
        assert record["clauses"] == []
    assert document["architecture"]["path"] == "regen/architecture.toml"
    assert document["architecture"]["values"]["package"] == "samplepkg"
    assert json.loads(json.dumps(document)) == document


def test_the_records_document_counts_what_an_author_typed(root: Path):
    file = root / "regen/decisions/why-add.toml"
    prose = "A sentence that is long enough to count as prose. " * 2
    assert len(prose.strip()) > PROSE_LENGTH
    file.write_text(
        'title = "short"\ndate = 2026-01-02\nstatus = "active"\n'
        f'driver = """\n{prose.strip()}"""\n'
        'decision = """\n(1) First: one line\nand a second line."""\n'
        'approved_by = "a person"\n',
        encoding="utf-8",
    )
    record = records_document(load_spec(root))["decisions"]["why-add"]
    assert record["strings"] == 5
    assert record["wrapped_strings"] == 1  # the decision; the driver is one line
    assert record["multiline_strings"] == 2
    assert record["prose_characters"] == len(prose.strip())
    assert [c["title"] for c in record["clauses"]] == ["First"]
    assert record["clauses"][0]["text"] == "(1) First: one line and a second line."


def test_the_records_document_names_the_functions_and_the_code_lines_of_a_module(
    root: Path,
):
    module = root / "src/samplepkg/core/calc.py"
    module.write_text(
        '"""Calculator."""\n\n\ndef add(a, b):\n    """Add."""\n    # a comment\n'
        "    total = a + b\n\n    def inner():\n        return total\n\n"
        "    return inner()\n",
        encoding="utf-8",
    )
    unit = records_document(load_spec(root))["units"]["core.calc"]
    assert unit["functions"] == [
        {"name": "add", "first": 4, "last": 12},
        {"name": "inner", "first": 9, "last": 10},
    ]
    assert unit["code_lines"] == [
        "def inner():",
        "return inner()",
        "return total",
        "total = a + b",
    ]
    module.write_text("def broken(:\n", encoding="utf-8")
    unit = records_document(load_spec(root))["units"]["core.calc"]
    assert (unit["functions"], unit["code_lines"]) == ([], [])
