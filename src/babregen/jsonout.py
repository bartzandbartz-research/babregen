# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The JSON documents of ``babregen check --format json`` and of ``babregen records``.

A check prints one document with the summary and the findings; records that do not load
print one with the error. ``babregen records`` prints the records as they are written,
with the facts that follow from them. All carry the number of the format, which changes
only with the stability contract (``docs/schema.qmd``, "Stability contract").
"""

from __future__ import annotations

import ast
import re
import tomllib
from datetime import date
from pathlib import Path

from babregen.checks import Finding
from babregen.spec import RegenSpec, SpecError

__all__ = [
    "FORMAT",
    "PROSE_LENGTH",
    "check_document",
    "clauses",
    "error_document",
    "records_document",
]

FORMAT = 1
"""The number of the JSON format."""

PROSE_LENGTH = 80
"""A string value of a record that is longer than this many characters counts as prose."""


def check_document(spec: RegenSpec, findings: list[Finding]) -> dict:
    """The document of a check: the format number, the summary and the findings.

    Args:
        spec: The loaded spec (its number of units goes into the summary).
        findings: The findings of `run_checks`, in the order of the text output.

    Returns:
        dict: ``format``, ``summary`` (``units``, ``errors``, ``warnings``) and
            ``findings``, each with ``path``, ``line``, ``level``, ``id``, ``message``
            and ``suggestion``; ``line`` and ``suggestion`` are None where there is none.
            The message does not hold the suggestion.

    Examples:
        ```{python}
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import load_spec, make_sample_repo, run_checks
        from babregen.jsonout import check_document

        with TemporaryDirectory() as tmp:
            spec = load_spec(make_sample_repo(Path(tmp) / "demo"))
            print(json.dumps(check_document(spec, run_checks(spec))))
        ```
    """
    errors = sum(f.level == "error" for f in findings)
    return {
        "format": FORMAT,
        "summary": {
            "units": len(spec.units),
            "errors": errors,
            "warnings": len(findings) - errors,
        },
        "findings": [
            {
                "path": f.path,
                "line": f.line,
                "level": f.level,
                "id": f.id,
                "message": f.message,
                "suggestion": f.suggestion,
            }
            for f in findings
        ],
    }


def error_document(exc: Exception, root: Path) -> dict:
    """The document of records that do not load: the format number and the error.

    Args:
        exc: The error that stopped the command (a `SpecError` or another user error).
        root: The repository root; a path below it is given relative to it.

    Returns:
        dict: ``format`` and ``error`` with ``path``, ``line``, ``message`` and
            ``suggestion``. The message is the text of the error without its path, line
            and suggestion; ``path`` is None for an error that names no file.

    Examples:
        ```{python}
        from pathlib import Path

        from babregen.jsonout import error_document
        from babregen.spec import SpecError

        print(error_document(SpecError("unknown unit 'u'"), Path("."))["error"])
        ```
    """
    path = getattr(exc, "path", None)
    line = getattr(exc, "line", None)
    suggestion = getattr(exc, "suggestion", None)
    message = exc.detail if isinstance(exc, SpecError) else str(exc)
    shown = None
    if path is not None:
        try:
            shown = Path(path).resolve().relative_to(root.resolve()).as_posix()
        except ValueError:
            shown = str(path)
    return {
        "format": FORMAT,
        "error": {
            "path": shown,
            "line": line,
            "message": message,
            "suggestion": suggestion,
        },
    }


_CLAUSE = r"(?:^| )\(%d\) ([A-Z][^:.()]*):"


def clauses(text: str) -> dict[str, object]:
    """The numbered clauses of a text such as the decision of a protocol record.

    A clause begins with its number in parentheses, a title that starts with a capital
    letter, and a colon: ``(3) Controls: ...``. The numbers count from 1 without a gap. A
    number in parentheses inside a sentence, as in ``the model of clause (6) through``,
    begins no clause, because no title with a colon follows it.

    Args:
        text: The text. Line breaks and runs of blanks count as one blank.

    Returns:
        dict[str, object]: ``preamble`` (the text before the first clause) and ``clauses``,
            a list of ``n``, ``title`` and ``text`` in the order of the numbers. The text
            of a clause begins with its number and ends before the next clause. A text
            without a clause (1) gives the whole text as the preamble and no clause.

    Examples:
        ```{python}
        from babregen.jsonout import clauses

        found = clauses("A study. (1) Freeze: the tag v1. (2) Units: both, see (1).")
        print(found["preamble"], [(c["n"], c["title"]) for c in found["clauses"]])
        ```
    """
    flat = " ".join(text.split())
    starts: list[tuple[int, str]] = []
    at = 0
    while found := re.compile(_CLAUSE % (len(starts) + 1)).search(flat, at):
        begin = found.start() + (flat[found.start()] == " ")
        starts.append((begin, found[1]))
        at = found.end()
    ends = [begin for begin, _ in starts[1:]] + [len(flat)] * bool(starts)
    return {
        "preamble": flat[: starts[0][0]].strip() if starts else flat,
        "clauses": [
            {"n": n, "title": title, "text": flat[begin:end].strip()}
            for n, ((begin, title), end) in enumerate(zip(starts, ends, strict=True), 1)
        ],
    }


def _plain(value: object) -> object:
    """A loaded TOML value as JSON holds it: a date is its ISO text."""
    if isinstance(value, dict):
        return {key: _plain(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_plain(item) for item in value]
    if isinstance(value, date):
        return value.isoformat()
    return value


def _strings(value: object) -> list[str]:
    """Every string value of a loaded record, in the order of the file."""
    if isinstance(value, dict):
        return [s for item in value.values() for s in _strings(item)]
    if isinstance(value, list):
        return [s for item in value for s in _strings(item)]
    return [value] if isinstance(value, str) else []


def _file(root: Path, path: Path) -> dict[str, object]:
    """One record file: where it is, what it holds and what an author typed."""
    text = path.read_text(encoding="utf-8")
    values = tomllib.loads(text)
    strings = _strings(values)
    return {
        "path": path.resolve().relative_to(root.resolve()).as_posix(),
        "lines": len(text.splitlines()),
        "characters": len(text),
        "strings": len(strings),
        "wrapped_strings": sum("\n" in s.strip("\n") for s in strings),
        "prose_characters": sum(len(s) for s in strings if len(s) > PROSE_LENGTH),
        "multiline_strings": text.count('"""') // 2,
        "values": _plain(values),
    }


