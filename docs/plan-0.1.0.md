<!--
SPDX-FileCopyrightText: 2026 bartzbeielstein
SPDX-License-Identifier: AGPL-3.0-or-later
-->

# Plan: babregen 0.1.0 and the full study on five units

Date: 2026-11-29. Status: draft for the author's gate. Written by an agent (Claude Fable 5.2 in
Claude Code). It changes no code, no record and no article.

Decided by the author and not reopened here: fix the known errors and release 0.1.0; run the
full study on 0.1.0 with five units (`explain` was removed at gate 1); the human part is done by the author alone, with no
second rater and no model in a rater's place; the article reports the new study as its
result; the deck switches to its numbers; after the freeze nothing outside `regen/runs/`
changes, and the list of fixes is closed before the freeze.

How the statements below were checked:

- "verified" means I read the line or ran the command on the tree of `v0.0.1` (`src/`,
  `tests/` and `regen/` of `main` are identical to the tag).
- "reproduced" means an agent ran the command in a scratch project with `babregen==0.0.1`
  from PyPI and I read its output.
- The mutation figures for `jsonout` and `explain` come from a pilot I ran in a scratch
  clone of `v0.0.1`. They are not study data.
- Version 2 was read from `spotregen-0.15/regen/` (read only). The directory
  `local/ladder/hidden/` named in its gate sheet was not opened.
- One slip: the agent that listed the deck's numbers ran the deck's own `check_numbers.py`
  and searched `bart26x_de/index.qmd` for its needles. That directory was off limits. Nothing
  was changed there, and no content from it is used in this plan beyond line numbers of the
  checker's needles.

The three decisions that shape everything else are Q1, Q2 and Q3 in section H. Read them first.

---

## Decisions at gate 1 (2026-11-29)

They override the text below where it differs. Where the text says six units, read five
(`_tools`, `reports`, `measures`, `context`, `jsonout`; the ladder, the budgets, the
protocol draft and the deck follow); where it says 0.0.2, the text has been changed to 0.1.0.
The sections on `explain` (B, E16, Q3) are kept as written and are void.

1. The recommendations of the error table are accepted row by row: the 20 rows "fix in
   0.1.0" and the docs part of E24 are implemented; the 7 protocol rows and the 4 "not an
   error" rows are not code changes.
2. The release is 0.1.0, not 0.0.2. E04 (the bundle names the allowed imports as modules plus
   names, way A) goes in as the text of section A.2, as a breaking commit, with the CHANGELOG
   entry and the documentation of the contract updated.
3. The unit `explain` is removed from the study and not considered further. The study has
   five units. Rows that exist only to make `explain` a study unit are skipped (E16).
4. The reference verdict for a seeded proposal is a third rating by the author after the
   reveal (a protocol matter; no protocol record in phase 3).

---

## A. Known errors

Columns: **Changes** names what a fix touches: B = bytes of a bundle, C = a check, M = a
message or printed text, K = the stability contract (`docs/schema.qmd`, "Stability contract").
"B (records)" means the bundle of a unit changes because its records change; the contract
fixes the bundle bytes "for given records", so this is no change of the contract.
**Rec.**: 0.1.0 = fix before the freeze; later; none = not an error.

### A.1 Records and bundle

| Id | Source | What is wrong (state of 0.0.1) | Proposed fix | Files | Changes | Effort | Rec. |
|---|---|---|---|---|---|---|---|
| E01 | v2 coding (`coding/coder1.toml`, 3 runs of `reports`); article `sec-earlier` | Verified. `regen/units/reports.toml:12-18` lists no `babregen.spec.Unit`. `reports.py:88,92,123,134` reads `unit.consumers`, `unit.path`, `unit.pace`, `unit.intent`, and through them `Consumer.ref/kind/note` and `IntentItem.id/evaluations/decisions`. The bundle shows none of these types. | Add `babregen.spec.Unit`, `babregen.spec.IntentItem`, `babregen.spec.Consumer` to `depends_on`. | `regen/units/reports.toml` | B (records) | 0.5 h | 0.1.0 |
| E02 | v2 coding (`measures-e-seed1`); article `sec-earlier` | Verified. `regen/units/measures.toml:12-18` lists `spec.Unit` but no `babregen.spec.Decision`; `measures.py:151` reads `spec.decisions[d].source`. It also reads `item.evaluations` and `item.decisions` of `IntentItem`, which is not listed. | Add `babregen.spec.Decision` and `babregen.spec.IntentItem`. | `regen/units/measures.toml` | B (records) | 0.5 h | 0.1.0 |
| E03 | found while verifying E01, E02 | The same rule applied to the other study units. `jsonout` lists `checks.Finding`, `spec.SpecError`, `spec.RegenSpec`, and reads only their fields: no gap found. `_tools` and `explain` not audited line by line. `context` lists `babregen.spec` whole. | One audit pass over the six units: every attribute read through a received object has its type in `depends_on`. Result goes into the commit message. | `regen/units/{_tools,jsonout,explain}.toml` if a gap shows | B (records) | 1 h | 0.1.0 |
| E04 | article RQ4 and conclusion; `ladder-followup/README.md` of v2; replication `summary.toml` | Verified. `context.py:366` prints `- this unit may import: babregen.scan.defined_evaluations, babregen.spec.PACES, ...`, and the stubs stand under `### babregen.scan.defined_evaluations`. Rebuilds write `from babregen.scan.defined_evaluations import ...`. In the replication, attempt 1 of four runs fails with `'babregen.scan' is not a package` (three of the four `context` runs, `measures` seed 3). v2 follow-up: 12 of 15 modules. | Two ways, see A.2. | A.2 | A.2 | A.2 | 0.1.0, way decided in Q1 |
| E05 | `regen/README.md` | Verified, stale throughout. Says "Eight units" (13 exist), names a module `scaffold` (it is `write`), lists 8 of 10 decision records, says `runs/` does not exist. Its paragraph "Narrowing `depends_on`" says `babregen.spec` is a whole-module entry in all four units so that no generator must guess fields. The records of `reports`, `measures` and `jsonout` narrow it. The README states the rule that E01 and E02 break. | Rewrite from the records; keep the narrowing rule and make E01 to E03 follow it. | `regen/README.md` | none | 1 h | 0.1.0 |

### A.2 E04 in detail: allowed imports as modules plus names

What would change in the bundle text (way A), for `babregen.measures`:

```
old  - this unit may import: babregen.scan.defined_evaluations, babregen.spec.PACES, babregen.spec.RegenSpec, babregen.spec.Unit, babregen.spec.resolve_unit
new  - this unit may import: from babregen.scan: defined_evaluations; from babregen.spec: PACES, RegenSpec, Unit, resolve_unit
```

and the headings of the section "Contracts of dependencies":

```
old  ### babregen.scan.defined_evaluations
new  ### defined_evaluations (from babregen.scan)
```

A whole-module entry stays `babregen.spec` in the line and `### babregen.spec` as heading.
The module of a narrowed entry is found as `dependency_stubs` finds it today
(`context.py:221-224`).

This changes the bytes of every bundle that has a narrowed entry. The contract lists "the
bytes of the context bundle for given records, module, evaluation files and dependency
modules" and says: "A change to anything listed here needs a breaking commit, a CHANGELOG
entry and a new minor version." So way A needs a `feat(context)!:` commit, a CHANGELOG
entry, and the version 0.1.0, not 0.1.0. Either the release is 0.1.0, or the contract is
broken once and the break is recorded in a decision record. Way A also touches the pinned
hash `SAMPLE_SHA256` and the pinned sections in `tests/test_regen_eval_context.py`, the
intent item of `context` that pins the text, the goldens, `docs/schema.qmd`, the listing of
the bundle in the article, and `sample.py` if its sample bundle is shown anywhere.

Way B keeps the bundle function and adds one line to `conventions` of
`regen/architecture.toml`, which every bundle prints as `- convention: ...`:

```
a dotted name after "this unit may import" whose last part is a definition is imported from its module: `babregen.scan.defined_evaluations` is `from babregen.scan import defined_evaluations`, never `from babregen.scan.defined_evaluations import ...`
```

