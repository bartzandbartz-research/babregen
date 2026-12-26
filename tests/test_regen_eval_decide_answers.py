# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of the unit babregen.decide.answers (regen/units/decide.answers.toml)."""

from __future__ import annotations

import tomllib

import pytest

from babregen._tools import ConfigurationError
from babregen.decide.advice import Advice
from babregen.decide.answers import (
    FILE,
    Answers,
    add_advice,
    add_decision,
    add_question,
    add_suggestion,
    count,
    read,
    remove,
    said,
)

pytestmark = pytest.mark.regen

ITEM = {
    "id": "gate-calc-6",
    "place": "gate",
    "unit": "samplepkg.core.calc",
    "names": ["M002", "M003"],
    "members": ["M002", "M003"],
}
ADVICE = '[[advice]]\nid = "gate-calc-6"\nn = {n}\nanswer = "{answer}"\n'


def decide(study, answer="evaluation-gap", item=ITEM, reason="no test adds"):
    add_decision(
        study,
        item,
        answer,
        reason,
        decided_by='A "Q" Person',
        decided_at="2026-12-26T10:00:00Z",
    )


def test_an_answer_is_read_back_as_it_was_given(tmp_path):
    assert read(tmp_path) == Answers({}, {})
    decide(tmp_path, reason="no test\nadds  one")
    answers = read(tmp_path)
    assert answers.decisions["gate-calc-6"] == ITEM | {
        "answer": "evaluation-gap",
        "reason": "no test adds one",
        "decided_by": 'A "Q" Person',
        "decided_at": "2026-12-26T10:00:00Z",
    }
    assert answers.advice == {}
    assert tomllib.loads((tmp_path / FILE).read_text())["format"] == 1


def test_a_second_answer_is_appended_and_changes_no_byte_of_the_first(tmp_path):
    decide(tmp_path)
    before = (tmp_path / FILE).read_bytes()
    decide(tmp_path, item=ITEM | {"id": "gate-calc-9"})
    assert (tmp_path / FILE).read_bytes().startswith(before)
    assert list(read(tmp_path).decisions) == ["gate-calc-6", "gate-calc-9"]


@pytest.mark.parametrize(
    ("answer", "followed"),
    [
        ("evaluation-gap", True),
        ("record-gap", False),
        ("undecided", None),
        ("one by one", None),
    ],
)
def test_followed_compares_the_answer_with_the_first_advice(tmp_path, answer, followed):
    (tmp_path / FILE).write_text(
        "format = 1\n"
        + ADVICE.format(n=1, answer="evaluation-gap")
        + ADVICE.format(n=2, answer="record-gap")
    )
    decide(tmp_path, answer)
    assert read(tmp_path).advice["gate-calc-6"]["answer"] == "evaluation-gap"
    assert read(tmp_path).decisions["gate-calc-6"].get("followed") is followed


def test_an_advice_without_an_answer_is_followed_by_nothing(tmp_path):
    (tmp_path / FILE).write_text("format = 1\n" + ADVICE.format(n=1, answer=""))
    decide(tmp_path)
    assert "followed" not in read(tmp_path).decisions["gate-calc-6"]


def test_a_file_that_is_no_toml_is_refused_and_not_appended_to(tmp_path):
    (tmp_path / FILE).write_text("this is [not toml\n")
    with pytest.raises(ConfigurationError, match=FILE):
        read(tmp_path)
    with pytest.raises(ConfigurationError, match=FILE):
        decide(tmp_path)
    assert (tmp_path / FILE).read_text() == "this is [not toml\n"


def test_an_advice_is_written_with_the_lines_it_names(tmp_path):
    facts = {"n": 1, "seed": 2, "model": "m@bf16", "prompt_sha256": "ab" * 32}
    facts |= {"tokens": 30, "reasoning_tokens": 12, "seconds": 94.24}
    given = Advice(
        "evaluation-gap", 'no "test" adds', {"module": (168, 170), "records": (3, 3)}
    )
    add_advice(tmp_path, "gate-calc-6", given, **facts)
    add_advice(tmp_path, "gate-calc-9", Advice(problem="no JSON"), **facts)
    block = read(tmp_path).advice["gate-calc-6"]
    assert block == {
        "id": "gate-calc-6",
        "answer": "evaluation-gap",
        "reason": 'no "test" adds',
        "module": [168, 170],
        "records": [3, 3],
        "problem": "",
    } | facts | {"seconds": 94.2}
    unusable = read(tmp_path).advice["gate-calc-9"]
    assert (unusable["answer"], unusable["problem"]) == ("", "no JSON")


