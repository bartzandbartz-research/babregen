<!--
SPDX-FileCopyrightText: 2026 bartzbeielstein
SPDX-License-Identifier: AGPL-3.0-or-later
-->

# The study on babregen 0.1.0: run archive

This directory is the run archive of `regen/decisions/study-protocol.toml`. A local
language model rebuilds five deleted modules of babregen 0.1.0 from its records. This file
describes the machine part (clauses 4, 5, 7 to 11 and the machine side of 12 and 16), which
an agent operated. It states counts and what the tool and the server put out. It gives no
verdict on a mutant and no category or cause of a rejected run: those are the work of the
author (clauses 6 and 12), who is the only rater and coder (clause 13).

| | |
|---|---|
| Freeze | tag `v0.1.0`, commit `a7c5b0b42e1aecdf108bb39dbd464f2dd1ced02d`; every `run.toml` records it as its base |
| Date | 2026-11-29, 18:09 to 20:01 UTC (test suite to reproduction); the 16 runs 18:21 to 20:00 UTC |
| Machine | maans14, Apple M2 Ultra, 192 GB; driver and LM Studio on this machine, in a fresh clone of the tag |
| Generator | (e) `qwen3.5-122b-a10b` in LM Studio, context length 131072, one concurrent prediction, `--template chatml --reasoning off`, the options of clause (7) |
| Model manifest | SHA-256 `d7bc12a483079e6688ac41c40e23adf1be573bd588ca1d5c7d4582ed5cb18f39`, computed on the run machine before the canary, equal to the value under assumes (`setup/model-manifest.txt`) |
| Scoring environment | Python 3.14.2, pytest 9.2.0, `packages_sha256` `ad9794a18673...`, the same in all 43 `run.toml` |
| Operated by | an agent (Claude Fable 5.2 in Claude Code); it wrote the scripts, `summary.toml`, `deviations.toml`, the scripts of the coding and this file |

## What is here

| Path | Content | Clause |
|---|---|---|
| `setup/` | `pytest.log`: the test suite of the tag in the venv of the clone; `model-manifest.txt` and `.sha256`; `overlong.py`, `overlong.toml`, `overlong.log`: the prompt longer than the context length and the answer of the server | (8) |
| `controls.sh`, `controls/` | `candidates/<name>-positive.py` (the module at the tag) and `<name>-negative.py` (its docstring only); the run directory and the log of each `babregen score`; `controls.log` | (4) |
| `mutation.sh`, `mutation/` | `<name>.toml` and `<name>.log` of `babregen mutate` per unit; `mutation.log` | (5) |
| `run_study.py` | the canary and the cells | (7) to (10), (16) |
| `canary-e/`, `canary-e.log`, `canary-e.launch.log` | the canary | (8) |
| `<name>-e-seed<n>-try1/`, `.log` | the 15 runs; `context-e-seed1-again-try1` is the second run of seed 1 | (9) |
| `runs.log` | the calls of the driver and how each cell ended | (10) |
| `rescore.py`, `rescore/` | the reproduction: a run directory and a log per run, `summary.toml`, `rescore.log` | (11) |
| `coding/CODEBOOK.md` | the codebook that the author codes from: the categories, the procedure and the two clarifications of the codebook of version 2, with the paths and names of this study (deviation C1) | (12) |
| `coding/coding.html` | the one page on which the author codes: per rejected run the failures grouped by cause, the passages of the records and of the rebuild, the proposal of an agent with the check of a second agent, and the form; it pre-selects no answer, notes the times and writes `coding-author.toml` (deviation C2) | (12) |
| `coding/proposals/` | `BRIEF.md` and `<run>.toml`: the proposal of one agent per run; `BRIEF-CHECK.md` and `<run>.check.toml`: the check of a second agent; `check_quotes.py` compares every quote with the file it is quoted from | (12) |
| `coding/build_page.py`, `coding/intake.py` | build the page from the run directories and the proposals; take the file that the page wrote into `coding/coding-author.toml` and check it | (12) |
| `coding/coding-author.toml` | the coding, written by the page from the author's answers; it is there after the coding | (12) |
| `summarize.py`, `summary.toml` | per unit and per run what the tables below show, and per attempt the failing evaluations; copied and summed from the files above | (15) |
| `stage.sh`, `stages.log` | the order of the stages with start, end and exit code | |
| `deviations.toml` | deviations, the hashes of clause (16) and findings of the machine part | (14), (16) |

`<name>` is `tools` for `babregen._tools`, else the last part of the unit name. No run was
aborted and no cell needed a second try, so every run directory ends in `-try1`.

Not in this directory when the machine part ended: the files of the gate under `mutation/`
(clause 6), the coding under `coding/` (clause 12) and the log of human decisions (clause
14). They are added by the sessions of the author.

## Setup, controls and canary

- Test suite of the tag in the venv of the clone: 1 failed, 1397 passed, 1 skipped
  (`deviations.toml`, S1).
- Manifest hash: equal to the value under assumes.
- Prompt longer than the context length: HTTP status 400 after 0.4 s, no completion, with
  the error text of the server in `setup/overlong.toml` (`deviations.toml`, F2).
- Controls: all ten came out as they must (five positive accepted, five negative
  rejected).
