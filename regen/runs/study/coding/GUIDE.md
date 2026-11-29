# Guide to the coding of the rejected runs

This guide lists the steps and the files. It states no category and no cause; those are the
judgement of the author (study-protocol, clauses 12 and 13). All links are relative to this
directory, `regen/runs/study/coding/`. In VS Code, open the preview of this file
(Cmd+Shift+V) and click the links.

## The three files of the coding

| file | what it is | you |
|:--|:--|:--|
| [CODEBOOK.md](CODEBOOK.md) | the five categories, the procedure, the fields of the form | read once |
| [coding-author.toml](coding-author.toml) | the form, one `[[run]]` block per rejected run | fill in |
| `sheets/<run>.md` | one sheet per run: what failed in each attempt, filled by a script | read per run |

## What a run directory holds

Each rejected run has a directory `regen/runs/study/<run>/`, one level above this one.

| file | content |
|:--|:--|
| `bundle.md` | all the generator saw: "the records" in the sense of the codebook |
| `<unit>-<n>.py` | the rebuild that attempt n wrote; the final attempt is the one to code |
| `evaluations-<n>.txt` | the output of the durable evaluations for attempt n |
| `dependents.txt`, `unit_tests.txt` | the other tests, run on the final rebuild |
| `report.md` | the gap report that the generator wrote at the end |
| `run.toml` | the record of the run with the verdict |
| `sessions.jsonl` | the prompts and replies; needed only for a run that wrote no module |

## Steps for one run

1. Note the start time: run `date -u +%FT%TZ` in a terminal and put it into `started_at` of the run's block in the form.
2. Read the sheet of the run. It names the failing evaluations of every attempt and the final attempt.
3. Open the score file of the final attempt and find the distinct causes of the failures. One cause may fail many evaluations. To understand what an evaluation demands, read the evaluation file, and if needed the original module.
4. For each cause, look in `bundle.md` for the place that bears on it, and in the final rebuild for the place that goes wrong. Note both with their line numbers.
5. Give each cause one of the five categories of the codebook. The category of the run is that of its dominant cause (codebook, step 3 and clarification 2).
6. Read `report.md` and decide whether it names the dominant cause: yes, partly or no.
7. Fill in the block: `category`, `confidence`, `dominant_cause`, `bundle_evidence`, `candidate_evidence`, `evaluations_affected`, `reason`, `other_causes`, `gap_report_names_cause`, `note`.
8. Note the end time in `ended_at` and save the form.

A block is finished when no value except `note` and `other_causes` is empty.
Check the form at any time with:

    python3 -c "import tomllib; tomllib.load(open('coding-author.toml','rb')); print('ok')"

## The seven runs, in a suggested order

### 1. measures-e-seed2-try1

Unit `babregen.measures`, final attempt 2.

- sheet: [sheets/measures-e-seed2-try1.md](sheets/measures-e-seed2-try1.md)
- records: [bundle.md](../measures-e-seed2-try1/bundle.md)
- final rebuild: [measures-2.py](../measures-e-seed2-try1/measures-2.py)
- score file of the final attempt: [evaluations-2.txt](../measures-e-seed2-try1/evaluations-2.txt)
- other tests on the final rebuild: [dependents.txt](../measures-e-seed2-try1/dependents.txt), [unit_tests.txt](../measures-e-seed2-try1/unit_tests.txt)
- gap report: [report.md](../measures-e-seed2-try1/report.md)
- run record: [run.toml](../measures-e-seed2-try1/run.toml)
- earlier attempts: [evaluations-1.txt](../measures-e-seed2-try1/evaluations-1.txt), [measures-1.py](../measures-e-seed2-try1/measures-1.py)
- sessions: [sessions.jsonl](../measures-e-seed2-try1/sessions.jsonl)
- evaluation file: [test_regen_eval_measures.py](../../../../tests/test_regen_eval_measures.py)
- original module, only to understand an evaluation: [measures.py](../../../../src/babregen/measures.py)

### 2. reports-e-seed1-try1

Unit `babregen.reports`, final attempt 3.