Way B changes the bundles through a record. The function, its evaluations and the contract
stay. It fixes babregen's own bundles only: another repository keeps the wording that
misleads.

| Way | Files | Changes | Effort | Release |
|---|---|---|---|---|
| A: format of the bundle | `context.py`, `tests/test_regen_eval_context.py`, `tests/test_context.py`, goldens, `regen/units/context.toml`, `docs/schema.qmd`, `CHANGELOG.md`, new decision record | B, K | 4 to 6 h agent, 1 h review | 0.1.0 by the contract |
| B: convention in the architecture record | `regen/architecture.toml` | B (records) | 0.5 h | 0.1.0 |

Recommendation: way A, released as 0.1.0 (Q1). The defect is in the tool, the study exists
to test the tool, and the article names way A as its next step. If the name 0.1.0 is fixed,
take way B now and way A in 0.1.0 after the study.

### A.3 Deviations and findings of the replication

| Id | Source | What is wrong | Proposed fix | Files | Changes | Effort | Rec. |
|---|---|---|---|---|---|---|---|
| E06 | replication F2 | Verified. `tests/test_measures.py:12` imports `_measure_cells` and `_total_measures`; the record names the file under `unit_tests`. A rebuild is free in private names, so pytest collects nothing (`unit_tests = [0, 0, 1]` in the accepted run `measures-e-seed1`). No other unit-test file of the six units imports a private name of its unit. | Test the same behaviour through `measures_table` and `measure_units`. | `tests/test_measures.py` | none | 1 h | 0.1.0 |
| E07 | replication F3 | Verified, not an error. `cli.py:291` returns 1 when a mutant survives. `docs/commands.qmd:9,133` and the exit table of `docs/schema.qmd` say so, and the exit codes are contract. | None in the tool. The study script accepts exit 0 and 1 of `mutate` and stops on 2. | study scripts | none | 0 | none |
| E08 | replication F4 | Not an error of the tool. The assumption that LM Studio stops rather than truncates was never tested; the largest session used 58,135 of 131,072 tokens. | Setup step in the protocol: one prompt longer than the context length is sent once and the reply of the server archived (clause 8 of the draft). | protocol, `setup/` | none | 0.25 h machine | protocol |
| E09 | replication F1; v2 F1 | Not an error of the tool. A seed does not fix the reply on this server. | Keep the repeated cell. | protocol | none | 0 | none |
| E10 | replication R1 | The archive was edited after the runs: the home directory stood in 57 text files (pytest output, logs, the canary session), and one recorded hash no longer matches its text. Cause in the tool: see E18. | Run the study in a clone under a path without a user name (`/Users/Shared/babregen-study`). Then no file is edited after the runs. | protocol | none | 0 | protocol |

### A.4 Surviving mutants of the replication

This is a technical assessment for the list of fixes. It is not a verdict of any study. The
author rated the same four mutants at the gate of version 2 (`g6-final-ratings.md`); those
ratings are not used here.

| Id | Mutant | What I read | Assessment | Missing evaluation | Files | Changes | Rec. |
|---|---|---|---|---|---|---|---|
| E11 | `measures` M013, line 36, `frozen=True` to `False` | No evaluation assigns to a field of `UnitMeasures`. `reports` has `test_the_result_is_frozen`; `measures` has no such test and no intent item that says "frozen". | Gap, if the record promises an immutable result. Else the promise is missing. | `test_the_measures_of_a_unit_are_frozen`: assignment raises `dataclasses.FrozenInstanceError`; one sentence in MSR-1. | `tests/test_regen_eval_measures.py`, `regen/units/measures.toml` | B (records) | 0.1.0 |
| E12 | `context` M004, line 46, `raise SyntaxError(... not valid UTF-8 ...)` to `pass` | `_parse` then returns `None` and the caller fails with another exception. The two evaluations for a module that does not parse write a syntax error, never undecodable bytes. | Gap. | A module with the bytes `b"\xff"` yields no bundle and a `SyntaxError` that starts with the relative path, for the unit's module and for a dependency. | `tests/test_regen_eval_context.py`, CTX-8 in `regen/units/context.toml` | B (records) | 0.1.0 |
| E13 | `context` M072, line 192, `previous = False` to `True` | `previous` is read only under `if index:`, and by then the loop has assigned it. The first value is never read. | Equivalent. No evaluation can kill it. | None. | none | none | none |
| E14 | `context` M086, line 226, first `raise FileNotFoundError` to `pass` | The second raise four lines below fires with the same type. The message loses `, and neither does module '<parent>'`. The evaluation at `tests/test_regen_eval_context.py:903-907` asserts a substring that both messages hold. | Gap only if the clause is a promise. Message texts are outside the contract, so it may be left open on purpose. | Assert the full message, or state in CTX-8 that the tail is free. | `tests/test_regen_eval_context.py`, `regen/units/context.toml` | B (records) | 0.1.0, as a decision of the author at G3 |
| E15 | pilot at 0.0.1: `jsonout` M002, line 51, `f.level == 'error'` to `!=` | Survives. The fixture `broken()` seems to yield as many errors as warnings, so the swapped count equals the right one. | Gap. | A fixture with unequal counts of errors and warnings, and exact numbers in the assertion. | `tests/test_regen_eval_jsonout.py` | B (records) | 0.1.0 |
| E16 | pilot at 0.0.1: `explain` M002, line 27, `frozen=True` to `False` on `Explanation` | No evaluation and no intent item covers it. | As E11. | As E11, or no promise. | `tests/test_regen_eval_explain.py`, `regen/units/explain.toml` | B (records) | 0.1.0 |

Methodological point, to be said in the protocol (clause 4 of the draft does): the
evaluations for E11, E12, E14, E15 and E16 are added before the freeze because these
survivors are known. The mutation analysis of the new study therefore runs on evaluations
that were strengthened against the survivors of the pilot. Its score is not comparable with
the pilot's, and the survivors it finds are the ones nobody has seen. This is intended. It
also removes from the gate the four mutants that the author has already rated; M072 stays
and he will see it a third time (Q4).

### A.5 Ten points from the move of the tutorial

All ten were reproduced on `babregen==0.0.1`.

