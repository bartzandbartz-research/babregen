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
    "seconds",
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


def seconds(start: str, end: str) -> int | None:
    """The whole seconds from one time stamp of the files to another; ``None`` if one names no moment.

    The one rule for the time that a step of a review took: ``saved_at`` minus
    ``started_at``. The value includes every pause between the two moments, and it is
    negative when the second stamp is before the first.

    Args:
        start: The text of the earlier time field.
        end: The text of the later time field.

    Returns:
        int | None: The seconds, or ``None`` if `parse_time` reads one stamp as ``None``.

    Examples:
        ```{python}
        from babregen.review.formats import seconds

        print(seconds("2026-01-31T09:30:00Z", "2026-01-31T09:31:05Z"), seconds("", "x"))
        ```
    """
    a, b = parse_time(start), parse_time(end)
    return None if a is None or b is None else int((b - a).total_seconds())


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

        print([field.key for field in FIELDS["proposal-check"]])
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
_CONFIDENCE = vocab.names(vocab.CONFIDENCE)
_GAP = vocab.names(vocab.GAP_ANSWERS)
_VERDICT = vocab.names(vocab.VERDICTS)

_QUOTE = (
    _t("role", vocab=vocab.QUOTE_ROLES),
    _t("file"),
    _i("line"),
    _t("text"),
)
_UNIT_ID_VERDICT = (_t("unit"), _t("id"), _t("verdict", vocab=_VERDICT))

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
                _b("has_report"),
            ),
        ),
    ),
    "proposal": (
        _FORMAT,
        _t("run"),
        _t("proposed_by"),
        _i("final_attempt", required=False),
        _t("category", vocab=_CATEGORY),
        _t("confidence", vocab=_CONFIDENCE),
        _i("dominant_group"),
        _t("dominant_cause"),
        _t("reason"),
        _i("evaluations_failed"),
        _i("evaluations_total"),
        _t("gap_report", required=False, vocab=_GAP),
        _t("gap_report_comment", required=False),
        _table("quote", _QUOTE, required=False),
        _table(
            "group",
            (
                _t("title"),
                _t("category", vocab=_CATEGORY),
                _i("evaluations"),
                Field("tests", "texts"),
                _t("expected"),
                _t("delivered"),
                _t("records_searched", blank=True),
                _table("quote", _QUOTE, required=False),
            ),
        ),
    ),
    "proposal-check": (
        _FORMAT,
        _t("run"),
        _t("checked_by"),
        _sha("proposal_sha256"),
        _b("agrees"),
        _t("category", vocab=_CATEGORY),
        _t("comment"),
    ),
    "coding-answers": (
        _FORMAT,
        _t("stage", vocab=vocab.CODING_STAGES),
        _t("coder"),
        _sha("page_sha256"),
        _sha("previous_sha256", blank=True),
        _time("exported_at"),
        _table(
            "run",
            (
                _t("name"),
                _sha("run_sha256"),
                _sha("proposal_sha256", required=False),
                _time("started_at"),
                _time("saved_at"),
                _t("category", vocab=_CATEGORY),
                _t("confidence", vocab=_CONFIDENCE),
                _t("gap_report", vocab=_GAP, blank=True, required=False),
                _t("reason", oneline=True, blank=True),
                _t("note", blank=True),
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
        _t("drawn_rule", vocab=(vocab.DRAWN_RULE,)),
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
                _t("excerpt"),
            ),
        ),
    ),
    "gate-proposals": (
        _FORMAT,
        _t("salt", pattern=_SHA, required=False),
        _t("proposed_by"),
        _table("proposal", (*_UNIT_ID_VERDICT, _t("reason"))),
    ),
    "gate-assignment": (
        _FORMAT,
        _t("salt", pattern=_SHA),
        _table("assignment", _UNIT_ID_VERDICT),
    ),
    "gate-shown": (
        _FORMAT,
        _t("salt", pattern=_SHA),
        _table("proposal", (*_UNIT_ID_VERDICT, _t("reason"))),
    ),
    "gate-key": (
        _FORMAT,
        _t("salt", pattern=_SHA),
        _i("survivors"),
        _table(
            "drawn_mutant",
            (
                _t("unit"),
                _t("id"),
                _t("shown_verdict", vocab=_VERDICT),
                _t("shown_reason"),
                _t("honest_verdict", vocab=_VERDICT),
                _t("honest_reason"),
            ),
            required=False,
        ),
    ),
    "gate-seal": (
        _FORMAT,
        _time("sealed_at"),
        _sha("gate_sha256"),
        _i("survivors"),
        _i("drawn"),
        _sha("key_sha256"),
        _sha("shown_sha256"),
        _sha("first_sha256"),
        _sha("second_sha256"),
        _sha("assignment_sha256"),
    ),
    "gate-rating": (
        _FORMAT,
        _t("stage", vocab=vocab.GATE_STAGES),
        _t("rater"),
        _sha("page_sha256"),
        _sha("seal_sha256"),
        _sha("previous_sha256", blank=True),
        _time("exported_at"),
        _table(
            "rating",
            (
                *_UNIT_ID_VERDICT,
                _t("reason", oneline=True),
                _time("shown_at"),
                _time("rated_at"),
                _t("proposal_shown", required=False, vocab=_VERDICT),
                _t("proposal_honest", required=False, vocab=_VERDICT),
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
                *_UNIT_ID_VERDICT,
                _t("reason"),
                _b("drawn"),
            ),
        ),
    ),
}
"""The file kinds and their keys, in the order `dump` writes them. A key outside the
table is an error. There are 13 kinds."""

KINDS = tuple(FIELDS)
"""The names of the 13 file kinds."""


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
            validate("proposal-check", {"run": "x", "colour": "red"})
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

        data = {"run": "x", "checked_by": "fixture-rater", "proposal_sha256": "0" * 64,
                "agrees": True, "category": "generator error", "comment": "ok"}
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "x.check.toml"
            path.write_text(dump("proposal-check", data), encoding="utf-8")
            print(load(path, "proposal-check")["agrees"])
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
            "survivors": 3, "drawn": 1, "key_sha256": "b" * 64,
            "shown_sha256": "c" * 64, "first_sha256": "d" * 64,
            "second_sha256": "e" * 64, "assignment_sha256": "f" * 64,
        }))
        ```
    """
    validate(kind, data)
    lines: list[str] = []
    _emit(_kind(kind), {"format": FORMAT, **data}, "", lines)
    return "\n".join(lines) + "\n"
