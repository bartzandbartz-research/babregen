# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of the folding of prose fields (regen/units/spec.toml, SPC-2 to SPC-5).

A prose field is one paragraph: the loader strips it and turns every line break with the
blanks around it into one space. A blank line inside it, and a line break inside a name,
are errors at the line of the key.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

import pytest

from babregen import build_context, load_spec, make_sample_repo
from babregen.spec import FIELDS, SpecError, load_unit
from babregen.write import scaffold_unit

pytestmark = pytest.mark.regen

ARCHITECTURE = "regen/architecture.toml"
UNIT = "regen/units/core.calc.toml"
DECISION = "regen/decisions/why-add.toml"
NAME = "samplepkg.core.calc"
SUMMARY = 'summary = "Adds numbers."'
WRAPPED = (
    "Adds the numbers that a caller gives it and\nreturns their sum, nothing more."
)
FOLDED = "Adds the numbers that a caller gives it and returns their sum, nothing more."

# The prose fields of ADR 0001, decision 5: (record kind, table or None, key).
PROSE = {
    ("architecture", None, "conventions"),
    ("architecture", None, "open_choices"),
    ("architecture", "pace", "fast"),
    ("architecture", "pace", "medium"),
    ("architecture", "pace", "slow"),
    ("unit", None, "summary"),
    ("unit", "intent", "scope"),
    ("unit", "intent", "invariant"),
    ("unit", "intent", "reason"),
    ("unit", "consumers", "note"),
    ("decision", None, "title"),
    ("decision", None, "driver"),
    ("decision", None, "decision"),
    ("decision", None, "assumes"),
    ("decision", "alternatives", "option"),
    ("decision", "alternatives", "rejected_because"),
    ("evidence", None, "origin"),
    ("evidence", None, "statement"),
    ("evidence", None, "reason"),
    ("suggestion", None, "origin"),
    ("suggestion", None, "scope"),
    ("suggestion", None, "invariant"),
    ("suggestion", None, "reason"),
}


@pytest.fixture()
def root(tmp_path: Path) -> Path:
    return make_sample_repo(tmp_path / "demo")


def edit(root: Path, name: str, old: str, new: str, newline: str = "\n") -> None:
    path = root / name
    text = path.read_text(encoding="utf-8").replace(old, new, 1)
    path.write_bytes(text.replace("\n", newline).encode("utf-8"))


def summary_of(root: Path) -> str:
    return load_spec(root).units[NAME].summary


def block(text: str, closing: str = "") -> str:
    """A multi-line basic string for `summary`, each line end given `closing`."""
    return 'summary = """\n' + text.replace("\n", closing + "\n") + '"""'


def test_a_wrapped_paragraph_without_backslashes_loads_as_one_line(root: Path):
    edit(root, UNIT, SUMMARY, block(WRAPPED))
    assert summary_of(root) == FOLDED


def test_a_wrapped_paragraph_with_backslashes_loads_to_the_same_value(root: Path):
    edit(root, UNIT, SUMMARY, block(WRAPPED, " \\"))
    assert summary_of(root) == FOLDED


def test_the_indentation_of_the_continuation_lines_does_not_matter(root: Path):
    edit(
        root,
        UNIT,
        SUMMARY,
        'summary = """\n  Adds the\n\t   numbers\n        and sums them.\n"""',
    )
    assert summary_of(root) == "Adds the numbers and sums them."


def test_crlf_line_ends_fold_like_lf(root: Path):
    edit(root, UNIT, SUMMARY, block(WRAPPED), newline="\r\n")
    assert summary_of(root) == FOLDED


def test_the_value_is_stripped_and_other_whitespace_is_kept(root: Path):
    edit(root, UNIT, SUMMARY, 'summary = "  two  spaces\tand a tab \\n"')
    # An escaped line break is a line break too: it folds at the edge into nothing.
    assert summary_of(root) == "two  spaces\tand a tab"


def test_a_required_prose_field_is_checked_after_stripping(root: Path):
    edit(root, UNIT, SUMMARY, 'summary = "   \\n  "')
    with pytest.raises(SpecError, match="key 'summary' in a unit record is empty"):
        load_spec(root)


def test_the_prose_fields_are_those_of_the_decision_of_the_record():
    found = set()
    for kind, fields in FIELDS.items():
        for field in fields:
            if field.prose:
                found.add((kind, None, field.key))
            for item in field.items:
                if item.prose:
                    found.add((kind, field.key, item.key))
    assert found == PROSE


def test_every_prose_field_folds(root: Path):
    edit(
        root, ARCHITECTURE, 'conventions = ["be nice"]', 'conventions = ["be\\n  nice"]'
    )
    edit(root, ARCHITECTURE, 'fast = "evals"', 'fast = """\nrun\n  the evals"""')
    edit(root, UNIT, 'scope = "add"', 'scope = "add\\nonly"')
    edit(root, UNIT, 'reason = "arithmetic"', 'reason = "plain\\n arithmetic"')
    edit(root, UNIT, 'note = "teaches add"', 'note = "teaches\\n\\tadd"')
    edit(
        root, DECISION, 'title = "Addition is needed"', 'title = "Addition\\nis needed"'
    )
    edit(
        root, DECISION, 'assumes = ["integers only"]', 'assumes = ["integers\\n only"]'
    )
    spec = load_spec(root)
    assert spec.architecture.conventions == ("be nice",)
    assert spec.architecture.pace_policy["fast"] == "run the evals"
    unit = spec.units[NAME]
    assert unit.intent[0].scope == "add only"
    assert unit.intent[0].reason == "plain arithmetic"
    assert unit.consumers[1].note == "teaches add"
    assert spec.decisions["why-add"].title == "Addition is needed"
    assert spec.decisions["why-add"].assumes == ("integers only",)