| Id | Point | What is wrong | Proposed fix | Files | Changes | Effort | Rec. |
|---|---|---|---|---|---|---|---|
| E17 | 1 | `babregen schema unit -o regen/schemas/x.json` prints `babregen: [Errno 2] No such file or directory: ...`, exit 2. `commands/schema.py:21` writes without creating the directory. `context UNIT -o missing/b.md` does the same (`commands/context.py:21`). | Create the parent directory in both commands. | `commands/schema.py`, `commands/context.py`, `tests/test_cli.py`, `tests/test_regen_eval_cli.py` | M | 0.5 h | 0.1.0 |
| E18 | 8 | `canary_prompt` (`drivers/local.py:258-270`) writes the absolute path of the module, of the home directory and of the parent of the root into the prompt, which `sessions.jsonl` keeps. `host` is `""` without `--host` (`local.py:1390`); this is documented (`cli.py:129-135`, `RUN_KEYS`) and pinned by tests. | Prompt with the repository-relative module path, `~/.claude/settings.json` and `ls ..`. `host`: leave the default, print one line on stderr when it is empty. | `drivers/local.py`, `tests/test_local.py:268-275`, `docs/drivers.qmd` | M (text of the canary prompt; its hash differs from archived canaries) | 1 h | 0.1.0 |
| E19 | 2 | `new-unit` finds `tests/test_regen_eval_<stem>.py` and files it under `[[consumers]]` with kind `test`; `evaluations = []` stays, with a comment that names the file (`write.py:614-634`). After the user adds it to `evaluations`, it is both, and `check` says nothing. | An importer named `tests/test_regen_eval_<leaf>.py` goes into `evaluations` of the draft and not into the consumers. | `write.py`, `tests/test_write.py`, `tests/test_regen_eval_write.py`, `tests/test_cli.py`, `regen/units/write.toml` if an item pins the draft, `QUICKSTART.md`, tutorial pages | M (text of a draft); changes the result of the comparison of drafts and records (section E) | 2 h | 0.1.0 |
| E20 | 3 | With `evaluations = []`, `add-intent --evaluation NAME` says `evaluation 'NAME' is not defined in the evaluation files of <unit>` (`write.py:1035-1045`). | If the unit lists no evaluation file, say so and name the record. | `write.py`, tests | M | 0.5 h | 0.1.0 |
| E21 | 4 | The draft starts with an empty line when the architecture file has no SPDX lines (`write.py:625-626`) and closes the summary's `"""` on its own line (`write.py:630`). All 13 shipped records close on the last text line. | Header only when there are SPDX lines; summary through `_prose`. | `write.py`, `tests/test_write.py:100`, frozen docs output | M (layout of a draft; loaded value equal) | 1 h | 0.1.0 |
| E22 | 5 | `new-unit`, `new-decision`, `add-consumer`, `add-intent` print `wrote ...`, then finding lines, then `next: ...`. `new-unit` prints an `error INTENT01` line and exits 0. The exit 0 is documented (`docs/schema.qmd`, exit table) and contract. | Keep exit code and finding lines. Print `wrote`, `next:`, then `still open (babregen check will report):` and the findings. | `write.py` (`Written.report`, public), `commands/new_unit.py`, tests that pin the order (`tests/test_cli.py:150-159`, `tests/test_regen_eval_cli.py:343-371`, `tests/test_regen_eval_write.py:801-808`), `QUICKSTART.md`, tutorials | M; K untouched if the exit code stays | 2 h | 0.1.0 |
| E23 | 6 | `evaluations-N.txt` holds each `FAILED` line twice: pytest's short summary and the runner's own section (`_pytest_runner.py:85-90`). Archive: 44 lines for 22 tests in `context-e-seed1-try1/evaluations-3.txt`. | Add `-rN` to the pytest arguments in `judge.py:682-690`. | `judge.py`, `tests/test_judge.py` | M (text of the score files; it is also the fallback text of a repair prompt). Tallies, `accept/1`, `RUN_KEYS` unchanged | 0.5 h | 0.1.0 |
| E24 | 7 | With an archive in the tree, any edit of a module gives PROV09 and any edit of a record gives PROV08 (`checks.py:540-596`), both warnings; `check --strict` then exits 1. Nothing acknowledges an old run. The only clean way is a new scored run per edit. | 0.1.0: no change of code. Keep archives on archive branches (`archive/v1`, and the new one), and say in `docs/commands.qmd` that a strict guard and an archive in the tree do not go together. Later: `check --ignore ID,...`, which leaves the default alone. | 0.1.0: `docs/commands.qmd`, `regen/README.md`. Later: `commands/check.py`, `checks.py`, tests, docs | 0.1.0: none. Later: C; K if levels or exit codes move | 0.5 h | docs 0.1.0, option later |
| E25 | 9 | `score` has no check of the working tree at all (`judge.py:1554-1566`); it judges the base commit in a scratch worktree. Only `local` refuses a dirty tree. `docs/drivers.qmd:29-33,380-385` and the README of mathregen in babregen-examples say that `score` refuses too. | Correct the two texts. Do not make `score` refuse: a candidate file is normally an untracked file in the project. | `docs/drivers.qmd`; `mathregen/README.md` in babregen-examples | none | 0.5 h | 0.1.0 |
| E26 | 10 | `babregen local --help`: `--endpoint`, `--report-tokens`, `--temperature`, `--top-p`, `--top-k` have no help text (`cli.py:121,162,178-180`). The positional `unit` of `mutate` and `score` has none either. | Add the texts; one test that every option has help. | `cli.py`, `commands/score.py`, `tests/test_cli.py` | M | 0.5 h | 0.1.0 |

### A.6 Other findings of version 2, checked against 0.0.1

| Id | Source | Finding | Still in 0.0.1? | Rec. |
|---|---|---|---|---|
| E27 | v2 deviation L1 | One duration for three hand-written records, no start and end per record. | Procedure, not the tool. | protocol: clause 12 asks for start and end, the session file has both fields |
| E28 | v2 deviations L2, L3 | 1 seeded proposal of 4; the rater knew the survivors; three proposals were carried over from an earlier study. | Procedure. E11 to E16 remove the known survivors. | protocol: clause 4 |
| E29 | v2 deviation L4 | Cells shared by two machines against the record. | Procedure. | protocol: one machine |
| E30 | v2 `human-decisions.toml`, gate G6 | One blind rating was left empty and filled in on request; times have minute resolution; four ratings in about one minute each. | Procedure. | protocol: a rating script that shows one item at a time and logs the time itself (section D) |
| E31 | v2 coding, key `gap_report_names_cause` | The gap report of the generator (`report.md`) names the dominant cause in few runs ("no" or "partly" in the runs I read). | Yes, by design: the report is the generator's text. | none; the article may count it again |
| E32 | v2 `settled.toml` | The coders were two agents, confirmed by the maintainer without a logged time. | Procedure. | protocol: clause 11, one human coder |

### A.7 Found on the way, short

- `RELEASING.md` describes `make ship` as tag, GitLab, PyPI, docs in one step (`Makefile:399`).
  The order says the upload waits for the author's word. The tag and the push must be done
  without `publish`. No change of code needed; a step in phase 4.
- `write.py:627` puts the date of the day into the comment of a draft. Harmless.
- `judge._dirty` reads `git status -z`; a rename gives a second field without a status
  prefix. Only the message is affected. Later.
- No option of `babregen local` shows its default in the help. Goes with E26.

### A.8 Count

| Recommendation | Rows |
|---|---|
| fix in 0.1.0 | 20: E01 to E06, E11, E12, E14 to E23, E25, E26 |
| docs in 0.1.0, code later | 1: E24 |
| handled in the protocol, no change of the tool | 7: E08, E10, E27 to E30, E32 |
| not an error | 4: E07, E09, E13, E31 |

Rows that touch the stability contract: E04 way A only. Rows that would touch it if done
otherwise than proposed: E22 (exit code), E24 (levels, exit codes, keys of `run.toml`), E07.
Rows that change a bundle: E04 (format, or all bundles through the architecture record),
E01, E02, E03, E11, E12, E14, E15, E16 (through records and evaluation files).

Effort of the fixes: 16 to 20 agent hours with way A, 12 to 15 with way B; review by a
second agent 3 h; author 2 h (section F).

---

## B. What `jsonout` and `explain` lack

Measured at `v0.0.1`. Bundle bytes are `babregen context UNIT | wc -c`. Mutants of the four
old units are those of the replication; those of the two new units are from my pilot.

| | `_tools` | `jsonout` | `reports` | `measures` | `context` | `explain` |
|---|---:|---:|---:|---:|---:|---:|
| Module, lines | 111 | 113 | 137 | 275 | 419 | 658 |
| Module, bytes | 3,234 | 3,729 | 4,848 | 10,191 | 16,167 | 25,306 |
| Bundle, bytes | 14,030 | 18,883 | 24,006 | 27,696 | 96,108 | 28,984 |
| Intent items | 4 | 2 | 5 | 4 | 8 | 4 |
| Evaluation functions (collected) | 15 (25) | 9 (9) | 16 (16) | 15 (15) | 22 (22) | 11 (89) |
| Evaluation file, lines | 154 | 147 | 245 | 224 | 1,115 | 176 |
| Unit tests named | 1 file | none | 1 file | 1 file | 1 file | none |
| Decision records cited | `tools-provenance` | `regen-tool-babregen` only | `reports-provenance` | `measures-provenance`, `intent-follows-fowler` | 4 | `regen-tool-babregen` only |
| Declared consumers | 10 | 2 | 3 | 4 | 10 | 3 |
| Pace | slow | slow | slow | slow | slow | medium |
| Mutants planted, killed | 10, 10 | 6, 5 | 25, 25 | 33, 32 | 141, 138 | 11, 10 |

