# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The answers that a person can give, and what follows from each of them.

The words are fixed here and not per project, so that counts from different projects stay
comparable: "the records" means ``bundle.md``, "output" means text that no intent item
pins, "tool failure" means that the driver or the judge failed.
"""

from __future__ import annotations

from dataclasses import dataclass

__all__ = [
    "CATEGORIES",
    "CATEGORY_ACTIONS",
    "CODING",
    "CODING_UNKNOWN_ACTION",
    "GATE",
    "ONE_BY_ONE",
    "PLACES",
    "TOOL_FAILURE",
    "UNKNOWN_ACTION",
    "UNKNOWN_SAYS",
    "VERDICTS",
    "VERDICT_ACTIONS",
    "Action",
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

    Examples:
        ```{python}
        from babregen.decide.words import CATEGORIES

        print(CATEGORIES[0].name, "-", CATEGORIES[0].definition)
        ```
    """

    name: str
    definition: str
    hint: str = ""


CATEGORIES: tuple[Term, ...] = (
    Term(
        "records",
        "the records are at fault: silent, or open to the reading of the rebuild.",
        "Ask: could a careful reader of the records have written this rebuild?",
    ),
    Term(
        "generator",
        "the records say it, the rebuild does not do it.",
        "Ask: can you point to the sentence that the rebuild breaks?",
    ),
    Term(
        "evaluation",
        "an evaluation demands what no record states.",
        "Ask: does the test ask for text or behaviour that no intent item names?",
    ),
)
"""The categories of a failure pattern: what a suggestion can be."""

CODING: tuple[Term, ...] = (
    *CATEGORIES,
    Term(
        "unknown",
        "I cannot decide.",
        "Choose it if the evidence does not settle the question, or if the runs of the "
        "item have different causes. The report then asks for a second person.",
    ),
)
"""What a coder can answer for a failure pattern: a category, or ``unknown``."""

TOOL_FAILURE = "tool failure"
"""The category of a run that the driver or the judge failed (``status = "aborted"``). The
tool decides it from ``run.toml``; nobody is asked, and no suggestion is written."""

VERDICTS: tuple[Term, ...] = (
    Term(
        "gap",
        "an evaluation is missing.",
        "Ask: does a call through a public name give another result than the original? "
        "Then an evaluation should have failed.",
    ),
    Term(
        "output",
        "the change alters only text that no record states.",
        "Ask: does only a message, a format or a wording differ, and does no intent item "
        "state it?",
    ),
    Term(
        "equivalent",
        "no behaviour changes.",
        "Ask: can no call through a public name tell the mutant from the original, for "
        "example because the line is never reached?",
    ),
)
"""The verdicts on a surviving mutant: what a proposal can be."""

GATE: tuple[Term, ...] = (
    *VERDICTS,
    Term(
        "unknown",
        "I cannot decide.",
        "Choose it if the evidence on this page does not settle the question. The report "
        "then asks for a second person.",
    ),
)
"""What a rater can answer for a surviving mutant: a verdict, or ``unknown``."""

ONE_BY_ONE = "one by one"
"""The answer at the gate that asks the changes of a place singly."""

PLACES = ("specification", "generator", "harness", "nowhere")
"""Where a change is due after an answer: in the specification (the records and the durable
evaluations), in the generator, in the harness (the driver or the judge), or nowhere."""


@dataclass(frozen=True)
class Action:
    """What follows from one answer of a human step.

    Attributes:
        place (str): Where a change is due, a word of `PLACES`.
        says (str): What the answer states about the specification.
        action (str): The change that the maintainer can make.

    Examples:
        ```{python}
        from babregen.decide.words import VERDICT_ACTIONS

        print(VERDICT_ACTIONS["gap"].place, "-", VERDICT_ACTIONS["gap"].action)
        ```
    """

    place: str
    says: str
    action: str


VERDICT_ACTIONS: dict[str, Action] = {
    "gap": Action(
        "specification",
        "a promise is not guarded, and an accepted rebuild may break it",
        "add a durable evaluation for the promise, then run `babregen mutate` again",
    ),
    "output": Action(
        "nowhere",
        "the behaviour is free",
        "nothing; if a consumer relies on the behaviour, add an intent item and an "
        "evaluation",
    ),
    "equivalent": Action(
        "nowhere",
        "no evaluation through the public names can detect the mutant",
        "nothing; the mutation score stays as it is",
    ),
}
"""The consequence of each verdict of a gate, by the words of `VERDICTS`. The rating
``unknown`` is no verdict and has no entry: see `UNKNOWN_ACTION`."""

UNKNOWN_SAYS = "the rater could not decide"
"""What the rating ``unknown`` states."""

UNKNOWN_ACTION = "a second person rates the mutant"
"""What follows from the rating ``unknown``."""

CATEGORY_ACTIONS: dict[str, Action] = {
    "records": Action(
        "specification",
        "the records are silent, or open to the reading of the rebuild",
        "extend or reword the intent item that the failing evaluations name",
    ),
    "generator": Action(
        "generator",
        "the records say it",
        "nothing in the records; use more attempts or another generator",
    ),
    "evaluation": Action(
        "specification",
        "an evaluation demands what no record states",
        "relax the evaluation, or state the demand in an intent item",
    ),
    TOOL_FAILURE: Action(
        "harness",
        "the run says nothing about the records",
        "repair the driver or the judge, then repeat the run",
    ),
}
"""The consequence of each category of a coding, by the words of `CATEGORIES` and
`TOOL_FAILURE`. The answer ``unknown`` has no entry: see `CODING_UNKNOWN_ACTION`."""

CODING_UNKNOWN_ACTION = "a second person codes the item"
"""What follows from the answer ``unknown`` of a coding."""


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
