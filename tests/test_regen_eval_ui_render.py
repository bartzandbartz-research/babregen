# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of the three parts of the page (`babregen.ui.render`)."""

from __future__ import annotations

from pathlib import Path

import pytest

from babregen.decide import words
from babregen.ui import render
from babregen.ui.render import ask_html, panel_html, talk_html

pytestmark = pytest.mark.regen

BAD = "<script>alert('x')</script>"
OPTIONS = [
    {"key": "evaluation-gap", "label": "Evaluation gap", "hint": ""},
    {"key": "harmless", "label": "Harmless change", "hint": ""},
    {"key": "case", "label": "show the whole case in the editor", "reason": False},
]


def piece(kind: str, text: str, **more: object) -> dict:
    return {"title": "The code", "kind": kind, "text": text, "path": ""} | more


def question(**more: object) -> dict:
    return {
        "id": "gate-calc-6",
        "question": "What is it?",
        "options": OPTIONS,
        "needs_reason": True,
        "advice": {"answer": "harmless", "reason": "One result."},
        "evidence": [piece("code", "  1  x")],
        "position": 2,
        "total": 4,
    } | more


def test_every_text_is_escaped():
    bad = piece("code", BAD, title=BAD, file=BAD, path=BAD)
    asked = question(
        id=BAD,
        question=BAD,
        options=[{"key": BAD, "label": BAD, "hint": BAD}],
        advice={"answer": BAD, "reason": BAD},
        evidence=[bad, piece("text", BAD, inline=True, title=BAD)],
        whole=[bad],
    )
    unit = {
        "unit": BAD,
        "bundle": BAD,
        "outcomes": [],
        "stop": "open",
        "sentence": BAD,
    }
    state = {"decision": asked, "headline": BAD}
    running = {"headline": BAD, "running": {"what": "mutation", "done": BAD}}
    made = [
        talk_html([BAD]),
        ask_html(state, 1, 0.0),
        panel_html(state, 0.0),
        panel_html(running | {"results": {"units": [unit]}}, 0.0),
        panel_html({"decision": {"plan": [[BAD, BAD]]}}, 0.0),
    ]
    for html in made:
        assert "<script" not in html and "&lt;script&gt;" in html
        assert " style=" not in html and " on" + "click=" not in html


def test_marked_and_changed_lines_have_their_classes():
    code = piece("code", "  1  def f():\n> 2      return 1", path="calc.py")
    diff = piece("diff", "--- original\n+++ rebuild\n@@\n-a\n+b\n+c\n d")
    html = panel_html({"decision": {"evidence": [code, diff]}}, 0.0)
    assert html.count("line mark") == 1
    assert html.count('line del">-a<') == 1 and html.count("line add") == 2
    assert html.count("line hunk") == 1
    assert 'data-at="calc.py">calc.py</a>' in html and html.count("data-at=") == 1
    assert "Compare" not in html and "whole case" not in html
    whole = piece("diff", "-a", path="run/calc-1.py", against="calc.py")
    html = panel_html({"decision": {"evidence": [code], "whole": [whole]}}, 0.0)
    assert "Compare in VS Code" in html and "The whole case" in html


def test_the_chart_has_a_square_for_each_run_and_the_rate_of_a_stopped_arm():
    # nothing in the pane is wider than the pane, so a chart with long names shrinks
    css = (Path(render.__file__).parent / "static/app.css").read_text()
    assert "#panel > *, #talk > * { max-width: min(62rem, 100%); }" in css
    units = [
        {
            "unit": "pkg.update",
            "bundle": "full",
            "outcomes": [True, False, None],
            "stop": "runs",
            "rate": 0.5,
            "low": 0.1,
            "high": 0.9,
            "sentence": "1 of 2 runs failed.",
        },
        {
            "unit": "pkg.sample",
            "bundle": "full",
            "outcomes": [True],
            "stop": "open",
            "rate": None,
            "sentence": "0 of 1 runs failed so far.",
        },
    ]
    running = {
        "what": "rebuild",
        "unit": "pkg.sample",
        "bundle": "full",
        "started": "2026-01-01T10:00:00Z",
        "hours_used": 0.0,
        "left_seconds": 3600.0,
        "expected_seconds": 600.0,
    }
    state = {"results": {"units": units}, "running": running, "headline": "Now."}
    html = panel_html(state, 1767261960.0)
    assert "This rebuild: 6 min, about 10 min expected." in html
    assert html.count("<rect") == 5 and html.count('class="rate"') == 1
    for name, number in (("ok", 2), ("bad", 1), ("out", 1), ("now", 1)):
        assert html.count(f'<rect class="{name}"') == number
    assert html.count('class="cross"') == 1
    assert "1 of 2 runs failed." in html and "<h3>update</h3>" in html
    assert "Each square is one run." in html and "A run is one attempt" in html
    assert "What to do now: nothing." in html
    # in a study of two models a row names its model, and only that model's run is running
    two = [units[1] | {"model": name} for name in ("one", "two")]
    state["results"] = {"units": two}
    state["running"] = running | {"model": "two"}
    html = panel_html(state, 1767261960.0)
    assert "<h3>sample (one)</h3>" in html and "<h3>sample (two)</h3>" in html
    assert html.count('<rect class="now"') == 1


