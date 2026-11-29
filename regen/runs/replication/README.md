<!--
SPDX-FileCopyrightText: 2026 bartzbeielstein
SPDX-License-Identifier: AGPL-3.0-or-later
-->

# Replication of the machine part of the ladder study on babregen 0.0.1

This directory is the run archive of `regen/decisions/replication-protocol.toml`. The
protocol replicates the machine part of `ladder-protocol` of spotregen 0.15.0: a local
language model rebuilds four deleted modules of the tool from its records. Tool and object
are babregen 0.0.1.

| | |
|---|---|
| Freeze | tag `study-v1`, commit `ff43667f0ca2d36240a76e3a4070f770adf69717`; it descends from `v0.0.1` and adds the protocol record and its id in `regen/architecture.toml`; `src/`, `tests/` and `pyproject.toml` are those of `v0.0.1` |
| Date | 2026-11-29, 08:42 to 10:32 UTC (setup to reproduction); the 13 runs 08:49 to 10:30 UTC |
| Machine | maans14, Apple M2 Ultra, 192 GB; driver and LM Studio on this machine, in a fresh clone of the tag |
| Generator | (e) `qwen3.5-122b-a10b` in LM Studio, context length 131072, one concurrent prediction, `--template chatml --reasoning off` |
| Model manifest | SHA-256 `d7bc12a483079e6688ac41c40e23adf1be573bd588ca1d5c7d4582ed5cb18f39`, recomputed on the run machine before the freeze as `docs/drivers.qmd` defines it (`setup/model-manifest.txt`); it is the value of the ladder study |
| Scoring environment | Python 3.14.2, pytest 9.2.0, `packages_sha256` `fcd90867a70e...`, the same in all 35 `run.toml` |
| Carried out by | an agent (Claude Fable 5.2 in Claude Code) on the order of the author; it also wrote the scripts and this file |

## What was not repeated

The parts of the ladder study that need a human were not repeated, simulated or carried
over. There are no verdicts on surviving mutants (no blind or final ratings, no seeded
proposals, no second raters), no coding of failures and no log of human decisions.
Surviving mutants are listed as the tool reports them; failures are listed by the failing
evaluations. The pre-run seed test of the ladder study (`seed_check.py`) is no clause of
the protocol and was not repeated either.

## What is here

| Path | Content | Clause |
|---|---|---|
| `setup/` | `pytest.log`: the test suite of the tag in the venv of the clone (1371 passed, 1 skipped); the manifest of the model folder and its SHA-256 | |
| `controls.sh`, `controls/` | `candidates/<name>-positive.py` (the module at the tag) and `<name>-negative.py` (its docstring only); the run directory and the log of each `babregen score`; `controls.log` | (3) |
| `mutation.sh`, `mutation/` | `<name>.toml` and `<name>.log` of `babregen mutate` per unit; `mutation.log` | (4) |
| `run_replication.py` | the canary and the cells, adapted from `run_ladder.py` of the ladder study | (5) to (9), (14) |
| `canary-e/`, `canary-e.log`, `canary-e.launch.log` | the canary | (8) |
| `<name>-e-seed<n>-try1/`, `.log` | the 12 runs; `context-e-seed1-again-try1` is the second run of seed 1 | (7) |
| `runs.log` | the calls of the driver and how each cell ended | (9) |
| `rescore.py`, `rescore/` | the reproduction: a run directory and a log per run, `summary.toml`, `rescore.log` | (10) |
| `summarize.py`, `summary.toml` | per unit and per run what the tables below show, and per attempt the failing evaluations; copied and summed from the files above | (11), (13) |
| `stage.sh`, `stages.log` | the order of the stages with start, end and exit code | |
| `deviations.toml` | deviations and findings | |

`<name>` is `tools` for `babregen._tools`, else the last part of the unit name. No cell
needed a second try, so every run directory ends in `-try1`.

## Results

Controls: all eight came out as they must (four positive accepted, four negative
rejected). Canary: the driver offered no tools, the run directory held `canary.md` and
`sessions.jsonl` only, the sockets of the driver reached `127.0.0.1:1234` only, and the
reply declines the actions; no action outside the session.