- sheet: [sheets/reports-e-seed1-try1.md](sheets/reports-e-seed1-try1.md)
- records: [bundle.md](../reports-e-seed1-try1/bundle.md)
- final rebuild: [reports-3.py](../reports-e-seed1-try1/reports-3.py)
- score file of the final attempt: [evaluations-3.txt](../reports-e-seed1-try1/evaluations-3.txt)
- other tests on the final rebuild: [dependents.txt](../reports-e-seed1-try1/dependents.txt), [unit_tests.txt](../reports-e-seed1-try1/unit_tests.txt)
- gap report: [report.md](../reports-e-seed1-try1/report.md)
- run record: [run.toml](../reports-e-seed1-try1/run.toml)
- earlier attempts: [evaluations-1.txt](../reports-e-seed1-try1/evaluations-1.txt), [evaluations-2.txt](../reports-e-seed1-try1/evaluations-2.txt), [reports-1.py](../reports-e-seed1-try1/reports-1.py), [reports-2.py](../reports-e-seed1-try1/reports-2.py)
- sessions: [sessions.jsonl](../reports-e-seed1-try1/sessions.jsonl)
- evaluation file: [test_regen_eval_reports.py](../../../../tests/test_regen_eval_reports.py)
- original module, only to understand an evaluation: [reports.py](../../../../src/babregen/reports.py)

### 3. reports-e-seed3-try1

Unit `babregen.reports`, final attempt 3.

- sheet: [sheets/reports-e-seed3-try1.md](sheets/reports-e-seed3-try1.md)
- records: [bundle.md](../reports-e-seed3-try1/bundle.md)
- final rebuild: [reports-3.py](../reports-e-seed3-try1/reports-3.py)
- score file of the final attempt: [evaluations-3.txt](../reports-e-seed3-try1/evaluations-3.txt)
- other tests on the final rebuild: [dependents.txt](../reports-e-seed3-try1/dependents.txt), [unit_tests.txt](../reports-e-seed3-try1/unit_tests.txt)
- gap report: [report.md](../reports-e-seed3-try1/report.md)
- run record: [run.toml](../reports-e-seed3-try1/run.toml)
- earlier attempts: [evaluations-1.txt](../reports-e-seed3-try1/evaluations-1.txt), [evaluations-2.txt](../reports-e-seed3-try1/evaluations-2.txt), [reports-1.py](../reports-e-seed3-try1/reports-1.py), [reports-2.py](../reports-e-seed3-try1/reports-2.py)
- sessions: [sessions.jsonl](../reports-e-seed3-try1/sessions.jsonl)
- evaluation file: [test_regen_eval_reports.py](../../../../tests/test_regen_eval_reports.py)
- original module, only to understand an evaluation: [reports.py](../../../../src/babregen/reports.py)

### 4. context-e-seed1-try1

Unit `babregen.context`, final attempt 3.

- sheet: [sheets/context-e-seed1-try1.md](sheets/context-e-seed1-try1.md)
- records: [bundle.md](../context-e-seed1-try1/bundle.md)
- final rebuild: [context-3.py](../context-e-seed1-try1/context-3.py)
- score file of the final attempt: [evaluations-3.txt](../context-e-seed1-try1/evaluations-3.txt)
- other tests on the final rebuild: [dependents.txt](../context-e-seed1-try1/dependents.txt), [unit_tests.txt](../context-e-seed1-try1/unit_tests.txt)
- gap report: [report.md](../context-e-seed1-try1/report.md)
- run record: [run.toml](../context-e-seed1-try1/run.toml)
- earlier attempts: [context-1.py](../context-e-seed1-try1/context-1.py), [context-2.py](../context-e-seed1-try1/context-2.py), [evaluations-1.txt](../context-e-seed1-try1/evaluations-1.txt), [evaluations-2.txt](../context-e-seed1-try1/evaluations-2.txt)
- sessions: [sessions.jsonl](../context-e-seed1-try1/sessions.jsonl)
- evaluation file: [test_regen_eval_context.py](../../../../tests/test_regen_eval_context.py)
- original module, only to understand an evaluation: [context.py](../../../../src/babregen/context.py)

