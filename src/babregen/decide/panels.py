# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The panels of a judgement: a failed rebuild in a few facts, and the lists that fold,
what failed and the records that a model was given.

Each is one piece of evidence with a `short` and a full `text` for the terminal, and with
the parts, groups or sections that the page shows. None uses a model.
"""

from __future__ import annotations

import ast
import re
from collections.abc import Collection, Mapping, Sequence
from pathlib import Path

from babregen.decide import runs
from babregen.decide.place import AROUND, numbered, split_lines
from babregen.spec import RegenSpec

__all__ = ["facts", "failed_ids", "guide", "records_panel", "what_failed"]

_LABELS = {"Provenance": "Decisions"}
SHOWN_TESTS = 2
"""How many tests a question about a change shows at most."""
DEMAND_SAID = (
    "Each line is one sentence of the records about the changed function (an intent "
    "item). Does one of them demand the behaviour that the change alters?"
)
NO_DEMAND_SAID = "No sentence of the records names the place of this change{}."
CHECK_SAID = (
    "The tests of these sentences that {}. Does one of them check the behaviour that "
    "the change alters?"
)
NO_CHECK_SAID = "None of their tests {}."
VERDICT_SAID = (
    "A sentence demands it and no test checks it: Evaluation gap. No sentence demands "
    "it: Record gap. The change makes no difference to a caller: Harmless change."
)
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
    if kind := re.search(r"<class '(\w+)'> is (\w+)\b", said):
        return f"wrong type: {kind[2]} was expected, got {kind[1]}"
    values = None
    if close := re.search(r"where False = \w*close\((.*)\)\s*$", text, re.MULTILINE):
        values = _arguments(close[1])[:2]
    elif equal := re.fullmatch(
        r"(?:AssertionError: )?assert ([^=<>]+) == ([^=<>]+)", said
    ):
        values = [equal[1], equal[2]]
    if values and len(values) == 2:
        said = f"wrong value: expected {values[1]}, got {values[0]}"
    elif said.startswith("assert False"):
        said = "a check of the test is false, at its marked line"
    said = _NUMBER.sub(lambda m: f"{float(m[0]):.6g}", " ".join(said.split()))
    return said if len(said) <= 160 else said[:157] + "..."


def _sections_of_output(text: str) -> dict[str, str]:
    """The text of each failed test in the output of pytest, by its name with parameters."""
    made: dict[str, str] = {}
    parts = re.split(r"^_{3,} (\S+) _{3,}$", text, flags=re.MULTILINE)
    for name, body in zip(parts[1::2], parts[2::2], strict=True):
        made[name.split(".")[-1]] = re.split(r"^={3,}", body, flags=re.MULTILINE)[
            0
        ].strip("\n")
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


def _bare(name: str, line: str = "", pytest: str = "") -> dict:
    """The row of an evaluation of which there is no test to show."""
    row = {"name": name, "cases": [], "line": line, "pytest": pytest}
    return row | dict.fromkeys(("test", "code", "rebuild"), "")


def what_failed(spec: RegenSpec, unit: str, run: runs.Run) -> dict[str, object]:
    """The failed evaluations of a run, grouped by the intent item that names them.

    Args:
        spec: The records of the project.
        unit: The unit.
        run: The failed run.

    Returns:
        dict[str, object]: The piece of kind ``failed``: ``said`` in one sentence, the
            ``groups`` in the order of the records, each with ``id``, ``sentence``,
            ``open`` and ``rows``, and the same as ``short`` and ``text``.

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
            crash = listed[0].crash
            rows[nodeid] = _bare(nodeid, _plain(crash, "?"), "\n".join(crash))
    if not rows:  # a run that no evaluation rejected
        rows = {name: _bare(name) for name in runs.failure_kind(run)}
    groups, left = [], set(rows)
    for item in spec.units[unit].intent:
        mine = [r for n, r in rows.items() if r["name"] in item.evaluations]
        if mine:
            left -= {n for n, r in rows.items() if r in mine}
            groups.append(
                {
                    "id": item.id,
                    "sentence": " ".join(item.invariant.split()),
                    "rows": mine,
                }
            )
    if rest := [r for n, r in rows.items() if n in left]:
        groups.append(
            {
                "id": "",
                "sentence": "Evaluations that belong to no intent item",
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
    short, whole = [said], [said]
    for group in groups:
        count = _many(len(group["rows"]), "evaluation")
        head = f"{group['id']} {group['sentence']} {count} failed.".strip()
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
        "more": True,
        "kind": "failed",
        "said": said,
        "groups": groups,
        "path": "",
        "file": "",
        "line": 0,
        "wrap": 6,
        "short": "\n".join(short),
        "text": "\n".join(filter(None, whole)),
        "unfold": "The details of what failed",
    }


def _defs(source: str) -> dict[str, ast.stmt]:
    """The functions, classes and methods of a text by their names; none if it is no
    Python."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return {}
    kinds = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
    return {n.name: n for n in ast.walk(tree) if isinstance(n, kinds)}


def _called(test: ast.AST, line: int, helpers: Mapping, known: Mapping) -> str:
    """The function of the rebuild that a test calls last before its failing `line`,
    in its own body or in a helper of its file."""
    before = [s for s in ast.walk(test) if isinstance(s, ast.stmt) and s.lineno <= line]
    for statement in sorted(before, key=lambda s: -s.lineno):
        calls = [
            c.func.id if isinstance(c.func, ast.Name) else getattr(c.func, "attr", "")
            for c in ast.walk(statement)
            if isinstance(c, ast.Call)
        ]
        if found := next((name for name in calls if name in known), ""):
            return found
        for name in calls:
            helper = helpers.get(name)
            if helper is not None and helper is not test:
                end = helper.end_lineno or helper.lineno
                if found := _called(helper, end, {}, known):
                    return found
    return ""


def _checked(test: ast.AST, line: int) -> tuple[str, list[str]]:
    """What the failing assertion at `line` looks at, its left side, as written and as
    the names in it; ``""`` if no assertion stands there."""
    held = [
        n
        for n in ast.walk(test)
        if isinstance(n, ast.Assert) and n.lineno <= line <= (n.end_lineno or n.lineno)
    ]
    if not held:
        return "", []
    node: ast.AST = held[0].test
    while isinstance(node, ast.BoolOp | ast.Compare | ast.Call):
        if isinstance(node, ast.BoolOp):
            node = node.values[0]
        elif isinstance(node, ast.Compare):
            node = node.left
        elif node.args and re.search(r"(close|all|any)$", ast.unparse(node.func)):
            node = node.args[0]
        else:
            break
    looked = held[0].test if isinstance(node, ast.GeneratorExp) else node
    names = [
        x.attr if isinstance(x, ast.Attribute) else x.id
        for x in ast.walk(node)
        if isinstance(x, ast.Attribute | ast.Name)
    ]
    return ast.unparse(looked), names


def _passage(
    rows: Sequence[str], node: ast.stmt, marked: Collection[int], most: int = 18
) -> str:
    """The head of a definition without its docstring and, of its body, the lines around
    the first marked one, or its first lines."""
    body = node.body  # type: ignore[attr-defined]
    documented = ast.get_docstring(node) is not None  # type: ignore[arg-type]
    start = (body[0].end_lineno or 0) + 1 if documented else body[0].lineno
    end = node.end_lineno or node.lineno
    first = max(start, min(marked) - AROUND) if marked else start
    last = min(end, max(marked) + AROUND if marked else first + most - 1)
    head = numbered(rows, marked, node.lineno, max(body[0].lineno - 1, node.lineno))
    gap = ["        ..."] if first > body[0].lineno else []
    return "\n".join([head, *gap, numbered(rows, marked, first, last)])


def _part(title: str, path: str, line: int, code: str) -> dict[str, object]:
    """A passage behind the three facts, with the link to its line."""
    piece = {"title": title, "kind": "code", "text": code, "short": code, "more": True}
    return piece | {"path": path, "file": path, "line": line}


_MISTAKES = (
    "NameError",
    "SyntaxError",
    "ImportError",
    "IndentationError",
    "UnboundLocalError",
)
"""Errors that are mistakes of the code whatever the records say."""


def _said(name: str, line: str, expr: str, code: str) -> tuple[str, str]:
    """What a test expected and what the rebuild did, each in one line: from the name of
    the test, the plain line of the failure, what the assertion looks at and the line of
    code that it happened at."""
    expected = name.removeprefix("test_").replace("_", " ")
    look = f"`{expr}`" if expr else "the value"
    if found := re.fullmatch(r"wrong value: expected (.*), got (.*)", line):
        return f"{expected}: {look} is {found[1]}", f"{look} was {found[2]}"
    if found := re.fullmatch(r"wrong type: (\w+) was expected, got (\w+)", line):
        got = f"{'an' if found[2][0] in 'aeiou' else 'a'} {found[2]}"
        return f"{expected}: {look} is a {found[1]}", f"{look} was {got}"
    if found := re.match(r"no error: (\w+) was", line):
        return f"{expected}: a {found[1]}", "no error was raised"
    if found := re.match(r"error in the rebuild: (.*) \(line \d+\)", line):
        return expected, f"stopped with {found[1]}" + (code and f", at `{code}`")
    if line.startswith("a check of the test is false"):
        return f"{expected}: {look} passes its check", "that check was false"
    return expected, line or "failed"


def facts(
    spec: RegenSpec,
    unit: str,
    run: runs.Run,
    failed: Mapping,
    records: Mapping,
) -> list[dict[str, object]]:
    """The question about a failed rebuild in a few facts, and the passages of the test
    and of the rebuild behind them.

    Where the rebuilt module raised an error of its own accord, not by a ``raise``
    statement, the tests never reached their checks: the facts are the error with its
    line, the number of tests that it stopped and, if their scope names the function of
    that line, the intent items. Else they are what the test that fails first expected,
    what the rebuild did and what the records say.

    Args:
        spec: The records of the project.
        unit: The unit.
        run: The failed run.
        failed: The piece of `what_failed`.
        records: The piece of `records_panel` of the bundle.

    Returns:
        list[dict[str, object]]: The piece of kind ``facts``, with ``rows`` of a label, a
            sentence, the place of a link and its words, and ``crash`` for an error of the
            rebuild; then the passages of the test and of the rebuild.

    Raises:
        ConfigurationError: If the run directory cannot be read.

    Examples:
        ```{python}
        from babregen.decide.panels import facts

        print(facts.__name__)  # it reads the run of a study
        ```
    """
    failures = (*runs.evaluation_failures(run), *runs.evaluation_skips(run))
    rows = {r["name"]: r for g in failed["groups"] for r in g["rows"]}
    names = [f.nodeid.split("[")[0].split("::")[-1] for f in failures]
    final = run.final
    candidate = runs.candidate_file(run, final.n) if final else None
    text = candidate.read_text("utf-8") if candidate else ""
    known, rebuilt = _defs(text), split_lines(text)
    crashes = []  # an error of the rebuild explains more than a wrong value
    for name, failure in zip(names, failures, strict=True):
        plain = _plain(failure.crash, spec.units[unit].path)
        found = re.fullmatch(r"error in the rebuild: (.*) \(line (\d+)\)", plain)
        at_line = int(found[2]) if found else 0
        written = rebuilt[at_line - 1] if 0 < at_line <= len(rebuilt) else ""
        if found and written and not written.strip().startswith("raise "):
            crashes.append((name, found[1], at_line))
    name = crashes[0][0] if crashes else (names or [""])[0]
    row = rows.get(name, {"line": "", "cases": [], "test": ""})
    marked = re.search(r"^>\s+(\d+)", str(row.get("code", "")), re.MULTILINE)
    path = str(row["test"]).rsplit(":", 1)[0]
    parts: list[dict] = []
    expr, words, code, at = "", [*row["cases"]], "", ""
    line, tests, test = 0, {}, None
    if marked and path:
        line = int(marked[1])
        source = (spec.root / path).read_text("utf-8")
        tests, lines = _defs(source), split_lines(source)
        test = tests[name]
        head = numbered(lines, (), test.lineno, test.lineno)
        low = max(test.lineno + 1, line - 5)
        gap = "\n        ..." if low > test.lineno + 1 else ""
        high = min(test.end_lineno or line, line + 3)
        shown = f"{head}{gap}\n{numbered(lines, [line], low, high)}"
        label = f"The test {name}; > marks the line that fails"
        parts.append(_part(label, path, line, shown))
        expr, checked = _checked(test, line)
        words += checked
    if candidate:
        lines, place = rebuilt, str(row.get("rebuild", ""))
        error = int(place.rsplit(":", 1)[1]) if place else 0
        error = crashes[0][2] if crashes else error
        node = None
        if error:
            held = [
                n for n in known.values() if n.lineno <= error <= (n.end_lineno or 0)
            ]
            node = max(held, key=lambda n: n.lineno, default=None)
            code = lines[error - 1].strip()
        elif test is not None:
            node = known.get(_called(test, line, tests, known))
        if node:
            raised = re.search(r"no error: (\w+) was", str(row["line"]))
            forms = [rf"\b{re.escape(w)}\s*=(?!=)" for w in words]
            forms += [rf"raise {raised[1]}\b"] if raised else []
            marks = [error] if error else []
            for form in forms if not error else ():
                marks = (
                    marks
                    or [
                        n
                        for n in range(node.lineno, (node.end_lineno or 0) + 1)
                        if re.search(form, lines[n - 1])
                    ][:1]
                )
            why = "around the line of the error" if error else "which the test calls"
            where = candidate.relative_to(spec.root).as_posix()
            at = f"{where}:{error or (marks or [node.lineno])[0]}"
            label = f"The rebuild: {node.name}, {why}"
            number = int(at.rsplit(":", 1)[1])
            parts.append(_part(label, where, number, _passage(lines, node, marks)))
    expected, did = _said(name, str(row["line"]), expr, code)
    if more := len(failures) - 1:
        did += f" ({_many(more, 'more check')} failed too)"
    owner = next((i for i in spec.units[unit].intent if name in i.evaluations), None)
    entries = [e for s in records["sections"] for e in s.get("entries", ())]
    said, item, near = "No intent item says anything about this.", "", []
    if owner:
        near = [owner.id]
        said = f"{owner.id}: {' '.join(owner.invariant.split())}"
        item = next((e["at"] for e in entries if e["name"] == owner.id), "")
    told = [
        [
            "The test expected",
            expected,
            f"{path}:{line}" if line else str(row["test"]),
            name,
        ],
        ["The rebuild did", did, at, f"line {at.rsplit(':', 1)[-1]}" if at else ""],
        ["The records say", said, item, "open the item" if item else ""],
    ]
    if crashes:
        _, message, number = crashes[0]
        stopped = {n for n, m, k in crashes if (m, k) == (message, number)}
        so = f"So {_many(len(stopped), 'test')} could not check anything."
        if message.split(":")[0] in _MISTAKES:
            so += " An error of this kind is a mistake in the code itself."
        quoted = code if len(code) <= 80 else code[:79] + "…"
        said = f"{message}, at line {number}: `{quoted}`"
        told = [["The rebuild stopped", said, at, "open it"], ["", so, "", ""]]
        held = node.name if candidate and node else ""
        about = [
            i
            for i in spec.units[unit].intent
            if held and re.search(rf"\b{held}\b", i.scope)
        ]
        near = [i.id for i in about]
        if near:
            said = f"The intent items about {held}: {', '.join(near)}."
            told.append(["The records say", said, "", ""])
    shown = "\n".join(
        (f"{label}: {text}" if label else text)
        + (f" (code --goto {place})" if place else "")
        for label, text, place, _ in told
    )
    base = {"path": "", "file": "", "line": 0, "wrap": 6, "rows": told}
    piece = base | {"title": "The facts", "kind": "facts", "crash": bool(crashes)}
    piece["items"] = near
    return [piece | {"short": shown, "text": shown}, *parts[:: -1 if crashes else 1]]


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


def guide(panel: Mapping, function: str) -> list[dict[str, object]]:
    """What a change is judged by, out of the records of `records_panel`: the sentences
    about the changed function, and the tests of these sentences that call it.

    Args:
        panel: The piece that `records_panel` made.
        function: The function that the change stands in.

    Returns:
        list[dict[str, object]]: Two pieces of kind ``text``: what the records demand
            and what the tests check, each with the sentence that says what to look for.

    Examples:
        ```{python}
        from babregen.decide.panels import guide, records_panel

        piece = records_panel("## Purpose\\n\\nAdds.\\n", title="t", said="s", path="",
                              lines={})
        print([p["title"] for p in guide(piece, "add")])
        ```
    """
    parts = {s["name"]: s for s in panel["sections"]}
    items = parts.get("Intent", {}).get("entries", [])
    near = [e for e in items if "named by the advice" in e["mark"]] or [
        e for e in items if "about the changed function" in e["mark"]
    ]
    fields = [dict(e["fields"]) for e in near]
    demand = [f"- {e['name']}: {f.get('invariant', '')}" for e, f in zip(near, fields)]
    path, _, line = (near[0]["at"] if near else "").partition(":")
    names = [n for f in fields for n in f.get("evaluations", "").split(", ") if n]
    tests, at = [], ("", 0)
    blocks = re.findall(
        r"`([^`\n]+)`\n\n```python\n(.*?)\n```",
        parts.get("Durable evaluations", {}).get("body", ""),
        re.DOTALL,
    )
    for file, source in blocks:
        for name, node in _defs(source).items():
            code = ast.get_source_segment(source, node) or ""
            if name in names and f"{function}(" in code:
                tests.append((name, code))
                at = at if at[0] else (file, node.lineno)
    called = f"call `{function}`" if function else "belong to them"
    more = ", ".join(f"`{name}`" for name, _ in tests[SHOWN_TESTS:])
    return [
        {
            "title": "2. What the records demand",
            "kind": "text",
            "text": "\n".join(
                [DEMAND_SAID, *demand]
                if demand
                else [NO_DEMAND_SAID.format(function and f", `{function}`")]
            ),
            "file": path,
            "path": path,
            "line": int(line or 0),
        },
        {
            "title": "3. What the tests check",
            "kind": "text",
            "text": "\n".join(
                [CHECK_SAID.format(called)]
                + [f"```python\n{code}\n```" for _, code in tests[:SHOWN_TESTS]]
                + ([f"Not shown: {more}."] if more else [])
                + ([] if tests else [NO_CHECK_SAID.format(called)])
                + [VERDICT_SAID]
            ),
            "file": at[0],
            "path": at[0],
            "line": at[1],
        },
    ]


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
    function: str = "",
) -> dict[str, object]:
    """The records that a model was given, as sections that fold.

    Args:
        text: The bundle.
        title: The title of the piece.
        said: The sentence on top of it.
        path: The file that an item is opened in, relative to the root.
        lines: The line of each intent item in that file, by its id.
        named: The first and last line of the bundle that the advice names.
        failed: The ids of the intent items whose evaluations failed; they are marked
            and open.
        function: The function that a change stands in; the intent items whose scope
            names it are marked, and open if no advice names a passage.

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
            scope = next((v for k, v in entry["fields"] if k == "scope"), "")
            if function and function in re.findall(r"\w+", scope):
                about = "about the changed function"
                entry["mark"] = ", ".join(filter(None, [entry["mark"], about]))
                entry["open"] = entry["open"] or not named  # no advice points elsewhere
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