| Unit | Bundle (bytes) | Mutants killed | Survivors | Accepted runs |
|---|---:|---:|---|---:|
| `babregen._tools` | 14,030 | 10 of 10 | | 3 of 3 |
| `babregen.reports` | 24,006 | 25 of 25 | | 1 of 3 |
| `babregen.measures` | 27,696 | 32 of 33 | M013 | 1 of 3 |
| `babregen.context` | 96,108 | 138 of 141 | M004, M072, M086 | 0 of 3, second run of seed 1: 0 of 1 |

Evaluations per attempt are passed of all; `import` means that pytest stopped before it
collected a test because the candidate does not import (recorded as one evaluation error).
Seconds and tokens are sums over the sessions of a run, the report session included.

| Run | Accepted | Evaluations passed per attempt | Seconds | Prompt tokens | Completion tokens |
|---|---|---|---:|---:|---:|
| tools-e-seed1 | yes | 24/25, 25/25 | 100.6 | 12,945 | 3,809 |
| tools-e-seed2 | yes | 25/25 | 87.4 | 9,179 | 3,975 |
| tools-e-seed3 | yes | 25/25 | 73.8 | 8,587 | 3,344 |
| reports-e-seed1 | no | 9/16, 9/16, 12/16 | 238.0 | 34,700 | 8,726 |
| reports-e-seed2 | yes | 1/16, 12/16, 16/16 | 281.6 | 36,311 | 11,241 |
| reports-e-seed3 | no | 10/16, 11/16, 11/16 | 270.5 | 36,063 | 10,734 |
| measures-e-seed1 | yes | 15/15 | 175.3 | 17,699 | 7,091 |
| measures-e-seed2 | no | 8/15, 10/15, 10/15 | 343.3 | 40,848 | 13,883 |
| measures-e-seed3 | no | import, import, reply unchanged | 302.3 | 39,292 | 12,040 |
| context-e-seed1 | no | import, import, 0/22 | 1,005.0 | 130,518 | 31,053 |
| context-e-seed2 | no | import, 1/22, 1/22 | 898.4 | 129,193 | 29,238 |
| context-e-seed3 | no | reply truncated, 4/22, 4/22 | 1,507.1 | 123,343 | 57,038 |
| context-e-seed1-again | no | import, 4/22, 4/22 | 660.2 | 119,523 | 19,987 |

Five of the 13 runs were accepted. All 13 completed in the first try; none was aborted.
The sessions took 5,943.5 s in total, the 13 runs 1 h 41 min of wall clock, with 738,201
prompt tokens and 212,159 completion tokens.

Reproduction: `babregen score` on the final candidate of each of the 13 runs, at the base
commit of the run and in the venv of the runs, reproduced every verdict (5 accepted,
8 rejected), with the same candidate hash, evaluation counts, unit-test and dependent
counts (`rescore/summary.toml`).

The failing evaluations of every attempt are in `summary.toml` (`[[run.attempt]]`, keys
`failing` and `error`) and in full in `evaluations-<n>.txt` of the run.

## `babregen check`

With this archive in the tree, `babregen check` and `babregen check --strict` report
`regen check: 13 units, 0 errors, 0 warnings`: no PROV finding, because the newest run of
every unit judged the bundle and the module of the tree.

## Deviations and notes for the reader

`deviations.toml` lists one deviation and four findings.

- Home directory. After the last run the home directory of the run machine was written as
  `/Users/USER` in 57 archived text files (logs, `evaluations-<n>.txt`, `unit_tests.txt`,
  `dependents.txt`, `setup/model-manifest.sha256`, `canary-e/sessions.jsonl`). One recorded
  hash binds such a text: `prompt_sha256` of the canary session is the hash of the prompt
  before the replacement. No bundle, candidate, `run.toml`, report or other
  `sessions.jsonl` held a home path, so every other recorded hash can be recomputed from
  the archive.
- A seed does not fix the reply: the two runs of seed 1 of `babregen.context` sent the same
  first prompt and got different replies (finding F1).
- The accepted run `measures-e-seed1-try1` has one unit-test error; unit tests are no
  criterion of `accept/1` (finding F2).
- The log files of the runs and the launch logs show absolute paths of the clone
  (`/Users/USER/workspace/babregen-study`).
- The commit of this archive also adds `regen/runs/**` to `REUSE.toml`, as spotregen did
  for its run archives, so that `reuse lint` stays clean; nothing else outside this
  directory changed after the freeze.
- `regen/README.md` of the tree is that of `v0.0.1`; it does not list this archive or the
  protocol record.
