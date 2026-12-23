# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The file formats of the review: one table, a strict loader and a byte-stable writer.

`FIELDS` describes every file kind (key, type, required, vocabulary). `load` reads a
file against it and refuses a missing or unknown ``format``, an unknown key, a wrong
type or a word outside the vocabulary. `dump` writes the file again: ``format`` first,
then the scalar keys in the order of the table, then the arrays of tables. The same bytes
come out for the same data, so a file can be hashed and rebuilt. The pages export their
answers through the same table (see `babregen.review.page`).
"""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from babregen._tools import ConfigurationError
from babregen.review import vocab
from babregen.spec import toml_string

__all__ = [
    "FIELDS",
    "FORMAT",
    "KINDS",
    "Field",
    "dump",
    "load",
    "parse_time",
    "validate",
]

FORMAT = 1
"""The number of the format every review file starts with, as ``format = 1``."""

_SHA = r"[0-9a-f]{64}"
_COMMIT = r"[0-9a-f]{40}"
_TIME = r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ"
_TIME_FORMAT = "%Y-%m-%dT%H:%M:%SZ"


def parse_time(stamp: str) -> datetime | None:
    """The moment a time stamp of the files names, in UTC; ``None`` if it names none.

    The one parser of every time in the review files. A stamp has the shape
    ``2026-01-31T09:30:00Z`` and must also be a date of the calendar, so
    ``2026-13-45T25:61:61Z`` is ``None``.

    Args:
        stamp: The text of a time field.

    Returns:
        datetime | None: The moment, with the time zone UTC, or ``None``.

    Examples:
        ```{python}
        from babregen.review.formats import parse_time

        print(parse_time("2026-01-31T09:30:00Z"), parse_time("2026-13-45T25:61:61Z"))
        ```
    """
    try:
        return datetime.strptime(stamp, _TIME_FORMAT).replace(tzinfo=UTC)
    except ValueError:
        return None


@dataclass(frozen=True)
class Field:
    """One key of a file kind.

    Attributes:
        key (str): The TOML key.
        type (str): ``text``, ``int``, ``float``, ``bool``, ``texts`` (an array of
            strings) or ``table`` (an array of tables whose keys are `items`).
        required (bool): Whether the key must be present. A required ``table`` holds
            at least one entry.
        vocab (tuple[str, ...]): The allowed words of a ``text``; empty if any text
            is allowed.
        blank (bool): Whether the empty string is allowed. A ``text`` that is present
            is otherwise not empty, and none is only white space.
        oneline (bool): Whether a ``text`` must stay on one line.
        pattern (str): A regular expression the whole ``text`` must match (a hash, a
            time); empty if none.
        time (bool): Whether the ``text`` is a time stamp, which must also be a date of
            the calendar (see `parse_time`).
        items (tuple[Field, ...]): The keys of the tables of a ``table``.

    Examples:
        ```{python}
        from babregen.review.formats import FIELDS

        print([field.key for field in FIELDS["coding-seal"]])
        ```
    """

    key: str
    type: str
    required: bool = True
    vocab: tuple[str, ...] = ()
    blank: bool = False
    oneline: bool = False
    pattern: str = ""
    time: bool = False
    items: tuple[Field, ...] = ()


def _t(key: str, **kw: Any) -> Field:
    return Field(key, "text", **kw)


def _i(key: str, **kw: Any) -> Field:
    return Field(key, "int", **kw)


def _b(key: str, **kw: Any) -> Field:
    return Field(key, "bool", **kw)


def _table(key: str, items: tuple[Field, ...], required: bool = True) -> Field:
    return Field(key, "table", required, items=items)


def _sha(key: str, **kw: Any) -> Field:
    return _t(key, pattern=_SHA, **kw)


def _time(key: str, **kw: Any) -> Field:
    return _t(key, pattern=_TIME, time=True, **kw)


_FORMAT = _i("format")
_CATEGORY = vocab.names(vocab.CATEGORIES)
_CODING = vocab.names(vocab.CODINGS)
_VERDICT = vocab.names(vocab.VERDICTS)
_RATING = vocab.names(vocab.RATINGS)

_UNIT_ID_VERDICT = (_t("unit"), _t("id"), _t("verdict", vocab=_VERDICT))
_RUN_CATEGORY = (_t("run"), _t("category", vocab=_CATEGORY))

FIELDS: dict[str, tuple[Field, ...]] = {
    "coding": (
        _FORMAT,
        _t("babregen_version"),
        _time("created"),
        _t("vocabulary", vocab=(vocab.CODING_VOCABULARY,)),
        _table(
            "run",
            (
                _t("name"),
                _t("path"),
                _sha("run_sha256"),
                _t("protocol", vocab=vocab.PROTOCOLS),
                _t("unit"),
                _t("base", pattern=_COMMIT),
                _i("final_attempt", required=False),
                _t("pattern", blank=True),
                _t("tool_failure", required=False, oneline=True),
            ),
        ),
        _table(
            "pattern",
            (_t("id"), _t("unit"), _sha("sha256"), Field("failures", "texts")),
        ),
        _table(
            "item",
            (_t("id"), _t("pattern"), _b("suggested"), Field("runs", "texts")),
            required=False,
        ),
    ),
    "coding-proposals": (
        _FORMAT,
        _t("salt", pattern=_SHA, required=False),
        _t("proposed_by"),
        _table(
            "proposal",
            (
                *_RUN_CATEGORY,
                _t("cause", oneline=True),
                _t("reason"),
                _t("file", required=False, vocab=("bundle.md",)),
                _i("line", required=False),
                _i("end_line", required=False),
                _i("module_line", required=False),
                _i("module_end_line", required=False),
            ),
            required=False,
        ),
    ),
    "coding-draw": (
        _FORMAT,
        _t("salt", pattern=_SHA),
        _t("seed", pattern=_SHA),
        Field("probability", "float"),
        _table("drawn", _RUN_CATEGORY, required=False),
    ),
    "coding-seal": (
        _FORMAT,
        _time("sealed_at"),
        _sha("coding_sha256"),
        _i("items"),
        _sha("proposals_sha256"),
        _sha("planted_sha256"),
        _sha("draw_sha256"),
        _sha("page_sha256"),
    ),
    "coding-rating": (
        _FORMAT,
        _t("rater"),
        _sha("page_sha256"),
        _time("exported_at"),
        _table(
            "rating",
            (
                _t("item"),
                _t("category", vocab=_CODING),
                _t("reason", oneline=True),
                _time("shown_at"),
                _time("rated_at"),
                _t("proposal", blank=True, vocab=_CATEGORY),
            ),
        ),
    ),
    "coding-categories": (
        _FORMAT,
        _t("rater"),
        _time("written_at"),
        _table(
            "category",
            (
                _t("run"),
                _t("unit"),
                _t("pattern", blank=True),
                _t("item", blank=True),
                _t("category", vocab=(*_CODING, vocab.TOOL_FAILURE)),
                _t("reason"),
                _t("cause", blank=True),
                _t("proposal", blank=True, vocab=_CATEGORY),
                _t("honest", blank=True, vocab=_CATEGORY),
                _b("planted"),
            ),
        ),
    ),
    "mutation": (
        _FORMAT,
        _t("unit"),
        _t("module"),
        _sha("module_sha256"),
        _t("babregen_version"),
        _t("base", pattern=_COMMIT),
        _b("dirty"),
        _t("python"),
        _t("pytest"),
        _sha("packages_sha256"),
        Field("timeout_s", "float"),
        Field("evaluations", "texts"),
        _i("baseline_passed"),
        _i("planted"),
        _i("killed"),
        _table(
            "mutant",
            (
                _t("id"),
                _i("line"),
                _i("end_line"),
                _t("operator"),
                _t("original", blank=True),
                _t("mutated", blank=True),
                _t("diff"),
                _b("killed"),
                _t("detail", blank=True),
            ),
            required=False,
        ),
    ),
    "gate": (
        _FORMAT,
        _t("babregen_version"),
        _time("created"),
        _t("vocabulary", vocab=(vocab.GATE_VOCABULARY,)),
        _table(
            "report",
            (
                _t("path"),
                _sha("sha256"),
                _t("unit"),
                _t("base", pattern=_COMMIT),
                _i("planted"),
                _i("killed"),
            ),
        ),
        _table(
            "place",
            (_t("id"), _t("unit"), _i("line"), _i("end_line"), _t("excerpt")),
        ),
        _table(
            "survivor",
            (
                _t("unit"),
                _t("id"),
                _t("module"),
                _i("line"),
                _i("end_line"),
                _t("operator"),
                _t("original", blank=True),
                _t("mutated", blank=True),
                _t("diff"),
                _t("place"),
            ),
        ),
        _table(
            "item",
            (_t("id"), _t("unit"), _t("place"), Field("survivors", "texts")),
            required=False,
        ),
    ),
    "gate-proposals": (
        _FORMAT,
        _t("salt", pattern=_SHA, required=False),
        _t("proposed_by"),
        _table("proposal", (*_UNIT_ID_VERDICT, _t("reason")), required=False),
    ),
    "gate-draw": (
        _FORMAT,
        _t("salt", pattern=_SHA),
        _t("seed", pattern=_SHA),
        Field("probability", "float"),
        _table("drawn", _UNIT_ID_VERDICT, required=False),
    ),
    "gate-seal": (
        _FORMAT,
        _time("sealed_at"),
        _sha("gate_sha256"),
        _i("items"),
        _sha("proposals_sha256"),
        _sha("planted_sha256"),
        _sha("draw_sha256"),
        _sha("page_sha256"),
    ),
    "gate-rating": (
        _FORMAT,
        _t("rater"),
        _sha("page_sha256"),
        _time("exported_at"),
        _table(
            "rating",
            (
                _t("item"),
                _t("verdict", vocab=_RATING),
                _t("reason", oneline=True),
                _time("shown_at"),
                _time("rated_at"),
                _t("proposal", vocab=_VERDICT),
                _table(
                    "except",
                    (_t("unit"), _t("id"), _t("verdict", vocab=_RATING)),
                    required=False,
                ),
            ),
        ),
    ),
    "gate-verdicts": (
        _FORMAT,
        _t("rater"),
        _time("written_at"),
        _table(
            "verdict",
            (
                _t("unit"),
                _t("id"),
                _t("verdict", vocab=_RATING),
                _t("reason"),
                _t("proposal", vocab=_VERDICT),
                _t("honest", vocab=_VERDICT),
                _t("item"),
                _t("group", vocab=_RATING),
            ),
        ),
    ),
    "improve": (
        _FORMAT,
        _t("babregen_version"),
        _time("created"),
        _t("study"),
        _t("commit", pattern=_COMMIT),
        _table("input", (_t("path"), _sha("sha256"))),
        _table(
            "intent",
            (_t("unit"), _t("id"), _t("invariant"), _t("path")),
        ),
        _table(
            "mutant",
            (
                _t("unit"),
                _t("id"),
                _t("module"),
                _i("line"),
                _i("end_line"),
                _t("operator"),
                _t("original", blank=True),
                _t("mutated", blank=True),
                _t("diff"),
                _t("reason"),
            ),
            required=False,
        ),
        _table("rebuild", (_t("unit"), _t("run"), _t("path"), _sha("sha256")), False),
        _table(
            "failing",
            (
                _t("unit"),
                _t("evaluation"),
                _t("file"),
                _i("count"),
                _i("scored"),
                _t("text", blank=True),
                Field("runs", "texts"),
                Field("attempts", "texts"),
                Field("shows", "texts"),
                Field("intents", "texts"),
            ),
            required=False,
        ),
        _table("candidate", (_t("unit"), _t("run"), _t("path"), _sha("sha256")), False),
        _table(
            "item",
            (
                _t("id"),
                _t("unit"),
                _t("kind", vocab=vocab.SUGGESTIONS),
                _t("intent"),
                _t("path"),
                _t("function"),
                _t("code"),
                _t("reason"),
                Field("kills", "texts"),
                _i("passes"),
                _i("rebuilds"),
                Field("fails_on", "texts", required=False),
                Field("fails_with", "texts", required=False),
                Field("stale", "texts", required=False),
            ),
            required=False,
        ),
        _table("dropped", (_t("unit"), _t("id"), _t("why")), required=False),
    ),
    "improve-proposals": (
        _FORMAT,
        _t("salt", pattern=_SHA, required=False),
        _t("proposed_by"),
        _table(
            "proposal",
            (
                _t("unit"),
                _t("id"),
                _t("kind", vocab=vocab.SUGGESTIONS),
                _t("intent"),
                Field("kills", "texts", required=False),
                _t("code"),
                _t("reason"),
            ),
            required=False,
        ),
    ),
    "improve-draw": (
        _FORMAT,
        _t("salt", pattern=_SHA),
        _t("seed", pattern=_SHA),
        Field("probability", "float"),
        _table(
            "drawn",
            (_t("unit"), _t("id"), _t("kind", vocab=vocab.SUGGESTIONS)),
            required=False,
        ),
    ),
    "improve-seal": (
        _FORMAT,
        _time("sealed_at"),
        _sha("improve_sha256"),
        _i("items"),
        _sha("proposals_sha256"),
        _sha("planted_sha256"),
        _sha("draw_sha256"),
        _sha("page_sha256"),
    ),
    "improve-rating": (
        _FORMAT,
        _t("rater"),
        _sha("page_sha256"),
        _time("exported_at"),
        _table(
            "rating",
            (
                _t("item"),
                _t("decision", vocab=vocab.names(vocab.DECISIONS)),
                _t("reason", oneline=True),
                _t("code", blank=True),
                _time("shown_at"),
                _time("rated_at"),
                _t("proposal", vocab=vocab.SUGGESTIONS),
            ),
        ),
    ),
    "improve-decisions": (
        _FORMAT,
        _t("rater"),
        _time("written_at"),
        _table(
            "suggestion",
            (
                _t("item"),
                _t("unit"),
                _t("kind", vocab=vocab.SUGGESTIONS),
                _t("intent"),
                _t("path"),
                _t("function"),
                _t("decision", vocab=vocab.names(vocab.DECISIONS)),
                _t("reason"),
                Field("kills", "texts"),
                _i("passes"),
                _i("rebuilds"),
                _t("patch", blank=True),
                _t("patch_sha256", blank=True),
            ),
        ),
    ),
}
"""The file kinds and their keys, in the order `dump` writes them. A key outside the
table is an error. There are 19 kinds."""

KINDS = tuple(FIELDS)
"""The names of the 19 file kinds."""


def _kind(kind: str) -> tuple[Field, ...]:
    try:
        return FIELDS[kind]
    except KeyError:
        raise ConfigurationError(
            f"unknown file kind {kind!r}; the kinds are {', '.join(KINDS)}"
        ) from None


def _text_problem(field: Field, value: str) -> str:
    if not value:
        return "" if field.blank else "must not be empty"
    if not value.strip():
        return "must not be only white space"
    if field.vocab and value not in field.vocab:
        return f"{value!r} is not one of {', '.join(field.vocab)}"
    if field.oneline and ("\n" in value or "\r" in value):
        return "must be one line"
    if field.pattern and not re.fullmatch(field.pattern, value):
        return f"{value!r} does not match {field.pattern}"
    if field.time and parse_time(value) is None:
        return f"{value!r} is not a date and time of the calendar"
    return ""


def _problem(field: Field, value: object) -> str:
    """Why `value` is wrong for `field`, or the empty string."""
    kind = field.type
    if kind == "text":
        return (
            _text_problem(field, value)
            if isinstance(value, str)
            else f"must be a string, not {type(value).__name__}"
        )
    if kind == "int":
        ok = isinstance(value, int) and not isinstance(value, bool)
        return "" if ok else f"must be an integer, not {type(value).__name__}"
    if kind == "float":
        return "" if isinstance(value, float) else "must be a float such as 120.0"
    if kind == "bool":
        return "" if isinstance(value, bool) else "must be true or false"
    if kind == "texts":
        ok = isinstance(value, list | tuple) and all(isinstance(v, str) for v in value)
        return "" if ok else "must be an array of strings"
    raise AssertionError(f"unknown field type {kind!r}")  # pragma: no cover


def _check(fields: tuple[Field, ...], data: object, where: str) -> None:
    if not isinstance(data, dict):
        raise ConfigurationError(f"{where}: must be a table")
    declared = {field.key: field for field in fields}
    for key in data:
        if key not in declared:
            raise ConfigurationError(f"{where}: unknown key `{key}`")
    for field in fields:
        at = f"{where}.{field.key}" if where else field.key
        if field.key not in data:
            if field.required:
                raise ConfigurationError(f"{where}: missing key `{field.key}`")
            continue
        value = data[field.key]
        if field.type != "table":
            if message := _problem(field, value):
                raise ConfigurationError(f"{at}: {message}")
            continue
        if not isinstance(value, list | tuple):
            raise ConfigurationError(f"{at}: must be an array of tables")
        if field.required and not value:
            raise ConfigurationError(f"{where}: missing key `{field.key}`")
        for index, row in enumerate(value):
            _check(field.items, row, f"{at}[{index}]")


def validate(kind: str, data: dict[str, object], where: str = "") -> None:
    """Check `data` against the table of `kind`.

    Args:
        kind: One of `KINDS`.
        data: The parsed or the built file, with ``format`` or without it.
        where: A prefix for messages, usually the file name.

    Raises:
        ConfigurationError: If the kind is unknown, or a key is missing, unknown or
            of the wrong type, or a word is outside its vocabulary.

    Examples:
        ```{python}
        from babregen._tools import ConfigurationError
        from babregen.review.formats import validate

        try:
            validate("coding-draw", {"seed": "x", "colour": "red"})
        except ConfigurationError as exc:
            print(exc)
        ```
    """
    fields = _kind(kind)
    body = {"format": FORMAT, **data} if "format" not in data else data
    if body["format"] != FORMAT or isinstance(body["format"], bool):
        raise ConfigurationError(
            f"{where or kind}: format = {body['format']!r} is not supported; "
            f"this babregen reads format {FORMAT}"
        )
    _check(fields, body, where or kind)


def load(path: Path, kind: str) -> dict[str, object]:
    """Read a review file strictly.

    Args:
        path: The file.
        kind: One of `KINDS`.

    Returns:
        dict[str, object]: The parsed file, ``format`` included.

    Raises:
        ConfigurationError: If the file is missing or not TOML, has no ``format`` or
            another format number than `FORMAT`, or fails `validate`.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen.review.formats import dump, load

        data = {"proposed_by": "fixture-agent", "proposal": [
            {"run": "r1", "category": "generator", "cause": "c", "reason": "ok"}]}
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "proposals.toml"
            path.write_text(dump("coding-proposals", data), encoding="utf-8")
            print(load(path, "coding-proposals")["proposal"][0]["category"])
        ```
    """
    _kind(kind)
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise ConfigurationError(f"{path}: cannot read the file ({exc})") from exc
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise ConfigurationError(f"{path}: not valid TOML ({exc})") from exc
    if "format" not in data:
        raise ConfigurationError(
            f"{path}: no `format` key; write the file again with babregen {FORMAT} "
            "or later"
        )
    validate(kind, data, str(path))
    return data


def _value(field: Field, value: object) -> str:
    if field.type == "text":
        assert isinstance(value, str)
        return toml_string(value)
    if field.type == "bool":
        return "true" if value else "false"
    if field.type == "float":
        return repr(value)
    if field.type == "texts":
        assert isinstance(value, list | tuple)
        return "[" + ", ".join(toml_string(v) for v in value) + "]"
    return str(value)


def _emit(
    fields: tuple[Field, ...], data: dict[str, object], path: str, lines: list[str]
) -> None:
    for field in fields:
        if field.type != "table" and field.key in data:
            lines.append(f"{field.key} = {_value(field, data[field.key])}")
    for field in fields:
        if field.type == "table":
            name = f"{path}.{field.key}" if path else field.key
            rows = data.get(field.key, ())
            assert isinstance(rows, list | tuple)
            for row in rows:
                lines += ["", f"[[{name}]]"]
                _emit(field.items, row, name, lines)


def dump(kind: str, data: dict[str, object]) -> str:
    """Write a file of `kind` as TOML text: the one writer of all review files.

    ``format = 1`` comes first (it is added if `data` lacks it), then the scalar keys
    in the order of `FIELDS`, then every array of tables in that order, each table
    preceded by a blank line. Optional keys that `data` does not hold are left out. The
    same data always gives the same text, which ends with one newline.

    Args:
        kind: One of `KINDS`.
        data: The content, validated like `load` does.

    Returns:
        str: The TOML text.

    Raises:
        ConfigurationError: If `data` does not fit the table of `kind`.

    Examples:
        ```{python}
        from babregen.review.formats import dump

        print(dump("gate-seal", {
            "sealed_at": "2026-01-01T00:00:00Z", "gate_sha256": "a" * 64,
            "items": 3, "proposals_sha256": "b" * 64, "planted_sha256": "c" * 64,
            "draw_sha256": "d" * 64, "page_sha256": "e" * 64,
        }))
        ```
    """
    validate(kind, data)
    lines: list[str] = []
    _emit(_kind(kind), {"format": FORMAT, **data}, "", lines)
    return "\n".join(lines) + "\n"
