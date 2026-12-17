# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The pictures and excerpts of a run on the coding pages, as HTML.

Everything here comes from a fixed rule on the files of a run and on the evaluation files
at its base commit: the marks of the attempts from the progress lines of pytest, the names
of the rows from the block of failing evaluations, the excerpt of a failing test from the
line that its crash text names, the pointer to an intent from the line of ``bundle.md``
that lists the evaluation, and the diff of the last repair from the two kept modules.
Nothing is interpreted and no other run is read. The state of a mark is told by its shape;
colour only repeats it, so a print in grey reads the same.
"""

from __future__ import annotations

import ast
import difflib
import re
from collections.abc import Callable
from dataclasses import dataclass

from babregen.review._engine import esc
from babregen.review.page import details
from babregen.review.runs import (
    Failure,
    Run,
    candidate_file,
    evaluation_failures,
    evaluation_outcomes,
)

__all__ = ["Row", "diff_html", "legend", "overview", "rows_html", "strip", "table"]

_NAMES = {
    ".": "passed",
    "F": "failed",
    "E": "error",
    "s": "did not run",
    "x": "failed as expected",
    "X": "passed against expectation",
    "n": "attempt not evaluated",
}
_INK, _FAIL, _GREY = "#1a1a1a", "#7a1c1c", "#8a8a84"
_CRASH_AT = re.compile(r"^(\S+\.py):(\d+): ")
_LISTS = ("- evaluations:", "- checked by:")  # the line of an intent item in bundle.md
_OPEN_DIFF = 12  # a diff of at most this many changed lines starts open
_AROUND = 3  # lines shown around the failing line of a long test

Lines = Callable[[str], "list[str] | None"]


def _glyph(state: str) -> str:
    """The SVG shapes of one mark in a box of 11 by 11."""
    box = 'x="1" y="1" width="9" height="9"'
    if state in ".X":
        return f'<rect {box} fill="#fff" stroke="{_GREY}"/>'
    if state in "Fx":
        return f'<rect {box} fill="{_FAIL}" stroke="{_FAIL}"/>'
    if state == "E":
        return (
            f'<rect {box} fill="{_FAIL}" stroke="{_FAIL}"/>'
            '<path d="M3 3L8 8M8 3L3 8" stroke="#fff" stroke-width="1.5"/>'
        )
    if state == "s":
        return f'<rect {box} fill="#fff" stroke="{_INK}" stroke-dasharray="2 2"/>'
    return f'<path d="M2 5.5H9" stroke="{_GREY}" stroke-width="1.5"/>'


def _icon(state: str) -> str:
    return (
        f'<svg width="13" height="13" viewBox="0 0 11 11" role="img" '
        f'aria-label="{_NAMES.get(state, state)}">{_glyph(state)}</svg>'
    )


def legend(states: str, note: str = "") -> str:
    """The line that names the marks that occur in `states`, and no other."""
    marks = " &nbsp; ".join(f"{_icon(s)} {_NAMES[s]}" for s in _NAMES if s in states)
    return f'<p class="legend">{marks}.{" " + esc(note) if note else ""}</p>'


def _outcomes(run: Run) -> list[str]:
    """The outcomes of each attempt of `run`; empty for an attempt without a verdict."""
    return [
        evaluation_outcomes(run, a.n) if a.wrote_module else "" for a in run.attempts
    ]


def strip(run: Run, label: str) -> str:
    """The attempts of `run` as rows of marks, one mark for each evaluation.

    Args:
        run: The run.
        label: The same facts in words, for a reader who does not see the picture.

    Returns:
        str: One SVG; empty if no attempt has a progress line.
    """
    outcomes = _outcomes(run)
    width = max((len(o) for o in outcomes), default=0)
    if not width:
        return ""
    parts = []
    for row, (attempt, marks) in enumerate(zip(run.attempts, outcomes, strict=True)):
        y = row * 14
        parts.append(f'<text x="0" y="{y + 10}">{attempt.n}</text>')
        if marks:
            parts += [
                f'<g transform="translate({14 + i * 12},{y})">{_glyph(s)}</g>'
                for i, s in enumerate(marks)
            ]
            passed = sum(1 for s in marks if s in ".X")
            text = f"{passed} of {len(marks)} pass"
            parts.append(f'<text x="{22 + width * 12}" y="{y + 10}">{text}</text>')
        else:
            why = attempt.candidate_class or "no module written"
            parts.append(f'<text x="14" y="{y + 10}">not evaluated ({esc(why)})</text>')
    return (
        f'<svg class="strip" width="{130 + width * 12}" height="{len(outcomes) * 14}" '
        f'role="img" aria-label="{esc(label)}">{"".join(parts)}</svg>'
    )


@dataclass(frozen=True)
class Row:
    """One evaluation that failed in an attempt.

    Attributes:
        name (str): The node id without its file.
        cells (str): One state for each attempt; ``n`` where the attempt has no verdict.
        failure (Failure | None): Its entry of the final attempt, if it fails there.
    """

    name: str
    cells: str
    failure: Failure | None


def table(run: Run) -> tuple[list[Row], int] | None:
    """The rows of `run` and the number of evaluations that never failed.

    The k-th ``F`` or ``E`` of the progress lines of an attempt is the k-th entry of its
    block of failing evaluations. If an attempt lists another number of failures than its
    progress lines hold, or if the attempts ran different numbers of evaluations, the
    positions have no names.

    Args:
        run: The run.

    Returns:
        tuple[list[Row], int] | None: The rows in the order of pytest and the count of the
            others; ``None`` if the positions cannot be named.
    """
    outcomes = _outcomes(run)
    widths = {len(o) for o in outcomes if o}
    if len(widths) != 1 or not run.final_attempt:
        return None
    names: dict[int, str] = {}
    final: dict[int, Failure] = {}
    for attempt, marks in zip(run.attempts, outcomes, strict=True):
        if not marks:
            continue
        failures = evaluation_failures(run, attempt.n)
        at = [i for i, s in enumerate(marks) if s in "FE"]
        if len(at) != len(failures):
            return None
        for i, failure in zip(at, failures, strict=True):
            name = failure.nodeid.split("::", 1)[-1]
            if names.setdefault(i, name) != name:
                return None
            if attempt.n == run.final_attempt:
                final[i] = failure
    rows = [
        Row(names[i], "".join(o[i] if o else "n" for o in outcomes), final.get(i))
        for i in sorted(names)
    ]
    return rows, widths.pop() - len(rows)


def _across(cells: str) -> str:
    """What the marks of a row say in words."""
    seen = [c for c in cells if c != "n"]
    if all(c in "FE" for c in seen):
        return "fails in every evaluated attempt"
    out = []
    for i in range(1, len(cells)):
        before, now = cells[i - 1], cells[i]
        if "n" in (before, now):
            continue
        if before in "FE" and now not in "FE":
            verb = "passes" if now == "." else "does not fail"
            out.append(f"{verb} from attempt {i + 1}")
        elif before not in "FE" and now in "FE":
            out.append(f"fails from attempt {i + 1}")
    return ", ".join(out)


def _function(lines: list[str], number: int) -> tuple[int, int] | None:
    """The first and last line of the function around line `number`, decorators included."""
    try:
        tree = ast.parse("\n".join(lines))
    except (SyntaxError, ValueError):
        return None
    found = None
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            first = min([node.lineno, *(d.lineno for d in node.decorator_list)])
            last = node.end_lineno or node.lineno
            if first <= number <= last and (found is None or first >= found[0]):
                found = (first, last)
    return found


def _excerpt(lines: list[str], number: int) -> str:
    """The test around line `number` with that line marked, as numbered text."""
    if not 1 <= number <= len(lines):
        return ""
    span = _function(lines, number)
    first, last = span or (max(1, number - _AROUND), min(len(lines), number + _AROUND))
    keep = list(range(first, last + 1))
    if span and last - first > 2 * _AROUND + 2:
        keep = [
            n
            for n in keep
            if abs(n - number) <= _AROUND
            or lines[n - 1].lstrip().startswith(("def ", "async def ", "@"))
        ]
    width = len(str(last))
    out, before = [], None
    for n in keep:
        if before is not None and n - before > 1:
            out.append(f"{'':>{width}}  ... {n - before - 1} lines not shown ...")
        text = f"{n:>{width}}  {esc(lines[n - 1])}"
        out.append(f"<b>{text}   &lt;-- fails here</b>" if n == number else text)
        before = n
    return f'<pre class="ex">{chr(10).join(out)}</pre>'


def _intent(bundle: list[str] | None, name: str) -> str:
    """``intent ID, bundle.md line N`` for the intent of the bundle that lists `name`."""
    function = name.split("[", 1)[0]
    word = re.compile(rf"(?<![\w.]){re.escape(function)}(?![\w.])")
    text = bundle or []
    for at, line in enumerate(text):
        if not (line.startswith(_LISTS) and word.search(line)):
            continue
        head = at
        while head > 0 and not text[head].startswith("#"):
            head -= 1
        title = text[head].lstrip("# ").strip()
        if not title:
            return ""
        said = next(
            (i for i in range(head, at) if text[i].startswith("- invariant:")), head
        )
        return (
            f" &middot; named by intent {esc(title)}, <code>bundle.md</code> "
            f"line {said + 1}"
        )
    return ""


def _opened(failure: Failure, lines: Lines, bundle: list[str] | None) -> str:
    """What a row opens to: the node id, the failing test and the text of pytest."""
    name = failure.nodeid.split("::", 1)[-1]
    head = (
        f'<p class="small"><code>{esc(failure.kind)} {esc(failure.nodeid)}</code>'
        f"{_intent(bundle, name)}</p>"
    )
    excerpt = ""
    where = _CRASH_AT.match(failure.crash[0]) if failure.crash else None
    if where and (text := lines(where.group(1))) is not None:
        excerpt = _excerpt(text, int(where.group(2)))
    crash = f"<pre>{esc(chr(10).join(failure.crash))}</pre>" if failure.crash else ""
    return f'<div class="in">{head}{excerpt}{crash}</div>'


def rows_html(run: Run, lines: Lines) -> str:
    """The failing evaluations of `run`: one row each, with a mark for each attempt.

    A row of an evaluation that fails in the final attempt opens to the failing test, with
    the line that failed marked, and to the crash text. Where the positions have no names
    (see `table`), the failures of the final attempt are listed without marks.

    Args:
        run: The run.
        lines: The lines of a file of the run or of an evaluation file at the base commit,
            or ``None`` if there is no such file.

    Returns:
        str: The HTML; empty if the final attempt lists no failure.
    """
    bundle = lines("bundle.md")
    found = table(run)
    if found is None:
        rows = [
            Row(f.nodeid.split("::", 1)[-1], "", f) for f in evaluation_failures(run)
        ]
        rest = 0
    else:
        rows, rest = found
    if not rows:
        return ""

    def cells(states: str) -> str:
        return f'<span class="cells">{"".join(_icon(s) for s in states)}</span>'

    numbers = "".join(f"<span>{a.n}</span>" for a in run.attempts) if found else ""
    out = [
        (
            f'<div class="r hd"><span class="cells">{numbers}</span><span class="nm">'
            f'{"attempt &middot; " if found else ""}evaluation</span>'
            f'<span class="ch">{"across the attempts" if found else ""}</span></div>'
        )
    ]
    for row in rows:
        line = (
            f'{cells(row.cells)}<span class="nm"><code>{esc(row.name)}</code></span>'
            f'<span class="ch">{esc(_across(row.cells)) if row.cells else ""}</span>'
        )
        if row.failure is None:
            out.append(f'<div class="r">{line}</div>')
        else:
            out.append(
                f"<details><summary>{line}</summary>"
                f"{_opened(row.failure, lines, bundle)}</details>"
            )
    if rest:
        states = "".join("." if o else "n" for o in _outcomes(run))
        out.append(
            f'<div class="r">{cells(states)}<span class="nm small">{rest} more '
            f'{"evaluation" if rest == 1 else "evaluations"}, which the files do not '
            'name</span><span class="ch">no failure in an evaluated attempt</span></div>'
        )
    note = (
        "A row opens to the failing test and the text of pytest for the final attempt."
    )
    states = "".join(row.cells for row in rows) + ("." if rest else "")
    return f'<div class="rows">{"".join(out)}</div>' + (
        legend(states, note) if found else ""
    )


def diff_html(run: Run) -> str:
    """The diff of the final module against the kept module of the attempt before it.

    Args:
        run: The run.

    Returns:
        str: A ``<details>`` element with a unified diff of two lines of context; a
            sentence if the final attempt has no kept module before it.
    """
    final = run.final_attempt
    new = candidate_file(run, final) if final else None
    old = None
    for attempt in run.attempts:
        if final and attempt.n < final and attempt.wrote_module:
            old = candidate_file(run, attempt.n) or old
    if new is None or old is None:
        return '<p class="small">The final attempt has no kept module before it.</p>'
    diff = list(
        difflib.unified_diff(
            old.read_text(encoding="utf-8", errors="replace").split("\n"),
            new.read_text(encoding="utf-8", errors="replace").split("\n"),
            old.name,
            new.name,
            lineterm="",
            n=2,
        )
    )
    added = sum(1 for d in diff[2:] if d.startswith("+"))
    removed = sum(1 for d in diff[2:] if d.startswith("-"))
    if not diff:
        return (
            f'<p class="small">{esc(new.name)} and {esc(old.name)} hold the same '
            "text.</p>"
        )
    body = []
    for d in diff:
        kind = (
            "h"
            if d.startswith(("@@", "---", "+++"))
            else "a" if d.startswith("+") else "d" if d.startswith("-") else ""
        )
        body.append(f'<span class="{kind}">{esc(d)}</span>' if kind else esc(d))
    return details(
        f"{new.name} against {old.name}: {added} lines added, {removed} removed",
        f'<pre class="diff">{chr(10).join(body)}</pre>',
        opened=added + removed <= _OPEN_DIFF,
    )


def overview(runs: list[tuple[Run, str]]) -> str:
    """The table of all runs of a page: the name, the unit, the marks, the final count.

    Args:
        runs: For each run, in the order of the page, the run and its attempts in words.

    Returns:
        str: The HTML.
    """
    out = []
    for number, (run, label) in enumerate(runs, 1):
        final = run.final
        count = "no module was written"
        if final:
            failed = final.evaluations_failed + final.evaluations_errors
            total = failed + final.evaluations_passed
            count = f"{failed} of {total} fail"
            if final.evaluations_skipped:
                count += f", {final.evaluations_skipped} did not run"
        out.append(
            f"<tr><td>{number}. {esc(run.name)}</td>"
            f"<td><code>{esc(run.unit)}</code></td>"
            f"<td>{strip(run, label) or esc(label)}</td><td>{esc(count)}</td></tr>"
        )
    return (
        '<h3>The runs</h3><table class="ov"><tr><th>Run</th><th>Unit</th>'
        "<th>Evaluations of each attempt</th><th>Final attempt</th></tr>"
        f'{"".join(out)}</table>'
        + legend(
            "".join(o or "n" for run, _ in runs for o in _outcomes(run)),
            "One mark is one evaluation, in the order of the run of pytest.",
        )
    )