def test_the_question_has_numbered_choices_and_none_is_marked():
    second = {"answer": "evaluation-gap", "reason": "No call."}
    state = {"decision": question(second=second, differ=True)}
    html = ask_html(state, 7, 0.0)
    assert 'data-turn="7"' in html and "Question 2 of 4" in html
    assert "Advice: Harmless change. One result." in html
    assert "The second answer differs: Evaluation gap. No call." in html
    assert html.count("data-choice=") == 2 and "whole case" not in html
    assert html.count('data-reason="1"') == 2 and "picked" not in html
    waiting = ask_html(state, 7, 0.0, elsewhere=4711)
    assert "<button" not in waiting and "terminal of process 4711" in waiting
    many = question(multiple=True, needs_reason=False, total=1)
    assert ask_html({"decision": many}, 1, 0.0).count('type="checkbox"') == 2
    asking = {"what": "advice", "started": "2026-01-01T10:00:00Z"}
    assert "The model is working: 6 min 0 s" in ask_html(
        {"running": asking}, 1, 1767261960.0
    )
    assert ask_html({}, 1, 0.0) == ""


def test_the_end_has_no_second_button_to_stop():
    stop = {"key": "stop", "label": "stop babregen"}
    on = {"key": "go on", "label": "go on"}
    ask = {"id": "end", "question": "babregen waits for you.", "options": [on, stop]}
    html = ask_html({"decision": ask}, 2, 0.0)
    assert 'data-choice="go on"' in html and "stop babregen" not in html


def test_a_choice_shows_its_hint_below_its_words():
    options = [{"key": "harmless", "label": "missing", "hint": "A test is missing."}]
    html = ask_html({"decision": question(options=options)}, 1, 0.0)
    assert 'missing<span class="hint">A test is missing.</span></button>' in html
    # a question about a change has its evidence beside it: one brief line, no example
    options = [
        options[0] | {"brief": "No difference.", "example": "x"},
        {"key": "again"} | {"label": "again", "hint": "Once more."},
    ]
    html = ask_html({"decision": question(options=options, place="gate")}, 1, 0.0)
    assert 'missing<span class="hint">No difference.</span></button>' in html
    assert "Example" not in html and "Once more." not in html
    asked = question(place="gate", ids=["PAR-1"], unit="pkg.calc")
    assert "are the intent items" not in panel_html({"decision": asked}, 0.0)


def test_a_part_of_a_function_unfolds_to_the_whole():
    part = piece("code", "def f():\n    return 1", short="return 1", unfold="All of it")
    html = panel_html({"decision": {"evidence": [part]}}, 0.0)
    assert "<details><summary>All of it</summary>" in html and "def f():" in html
    html = panel_html({"decision": {"evidence": [part | {"short": part["text"]}]}}, 0.0)
    assert "<details>" not in html


def test_a_line_says_what_the_buttons_of_the_editor_do():
    code = piece("code", "  1  x", path="calc.py")
    html = panel_html({"decision": {"evidence": [code]}}, 0.0)
    assert html.index("opens at its line") < html.index("<a ")
    assert "side by side" not in html
    diff = piece("diff", "-a", path="run/calc-1.py", against="calc.py")
    html = panel_html({"decision": {"evidence": [code], "whole": [diff]}}, 0.0)
    assert "side by side" in html
    html = panel_html({"decision": {"evidence": [piece("text", "x")]}}, 0.0)
    assert "VS Code" not in html


