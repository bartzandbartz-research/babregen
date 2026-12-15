# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The texts of the two briefs that ``babregen coding start`` writes, and the codebook.

The briefs are files in the review directory so that the archive keeps the exact text the
agents got. They name no study and no version: the review directory, the commands and the
rules of a proposal come in as arguments or are stated here. The procedure and the rules
are shared with the intro of the page, so the person and the agents work from one text.
"""

from __future__ import annotations

from babregen.review.vocab import CATEGORIES, CONFIDENCE, GAP_ANSWERS

__all__ = ["PROCEDURE", "RULES", "brief_check_text", "brief_text", "codebook_text"]

PROCEDURE: tuple[str, ...] = (
    (
        "Find why the final candidate was rejected: evaluations failed or were not "
        "collected, dependents failed, or both. List the distinct causes (one cause may "
        "fail many evaluations)."
    ),
    (
        "For each cause, find the place in `bundle.md` that bears on it, quote it with its "
        "line number, and assign one category by the definitions above."
    ),
    (
        "The category of the run is the category of its dominant cause: the cause that "
        "keeps the most evaluations from passing (a cause that prevents collection keeps "
        "all of them). If two causes are equal, take the one that comes first in the order "
        "of the list above and say so."
    ),
    (
        "If the run has a `report.md` (the gap report the generator wrote), state whether "
        "it names the dominant cause: yes, partly, no."
    ),
)
"""The procedure per run, in order."""

RULES: tuple[str, ...] = (
    (
        '"The records" are what `bundle.md` holds, and nothing else. The original module '
        "is not a source for the generator and no argument for what the records say; read "
        "it only to understand an evaluation. Failure text that a repair session received "
        "is not part of the records."
    ),
    (
        "When no single cause has a majority of the evaluations, group the defects by the "
        "intent item or contract entry of the bundle that they violate; the largest group "
        "is dominant, and the reason says how the defects were grouped."
    ),
    (
        "A run that wrote no module has no final candidate. Code it from its sessions "
        "(`sessions.jsonl`): it is a generator error unless the driver failed."
    ),
)
"""Rules that apply to every run."""


def codebook_text() -> str:
    """The categories, the procedure and the rules as Markdown.

    Returns:
        str: The codebook, built from `babregen.review.vocab` and the two tuples of
            this module.

    Examples:
        ```{python}
        from babregen.review._briefs_coding import codebook_text

        print(codebook_text().splitlines()[0])
        ```
    """
    lines = ["## Categories", ""]
    lines += [f"- {term.name}: {term.definition}" for term in CATEGORIES]
    lines += ["", "How to tell a category from its neighbour:", ""]
    lines += [f"- {term.name}: {term.hint}" for term in CATEGORIES]
    lines += ["", "## Procedure per run", ""]
    lines += [f"{n}. {step}" for n, step in enumerate(PROCEDURE, 1)]
    lines += ["", "## Rules", ""]
    lines += [f"- {rule}" for rule in RULES]
    lines += ["", "## Confidence and the gap report", ""]
    lines += [f"- confidence {term.name}: {term.definition}" for term in CONFIDENCE]
    lines += [f"- gap report {term.name}: {term.definition}" for term in GAP_ANSWERS]
    return "\n".join(lines) + "\n"


_QUOTE_RULES = """\
## The quote rules

`babregen coding check` compares every quote with the file it names. A quote is one to six
consecutive lines, copied exactly (spaces at the start and the end of a line do not count;
several lines are joined with `\\n`). `line` is the number of the first quoted line, counted from 1. Of
one long line you may quote a contiguous part of at least 20 characters instead of the
whole line. `file` is relative to the run directory; a file that starts with `tests/` or
`src/` is read at the commit `base` of the run (see `<DIR>/coding.toml`), not from the
working tree, and is written as that path, for example `tests/test_regen_eval_<unit>.py`.
"""

_BRIEF = """\
# Brief for an agent that proposes the coding of one rejected run

You get the name of one run, `<run>`. It is one of the runs listed in `<DIR>/coding.toml`;
the `path` of its table is its run directory, and `base` is the commit it was judged
against. You write one file, `<DIR>/proposals/<run>.toml`, and nothing else. A person codes
the same run; your proposal is shown to that person only after they have saved their own
answer, and the person decides. You may be asked before or after the person has given their
own answer. Never show your proposal to the person who codes the run, and do not tell them
what is in it; they must answer on their own first.

Read the codebook below, then in the run directory `run.toml`, `bundle.md` (all the
generator saw), the final rebuild `<unit>-<n>.py` (`[final]` of `run.toml` names n),
`evaluations-<n>.txt`, `dependents.txt`, `unit_tests.txt` and, if the run has one,
`report.md`. You may read the evaluation file `tests/test_regen_eval_<unit>.py` and, only
to understand an evaluation, the original module of the unit, both at the commit `base`
(`git show <base>:<path>`).

Do not read any other run directory, the proposals or checks of other runs, any file of a
mutation gate, or anything outside this project. Run no model, change no other file,
commit nothing.

<CODEBOOK>
## Output

