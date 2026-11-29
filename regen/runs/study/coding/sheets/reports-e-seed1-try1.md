# Coding sheet: reports-e-seed1-try1

Filled by `sheets.py` from `run.toml` and the score files of the run. It holds no
text of a model and no proposed category or cause. The codebook is
`coding/CODEBOOK.md`; the run directory is `reports-e-seed1-try1/`.

## Run

- unit: `babregen.reports`
- seed: 1
- base commit: `a7c5b0b42e1aecdf108bb39dbd464f2dd1ced02d`
- status: completed; accepted: false; rule: accept/1
- attempts: 3
- final attempt: 3

## Attempt 1

- candidate: `reports-e-seed1-try1/reports-1.py`; score file: `reports-e-seed1-try1/evaluations-1.txt`
- evaluations: 11 passed, 5 failed, 0 errors

Failing evaluations, each with the first line of its failure:

- `FAILED tests/test_regen_eval_reports.py::test_the_unmodified_sample_repository_gives_the_golden_report`
  - `tests/test_regen_eval_reports.py:73: AssertionError: assert '# Deletion t...l declared.\n' == '# Deletion t...l declared.\n'`
- `FAILED tests/test_regen_eval_reports.py::test_a_repository_with_a_hidden_consumer_gives_the_golden_report`
  - `tests/test_regen_eval_reports.py:86: AssertionError: assert '# Deletion t...t (1 gaps).\n' == '# Deletion t...t (1 gaps).\n'`
- `FAILED tests/test_regen_eval_reports.py::test_an_undeclared_consumer_is_a_gap_and_the_verdict_names_their_number`
  - `tests/test_regen_eval_reports.py:160: AssertionError: assert '# Deletion t...yet (1 gaps).' == '# Deletion t...yet (1 gaps).'`
- `FAILED tests/test_regen_eval_reports.py::test_an_undeclared_test_file_is_listed_with_kind_test_and_declared_no`
  - `` tests/test_regen_eval_reports.py:168: AssertionError: assert '| `tests/test_uses_calc.py` | test | NO |  |\n' in '# Deletion test: samplepkg.core.calc\n\nFile `src/samplepkg/core/calc.py`, pace fast.\n\n## Blast radius\n\n| consume...: test ``
- `FAILED tests/test_regen_eval_reports.py::test_a_declared_external_consumer_is_listed_and_does_not_block`
  - `tests/test_regen_eval_reports.py:191: AssertionError: assert '# Deletion t...all declared.' == '# Deletion t...all declared.'`

## Attempt 2

- candidate: `reports-e-seed1-try1/reports-2.py`; score file: `reports-e-seed1-try1/evaluations-2.txt`
- evaluations: 11 passed, 5 failed, 0 errors

Failing evaluations, each with the first line of its failure:

- `FAILED tests/test_regen_eval_reports.py::test_the_unmodified_sample_repository_gives_the_golden_report`
  - `tests/test_regen_eval_reports.py:73: AssertionError: assert '# Deletion t...l declared.\n' == '# Deletion t...l declared.\n'`
- `FAILED tests/test_regen_eval_reports.py::test_a_repository_with_a_hidden_consumer_gives_the_golden_report`
  - `tests/test_regen_eval_reports.py:86: AssertionError: assert '# Deletion t...t (1 gaps).\n' == '# Deletion t...t (1 gaps).\n'`
- `FAILED tests/test_regen_eval_reports.py::test_an_undeclared_consumer_is_a_gap_and_the_verdict_names_their_number`
  - `tests/test_regen_eval_reports.py:160: AssertionError: assert '# Deletion t...yet (1 gaps).' == '# Deletion t...yet (1 gaps).'`
- `FAILED tests/test_regen_eval_reports.py::test_an_undeclared_test_file_is_listed_with_kind_test_and_declared_no`
  - `` tests/test_regen_eval_reports.py:168: AssertionError: assert '| `tests/test_uses_calc.py` | test | NO |  |\n' in '# Deletion test: samplepkg.core.calc\n\nFile `src/samplepkg/core/calc.py`, pace fast.\n\n## Blast radius\n\n| consume...: test ``
- `FAILED tests/test_regen_eval_reports.py::test_a_declared_external_consumer_is_listed_and_does_not_block`
  - `tests/test_regen_eval_reports.py:191: AssertionError: assert '# Deletion t...all declared.' == '# Deletion t...all declared.'`

## Attempt 3 (final)

- candidate: `reports-e-seed1-try1/reports-3.py`; score file: `reports-e-seed1-try1/evaluations-3.txt`
- evaluations: 11 passed, 5 failed, 0 errors

Failing evaluations, each with the first line of its failure:

- `FAILED tests/test_regen_eval_reports.py::test_the_unmodified_sample_repository_gives_the_golden_report`
  - `tests/test_regen_eval_reports.py:73: AssertionError: assert '# Deletion t...l declared.\n' == '# Deletion t...l declared.\n'`
- `FAILED tests/test_regen_eval_reports.py::test_a_repository_with_a_hidden_consumer_gives_the_golden_report`
  - `tests/test_regen_eval_reports.py:86: AssertionError: assert '# Deletion t...t (1 gaps).\n' == '# Deletion t...t (1 gaps).\n'`
- `FAILED tests/test_regen_eval_reports.py::test_an_undeclared_consumer_is_a_gap_and_the_verdict_names_their_number`
  - `tests/test_regen_eval_reports.py:160: AssertionError: assert '# Deletion t...yet (1 gaps).' == '# Deletion t...yet (1 gaps).'`
- `FAILED tests/test_regen_eval_reports.py::test_an_undeclared_test_file_is_listed_with_kind_test_and_declared_no`
  - `` tests/test_regen_eval_reports.py:168: AssertionError: assert '| `tests/test_uses_calc.py` | test | NO |  |\n' in '# Deletion test: samplepkg.core.calc\n\nFile `src/samplepkg/core/calc.py`, pace fast.\n\n## Blast radius\n\n| consume...: test ``
- `FAILED tests/test_regen_eval_reports.py::test_a_declared_external_consumer_is_listed_and_does_not_block`
  - `tests/test_regen_eval_reports.py:191: AssertionError: assert '# Deletion t...all declared.' == '# Deletion t...all declared.'`

## Final candidate: unit tests and dependents

- unit tests: 6 passed, 3 failed, 0 errors (`reports-e-seed1-try1/unit_tests.txt`; no criterion of accept/1)
- dependents: 4 passed, 0 failed (`reports-e-seed1-try1/dependents.txt`)

- `PASS import babregen`
- `PASS import babregen.commands.deletion_test`
- `PASS docstring example DeletionResult #1`
- `PASS docstring example deletion_test #1`
