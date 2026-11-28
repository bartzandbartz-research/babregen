# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of the unit babregen.schema (regen/units/schema.toml).

The schema is judged against the loader: a small validator for the subset of JSON Schema
that the schemas use (here, in the tests only) must accept every record that loads and
reject each mistake of key, type or vocabulary that the loader rejects.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import tomllib
from pathlib import Path

import pytest

from babregen import Finding, load_spec, make_sample_repo
from babregen.schema import json_schema, schema_text
from babregen.spec import FIELDS, SpecError

pytestmark = pytest.mark.regen

ROOT = Path(__file__).parent.parent
KINDS = ("architecture", "unit", "decision")
ALLOWED_KEYWORDS = {
    "$schema",
    "title",
    "description",
    "type",
    "properties",
    "required",
    "additionalProperties",
    "items",
    "enum",
    "minLength",
    "minItems",
    "maxItems",
    "minProperties",
}
TYPES = {
    "object": dict,
    "array": list,
    "string": str,
}
ARCHITECTURE = "regen/architecture.toml"
UNIT = "regen/units/core.calc.toml"
DECISION = "regen/decisions/why-add.toml"
FILES = {"architecture": ARCHITECTURE, "unit": UNIT, "decision": DECISION}


def validate(value: object, schema: dict, path: str = "$") -> list[str]:
    """The errors of `value` against the subset of JSON Schema that babregen uses."""
    errors: list[str] = []
    kind = schema.get("type")
    if kind is not None and not isinstance(value, TYPES[kind]):
        return [f"{path}: not {kind}"]
    if "enum" in schema and value not in schema["enum"]:
        errors.append(f"{path}: not in {schema['enum']}")
    if isinstance(value, str) and len(value) < schema.get("minLength", 0):
        errors.append(f"{path}: too short")
    if isinstance(value, list):
        if len(value) < schema.get("minItems", 0):
            errors.append(f"{path}: too few items")
        if len(value) > schema.get("maxItems", len(value)):
            errors.append(f"{path}: too many items")
        for index, item in enumerate(value):
            errors += validate(item, schema.get("items", {}), f"{path}[{index}]")
    if isinstance(value, dict):
        if len(value) < schema.get("minProperties", 0):
            errors.append(f"{path}: too few properties")
        for key in schema.get("required", []):
            if key not in value:
                errors.append(f"{path}: missing {key}")
        properties = schema.get("properties", {})
        extra = schema.get("additionalProperties", True)
        for key, item in value.items():
            if key in properties:
                errors += validate(item, properties[key], f"{path}.{key}")
            elif extra is False:
                errors.append(f"{path}: unknown key {key}")
            elif isinstance(extra, dict):
                errors += validate(item, extra, f"{path}.{key}")
    return errors


def keywords(schema: object, found: set[str], in_properties: bool = False) -> None:
    """Collect every schema keyword (not the names of properties) below `schema`."""
    if isinstance(schema, dict):
        for key, value in schema.items():
            if in_properties:  # the keys are property names, the values are schemas
                keywords(value, found)
                continue
            found.add(key)
            if key == "properties":
                keywords(value, found, in_properties=True)
            elif key in ("items", "additionalProperties"):
                keywords(value, found)


def fields_at(fields, schema: dict) -> None:
    """Every field of `fields` is a property of `schema`, and no other property exists."""
    assert list(schema["properties"]) == [f.key for f in fields]
    assert schema["additionalProperties"] is False
    for entry in fields:
        prop = schema["properties"][entry.key]
        if entry.kind == "table":
            fields_at(entry.items, prop)
        elif entry.kind == "tables":
            fields_at(entry.items, prop["items"])


@pytest.fixture()
def root(tmp_path: Path) -> Path:
    return make_sample_repo(tmp_path / "demo")


def test_a_schema_is_derived_for_each_record_kind():
    for kind in KINDS:
        schema = json_schema(kind)
        assert schema["$schema"] == "http://json-schema.org/draft-07/schema#"
        assert schema["type"] == "object" and schema["title"]
    with pytest.raises(KeyError):
        json_schema("run")


def test_the_properties_of_every_level_are_the_fields_of_fields():
    for kind in KINDS:
        fields_at(FIELDS[kind], json_schema(kind))


def test_required_enum_and_length_follow_fields():
    for kind in KINDS:
        schema = json_schema(kind)
        required = [f.key for f in FIELDS[kind] if f.required]
        assert schema.get("required", []) == required
    arch = json_schema("architecture")["properties"]
    assert arch["allowed"]["minProperties"] == 1
    assert "minLength" not in arch["source_dir"]  # an empty source_dir is the root
    assert arch["package"]["minLength"] == 1
    assert arch["known_cycles"]["items"]["minItems"] == 2
    assert arch["known_cycles"]["items"]["maxItems"] == 2
    unit = json_schema("unit")["properties"]
    assert unit["consumers"]["items"]["properties"]["kind"]["enum"] == [
        "code",
        "test",
        "doc",
        "external",
    ]
    decision = json_schema("decision")
    assert decision["properties"]["status"]["enum"] == [
        "active",
        "superseded",
        "expired",
    ]
    assert "type" not in decision["properties"]["date"]
    assert "required" not in json_schema("architecture")["properties"]["pace"]


