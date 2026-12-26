# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The two panels of a judgement that are lists which fold: what failed in a rebuild, and
the records that a model was given.

Each is one piece of evidence with a `short` and a full `text` for the terminal, and with
the groups or sections that the page folds. Both use no model.
"""

from __future__ import annotations

import ast
import re
from collections.abc import Collection, Mapping, Sequence
from pathlib import Path

from babregen.decide import runs
from babregen.decide.place import AROUND, numbered, split_lines
from babregen.spec import RegenSpec

__all__ = ["failed_ids", "name_groups", "records_panel", "what_failed"]

_LABELS = {"Provenance": "Decisions"}
_NUMBER = re.compile(r"-?\d+\.\d+(?:e[-+]?\d+)?")
_PARAMETER = re.compile(r"\[(.*)\]$")


def _many(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def _arguments(text: str) -> list[str]:
    """The arguments of a call as written, split at the commas outside brackets."""
    made, depth, start = [], 0, 0
    for at, char in enumerate(text):
        depth += (char in "([{") - (char in ")]}")
        if char == "," and not depth:
            made.append(text[start:at].strip())
            start = at + 1
    return [*made, text[start:].strip()]


def _plain(crash: Sequence[str], module: str) -> str:
    """How an evaluation failed, in one line, from the crash lines of pytest."""
    text = "\n".join(crash)
    first = crash[0] if crash else "no reason is listed"
    said = re.sub(r"^\S+:\d+: ", "", first)
    if raised := re.search(r"DID NOT RAISE (?:<class ')?([\w.]+)", text):
        return f"no error: {raised[1].split('.')[-1]} was expected"
    if found := re.match(rf"{re.escape(module)}:(\d+): (.*)", first):
        return f"error in the rebuild: {found[2]} (line {found[1]})"
    values = None
    if close := re.search(r"where False = \w*close\((.*)\)\s*$", text, re.MULTILINE):
        values = _arguments(close[1])[:2]
    elif equal := re.fullmatch(
        r"(?:AssertionError: )?assert ([^=<>]+) == ([^=<>]+)", said
    ):
        values = [equal[1], equal[2]]
    if values and len(values) == 2:
        said = f"wrong value: expected {values[1]}, got {values[0]}"
    said = _NUMBER.sub(lambda m: f"{float(m[0]):.6g}", " ".join(said.split()))
    return said if len(said) <= 160 else said[:157] + "..."


def _sections_of_output(text: str) -> dict[str, str]:
    """The text of each failed test in the output of pytest, by its name with parameters."""
    made: dict[str, str] = {}
    parts = re.split(r"^_{3,} (\S+) _{3,}$", text, flags=re.MULTILINE)
    for name, body in zip(parts[1::2], parts[2::2], strict=True):
        made[name.split(".")[-1]] = re.split(r"^={3,}", body, flags=re.MULTILINE)[
            0
        ].rstrip()
    return made


def _test(root: Path, path: str, name: str) -> tuple[int, list[str], int, int]:
    """The line of the ``def`` of a test, the lines of its file and its first and last line."""
    file = root / path
    if not file.is_file():
        return 0, [], 0, 0
    source = file.read_text("utf-8")
    for node in ast.walk(ast.parse(source)):
        if (
            isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
            and node.name == name
        ):
            first = min([node.lineno, *(d.lineno for d in node.decorator_list)])
            return node.lineno, split_lines(source), first, node.end_lineno or first
    return 0, [], 0, 0


def _row(
    spec: RegenSpec, unit: str, run: runs.Run, name: str, cases: list, printed: dict
) -> dict:
    """One evaluation: its cases, the plain line and the details."""
    module = spec.units[unit].path
    path = cases[0].nodeid.split("::")[0]
    line, rows, first, last = _test(spec.root, path, name)
    keys = [c.nodeid.split("::")[-1] for c in cases]
    full = "\n\n".join(
        printed.get(k, "\n".join(c.crash)) for k, c in zip(keys, cases, strict=True)
    )
    failing = [
        int(n) for n in re.findall(rf"^{re.escape(path)}:(\d+):", full, re.MULTILINE)
    ]
    marked = [n for n in failing if first <= n <= last][:1]
    raised = re.search(
        rf"^{re.escape(module)}:(\d+): \w", "\n".join(cases[0].crash), re.MULTILINE
    )
    candidate = run.final and runs.candidate_file(run, run.final.n)
    params = [m[1] for k in keys if (m := _PARAMETER.search(k))]
    return {
        "name": name,
        "cases": params,
        "line": _plain(cases[0].crash, module),
        "test": f"{path}:{line}" if line else "",
        "code": numbered(rows, marked, first, last) if line else "",
        "pytest": full,
        "rebuild": (
            f"{candidate.relative_to(spec.root)}:{raised[1]}"
            if raised and candidate
            else ""
        ),
    }


def what_failed(
    spec: RegenSpec, unit: str, run: runs.Run, named: Collection[str] = ()
) -> dict[str, object]:
    """The failed evaluations of a run, grouped by the intent item that names them.

    Args:
        spec: The records of the project.
        unit: The unit.
        run: The failed run.
        named: The ids of the intent items that the advice names.

    Returns:
        dict[str, object]: The piece of kind ``failed``: ``said`` in one sentence, the
            ``groups`` in the order of the records, each with ``id``, ``sentence``,
            ``named``, ``open`` and ``rows``, and the same as ``short`` and ``text``.

    Raises:
        ConfigurationError: If the run directory cannot be read.

    Examples:
        ```{python}
        from babregen.decide.panels import what_failed

        print(what_failed.__name__)  # it reads the run of a study
        ```
    """
    failures = (*runs.evaluation_failures(run), *runs.evaluation_skips(run))
    cases: dict[str, list[runs.Failure]] = {}
    for failure in failures:
        cases.setdefault(_PARAMETER.sub("", failure.nodeid), []).append(failure)
    final = run.final
    file = run.path / f"evaluations-{final.n}.txt" if final else None
    printed = (
        _sections_of_output(file.read_text("utf-8")) if file and file.is_file() else {}
    )
    rows = {
        nodeid: _row(spec, unit, run, nodeid.split("::")[-1], listed, printed)
        for nodeid, listed in cases.items()
        if "::" in nodeid
    }
    for nodeid, listed in cases.items():
        if nodeid not in rows:
            rows[nodeid] = {
                "name": nodeid,
                "cases": [],
                "line": _plain(listed[0].crash, "?"),
                "test": "",
                "code": "",
                "pytest": "\n".join(listed[0].crash),
                "rebuild": "",
            }
    if not rows:  # a run that no evaluation rejected
        rows = {
            name: {
                "name": name,
                "cases": [],
                "line": "",
                "test": "",
                "code": "",
                "pytest": "",
                "rebuild": "",
            }
            for name in runs.failure_kind(run)
        }
    groups, left = [], set(rows)
    for item in spec.units[unit].intent:
        mine = [r for n, r in rows.items() if r["name"] in item.evaluations]
        if mine:
            left -= {n for n, r in rows.items() if r in mine}
            groups.append(
                {
                    "id": item.id,
                    "sentence": " ".join(item.invariant.split()),
                    "named": item.id in named,
                    "rows": mine,
                }
            )
    if rest := [r for n, r in rows.items() if n in left]:
        groups.append(
            {
                "id": "",
                "sentence": "Evaluations that belong to no intent item",
                "named": False,
                "rows": rest,
            }
        )
    for number, group in enumerate(groups):
        group["open"] = not number
    of = sum(bool(g["id"]) for g in groups)
    said = (
        f"{_many(len(failures), 'check')} of {_many(len(rows), 'evaluation')} failed."
    )
    if of:
        said += f" They belong to {_many(of, 'intent item')} of the records."
    return _failed_piece(said, groups)


def _failed_piece(said: str, groups: list[dict]) -> dict[str, object]:
    """The piece of the failed evaluations, with what the terminal prints of it."""
    short, whole = [said, _START], [said]
    for group in groups:
        mark = " (the advice names it)" if group["named"] else ""
        count = _many(len(group["rows"]), "evaluation")
        head = f"{group['id']} {group['sentence']} {count} failed{mark}.".strip()
        short.append(head)
        whole.append(head)
        for row in group["rows"]:
            params = ", ".join(row["cases"])
            params = f", {_many(len(row['cases']), 'case')}: {params}" if params else ""
            line = [f"  {row['name']}{params}", f"      {row['line']}"]
            short += line
            whole += [*line, row["code"], row["pytest"]]
            whole += [f"      rebuild: {row['rebuild']}"] if row["rebuild"] else []
    return {
        "title": "What failed",
        "kind": "failed",
        "said": said,
        "start": _START,
        "groups": groups,
        "path": "",
        "file": "",
        "line": 0,
        "wrap": 6,
        "short": "\n".join(short),
        "text": "\n".join(filter(None, whole)),
        "unfold": "The details of what failed",
    }


def name_groups(piece: Mapping, ids: Collection[str]) -> dict[str, object]:
    """The piece of `what_failed` with the groups of the intent items `ids` marked as the
    ones that the advice names.

    Args:
        piece: The piece.
        ids: The ids that the advice names.

    Returns:
        dict[str, object]: A new piece.

    Examples:
        ```{python}
        from babregen.decide.panels import name_groups

        print(name_groups({"said": "1 check failed.", "groups": []}, [])["text"])
        ```
    """
    groups = [g | {"named": g["id"] in ids} for g in piece["groups"]]
    return _failed_piece(str(piece["said"]), groups)


def failed_ids(spec: RegenSpec, unit: str, run: runs.Run) -> list[str]:
    """The intent items of which an evaluation failed in a run.

    Args:
        spec: The records of the project.
        unit: The unit.
        run: The failed run.

    Returns:
        list[str]: Their ids in the order of the records.

    Raises:
        ConfigurationError: If the run directory cannot be read.

    Examples:
        ```{python}
        from babregen.decide.panels import failed_ids

        print(failed_ids.__name__)  # it reads the run of a study
        ```
    """
    failures = (*runs.evaluation_failures(run), *runs.evaluation_skips(run))
    names = {_PARAMETER.sub("", f.nodeid).rsplit("::", 1)[-1] for f in failures}
    return [i.id for i in spec.units[unit].intent if names & set(i.evaluations)]


_START = "Start with the first group. Later failures often follow from an earlier one."


def _sections(rows: Sequence[str]) -> list[tuple[int, str, int, int]]:
    """Level, title, first and last line of each ``##`` and ``###`` section of a bundle;
    a heading inside fenced code is none."""
    heads, fenced = [(2, "What the model is asked to do", 1)], False
    for number, row in enumerate(rows, 1):
        fenced ^= row.startswith("```")
        if not fenced and (head := re.match(r"(##|###) (.*)", row)):
            heads.append((len(head[1]), head[2], number))
    made = []
    for at, (level, title, first) in enumerate(heads):
        later = (n for other, _, n in heads[at + 1 :] if other <= level)
        made.append((level, title, first, next(later, len(rows) + 1) - 1))
    return made


def records_panel(
    text: str,
    *,
    title: str,
    said: str,
    path: str,
    lines: Mapping[str, int],
    named: tuple[int, int] | None = None,
    failed: Collection[str] = (),
) -> dict[str, object]:
    """The records that a model was given, as sections that fold.

    Args:
        text: The bundle.
        title: The title of the piece.
        said: The sentence on top of it.
        path: The file that an item is opened in, relative to the root.
        lines: The line of each intent item in that file, by its id.
        named: The first and last line of the bundle that the advice names.
        failed: The ids of the intent items whose evaluations failed.

    Returns:
        dict[str, object]: The piece of kind ``bundle`` with ``sections``: ``name``,
            ``count`` of lines, ``open``, ``mark``, ``body``, and for Intent ``entries``.

    Examples:
        ```{python}
        from babregen.decide.panels import records_panel

        piece = records_panel("## Purpose\\n\\nAdds.\\n", title="t", said="s", path="",
                              lines={})
        print([s["name"] for s in piece["sections"]])
        ```
    """
    rows = split_lines(text)

    def part(name: str, first: int, last: int) -> dict[str, object]:
        hit = named and named[0] <= last and named[1] >= first
        return {
            "name": name,
            "count": last - first + 1,
            "open": bool(hit),
            "mark": "named by the advice" if hit else "",
            "body": "\n".join(rows[first - 1 : last]),
            "window": (
                numbered(
                    rows,
                    range(named[0], named[1] + 1),
                    max(named[0] - AROUND, first),
                    min(named[1] + AROUND, last),
                )
                if hit and "```" in "\n".join(rows[first - 1 : last])
                else ""
            ),
        }

    made: list[dict] = []
    intent: list[tuple[str, int, int]] = []
    found = _sections(rows)
    for level, heading, first, last in found:
        if level == 3:
            if made and made[-1]["name"] == "Intent":
                intent.append((heading, first, last))
            continue
        name = heading.split(" (")[0]
        made.append(part(_LABELS.get(name, name), first + (first > 1), last))
        if name != "Intent":
            continue
        made[-1]["body"] = ""
    for section in made:
        if section["name"] != "Intent":
            continue
        entries = []
        for ident, first, last in intent:
            entry = part(ident, first + 1, last) | {"window": ""}
            if ident in failed:
                entry["open"] = True
                entry["mark"] = ", ".join(
                    filter(None, [entry["mark"], "its evaluations failed"])
                )
            entry["fields"] = [
                list(m.groups())
                for row in rows[first:last]
                if (m := re.match(r"- (\w+): (.*)", row))
            ]
            entry["at"] = f"{path}:{lines[ident]}" if path and ident in lines else ""
            entries.append(entry)
        section["entries"] = entries
        section["open"] = any(e["open"] for e in entries)
        section["mark"] = ""
    short = [said]
    for section in made:
        mark = f"  [{section['mark']}]" if section["mark"] else ""
        short.append(f"{section['name']} ({_many(section['count'], 'line')}){mark}")
        for entry in section.get("entries", []):
            mark = f"  [{entry['mark']}]" if entry["mark"] else ""
            short.append(f"  {entry['name']}{mark}")
            if entry["open"]:
                short += [
                    f"      {k}: {v}" for k, v in entry["fields"] if k == "invariant"
                ]
        short += section["window"].split("\n") if section["window"] else []
    return {
        "title": title,
        "kind": "bundle",
        "said": said,
        "sections": made,
        "path": path,
        "file": path,
        "line": 0,
        "wrap": 4,
        "short": "\n".join(short),
        "text": text,
        "unfold": "All the records",
    }
