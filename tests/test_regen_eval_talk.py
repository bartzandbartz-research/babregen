# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of the terminal conversation (`babregen.talk`)."""

from __future__ import annotations

import io

import pytest

from babregen.decide import words
from babregen.talk import Terminal

pytestmark = pytest.mark.regen

QUESTION = {
    "question": "What is it?",
    "options": [
        {
            "key": "evaluation-gap",
            "label": "Evaluation gap",
            "hint": "a test is missing.",
        },
        {"key": "harmless", "label": "Harmless change", "hint": ""},
    ],
    "evidence": [{"title": "The code", "text": "return a + b", "file": "calc.py"}],
}


def terminal(*typed: str, interactive: bool = True):
    lines = iter(typed)

    def read(prompt: str) -> str:
        line = next(lines, None)
        if line is None:
            raise EOFError
        return line

    out = io.StringIO()
    return Terminal(read, out, interactive), out


def test_a_line_with_a_question_mark_asks_the_model():
    window = {"said": []}
    asked = QUESTION | {"id": "gate-1", "window": window}
    view, out = terminal("?  ", "? what does it do", "2")
    answer = view.ask(asked)
    assert (answer.choice, answer.reason) == ("ask", "what does it do")
    said = out.getvalue()
    assert "A line that starts with ? is a question to the model." in said
    assert "about 1 in 12" in " ".join(said.split())
    window["said"] = [
        {"question": "what does it do", "answer": "It adds.", "problem": ""}
    ]
    seen = len(out.getvalue())
    assert view.ask(asked).choice == "harmless"
    news = out.getvalue()[seen:]
    assert "It adds.\nRead, not run. Open the lines it names.\n" in news
    assert "return a + b" not in news  # the question is not printed again


def test_ctrl_c_stops_an_answer_and_not_the_terminal():
    view, out = terminal()
    with view.heeding() as stop:
        raise KeyboardInterrupt
    assert stop.is_set() and "Stopped." in out.getvalue()


def test_the_answers_are_numbered_and_anything_else_is_asked_again():
    view, out = terminal("evaluation-gap", "3", "2")
    assert view.ask(QUESTION).choice == "harmless"
    said = out.getvalue()
    assert (
        "  1  Evaluation gap\n     a test is missing.\n" in said
        and "return a + b" in said
    )
    assert said.count("Type a number from the list above") == 2


def test_a_judgement_asks_for_a_reason_in_one_line():
    view, _ = terminal("1", "", "no test calls it")
    answer = view.ask(QUESTION | {"needs_reason": True})
    assert (answer.choice, answer.reason) == ("evaluation-gap", "no test calls it")


def test_several_numbers_answer_a_question_that_takes_several():
    hint = "Type their numbers with spaces between them."
    view, out = terminal("2 1 2")
    assert view.ask(QUESTION | {"multiple": True}).picked == (
        "harmless",
        "evaluation-gap",
    )
    assert hint in out.getvalue()
    view, out = terminal("1")
    view.ask(QUESTION)
    assert hint not in out.getvalue()  # one choice needs no such hint


def test_end_of_input_leaves_the_question_open():
    view, out = terminal()
    assert view.ask(QUESTION) is None
    assert "stays open" in out.getvalue()


def test_without_a_terminal_nothing_is_read():
    view, out = terminal("1", interactive=False)
    assert view.ask(QUESTION) is None
    assert "no terminal" in out.getvalue()


def test_a_headline_is_printed_once():
    view, out = terminal()
    for _ in range(2):
        view.show({"headline": "Testing.", "running": None})
    assert out.getvalue() == "Testing.\n"


def test_evidence_is_cut_to_the_width_of_the_terminal(monkeypatch):
    monkeypatch.setenv("COLUMNS", "30")
    shown = [
        {"title": "Code", "text": "the whole function", "short": "x = " + "1" * 40},
        {"title": "Records", "text": "", "short": "C-1: " + "word " * 40, "wrap": 2},
    ]
    view, out = terminal("1")
    view.ask(QUESTION | {"evidence": shown})
    said = out.getvalue()
    assert "    x = " + "1" * 21 + "…\n" in said and "the whole function" not in said
    records = said.split("Records:\n")[1].split("\n\n")[0].splitlines()
    assert len(records) == 2 and records[1].endswith("…")
    assert all(len(line) <= 30 for line in records)


def test_an_option_that_needs_no_reason_is_not_asked_why():
    view, _ = terminal("2")
    options = [*QUESTION["options"][:1], {"key": "case", "label": "x", "reason": False}]
    answer = view.ask(QUESTION | {"needs_reason": True, "options": options})
    assert (answer.choice, answer.reason) == ("case", "")


def test_the_advice_names_the_label_of_its_verdict():
    view, out = terminal("1")
    advice = {"answer": "harmless", "reason": "Both ways give one result."}
    view.ask(QUESTION | {"advice": advice, "position": 4, "total": 4})
    said = out.getvalue()
    assert "Question 4 of 4. What is it?\n\nAdvice: Harmless change. Both" in said
    assert (
        said.index("Advice:")
        < said.index("return a + b")
        < said.index("  1  Evaluation gap")
    )
    view, out = terminal("1")
    view.ask(QUESTION | {"advice": advice | {"group": 11}})
    assert (
        "Advice for the 11 changes of this place together: Harmless change."
        in out.getvalue()
    )


def test_a_question_without_usable_advice_says_so():
    view, out = terminal("1")
    view.ask(QUESTION | {"advice": None})
    assert "The model gave no usable advice for this case." in out.getvalue()


