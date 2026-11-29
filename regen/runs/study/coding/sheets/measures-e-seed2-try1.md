# Coding sheet: measures-e-seed2-try1

Filled by `sheets.py` from `run.toml` and the score files of the run. It holds no
text of a model and no proposed category or cause. The codebook is
`coding/CODEBOOK.md`; the run directory is `measures-e-seed2-try1/`.

## Run

- unit: `babregen.measures`
- seed: 2
- base commit: `a7c5b0b42e1aecdf108bb39dbd464f2dd1ced02d`
- status: completed; accepted: false; rule: accept/1
- attempts: 3
- final attempt: 2

## Attempt 1

- candidate: `measures-e-seed2-try1/measures-1.py`; score file: `measures-e-seed2-try1/evaluations-1.txt`
- evaluations: 16 passed, 2 failed, 0 errors

Failing evaluations, each with the first line of its failure:

- `FAILED tests/test_regen_eval_measures.py::test_rows_run_slow_then_medium_then_fast_and_by_name`
  - `tests/test_regen_eval_measures.py:211: AssertionError: assert ['samplepkg.c...kg.core.zeta'] == ['samplepkg.c...kg.core.calc']`
- `FAILED tests/test_regen_eval_measures.py::test_the_total_row_sums_the_counts_and_takes_the_share_of_the_sums`
  - `tests/test_regen_eval_measures.py:223: AssertionError: assert ['| samplepkg...a', '| total'] == ['| samplepkg...c', '| total']`

## Attempt 2 (final)

- candidate: `measures-e-seed2-try1/measures-2.py`; score file: `measures-e-seed2-try1/evaluations-2.txt`
- evaluations: 16 passed, 2 failed, 0 errors

Failing evaluations, each with the first line of its failure:

- `FAILED tests/test_regen_eval_measures.py::test_rows_run_slow_then_medium_then_fast_and_by_name`
  - `tests/test_regen_eval_measures.py:211: AssertionError: assert ['samplepkg.c...kg.core.zeta'] == ['samplepkg.c...kg.core.calc']`
- `FAILED tests/test_regen_eval_measures.py::test_the_total_row_sums_the_counts_and_takes_the_share_of_the_sums`
  - `tests/test_regen_eval_measures.py:223: AssertionError: assert ['| samplepkg...a', '| total'] == ['| samplepkg...c', '| total']`

## Attempt 3

- wrote no module; class of the reply: `unchanged`

## Final candidate: unit tests and dependents

- unit tests: 9 passed, 2 failed, 0 errors (`measures-e-seed2-try1/unit_tests.txt`; no criterion of accept/1)
- dependents: 6 passed, 0 failed (`measures-e-seed2-try1/dependents.txt`)

- `PASS import babregen`
- `PASS import babregen.commands.measures`
- `PASS docstring example UnitMeasures #1`
- `PASS docstring example unit_measures #1`
- `PASS docstring example measure_units #1`
- `PASS docstring example measures_table #1`