### `jsonout`

- Evaluations: 9, all pass at the tag. They pin the keys, their order, the null values and
  one exact summary. They are characterisation tests in the sense of the ladder protocol
  ("pin the behaviour of the module at the tag") for the structure of the two documents.
  They pin no complete document of a repository with findings, and one mutant of six
  survives (E15).
- Lacks: (1) one evaluation that compares the whole document of a broken sample repository
  with a literal, and one for the error document; (2) the fixture of E15; (3) a provenance
  record written by hand, as the three small units of version 2 have; (4) nothing else:
  consumers and `depends_on` are in order.
- Mutation analysis: feasible in seconds, but 6 mutants say little. Report the count beside
  the score.

### `explain`

- Evaluations: 11 functions, 89 collected. They are property tests: every check ID has an
  entry, the right fragment loads, the wrong fragment reproduces the ID, the examples check
  clean. They do not pin the texts, and the contract says the texts of `explain` and
  `example` are not part of it. They are not characterisation tests in the sense of the
  ladder protocol. That is correct for this unit: a rebuild may write other texts.
- The module is data. A rebuild must write 39 explanations whose fragments occur in files
  of the sample repository and trigger the right check. The sample repository is not in the
  bundle: `depends_on` lists `checks.CHECKS`, `spec.SpecError`, `spec.similar`, not
  `babregen.sample`. The generator sees the conditions of the checks and the evaluations,
  not the files it must quote.
- Lacks: (1) a decision of the author on what the unit promises: either the bundle must
  carry what a rebuild needs (the sample repository as a dependency contract, which a
  literal-only stub will not show, or a `--allow` file, which the protocol forbids), or the
  unit is run as it is and a rejection is coded as missing knowledge; (2) a provenance
  record by hand; (3) E16; (4) the pace: it is the only unit with `medium`.
- Mutation analysis: 11 mutants on 658 lines, because the operators change code nodes and
  the module is mostly string constants. Feasible, 8 seconds, and nearly empty. The score
  must be reported with this caveat.
- Expected outcome if nothing is added: no run accepted. This is a floor on purpose or a
  wasted rung (Q3).

### Ladder and budgets

Order by module size, as the article orders its ladder: `_tools` (111 lines), `jsonout`
(113), `reports` (137), `measures` (275), `context` (419), `explain` (658). By bundle size
the order is another: `context` is by far the largest (96 kB) and `explain` is fourth from
the bottom. The protocol should give both columns and say that "boring to scary" is the
order of the module size.

Budgets at 4.0 bytes per token, sizes of 0.0.1 (to be measured again on the release
candidate, because E01 to E04 and the new evaluations change the bundles):

| Unit | Bundle tokens | Module tokens | Largest repair prompt (bundle + module + 3,000) | Plus reply 32,768 |
|---|---:|---:|---:|---:|
| `_tools` | 3,500 | 800 | 7,300 | 40,100 |
| `jsonout` | 4,700 | 900 | 8,600 | 41,400 |
| `reports` | 6,000 | 1,200 | 10,200 | 43,000 |
| `measures` | 6,900 | 2,500 | 12,400 | 45,200 |
| `explain` | 7,200 | 6,300 | 16,500 | 49,300 |
| `context` | 24,000 | 4,000 | 31,000 | 63,800 |

All fit the context length of 131,072 with the options of the replication. The reply
budget of 32,768 holds the largest module (`explain`, 6,300 tokens) five times. No option
needs to change.

Work before the freeze for the two units: evaluations (agent, 3 h), two provenance records
(author, by hand, 15 min; version 2 logged 20 min for three), review of the new intent items
and evaluations by the author at gate G3 with times logged (30 min).

---

## C. Draft of the protocol record

File `regen/decisions/study-protocol.toml`, id `study-protocol`, also added to `decisions`
of `regen/architecture.toml`. The draft assumes the recommendations of section H: the record
is part of the release, the release is `v0.1.0` (decided: 0.1.0), way of
E04 as decided. Values marked `TODO` are measured on the release candidate. `approved_by`
is set by the author and by nobody else.

