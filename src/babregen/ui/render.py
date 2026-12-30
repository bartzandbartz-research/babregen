# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The three parts of the page as HTML: the conversation, the panel and the open question.

Every text is escaped here. The sentences about an advice and the time are those of
`babregen.walk`.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from html import escape

from babregen.chart import figure, row, short_name
from babregen.ui.markup import Find, inline, link, number_links, rich
from babregen.walk import (
    COMPARE_SAID,
    OPEN_SAID,
    READ_SAID,
    SQUARES_SAID,
    TRUST_SAID,
    advice_said,
    ids_said,
    progress_said,
    runs_said,
    second_said,
    thinks_said,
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


def talk_html(lines: Sequence[str], find: Find = {}.get) -> str:
    """The conversation so far; in the second part of the judgements mostly folded.

    Args:
        lines: The sentences in their order.
        find: What gives the place of a file or test that they name.

    Returns:
        str: The HTML.

    Examples:
        ```{python}
        from babregen.ui.render import talk_html

        print(talk_html(["Model loaded: <m>."]))
        ```
    """
    blocks = [f'<div class="said">{rich(line, find)}</div>' for line in lines]
    part = next((n for n, x in enumerate(lines) if x.startswith("Part 2:")), None)
    if part is None:
        return "".join(blocks)
    cut = len(lines) - 1 if any("Your answer:" in x for x in lines[part:]) else part
    said = "What was said before"
    return _fold(said, "".join(blocks[:cut]), False) + "".join(blocks[cut:])


def _row(kind: str, line: str) -> str:
    """One line of code or of a diff, marked by its first characters."""
    mark = ""
    if kind == "code" and line.startswith(">"):
        mark = " mark"
    elif kind == "change":
        mark = {"+": " add", "-": " del"}.get(line[:1], "")
    elif kind == "diff" and not line.startswith(("--- ", "+++ ")):
        mark = {"+": " add", "-": " del", "@": " hunk"}.get(line[:1], "")
    return f'<span class="line{mark}">{escape(line)}</span>'


def _fold(summary: str, body: str, opened: object, kind: str = "group") -> str:
    state = " open" if opened else ""
    return (
        f'<details class="{kind}"{state}><summary>{summary}</summary>{body}</details>'
    )


def _mark(said: object) -> str:
    return f' <span class="marked">{escape(str(said))}</span>' if said else ""


def _failed(piece: Mapping, find: Find) -> str:
    """The failed evaluations, one line each."""
    rows = {one["name"]: one for group in piece["groups"] for one in group["rows"]}
    shown = ""
    for one in rows.values():
        cases = ", ".join(one["cases"])
        cases = f", {len(one['cases'])} cases: {cases}" if cases else ""
        line = f'<span class="plain">{escape(one["line"])}</span>'
        shown += f"<p>{link(one['name'], one['test'])}{escape(cases)}{line}</p>"
    return f'<section class="piece"><h3>What failed</h3>{_p(piece["said"])}{shown}</section>'


def _bundle(piece: Mapping, find: Find, ids: Sequence[str], tip: str) -> str:
    """The records that a model was given, as sections that fold."""

    def head(part: Mapping) -> str:
        name = inline(part["name"], find, ids, tip)
        return (
            f'{name} <span class="count">{part["count"]} lines</span>'
            f"{_mark(part['mark'])}"
        )

    def body(part: Mapping) -> str:
        whole = f'<div class="prose">{rich(part["body"], find, ids, tip)}</div>'
        if not part["window"]:
            return whole
        passage = _body("code", part["window"], find, ids, tip)
        return passage + _fold("The whole section", whole, False)

    def entry(part: Mapping) -> str:
        fields = "".join(
            f"<dt>{escape(label)}</dt><dd>{inline(value, find, ids, tip)}</dd>"
            for label, value in part["fields"]
        )
        opened = link("Open this item", part["at"]) if part["at"] else ""
        return _fold(head(part), f"<dl>{fields}</dl><p>{opened}</p>", part["open"])

    shown = "".join(
        _fold(
            head(part),
            "".join(map(entry, part["entries"])) if "entries" in part else body(part),
            part["open"],
        )
        for part in piece["sections"]
    )
    path = str(piece["path"])
    return (
        f'<section class="piece"><h3>{escape(piece["title"])} <span class="file">'
        f"({link(path, path)})</span></h3>{_p(piece['said'])}{shown}</section>"
    )


def _piece(
    piece: Mapping,
    text: str,
    find: Find,
    ids: Sequence[str] = (),
    tip: str = "",
) -> str:
    """One piece of evidence; its file is a link that opens it at its line."""
    if piece.get("kind") == "failed":
        return _failed(piece, find)
    if piece.get("kind") == "bundle":
        return _bundle(piece, find, ids, tip)
    if piece.get("kind") == "words":
        text = inline(text, find, ids, tip)
        for mark, tag in ((r"\[-(.*?)-\]", "del"), (r"[{][+](.*?)[+][}]", "ins")):
            text = re.sub(mark, rf"<{tag}>\1</{tag}>", text)
        return f'<section class="piece"><h3>{escape(piece["title"])}</h3><p>{text}</p></section>'
    title = inline(str(piece["title"]), find)
    if path := str(piece.get("path") or ""):
        at = f"{path}:{piece['line']}" if piece.get("line") else path
        named = link(str(piece.get("file") or path), at)
        title += f' <span class="file">({named})</span>'
    elif piece.get("file"):
        title += f' <span class="file">({escape(str(piece["file"]))})</span>'
    kind = str(piece.get("kind", "text"))
    more = ""
    if piece.get("unfold") and text != piece["text"]:
        summary = escape(str(piece["unfold"]))
        whole = _body(kind, str(piece["text"]), find, ids, tip)
        more = f"<details><summary>{summary}</summary>{whole}</details>"
    body = _body(kind, text, find, ids, tip)
    return f'<section class="piece"><h3>{title}</h3>{body}{more}</section>'


def _body(kind: str, text: str, find: Find, ids: Sequence[str], tip: str) -> str:
    """Code and differences line by line, every other text rendered."""
    if kind == "text":
        return f'<div class="prose">{rich(text, find, ids, tip)}</div>'
    rows = "".join(_row(kind, line) for line in text.split("\n"))
    return f'<pre class="{escape(kind)}">{rows}</pre>'


def _ids(decision: Mapping) -> tuple[list[str], str]:
    """The ids of intent items that a question may name, and what such an id is."""
    said = ids_said(decision)
    return (decision["ids"] if said else []), said


def _evidence(decision: Mapping, find: Find) -> str:
    ids, said_ids = _ids(decision)
    shown = [
        _piece(p, str(p.get("short", p["text"])), find, ids, said_ids)
        for p in decision["evidence"]
    ]
    whole = decision.get("whole", [])
    compare = any(p.get("against") and p.get("path") for p in whole)
    if compare:
        shown.append(_button("Compare in VS Code", compare=1))
    said = [OPEN_SAID] if any(p.get("path") for p in decision["evidence"]) else []
    said += [COMPARE_SAID] if compare else []
    said += [said_ids] if said_ids and decision.get("place") != "gate" else []
    if said:  # above the pieces, so that it is read before anything is pressed
        shown.insert(0, "".join(_p(line, "key") for line in said))
    if whole:
        full = "".join(_piece(p, str(p["text"]), find, ids, said_ids) for p in whole)
        shown.append(f"<details><summary>The whole case</summary>{full}</details>")
    return "".join(shown)


def _chart(state: Mapping) -> str:
    units = state.get("results", {}).get("units", [])
    running = state.get("running") or {}
    rows, both = [], any(u["bundle"] == "before" for u in units)
    for unit in units:
        model = unit.get("model", "")
        name = short_name(unit["unit"], unit["bundle"], model, both)
        now = running.get("what") == "rebuild" and (
            running["unit"],
            running["bundle"],
            running.get("model", ""),
        ) == (unit["unit"], unit["bundle"], model)
        rows.append(f"<h3>{escape(name)}</h3>{row(unit, now)}{_p(unit['sentence'])}")
    if not rows:
        return ""
    about, *after = runs_said(units)
    return (
        f"<h2>The runs</h2>{_p(about)}{_p(SQUARES_SAID, 'key')}{''.join(rows)}"
        f"{''.join(_p(said) for said in after)}"
    )


def panel_html(state: Mapping, now: float, find: Find = {}.get) -> str:
    """The panel: the evidence of the open question, the plan, the account of a finished
    study, or what runs and the runs.

    Args:
        state: The state document (`babregen.state.document`).
        now: The time as seconds since 1970, for the clock of what runs.
        find: What gives the place of a file or test that is named.

    Returns:
        str: The HTML, empty if there is nothing to show.

    Examples:
        ```{python}
        from babregen.ui.render import panel_html

        print(panel_html({"decision": {"plan": [("units", "calc")]}}, 0.0))
        ```
    """
    decision = state.get("decision") or {}
    if decision.get("steps"):
        ids, tip = _ids(decision)
        guide = "".join(f"<li>{escape(line)}</li>" for line in decision["steps"][2])
        shown = ["", _button("Compare in VS Code", compare=1) + _p(OPEN_SAID, "key")]
        for p in decision["evidence"][:0:-1]:
            made = _piece(p, p.get("brief", p["text"]), find, ids, tip)
            shown[bool(p.get("behind"))] = made + shown[bool(p.get("behind"))]
        first, more = shown
        more = _fold("More: all failed checks, all records, the rebuild", more, False)
        return f"<h2>Look here, in this order</h2><ol>{guide}</ol>{first}{more}"
    if decision.get("evidence"):
        return _evidence(decision, find)
    if plan := decision.get("plan"):
        rows = "".join(
            f"<tr><th>{escape(name)}</th><td>{escape(value)}</td></tr>"
            for name, value in plan
        )
        return f"<h2>The plan</h2><table>{rows}</table>"
    if account := state.get("account"):
        title, _, rest = rich(account["text"], find).partition("</h2>")
        return f"{title}</h2>{figure(state['results']['units'])}{rest}"  # the chart
    running = state.get("running")
    shown = ""
    if running and running["what"] != "advice":
        shown = _p(state["headline"], "running") + _p(progress_said(running, now))
    return shown + _chart(state)


def _choices(decision: Mapping, find: Find) -> str:
    hidden = ("case",) if decision.get("finish") else ("case", "stop")
    options = [o for o in decision["options"] if o["key"] not in hidden]
    if decision.get("multiple"):
        boxes = "".join(
            f'<label><input type="checkbox" value="{escape(o["key"])}"> '
            f"{escape(o['label'])}</label>"
            for o in options
        )
        return f'<div class="choices">{boxes}{_button("Submit", several=1)}</div>'
    buttons, brief = [], decision.get("place") == "gate"  # its evidence is beside it
    for number, option in enumerate(options, 1):
        hint = option.get("brief" if brief else "hint", "")
        hint = hint and f'<span class="hint">{inline(hint, find)}</span>'
        if (example := option.get("example")) and not brief:
            hint += f'<span class="hint">Example: {inline(example, find)}</span>'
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
            "<button>Submit</button></form>"
        )
    return f'<div class="choices">{"".join(buttons)}</div>{form}'


