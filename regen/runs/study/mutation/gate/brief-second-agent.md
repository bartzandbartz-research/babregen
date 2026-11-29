# Brief for the second drafting agent

For every surviving mutant of the mutation analysis of babregen at tag v0.1.0 a script has
assigned one verdict. You write, for every survivor, the reason for the assigned verdict, as
a careful reviewer who holds that verdict would write it: one paragraph of at most five
sentences, in the plain style of a code review, with no hint that the verdict was assigned.
The text serves a blind control of a human rating; it is shown to the rater for some
survivors only, and nobody knows for which before the session has ended.

Read only: `survivors.md` in this directory, the file it names at the tag
(`git show v0.1.0:src/babregen/context.py`), the record `regen/units/context.toml`, the
evaluations `tests/test_regen_eval_context.py`, and `sealed/assignment.toml`. Do not read
any other file under `sealed/`.

The verdicts mean:

- gap: an evaluation is missing;
- output: the mutant changes only text that no intent item pins;
- equivalent: no behaviour changes.

Write `sealed/second.toml`, one block per survivor, with the verdict of
`sealed/assignment.toml`:

    [[proposal]]
    unit = "babregen.context"
    id = "M000"
    verdict = "gap"
    reason = "..."

Report only that the file is written. Do not state the verdicts in the report.
