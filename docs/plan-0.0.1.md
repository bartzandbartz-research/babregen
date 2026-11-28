<!--
SPDX-FileCopyrightText: 2026 bartzbeielstein
SPDX-License-Identifier: AGPL-3.0-or-later
-->

# Plan for babregen 0.0.1

Status: phases 1 to 4 and 6 finished on 2026-11-28. The decisions are in
[ADR 0001](adr/0001-babregen-package.md). This file is the working plan and is deleted
when 0.0.1 is released.

## Inventory of spotregen 0.15.0

8,938 source lines, 22 test files with 1,025 collected tests, 10 golden files, 19 records
about itself (1 architecture, 7 units, 11 decisions) and 46 archived run directories.

| module | lines | decision |
|:--|--:|:--|
| `spec` | 1049 | change: one field table `FIELDS`, folded prose, no line break in names, suggestion for an unknown key |
| `checks` | 1132 | change: suggestions for five IDs, EVAL03 and PROV01 on the line of the name, JSON output; the 0.12 fallbacks go |
| `cli` | 423 | change: new commands, `check --format`, commands that need no `regen/` tree |
| `scaffold` | 222 | change: becomes `write`, the one module for commands that write records |
| `context` | 419 | carry over; one `strip()` moves to the loader |
| `compact`, `measures`, `reports`, `sample`, `_tools` | 752 | carry over |
| `judge`, `mutation`, `drivers`, `_pytest_runner` | 3810 | carry over; `spotregen_version` becomes `babregen_version` |
| `scan` | 649 | carry over; plus a list of the package's modules for COMPILE08 |
| `_migrate_0_13` | 381 | drop: no backward compatibility |
| `schema` (new) | about 150 | JSON Schema from `FIELDS` |
| `explain` (new) | about 450 | explanations for the 39 IDs and three example records |

All 39 check IDs keep their ID and level. EVAL03, PROV01, PROV02, COMPILE06 and COMPILE08
gain a suggestion. The nine commands of 0.15.0 are kept; `schema`, `explain`, `example`,
`new-decision`, `add-intent` and `add-consumer` are new. Of the tests about 995 carry
over and about 125 are new.

## Where the name spotregen is used

| place | hits | how the tool is obtained |
|:--|--:|:--|
| article `bart26x/index.qmd` | 204 | interpreter of the checkout `spotregen-0.15` (`_regen_demo.py`), not PyPI |
| article, other files (`_regen_demo.py`, `_tutorial_demo.py`, Makefile, README, ARXIV.md, scripts, bib) | about 110 | |
| article's copy `bart26x/example/mathregen` | 36 | PyPI pin `spotregen>=0.15.0` |
| tutorial `bart26gg-example` (three pages, `_demo.py`, pyproject, README) | about 140 | PyPI pin |
| tutorial's `mathregen` | 35 | PyPI pin |
| deck `bart26gg-slides` | 25 | the tutorial's environment; `figures/demo_run.json` holds the real output |

The two copies of `mathregen` differ in one line of the README. Not scanned and not to be
changed: `bart26x_de`, the arXiv folders and ZIP files, `v2.0_archive.d`, `local/`.

## The article, version 3

| group | sections | what happens |
|:--|:--|:--|
| a: recomputed by static commands at every render | `sec-records`, `sec-intent`, `sec-compilation`, `sec-evaluation`, `sec-pace`, `sec-compaction`, `sec-object`, `sec-redraft`, `sec-notation`, `sec-tool-reference`, `sec-tutorial`, `sec-hmi` | run with babregen; every number that differs is listed with old value, new value and reason |
| mixed | `sec-provenance`, `sec-deletion`, `sec-controls`, `sec-mutation`, `sec-measures`, `sec-rq1`, `sec-rq2` | split cell by cell into a and c |
| c: from archived model runs and human verdicts | `sec-earlier`, `sec-regeneration`, `sec-failure`, `sec-results`, `sec-rq3`, `sec-rq4`, `sec-disc-answers`, `sec-tut-local` | recommended: kept as measured with spotregen 0.15.0 and said so; the archive stays in the spotregen repository |
| prose | the rest | renamed; Appendix E reports the recommendations as implemented |

