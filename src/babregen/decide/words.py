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
    "CATEGORIES",
    "CODING",
    "GATE",
    "ONE_BY_ONE",
    "VERDICTS",
    "Term",
    "names",
]


@dataclass(frozen=True)
class Term:
    """One word of a vocabulary with its definition and a reading hint.

    Attributes:
        name (str): The word as written in files.
        definition (str): What it means.
        hint (str): How to tell it from its neighbour; empty if none is needed.
        choice (str): The answer as a person reads it at a question, in plain words.

    Examples:
        ```{python}
        from babregen.decide.words import CATEGORIES

        print(CATEGORIES[0].name, "-", CATEGORIES[0].definition)
        ```
    """

    name: str
    definition: str
    hint: str = ""
    choice: str = ""


CATEGORIES: tuple[Term, ...] = (
    Term(
        "records",
        "the records are at fault: silent, or open to the reading of the rebuild.",
        "Ask: could a careful reader of the records have written this rebuild?",
        "the records are silent or unclear",
    ),
    Term(
        "generator",
        "the records say it, the rebuild does not do it.",
        "Ask: can you point to the sentence that the rebuild breaks?",
        "the records say it, the rebuild does not do it",
    ),
    Term(
        "evaluation",
        "an evaluation demands what no record states.",
        "Ask: does the test ask for text or behaviour that no intent item names?",
        "an evaluation demands what no record states",
    ),
)
"""The categories of a failure pattern: what a suggestion can be."""

CODING: tuple[Term, ...] = (
    *CATEGORIES,
    Term(
        "unknown",
        "I cannot decide.",
        "Choose it if the evidence does not settle the question, or if the runs of the "
        "item have different causes.",
        "I cannot decide",
    ),
)
"""What a coder can answer for a failure pattern: a category, or ``unknown``."""

VERDICTS: tuple[Term, ...] = (
    Term(
        "gap",
        "an evaluation is missing.",
        "Ask: does a call through a public name give another result than the original? "
        "Then an evaluation should have failed.",
        "an evaluation is missing",
    ),
    Term(
        "output",
        "the change alters only text that no record states.",
        "Ask: does only a message, a format or a wording differ, and does no intent item "
        "state it?",
        "only text changes that no record states",
    ),
    Term(
        "equivalent",
        "no behaviour changes.",
        "Ask: can no call through a public name tell the mutant from the original, for "
        "example because the line is never reached?",
        "no behaviour changes",
    ),
)
"""The verdicts on a surviving mutant: what a proposal can be."""

GATE: tuple[Term, ...] = (
    *VERDICTS,
    Term(
        "unknown",
        "I cannot decide.",
        "Choose it if the evidence on this page does not settle the question.",
        "I cannot decide",
    ),
)
"""What a rater can answer for a surviving mutant: a verdict, or ``unknown``."""

ONE_BY_ONE = "one by one"
"""The answer at the gate that asks the changes of a place singly."""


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