def test_the_marks_of_a_text_are_rendered_and_names_are_links():
    asked = question(
        question="Why did `add` fail against PAR-1?", ids=["PAR-1"], unit="pkg.calc"
    )
    html = ask_html({"decision": asked}, 1, 0.0)
    assert "`" not in html and 'class="id"' in html
    panel = panel_html({"decision": asked}, 0.0)
    assert (
        "PAR-1, PAR-2, ... are the intent items of the unit calc: each is one" in panel
    )


def test_what_failed_is_one_line_each_and_no_record_is_open():
    row = {
        "name": "test_add",
        "cases": ["1", "2"],
        "line": "wrong value: expected <2>, got 3",
        "test": "tests/t.py:5",
    }
    failed = {"title": "What failed", "kind": "failed", "said": "s"}
    records = {
        "title": "The records",
        "kind": "bundle",
        "said": "All of it.",
        "path": "r.md",
        "sections": [
            {
                "name": "Purpose",
                "count": 1,
                "open": False,
                "mark": "",
                "body": "Adds `a`.",
                "window": "",
            }
        ],
    }
    same = {"short": "s", "text": "s"}
    groups = [{"rows": [row]}, {"rows": [row]}]
    made = question(evidence=[failed | same | {"groups": groups}, records | same])
    html = panel_html({"decision": made}, 0.0)
    assert html.count("2 cases: 1, 2") == 1 and 'data-at="tests/t.py:5"' in html
    assert "expected &lt;2&gt;" in html and "<details open" not in html
    assert (
        "Purpose" in html
        and "Adds <code>a</code>." in html
        and 'data-at="r.md"' in html
    )


def test_a_failed_rebuild_shows_three_facts_one_question_and_the_evidence_beside():
    rows = [
        ["The test expected", "a sum", "tests/t.py:5", "test_add"],
        ["The records say", "CAL-1: Adds.", "r.md:3", "open the item"],
    ]
    facts = {"title": "Three facts", "kind": "facts", "rows": rows}
    behind = {"title": "Behind", "kind": "code", "text": "x = 1", "more": True}
    printed = behind | {"text": "E boom", "brief": "2 lines.", "unfold": "Show them"}
    whole = behind | {"text": "y = 2", "behind": True}
    made = question(
        evidence=[facts, behind, printed, whole],
        steps=words.STEPS["check"],
        unit="pkg.calc",
        ids=["CAL-1"],
        advice={"answer": "model-gap", "reason": "One. Two. Three."},
        answered=[{"id": "coding-x", "said": "calc: Model gap"}],
    )
    beside = panel_html({"decision": made}, 0.0)
    assert "x = 1" in beside and "a sum" not in beside
    assert beside.index("Look here, in this order") < beside.index("x = 1")
    assert "<li>The test: read its marked line." in beside
    more = beside.index("<summary>More: all failed checks")
    assert (
        beside.index("x = 1") < beside.index("2 lines.") < more < beside.index("y = 2")
    )
    assert beside.index("<summary>Show them</summary>") < beside.index("E boom") < more
    html = ask_html({"decision": made}, 1, 0.0)
    assert "x = 1" not in html
    assert html.index("a sum") < html.index("The model thinks: Model gap.")
    assert "Three." not in html and "data-next" not in html
    for label, verdict in (
        ("Record gap", "record-gap"),
        ("Model gap", "model-gap"),
        ("Overstrict evaluation", "overstrict-evaluation"),
        ("Cannot decide", "undecided"),
    ):
        assert f'data-choice="{verdict}" data-reason="1"><b>{label}</b>' in html
    assert "<b>Model gap</b>: The records say it" in html
    # a verdict is chosen first and sent with its reason by a button of its own
    assert html.index('<form class="reason" hidden>') > html.index("Cannot decide")
    assert "<button>Submit this answer</button>" in html
    assert (
        "data-reason" not in html.split('class="links"')[1]
    )  # a request is sent at once
    assert "Change this answer: calc: Model gap" in html


def test_the_second_part_folds_what_was_said_before():
    lines = ["Hello.", "Question 1 of 1. Your answer: Harmless change.", "Part 2: now."]
    html = talk_html(lines)
    assert "What was said before" in html and html.endswith("Part 2: now.</p></div>")