def _module(root: Path, rel: str) -> dict[str, object]:
    """The functions of a module and the code lines of their bodies, read with ``ast``."""
    try:
        source = (root / rel).read_text(encoding="utf-8")
        tree = ast.parse(source)
    except (OSError, UnicodeDecodeError, SyntaxError):
        return {"functions": [], "code_lines": []}
    lines = source.splitlines()
    functions = sorted(
        (
            node
            for node in ast.walk(tree)
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
        ),
        key=lambda node: (node.lineno, node.col_offset),
    )
    code: set[str] = set()
    for node in functions:
        body = node.body[1:] if ast.get_docstring(node) is not None else node.body
        for statement in body:
            end = statement.end_lineno or statement.lineno
            code |= {
                line.strip()
                for line in lines[statement.lineno - 1 : end]
                if line.strip() and not line.strip().startswith("#")
            }
    return {
        "functions": [
            {"name": node.name, "first": node.lineno, "last": node.end_lineno}
            for node in functions
        ],
        "code_lines": sorted(code),
    }


def records_document(spec: RegenSpec) -> dict[str, object]:
    """The records of a repository as the document of ``babregen records``.

    The document holds every record as its file states it, not as the loader folds it,
    with the facts that follow from the file and from the module of a unit. A report
    reads it in place of the TOML files.

    Args:
        spec: The loaded spec.

    Returns:
        dict[str, object]: ``format`` (the integer `FORMAT`), ``package``, ``source_dir``,
            ``architecture``, ``units`` (by the stem of the record file, in the order of
            the unit names) and ``decisions`` (by id). Each record has ``path``,
            ``lines``, ``characters``, ``strings`` (the number of string values),
            ``wrapped_strings`` (those with a line break inside), ``prose_characters``
            (the characters of the string values longer than `PROSE_LENGTH`),
            ``multiline_strings`` and ``values`` (the loaded table, a date as its ISO
            text). A unit has also ``unit`` (the dotted name), ``module`` (the path of
            its module), ``functions`` (``name``, ``first`` and ``last`` line of every
            function of the module, nested ones included) and ``code_lines`` (the distinct
            lines of the function bodies without docstrings and comment lines, stripped
            and sorted). A decision has also ``preamble`` and ``clauses`` of its decision
            text, as `clauses` returns them.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import load_spec, make_sample_repo
        from babregen.jsonout import records_document

        with TemporaryDirectory() as tmp:
            spec = load_spec(make_sample_repo(Path(tmp) / "demo"))
            document = records_document(spec)
            print(list(document["units"]), list(document["decisions"]))
        ```
    """
    root, package = spec.root, spec.architecture.package
    units: dict[str, object] = {}
    for name in sorted(spec.units):
        unit = spec.units[name]
        units[name.removeprefix(package + ".")] = {
            "unit": name,
            "module": unit.path,
            **_file(root, unit.source),
            **_module(root, unit.path),
        }
    decisions: dict[str, object] = {}
    for key in sorted(spec.decisions):
        decision = spec.decisions[key]
        record = _file(root, decision.source)
        values = record["values"]
        text = values.get("decision", "") if isinstance(values, dict) else ""
        decisions[key] = {**record, **clauses(text if isinstance(text, str) else "")}
    return {
        "format": FORMAT,
        "package": package,
        "source_dir": spec.architecture.source_dir,
        "architecture": _file(root, spec.architecture.source),
        "units": units,
        "decisions": decisions,
    }