def _window(window: Mapping, find: Find, ids: Sequence[str], tip: str) -> str:
    """The questions of the person with the answers of the model, and the line for a next
    one."""
    shown = ["<h3>Ask the model</h3>"]
    for one in window["said"]:
        if one["problem"]:
            body = _p(f"No answer: {one['problem']}.", "key")
        else:
            body = rich(one["answer"], find, ids, tip)
            body = number_links(body, window["places"]) + _p(READ_SAID, "key")
        shown.append(f'<div class="qa">{_p(one["question"], "asked")}{body}</div>')
    shown.append(
        '<form class="ask"><input name="question" autocomplete="off" required '
        'aria-label="Your question to the model" placeholder="What do you want to '
        'understand?"><button>Ask</button></form>'
    )
    return f'<div class="window">{"".join(shown)}{_p(TRUST_SAID, "key trust")}</div>'


def _focus(decision: Mapping, find: Find) -> str:
    """A failed rebuild: the facts and one question at a time; the evidence is beside."""
    (ids, tip), facts = _ids(decision), decision["evidence"][0]
    rows = "".join(
        f"<dt>{label}</dt><dd>{inline(text, find, ids, tip)} {at and link(words, at)}</dd>"
        for label, text, at, words in facts["rows"]
    )
    question, answers, _ = decision["steps"]
    bold = "<b>{}</b>{}{}".format
    buttons = "".join(
        _button(bold(*escape(label).partition(":")), choice=key, reason=1)
        for label, key in (*answers, ("Cannot decide", "undecided"))
    )
    more = [o for o in decision["options"] if o["key"] in ("again", "case")]
    links = "".join(_button(escape(o["label"]), choice=o["key"]) for o in more)
    advice = inline(thinks_said(decision), find, ids, tip)
    return (
        f'<dl>{rows}</dl><p class="advice">{advice}</p><p class="question">{question}'
        f'</p><div class="choices">{buttons}</div><form class="reason" hidden><input '
        'name="reason" size="34" aria-label="Why" placeholder="Why? (you need not say)">'
        f'<button>Submit this answer</button></form><p class="links">{links}</p>'
    )


