# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of the request for an advice and of its reply."""

from __future__ import annotations

import json

import pytest

from babregen.decide.advice import question_request, read, request

pytestmark = pytest.mark.regen

MODULE = "".join(f"x{n} = {n}\n" for n in range(1, 21))
GATE = {
    "place": "gate",
    "material": {
        "records": "## Intent\n\n### C-1\n",
        "module": ("calc.py", MODULE),
        "changes": [{"id": "M001", "diff": "-x1 = 1\n+x1 = 2\n"}],
    },
}
CODING = {
    "place": "coding",
    "material": {
        "records": "## Intent\n",
        "original": ("src/calc.py", MODULE),
        "module": ("calc-1.py", "y = 1\n"),
        "failed": [("tests/t.py::test_a", ["assert 1 == 2"])],
    },
}


def test_the_request_holds_the_role_and_every_line_with_its_number():
    system, user = request(GATE)
    assert system.startswith("You advise a developer")
    assert "- harmless: Harmless change." in system
    assert "Reply with one JSON object and nothing else:" in system
    assert "    3  ### C-1" in user and "   20  x20 = 20" in user
    assert "### M001\n\n-x1 = 1\n+x1 = 2" in user
    system, user = request(CODING)
    assert "- model-gap: Model gap." in system
    assert "## The original module (src/calc.py)" in user
    assert "## The rebuild (calc-1.py)\n\n     1  y = 1" in user
    assert "tests/t.py::test_a\n    assert 1 == 2" in user


def test_a_run_without_a_module_has_no_rebuild_to_show():
    item = {"place": "coding", "material": CODING["material"] | {"module": None}}
    assert "The model wrote no module." in request(item)[1]
    reply = '{"answer": "model-gap", "reason": "r", "module": [1, 1]}'
    assert read(reply, item).ranges == {}


def test_a_reply_gives_the_answer_the_reason_and_the_lines():
    reply = (
        'Here it is:\n```json\n{"answer": "evaluation-gap", "reason": "no\\ntest", '
        '"module": [2, 7], "records": [3, 3]}\n```'
    )
    found = read(reply, GATE)
    assert (found.answer, found.reason, found.problem) == (
        "evaluation-gap",
        "no test",
        "",
    )
    assert found.ranges == {"module": (2, 7), "records": (3, 3)}


@pytest.mark.parametrize(
    "reply",
    [
        "I think an evaluation is missing.",
        "{not json}",
        '{"answer": "model-gap", "reason": "a word of the other place"}',
        '{"answer": "undecided", "reason": "not offered"}',
        '{"answer": "evaluation-gap", "reason": " "}',
        '{"answer": "evaluation-gap"}',
    ],
)
def test_a_reply_without_a_valid_answer_or_reason_is_not_usable(reply):
    found = read(reply, GATE)
    assert found.answer == "" and found.problem


@pytest.mark.parametrize("lines", [[0, 1], [20, 21], [], [1, 2.5], [True, 2], "1-2", 3])
def test_lines_that_are_not_in_the_file_are_dropped_and_the_advice_stays(lines):
    reply = json.dumps({"answer": "evaluation-gap", "reason": "r", "module": lines})
    found = read(reply, GATE)
    assert found.answer == "evaluation-gap" and found.ranges == {}


@pytest.mark.parametrize(
    ("lines", "shown"),
    [
        ([1, 7], (1, 6)),
        ([3, 20], (3, 8)),
        ([4], (4, 4)),
        ([3, 2], (3, 3)),
        ([2, 9, 11, 12], (2, 7)),
    ],
)
def test_a_long_passage_or_a_list_of_lines_is_cut_after_six_lines(lines, shown):
    reply = json.dumps({"answer": "evaluation-gap", "reason": "r", "module": lines})
    assert read(reply, GATE).ranges == {"module": shown}


def test_the_reply_form_fits_the_place_and_evaluation_names_state_nothing():
    material = {
        "records": "r",
        "module": ("m.py", "x = 1"),
        "changes": [],
        "original": ("m.py", "x = 1"),
        "failed": [],
    }
    gate, _ = request({"place": "gate", "material": material})
    coding, _ = request({"place": "coding", "material": material})
    assert (
        "original" not in gate.partition("Reply with one JSON")[2].split("answer:")[0]
    )
    assert "\noriginal: " not in gate and "\noriginal: " in coding
    assert '"original": [20, 22]' in coding and "{{" not in gate + coding
    for system in (gate, coding):
        assert "`evaluations:` of an intent item only lists the names" in " ".join(
            system.split()
        )


def test_a_question_of_a_person_carries_the_advice_message_unchanged():
    material = {
        "records": "## Intent\n",
        "module": ("calc.py", "X = 1\n"),
        "changes": [{"id": "M001", "diff": "-X = 1\n+X = 2"}],
    }
    item = {"place": "gate", "material": material}
    system, user, follow = question_request(item, [], "Why?")
    assert user == f"{request(item)[1]}\n## The question of the developer\n\nWhy?\n"
    assert follow == [] and "Harmless change" in system
    assert "Say that a change goes against a record only if" in system
    assert "Do not give or hint at a verdict unless" in system
    _, again, turns = question_request(item, [("Why?", "So.")], "And?")
    assert again == user and turns == ["So.", "And?"]