def test_prose_fields_say_that_line_breaks_are_folded():
    unit = json_schema("unit")["properties"]
    assert "prose: line breaks are folded" in unit["summary"]["description"]
    scope = unit["intent"]["items"]["properties"]["scope"]
    assert "prose: line breaks are folded" in scope["description"]
    assert "prose" not in unit["public"]["description"]


def test_the_pace_of_a_unit_is_an_enum_of_the_paces():
    assert json_schema("unit")["properties"]["pace"]["enum"] == [
        "fast",
        "medium",
        "slow",
    ]


def test_only_the_keywords_of_the_common_subset_are_used():
    for kind in KINDS:
        found: set[str] = set()
        keywords(json_schema(kind), found)
        assert found <= ALLOWED_KEYWORDS, found - ALLOWED_KEYWORDS
        assert not any(word.startswith("x-") for word in found)


def test_the_schema_text_is_json_with_indent_2_and_a_trailing_newline():
    for kind in KINDS:
        text = schema_text(kind)
        assert text.endswith("}\n") and not text.endswith("\n\n")
        assert text == json.dumps(json.loads(text), indent=2, ensure_ascii=False) + "\n"
        assert text == schema_text(kind)


def test_the_committed_schemas_are_the_output_of_the_command(capsys):
    from babregen.cli import main

    for kind in KINDS:
        assert main(["schema", kind]) == 0
        printed = capsys.readouterr().out
        committed = (ROOT / "regen/schemas" / f"{kind}.schema.json").read_text("utf-8")
        assert printed == committed == schema_text(kind)


def records(root: Path):
    for kind, name in FILES.items():
        yield kind, tomllib.loads((root / name).read_text(encoding="utf-8"))


def test_the_schemas_accept_every_record_of_the_sample_repository_and_of_babregen(
    root: Path,
):
    schemas = {kind: json_schema(kind) for kind in KINDS}
    for kind, data in records(root):
        assert validate(data, schemas[kind]) == [], kind
    patterns = {
        "architecture": ["architecture.toml"],
        "unit": ["units/*.toml"],
        "decision": ["decisions/*.toml"],
    }
    seen = 0
    for kind, globs in patterns.items():
        for pattern in globs:
            for path in sorted((ROOT / "regen").glob(pattern)):
                data = tomllib.loads(path.read_text(encoding="utf-8"))
                assert validate(data, schemas[kind]) == [], path
                seen += 1
    assert seen > 15
    load_spec(ROOT)


MISTAKES = [
    (
        "an unknown key",
        ARCHITECTURE,
        'package = "samplepkg"',
        'package = "samplepkg"\nrisk = 1',
    ),
    (
        "an unknown key in [pace]",
        ARCHITECTURE,
        'fast = "evals"',
        'fast = "evals"\nrisk = "x"',
    ),
    ("an unknown key in a unit", UNIT, 'pace = "fast"', 'pace = "fast"\nrisk = 1'),
    ("an unknown key in an item", UNIT, 'id = "C-1"', 'id = "C-1"\nrisk = 1'),
    ("an unknown key in a consumer", UNIT, 'kind = "code"', 'kind = "code"\nrisk = 1'),
    (
        "an unknown key in a decision",
        DECISION,
        'status = "active"',
        'status = "active"\nrisk = 1',
    ),
    ("a string for a list", UNIT, 'public = ["add"]', 'public = "add"'),
    ("a number in a list", UNIT, 'evaluations = ["test_add"]', "evaluations = [1]"),
    ("a number for a string", UNIT, 'summary = "Adds numbers."', "summary = 5"),
    ("a list for a table", ARCHITECTURE, 'package = "samplepkg"', 'package = ["x"]'),
    ("a bad pair", ARCHITECTURE, "known_cycles = []", 'known_cycles = [["a"]]'),
    (
        "a consumer kind outside its vocabulary",
        UNIT,
        'kind = "code"',
        'kind = "script"',
    ),
    (
        "a status outside its vocabulary",
        DECISION,
        'status = "active"',
        'status = "dead"',
    ),
    ("a missing summary", UNIT, 'summary = "Adds numbers."\n', ""),
    ("a missing package", ARCHITECTURE, 'package = "samplepkg"\n', ""),
    ("a missing reason", UNIT, 'reason = "arithmetic"\n', ""),
    ("a missing driver", DECISION, 'driver = "a user asked"\n', ""),
    (
        "an empty required string",
        DECISION,
        'approved_by = "tester"',
        'approved_by = ""',
    ),
    ("a consumer without a kind", UNIT, 'kind = "code"\n', ""),
]


