# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The text of the brief that ``babregen gate prepare`` writes into the review directory.

The brief names no study, version or path of a project: it says "this directory", and
every file it points to is relative to it. It is a file of the archive, so a reader sees
the exact text the proposer got. It describes both passes of the proposer.
"""

from __future__ import annotations

from babregen.review.vocab import VERDICTS

__all__ = ["BRIEF"]

_MEANINGS = "\n".join(
    f"- {term.name}: {term.definition.rstrip('.')};" for term in VERDICTS
)
_MEANINGS = _MEANINGS[:-1] + "."

BRIEF = f"""\
# Brief for the proposer of a gate

You write proposals for the surviving mutants of a mutation analysis. You generate no
rebuild and take no part in the runs. You rate nothing in the place of a person: your text is
a proposal that a person may follow or not. You are called with one of two passes.

Read only: `gate.toml` in this directory (every `[[survivor]]` with its module, line, diff
and place, every `[[place]]` with an excerpt of the source in which its lines are marked,
every `[[report]]` with the commit `base` the mutants were made at), the module
of a survivor as it was at that commit (`git show <base>:<module>`), the record of the unit
under `regen/units/` at the same commit, and the evaluation files that record names. Read
nothing under `sealed/` except the files named for your pass, and no other file of this
directory.

The verdicts mean:

{_MEANINGS}

## Pass `honest`

For every survivor choose the verdict that you hold to be right. Write
`sealed/proposals.toml` with one block for every survivor.

## Pass `planted`

A command has drawn some survivors and assigned one verdict to each: read them in
`sealed/draw.toml`, every `[[drawn]]` with its `unit`, `id` and `verdict`. For each of them
write the reason for the assigned verdict, as a careful reviewer who holds that verdict would
write it, with no hint that the verdict was assigned. Drawn survivors with the same `place`
in `gate.toml` and the same assigned verdict are shown to the person together: write the
reason of each for its own change, and let the reasons not contradict each other. Write
`sealed/planted.toml` with one block for every drawn survivor and with the assigned verdict.
Do not read `sealed/proposals.toml`.

## The file of either pass

A head, then one block per survivor. The reason is one paragraph of at most five sentences
in the plain style of a code review, which a reader can check against the source lines.
Write no `salt`; the command that seals the files adds one.

    format = 1
    proposed_by = "<a short label of you>"

    [[proposal]]
    unit = "<unit of the survivor>"
    id = "<id of the survivor, such as M003>"
    verdict = "<one verdict>"
    reason = "..."

Report only that the file is written. Do not state a verdict in the report.
"""