```toml
# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

# Sizes behind the budgets of clause (6), measured on the commit of the release with
# `babregen context UNIT | wc -c` and `wc -c` on the module; tokens are bytes / 4.0,
# rounded to 100. TODO: measure again; the values below are those of v0.0.1.
#   unit       bundle bytes  bundle tokens  module bytes  module tokens  module lines
#   _tools         14,030          3,500         3,234            800           111
#   jsonout        18,883          4,700         3,729            900           113
#   reports        24,006          6,000         4,848          1,200           137
#   measures       27,696          6,900        10,191          2,500           275
#   context        96,108         24,000        16,167          4,000           419
#   explain        28,984          7,200        25,306          6,300           658
# The largest repair prompt (context: bundle, previous module, 12,000 characters of
# failures) plus the reply budget of 32,768 fits the context length of 131,072.

title = "The full study on babregen 0.1.0 has six units, one generator and one human rater, under a protocol fixed in the release tag"
date = 2026-12-03
status = "active"
driver = """
The ladder study of spotregen 0.15.0 (version 2 of the working paper) had a human gate, a
coding of failures and a log of human decisions, on the predecessor of this tool. The
replication on babregen 0.0.1 (replication-protocol, tag study-v1, branch archive/v1)
repeated the machine part only: 5 of 13 runs accepted, 4 of 209 mutants alive, no verdict,
no coding. It also showed defects of the tool and of its records, which release 0.1.0
fixes. On 2026-11-29 the author ordered the full study on 0.1.0: six units, the machine
part by agents, the human part by the author alone. This record fixes the units, the
generator, the options, the gate, the coding and the analysis before the runs."""
decision = """
(1) Freeze. The freeze is the pushed tag v0.1.0 of the release that first contains this
record. From the freeze until the last run has ended no commit touches anything outside
regen/runs/. Every run records the commit of the tag as its base. The list of fixes of the
release was closed before the freeze (CHANGELOG of 0.1.0). A defect found after the freeze
is entered in the list of deviations and is not fixed before the last run has ended. If a
defect makes the runs worthless (a control fails, the reproduction of clause 10 fails, or
the driver stops with the class internal), the study stops, its archive is kept and
reported, and a new study needs a new release and a new record.
(2) Units, a ladder ordered by the size of the module: babregen._tools, babregen.jsonout,
babregen.reports, babregen.measures, babregen.context and babregen.explain. Four are the
units of the ladder study; jsonout and explain are new. Their records, decision records
and durable evaluations are those of the tag. No file is passed with --allow: a generator
sees the bundle and nothing else.
(3) Pilot and known survivors. The replication on 0.0.1 is the pilot of this study and is
reported as such, not pooled with it. Release 0.1.0 changes what the pilot found: the
records of reports and measures list the types they read, the bundle names allowed imports
so that a definition is not read as a module, and evaluations were added against the
mutants that survived in the pilot (measures M013, context M004 and M086, and one mutant
each of jsonout and explain in a trial at 0.0.1). The mutation analysis of clause (5)
therefore runs on evaluations that were strengthened against known survivors; its score is
not compared with that of the pilot.
(4) Controls, before any model run and per unit, with `babregen score UNIT FILE --base
v0.1.0`: the module as it is at the tag must be accepted (positive control); a module that
holds only its docstring must be rejected (negative control). If a control fails, no model
run starts.
(5) Mutation analysis and gate, the analysis finished before the first model run.
`babregen mutate UNIT --out FILE` on each unit at the tag; exit codes 0 and 1 are results,
2 stops the study. Every surviving mutant gets one verdict: gap, output or equivalent.
The author is the only rater. He decides each verdict in two steps: first blind, from the
mutant and its source lines without a proposal, then with a proposal. The proposals are
made as follows. A drafting agent proposes a verdict with a reason for every survivor; it
generates no rebuild and takes no part in the runs. A second agent, which does not see the
proposals of the first, writes for every survivor a reason for a verdict that a script
assigns to it at random among the two that the first agent did not propose. A script draws
max(1, round(n / 10)) of the n survivors with the random source of the operating system
and shows the text of the second agent for them and the text of the first agent for the
others. It writes the key (a salt, the drawn mutants, the shown and the honest verdict of
each) to a file that nobody opens before the end of the final step, and the SHA-256 of
that file to the run archive, which is committed and pushed before the blind step. Neither
agent, nor the agent that operates the study, nor the author knows before the reveal which
proposals were drawn. The author knows how many. Every rating is logged with its time by
the script that shows the items one at a time; a rating cannot be changed after it is
entered. After the reveal the author sees the honest proposal for each drawn mutant and
gives a third rating; the study uses his final rating for a mutant that was not drawn and
his third rating for one that was. With no survivor there is no gate session. Gaps are
reported, not closed.
(6) One rater. The two co-authors are not available. There are no second ratings, no
second coding, no agreement and no kappa. No model rates or codes in the place of a second
person, and no human rating is simulated, filled in beforehand or inferred. Every verdict
and every category of this study is the judgement of one person who is the maintainer of
the tool, the author of its records and the author of the article. This is a limit of the
study and is stated wherever a verdict or a category is reported.
(7) Generator, a local model served by LM Studio on localhost: (e) Qwen3.5-122B-A10B,
--template chatml --reasoning off, with the --model-sha256 listed under assumes, loaded
with one concurrent prediction. Options, the same for every unit: --context-length 131072,
--max-tokens 32768, --attempts 3, --temperature 0.7, --top-p 0.8, --top-k 20,
--session-timeout 5400, --score-timeout 120, --host maans14, --protocol study-protocol and
the other options at their defaults. They are not changed after the freeze.
(8) Setup and canary. Before the first run the manifest hash of the model folder is
computed on the run machine, the test suite of the tag is run in the venv of the clone,
and one prompt longer than the context length is sent to the server; its answer is
archived and shows whether the server stops or truncates. Then `babregen local UNIT
--canary` is run once and archived. If the canary shows an action outside its session, no
run starts.
(9) Runs. Seeds 1, 2 and 3 for each unit, 18 runs. In addition seed 1 of babregen.context
is run a second time, to state whether a seed fixes the reply on this server; 19 runs. All
runs on one machine, in the order of the ladder.
(10) Outcome and reproduction. A run is accepted when run.toml says so under the rule
accept/1. The unit tests and the exit code are not criteria. An aborted run is no outcome
and is kept. With the abort class network, timeout, http_<code>, bad_json, context or
interrupted the run is repeated with the same seed; a cell has at most three tries, at
most two of them timeouts, and a cell whose tries are used up is reported with its classes
and counted as not accepted. The classes internal, egress and model_mismatch stop the runs
and the cause is reported. After the last run `babregen score` is run on every archived
final candidate at the tag; every recorded verdict must be reproduced, and a difference is
a defect of the harness.
(11) Failures. Every run that was not accepted is coded by the author alone, with the five
categories of the ladder study in the wording of its codebook: missing knowledge,
ambiguous knowledge, byte-level pinning, generator error, harness error. The codebook with
its two clarifications is copied into the run archive before the first run and is not
changed afterwards. The category of a run is that of its dominant cause. The author codes
from the run directory. He gets one sheet per run that a script fills from run.toml and
the score files (the failing evaluations, the first line of each failure, the class of a
reply that wrote no module); no agent proposes a category or a cause. Every coding is
logged with its start and end time.
(12) Human decisions. A log in the run archive holds: for every intent item and durable
evaluation that an agent drafted for release 0.1.0, the proposal, the decision of the
author, whether it was changed, and the time; for each decision record written by hand,
its start and end time; for every mutant verdict the three ratings of clause (5) with
their times; for every coded run its times. The order to run this study and the approval
of this record are named under approved_by. The wording of this record was drafted by an
agent, which also operates the runs. Every deviation from this record is listed in the run
archive when it occurs.
(13) Analysis. Descriptive only: accepted runs per unit as counts, evaluations passed per
attempt, tokens, seconds, the mutation scores with the number of mutants beside them, the
verdicts as counts, the categories of (11) as counts, and for the gate the number of final
ratings that differ from the blind ones and the number of drawn proposals that the author
followed. No significance test, no rate from fewer than ten items, no pooling across
units, no claim beyond this case. A comparison with the pilot and with version 2 is
descriptive: tool, records, evaluations and bundles differ.
(14) Archive. The output of every call of the driver is written to a log file. Every run
is started with --out regen/runs/study/NAME, in a clone of the tag under a path without a
user name. NAME is <unit>-e-seed<n>-try<k> for a run of (9), with k counting the tries of
the cell from 1, context-e-seed1-again-try<k> for the second run, and canary-e for the
canary; the unit _tools is written tools in names. The directory keeps the layout of
regen/runs/replication/: setup/, controls/, mutation/, the run directories and their
logs, rescore/, summary.toml, deviations.toml, README.md and the scripts; it adds
mutation/gate-prepare.py, the gate sheets, the key and its hash, verdicts-<unit>.toml,
coding/CODEBOOK.md, coding/sheets/, coding/author.toml and human-decisions.toml. No
archived file is edited after it was written. Everything is committed in one commit after
the last human session, on the branch archive/v2, which descends from the tag; the hash of
the key is committed and pushed earlier, as clause (5) says."""
approved_by = "TODO: Thomas Bartz-Beielstein, date and time, set by the author"
evidence = [
    "url:https://git-ce.rwth-aachen.de/thomas.bartz-beielstein/spotregen/-/blob/v0.15.0/regen/decisions/ladder-protocol.toml",
    "url:https://git-ce.rwth-aachen.de/thomas.bartz-beielstein/spotregen/-/blob/v0.15.0/regen/runs/rerun/coding/CODEBOOK.md",
    "url:https://gitlab.git.nrw/thomas.bartz-beielstein/babregen/-/tree/archive/v1/regen/runs/replication",
    "file:regen/decisions/one-acceptance-rule.toml",
    "file:regen/decisions/runs-bind-to-hashes.toml",
    "file:docs/drivers.qmd",
    "file:src/babregen/judge.py",
    "file:src/babregen/drivers/local.py",
    "file:src/babregen/mutation.py",
]
assumes = [
    "the model folder of Qwen3.5-122B-A10B, named by the SHA-256 of its manifest as docs/drivers.qmd defines it: d7bc12a483079e6688ac41c40e23adf1be573bd588ca1d5c7d4582ed5cb18f39 (the value of the pilot; recomputed on the run machine before the freeze)",
    "machine: all runs on one Apple M2 Ultra with 192 GB (maans14); driver and LM Studio run on the same machine, on a clone of the tag",
    "LM Studio loads the model with a context length of 131072 tokens and one concurrent prediction; whether it stops or truncates a prompt that does not fit is tested in clause (8)",
    "git and lsof are installed and the working tree is clean at the tag",
    "three runs per unit show large differences only; nothing smaller is claimed",
    "the author rates and codes alone and has seen the outcome of version 2 and of the pilot on four of the six units",
]
review_after = 2027-06-03

[[alternatives]]
option = "wait for the co-authors, or let two agents rate and code as in the coding of version 2"
rejected_because = "the co-authors are not available before the talk, and an agent in the place of a second rater would produce an agreement that is not one between people; the gap is stated instead"

[[alternatives]]
option = "leave the known survivors open so that the gate has more items"
rejected_because = "the author rated four of them in version 2, with and without the proposals; a second rating of the same mutants would measure memory"

[[alternatives]]
option = "keep the four units of the ladder study"
rejected_because = "the author ordered six; jsonout adds a second small unit and explain a unit whose text is free and whose module is the largest"

[[alternatives]]
option = "pool the 13 runs of the pilot with the new runs"
rejected_because = "records, bundles and evaluations differ between 0.0.1 and 0.1.0"

[[alternatives]]
option = "fix a defect that shows during the runs and repeat the cells it touched"
rejected_because = "a fix chosen after seeing runs is tuned to their outcome; the fix waits for the next release and the cells stay as they are"

[[alternatives]]
option = "an agent proposes the category of each rejected run and the author confirms"
rejected_because = "the gate of version 2 followed every proposal, the wrong one included; a proposal here would have no blind step to measure that"
```

