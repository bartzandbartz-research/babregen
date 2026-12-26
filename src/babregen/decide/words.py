# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The answers that a person can give.

The words are fixed here and not per project, so that counts from different projects stay
comparable: "the records" means ``bundle.md``, "output" means text that no intent item
pins.
"""

from __future__ import annotations

from dataclasses import dataclass

__all__ = [
    "AGAIN_HINT",
    "CASE_HINT",
    "CATEGORIES",
    "CODING",
    "GATE",
    "NOTED",
    "ONE_BY_ONE",
    "ONE_BY_ONE_HINT",
    "VERDICTS",
    "Term",
    "marks",
    "names",
]


@dataclass(frozen=True)
class Term:
    """One word of a vocabulary, as a person reads it at a question.

    Attributes:
        name (str): The word as written in files.
        choice (str): The answer in plain words.
        hint (str): What the answer means and what babregen does with it. A word that it
            uses and the question does not show is explained in it.

    Examples:
        ```{python}
        from babregen.decide.words import CATEGORIES

        print(CATEGORIES[0].name, "-", CATEGORIES[0].choice)
        ```
    """

    name: str
    choice: str
    hint: str


_RECORDS = "the records (the files in regen/ that say what the code must do)"

CATEGORIES: tuple[Term, ...] = (
    Term(
        "records",
        "the records are silent or unclear",
        f"The fault lies in {_RECORDS}: a careful reader could have written this "
        "rebuild (the module the model wrote from them). babregen keeps your answer. "
        "After the account, a model can suggest a new sentence for the records, and you "
        "accept it or not.",
    ),
    Term(
        "generator",
        "the records say it, the rebuild does not do it",
        "The fault lies in the model: the records say clearly what the rebuild does "
        "not do. babregen keeps your answer and leaves the records as they are.",
    ),
    Term(
        "evaluation",
        "an evaluation demands what no record states",
        "The fault lies in a test (an evaluation): it asks for something that no record "
        "says. babregen keeps your answer and changes no test. After the account, a "
        "model can suggest a sentence for the records that states the demand, and you "
        "accept it or not.",
    ),
)
"""The categories of a failure pattern: what a suggestion can be."""

CODING: tuple[Term, ...] = (
    *CATEGORIES,
    Term(
        "unknown",
        "I cannot decide",
        "The lines do not settle it, or the failed runs of this kind have different "
        "causes. babregen keeps your answer and does not ask again.",
    ),
)
"""What a coder can answer for a failure pattern: a category, or ``unknown``."""

VERDICTS: tuple[Term, ...] = (
    Term(
        "gap",
        "an evaluation is missing",
        "A test (an evaluation) is missing: a program that calls this code would now "
        "get another result or error. babregen keeps your answer. After the account, "
        "a model can suggest such a test, and you accept it or not.",
    ),
    Term(
        "output",
        "only text changes that no record states",
        f"Only a message or wording differs, and {_RECORDS} do not ask for that text. "
        "babregen keeps your answer; no test is owed.",
    ),
    Term(
        "equivalent",
        "no behaviour changes",
        "No program that calls this code could tell the two apart, so no test could "
        "fail. babregen keeps your answer; no test is owed.",
    ),
)
"""The verdicts on a surviving mutant: what a proposal can be."""

GATE: tuple[Term, ...] = (
    *VERDICTS,
    Term(
        "unknown",
        "I cannot decide",
        "What you see does not settle it. babregen keeps your answer and does not ask "
        "again.",
    ),
)
"""What a rater can answer for a surviving mutant: a verdict, or ``unknown``."""

ONE_BY_ONE = "one by one"
"""The answer at the gate that asks the changes of a place singly."""

ONE_BY_ONE_HINT = (
    "Choose it if the changes are not all of one kind. babregen then asks about each "
    "change by itself."
)

AGAIN_HINT = (
    "The model answers this question once more, so that you can compare. You still "
    "decide."
)

CASE_HINT = (
    "Everything about this question goes into one text file that opens in your editor. "
    "The question stays open."
)


NOTED = {
    "gap": "Noted as a missing test, which a model can suggest after the account",
    "output": "Noted as a change of wording that needs no test",
    "equivalent": "Noted as no change of behaviour, which needs no test",
    "records": "Noted as a weak place of the records, for which a model can suggest a "
    "sentence after the account",
    "generator": "Noted as a mistake of the model, so the records can stay",
    "evaluation": "Noted as a test that asks more than the records say, for which a model "
    "can suggest a sentence after the account",
    "unknown": "Noted as undecided",
    ONE_BY_ONE: "Noted, so each change of this place is asked by itself",
}
"""What an answer is used for, by the answer: the start of the sentence that follows it."""

_MARKS = {"changed": "the changed lines", "named": "the lines that the advice names"}


def marks(title: str, what: str) -> str:
    """The title of a passage, with what the sign ``>`` in front of its lines means.

    Args:
        title: The title of the passage.
        what: ``changed`` or ``named``.

    Returns:
        str: The title.

    Examples:
        ```{python}
        from babregen.decide.words import marks

        print(marks("The code", "changed"))
        ```
    """
    return f"{title}; > marks {_MARKS[what]}"


def names(terms: tuple[Term, ...]) -> tuple[str, ...]:
    """The words of a vocabulary.

    Args:
        terms: A vocabulary such as `CATEGORIES`.

    Returns:
        tuple[str, ...]: The names, in order.

    Examples:
        ```{python}
        from babregen.decide.words import VERDICTS, names

        print(names(VERDICTS))
        ```
    """
    return tuple(term.name for term in terms)