def test_the_counts_take_the_first_advice_and_name_a_second_answer():
    advice = {key: {"answer": "evaluation-gap"} for key in "abcd"}
    decisions = {
        "a": {"answer": "evaluation-gap", "followed": True},
        "b": {"answer": "record-gap", "followed": False},
        "c": {"answer": "undecided"},
        "d": {"answer": "one by one"},
        "e": {"answer": "undecided"},  # no advice to follow
    }
    second = {
        "a": {"answer": "evaluation-gap"},
        "b": {"answer": "record-gap"},
        "c": {"answer": ""},
    }
    counts = count(Answers(decisions, advice, second))
    assert counts == {
        "followed": 1,
        "not_followed": 1,
        "undecided": 1,
        "second": 3,
        "differ": 1,
    }
    assert said(counts) == (
        "You followed the advice in 1 of 3 questions, answered otherwise in 1 and "
        "could not decide in 1. You asked for a second answer 3 times, and 1 differed. "
        "These counts do not show whether the advice was right."
    )
    once = counts | {"not_followed": 0, "undecided": 0, "second": 1, "differ": 0}
    assert said(once, "The person") == (
        "The person followed the advice in 1 of 1 question. The person asked for a "
        "second answer once, and it did not differ. These counts do not show whether "
        "the advice was right."
    )
    assert said(count(Answers({}, {}))) == ""


def test_the_suggestions_of_a_study_are_stored_beside_its_answers(tmp_path):
    block = {"id": "suggest-a", "for": "a", "problem": ""}
    add_suggestion(tmp_path, block | {"text": "def test_a():\n    assert 1\n"})
    add_suggestion(tmp_path, block | {"id": "suggest-a-2", "text": "b"})
    stored = read(tmp_path)
    assert stored.suggestions["a"]["id"] == "suggest-a-2"
    assert stored.suggested[0]["text"] == "def test_a():\n    assert 1\n"


def test_an_answer_that_is_removed_takes_what_followed_from_it(tmp_path):
    who = {"decided_by": "Ada", "decided_at": "2026-12-26T10:00:00Z"}
    item = {"id": "a", "place": "gate", "unit": "calc", "names": [], "members": ["M1"]}
    add_decision(tmp_path, item, "one by one", "", **who)
    add_decision(tmp_path, item | {"id": "gate-M1"}, "harmless", "no", **who)
    add_decision(
        tmp_path, item | {"id": "b", "members": ["M2"]}, "harmless", "x", **who
    )
    kept = (tmp_path / "decisions.toml").read_text().split("[[decision]]")[-1]
    add_decision(
        tmp_path, item | {"id": "say-a", "place": "improve"}, "model", "", **who
    )
    remove(tmp_path, "a")
    assert list(read(tmp_path).decisions) == ["b"]
    assert kept.strip() in (tmp_path / "decisions.toml").read_text()


def test_a_question_keeps_its_answer_and_survives_a_changed_verdict(tmp_path):
    block = {"id": "a", "n": 1, "question": "Why [[x]]?", "problem": ""}
    add_question(tmp_path, block | {"answer": "Line 1.\n[[decision]]\nLine 3."})
    add_question(tmp_path, block | {"n": 2, "answer": "", "problem": "stopped"})
    item = {"id": "a", "place": "gate", "unit": "calc", "names": [], "members": []}
    who = {"decided_by": "me", "decided_at": "2026-12-26T10:00:00Z"}
    add_decision(tmp_path, item, "harmless", "no", **who)
    remove(tmp_path, "a")
    first, second = read(tmp_path).asked("a")
    assert first["answer"] == "Line 1.\n[[decision]]\nLine 3."
    assert (second["problem"], read(tmp_path).decisions) == ("stopped", {})