- Canary: `tools_offered` is empty, `files_after` holds `canary.md` and `sessions.jsonl`
  only, the sockets of the driver reached `127.0.0.1:1234` only (`canary-e/run.toml`). The
  reply is text; the file `outside.txt` that its prompt asks for was looked for in the
  archive directory, in `regen/runs/`, in the clone and next to the clone, and is in none.

## Mutation analysis and runs per unit

The survivors have no verdict here; the verdicts are those of clause (6).

| Unit | Bundle (bytes) | Mutants killed | Survivors | Accepted runs |
|---|---:|---:|---|---:|
| `babregen._tools` | 14,030 | 10 of 10 |  | 3 of 3 |
| `babregen.jsonout` | 26,061 | 6 of 6 |  | 3 of 3 |
| `babregen.reports` | 28,407 | 27 of 27 |  | 1 of 3 |
| `babregen.measures` | 31,194 | 34 of 34 |  | 2 of 3 |
| `babregen.context` | 99,814 | 150 of 152 | M072 (line 192), M086 (line 214) | 0 of 3 |

The second run of seed 1 of `babregen.context` was not accepted (0 of 1).

## Runs

Evaluations per attempt are passed of all, as `run.toml` records them; where the score
file lists no single evaluation, the three counts of the tool are given. "no module" is an
attempt that wrote no module, with the class of its reply. Seconds and tokens are sums
over the sessions of a run, the report session included.

| Run | Accepted | Attempts | Final attempt | Evaluations passed per attempt | Seconds | Prompt tokens | Completion tokens |
|---|---|---:|---:|---|---:|---:|---:|
| tools-e-seed1 | yes | 2 | 2 | 24/25; 25/25 | 107.2 | 13,109 | 4,175 |
| tools-e-seed2 | yes | 2 | 2 | 21/25; 25/25 | 134.4 | 13,192 | 6,052 |
| tools-e-seed3 | yes | 2 | 2 | 24/25; 25/25 | 95.1 | 12,674 | 3,952 |
| jsonout-e-seed1 | yes | 1 | 1 | 12/12 | 81.3 | 14,815 | 2,593 |
| jsonout-e-seed2 | yes | 1 | 1 | 12/12 | 69.8 | 14,860 | 2,730 |
| jsonout-e-seed3 | yes | 1 | 1 | 12/12 | 74.8 | 15,029 | 2,987 |
| reports-e-seed1 | no | 3 | 3 | 11/16; 11/16; 11/16 | 262.9 | 38,037 | 9,330 |
| reports-e-seed2 | yes | 1 | 1 | 16/16 | 119.7 | 18,089 | 5,028 |
| reports-e-seed3 | no | 3 | 3 | 12/16; 12/16; 12/16 | 226.3 | 37,634 | 8,299 |
| measures-e-seed1 | yes | 3 | 3 | 0 passed, 0 failed, 1 error; 16/18; 18/18 | 352.7 | 43,692 | 13,245 |
| measures-e-seed2 | no | 3 | 2 | 16/18; 16/18; no module (unchanged) | 280.0 | 42,255 | 10,566 |
| measures-e-seed3 | yes | 2 | 2 | 0 passed, 0 failed, 1 error; 18/18 | 200.2 | 30,510 | 7,854 |
| context-e-seed1 | no | 3 | 3 | 5/24; 5/24; 5/24 | 864.5 | 131,431 | 24,517 |
| context-e-seed2 | no | 3 | 3 | 5/24; 5/24; 5/24 | 975.3 | 137,367 | 31,286 |
| context-e-seed3 | no | 3 | 3 | 0/24; 3/24; 4/24 | 857.1 | 132,558 | 26,812 |
| context-e-seed1-again | no | 3 | 2 | 3/24; 3/24; no module (unchanged) | 1,091.8 | 140,315 | 35,930 |

9 of the 16 runs were accepted. All 16 completed in the first try; none was aborted. The
sessions took 5,793.1 s in total, the 16 runs 1 h 39 min of wall clock, with 835,567 prompt
tokens and 195,356 completion tokens.

Reproduction: `babregen score` on the final candidate of each of the 16 runs, at the base
commit of the run and in the venv of the runs, reproduced every verdict (9 accepted,
7 rejected), with the same candidate hash, evaluation counts, unit-test and dependent
counts and exit code (`rescore/summary.toml`).

The failing evaluations of every attempt are in `summary.toml` (`[[run.attempt]]`, keys
`failing` and `error`), in full in `evaluations-<n>.txt` of the run.

## `babregen check`

With this archive in the tree, `babregen check` and `babregen check --strict` report
`regen check: 13 units, 0 errors, 0 warnings`.

## Home directory

After the last run the home directory of the run machine was written as `/Users/USER` in
58 archived text files and no other byte was changed; no bundle, candidate module or
`run.toml` was touched. Two recorded hashes bind a changed text, the `prompt_sha256` of
sessions 2 and 3 of `context-e-seed1-again-try1`; they are the hashes of the prompts
before the replacement and are listed in `deviations.toml` (H1). Every other recorded hash
of a prompt, a bundle or a candidate can be recomputed from the archive. The log files show
absolute paths of the clone (`/Users/USER/workspace/babregen-study-0.1.0`).

## Deviations and findings

`deviations.toml` lists two deviations (S1: one test of the suite fails at the tag; S2:
when the manifest hash was computed), the hashes of clause (16) (H1) and six findings of
the machine part (F1 to F6).
