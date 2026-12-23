# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The closed vocabularies of the review files and pages (fixed in the tool).

The vocabularies define babregen concepts: "the records" means ``bundle.md``, "output"
means text that no intent item pins, "tool failure" means that the driver or the judge
failed. They are fixed here, not per project, so that counts from different projects
stay comparable. Every file format validates against these tuples and every page embeds
the same tuples, so Python and JavaScript read one source. The manifests record the
version of a vocabulary as ``coding/2`` and ``gate/3``.
"""

from __future__ import annotations

from dataclasses import dataclass

__all__ = [
    "CATEGORIES",
    "CODINGS",
    "CODING_STATUS",
    "CODING_STEPS",
    "CODING_VOCABULARY",
    "DECISIONS",
    "GATE_STATUS",
    "GATE_STEPS",
    "GATE_VOCABULARY",
    "PLANT_PROBABILITY",
    "PROTOCOLS",
    "RATINGS",
    "SUGGESTIONS",
    "TOOL_FAILURE",
    "VERDICTS",
    "Term",
    "names",
]

CODING_VOCABULARY = "coding/2"
"""Version of the coding vocabulary, recorded in ``coding.toml``."""

GATE_VOCABULARY = "gate/3"
"""Version of the gate vocabulary, recorded in ``gate.toml``."""


@dataclass(frozen=True)
class Term:
    """One word of a vocabulary with its definition and a reading hint.

    Attributes:
        name (str): The word as written in files.
        definition (str): What it means.
        hint (str): How to tell it from its neighbour; empty if none is needed.

    Examples:
        ```{python}
        from babregen.review.vocab import CATEGORIES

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

CODINGS: tuple[Term, ...] = (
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
        "the mutant changes only text that no intent item pins.",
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

RATINGS: tuple[Term, ...] = (
    *VERDICTS,
    Term(
        "unknown",
        "I cannot decide.",
        "Choose it if the evidence on this page does not settle the question. The report "
        "then asks for a second person.",
    ),
)
"""What a rater can answer for a surviving mutant: a verdict, or ``unknown``."""

SUGGESTIONS = ("evaluation", "sentence")
"""The kinds of a suggestion of `babregen improve`: a new evaluation for a gap, or a changed
sentence of the records for an evaluation that fails in the first candidates."""

DECISIONS: tuple[Term, ...] = (
    Term("accept", "apply the suggestion as it stands."),
    Term("change", "apply the text as you edited it below; it is checked again."),
    Term("refuse", "apply nothing."),
)
"""What a person can answer for a suggestion."""

PLANT_PROBABILITY = 0.1
"""The probability with which the proposal of a surviving mutant or of a failure pattern is
planted: written for an answer that is not the honest one. Each item is drawn on its own, so
a review may hold no planted proposal or several. Recorded as ``probability`` in
``sealed/draw.toml``."""

PROTOCOLS = ("score", "regeneration")
"""The protocols of the runs that can be coded."""

GATE_STATUS = ("started", "sealed", "rated", "complete", "other-version")
"""The stages that `babregen.review.gate.status` reports, in the order of the gate."""

GATE_STEPS = ("prepare", "intake", "commit", "check", "none")
"""The next steps that `babregen.review.gate.status` reports."""

CODING_STATUS = ("started", "sealed", "coded", "complete", "other-version")
"""The stages that `babregen.review.coding.status` reports, in the order of the coding."""

CODING_STEPS = GATE_STEPS
"""The next steps that `babregen.review.coding.status` reports."""


def names(terms: tuple[Term, ...]) -> tuple[str, ...]:
    """The words of a vocabulary.

    Args:
        terms: A vocabulary such as `CATEGORIES`.

    Returns:
        tuple[str, ...]: The names, in order.

    Examples:
        ```{python}
        from babregen.review.vocab import VERDICTS, names

        print(names(VERDICTS))
        ```
    """
    return tuple(term.name for term in terms)
