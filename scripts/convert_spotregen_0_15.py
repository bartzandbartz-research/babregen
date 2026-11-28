# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Convert the ``regen/`` records of spotregen 0.15 to the folded prose of babregen.

spotregen 0.15 kept the line breaks of a multi-line string, so every wrapped paragraph
ended its lines with a backslash. babregen folds a prose field when it loads it (ADR 0001,
decision 5), so the backslashes can go. This script removes them as a text edit, keeps
comments and layout, and then proves by loading that every value is what spotregen 0.15
read:

    python scripts/convert_spotregen_0_15.py REGEN_DIR [--dry-run] [--skip FILE ...]

For every record (``architecture.toml``, ``units/*.toml``, ``decisions/*.toml``) the old
text and the new text are read with ``tomllib``; each string of the new text, folded when
its field is a prose field of ``babregen.spec.FIELDS``, must equal the string of the old
text. A value for which that does not hold (an inner line break without a backslash,
whitespace at the edge of a prose value, a blank line, a line break in a name) is listed
with file and line, the file is not written and the exit status is 1. A line-end
backslash that cannot go without changing the value stays: one without a blank before it
joins words, one with two blanks before it keeps both, and one before a blank line or the
closing quotes ends the string there.

It is meant to run once: records that are folded already hold wrapped values without a
backslash, which 0.15 read with line breaks, so a second run lists them (and writes nothing).

The script is not part of the wheel. It uses the standard library and ``babregen.spec``.
"""

from __future__ import annotations

import argparse
import re
import sys
import tomllib
from collections.abc import Iterator
from pathlib import Path

from babregen.spec import FIELDS, Field, fold, has_line_break, skip_string, toml_tokens

_CONTINUATION = re.compile(r"[ \t]*\r?\n")
_DIRECTORIES = {"units": "unit", "decisions": "decision"}


def continuation_backslashes(text: str) -> list[int]:
    """The offsets of the line-end backslashes in the multi-line basic strings of `text`."""
    found: list[int] = []
    for kind, start, _ in toml_tokens(text):
        if kind == "string":
            found += skip_string(text, start)[1]
    return found


def removable(text: str, at: int) -> bool:
    """Whether the backslash at `at` can go, with the one blank before it, value unchanged.

    That holds when exactly one blank (space or tab) stands before it and the next line
    has text that does not close the string: neither a blank line nor the closing quotes
    follow.
    """
    if at < 2 or text[at - 1] not in " \t" or text[at - 2] in " \t\n":
        return False
    rest = text[at + 1 :]
    after = _CONTINUATION.match(rest)
    assert after is not None
    line = rest[after.end() :].split("\n", 1)[0].strip()
    return bool(line) and not line.startswith('"""')


def convert_text(text: str) -> tuple[str, int, int]:
    """The text without its removable line-end backslashes; the numbers removed and kept."""
    every = continuation_backslashes(text)
    drop = [at for at in every if removable(text, at)]
    out, last = [], 0
    for at in drop:
        out.append(text[last : at - 1])  # the blank before the backslash goes with it
        last = at + 1
    out.append(text[last:])
    return "".join(out), len(drop), len(every) - len(drop)


def _leaves(value: object, field: Field | None, path: tuple) -> Iterator[tuple]:
    """Every string of a parsed record with its path and whether its field is prose."""
    if isinstance(value, str):
        yield path, value, bool(field and field.prose)
    elif isinstance(value, list):
        for index, item in enumerate(value):
            if field is not None and field.kind == "tables":
                yield from _table(item, field.items, path + (index,))
            else:
                yield from _leaves(item, field, path + (index,))
    elif isinstance(value, dict):
        yield from _table(value, field.items if field else (), path)


def _table(data: dict, fields: tuple[Field, ...], path: tuple) -> Iterator[tuple]:
    by_key = {field.key: field for field in fields}
    for key, value in data.items():
        yield from _leaves(value, by_key.get(key), path + (key,))


def _line(lines: list[str], path: tuple, kinds: dict[str, str]) -> int:
    """The 1-based line of the key that holds the string at `path`."""
    top = str(path[0])
    kind = kinds.get(top)
    table = top if kind in ("table", "map", "tables") else None
    index = path[1] if kind == "tables" else None
    key = str(path[2] if kind == "tables" else path[1] if table else top)
    header = re.compile(r"^\s*\[")
    start, stop = 0, len(lines)
    if table is None:
        stop = next((n for n, line in enumerate(lines) if header.match(line)), stop)
    else:
        name = re.compile(rf"^\s*\[\[?\s*[\"']?{re.escape(table)}[\"']?\s*\]\]?")
        heads = [n for n, line in enumerate(lines) if name.match(line)]
        position = index or 0
        if position >= len(heads):
            return 1
        start = heads[position] + 1
        stop = next(
            (n for n in range(start, len(lines)) if header.match(lines[n])), len(lines)
        )
    pattern = re.compile(rf"^\s*[\"']?{re.escape(key)}[\"']?\s*=")
    return next((n + 1 for n in range(start, stop) if pattern.match(lines[n])), 1)


def changed_values(old: dict, new: dict, kind: str, new_text: str) -> list[str]:
    """One message per string whose value `new` gives, folded, differently from `old`."""
    kinds = {field.key: field.kind for field in FIELDS[kind]}
    fields = FIELDS[kind]
    lines = new_text.splitlines()
    messages = []
    for (path, was, prose), (other, now, _) in zip(
        _table(old, fields, ()), _table(new, fields, ()), strict=True
    ):
        assert path == other
        try:
            folded = fold(now) if prose else now
        except ValueError:
            why = "a blank line in a prose field"
        else:
            if not prose and has_line_break(now):
                why = "a line break in a name"
            elif folded != was:
                why = "the loaded value would change"
            else:
                continue
        shown = was if len(was) <= 48 else was[:45] + "..."
        where = ".".join(str(part) for part in path)
        messages.append(
            f"{_line(lines, path, kinds)}: {why}: {where} (0.15 value {shown!r})"
        )
    return messages


def kind_of(regen: Path, path: Path) -> str | None:
    """The record kind of `path` below `regen`, or None for a file that is no record."""
    parts = path.relative_to(regen).parts
    if parts == ("architecture.toml",):
        return "architecture"
    if len(parts) == 2 and parts[0] in _DIRECTORIES and path.suffix == ".toml":
        return _DIRECTORIES[parts[0]]
    return None


def convert_file(regen: Path, path: Path, write: bool) -> tuple[int, int, list[str]]:
    """Convert one record: the backslashes removed and kept, and the values that change.

    The file is written only when no value changes and `write` is set.
    """
    kind = kind_of(regen, path)
    assert kind is not None
    try:
        old_text = path.read_bytes().decode("utf-8")
    except UnicodeDecodeError as exc:
        return 0, 0, [f"1: not UTF-8 text, left alone ({exc})"]
    new_text, removed, kept = convert_text(old_text)
    try:
        old, new = tomllib.loads(old_text), tomllib.loads(new_text)
    except tomllib.TOMLDecodeError as exc:
        return 0, 0, [f"1: not valid TOML, left alone ({exc})"]
    problems = changed_values(old, new, kind, new_text)
    if not problems and new_text != old_text and write:
        path.write_bytes(new_text.encode("utf-8"))
    return removed, kept, problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="convert_spotregen_0_15.py", description=__doc__.split("\n\n")[0]
    )
    parser.add_argument("regen", type=Path, help="the regen/ directory of a repository")
    parser.add_argument("--dry-run", action="store_true", help="write nothing")
    parser.add_argument(
        "--skip",
        nargs="+",
        default=[],
        metavar="FILE",
        help="records to leave alone, for example ones written for babregen already",
    )
    args = parser.parse_args(argv)
    regen: Path = args.regen
    if not (regen / "architecture.toml").is_file():
        print(
            f"{regen}: no architecture.toml; name the regen/ directory", file=sys.stderr
        )
        return 2
    status = 0
    for path in sorted(regen.rglob("*.toml")):
        if kind_of(regen, path) is None or path.name in args.skip:
            continue
        removed, kept, problems = convert_file(regen, path, write=not args.dry_run)
        for problem in problems:
            print(f"{path}:{problem}", file=sys.stderr)
        state = (
            "not written"
            if problems
            else ("would change" if args.dry_run else "written")
        )
        if removed or problems:
            print(f"{path}: {removed} backslashes removed, {kept} kept, {state}")
        status = status or int(bool(problems))
    return status


if __name__ == "__main__":
    sys.exit(main())
