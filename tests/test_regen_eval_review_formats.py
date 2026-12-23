# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of the file formats of the review (`babregen.review.formats`).

They bind to the public contract: the 19 kinds, a strict `load`, a byte-stable `dump`
with ``format`` first. Every datum is a fixture (the rater is ``fixture-rater``).
"""

from __future__ import annotations

import copy
import tomllib
from pathlib import Path

import pytest
from review_data import DATA

from babregen._tools import ConfigurationError
from babregen.review import KINDS, dump, load
from babregen.review.formats import FIELDS, FORMAT, parse_time, validate
from babregen.review.vocab import (
    CATEGORIES,
    CODINGS,
    PLANT_PROBABILITY,
    RATINGS,
    VERDICTS,
    names,
)

pytestmark = pytest.mark.regen

KIND_NAMES = {
    "coding",
    "coding-proposals",
    "coding-draw",
    "coding-seal",
    "coding-rating",
    "coding-categories",
    "mutation",
    "gate",
    "gate-proposals",
    "gate-draw",
    "gate-seal",
    "gate-rating",
    "gate-verdicts",
    "improve",
    "improve-proposals",
    "improve-draw",
    "improve-seal",
    "improve-rating",
    "improve-decisions",
}


def written(tmp_path: Path, kind: str, data: dict | None = None) -> Path:
    path = tmp_path / f"{kind}.toml"
    path.write_text(dump(kind, data or DATA[kind]), encoding="utf-8")
    return path


def test_every_kind_is_pinned():
    assert set(KINDS) == KIND_NAMES == set(FIELDS) == set(DATA)
    assert FORMAT == 1


@pytest.mark.parametrize("kind", sorted(KIND_NAMES))
def test_a_file_survives_a_round_trip_byte_for_byte(tmp_path: Path, kind: str):
    path = written(tmp_path, kind)
    loaded = load(path, kind)
    assert loaded == {"format": 1, **DATA[kind]}
    assert dump(kind, loaded) == path.read_text(encoding="utf-8")


@pytest.mark.parametrize("kind", sorted(KIND_NAMES))
def test_format_is_the_first_key_and_the_text_parses(kind: str):
    text = dump(kind, DATA[kind])
    assert text.startswith("format = 1\n")
    assert text.endswith("\n") and not text.endswith("\n\n")
    assert tomllib.loads(text) == {"format": 1, **DATA[kind]}
    assert dump(kind, DATA[kind]) == dump(kind, copy.deepcopy(DATA[kind]))


def test_the_order_of_keys_is_the_order_of_the_table_not_of_the_data():
    data = dict(reversed(list(DATA["gate-seal"].items())))
    assert dump("gate-seal", data) == dump("gate-seal", DATA["gate-seal"])


def test_a_file_without_format_is_refused_with_a_hint(tmp_path: Path):
    path = tmp_path / "old.toml"
    path.write_text('unit = "x"\n', encoding="utf-8")
    with pytest.raises(ConfigurationError, match="no `format` key"):
        load(path, "mutation")


@pytest.mark.parametrize("number", ["2", "0", "true", '"1"'])
def test_another_format_number_is_refused(tmp_path: Path, number: str):
    path = written(tmp_path, "gate-seal")
    text = path.read_text(encoding="utf-8").replace("format = 1", f"format = {number}")
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ConfigurationError, match="format"):
        load(path, "gate-seal")


def test_an_unknown_key_is_refused_at_every_level(tmp_path: Path):
    top = {**DATA["gate-seal"], "colour": "red"}
    with pytest.raises(ConfigurationError, match="unknown key `colour`"):
        validate("gate-seal", top)
    nested = copy.deepcopy(DATA["mutation"])
    nested["mutant"][1]["colour"] = "red"
    with pytest.raises(ConfigurationError, match=r"mutant\[1\]: unknown key `colour`"):
        dump("mutation", nested)


def test_a_missing_required_key_is_refused_and_an_optional_one_is_left_out():
    data = {k: v for k, v in DATA["gate-seal"].items() if k != "items"}
    with pytest.raises(ConfigurationError, match="missing key `items`"):
        dump("gate-seal", data)
    bare = {k: v for k, v in DATA["gate-draw"].items() if k != "drawn"}
    assert "drawn" not in dump("gate-draw", bare)
    # a gate that is not sealed has no items, and a rating row needs no exception
    for kind, table, key in (("gate", "", "item"), ("gate-rating", "rating", "except")):
        data = dict(DATA[kind])
        if table:
            data[table] = [{k: v for k, v in data[table][0].items() if k != key}]
        else:
            del data[key]
        assert key not in dump(kind, data)


def test_an_exception_of_a_rating_is_a_table_inside_its_row():
    text = dump("gate-rating", DATA["gate-rating"])
    assert text.index("[[rating]]") < text.index("[[rating.except]]")
    row = dict(DATA["gate-rating"]["rating"][0])
    for change, message in (
        ({"verdict": "maybe"}, r"except\[0\].verdict: 'maybe' is not one of"),
        ({"line": 3}, "unknown key `line`"),
    ):
        row["except"] = [{**DATA["gate-rating"]["rating"][0]["except"][0], **change}]
        with pytest.raises(ConfigurationError, match=message):
            dump("gate-rating", {**DATA["gate-rating"], "rating": [row]})


@pytest.mark.parametrize(
    ("kind", "key", "value", "message"),
    [
        ("gate-seal", "items", "3", "must be an integer"),
        ("gate-seal", "items", True, "must be an integer"),
        ("gate-seal", "draw_sha256", 7, "must be a string"),
        ("gate-seal", "draw_sha256", "xyz", "does not match"),
        ("gate-seal", "sealed_at", "yesterday", "does not match"),
        ("gate-seal", "sealed_at", "2026-13-45T25:61:61Z", "not a date and time"),
        ("gate-seal", "sealed_at", "2026-02-30T10:00:00Z", "not a date and time"),
        ("gate-seal", "sealed_at", "2026-01-01T10:00:60Z", "not a date and time"),
        ("gate-proposals", "proposed_by", " ", "only white space"),
        ("mutation", "dirty", "no", "true or false"),
        ("mutation", "timeout_s", 120, "float"),
        ("mutation", "evaluations", "t.py", "array of strings"),
        ("mutation", "base", "abc", "does not match"),
        ("coding", "vocabulary", "coding/1", "is not one of"),
        ("coding-seal", "items", "", "must be an integer"),
        ("gate-draw", "probability", 1, "must be a float"),
        ("gate", "vocabulary", "gate/1", "is not one of"),
        ("gate-draw", "salt", "a" * 63, "does not match"),
    ],
)
def test_a_wrong_type_or_word_is_refused(kind, key, value, message):
    data = {**DATA[kind], key: value}
    with pytest.raises(ConfigurationError, match=message):
        dump(kind, data)


def test_white_space_alone_is_no_text_in_any_kind_and_in_a_nested_table():
    rating = copy.deepcopy(DATA["gate-rating"])
    rating["rating"][0]["reason"] = "   "
    with pytest.raises(ConfigurationError, match=r"rating\[0\]\.reason.*white space"):
        dump("gate-rating", rating)
    verdicts = copy.deepcopy(DATA["gate-verdicts"])
    verdicts["verdict"][0]["reason"] = "\n"
    with pytest.raises(ConfigurationError, match="white space"):
        dump("gate-verdicts", verdicts)
    categories = copy.deepcopy(DATA["coding-categories"])
    categories["category"][0]["cause"] = " "
    with pytest.raises(ConfigurationError, match="white space"):
        dump("coding-categories", categories)


def test_parse_time_accepts_the_calendar_only():
    assert parse_time("2026-02-28T23:59:59Z").isoformat() == "2026-02-28T23:59:59+00:00"
    assert parse_time("2024-02-29T00:00:00Z") is not None
    assert parse_time("2026-02-29T00:00:00Z") is None
    assert parse_time("2026-13-45T25:61:61Z") is None
    assert parse_time("2026-01-01 00:00:00") is None


def test_vocabulary_errors_inside_tables_name_the_place():
    data = copy.deepcopy(DATA["gate-rating"])
    data["rating"][0]["verdict"] = "fine"
    with pytest.raises(ConfigurationError, match=r"rating\[0\]\.verdict"):
        dump("gate-rating", data)
    data = copy.deepcopy(DATA["gate-rating"])
    data["rating"][0]["reason"] = "two\nlines"
    with pytest.raises(ConfigurationError, match="one line"):
        dump("gate-rating", data)


def test_blank_is_allowed_only_where_the_table_says_so():
    data = copy.deepcopy(DATA["coding-categories"])
    text = dump("coding-categories", data)  # the row of a tool failure holds blanks
    assert 'proposal = ""' in text and 'item = ""' in text
    for key in ("category", "reason", "run"):
        broken = copy.deepcopy(data)
        broken["category"][1][key] = ""
        with pytest.raises(ConfigurationError):
            dump("coding-categories", broken)
    rating = copy.deepcopy(DATA["coding-rating"])
    rating["rating"][0]["proposal"] = ""  # an item without a suggestion
    assert 'proposal = ""' in dump("coding-rating", rating)
    rating["rating"][0]["proposal"] = "unknown"  # no suggestion says unknown
    with pytest.raises(ConfigurationError, match="is not one of"):
        dump("coding-rating", rating)


def test_a_required_table_needs_an_entry_and_a_mutation_may_have_none():
    with pytest.raises(ConfigurationError, match="missing key `survivor`"):
        dump("gate", {**DATA["gate"], "survivor": []})
    empty = {**DATA["mutation"], "mutant": [], "planted": 0, "killed": 0}
    text = dump("mutation", empty)
    assert text.endswith("killed = 0\n") and "[[mutant]]" not in text


def test_strings_are_written_by_the_one_toml_string_writer():
    data = copy.deepcopy(DATA["coding-proposals"])
    text = 'tab\t quote" backslash\\ newline\n del\x7f umlä \U0001f600'
    data["proposal"][0]["reason"] = text
    assert (
        tomllib.loads(dump("coding-proposals", data))["proposal"][0]["reason"] == text
    )
    assert "\\u007f" in dump("coding-proposals", data)


def test_load_names_the_file_and_refuses_what_is_not_toml(tmp_path: Path):
    with pytest.raises(ConfigurationError, match="cannot read"):
        load(tmp_path / "missing.toml", "gate")
    path = tmp_path / "bad.toml"
    path.write_text("format = [", encoding="utf-8")
    with pytest.raises(ConfigurationError, match="not valid TOML"):
        load(path, "gate")
    path.write_bytes(b"\xff\xfe format = 1")
    with pytest.raises(ConfigurationError, match="cannot read the file"):
        load(path, "gate")
    with pytest.raises(ConfigurationError, match="unknown file kind"):
        dump("report", {})


def test_a_rater_may_answer_unknown_and_a_proposal_may_not_be_unknown():
    assert names(RATINGS) == (*names(VERDICTS), "unknown") and PLANT_PROBABILITY == 0.1
    for kind, table in (("gate-rating", "rating"), ("gate-verdicts", "verdict")):
        assert DATA[kind][table][0]["verdict"] == "unknown"
        dump(kind, DATA[kind])
        data = copy.deepcopy(DATA[kind])
        data[table][0]["proposal"] = "unknown"
        with pytest.raises(ConfigurationError, match="proposal.*is not one of"):
            dump(kind, data)
    for kind, table in (("gate-proposals", "proposal"), ("gate-draw", "drawn")):
        data = copy.deepcopy(DATA[kind])
        data[table][0]["verdict"] = "unknown"
        with pytest.raises(ConfigurationError, match="verdict.*is not one of"):
            dump(kind, data)


def test_a_proposals_file_may_carry_a_salt_after_format_and_hold_no_proposal(tmp_path):
    data = DATA["gate-proposals"]
    assert "salt" not in dump("gate-proposals", data)
    text = dump("gate-proposals", {**data, "salt": "a" * 64})
    assert text.startswith(f'format = 1\nsalt = "{"a" * 64}"\nproposed_by =')
    path = tmp_path / "proposals.toml"
    path.write_text(text, encoding="utf-8")
    assert load(path, "gate-proposals")["salt"] == "a" * 64
    with pytest.raises(ConfigurationError, match="salt"):
        validate("gate-proposals", {**data, "salt": "xyz"})
    assert "[[proposal]]" not in dump("gate-proposals", {**data, "proposal": []})


def test_no_file_stores_a_value_that_it_holds_a_second_time():
    def keys(kind, table=None):
        fields = FIELDS[kind]
        if table:
            (fields,) = [f.items for f in fields if f.key == table]
        return {f.key for f in fields}

    assert not {"key", "first_line"} & keys("gate", "survivor")
    # whether a mutant was drawn follows from its two proposals, and how many were drawn
    # is in no file outside sealed/
    assert not {"drawn", "followed"} & keys("gate-verdicts", "verdict")
    assert "drawn" not in keys("gate-seal") and "stage" not in keys("gate-rating")
    # what stays summarises another file, and `check` compares it with its source
    assert "items" in keys("gate-seal") and "items" in keys("coding-seal")
    # the code of a place stands once, not with each of its survivors
    assert "excerpt" in keys("gate", "place") - keys("gate", "survivor")
    # the coding asks no confidence and no question on the gap report
    assert not {"confidence", "gap_report", "stage"} & keys("coding-rating", "rating")
    assert "drawn" not in keys("coding-seal") | keys("coding", "item")


def test_the_vocabularies_are_the_ones_of_the_codebook_and_the_gate():
    from babregen.review.vocab import CODING_VOCABULARY, GATE_VOCABULARY

    assert names(CATEGORIES) == ("records", "generator", "evaluation")
    assert names(CODINGS) == (*names(CATEGORIES), "unknown")
    assert names(VERDICTS) == ("gap", "output", "equivalent")
    assert (CODING_VOCABULARY, GATE_VOCABULARY) == ("coding/2", "gate/3")
