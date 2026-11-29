# Codebook for the failure analysis (study-protocol, clause 12)

The five categories, the procedure and the two clarifications are those of the codebook of
version 2 of the working paper, word for word. Paths and names are those of this study;
`deviations.toml` (C1) lists the change. The author codes on the page `coding.html` in this directory.

Object: every run of the study that was not accepted. One run is one directory
`regen/runs/study/<name>/` of the babregen checkout at v0.1.0 with `run.toml`, `bundle.md`
(all the generator saw), `<unit>-<n>.py` (the rebuild of attempt n), `evaluations-<n>.txt`
(output of the durable evaluations for attempt n), `dependents.txt`, `unit_tests.txt`,
`report.md` (the gap report the generator wrote) and `sessions.jsonl`.

A run is coded from its final candidate (the last attempt that wrote a module; `[final]` of
run.toml names it), its score files and its gap report. A run that wrote no module is coded
from its sessions and is a generator error unless the driver failed.

## Categories (wording of the protocol)

- missing knowledge: the records do not say what the evaluations demand.
- ambiguous knowledge: the records allow the candidate's reading.
- byte-level pinning: an evaluation pins text that no intent item states.
- generator error: the records say it, the candidate does not do it.
- harness error: the driver or the judge failed, not the candidate.

"The records" are what `bundle.md` holds. The original module is not a source for the
generator and is no argument for what the records say; the coder may read it
(`src/babregen/<unit>.py`) only to understand an evaluation.

## Procedure per run

1. Find why the final candidate was rejected: evaluations failed or not collected, dependents
   failed, or both. List the distinct causes (one cause may fail many evaluations).
2. For each cause, find the place in `bundle.md` that bears on it, quote it with its line
   number, and assign one category by the definitions above.
3. The category of the run is the category of its dominant cause: the cause that keeps the
   most evaluations from passing (a cause that prevents collection keeps all of them). If two
   causes are equal, take the one that comes first in the order of the list above and say so.
4. Read `report.md` and state whether it names the dominant cause (yes, partly, no).

## Output: one `[[run]]` table per run, in `coding-author.toml`

    [[run]]
    name = "reports-e-seed1-try1"         # directory name
    final_attempt = 3
    started_at = "2026-11-30T08:00:00Z" # UTC, when the coding of this run began
    ended_at = "2026-11-30T08:25:00Z"   # UTC, when it ended
    category = "generator error"        # one of the five, spelled as above
    confidence = "high"                 # high | medium | low
    dominant_cause = "..."              # one or two sentences
    bundle_evidence = "bundle.md:123: ..."   # the quoted place of the records, or "nothing found; searched for ..."
    candidate_evidence = "reports-3.py:45: ..." # the place of the candidate
    evaluations_affected = "19 of 28"   # by the dominant cause, as far as it can be told
    reason = "..."                      # why this category and not the neighbouring one
    other_causes = [ { category = "...", what = "...", evaluations = "3" } ]   # may be empty
    gap_report_names_cause = "no"       # yes | partly | no
    note = ""                           # anything a reader should know; may be empty

## Clarifications (from the earlier study, where they were added on 2026-11-26)

They apply to every run of this study:

1. "The records" are `bundle.md` only; failure text that a repair session received is not
   part of the records.
2. When no single cause has a majority of the evaluations, defects are grouped by the intent
   item or contract entry of the bundle that they violate; the largest group is dominant, and
   `note` says how the coder grouped.
