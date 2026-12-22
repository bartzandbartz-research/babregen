# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of the file formats of the review (`babregen.review.formats`).

They bind to the public contract: the 13 kinds, a strict `load`, a byte-stable `dump`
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
from babregen.review.formats import FIELDS, FORMAT, parse_time, seconds, validate
from babregen.review.vocab import (
    CATEGORIES,
    CONFIDENCE,
    GAP_ANSWERS,
    PLANT_PROBABILITY,
    RATINGS,
    VERDICTS,
    names,
)

pytestmark = pytest.mark.regen

KIND_NAMES = {
    "coding",
    "proposal",
    "proposal-check",
    "coding-answers",
    "mutation",
    "gate",
    "gate-proposals",
    "gate-draw",
    "gate-seal",
    "gate-rating",
    "gate-verdicts",
}


def written(tmp_path: Path, kind: str, data: dict | None = None) -> Path:
    path = tmp_path / f"{kind}.toml"
    path.write_text(dump(kind, data or DATA[kind]), encoding="utf-8")
    return path


def test_the_eleven_kinds_are_pinned():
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
    deep = copy.deepcopy(DATA["proposal"])
    deep["group"][0]["quote"][0]["colour"] = "red"
    with pytest.raises(ConfigurationError, match="unknown key"):
        dump("proposal", deep)


def test_a_missing_required_key_is_refused_and_an_optional_one_is_left_out():
    data = {k: v for k, v in DATA["gate-seal"].items() if k != "survivors"}
    with pytest.raises(ConfigurationError, match="missing key `survivors`"):
        dump("gate-seal", data)
    bare = {k: v for k, v in DATA["gate-draw"].items() if k != "drawn"}
    assert "drawn" not in dump("gate-draw", bare)


@pytest.mark.parametrize(
    ("kind", "key", "value", "message"),
    [
        ("gate-seal", "survivors", "3", "must be an integer"),
        ("gate-seal", "survivors", True, "must be an integer"),
        ("gate-seal", "draw_sha256", 7, "must be a string"),
        ("gate-seal", "draw_sha256", "xyz", "does not match"),
        ("gate-seal", "sealed_at", "yesterday", "does not match"),
        ("gate-seal", "sealed_at", "2026-13-45T25:61:61Z", "not a date and time"),
        ("gate-seal", "sealed_at", "2026-02-30T10:00:00Z", "not a date and time"),
        ("gate-seal", "sealed_at", "2026-01-01T10:00:60Z", "not a date and time"),
        ("proposal-check", "comment", "  \t ", "only white space"),
        ("gate-proposals", "proposed_by", " ", "only white space"),
        ("mutation", "dirty", "no", "true or false"),
        ("mutation", "timeout_s", 120, "float"),
        ("mutation", "evaluations", "t.py", "array of strings"),
        ("mutation", "base", "abc", "does not match"),
        ("proposal-check", "category", "bad luck", "is not one of"),
        ("proposal-check", "comment", "", "must not be empty"),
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
    answers = copy.deepcopy(DATA["coding-answers"])
    answers["run"][0]["note"] = " "
    with pytest.raises(ConfigurationError, match="white space"):
        dump("coding-answers", answers)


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
    data = copy.deepcopy(DATA["coding-answers"])
    data["previous_sha256"] = ""
    data["run"][0].update(reason="", note="", gap_report="")
    load_text = dump("coding-answers", data)
    assert 'reason = ""' in load_text and 'gap_report = ""' in load_text
    for key in ("category", "confidence", "coder"):
        broken = copy.deepcopy(data)
        (broken if key == "coder" else broken["run"][0])[key] = ""
        with pytest.raises(ConfigurationError):
            dump("coding-answers", broken)


def test_a_required_table_needs_an_entry_and_a_mutation_may_have_none():
    with pytest.raises(ConfigurationError, match="missing key `survivor`"):
        dump("gate", {**DATA["gate"], "survivor": []})
    empty = {**DATA["mutation"], "mutant": [], "planted": 0, "killed": 0}
    text = dump("mutation", empty)
    assert text.endswith("killed = 0\n") and "[[mutant]]" not in text


def test_strings_are_written_by_the_one_toml_string_writer():
    data = copy.deepcopy(DATA["proposal"])
    data["reason"] = 'tab\t quote" backslash\\ newline\n del\x7f umlä \U0001f600'
    assert tomllib.loads(dump("proposal", data))["reason"] == data["reason"]
    assert "\\u007f" in dump("proposal", data)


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
    assert "survivors" in keys("gate-seal")
    assert "has_report" in keys("coding", "run")
    assert {"evaluations_failed", "evaluations_total"} <= keys("proposal")


def test_the_vocabularies_are_the_ones_of_the_codebook_and_the_gate():
    from babregen.review.vocab import CODING_VOCABULARY, GATE_VOCABULARY

    assert names(CATEGORIES) == (
        "missing knowledge",
        "ambiguous knowledge",
        "byte-level pinning",
        "generator error",
        "harness error",
    )
    assert names(VERDICTS) == ("gap", "output", "equivalent")
    assert names(CONFIDENCE) == ("high", "medium", "low")
    assert names(GAP_ANSWERS) == ("yes", "partly", "no")
    assert (CODING_VOCABULARY, GATE_VOCABULARY) == ("coding/1", "gate/2")


def test_the_seconds_of_a_step_are_the_later_stamp_minus_the_earlier():
    assert seconds("2026-01-31T09:30:00Z", "2026-01-31T09:31:05Z") == 65
    assert seconds("2026-01-31T09:31:05Z", "2026-01-31T09:30:00Z") == -65
    assert seconds("", "2026-01-31T09:30:00Z") is None
    assert seconds("2026-01-31T09:30:00Z", "2026-13-45T25:61:61Z") is None
