# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The pictures of the runs and the quoted lines on the coding page, as HTML.

Everything here comes from a fixed rule on the files of a run: the marks of the attempts
from the progress lines of pytest, the pointer to an intent item from the line of
``bundle.md`` that lists the evaluation, the one line of error of a failure, and quoted
lines with their numbers. Nothing is interpreted and no other run is read.
The state of a mark is told by its shape; colour only repeats it, so a print in grey reads
the same.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence

from babregen.decide.runs import SUMMARY, Run
from babregen.review._engine import esc

__all__ = [
    "CRASH_AT",
    "error_line",
    "inline",
    "intent_note",
    "legend",
    "overview",
    "quote",
    "strip",
]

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
CRASH_AT = re.compile(r"^(\S+\.py):(\d+): ")
"""The file and the line at the head of a crash line of pytest."""
_LISTS = ("- evaluations:", "- checked by:")  # the line of an intent item in bundle.md


_CODE = re.compile(r"(?<!`)``([^`]+)``(?!`)|(?<!`)`([^`\n]+)`(?!`)")
_BARE = re.compile(r"assert (not )?\w+")  # an assertion that shows no compared value
_WHERE = re.compile(r"\s*\+\s+(where .*)")


def inline(text: object) -> str:
    """`text` as HTML: what stands in RST double backquotes or in single backquotes is
    code. Every character is escaped, so no markup of a record or of a model passes."""
    out, at, text = [], 0, str(text)
    for found in _CODE.finditer(text):
        pieces = (found[1] or found[2]).split("\n")
        out.append(esc(text[at : found.start()]))
        out.append("\n".join(f"<code>{esc(piece)}</code>" for piece in pieces))
        at = found.end()
    return "".join(out) + esc(text[at:])


def quote(first: int, lines: Sequence[str], code: bool = False) -> str:
    """Lines of a file with their numbers from `first`: prose with its code marked
    (`inline`), or the lines of a module as they are."""
    if code:
        text = "\n".join(f"{n:4d}  {esc(line)}" for n, line in enumerate(lines, first))
        return f"<pre>{text}</pre>"
    shown = inline("\n".join(lines)).split("\n")
    rows = "\n".join(
        f'<span class="n">{n:4d}</span>  {line}' for n, line in enumerate(shown, first)
    )
    return f'<div class="quote">{rows}</div>'


def error_line(crash: Sequence[str]) -> str:
    """The one line of error of a failing evaluation, from its crash lines of pytest.

    It is the first crash line. Where that line is a bare assertion such as ``assert
    False``, the first line of the explanation that holds the compared values takes its
    place behind the file and the line, such as ``where False = close(105.46, 534.57)``.
    """
    head = crash[0] if crash else ""
    at = CRASH_AT.match(head)
    if _BARE.fullmatch(head[at.end() :] if at else head):
        where = next(filter(None, map(_WHERE.fullmatch, crash[1:])), None)
        if where:
            return (at[0] if at else "") + where[1]
    return head


_PROGRESS = re.compile(
    r"^([.FEsxX]+) +\[ *\d+%\]$", re.MULTILINE
)  # a progress line of pytest -q


def evaluation_outcomes(run: Run, n: int | None = None) -> str:
    """The outcome of every evaluation of an attempt of `run`, in the order pytest ran them.

    The judge runs pytest quietly, so ``evaluations-<n>.txt`` holds progress lines: one
    character for each evaluation (``.`` passed, ``F`` failed, ``E`` error, ``s`` skipped,
    ``x`` and ``X`` expected failures) and the percentage in brackets. The lines before
    the block `SUMMARY` are joined. The file names only the evaluations that failed, so a
    position has a name only where the reader matches it with `evaluation_failures`.

    Args:
        run: The run.
        n: The attempt; the final attempt if omitted.

    Returns:
        str: One character for each evaluation; empty if the run has no such attempt, the
            file is missing or it holds no progress line.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen.decide.runs import read_run
        from babregen.review._coding_view import evaluation_outcomes

        record = (
            'unit = "calc"\\nprotocol = "score"\\nstatus = "completed"\\n'
            '[base]\\ncommit = "' + "a" * 40 + '"\\n[final]\\nattempt = 1\\n'
            "[[attempt]]\\nn = 1\\nwrote_module = true\\n"
        )
        text = ".F.                    [100%]\\n1 failed, 2 passed in <time>\\n"
        with TemporaryDirectory() as tmp:
            (Path(tmp) / "run.toml").write_text(record)
            (Path(tmp) / "evaluations-1.txt").write_text(text)
            print(evaluation_outcomes(read_run(Path(tmp))))
        ```
    """
    n = n or run.final_attempt
    file = run.path / f"evaluations-{n}.txt"
    if not n or not file.is_file():
        return ""
    text = file.read_text(encoding="utf-8")
    return "".join(_PROGRESS.findall(text.split(f"\n{SUMMARY}\n", 1)[0]))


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


def intent_note(
    bundle: list[str] | None, name: str, link: Callable[[int], str] | None = None
) -> str:
    """``named by intent ID, bundle.md line N`` for the intent of the bundle that lists the
    evaluation `name`; empty if none does. `link` gives the HTML of the file name for a
    line, so that a page can link it."""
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
        file = link(said + 1) if link else "<code>bundle.md</code>"
        return f" &middot; named by intent {esc(title)}, {file} line {said + 1}"
    return ""


def _history(run: Run) -> str:
    """The attempts of `run` in words, for a reader who does not see the marks."""
    parts = []
    for attempt in run.attempts:
        if attempt.wrote_module:
            total = (
                attempt.evaluations_passed
                + attempt.evaluations_failed
                + attempt.evaluations_errors
            )
            parts.append(
                f"attempt {attempt.n}: {attempt.evaluations_passed} of {total} passed"
            )
        else:
            why = f" ({attempt.candidate_class})" if attempt.candidate_class else ""
            parts.append(f"attempt {attempt.n}: no module written{why}")
    return "; ".join(parts) or "no attempt"


def overview(runs: list[tuple[Run, str]]) -> str:
    """The table of all runs of a page: the name, the unit, the marks, the final count.

    Args:
        runs: For each run, in the order of the page, the run and where it is asked: the
            item, or that the tool decided it.

    Returns:
        str: The HTML.
    """
    out = []
    for run, asked in runs:
        final = run.final
        count = "no module was written"
        if final:
            failed = final.evaluations_failed + final.evaluations_errors
            total = failed + final.evaluations_passed
            count = f"{failed} of {total} fail"
            if final.evaluations_skipped:
                count += f", {final.evaluations_skipped} did not run"
        label = _history(run)
        out.append(
            f"<tr><td>{esc(run.name)}</td><td><code>{esc(run.unit)}</code></td>"
            f"<td>{strip(run, label) or esc(label)}</td><td>{esc(count)}</td>"
            f"<td>{esc(asked)}</td></tr>"
        )
    return (
        '<h3>The runs</h3><table class="ov"><tr><th>Run</th><th>Unit</th>'
        "<th>Evaluations of each attempt</th><th>Final attempt</th><th>Asked in</th></tr>"
        f'{"".join(out)}</table>'
        + legend(
            "".join(o or "n" for run, _ in runs for o in _outcomes(run)),
            "One mark is one evaluation, in the order of the run of pytest.",
        )
    )