@pytest.mark.parametrize(("what", "name", "old", "new"), MISTAKES)
def test_the_schemas_reject_what_the_loader_rejects(root: Path, what, name, old, new):
    path = root / name
    path.write_text(
        path.read_text(encoding="utf-8").replace(old, new, 1), encoding="utf-8"
    )
    with pytest.raises(SpecError):
        load_spec(root)
    kind = next(k for k, v in FILES.items() if v == name)
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    assert validate(data, json_schema(kind)) != [], what


def test_the_taplo_configuration_maps_the_three_globs():
    config = tomllib.loads((ROOT / ".taplo.toml").read_text(encoding="utf-8"))
    rules = {tuple(rule["include"]): rule["schema"]["path"] for rule in config["rule"]}
    assert rules == {
        ("regen/architecture.toml",): "regen/schemas/architecture.schema.json",
        ("regen/units/*.toml",): "regen/schemas/unit.schema.json",
        ("regen/decisions/*.toml",): "regen/schemas/decision.schema.json",
    }
    assert all((ROOT / path).is_file() for path in rules.values())


def matchers() -> list[dict]:
    tasks = json.loads((ROOT / ".vscode/tasks.json").read_text(encoding="utf-8"))
    (task,) = [t for t in tasks["tasks"] if t["label"] == "babregen check"]
    return task["problemMatcher"]


def test_the_problem_matcher_matches_the_finding_line_with_and_without_a_line():
    with_line, without = (m["pattern"] for m in matchers())
    a = Finding("error", "EVAL03", "regen/units/u.toml", 12, "evaluation 'x' not found")
    b = Finding(
        "warning", "COMPACT06", "regen/decisions/d.toml", None, "no item cites it"
    )
    hit = re.match(with_line["regexp"], a.format())
    assert hit is not None
    assert hit[with_line["file"]] == "regen/units/u.toml"
    assert hit[with_line["line"]] == "12"
    assert hit[with_line["severity"]] == "error" and hit[with_line["code"]] == "EVAL03"
    assert hit[with_line["message"]] == "evaluation 'x' not found"
    hit = re.match(without["regexp"], b.format())
    assert hit is not None
    assert hit[without["file"]] == "regen/decisions/d.toml"
    assert hit[without["severity"]] == "warning" and hit[without["code"]] == "COMPACT06"
    # Each line is read by one matcher only.
    assert re.match(without["regexp"], a.format()) is None
    assert re.match(with_line["regexp"], b.format()) is None
    assert (
        re.match(with_line["regexp"], "regen check: 8 units, 0 errors, 0 warnings")
        is None
    )


def snippets() -> dict[str, dict]:
    path = ROOT / ".vscode/regen.code-snippets"
    return json.loads(path.read_text(encoding="utf-8"))


def fill(body: list[str]) -> str:
    """The snippet with every placeholder replaced by its default (or its first choice)."""
    text = "\n".join(body) + "\n"
    text = re.sub(r"\$\{\d+\|([^,}|]+)[^}|]*\|\}", r"\1", text)
    text = re.sub(r"\$\{\d+:([^}]*)\}", r"\1", text)
    return re.sub(r"\$\{\d+\}|\$\d+", "", text)


def test_every_snippet_loads_with_the_strict_loader_once_filled(root: Path):
    found = snippets()
    assert len(found) == 4
    for name, snippet in found.items():
        text = fill(snippet["body"])
        assert "\\\n" not in text, name  # no backslash at a line end
        copy = root.parent / "copy" / re.sub(r"\W", "", name)
        shutil.copytree(root, copy)
        if "intent" in name or "consumer" in name:
            target = copy / UNIT
            target.write_text(
                target.read_text(encoding="utf-8") + "\n" + text, encoding="utf-8"
            )
        elif "alternative" in name:
            target = copy / DECISION
            target.write_text(
                target.read_text(encoding="utf-8") + "\n" + text, encoding="utf-8"
            )
        else:
            (copy / "regen/decisions/new-one.toml").write_text(text, encoding="utf-8")
        spec = load_spec(copy)
        if "intent" in name:
            assert [i.id for i in spec.units["samplepkg.core.calc"].intent][
                -1
            ] == "ABC-1"
        if "decision record" in name:
            assert spec.decisions["new-one"].status == "active"


@pytest.mark.skipif(shutil.which("taplo") is None, reason="taplo is not installed")
def test_taplo_lint_accepts_the_records_when_taplo_is_installed():
    done = subprocess.run(
        ["taplo", "lint", "regen/architecture.toml", "regen/units/*.toml"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