def ask_html(
    state: Mapping, turn: int, now: float, elsewhere: int = 0, find: Find = {}.get
) -> str:
    """The open question with its advice and its choices, or the model that is asked.

    Args:
        state: The state document with the question under ``decision``.
        turn: The number of the question in this program, which an answer names.
        now: The time as seconds since 1970, for the clock of a request to the model.
        elsewhere: The process in whose terminal the question waits; then it has no
            buttons.
        find: What gives the place of a file or test that is named.

    Returns:
        str: The HTML, empty if nothing is asked.

    Examples:
        ```{python}
        from babregen.ui.render import ask_html

        asked = {"id": "plan", "question": "Start?", "options": []}
        print(ask_html({"decision": asked}, 1, 0.0))
        ```
    """
    decision = state.get("decision")
    running = state.get("running") or {}
    asking = running.get("what") in ("question", "advice")
    if not decision:
        return _p(progress_said(running, now), "busy") if asking else ""
    total = decision.get("total", 1)
    shown = []
    if total > 1:
        shown.append(_p(f"Question {decision['position']} of {total}", "number"))
    ids, tip = _ids(decision)

    def said_as(text: str, kind: str) -> str:
        return f'<div class="{kind}">{rich(text, find, ids, tip)}</div>'

    focus = (steps := bool(decision.get("steps"))) or decision.get("focus")
    shown.append(said_as(str(decision["question"]).split("\n")[0], "question"))
    if "advice" in decision and not steps:
        shown.append(said_as(advice_said(decision["advice"]), "advice"))
    if (second := decision.get("second")) and not steps:
        said = second_said(second, decision.get("differ"))
        shown.append(said_as(said, "advice"))
    if elsewhere:
        shown.append(
            _p(
                f"This question waits in the terminal of process {elsewhere}. Stop "
                "babregen there with Ctrl-C to answer here."
            )
        )
    else:
        choices = _focus(decision, find) if steps else _choices(decision, find)
        shown.append(f"<fieldset disabled>{choices}</fieldset>" if asking else choices)
        if asking:
            said = escape(progress_said(running, now))
            stop = _button("Stop", hush=1) * (running["what"] == "question")
            at = len(shown) if stop else 2  # a second advice: under the question
            shown.insert(at, f'<p class="thinking">{said} {stop}</p>')
        if "window" in decision:
            box = _window(decision["window"], find, ids, tip)
            if focus:
                box = _fold("Ask the model", box, decision["window"]["said"])
            shown.append(f"<fieldset disabled>{box}</fieldset>" if asking else box)
        if given := decision.get("answered"):
            buttons = [
                _button(f"Change this answer: {escape(a['said'])}", change=a["id"])
                for a in given
            ]
            shown += buttons[-1:] if steps else []
            shown.append(_fold("Your answers so far", "".join(buttons), False))
        shown.append('<p class="problem" role="alert"></p>')
    return (
        f'<section data-turn="{turn}" data-id="{escape(decision["id"])}"'
        f"{' class="focus"' if focus else ''}>"
        f"{''.join(shown)}</section>"
    )