def test_a_second_answer_is_shown_below_the_first():
    advice = {"answer": "evaluation-gap", "reason": "No call."}
    second = {"answer": "harmless", "reason": "Both give one result."}
    view, out = terminal("1")
    view.ask(QUESTION | {"advice": advice, "second": second, "differ": True})
    said = " ".join(out.getvalue().split())
    assert "The second answer differs: Harmless change. Both give one result." in said
    assert "The model is not sure here, so decide from the lines below." in said
    view, out = terminal("1")
    view.ask(QUESTION | {"advice": advice, "second": advice, "differ": False})
    said = " ".join(out.getvalue().split())
    assert "The second answer is the same." in said and "weak support" in said
    view, out = terminal("1")
    view.ask(QUESTION | {"advice": advice, "second": second, "differ": None})
    assert "The model gave no usable second answer." in out.getvalue()


def test_a_question_that_waits_has_a_call_that_the_answer_takes_back(monkeypatch):
    calls = []

    class Due:
        def __init__(self, text, out):
            calls.append(text)

        def cancel(self):
            calls.append("cancelled")

    monkeypatch.setattr("babregen.talk.call_later", Due)
    view, _ = terminal("1")
    view.show({"headline": "Model loaded.", "project": "samplepkg"})
    view.ask(QUESTION)
    assert calls == ["samplepkg: a question waits for you.", "cancelled"]
    view, _ = terminal(interactive=False)
    view.ask(QUESTION)
    assert len(calls) == 2  # nobody can answer, so nobody is called


def test_w_prints_the_whole_of_what_the_screen_shows_in_part():
    part = {"title": "The code", "text": "def f():\n    return 1", "short": "return 1"}
    shown = [part | {"unfold": "The whole function"}]
    view, out = terminal("w", "1")
    assert view.ask(QUESTION | {"evidence": shown}).choice == "evaluation-gap"
    said = out.getvalue()
    assert "Type w and press return" in said
    assert "The whole function (The code):\ndef f():\n    return 1\n" in said
    assert said.count("  1  Evaluation gap") == 2
    view, out = terminal("w", "1")
    view.ask(QUESTION)
    assert "Type w" not in out.getvalue() and "Type a number" in out.getvalue()


def test_a_piece_with_a_file_says_how_to_open_it():
    part = {"title": "The code", "text": "x", "path": "calc.py", "line": 3}
    diff = {
        "title": "Diff",
        "text": "-a",
        "path": "run/calc-1.py",
        "against": "calc.py",
    }
    view, out = terminal("1")
    view.ask(QUESTION | {"evidence": [part], "whole": [diff]})
    said = out.getvalue()
    assert "command code needed): code --goto calc.py:3\n" in said
    assert "code --diff calc.py run/calc-1.py\n" in said
    view, out = terminal("1")
    view.ask(QUESTION)
    assert "code --" not in out.getvalue()


def test_a_hyphen_does_not_break_an_id(monkeypatch):
    view, out = terminal()
    view.show({"headline": "x " * 40 + 'the block with id "gate-samplepkg-10"'})
    assert "gate-samplepkg-10" in out.getvalue()


def test_c_takes_an_earlier_answer_back():
    given = [{"id": "gate-calc-6", "said": "the changes M002 of calc: Harmless change"}]
    view, out = terminal("c", "1")
    answer = view.ask(QUESTION | {"answered": given})
    assert (answer.choice, answer.picked) == ("change", ("gate-calc-6",))
    assert "Type c and press return" in out.getvalue()
    assert "1  the changes M002 of calc" in out.getvalue()


def test_a_failed_rebuild_is_three_facts_and_one_yes_or_no_question_at_a_time():
    facts = "The test expected: a sum\nThe rebuild did: a product"
    asked = QUESTION | {
        "steps": words.STEPS["check"],
        "needs_reason": False,
        "advice": {"answer": "model-gap", "reason": "One. Two. Three."},
        "evidence": [
            {"title": "Three facts", "kind": "facts", "short": facts, "text": facts},
            {"title": "Behind", "short": "hidden", "text": "hidden", "more": True},
        ],
        "options": [{"key": t.name, "label": t.choice} for t in words.CODING],
    }
    view, out = terminal("1", "2", "")
    answer = view.ask(asked)
    said = out.getvalue()
    assert (answer.choice, answer.reason) == ("model-gap", "")
    assert said.index("The test expected") < said.index("The model thinks: Model gap.")
    assert "Two." in said and "Three." not in said and "hidden" not in said
    first = said.index("Do the records say clearly what the test expected?")
    assert said.index("Did the rebuild do what the records say?") > first
    assert "  1  Yes\n  2  No\n  3  I cannot tell" in said
    assert "Overstrict evaluation" not in said
    assert terminal("2", "")[0].ask(asked).choice == "record-gap"
    assert terminal("1", "1", "why")[0].ask(asked).reason == "why"
    assert terminal("3", "")[0].ask(asked).choice == "undecided"


def test_a_crash_is_one_question_with_three_answers():
    asked = QUESTION | {
        "steps": words.STEPS["crash"],
        "needs_reason": False,
        "evidence": [
            {"title": "The facts", "kind": "facts", "short": "x", "text": "x"}
        ],
        "options": [{"key": t.name, "label": t.choice} for t in words.CODING],
    }
    view, out = terminal("1", "")
    assert view.ask(asked).choice == "model-gap"
    said = out.getvalue()
    assert "did the records lead to it?" in " ".join(said.split())
    assert (
        "1  A mistake of the model\n  2  The records led to it\n  3  I cannot" in said
    )
    assert terminal("2", "")[0].ask(asked).choice == "record-gap"
    assert terminal("3", "")[0].ask(asked).choice == "undecided"
