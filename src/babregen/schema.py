# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The JSON Schema of the three record kinds, derived from `babregen.spec.FIELDS`.

Editors that read a JSON Schema (Taplo, Even Better TOML) complete the keys of a record
and mark unknown keys, wrong types and values outside a vocabulary. The schema is not a
second description of the records: every property, type, required key, vocabulary and
description comes from `FIELDS`, and a test compares the committed files with the output
of `babregen help schema`. Only the keywords that draft-04 and draft-07 share are used:
``$schema``, ``title``, ``description``, ``type``, ``properties``, ``required``,
``additionalProperties``, ``items``, ``enum``, ``minLength``, ``minItems``,
``maxItems`` and ``minProperties``.
"""

from __future__ import annotations

import json

from babregen.spec import FIELDS, Field

__all__ = ["json_schema", "schema_text"]

DRAFT = "http://json-schema.org/draft-07/schema#"
PROSE = "prose: line breaks are folded"
_TITLES = {
    "architecture": "regen/architecture.toml of babregen",
    "unit": "regen/units/<stem>.toml of babregen",
    "decision": "regen/decisions/<id>.toml of babregen",
    "evidence": "regen/evidence/<id>.toml of babregen",
    "suggestion": "regen/suggestions/<id>.toml of babregen",
}


def _description(entry: Field) -> str:
    return f"{entry.doc} [{PROSE}]" if entry.prose else entry.doc


def _object(fields: tuple[Field, ...]) -> dict:
    """An object schema with exactly the properties `fields` and no other key."""
    schema: dict = {
        "type": "object",
        "properties": {entry.key: _property(entry) for entry in fields},
    }
    required = [entry.key for entry in fields if entry.required]
    if required:
        schema["required"] = required
    schema["additionalProperties"] = False
    return schema


def _property(entry: Field) -> dict:
    """The schema of one field."""
    match entry.kind:
        case "text":
            schema: dict = {"type": "string"}
            if entry.choices or entry.advised:
                schema["enum"] = list(entry.choices or entry.advised)
            elif entry.nonblank or (entry.required and not entry.empty):
                schema["minLength"] = 1
        case "texts":
            item: dict = {"type": "string"}
            if entry.nonblank:
                item["minLength"] = 1
            schema = {"type": "array", "items": item}
        case "pairs":
            schema = {
                "type": "array",
                "items": {
                    "type": "array",
                    "items": {"type": "string"},
                    "minItems": 2,
                    "maxItems": 2,
                },
            }
        case "date":
            return {"description": entry.doc}  # TOML dates are no JSON type
        case "table":
            schema = _object(entry.items)
        case "tables":
            schema = {"type": "array", "items": _object(entry.items)}
        case "map":
            schema = {
                "type": "object",
                "additionalProperties": {
                    "type": "array",
                    "items": {"type": "string"},
                },
            }
            if entry.required:
                schema["minProperties"] = 1
        case _:  # pragma: no cover - a new kind of Field needs a rule here
            raise ValueError(f"unknown field kind {entry.kind!r}")
    return {"description": _description(entry), **schema}


def json_schema(kind: str) -> dict:
    """The JSON Schema of one record kind, as a dict.

    Args:
        kind: ``"architecture"``, ``"unit"`` or ``"decision"``.

    Returns:
        dict: A draft-07 schema that uses only the keywords of the common subset of
            draft-04 and draft-07.

    Raises:
        KeyError: If `kind` is not a record kind.

    Examples:
        ```{python}
        from babregen.schema import json_schema

        schema = json_schema("decision")
        print(schema["required"])
        print(schema["properties"]["status"]["enum"])
        ```
    """
    return {
        "$schema": DRAFT,
        "title": _TITLES[kind],
        "description": f"One {kind} record, derived from babregen.spec.FIELDS.",
        **_object(FIELDS[kind]),
    }


def schema_text(kind: str) -> str:
    """The JSON text of the schema of `kind`: indent 2, a trailing newline, stable.

    Args:
        kind: ``"architecture"``, ``"unit"`` or ``"decision"``.

    Returns:
        str: The text that ``babregen help schema KIND`` prints and that the files below
            ``regen/schemas/`` hold.

    Raises:
        KeyError: If `kind` is not a record kind.

    Examples:
        ```{python}
        from babregen.schema import schema_text

        print(schema_text("architecture")[:60])
        ```
    """
    return json.dumps(json_schema(kind), indent=2, ensure_ascii=False) + "\n"
