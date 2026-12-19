# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of the unit babregen.spec (regen/units/spec.toml).

They bind to the public contract of the loaders and of `FIELDS` and build every repository
with `babregen.make_sample_repo`. The unit tests of the loaders are in `tests/test_spec.py`.
"""

from __future__ import annotations

import tomllib
from pathlib import Path

import pytest

from babregen import load_spec, make_sample_repo
from babregen.spec import (
    FIELDS,
    Field,
    SpecError,
    has_line_break,
    locate,
    locate_name,
    resolve_unit,
    similar,
)

pytestmark = pytest.mark.regen

ARCHITECTURE = "regen/architecture.toml"
UNIT = "regen/units/core.calc.toml"
DECISION = "regen/decisions/why-add.toml"
EVIDENCE = "regen/evidence/seen.toml"
SUGGESTION = "regen/suggestions/draft.toml"
RECORD_FILES = {
    "architecture": ARCHITECTURE,
    "unit": UNIT,
    "decision": DECISION,
    "evidence": EVIDENCE,
    "suggestion": SUGGESTION,
}
# The sample repository has no evidence record: the tests that walk the kinds write this one.
SEEN = (
    'unit = "samplepkg.core.calc"\nintent = "C-1"\ndate = 2026-12-18\n'
    'origin = "a report of a user"\nstatement = "add(2, True) returned 3."\n'
)


@pytest.fixture()
def root(tmp_path: Path) -> Path:
    return make_sample_repo(tmp_path / "demo")


SUGGESTED = (
    'unit = "samplepkg.core.calc"\ndate = 2026-12-18\norigin = "a local model"\n'
    'scope = "add"\ninvariant = "add(x, 0) == x"\nreason = "zero is the identity"\n'
)


def test_fields_describes_the_three_record_kinds():
    # the name is kept, because the record of the unit names it: there are five kinds
    assert set(FIELDS) == {"architecture", "unit", "decision", "evidence", "suggestion"}
    for fields in FIELDS.values():
        assert fields and all(isinstance(field, Field) for field in fields)
        keys = [field.key for field in fields]
        assert len(keys) == len(set(keys))


def keys_of(fields, data: dict) -> None:
    """Every key of `data` is a field, and so is every key of every table in it."""
    declared = {field.key: field for field in fields}
    for key, value in data.items():
        field = declared.get(key)
        if field is None:
            continue  # a free key of a map, such as the subpackages of [allowed]
        if field.kind == "table":
            keys_of(field.items, value)
        elif field.kind == "tables":
            for item in value:
                keys_of(field.items, item)


def seen(root: Path) -> None:
    (root / EVIDENCE).parent.mkdir(exist_ok=True)
    (root / EVIDENCE).write_text(SEEN, encoding="utf-8")
    (root / SUGGESTION).parent.mkdir(exist_ok=True)
    (root / SUGGESTION).write_text(SUGGESTED, encoding="utf-8")


def test_the_records_of_the_sample_repository_use_only_keys_of_fields(root: Path):
    seen(root)
    for kind, name in RECORD_FILES.items():
        data = tomllib.loads((root / name).read_text(encoding="utf-8"))
        assert set(data) <= {field.key for field in FIELDS[kind]}, kind
        keys_of(FIELDS[kind], data)
    load_spec(root)


UNKNOWN = [
    (ARCHITECTURE, 'package = "samplepkg"', 'package = "samplepkg"\nrisk = 1'),
    (ARCHITECTURE, 'fast = "evals"', 'fast = "evals"\nrisk = "x"'),
    (UNIT, 'pace = "fast"', 'pace = "fast"\nrisk = 1'),
    (UNIT, 'id = "C-1"', 'id = "C-1"\nrisk = 1'),
    (UNIT, 'kind = "code"', 'kind = "code"\nrisk = 1'),
    (DECISION, 'status = "active"', 'status = "active"\nrisk = 1'),
    (
        DECISION,
        "review_after = 2099-01-01",
        'review_after = 2099-01-01\n\n[[alternatives]]\noption = "o"\nrisk = 1',
    ),
]


@pytest.mark.parametrize(("name", "old", "new"), UNKNOWN)
def test_a_key_outside_fields_is_an_unknown_key_at_every_level(
    root: Path, name: str, old: str, new: str
):
    path = root / name
    path.write_text(
        path.read_text(encoding="utf-8").replace(old, new, 1), encoding="utf-8"
    )
    with pytest.raises(SpecError, match="unknown key 'risk'"):
        load_spec(root)


def required_cases():
    for kind, fields in FIELDS.items():
        for field in fields:
            if field.required:
                yield kind, field.key


@pytest.mark.parametrize(("kind", "key"), list(required_cases()))
def test_a_required_field_that_is_missing_is_an_error(root: Path, kind: str, key: str):
    seen(root)
    name = RECORD_FILES[kind]
    path = root / name
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    head = [line for line in lines if not line.startswith(f"{key} =")]
    if key == "allowed":
        head = [
            line
            for line in lines
            if not line.startswith(('"__init__"', "core = ", "app = ", "[allowed]"))
        ]
    path.write_text("".join(head), encoding="utf-8")
    with pytest.raises(
        SpecError, match=rf"missing required (key '{key}'|table \[{key}\])"
    ):
        load_spec(root)


@pytest.mark.parametrize(
    ("name", "old", "new"),
    [
        (UNIT, 'kind = "code"', 'kind = "script"'),
        (DECISION, 'status = "active"', 'status = "dead"'),
    ],
)
def test_a_value_outside_a_vocabulary_is_an_error(root: Path, name, old, new):
    path = root / name
    path.write_text(
        path.read_text(encoding="utf-8").replace(old, new), encoding="utf-8"
    )
    with pytest.raises(SpecError, match="expected one of"):
        load_spec(root)


def test_the_vocabularies_of_fields_are_the_vocabularies_of_the_loaders():
    by_key = {
        (kind, field.key): field for kind, fields in FIELDS.items() for field in fields
    }
    assert by_key["decision", "status"].choices == ("active", "superseded", "expired")
    consumers = next(f for f in FIELDS["unit"] if f.key == "consumers")
    kind = next(f for f in consumers.items if f.key == "kind")
    assert kind.choices == ("code", "test", "doc", "external")


def test_similar_gives_the_one_close_name_or_none():
    assert similar("pase", ["pace", "public", "summary"]) == "pace"
    assert similar("pace", ["pace", "public"]) is None  # never the word itself
    assert similar("risk", ["pace", "public", "summary"]) is None
    assert similar("test_ad", {"test_add", "test_sub"}) == "test_add"
    assert similar("x", []) is None
    assert similar("pase", ["pace", "pale"]) == similar("pase", ["pale", "pace"])


def test_an_unknown_key_that_is_close_to_a_key_suggests_it(root: Path):
    path = root / UNIT
    path.write_text(
        path.read_text(encoding="utf-8").replace('pace = "fast"', 'pase = "fast"'),
        encoding="utf-8",
    )
    with pytest.raises(SpecError) as caught:
        load_spec(root)
    assert caught.value.suggestion == "pace"
    assert str(caught.value).endswith("; a similar name exists: 'pace'")
    assert "unknown key 'pase'" in str(caught.value)
    path.write_text(
        path.read_text(encoding="utf-8")
        .replace("pase = ", "pace = ")
        .replace('kind = "code"', 'knd = "code"'),
        encoding="utf-8",
    )
    with pytest.raises(SpecError) as caught:
        load_spec(root)
    assert caught.value.suggestion == "kind"


@pytest.mark.parametrize(
    ("name", "old", "new"),
    [
        (UNIT, 'pace = "fast"', 'pace = "fast"\nrisk = "low"'),
        (UNIT, 'id = "C-1"', 'id = "C-1"\nstatement = "x"'),
        (DECISION, 'status = "active"', 'status = "active"\norigin = "human"'),
    ],
)
def test_a_removed_key_gets_no_suggestion(root: Path, name, old, new):
    path = root / name
    path.write_text(
        path.read_text(encoding="utf-8").replace(old, new), encoding="utf-8"
    )
    with pytest.raises(SpecError) as caught:
        load_spec(root)
    assert caught.value.suggestion is None
    assert "similar" not in str(caught.value)


def test_an_unknown_unit_suggests_a_close_unit(root: Path):
    spec = load_spec(root)
    with pytest.raises(SpecError) as caught:
        resolve_unit(spec, "core.calk")
    assert caught.value.suggestion == "core.calc"
    assert str(caught.value).endswith("; a similar name exists: 'core.calc'")
    with pytest.raises(SpecError) as caught:
        resolve_unit(spec, "nothing")
    assert caught.value.suggestion is None


def test_locate_name_finds_the_line_of_a_name_in_an_array(root: Path):
    path = root / UNIT
    path.write_text(
        path.read_text(encoding="utf-8").replace(
            'evaluations = ["test_add"]',
            'evaluations = [\n    "test_add",\n    "test_sub",  # later\n]',
        ),
        encoding="utf-8",
    )
    lines = path.read_text(encoding="utf-8").splitlines()
    sub = next(n for n, line in enumerate(lines, 1) if '"test_sub"' in line)
    assert locate_name(path, "evaluations", "test_sub", item_id="C-1") == sub
    assert locate_name(path, "evaluations", "test_add", item_id="C-1") == sub - 1
    assert locate_name(path, "evaluations", "test_none", item_id="C-1") == sub - 2
    assert locate_name(path, "decisions", "why-add", item_id="C-1") == sub + 2
    assert locate_name(path, "public", "add") == 3  # the top level, not the item
    assert locate_name(path, "evaluations", "test_add", item_id="C-9") is None
    assert locate_name(path, "nothing", "add") is None


def test_crlf_cr_and_lf_fold_alike(root: Path):
    for newline in ("\r\n", "\r", "\n"):
        path = root / UNIT
        text = path.read_text(encoding="utf-8")
        head = text.split("\n", 1)[1]
        path.write_bytes(
            f'summary = "Adds\\{"r" if newline == chr(13) else "n"}numbers."\n{head}'.encode()
            if newline != "\r\n"
            else f'summary = "Adds\\r\\nnumbers."\n{head}'.encode()
        )
        assert load_spec(root).units["samplepkg.core.calc"].summary == "Adds numbers."


def test_unicode_line_separators_are_no_line_break(root: Path):
    path = root / UNIT
    text = path.read_text(encoding="utf-8")
    path.write_text(
        text.replace('summary = "Adds numbers."', 'summary = "Adds numbers\u0085."'),
        encoding="utf-8",
    )
    unit = load_spec(root).units["samplepkg.core.calc"]
    assert unit.summary == "Adds numbers\u0085."
    assert not has_line_break("a b\u0085c") and has_line_break("a\rb")


def test_a_line_break_in_a_subpackage_key_is_an_error(root: Path):
    path = root / ARCHITECTURE
    path.write_text(
        path.read_text(encoding="utf-8").replace("\ncore = []", '\n"co\\nre" = []'),
        encoding="utf-8",
    )
    with pytest.raises(SpecError, match="line break") as caught:
        load_spec(root)
    assert caught.value.line is not None  # the table it is in, when the key has no text


@pytest.mark.parametrize(
    ("name", "old", "new", "key"),
    [
        (UNIT, 'summary = "Adds numbers."', 'summary = "  "', "summary"),
        (UNIT, 'id = "C-1"', 'id = " "', "id"),
        (UNIT, 'ref = "docs/guide.qmd"', 'ref = ""', "ref"),
        (DECISION, 'approved_by = "tester"', 'approved_by = "\\t"', "approved_by"),
        (ARCHITECTURE, 'package = "samplepkg"', 'package = " "', "package"),
    ],
)
def test_a_required_text_that_is_blank_is_an_error_at_the_line_of_the_key(
    root: Path, name, old, new, key
):
    path = root / name
    path.write_text(
        path.read_text(encoding="utf-8").replace(old, new), encoding="utf-8"
    )
    with pytest.raises(SpecError, match=f"key '{key}' .* is empty") as caught:
        load_spec(root)
    lines = path.read_text(encoding="utf-8").splitlines()
    assert lines[caught.value.line - 1].lstrip().startswith(key)
    assert "missing" not in str(caught.value)


@pytest.mark.parametrize(
    ("name", "old", "new"),
    [
        (ARCHITECTURE, 'conventions = ["be nice"]', 'conventions = ["  ", "ok"]'),
        (ARCHITECTURE, 'open_choices = ["helper names"]', 'open_choices = [""]'),
        (DECISION, 'assumes = ["integers only"]', 'assumes = ["ok", " "]'),
        (ARCHITECTURE, 'fast = "evals"', 'fast = ""'),
        (ARCHITECTURE, 'slow = "review"', 'slow = "  "'),
    ],
)
def test_an_empty_prose_entry_or_pace_policy_is_an_error(root: Path, name, old, new):
    path = root / name
    path.write_text(
        path.read_text(encoding="utf-8").replace(old, new), encoding="utf-8"
    )
    with pytest.raises(SpecError, match="empty") as caught:
        load_spec(root)
    assert caught.value.line is not None


def test_a_syntax_error_has_a_detail_without_the_path_and_a_line(root: Path):
    path = root / UNIT
    path.write_text("summary = 'x'\nüber = 1\n", encoding="utf-8")
    with pytest.raises(SpecError) as caught:
        load_spec(root)
    error = caught.value
    assert error.path == path.resolve() and error.line == 2
    assert (
        error.detail.startswith("invalid TOML (")
        and str(path.resolve()) not in error.detail
    )
    assert str(error) == f"{path.resolve()}: {error.detail}"


def test_a_non_utf8_file_has_a_detail_without_the_path(root: Path):
    path = root / UNIT
    path.write_bytes(b'summary = "\xff"\n')
    with pytest.raises(SpecError) as caught:
        load_spec(root)
    error = caught.value
    assert error.detail.startswith("not UTF-8 text (") and str(path) not in error.detail
    assert error.path == path.resolve() and error.line is None


def test_locate_name_ignores_a_name_in_a_comment_and_a_bracket_in_a_string(root: Path):
    path = root / UNIT
    path.write_text(
        path.read_text(encoding="utf-8").replace(
            'evaluations = ["test_add"]',
            'evaluations = [\n    # "test_x" is gone\n    "a]b",  # was "test_x"\n    "test_x",\n]',
        ),
        encoding="utf-8",
    )
    lines = path.read_text(encoding="utf-8").splitlines()
    last = next(n for n, line in enumerate(lines, 1) if line.strip() == '"test_x",')
    assert locate_name(path, "evaluations", "test_x", item_id="C-1") == last
    assert locate_name(path, "decisions", "why-add", item_id="C-1") == last + 2


def test_a_nested_array_row_is_no_table_header(root: Path):
    path = root / ARCHITECTURE
    path.write_text(
        path.read_text(encoding="utf-8").replace(
            "known_cycles = []", 'known_cycles = [\n    ["a", "b"],\n    ["c", "d"]\n]'
        ),
        encoding="utf-8",
    )
    assert load_spec(root).architecture.known_cycles == (("a", "b"), ("c", "d"))
    lines = path.read_text(encoding="utf-8").splitlines()
    assert locate(path, "doc_globs") == 1 + next(
        n for n, line in enumerate(lines) if line.startswith("doc_globs")
    )
    assert locate_name(path, "decisions", "x") is not None
    assert locate_name(path, "doc_globs", "docs/*.qmd") is not None


def test_a_prose_line_starting_with_a_bracket_is_no_table_header(root: Path):
    path = root / UNIT
    path.write_text(
        path.read_text(encoding="utf-8").replace(
            'summary = "Adds numbers."',
            'summary = """\n[not a header]\n[[nor this]]\nsummary = nope"""',
        ),
        encoding="utf-8",
    )
    assert load_spec(root).units["samplepkg.core.calc"].summary == (
        "[not a header] [[nor this]] summary = nope"
    )
    assert locate(path, "public", top_level=True) is not None
    assert locate(path, "summary", top_level=True) == 1
    assert locate_name(path, "public", "add") is not None


def test_a_header_needs_the_name_and_the_end_of_the_line(root: Path):
    path = root / UNIT
    path.write_text(
        path.read_text(encoding="utf-8") + "\n[[extra]] x = 1\n[more]  # a comment\n",
        encoding="utf-8",
    )
    lines = path.read_text(encoding="utf-8").splitlines()
    assert locate(path, "extra") is None  # not a header: something follows it
    assert locate(path, "more") == len(lines)  # a comment after a header is fine
    assert locate_name(path, "public", "add") == 3


# --- SPC-9: evidence records -------------------------------------------------------------


def test_an_evidence_record_is_loaded_with_its_defaults_and_by_its_file_name(root):
    """SPC-9: a record below regen/evidence/ is part of the spec, under its file name."""
    from datetime import date

    assert load_spec(root).evidence == {}  # the directory may be missing
    seen(root)
    record = load_spec(root).evidence["seen"]
    assert (record.id, record.unit, record.intent) == (
        "seen",
        "samplepkg.core.calc",
        "C-1",
    )
    assert record.date == date(2026, 12, 18)
    assert (record.status, record.review_after, record.became) == ("observed", None, "")
    assert record.source == root / EVIDENCE


@pytest.mark.parametrize(
    ("line", "word"),
    [
        ('status = "seen"\n', "status"),
        ('weight = "high"\n', "weight"),
        ("review_after = 5\n", "review_after"),
    ],
)
def test_an_evidence_record_outside_the_schema_is_an_error(root, line, word):
    """SPC-9: an unknown status, an unknown key and a wrong type stop the load."""
    seen(root)
    (root / EVIDENCE).write_text(SEEN + line, encoding="utf-8")
    with pytest.raises(SpecError) as caught:
        load_spec(root)
    assert word in str(caught.value) and "evidence record" in str(caught.value)


def test_an_evidence_record_may_name_no_intent_item(root):
    """SPC-9: a record without the key intent loads with an empty intent, and a blank
    intent is an error."""
    seen(root)
    text = "".join(
        line for line in SEEN.splitlines(keepends=True) if not line.startswith("intent")
    )
    assert text != SEEN
    (root / EVIDENCE).write_text(text, encoding="utf-8")
    assert load_spec(root).evidence["seen"].intent == ""
    (root / EVIDENCE).write_text(text + 'intent = " "\n', encoding="utf-8")
    with pytest.raises(SpecError) as caught:
        load_spec(root)
    assert "intent" in str(caught.value)


def test_an_evidence_record_holds_its_signal_and_its_settlement(root):
    """SPC-11: the keys signal, settled and reason are optional, load with empty values
    when they are missing, and a blank signal and a wrong type are an error."""
    from datetime import date

    seen(root)
    record = load_spec(root).evidence["seen"]
    assert (record.signal, record.settled, record.reason) == ("", None, "")
    (root / EVIDENCE).write_text(
        SEEN + 'signal = "run:0123"\nstatus = "dismissed"\nsettled = 2026-12-20\n'
        'reason = """\nno promise\nof the unit"""\n',
        encoding="utf-8",
    )
    record = load_spec(root).evidence["seen"]
    assert (record.signal, record.settled, record.reason) == (
        "run:0123",
        date(2026, 12, 20),
        "no promise of the unit",
    )
    for line, word in (('signal = " "\n', "signal"), ('settled = "soon"\n', "settled")):
        (root / EVIDENCE).write_text(SEEN + line, encoding="utf-8")
        with pytest.raises(SpecError) as caught:
            load_spec(root)
        assert word in str(caught.value)


# --- SPC-10: suggestion records ------------------------------------------------------------


def test_a_suggestion_record_is_loaded_with_its_defaults_and_by_its_file_name(root):
    """SPC-10: a record below regen/suggestions/ is part of the spec, under its file name."""
    from datetime import date

    assert load_spec(root).suggestions == {}  # the directory may be missing
    seen(root)
    record = load_spec(root).suggestions["draft"]
    assert (record.id, record.unit, record.date) == (
        "draft",
        "samplepkg.core.calc",
        date(2026, 12, 18),
    )
    assert (record.scope, record.invariant, record.reason) == (
        "add",
        "add(x, 0) == x",
        "zero is the identity",
    )
    assert (record.status, record.became) == ("suggested", "")
    assert record.source == root / SUGGESTION


@pytest.mark.parametrize(
    ("line", "word"),
    [('status = "open"\n', "status"), ('weight = "high"\n', "weight")],
)
def test_a_suggestion_record_outside_the_schema_is_an_error(root, line, word):
    """SPC-10: an unknown status and an unknown key stop the load."""
    seen(root)
    (root / SUGGESTION).write_text(SUGGESTED + line, encoding="utf-8")
    with pytest.raises(SpecError) as caught:
        load_spec(root)
    assert word in str(caught.value) and "suggestion record" in str(caught.value)
