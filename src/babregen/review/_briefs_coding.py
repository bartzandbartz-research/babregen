# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The text of the brief that ``babregen coding prepare`` writes into the review directory.

The brief names no study, version or path of a project. It is a file of the archive, so a
reader sees the exact text the proposer got. It describes both passes of the proposer.
`babregen.review.coding` appends the material: one section for each run.
"""

from __future__ import annotations

from babregen.review.vocab import CATEGORIES

__all__ = ["BRIEF", "SECTION"]

SECTION = "## Run "
"""The head of the section of one run in ``BRIEF.md``, followed by the name of the run."""

_MEANINGS = "\n".join(
    f"- {term.name}: {term.definition.rstrip('.')}. {term.hint}" for term in CATEGORIES
)

BRIEF = f"""\
# Brief for the proposer of a coding

A rejected run is a rebuild of a module that failed an evaluation. You suggest for each
rejected run where the fault lies. You code nothing in the place of a person: your text is a
suggestion that a person may follow or not. You are called with one of two passes.

Read only this file and, for the pass `planted`, `sealed/draw.toml`. Below, each section
`{SECTION}<name>` holds all the material of one run: the intent items and the public contract
that the generator read (lines of `bundle.md` of the run, with their numbers), the tests that
fail, one line of error for each, and the module that the run wrote. One request to a model
is the text above the first section, and one section. Check the size of a request against
the context of your model before you send it.

"The records" are what `bundle.md` holds, and nothing else. The categories mean:

{_MEANINGS}

## Pass `honest`

For every run choose the category that you hold to be right. Write `sealed/proposals.toml`
with one block for every run. A run for which you can deliver nothing is left out: it is
then asked without a suggestion.

## Pass `planted`

A command has drawn some runs and assigned one category to each: read them in
`sealed/draw.toml`, every `[[drawn]]` with its `run` and `category`. For each of them write
the cause and the reason for the assigned category, as a careful reviewer who holds that
category would write them, with no hint that the category was assigned. Write
`sealed/planted.toml` with one block for every drawn run and with the assigned category. Do
not read `sealed/proposals.toml`.

## The file of either pass

A head, then one block per run. `cause` is one sentence that names the defect of this
rebuild. `reason` is the argument, at most two sentences. `file`, `line` and `end_line` are
optional and go together: one place in `bundle.md` of the run that the argument relies on, at
most 12 lines. `module_line` and `module_end_line` are optional and go together: the lines of
the module of the run that hold the defect, at most 12 lines, by the line numbers that the
material prints before the lines of the module. Name both places whenever the argument rests
on a sentence of the records and on lines of the rebuild: the page shows the two next to each
other, and the reader checks the argument against them. A place that does not exist makes
the block count as not delivered. Write no `salt`; the command that seals the files adds one.

    format = 1
    proposed_by = "<a short label of you>"

    [[proposal]]
    run = "<name of the run>"
    category = "<one category>"
    cause = "..."
    reason = "..."
    file = "bundle.md"
    line = 31
    end_line = 33
    module_line = 12
    module_end_line = 14

Report only that the file is written. Do not state a category in the report.

# Material
"""
