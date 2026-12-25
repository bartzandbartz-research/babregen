# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of the terminal conversation (`babregen.talk`)."""

from __future__ import annotations

import io

import pytest

from babregen.talk import Terminal

pytestmark = pytest.mark.regen

QUESTION = {
    "question": "What is it?",
    "options": [
        {"key": "gap", "label": "gap", "hint": "an evaluation is missing."},
        {"key": "equivalent", "label": "equivalent", "hint": ""},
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


def test_the_answers_are_numbered_and_anything_else_is_asked_again():
    view, out = terminal("gap", "3", "2")
    assert view.ask(QUESTION).choice == "equivalent"
    said = out.getvalue()
    assert "  1  gap: an evaluation is missing." in said and "return a + b" in said
    assert said.count("Type a number from the list above") == 2


def test_a_judgement_asks_for_a_reason_in_one_line():
    view, _ = terminal("1", "", "no test calls it")
    answer = view.ask(QUESTION | {"needs_reason": True})
    assert (answer.choice, answer.reason) == ("gap", "no test calls it")


def test_several_numbers_answer_a_question_that_takes_several():
    view, _ = terminal("2 1 2")
    assert view.ask(QUESTION | {"multiple": True}).picked == ("equivalent", "gap")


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
