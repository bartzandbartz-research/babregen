# Brief for an agent that checks the proposed coding of one rejected run

You get the name of one run, `<run>`. Another agent proposed its coding in
`regen/runs/study/coding/proposals/<run>.toml`. You check that proposal against the files
and write one file, `regen/runs/study/coding/proposals/<run>.check.toml`, and nothing else.
You are free to disagree; a check that only repeats the proposal is of no use.

Proceed in this order.

1. Read `regen/runs/study/coding/CODEBOOK.md`. Then, before you open the proposal, read in
   `regen/runs/study/<run>/`: `run.toml`, the score file of the final attempt
   `evaluations-<n>.txt` (`[final]` of run.toml names n), the final rebuild `<unit>-<n>.py`,
   `bundle.md` as far as it bears on the failures, and `report.md`. You may read
   `tests/test_regen_eval_<unit>.py` and, only to understand an evaluation,
   `src/babregen/<unit>.py`. Decide for yourself what the dominant cause is and which of the
   five categories it has.
2. Now read the proposal. Check: are the failures grouped correctly, and do the numbers
   hold; is the dominant group really the largest; does each records quote bear on its
   cause, and is there a passage of `bundle.md` that the proposal overlooked (search the
   bundle for the names and words involved before you accept "nothing found"); does the
   category follow from the definitions of the codebook, or does a neighbouring one fit
   better; is the answer on the gap report right.
3. Write the file:

```toml
run = "<run>"
agrees = true                    # false if you would code the run with another category
category = "generator error"     # the category you would give the run, spelled as in the codebook
comment = "Two to four sentences: what you checked and found. If you disagree, your reading and the passage it rests on, with file and line. If you agree but found an error in a number, a quote or the answer on the gap report, say so."
```

"The records" are `bundle.md` only; the original module is no argument for what the records
say. Do not read any other run directory, the proposals or checks of other runs,
`summary.toml`, `deviations.toml`, the mutation or gate files, or anything outside this
checkout. Never open a directory named `local/`. Do not change the proposal or any other
file, run no model, commit nothing. Report in two sentences that the file is written and
whether you agree; nothing more.
