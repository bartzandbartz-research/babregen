# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The three parts of the page as HTML: the conversation, the panel and the open question.

Every text is escaped here, and no part holds a script or a style. The sentences about an
advice and about the time are those of the terminal (`babregen.walk`).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from html import escape

from babregen.chart import figure, row, short_name
from babregen.walk import (
    COMPARE_SAID,
    OPEN_SAID,
    SQUARES_SAID,
    advice_said,
    progress_said,
    runs_said,
    second_said,
)

__all__ = ["ask_html", "panel_html", "talk_html"]


def _p(text: object, kind: str = "") -> str:
    named = f' class="{kind}"' if kind else ""
    return f"<p{named}>{escape(str(text))}</p>"


def _button(label: str, **data: object) -> str:
    attributes = "".join(
        f' data-{key}="{escape(str(value))}"' for key, value in data.items()
    )
    return f'<button type="button"{attributes}>{label}</button>'


def talk_html(lines: Sequence[str]) -> str:
    """The conversation so far, one paragraph for each thing that was said.

    Args:
        lines: The sentences in their order.

    Returns:
        str: The paragraphs.

    Examples:
        ```{python}
        from babregen.ui.render import talk_html

        print(talk_html(["Model loaded: <m>."]))
        ```
    """
    return "".join(_p(line) for line in lines)


def _row(kind: str, line: str) -> str:
    """One line of code or of a diff, marked by its first characters."""
    mark = ""
    if kind == "code" and line.startswith(">"):
        mark = " mark"
    elif kind == "diff" and not line.startswith(("--- ", "+++ ")):
        mark = {"+": " add", "-": " del", "@": " hunk"}.get(line[:1], "")
    return f'<span class="line{mark}">{escape(line)}</span>'


def _piece(piece: Mapping[str, object], text: str, number: int = -1) -> str:
    """One piece of evidence; with a `number` and a file it can be opened."""
    title = escape(str(piece["title"]))
    if piece.get("inline"):
        return f"<p><b>{title}:</b> {escape(text)}</p>"
    if piece.get("file"):
        title += f' <span class="file">({escape(str(piece["file"]))})</span>'
    opened = ""
    if number >= 0 and piece.get("path"):
        opened = _button("Open in VS Code", piece=number)
    kind = str(piece.get("kind", "text"))
    more = ""
    if piece.get("unfold") and text != piece["text"]:
        summary = escape(str(piece["unfold"]))
        whole = _pre(kind, str(piece["text"]))
        more = f"<details><summary>{summary}</summary>{whole}</details>"
    return (
        f'<section class="piece"><h3>{title}</h3>{opened}'
        f"{_pre(kind, text)}{more}</section>"
    )


def _pre(kind: str, text: str) -> str:
    rows = "".join(_row(kind, line) for line in text.split("\n"))
    return f'<pre class="{escape(kind)}">{rows}</pre>'


def _evidence(decision: Mapping) -> str:
    shown = [
        _piece(p, str(p.get("short", p["text"])), n)
        for n, p in enumerate(decision["evidence"])
    ]
    whole = decision.get("whole", [])
    compare = any(p.get("against") and p.get("path") for p in whole)
    if compare:
        shown.append(_button("Compare in VS Code", compare=1))
    said = [OPEN_SAID] if any(p.get("path") for p in decision["evidence"]) else []
    said += [COMPARE_SAID] if compare else []
    if said:  # above the pieces, so that it is read before a button is pressed
        shown.insert(0, _p(" ".join(said), "key"))
    if whole:
        full = "".join(_piece(p, str(p["text"])) for p in whole)
        shown.append(f"<details><summary>The whole case</summary>{full}</details>")
    return "".join(shown)


def _chart(state: Mapping) -> str:
    units = state.get("results", {}).get("units", [])
    running = state.get("running") or {}
    rows = []
    for unit in units:
        model = unit.get("model", "")
        name = short_name(unit["unit"], unit["bundle"], model)
        now = running.get("what") == "rebuild" and (
            running["unit"],
            running["bundle"],
            running.get("model", ""),
        ) == (unit["unit"], unit["bundle"], model)
        rows.append(
            f"<h3>{escape(name)}</h3>" f"{row(unit, now)}{_p(unit['sentence'])}"
        )
    if not rows:
        return ""
    about, *after = runs_said(units)
    return (
        f"<h2>The runs</h2>{_p(about)}{_p(SQUARES_SAID, 'key')}{''.join(rows)}"
        f"{''.join(_p(said) for said in after)}"
    )


