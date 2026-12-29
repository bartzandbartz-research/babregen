# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The answers that a person can give.

The words are fixed here and not per project, so that counts from different projects stay
comparable. The verdicts have one label each, which the question, the advice, the account and
the documentation use: of a change that no evaluation noticed "Evaluation gap", "Record gap"
or "Harmless change", of a failed rebuild "Record gap", "Model gap" or "Overstrict
evaluation", and beside them "Cannot decide". "Record gap" has one meaning at both: the
records do not say what matters here.
"""

from __future__ import annotations

from dataclasses import dataclass

__all__ = [
    "AGAIN_HINT",
    "BRIEF",
    "CASE_HINT",
    "CATEGORIES",
    "CODING",
    "FOLLOWS",
    "GATE",
    "LABELS",
    "ONE_BY_ONE",
    "ONE_BY_ONE_HINT",
    "STEPS",
    "UNDECIDED",
    "VERDICTS",
    "Term",
    "marks",
    "names",
]


@dataclass(frozen=True)
class Term:
    """One word of a vocabulary, as a person reads it at a question.

    Attributes:
        name (str): The key as written in files.
        choice (str): The label, as a person reads it.
        hint (str): What the answer means, on what to base it and what babregen does with
            it. A word that it uses and the question does not show is explained in it.
        example (str): One short example, or ``""``.

    Examples:
        ```{python}
        from babregen.decide.words import CATEGORIES

        print(CATEGORIES[0].name, "-", CATEGORIES[0].choice)
        ```
    """

    name: str
    choice: str
    hint: str
    example: str = ""


UNDECIDED = "undecided"
"""The key of the answer "Cannot decide"."""

_AFTER = "After the account, babregen can let a model suggest"

CATEGORIES: tuple[Term, ...] = (
    Term(
        "record-gap",
        "Record gap",
        "The records do not say clearly what the test expected.",
    ),
    Term(
        "model-gap", "Model gap", "The records say it, and the rebuild did not do it."
    ),
    Term(
        "overstrict-evaluation",
        "Overstrict evaluation",
        "The rebuild did what the records say, and the test expects more.",
    ),
)
"""The verdicts on a failed rebuild: what an advice can say."""

_CRASH = (
    ("Model gap", "The error is a programming mistake of the model.", "model-gap"),
    ("Record gap", "The records led the model to the error.", "record-gap"),
    (
        "Overstrict evaluation",
        "The test calls the rebuild in a way that the records do not allow.",
        "overstrict-evaluation",
    ),
)
STEPS: dict[str, tuple[str, tuple[tuple[str, str], ...], tuple[str, ...]]] = {
    "check": (
        "Which verdict fits?",
        tuple((f"{t.choice}: {t.hint}", t.name) for t in CATEGORIES),
        (
            "The test: read its marked line. This is what the test expects.",
            "The rebuild: read its marked line. This is what the rebuild does.",
            (
                "The records: do they say clearly what the test expects? If not, it is "
                "a Record gap. If they do, it is a Model gap. If the rebuild does what "
                "they say and the test expects more, it is an Overstrict evaluation."
            ),
        ),
    ),
    "crash": (
        "Which verdict fits this error?",
        tuple((f"{label}: {hint}", key) for label, hint, key in _CRASH),
        (
            "The rebuild: read its marked line. This is where it stopped.",
            "The test: read its marked line. This call led to the error.",
            (
                "The records: do they tell the model to write the line this way? Then "
                "it is a Record gap. If not, it is a Model gap. If they do not allow "
                "the call of the test, it is an Overstrict evaluation."
            ),
        ),
    ),
}
"""The question about a failed rebuild, for a failed ``check`` and for a ``crash`` of the
rebuild: the three verdicts with what each means there, and where to look, in this
order, to decide. "Cannot decide" is offered beside the verdicts."""

FOLLOWS = {
    "record-gap": "babregen can suggest a sentence for your records, which you accept "
    "or not.",
    "model-gap": "your records stay as they are.",
    "overstrict-evaluation": "babregen can suggest a sentence for your records, or you "
    "loosen the test.",
    UNDECIDED: "babregen does not ask again.",
}
"""What follows from each verdict on a failed rebuild."""

_CANNOT = "babregen keeps your answer and does not ask again."

CODING: tuple[Term, ...] = (
    *CATEGORIES,
    Term(
        UNDECIDED,
        "Cannot decide",
        f"You cannot tell. {_CANNOT}",
    ),
)
"""What a coder can answer for a failed rebuild: a verdict, or ``undecided``."""

VERDICTS: tuple[Term, ...] = (
    Term(
        "evaluation-gap",
        "Evaluation gap",
        "A test is missing. Compare the original code and the code with the change, then "
        "read the records (the files in regen/ that say what the code must do): they "
        "demand the behaviour that the change alters, and no evaluation (test) checks "
        f"it. {_AFTER} such a test, and you accept it or not.",
        "The records say that an empty list raises ValueError; with the change it "
        "returns 0, and every test still passes.",
    ),
    Term(
        "record-gap",
        "Record gap",
        "The specification is missing. Compare the original code and the code with the "
        "change with the records: the change alters something that no record states, so "
        f"no test could be owed yet. {_AFTER} a sentence for the records, and you "
        "accept it or not.",
        "The change returns two equal results in another order, and no record says "
        "which order to return.",
    ),
    Term(
        "harmless",
        "Harmless change",
        "Compare the original code and the code with the change: both behave alike for "
        "every call, or differ only in a detail that nobody needs fixed. babregen "
        "changes nothing.",
        "`x < n + 1` becomes `x <= n` for a whole number x, or only the wording of an "
        "error message changes.",
    ),
)
"""The verdicts on a surviving mutant: what an advice can say."""

BRIEF = {
    "evaluation-gap": "The records demand it, and no test checks it.",
    "record-gap": "No sentence of the records demands it.",
    "harmless": "It makes no difference to a caller.",
}
"""Each verdict on a surviving mutant in one line, for a page that shows the evidence."""

GATE: tuple[Term, ...] = (
    *VERDICTS,
    Term(
        UNDECIDED,
        "Cannot decide",
        f"The code, the records and the evaluations do not settle it. {_CANNOT}",
    ),
)
"""What a rater can answer for a surviving mutant: a verdict, or ``undecided``."""

LABELS = {term.name: term.choice for term in (*GATE, *CODING)}
"""The label of each key."""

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

_MARKS = {
    "changed": "- is a line as it is, + the line with the change",
    "named": "> marks the lines that the advice names",
    "listed": "> marks the changed lines",
}


def marks(title: str, what: str) -> str:
    """The title of a passage, with what the signs in front of its lines mean.

    Args:
        title: The title of the passage.
        what: ``changed``, ``named`` or ``listed``.

    Returns:
        str: The title.

    Examples:
        ```{python}
        from babregen.decide.words import marks

        print(marks("The code", "changed"))
        ```
    """
    return f"{title}; {_MARKS[what]}"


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
