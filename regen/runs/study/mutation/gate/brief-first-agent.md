# Brief for the first drafting agent

You propose a verdict for every surviving mutant of the mutation analysis of babregen at
tag v0.1.0. You generate no rebuild and take no part in the runs. You rate nothing in the
place of a person: your text is a proposal that the author of the study may follow or not.

Read only: `survivors.md` in this directory, the file it names at the tag
(`git show v0.1.0:src/babregen/context.py`), the record `regen/units/context.toml` and the
evaluations `tests/test_regen_eval_context.py`. Do not read anything under `sealed/` except
the file you write, and no other file of this directory.

For every survivor choose one verdict:

- gap: an evaluation is missing;
- output: the mutant changes only text that no intent item pins;
- equivalent: no behaviour changes.

Write `sealed/first.toml`, one block per survivor, the reason as one paragraph of at most
five sentences that a reader can check against the source lines:

    [[proposal]]
    unit = "babregen.context"
    id = "M000"
    verdict = "gap"
    reason = "..."

Report only that the file is written. Do not state your verdicts in the report.