def _account(text: str, units: list[dict]) -> str:
    """The account: its headings, paragraphs and lists, with the chart below the title."""
    drawn: list[str] = []
    listed: list[str] = []
    for line in [*text.split("\n"), ""]:
        if line.startswith("- "):
            listed.append(f"<li>{escape(line[2:])}</li>")
            continue
        if listed:
            drawn.append(f"<ul>{''.join(listed)}</ul>")
            listed = []
        if line.startswith("# "):
            drawn.append(f"<h2>{escape(line[2:])}</h2>{figure(units)}")
        elif line.startswith("## "):
            drawn.append(f"<h3>{escape(line[3:])}</h3>")
        elif line:
            drawn.append(_p(line))
    return "".join(drawn)


def panel_html(state: Mapping, now: float) -> str:
    """The panel: the evidence of the open question, the plan, the account of a finished
    study, or what runs and the runs.

    Args:
        state: The state document (`babregen.state.document`).
        now: The time as seconds since 1970, for the clock of what runs.

    Returns:
        str: The HTML, empty if there is nothing to show.

    Examples:
        ```{python}
        from babregen.ui.render import panel_html

        unit = {"unit": "core.calc", "bundle": "full", "outcomes": [True, False],
                "stop": "open", "sentence": "1 of 2 runs failed so far."}
        print(panel_html({"results": {"units": [unit]}}, 0.0)[:60])
        ```
    """
    decision = state.get("decision") or {}
    if decision.get("evidence"):
        return _evidence(decision)
    if plan := decision.get("plan"):
        rows = "".join(
            f"<tr><th>{escape(name)}</th><td>{escape(value)}</td></tr>"
            for name, value in plan
        )
        return f"<h2>The plan</h2><table>{rows}</table>"
    if account := state.get("account"):
        return _account(account["text"], state["results"]["units"])
    running = state.get("running")
    shown = ""
    if running and running["what"] != "advice":
        shown = _p(state["headline"], "running") + _p(progress_said(running, now))
    return shown + _chart(state)


def _choices(decision: Mapping) -> str:
    # the panel has the whole case, and the foot of the page has the button to stop
    options = [o for o in decision["options"] if o["key"] not in ("case", "stop")]
    if decision.get("multiple"):
        boxes = "".join(
            f'<label><input type="checkbox" value="{escape(o["key"])}"> '
            f"{escape(o['label'])}</label>"
            for o in options
        )
        return f'<div class="choices">{boxes}{_button("Answer", several=1)}</div>'
    buttons = []
    for number, option in enumerate(options, 1):
        hint = escape(option.get("hint", ""))
        hint = hint and f'<span class="hint">{hint}</span>'
        if example := option.get("example"):
            hint += f'<span class="hint">Example: {escape(example)}</span>'
        reason = decision.get("needs_reason") and option.get("reason", True)
        label = f'<span class="n">{number}</span> {escape(option["label"])}{hint}'
        buttons.append(
            _button(label, choice=option["key"], **({"reason": 1} if reason else {}))
        )
    form = ""
    if decision.get("needs_reason"):
        prompt = escape(str(decision.get("prompt", "Why? One line.")))
        form = (
            f'<form class="reason" hidden><label>{prompt}'
            '<input name="reason" autocomplete="off" required></label>'
            "<button>Answer</button></form>"
        )
    return f'<div class="choices">{"".join(buttons)}</div>{form}'


def ask_html(state: Mapping, turn: int, now: float, elsewhere: int = 0) -> str:
    """The open question with its advice and its choices, or the model that is asked.

    Args:
        state: The state document with the question under ``decision``.
        turn: The number of the question in this program, which an answer names.
        now: The time as seconds since 1970, for the clock of a request to the model.
        elsewhere: The process in whose terminal the question waits; then it has no
            buttons.

    Returns:
        str: The HTML, empty if nothing is asked.

    Examples:
        ```{python}
        from babregen.ui.render import ask_html

        asked = {"id": "plan", "question": "Start?", "options":
                 [{"key": "1", "label": "start this study"}]}
        print(ask_html({"decision": asked}, 1, 0.0))
        ```
    """
    decision = state.get("decision")
    if not decision:
        running = state.get("running") or {}
        if running.get("what") != "advice":
            return ""
        return _p(progress_said(running, now), "busy")
    total = decision.get("total", 1)
    shown = []
    if total > 1:
        shown.append(_p(f"Question {decision['position']} of {total}", "number"))
    shown.append(_p(decision["question"], "question"))
    if "advice" in decision:
        shown.append(_p(advice_said(decision["advice"]), "advice"))
    if second := decision.get("second"):
        said = second_said(second, decision.get("differ"))
        shown.append(_p(said, "advice"))
    if elsewhere:
        shown.append(
            _p(
                f"This question waits in the terminal of process {elsewhere}. Stop "
                "babregen there with Ctrl-C to answer here."
            )
        )
    else:
        shown.append(_choices(decision))
        shown.append('<p class="problem" role="alert"></p>')
    return (
        f'<section data-turn="{turn}" data-id="{escape(decision["id"])}">'
        f"{''.join(shown)}</section>"
    )