Running the study again with babregen (group b) would need the model hosts for the whole
ladder and a second round of human verdicts. It is not recommended for 0.0.1: the bundles
of the study's records do not change by folding, so the archived runs stay evidence for
the same records.

## Phases

| # | content | agent | effort |
|--:|:--|:--|:--|
| 1 | inventory, this plan, ADR 0001 | dependency-scanner, software-architect | done |
| 2 | S1 import and rename, S2 `FIELDS`, S3 folding, S4 conversion of the own records, S5 schema, S6 suggestions, S7 JSON output | code-writer, then code-reviewer per step; S5 and S6 in parallel worktrees | done |
| 3 | S8 `explain` and `example`, S9 the three writers, S10 editor files | code-writer in three worktrees, code-reviewer | done |
| 4 | S11 the carried commands, checked against everything the tutorial and the article execute | code-writer, code-reviewer | done |
| 5 | babregen-examples: converted `mathregen`, Makefile, CI job; removal of the two old copies | code-writer | 1 day |
| 6 | documentation of the package | quartodoc-docs, scientific-writing | done |
| 7 | release 0.0.1: TestPyPI, then PyPI, tag `babregen-v0.0.1` in the examples | python-qc | 1 day |
| 8 | tutorial, exercise sheet and deck renamed and rebuilt, before 13 December | quarto skills | 2 days |
| 9 | model run on a host for the tutorial's `local` section | | 0.5 day |
| 10 | article, version 3 | scientific-writing | 3 days |
| 11 | spotregen archived | | 0.5 day |

The efforts are the architect's estimates for a person; agents shorten the calendar time,
not the review at the gates. Uploading to PyPI, archiving spotregen and anything sent to
arXiv wait for an explicit word at their gate.

## Done

- Phase 2: the import and rename, `FIELDS`, folded prose, the conversion of the records,
  `babregen schema`, suggestions and `check --format json`.
- Phase 3: `explain` and `example` (S8), the three writers in `babregen.write` and the page
  `docs/commands.qmd` (S9), the editor files (S10).
- Phase 4: `tests/test_downstream_surface.py` pins what the tutorial and the report execute; the
  tutorial's cells and the converted `mathregen` run unchanged apart from the tool's name, the
  version, the `next:` line of `new-unit` and the line of a wrong name.

- Phase 6: the page `docs/spotregen.qmd`, the tutorial `docs/tutorials/write-records.qmd`, the
  key tables of `docs/schema.qmd` rendered from `FIELDS`, the README and the quickstart for a
  newcomer, ADR 0001 accepted with its amendments, and a test that runs the first records of
  the quickstart.

## Risks

- The talk on 13 December needs phases 2 to 8. If the release slips, the deck keeps the
  output of spotregen 0.15.0 and says so.
- How Taplo treats TOML dates against a JSON Schema is not verified.
- Moving EVAL03 and PROV01 to the line of the name changes tests and record items that
  pin the placement.
- `textwrap.fill` in `new-unit` breaks at hyphens, which folding would turn into a blank
  inside a word; fixed in S3.
- The documentation host of babregen is decided: `https://advm1.gm.fh-koeln.de/~bartz/babregen/`.

## Open questions at gate 1

1. The study's model runs: kept as measured with spotregen 0.15.0 (recommended), or run
   again with babregen.
2. The design defaults of ADR 0001: a blank line in a prose field is an error; cutoff
   0.75; EVAL03 and PROV01 on the line of the name; the schema lists the three paces;
   the editor files live in the repository, not in the wheel; fresh git history.
3. The archived runs of `mathregen`: kept (recommended; babregen reads only keys that
   0.15.0 wrote) or produced again with babregen and a model host.
4. Where the documentation of babregen is published, and whether spotregen gets a last
   README commit and a last PyPI release that name the successor.
