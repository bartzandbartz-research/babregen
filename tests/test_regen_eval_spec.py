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
from babregen.spec import FIELDS, Field, SpecError, locate_name, resolve_unit, similar

pytestmark = pytest.mark.regen

ARCHITECTURE = "regen/architecture.toml"
UNIT = "regen/units/core.calc.toml"
DECISION = "regen/decisions/why-add.toml"
RECORD_FILES = {
    "architecture": ARCHITECTURE,
    "unit": UNIT,
    "decision": DECISION,
}


@pytest.fixture()
def root(tmp_path: Path) -> Path:
    return make_sample_repo(tmp_path / "demo")


def test_fields_describes_the_three_record_kinds():
    assert set(FIELDS) == {"architecture", "unit", "decision"}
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


def test_the_records_of_the_sample_repository_use_only_keys_of_fields(root: Path):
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