```toml
format = 1
run = "<run>"
proposed_by = "a label for you, for example the name of the agent"
final_attempt = 3                # as in run.toml; leave it out if the run wrote no module
category = "generator error"     # one of the five categories, spelled as above
confidence = "high"              # high | medium | low
dominant_group = 1               # number of the dominant group below, counted from 1
dominant_cause = "One or two sentences."
reason = "Why this category and not the neighbouring one. At most four sentences."
evaluations_failed = 5           # failing or erroring evaluations of the final attempt
evaluations_total = 16
gap_report = "partly"            # yes | partly | no; only if the run has a report.md
gap_report_comment = "One sentence."   # only if the run has a report.md

[[quote]]                        # only if the run has a report.md and gap_report is yes or partly
role = "gap report"
file = "report.md"
line = 12
text = "the exact text of that line"

[[group]]                        # one table per distinct cause, at most six, largest first
title = "Short name of the cause"
category = "generator error"
evaluations = 4                  # how many evaluations of the final attempt this cause fails
tests = ["tests/test_regen_eval_x.py::test_x"]   # their node ids, as in the score file
expected = "What the evaluations demand, in plain words, one or two sentences."
delivered = "What the rebuild does instead, one or two sentences."
records_searched = ""            # if no passage of bundle.md bears on the cause: what you searched for

[[group.quote]]                  # one to six per group
role = "score"                   # score | records | rebuild | evaluation | gap report
file = "evaluations-3.txt"       # relative to the run directory; an evaluation file as tests/...
line = 120
text = "the exact text of the line; several consecutive lines are joined with \\n"
```

Every group needs at least one quote of role `score` and one of role `rebuild`, and one of
role `records` unless `records_searched` says that nothing was found. `evaluations` of a
group equals the number of its `tests`. The groups together name every failing evaluation,
so `evaluations_failed` equals the number of distinct node ids over all groups; an
evaluation that fails by two causes is listed under both, so the numbers of the groups may
add up to more than `evaluations_failed`. An evaluation that did not run to a verdict, which
the score file lists after the line `babregen: skipped evaluations` and `run.toml` counts as
`evaluations_skipped`, is no failing evaluation: it is counted in neither number and belongs
to no group, although the run is rejected for it. The dominant group is the one with the most
evaluations, and its category is the category of the run. Write plain English that a reader
without the files understands; name no other run and no expectation about the outcome.

<QUOTES>
Before you finish, run from the project root

    babregen coding check <DIR> <run>

and correct the file until it prints `ok`. Report in two sentences that the file is
written and whether the check passed; do not repeat the proposal in your report.
"""

_BRIEF_CHECK = """\
# Brief for an agent that checks the proposed coding of one rejected run

You get the name of one run, `<run>`. Another agent proposed its coding in
`<DIR>/proposals/<run>.toml`. You check that proposal against the files and write one
file, `<DIR>/proposals/<run>.check.toml`, and nothing else. You are free to disagree; a
check that only repeats the proposal is of no use. You may be asked before or after the
person who codes the run has given their own answer. Never show the proposal or your check
to that person, and do not tell them what is in them.

Proceed in this order.

1. Read the codebook below. Then, before you open the proposal, read in the run directory
   (the `path` of the run in `<DIR>/coding.toml`): `run.toml`, the score file of the final
   attempt `evaluations-<n>.txt` (`[final]` of `run.toml` names n), the final rebuild
   `<unit>-<n>.py`, `bundle.md` as far as it bears on the failures, and `report.md` if the
   run has one. You may read `tests/test_regen_eval_<unit>.py` and, only to understand an
   evaluation, the original module of the unit, both at the commit `base` of the run
   (`git show <base>:<path>`). Decide for yourself what the dominant cause is and which of
   the five categories it has.
2. Now read the proposal. Check: are the failures grouped correctly, and do the numbers
   hold; is the dominant group really the largest; does each records quote bear on its
   cause, and is there a passage of `bundle.md` that the proposal overlooked (search the
   bundle for the names and words involved before you accept "nothing found"); does the
   category follow from the definitions of the codebook, or does a neighbouring one fit
   better; is the answer on the gap report right (if the run has a report).
3. Write the file:

```toml
format = 1
run = "<run>"
checked_by = "a label for you, for example the name of the agent"
proposal_sha256 = "64 hex digits: the SHA-256 of the proposal file you checked"
agrees = true                    # false if you would code the run with another category
category = "generator error"     # the category you would give the run, spelled as in the codebook
comment = "Two to four sentences: what you checked and found. If you disagree, your reading and the passage it rests on, with file and line. If you agree but found an error in a number, a quote or the answer on the gap report, say so."
```

`agrees` is true exactly when `category` is the category of the proposal. To get the
hash, run

    python3 -c "import hashlib,sys; print(hashlib.sha256(open(sys.argv[1],'rb').read()).hexdigest())" <DIR>/proposals/<run>.toml

Do not read any other run directory, the proposals or checks of other runs, any file of a
mutation gate, or anything outside this project. Do not change the proposal or any other
file, run no model, commit nothing. Run from the project root

    babregen coding check <DIR> <run>

and correct your file until it prints `ok`. Report in two sentences that the file is
written and whether you agree; nothing more.

<CODEBOOK>"""


def brief_text(directory: str) -> str:
    """The brief for an agent that proposes the coding of one run.

    Args:
        directory: The review directory, relative to the project root, with ``/``.

    Returns:
        str: The Markdown of ``BRIEF.md``.

    Examples:
        ```{python}
        from babregen.review._briefs_coding import brief_text

        print(brief_text("regen/runs/demo/coding").splitlines()[0])
        ```
    """
    return (
        _BRIEF.replace("<CODEBOOK>\n", codebook_text() + "\n")
        .replace("<QUOTES>\n", _QUOTE_RULES + "\n")
        .replace("<DIR>", directory)
    )


def brief_check_text(directory: str) -> str:
    """The brief for the second agent, who checks a proposal.

    Args:
        directory: The review directory, relative to the project root, with ``/``.

    Returns:
        str: The Markdown of ``BRIEF-CHECK.md``.

    Examples:
        ```{python}
        from babregen.review._briefs_coding import brief_check_text

        print(brief_check_text("regen/runs/demo/coding").splitlines()[0])
        ```
    """
    return _BRIEF_CHECK.replace("<CODEBOOK>", codebook_text()).replace(
        "<DIR>", directory
    )