def test_a_suggestion_has_its_question_on_top_as_a_failed_rebuild_has():
    asked = {"id": "suggest-a", "question": "Suggestion 1 of 2.", "options": []}
    assert 'class="focus"' not in ask_html({"decision": asked}, 1, 0.0)
    html = ask_html({"decision": asked | {"focus": True}}, 1, 0.0)
    assert 'data-id="suggest-a" class="focus">' in html
    # the reason of an answer is sent with a button named Submit, under its field
    asked["options"] = [{"key": "accept", "label": "accept it"}]
    html = ask_html({"decision": asked | {"needs_reason": True}}, 1, 0.0)
    assert "<button>Submit</button></form>" in html and ">Answer<" not in html
    css = (Path(render.__file__).parent / "static/app.css").read_text()
    assert ".focus form.reason:has(> input):not([hidden])" in css


def test_the_borders_between_the_parts_are_dragged():
    static = Path(render.__file__).parent / "static"
    page, css = (static / "index.html").read_text(), (static / "app.css").read_text()
    script = (static / "app.js").read_text()
    # one border between the conversation and the question, one between the columns
    assert page.index('id="talk"') < page.index('id="high" class="bar"')
    assert page.index('id="high"') < page.index('id="ask"') < page.index('id="wide"')
    assert page.index('id="wide" class="bar"') < page.index('id="panel"')
    assert "#wide { width: 5px; cursor: col-resize; }" in css
    assert "#high { height: 5px; cursor: row-resize; }" in css
    assert "#left:has(#ask:empty) #high { display: none; }" in css  # nothing to part
    assert "flex: 0 0 var(--high); max-height: none;" in css
    assert 'left.style.setProperty("--high"' in script
    assert "gridTemplateColumns = `${width}px auto minmax(0, 1fr)`" in script
    assert "bar.onpointerup = () => (bar.onpointermove = null);" in script


def test_the_window_shows_the_answers_their_trust_and_the_wait():
    window = {
        "said": [
            {
                "question": "Why <b>?",
                "answer": "Rebuild line 3 does it.",
                "problem": "",
            },
            {"question": "And?", "answer": "", "problem": "stopped"},
        ],
        "places": {"": "runs/calc-1.py"},
    }
    state = {"decision": question(window=window)}
    html = ask_html(state, 1, 0.0)
    assert "Ask the model" in html and '<form class="ask">' in html
    assert "Why &lt;b&gt;?" in html and "No answer: stopped." in html
    assert 'data-at="runs/calc-1.py:3">3</a>' in html
    assert html.count("Read, not run. Open the lines it names.") == 1
    assert "It runs nothing." in html and "The verdict is yours." in html
    assert html.index('class="choices"') < html.index('class="window"')
    assert "data-hush" not in html and "<fieldset disabled>" not in html
    running = {"what": "question", "started": "1970-01-01T00:00:00+00:00"}
    waiting = ask_html(state | {"running": running | {"thinking": True}}, 1, 12.4)
    assert "The model is thinking, 12 s." in waiting and "data-hush" in waiting
    assert waiting.count("<fieldset disabled>") == 2
    # a second advice: the question stays in view, and it has no button to stop it
    again = ask_html(state | {"running": running | {"what": "advice"}}, 1, 12.4)
    assert again.count("<fieldset disabled>") == 2 and "data-hush" not in again
    assert again.index('class="thinking"') < again.index('class="choices"')
    assert "Ask the model" not in ask_html({"decision": question()}, 1, 0.0)


def test_a_crash_has_one_question_with_the_same_three_verdicts():
    rows = [
        ["The rebuild stopped", "NameError: i", "r.py:2", "open it"],
        ["", "So 2 tests.", "", ""],
    ]
    facts = {"title": "The facts", "kind": "facts", "rows": rows}
    made = question(evidence=[facts], steps=words.STEPS["crash"], unit="p.c", ids=[])
    html = ask_html({"decision": made}, 1, 0.0)
    assert "Which verdict fits this error?" in html
    for label, verdict in (
        ("Model gap", "model-gap"),
        ("Record gap", "record-gap"),
        ("Overstrict evaluation", "overstrict-evaluation"),
        ("Cannot decide", "undecided"),
    ):
        assert f'data-choice="{verdict}" data-reason="1"><b>{label}</b>' in html
    assert "a programming mistake of the model" in html
