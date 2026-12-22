# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The closed vocabularies of the review files and pages (fixed in the tool).

The vocabularies define babregen concepts: "the records" means ``bundle.md``, "output"
means text that no intent item pins, "harness error" means that the driver or the judge
failed. They are fixed here, not per project, so that counts from different projects
stay comparable. Every file format validates against these tuples and every page embeds
the same tuples, so Python and JavaScript read one source. The manifests record the
version of a vocabulary as ``coding/1`` and ``gate/1``.
"""

from __future__ import annotations

from dataclasses import dataclass

__all__ = [
    "CATEGORIES",
    "CODING_STAGES",
    "CODING_STATUS",
    "CODING_STEPS",
    "CODING_VOCABULARY",
    "CONFIDENCE",
    "DRAWN_RULE",
    "GAP_ANSWERS",
    "GATE_STAGES",
    "GATE_STATUS",
    "GATE_STEPS",
    "GATE_VOCABULARY",
    "PROTOCOLS",
    "QUOTE_ROLES",
    "VERDICTS",
    "Term",
    "drawn_count",
    "names",
]

CODING_VOCABULARY = "coding/1"
"""Version of the coding vocabulary, recorded in ``coding.toml``."""

GATE_VOCABULARY = "gate/1"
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
        "missing knowledge",
        "the records do not say what the evaluations demand.",
        "The records are silent on the point. If they say something that can be read "
        "in two ways, it is ambiguous knowledge instead.",
    ),
    Term(
        "ambiguous knowledge",
        "the records allow the candidate's reading.",
        "The records speak about the point, and the rebuild follows one fair reading "
        "of them. If only one reading is fair, it is a generator error instead.",
    ),
    Term(
        "byte-level pinning",
        "an evaluation pins text that no intent item states.",
        "The rebuild behaves as the records say, and only exact text differs (a "
        "heading, a blank, the wording of a message) that no intent item states. If "
        "an intent item states the text, it is a generator error instead.",
    ),
    Term(
        "generator error",
        "the records say it, the candidate does not do it.",
        "The records say it clearly, and the rebuild does not do it. If you cannot "
        "point to the place in the records, it is missing knowledge instead.",
    ),
    Term(
        "harness error",
        "the driver or the judge failed, not the candidate.",
        "The rebuild is not to blame: the driver or the judge failed, for instance a "
        "timeout or a broken scoring environment.",
    ),
)
"""The categories of a rejected run, in the order of the codebook."""

CONFIDENCE: tuple[Term, ...] = (
    Term("high", "I would defend this category against a reader who doubts it."),
    Term("medium", "another category is also defensible."),
    Term("low", "I am guessing between two or more categories."),
)
"""How sure the coder is of a category."""

GAP_ANSWERS: tuple[Term, ...] = (
    Term("yes", "the gap report names the dominant cause."),
    Term(
        "partly", "the gap report names a cause that contributes, not the dominant one."
    ),
    Term("no", "the gap report does not name the dominant cause."),
)
"""Whether the gap report names the dominant cause; asked only if ``report.md`` exists."""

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
"""The verdicts on a surviving mutant."""

DRAWN_RULE = "0 if n == 1 else max(1, (n + 5) // 10)"
"""How many of ``n`` survivors get a proposal that was written for a verdict assigned at
random: about a tenth, rounded half up, and at least one. The rule is an expression of
integers, so that a reader computes the same number as the tool: 25 survivors give 3. (The
``round`` of Python rounds half to even and would give 2.) With one survivor no proposal is
drawn: a plant that is told "1 of 1" controls nothing. Recorded as ``drawn_rule`` in
``gate.toml``."""

PROTOCOLS = ("score", "regeneration")
"""The protocols of the runs that can be coded."""

GATE_STAGES = ("blind", "second", "third")
"""The three stages of a gate, in order."""

CODING_STAGES = ("own", "final")
"""The two stages of a coding, in order: the own answer, then the final answer after the
proposal."""

GATE_STATUS = (
    "started",
    "first-written",
    "assigned",
    "second-written",
    "sealed",
    "ready",
    "page-built",
    "stage-rated",
    "last-rated",
    "complete",
    "other-version",
)
"""The stages that `babregen.review.gate.status` reports, in the order of the gate."""

GATE_STEPS = (
    "write-first",
    "assign",
    "write-second",
    "seal",
    "commit-seal",
    "push-seal",
    "page",
    "intake",
    "commit-rating",
    "commit-last",
    "check",
    "none",
)
"""The next steps that `babregen.review.gate.status` reports."""

CODING_STATUS = (
    "started",
    "own-page",
    "own-taken",
    "proposals-pending",
    "ready",
    "complete",
    "other-version",
)
"""The stages that `babregen.review.coding.status` reports, in the order of the coding."""

CODING_STEPS = (
    "page",
    "intake",
    "commit-answers",
    "propose",
    "check",
    "commit-final",
    "none",
)
"""The next steps that `babregen.review.coding.status` reports."""

QUOTE_ROLES = ("score", "records", "rebuild", "evaluation", "gap report")
"""What a quoted passage of a proposal is."""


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


def drawn_count(survivors: int) -> int:
    """The number of drawn survivors, by `DRAWN_RULE`.

    Args:
        survivors: The number of surviving mutants, at least 1.

    Returns:
        int: How many of them get a proposal written for an assigned verdict.

    Examples:
        ```{python}
        from babregen.review.vocab import drawn_count

        print([drawn_count(n) for n in (1, 2, 3, 5, 15, 25, 31)])
        ```
    """
    return 0 if survivors == 1 else max(1, (survivors + 5) // 10)
