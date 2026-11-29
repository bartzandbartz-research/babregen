# Brief for an agent that proposes the coding of one rejected run

You get the name of one run, `<run>`. Its directory is `regen/runs/study/<run>/` of this
checkout. You write one file, `regen/runs/study/coding/proposals/<run>.toml`, and nothing
else. Your proposal is shown to the author of the study as a proposal; he decides.

Read: `regen/runs/study/coding/CODEBOOK.md` (categories, procedure, clarifications), then in
the run directory `run.toml`, `bundle.md`, the final rebuild `<unit>-<n>.py` (`[final]` of
run.toml names n), `evaluations-<n>.txt`, `dependents.txt`, `unit_tests.txt` and
`report.md`. You may read the evaluation file `tests/test_regen_eval_<unit>.py` and, only
to understand an evaluation, the original module `src/babregen/<unit>.py`.

Do not read any other run directory, `coding/proposals/` of other runs, `summary.toml`,
`deviations.toml`, the mutation or gate files, or anything outside this checkout. Never
open a directory named `local/`. Run no model, change no other file, commit nothing.

Rules of the codebook that matter most: "the records" are `bundle.md` only; the original
module is no argument for what the records say; the category of the run is that of its
dominant cause, the cause that keeps the most evaluations from passing; when no single
cause has a majority, group the defects by the intent item or contract entry of the bundle
that they violate.

## Output

```toml
run = "<run>"
final_attempt = 3
category = "generator error"     # missing knowledge | ambiguous knowledge | byte-level pinning | generator error | harness error
confidence = "high"              # high | medium | low
dominant_group = 1               # number of the dominant group below, counted from 1
dominant_cause = "One or two sentences."
reason = "Why this category and not the neighbouring one. At most four sentences."
evaluations_failed = 5           # failing or erroring evaluations of the final attempt
evaluations_total = 16
gap_report = "partly"            # does report.md name the dominant cause: yes | partly | no
gap_report_comment = "One sentence."

[[quote]]                        # only if gap_report is yes or partly: the sentence of report.md
role = "gap report"
file = "report.md"
line = 12
text = "the exact text of that line"

[[group]]                        # one table per distinct cause, at most six, largest first
title = "Short name of the cause"
category = "generator error"
evaluations = 4                  # how many evaluations of the final attempt this cause fails
tests = ["tests/test_regen_eval_reports.py::test_x"]   # their node ids, as in the score file
expected = "What the evaluations demand, in plain words, one or two sentences."
delivered = "What the rebuild does instead, one or two sentences."
records_searched = ""            # if no passage of bundle.md bears on the cause: what you searched for

[[group.quote]]                  # one to six per group
role = "score"                   # score | records | rebuild | evaluation
file = "evaluations-3.txt"       # relative to the run directory; an evaluation file as tests/...
line = 120                       # line number of the first quoted line, counted from 1
text = "the exact text of the line; several consecutive lines are joined with \n"
```

Every group needs at least one quote of role `score` and one of role `rebuild`, and one of
role `records` unless `records_searched` says that nothing was found. Keep a quote short:
one to six consecutive lines, copied exactly (leading and trailing blanks may be dropped). Of one
long line you may quote a contiguous part of at least 20 characters instead of the whole line.
An evaluation that fails by two causes is listed under both, so the
numbers of the groups may add up to more than `evaluations_failed`; together the groups name
every failing evaluation, and the dominant group is the one with the most evaluations (by
clarification 2 of the codebook, group by the intent item or contract entry that is violated). Write plain
English that a reader without the files understands; name no other run and no expectation
about the study.

Before you finish, run from the repository root

    python3 regen/runs/study/coding/proposals/check_quotes.py <run>

and correct the file until it prints `ok`. Report in two sentences that the file is written
and whether the check passed; do not repeat the proposal in your report.