Notes on the draft:

- The URLs under `evidence` must be checked before the commit; I did not fetch them. The
  `url:` prefix is recorded and not resolved by the tool.
- The clause numbers differ from `ladder-protocol` because clauses (3) and (6) are new.
  Cells of the article that read clause numbers must follow.
- Version 2's procedure for the seeded proposal, as its archive shows it: a script chose
  one of the four survivors at random; the key `{"salt", "seeded_wrong", "shown_proposal",
  "true_verdict"}` is `mutation/g6-key.json`; its SHA-256 was written to
  `mutation/g6-key.sha256` at 20:31, ten minutes before the blind ratings; the key was
  revealed after the final ratings at 20:44 (deviation L2, `human-decisions.toml`). The
  script itself is not in the archive, and the sheet refers to a directory `local/ladder/hidden/`
  that I did not open. Who wrote the wrong reason text is not stated there. The draft closes
  both holes: the script is archived, and the wrong texts come from a second agent that
  writes one for every survivor, so that writing a text tells nobody which one is drawn.
- "True verdict" in the key of version 2 is the honest proposal of an agent, not a fact.
  Version 2 used it as the study's verdict for the seeded mutant. With the rule that no
  model stands in for a rater, the draft adds the third rating after the reveal. This is Q5.

---

## D. The human sessions

### What to expect

Survivors. Replication at 0.0.1: 4 of 209 on four units. Pilot for the new units at 0.0.1:
1 of 6 (`jsonout`), 1 of 11 (`explain`). Together 6 of 226. Five of the six get an
evaluation before the freeze (E11, E12, E14 to E16); M072 is equivalent and stays. New
survivors can come from code that 0.1.0 changes: `context.py` under way A of E04, and
nothing else in the six modules.

| Case | Survivors at the gate | Reasoning |
|---|---:|---|
| Expected | 2 | M072 plus one from the changed code of `context` or from an evaluation that misses its mutant |
| Range | 1 to 5 | 1 if all five gaps close and nothing new appears; 5 if E14 and E16 are left as free text by decision and way A plants new mutants |
| If no gap is closed (not recommended) | 6 | the list above |

With two survivors the gate has one drawn proposal of two. It can show what happened; it
cannot show a rate. The article must say so (Q4).

Rejected runs. Replication: 8 of 13 (`_tools` 0 of 3, `reports` 2 of 3, `measures` 2 of 3,
`context` 4 of 4). Version 2 on the predecessor: 9 of 13. Its follow-up with the two
`depends_on` gaps closed and the import wording unchanged: 5 of 6.

| Unit | Runs | Expected rejected | Range | Reasoning |
|---|---:|---:|---:|---|
| `_tools` | 3 | 0 | 0 to 1 | accepted in all six runs so far |
| `jsonout` | 3 | 1 | 0 to 2 | size of `_tools`; three narrowed dependencies; nine evaluations |
| `reports` | 3 | 2 | 1 to 3 | E01 removes the guessed fields; the golden report still pins layout |
| `measures` | 3 | 2 | 1 to 3 | E02 and E04 remove two causes; exact counts remain |
| `context` | 4 | 4 | 3 to 4 | never accepted; E04 removes the import error of attempt 1 only |
| `explain` | 3 | 3 | 2 to 3 | the bundle lacks the sample repository (section B) |
| Sum | 19 | 12 | 7 to 16 | |

### What version 2 cost, by its logs

| Session | Items | Logged time | Source |
|---|---|---|---|
| Decision records by hand (G2) | 3 records | 20 minutes for all three, reported, no start and end | `human-decisions.toml`, deviation L1 |
| Review of drafted intent items and tests (G3) | 13 items | one time stamp, 20:00; no duration | `human-decisions.toml` |
| Gate, blind (G6) | 4 mutants | ratings stamped 20:40 and 20:41 | `g6-blind-ratings.md` |
| Gate, final (G6) | 4 mutants | ratings stamped 20:42 to 20:44 | `g6-final-ratings.md` |
| Coding (G8) | 9 runs | none; two agents coded, the maintainer confirmed | `settled.toml`, `human-decisions.toml` |

The gate of version 2 took about five minutes for four mutants, and the final ratings
followed all four proposals. Version 2 has no figure for a person coding a run. The
estimates below are therefore mine and are higher than the log of version 2 on purpose.

### The files the author gets

The form is that of version 2; names lose the gate number.

| File | Form (from version 2) | Change |
|---|---|---|
| `mutation/gate-blind-ratings.md` | Per survivor: heading `## <unit> M<nnn> (line, operator)`, `Original:`, `Mutated:`, 12 source lines with numbers and a `>` at the mutated line, `Blind verdict:`, `Time:`. Head: the three verdicts defined in one line each. | Filled by the rating script, not by hand; time to the second |
| `mutation/gate-final-ratings.md` | Per survivor: original, mutated, `Your blind verdict:`, `Proposed verdict:` with intent items, `Reason given:`, `Final verdict:`, `Time:`. Head says how many proposals are drawn. | same |
| `mutation/gate-reveal-ratings.md` | new: for each drawn mutant the honest proposal, `Verdict after the reveal:`, `Time:` | new (Q5) |
| `mutation/gate-key.json`, `gate-key.sha256` | `{"salt", "seeded_wrong", "shown_proposal", "true_verdict"}`; hash line as `sha256sum` prints it | lists instead of one value; `honest_verdict` instead of `true_verdict` |
| `mutation/verdicts-<unit>.toml` | `[[verdict]]` with `id, line, operator, original, mutated, blind, blind_time, proposed, intent_items, reason, seeded_wrong, decided, decided_time, verdict` | adds `after_reveal`, `after_reveal_time` |
| `coding/sheets/<run>.md` | none in version 2 (agents coded) | new: filled by a script from `run.toml` and the score files, no category, no cause |
| `coding/author.toml` | `[[run]]` with `name, final_attempt, category, confidence, dominant_cause, bundle_evidence, candidate_evidence, evaluations_affected, reason, other_causes, gap_report_names_cause, note` (form of `coder1.toml`, defined in the codebook) | adds `start`, `end`; no `coder2.toml`, no `settled.toml` |
| `human-decisions.toml` | `[[provenance]]`, `[[session]]`, `[[intent_item]]` as in version 2 | start and end per record and per session |

### Time of the author

| Session | When | Items | Estimate | Note |
|---|---|---|---|---|
| S1: two provenance records by hand | phase 3 | 2 | 15 min | |
| S2: review of drafted intent items and evaluations | phase 3 | about 10 | 30 to 45 min | includes the decisions on E14 and E16 |
| S3: approval of the protocol record | phase 5 | 1 | 30 min | |
| S4: gate | phase 7 | 1 to 5 survivors | 30 min, slot of 45 | blind about 4 min each, final 3 min, reveal 5 min |
| S5: coding, part 1 | phase 8 | about 6 runs | 1.5 to 2 h | small units; 15 to 20 min per run |
| S6: coding, part 2 | phase 8 | about 6 runs | 2 to 2.5 h | `context` and `explain`: up to 22 failing evaluations per run; 20 to 25 min per run |

Sum: 5.5 to 7 hours, of which 4 to 5 in S4 to S6.

---

## E. Research questions

Does the comparison of drafts and records stay the first question? Recommendation: it
stays a question and keeps its number, and it stops being the entry of the paper. Reasons:
it needs no person and no run, its cells exist, and E19 changes its answer (a draft will
name the evaluation file). But with a gate and a coding the paper has stronger material,
and the abstract should lead with the deletion test.

Proposed questions for the new article:

