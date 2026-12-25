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

from babregen.decide import words

CATEGORIES = words.CATEGORIES
CODINGS = words.CODING
RATINGS = words.GATE
TOOL_FAILURE = words.TOOL_FAILURE
VERDICTS = words.VERDICTS
Term = words.Term
names = words.names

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