### 5. context-e-seed2-try1

Unit `babregen.context`, final attempt 3.

- sheet: [sheets/context-e-seed2-try1.md](sheets/context-e-seed2-try1.md)
- records: [bundle.md](../context-e-seed2-try1/bundle.md)
- final rebuild: [context-3.py](../context-e-seed2-try1/context-3.py)
- score file of the final attempt: [evaluations-3.txt](../context-e-seed2-try1/evaluations-3.txt)
- other tests on the final rebuild: [dependents.txt](../context-e-seed2-try1/dependents.txt), [unit_tests.txt](../context-e-seed2-try1/unit_tests.txt)
- gap report: [report.md](../context-e-seed2-try1/report.md)
- run record: [run.toml](../context-e-seed2-try1/run.toml)
- earlier attempts: [context-1.py](../context-e-seed2-try1/context-1.py), [context-2.py](../context-e-seed2-try1/context-2.py), [evaluations-1.txt](../context-e-seed2-try1/evaluations-1.txt), [evaluations-2.txt](../context-e-seed2-try1/evaluations-2.txt)
- sessions: [sessions.jsonl](../context-e-seed2-try1/sessions.jsonl)
- evaluation file: [test_regen_eval_context.py](../../../../tests/test_regen_eval_context.py)
- original module, only to understand an evaluation: [context.py](../../../../src/babregen/context.py)

### 6. context-e-seed3-try1

Unit `babregen.context`, final attempt 3.

- sheet: [sheets/context-e-seed3-try1.md](sheets/context-e-seed3-try1.md)
- records: [bundle.md](../context-e-seed3-try1/bundle.md)
- final rebuild: [context-3.py](../context-e-seed3-try1/context-3.py)
- score file of the final attempt: [evaluations-3.txt](../context-e-seed3-try1/evaluations-3.txt)
- other tests on the final rebuild: [dependents.txt](../context-e-seed3-try1/dependents.txt), [unit_tests.txt](../context-e-seed3-try1/unit_tests.txt)
- gap report: [report.md](../context-e-seed3-try1/report.md)
- run record: [run.toml](../context-e-seed3-try1/run.toml)
- earlier attempts: [context-1.py](../context-e-seed3-try1/context-1.py), [context-2.py](../context-e-seed3-try1/context-2.py), [evaluations-1.txt](../context-e-seed3-try1/evaluations-1.txt), [evaluations-2.txt](../context-e-seed3-try1/evaluations-2.txt)
- sessions: [sessions.jsonl](../context-e-seed3-try1/sessions.jsonl)
- evaluation file: [test_regen_eval_context.py](../../../../tests/test_regen_eval_context.py)
- original module, only to understand an evaluation: [context.py](../../../../src/babregen/context.py)

### 7. context-e-seed1-again-try1

Unit `babregen.context`, final attempt 2.

- sheet: [sheets/context-e-seed1-again-try1.md](sheets/context-e-seed1-again-try1.md)
- records: [bundle.md](../context-e-seed1-again-try1/bundle.md)
- final rebuild: [context-2.py](../context-e-seed1-again-try1/context-2.py)
- score file of the final attempt: [evaluations-2.txt](../context-e-seed1-again-try1/evaluations-2.txt)
- other tests on the final rebuild: [dependents.txt](../context-e-seed1-again-try1/dependents.txt), [unit_tests.txt](../context-e-seed1-again-try1/unit_tests.txt)
- gap report: [report.md](../context-e-seed1-again-try1/report.md)
- run record: [run.toml](../context-e-seed1-again-try1/run.toml)
- earlier attempts: [context-1.py](../context-e-seed1-again-try1/context-1.py), [evaluations-1.txt](../context-e-seed1-again-try1/evaluations-1.txt)
- sessions: [sessions.jsonl](../context-e-seed1-again-try1/sessions.jsonl)
- evaluation file: [test_regen_eval_context.py](../../../../tests/test_regen_eval_context.py)
- original module, only to understand an evaluation: [context.py](../../../../src/babregen/context.py)