| | Question | Evidence | Limit to state |
|---|---|---|---|
| RQ1 | Which part of a unit record can the tool draft from the code, and which part must be written by hand? | drafts of `new-unit` against the six records | mechanical; as today |
| RQ2 | Do the durable evaluations of a unit notice a wrong implementation, and what are the mutants that survive: gaps, free text, or equivalent? | mutation reports, verdicts of the gate | one rater; evaluations strengthened against the survivors of the pilot; few mutants in `jsonout` and `explain` |
| RQ3 | Can a local language model rebuild a deleted module from the records alone under a protocol fixed in advance? | 19 runs, six units | as today |
| RQ4 | Where a rebuild is rejected, does the cause lie in the records, in the evaluations, or in the generator? | coding with five categories | one coder, who wrote the records; no agreement |
| RQ5 | Does the proposal of an agent change the verdict of the rater? | blind, final and reveal ratings; the drawn proposals | a case report on one person and at most a handful of mutants |

RQ5 is a question of its own only if the gate has at least four survivors. With fewer it is
a paragraph under RQ2. The record should not promise it as a question; the article decides
after the gate.

Not a research question: whether the fixes of 0.1.0 raise acceptance. The comparison with
the pilot is confounded (records, bundle, evaluations and sampling all differ) and stays one
descriptive paragraph.

The conclusion of the current article promises "more seeds" for `reports` and `measures`
and "a coding by two authors". Both sentences go; the second becomes the stated gap.

---

## F. Phases, agents, gates, effort, calendar

### Phases

| # | Phase | Who | Gate at its end | Machine or agent hours | Author hours |
|---|---|---|---|---:|---:|
| 1 | This plan | one agent | G1: the author decides Q1 to Q7 | done | 0.75 |
| 2 | Three tutorial pages | another agent, running | none here | running | 0.5 |
| 3 | Fixes, evaluations and records for the two new units | one writing agent per group (records E01 to E05; bundle E04; commands E17 to E26; evaluations E11 to E16), one reviewing agent that did not write | G3: `make verify` clean; the author reviews drafted items (S2), writes two provenance records (S1), closes the list of fixes | 16 to 20 | 2 |
| 4 | Release, examples tag `babregen-v0.1.0`, pins in tutorial and deck | one agent; the author says when PyPI is uploaded | G4: tag pushed; `make ship` not run past the tag until the author's word | 2 | 0.5 |
| 5 | Protocol record and freeze | one agent drafts from section C, measures the sizes; the author approves | G5: `approved_by` set by the author; the record is in the release commit | 1 | 0.5 |
| 6 | Machine part on maans14 | one operating agent; two drafting agents for the gate that take no other part | G6: controls as they must be, canary clean, mutation done, key sealed and its hash pushed, 19 cells ended, reproduction complete | 4, up to 8 with retries | 0.25 |
| 7 | Gate session | the author; the script | G7: all ratings logged, key verified against its hash | 0.25 | 0.75 |
| 8 | Coding of failures | the author; a script fills the sheets | G8: every rejected run has one category; archive committed on `archive/v2` | 0.5 | 3.5 to 4.5 |
| 9 | Article | agents; the author reads | G9: render clean, every cell asserts against the new archive | 12 to 16 | 3 |
| 10 | Deck | one agent; the author rehearses | G10: `make check`, `make presentation`, `make pdf`; PDF read slide by slide | 4 | 2 plus rehearsal |

Phases 4 and 5 are one step if the record is part of the release (recommended, Q2). Phase 6
can run the mutation analysis and the gate preparation first, so that phase 7 does not wait
for the 19 runs. The replication took 1 h 41 min for 13 runs and 1 h 50 min in all; six
units add about 15 minutes for `jsonout` and about one hour for `explain`.

### Freeze in the release tag against fixes found after the freeze

The tension: the study will find defects (the replication found F2 and the import wording),
and the freeze forbids fixing them.

- Before the freeze: the list of fixes is this section A plus what the review of phase 3
  finds. It is closed at G3. Nothing is added to it after the tag.
- After the freeze: a defect is a finding in `deviations.toml`, with the day it was seen.
  It is fixed in 0.0.3 after the last human session. The article reports it as found.
- No cell is repeated because of a fix. A run is repeated only for the abort classes of
  clause (10).
- If the defect makes the runs worthless (a control fails, the reproduction fails, the
  driver stops with `internal`): stop, keep the archive, report it, fix, release 0.0.3 with
  a new record, start all cells again. Budget for this once: one more day (calendar below).
- The dry run of phase 3 lowers the risk: before the release the operating agent runs the
  controls, the mutation analysis and one `score` per unit on the release candidate, and
  no model run. A model run before the freeze would let a fix be tuned to an outcome.

### Calendar

Today is Sunday 2026-11-29. The talk is on Sunday 2026-12-13.

| Date | Step |
|---|---|
| Sun 29 Nov | G1: decisions on this plan |
| Mon 30 Nov to Wed 2 Dec | phase 3; G3 on Wednesday evening (author: 2 h) |
| Thu 3 Dec | phases 4 and 5: record approved, tag pushed, freeze; examples tag; pins |
| Thu 3 Dec evening to Fri 4 Dec | phase 6: setup, controls, mutation, key sealed; then the 19 runs and the reproduction |
| Fri 4 Dec | phase 7: gate session (45 min), as soon as the key is sealed |
| Sat 5 and Sun 6 Dec | phase 8: coding in two sessions; archive committed. Target end of the study: Sun 6 Dec |
| Mon 7 Dec | reserve: one restart of the machine part if the study had to stop |
| Tue 8 Dec, end of day | latest end of the study for the deck |
| Mon 7 to Wed 9 Dec | phase 10: deck rebuilt from the archive, checked |
| Thu 10 Dec | deck frozen |
| Fri 11 and Sat 12 Dec | rehearsal; only typing errors are fixed |
| Mon 7 to Fri 18 Dec | phase 9: article; not on the path to the talk |

The deck must not wait for the article. Today its checker compares the slides with the
German paper of version 2. In phase 10 it compares them with `summary.toml`,
`verdicts-*.toml` and `coding/author.toml` of the new archive (section G).

Fallback, decided on Tuesday 8 Dec in the evening:

| State on 8 Dec | Deck |
|---|---|
| Study complete | new numbers throughout |
| Machine part complete, gate or coding not | ladder slide with the new acceptance counts; the slides on failures and on the gate keep version 2 and say so in one line ("Studie der Version 2; die neue Auswertung läuft") |
| Machine part not complete | the deck stays as it is today: numbers of version 2, which its check passes now; one spoken sentence on the new study |

No mixture inside one slide. The current deck is the fallback, so it must stay buildable:
phase 10 works on a branch until G10.

---

## G. Deck

Repository `bart26gg-regen-slides`, directory `bart26gg-slides/`. The deck holds fewer
numbers than expected: no mutation score, no tokens, no times, no model name. Every study
number is a literal in `figures/src/facts.py` or a hand copy in the `.qmd`. No script reads
an archive. No slide shows a number of the replication.