def test_the_bundle_of_the_sample_repository_does_not_depend_on_the_wrapping(
    root: Path, tmp_path: Path
):
    before = build_context(load_spec(root), NAME)
    other = make_sample_repo(tmp_path / "other")
    edit(other, UNIT, SUMMARY, 'summary = """\nAdds\n  numbers.\n"""')
    edit(other, UNIT, 'reason = "arithmetic"', 'reason = """\narith\\\n    metic"""')
    assert "Adds numbers." in build_context(load_spec(other), NAME)
    assert build_context(load_spec(other), NAME) == before


def test_a_blank_line_in_a_prose_field_is_an_error_at_the_line_of_the_key(root: Path):
    edit(root, UNIT, SUMMARY, 'summary = """\nFirst.\n\nSecond.\n"""')
    with pytest.raises(SpecError, match="one paragraph") as caught:
        load_spec(root)
    assert caught.value.path == root / UNIT
    assert caught.value.line == 1
    assert f"{root / UNIT}:1:" in str(caught.value)
    assert "'summary'" in str(caught.value)


def test_a_line_of_blanks_is_a_blank_line(root: Path):
    edit(root, UNIT, SUMMARY, 'summary = """\nFirst.\n \t \nSecond."""')
    with pytest.raises(SpecError, match="one paragraph"):
        load_spec(root)


def test_a_blank_line_in_a_list_of_prose_fields_is_an_error(root: Path):
    edit(
        root,
        ARCHITECTURE,
        'conventions = ["be nice"]',
        'conventions = ["be\\n\\nnice"]',
    )
    with pytest.raises(SpecError, match="one paragraph") as caught:
        load_spec(root)
    assert caught.value.line == 6


def test_a_line_break_in_an_evaluation_name_is_an_error(root: Path):
    edit(root, UNIT, 'evaluations = ["test_add"]', 'evaluations = ["test_\\nadd"]')
    with pytest.raises(SpecError, match="line break") as caught:
        load_spec(root)
    assert caught.value.path == root / UNIT and caught.value.line == 12


@pytest.mark.parametrize(
    ("name", "old", "new"),
    [
        (UNIT, 'id = "C-1"', 'id = "C-\\n1"'),
        (UNIT, 'ref = "docs/guide.qmd"', 'ref = "docs/\\nguide.qmd"'),
        (UNIT, 'pace = "fast"', 'pace = "fa\\nst"'),
        (ARCHITECTURE, 'package = "samplepkg"', 'package = "sample\\npkg"'),
        (DECISION, 'approved_by = "tester"', 'approved_by = "test\\ner"'),
        (
            DECISION,
            'evidence = ["file:src/samplepkg/core/calc.py"]',
            'evidence = ["file:\\nx"]',
        ),
    ],
)
def test_a_line_break_in_a_name_field_is_an_error(root: Path, name, old, new):
    edit(root, name, old, new)
    with pytest.raises(SpecError, match="line break"):
        load_spec(root)


def test_a_line_break_in_a_subpackage_list_is_an_error(root: Path):
    edit(root, ARCHITECTURE, 'app = ["core"]', 'app = ["co\\nre"]')
    with pytest.raises(SpecError, match="line break"):
        load_spec(root)


def long_unit(root: Path, summary: str) -> str:
    module = root / "src/samplepkg/core/calc.py"
    module.write_text(f'"""{summary}"""\n\n\ndef add(a, b):\n    return a + b\n')
    (root / UNIT).unlink(missing_ok=True)
    spec = load_spec(root)
    return scaffold_unit(spec, NAME, "fast")[1]


def test_the_draft_of_a_long_summary_has_no_line_end_backslash_and_loads_to_the_summary(
    root: Path,
):
    summary = " ".join(["Adds numbers and reports the sum of two integers."] * 4)
    text = long_unit(root, summary)
    assert not re.search(r"\\$", text, re.MULTILINE)
    assert "\n" in text.split('summary = """', 1)[1].split('"""', 1)[0].strip()
    target = root / UNIT
    target.write_text(text, encoding="utf-8")
    assert tomllib.loads(text)["summary"] != summary  # wrapped in the file
    assert load_unit(target, load_spec(root).architecture).summary == summary


def test_the_draft_never_breaks_a_hyphenated_word(root: Path):
    word = "state-of-the-art-and-then-some"
    text = long_unit(root, "x" * 59 + " " + word + " tail")
    body = text.split('summary = """', 1)[1].split('"""', 1)[0]
    assert word in body
    long = "y" * 200
    assert long in long_unit(root, f"Holds {long} as one word.")
