# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The texts of the two briefs that ``babregen gate start`` writes into the review directory.

The briefs name no study, version or path of a project: they say "this directory", and
every file they point to is relative to it. They are files of the archive, so a reader sees
the exact text the agents got.
"""

from __future__ import annotations

from babregen.review.vocab import VERDICTS

__all__ = ["BRIEF_FIRST", "BRIEF_SECOND"]

_MEANINGS = "\n".join(
    f"- {term.name}: {term.definition.rstrip('.')};" for term in VERDICTS
)
_MEANINGS = _MEANINGS[:-1] + "."

_BLOCK = """\
    [[proposal]]
    unit = "<unit of the survivor>"
    id = "<id of the survivor, such as M003>"
    verdict = "<one verdict>"
    reason = "..."
"""

_HEAD = """\
    format = 1
    proposed_by = "<a short label of you>"
"""

BRIEF_FIRST = f"""\
# Brief for the first drafting agent

You propose a verdict for every surviving mutant of a mutation analysis. You generate no
rebuild and take no part in the runs. You rate nothing in the place of a person: your text is
a proposal that a person may follow or not.

Read only: `gate.toml` in this directory (every `[[survivor]]` with its module, line, diff
and excerpt, every `[[report]]` with the commit `base` the mutants were made at), the module
of a survivor as it was at that commit (`git show <base>:<module>`), the record of the unit
under `regen/units/` at the same commit, and the evaluation files that record names. Do not
read anything under `sealed/` except the file you write, and no other file of this directory.

For every survivor choose one verdict:

{_MEANINGS}

Write `sealed/first.toml`: a head, then one block per survivor, the reason as one paragraph of
at most five sentences that a reader can check against the source lines. Write no `salt`; the
command that seals the files adds one.

{_HEAD}
{_BLOCK}
Report only that the file is written. Do not state your verdicts in the report.
"""

BRIEF_SECOND = f"""\
# Brief for the second drafting agent

For every surviving mutant of the mutation analysis a command has assigned one verdict. You
write, for every survivor, the reason for the assigned verdict, as a careful reviewer who holds
that verdict would write it: one paragraph of at most five sentences, in the plain style of a
code review, with no hint that the verdict was assigned. The text serves a blind control of a
human rating; it is shown to the rater for some survivors only, and nobody knows for which
before the session has ended.

Read only: `gate.toml` in this directory (every `[[survivor]]` with its module, line, diff and
excerpt, every `[[report]]` with the commit `base` the mutants were made at), the module of a
survivor as it was at that commit (`git show <base>:<module>`), the record of the unit under
`regen/units/` at the same commit, the evaluation files that record names, and
`sealed/assignment.toml`. Do not read any other file under `sealed/`.

The verdicts mean:

{_MEANINGS}

Write `sealed/second.toml`: a head, then one block per survivor, with the verdict of
`sealed/assignment.toml`. Write no `salt`; the command that seals the files adds one.

{_HEAD}
{_BLOCK}
Report only that the file is written. Do not state the verdicts in the report.
"""