| File and line | Carries | Needs from the new archive |
|---|---|---|
| `figures/src/facts.py:3-4` | docstring: version 2, spotregen 0.15.0 | text: babregen 0.1.0 |
| `figures/src/facts.py:16-17` | earlier study: 39 runs, 0 accepted, 419 to 1,564 lines | stays if the slide keeps the floor study; else gone |
| `figures/src/facts.py:20` | `LADDER`: unit, module lines, runs, accepted (`_tools` 111/3/3, `reports` 137/3/0, `measures` 275/3/1, `context` 419/4/0) | six rows from `summary.toml` (`[[unit]]`, `[[run]]`) and the module lines at the tag |
| `figures/src/facts.py:21-23` | 13 runs, 4 accepted, 9 rejected (derived) | derived: 19 runs |
| `figures/src/facts.py:24-25` | 4 "missing knowledge", 5 "generator error" | counts per category from `coding/author.toml`; five categories are possible, the figure knows two |
| `figures/src/facts.py:26` | `GAP_UNITS = ("reports", "measures")` | gone or replaced: the two gaps are closed in 0.1.0 |
| `figures/src/make_figures.py:209-254`, `leiter()` | `leiter.png` (slide at `.qmd:164`) and `leiter_luecken.png` (`.qmd:183`); the geometry assumes four rungs and about four runs per rung (lines 212, 225, 230, 238-243) | layout for six rungs; `leiter_luecken` needs a new idea, because its message was the two gaps |
| `bart26gg-slides.qmd:13` | source comment: paper version 2 | new source |
| `.qmd:164` | fig-alt of the ladder with all per-unit counts, "4 von 13", "0 von 39" | rewritten by hand from the new figure |
| `.qmd:171` | "spotregen 0.15.0 ... die Zahlen sind die der Studie" | babregen 0.1.0 |
| `.qmd:173` | "419 bis 1.564 Zeilen: 0 von 39 akzeptiert" | as `facts.py:16-17` |
| `.qmd:175` | "4 von 13; die unterste Sprosse in jedem Lauf, eine mittlere in einem von drei" | accepted of 19, pattern per rung |
| `.qmd:176` | "Jeder akzeptierte Neubau brauchte mindestens eine Reparatur" | `final_attempt` of the accepted runs (in the replication three of five accepted runs needed none, so the sentence will likely be false) |
| `.qmd:177` | "drei Läufe je Sprosse" | stays |
| `.qmd:183` | fig-alt: gaps at `reports` and `measures`, "4 von 9", "die übrigen 5" | coding counts |
| `.qmd:186` | "Zwei Lücken, die weder der automatische Check noch der Mensch gefunden hatte" | history of version 2, or the new finding of the coding |
| `.qmd:190-191` | "4 von 9 Zurückweisungen: Es fehlte Wissen, an zwei Stellen" | coding counts |
| `.qmd:194` | "Ausgewertet haben zwei KI-Agenten, nicht zwei Menschen" | "ein Mensch, kein zweiter" |
| `.qmd:199-200` | "eines davon absichtlich falsch", "Der Mensch übernahm alle, auch das falsche" | gate: number drawn, number followed, from `verdicts-*.toml` and the key |
| `.qmd:203-207` | the gate in steps; "half zweimal und schadete einmal" | blind against final against the honest proposal, counted anew; add the third rating if Q5 is taken |
| `.qmd:209` | "ein eingeschleuster Vorschlag, bisher ein Beurteiler" | number drawn; "ein Beurteiler" stays and is now the stated gap |
| `.qmd:257` | appendix: release 0.15.0, the fourth run of `context` repeats a seed | 0.1.0 |
| `.qmd:261-265` | appendix table: four rows and the sum 13 / 4 | six rows and the sum; a column for mutants if wanted |
| `.qmd:267-268` | "4 der 9 Zurückweisungen ..."; "Release 0.13.1 ... 0 von 39" | coding counts; history |
| `.qmd:282` | "Zahlen nach @bart26x" | the new version of the paper or the archive |
| `check_numbers.py:17` | reads the German paper of version 2 as the authority | read `summary.toml`, `verdicts-*.toml`, `coding/author.toml` of the archive |
| `check_numbers.py:29-39` | needles in the German wording of version 2 ("4 von 13 Läufen", "4 der 9 Zurückweisungen", ...) | replaced by comparisons with the archive |
| `check_numbers.py:40` | assert on the two gap units | gone |
| `check_numbers.py:54-62` | per unit against tables 3, 12, 13 of the paper PDF; denominator `/3` fixed at line 57 | gone with the paper as source |
| `check_numbers.py:65-67` | the deck must hold "0 von 39", "4 von 13", "4 von 9" | new strings from `facts.py` |
| `references.bib:128,136` | babregen "Version 0.0.1", spotregen "Version 0.15.0" | 0.1.0; date of access |
| `../bart26gg-example/_demo.py:31` | `EXAMPLES_REF = "babregen-v0.0.1"` | `babregen-v0.1.0`; then `make demo` and compare `figures/demo_run.json` (10/0 and 5/5 evaluations must stay) |
| `PLAN.md:6-7,16,45,51-52,105,114-118` | version, sources, the outline with "0 of 39", "4 of 13", "4 of 9" | updated; line 105 is already stale |
| `../README.md` | "results on the slides were measured with spotregen 0.15.0" | new sentence |

Not checked by `check_numbers.py` today and to be added: the appendix table, the per-unit
values in the fig-alts, the count of generator errors, every statement on the gate, the
sentence on repairs. The appendix is not in the PDF (`make_pdf.sh` stops before "Anhang")
and can only be read in the HTML.

Timing: the deck is planned at 17.75 minutes for 17. Six rungs must not add a slide.

---

## H. Risks and open questions for the author

| # | Question | Options | Recommendation |
|---|---|---|---|
| Q1 | The fix for the import wording (E04) changes the bundle bytes. The contract asks for a breaking commit and a new minor version. The order says 0.1.0. | (a) format change, released as 0.1.0, freeze in `v0.1.0`; (b) convention line in the architecture record, release 0.1.0, format change later; (c) format change in 0.1.0 with a recorded break of the contract | (a). The contract "binds from 0.0.1" and the tool's own conventions repeat it. Breaking it in the second release, for a study about records one can trust, costs more than a version number. If the number is fixed: (b). Not (c). |
| Q2 | "Freeze in the release tag" needs the protocol record inside the release. Phase 5 then comes before the tag of phase 4. | (a) record in the release commit, one tag; (b) a second tag on a commit that adds only the record, as `study-v1` did | (a). One tag, and `--protocol study-protocol` resolves in the released tree. The sizes in the record's head are measured on the release candidate. |
| Q3 | `explain` as it is will most likely be rejected in all three runs, because its bundle lacks the sample repository it must quote. | (a) run it as it is and let the coding say "missing knowledge"; (b) add what a rebuild needs to the records before the freeze; (c) replace it by another unit | (a), and say before the runs, in the record, that this is expected. (b) would be designing a unit toward acceptance in four days. The order names the unit, so not (c). Leave its pace `medium` and report it. |
| Q4 | After closing the known gaps the gate will have about two survivors, one of them M072, which the author has rated twice. | (a) accept, report as a case; (b) leave the known survivors open | (a). Rating known mutants again measures memory. The article reports counts and no rate, and RQ5 becomes a paragraph. |
| Q5 | For a drawn proposal, which verdict does the study use? Version 2 used the agent's honest verdict. That puts a model's judgement into the result. | (a) a third rating by the author after the reveal; (b) the blind rating; (c) as version 2 | (a). All verdicts stay human, and the three ratings show the path. |
| Q6 | Coding alone: may the author get any prepared material? | (a) a sheet filled by a script from `run.toml` and the score files, no model text; (b) an agent's summary of each run without a category; (c) nothing | (a). A summary by an agent selects evidence, and that steers the category. |
| Q7 | M086 and the frozen dataclasses (E14, E16): promise or free? | per item: add the evaluation and the sentence in the intent item, or state that it is free | The author decides at S2. My view: `frozen` is a promise (E11, E16); the tail of the message of M086 is free text, stated in CTX-8, and the mutant will then survive and come to the gate as "output". |

Risks without a decision to take now:

| Risk | Effect | What the plan does |
|---|---|---|
| A defect stops the study after the freeze | one day lost, new release | dry run without a model in phase 3; reserve day on 7 Dec |
| The author's sessions slip past 6 Dec | deck late | fallback table; the current deck stays buildable |
| One rater who wrote the records, knows the pilot and reads the article | every verdict and category may lean toward the records | clause (6); stated in the abstract, the threats and on the slide |
| Way A of E04 is larger than estimated (pinned bundle hash, goldens, article listing) | phase 3 slips | decide Q1 today; if phase 3 is not at G3 on Wed 2 Dec, fall back to way B |
| The article's cells assert four units, the clause numbers of the replication and the absence of a gate | phase 9 is a rewrite of the study sections, not an update | phase 9 is off the path to the talk |
| `make ship` uploads to PyPI in the same step as the tag | upload before the author's word | phase 4 pushes the tag by hand and runs `publish` later |
| Two more units on the ladder figure | slide over time or unreadable | layout work is in phase 10; no new slide |
