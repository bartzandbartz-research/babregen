<!--
SPDX-FileCopyrightText: 2026 bartzbeielstein
SPDX-License-Identifier: AGPL-3.0-or-later
-->

# ADR 0004: the third layer as a part of babregen

- Status: accepted, 2026-12-19, with the plan that the owner approved on that day. The
  first release of section 11 is built (babregen 0.32.0). The later releases are planned
  and not built.
- Scope: babregen gets the command `observe`, three keys of the evidence record and the
  check `PROV16`. babregen-slm and babregen-examples are not changed by this release.
- Does not change: the bundle, the record graph, the zero runtime dependencies of
  babregen, and the rule that babregen asks no model.

## 1. Summary

ADR 0003 studied the third layer of the evaluation suite of Fowler [1, ch. 5], online
evaluation against production. It found a path that works under one condition and no
fault that the durable evaluations miss. It left a place in the records, the evidence
record, and no way to work with it: the scheduled run was a page of the documentation,
an observation was settled by an edit of its file, and no command listed what waits.

This ADR makes the layer a part of the tool. Three decisions carry it.

1. Everything of the layer that needs no model is a command of babregen. The command is
   `babregen observe` with the actions `run`, `list`, `promote` and `dismiss`.
2. An observation has a life that the records show: observed, then promoted to something
   that lasts, or dismissed with a reason. Each step is a command, and no documented path
   edits a record by hand.
3. The reader of spans stays an experiment until a time of use shows that it finds
   something. The scheduled run and the queue do not depend on it.

The owner named three results that make the layer usable: one observation that goes the
whole way by commands, a queue that a person can work through, and measures in the report
of a study. Section 9 gives the acceptance criterion of each.

## 2. Context

State of babregen 0.31.0 and babregen-slm 0.14.0, read from the code on 2026-12-19.

- babregen has the record kind `evidence` (`regen/evidence/<id>.toml`), the writer
  `add evidence`, the checks `PROV11` to `PROV13`, and the open observations of one unit
  in `babregen why UNIT`. An evidence record may name no intent item (ADR 0003, decision 3).
- The page `docs/production.qmd` describes the scheduled run of the durable evaluations
  against the installed package and says that babregen has no command for it.
- A person settles an observation by writing `status` and `became` into the file.
- babregen-slm has `babregen-slm live TRACES`, the reader of the study, on the command
  line only. The browser interface has the step "Add an observation" and nothing else.

What ADR 0003 measured stays the ground of this ADR.

- The scheduled run found 9 of 9 faults and named the intent item of each, without a model
  and without a value of a consumer.
- The reader of spans works only when the consumer records the argument and the result of
  a call. With them it wrote no false record in 74 calls of the pilot.
- In six units no fault passes the durable evaluations and still changes what a caller
  sees. The layer can earn its cost only where production shows a behaviour that no intent
  item states.

Rules that hold for every part of the design.

- babregen has no runtime dependency, asks no model and has no browser feature.
  babregen-slm holds the model and the interface (decision of 2026-12-11).
- An observation is no authority. It is outside the bundle and no node of the record
  graph. The statement of a record that a tool writes is built by code. Only a person
  turns an observation into an intent item, an evaluation or a decision.
- No free text of a consumer reaches a model that writes.
- The writers only create a file or append to a record (decision
  `writers-only-append`).

## 3. Use: three cases, each with its path

A maintainer meets the layer in three cases. Each path ends with a settled record.

Case a, a scheduled run fails. A job installs the released package into a fresh
environment and runs the durable evaluations of the repository against it.

```sh
babregen observe run --python /path/to/env/bin/python --write
babregen observe list
babregen observe promote ID --became commit:SHA --reason "the release was rebuilt"
```

`observe run` exits with 1 when an evaluation failed, so the job fails and somebody
looks. It writes one evidence record for each unit and intent item. The intent item
comes from the unit record: every intent item lists its evaluations. The evaluation that
failed exists already, so the record is promoted with the repair, or with a new
evaluation or decision when the failure taught something.

Case b, a person saw something. A user reports a behaviour, or a maintainer reads a log.

```sh
babregen add evidence UNIT [INTENT-ID] --origin "..." --statement "..."
babregen observe list
babregen add intent UNIT --observation ID --scope "..." --invariant "..." --reason "..." --evaluation NAME
babregen observe dismiss ID --reason "..."
```

When the behaviour is a promise, the person writes an evaluation for it and adds the
intent item with `--observation`. The command appends the item to the unit record and
promotes the observation in one step. When it is no promise, the person dismisses the
record with the reason. The record stays, so the next person who sees the same behaviour
finds the judgement.

Case c, a consumer recorded spans. This case stays in babregen-slm until section 10 is
answered.

```sh
babregen-slm live TRACES --values --write
babregen observe list
```

The records that `live` writes enter the same queue and are settled by the same commands.

## 4. Border between babregen and babregen-slm

| part | package | reason |
| --- | --- | --- |
| evidence record, its checks, `add evidence` | babregen | records are written by babregen only |
| scheduled run, `observe run` | babregen | no model, 9 of 9 in ADR 0003 |
| queue and settling, `observe list`, `promote`, `dismiss` | babregen | no model |
| reading spans, grouping them to signals, building the statement | babregen, from 0.33.0 | standard library, no model |
| the closed question to the local model | babregen-slm | the model |
| writing a record from a span | babregen-slm | needs the judgement of the model |
| the part of the browser interface | babregen-slm | the interface |

babregen writes nothing from spans. ADR 0003 showed why: with no judgement of the call
every promised exception becomes a record, and a call that returned cannot be judged at
all. `babregen observe spans FILE` will therefore print the signals and write none.

## 5. The record

The evidence record gets three keys. This takes open decision 4 of ADR 0003.

| key | kind | set by | meaning |
| --- | --- | --- | --- |
| `signal` | text | a tool | the stable key of the signal, so the tool writes it once |
| `settled` | date | `promote`, `dismiss`, `add intent --observation` | the day of the step |
| `reason` | prose | `dismiss`, optional for `promote` | why nothing follows, or a note |

- The key of a failed run is `run:` and 16 hexadecimal digits of the hash of the unit,
  the intent item, the version of the package and the names of the failed evaluations.
  It holds no date and no path. A signal that any record holds is not written again,
  whatever the status of that record: a dismissed failure of one version does not come
  back every night. A new version gives a new signal.
- `add evidence` writes no `status` line. A record without it is observed. Settling
  appends `status`, `became`, `settled` and `reason`, as the acceptance of a suggestion
  appends to the suggestion record. The decision `writers-only-append` holds without an
  exception. A record that has a `status` line is settled after the line is removed.
- `became` names an intent item or an evaluation of the unit, a decision record, or the
  repair of the package as `commit:<sha>` or `url:<url>`. The repair is new. A failed
  scheduled run needs it: its evaluation exists already, and what follows is a release.
- `PROV16` (error) reports a record whose status and keys disagree: a settled record
  without `settled`, a dismissed record without `reason`, an observed record that names
  `settled` or `became`.
- A record that `observe run` writes names the version of the package and no path of the
  machine. The command prints the place.

## 6. Closing the loop

The path from an observation to regenerated code uses commands that exist.

1. `babregen add intent UNIT --observation ID ...` appends the intent item and promotes
   the record. The person writes the invariant and the evaluation. No command drafts
   them: an observation is one call, and an invariant is a statement about all calls.
2. `babregen check` confirms that the evaluation exists and the records agree.
3. The new intent item changes a node of the unit. `babregen stale` names the unit, and
   `babregen next` names the command.
4. `babregen run UNIT` regenerates the unit against the bundle, which now holds the new
   item. The candidate is accepted when it passes the durable evaluations, the new one
   included.
5. The gate and the coding of a study work on the new run as on any other.

No observation starts a regeneration. Step 1 is the decision of a person, and everything
after it follows from the records.

When nothing else is due, `babregen next` names the queue: the observations that wait
and the command `babregen observe list`.

## 7. Interface of babregen-slm

Planned for babregen-slm 0.15.0. Nothing of it is built.

- A page "Observations" shows the queue of `babregen.observe.queue_document`: the
  records that wait, oldest first, with the due mark of `PROV12`, and the counts.
- "Dismiss" asks for the reason and calls `babregen.write.dismiss_evidence`.
- "Promote with a new intent item" opens the step "Add an intent item" with the
  observation chosen, which calls `babregen.write.add_intent(observation=...)`.
  "Promote with a repair" calls `promote_evidence`.
- A step "Run the evaluations against the installed package" calls
  `babregen.observe.observe_run` and `write_failures`.
- After a promotion with a new intent item the unit is stale. The part Change
  (babregen-slm 0.13.0) regenerates it.
- The page measures the seconds from the opening of a record to its settlement, as the
  coding pages measure the seconds of an answer. The seconds are stored outside the
  evidence record, in the state directory of the project.

## 8. The consumer: babregen-slm calling babregen

ADR 0003 used a replay as production. The owner chose a real consumer for the next step:
babregen-slm, which calls the public functions of babregen in every session, and babregen
keeps records about itself.

- Recording: babregen 0.33.0 gets a recorder of the standard library that wraps the
  public names of the units and writes spans as OTLP JSON Lines, the file format that
  `live` reads. No package of OpenTelemetry is needed. babregen-slm 0.11.0 already writes
  this format with the standard library.
- Values: the recorder writes the type of an exception, and with an option the argument
  and the result of a call, cut to a fixed length. The file stays on the machine. A
  project that calls babregen holds source code and prose of its owner, so the values are
  off by default.
- Switch: recording is off. A key in `machine.toml` of babregen-slm turns it on for one
  clone on one machine.
- babregen-slm 0.16.0 reads its own file with `live`.

## 9. Results and acceptance criteria

| result | criterion | state at 0.32.0 |
| --- | --- | --- |
| one observation goes the whole way | on mathregen, an observation without an intent item becomes an intent item with an evaluation, `stale` names the unit, `run` regenerates it, and the accepted candidate passes the new evaluation, by commands only | section 12 reports the walk |
| a queue that a person works through | a failed scheduled run and a note of a person are listed by one command and settled by commands, and `babregen check` is clean after each step | built, pinned by evaluations |
| measures in the report of a study | the report has a section "Observations" that is computed from the records | planned for 0.34.0, the counts are in `observe list --format json` |

The measures of the report, from the keys of section 5.

- Records by status and by origin: scheduled run (`signal` begins with `run:`), spans,
  person.
- Days from `date` to `settled`.
- Promoted records by what they became: an intent item, an evaluation, a decision, a
  repair.
- False records: the dismissed records. A dismissed record is one from which nothing
  followed. The reason says why.
- Units that were regenerated after a promotion with a new intent item.

The measures count records. They do not show that the layer finds faults that the
durable evaluations miss. ADR 0003 found no such fault, and section 10 says what happens
when the time of use finds none either.

## 10. Stop rule

The reader of spans and the recorder are an experiment with an end.

- Time of use: eight weeks from the release of babregen-slm 0.16.0, and at least 20
  sessions of babregen-slm with recording on.
- The experiment goes on when at least one record that `live` wrote from spans was
  promoted to a new intent item that the scheduled run and the notes of persons had not
  produced, and when fewer than half of the records from spans were dismissed.
- Otherwise the layer is reduced to the scheduled run and the queue. `observe spans`, the
  recorder and `babregen-slm live` are removed in the next minor release, and this ADR
  records the numbers.

The scheduled run and the queue are not part of the experiment. The scheduled run is the
practice that the industry calls synthetic monitoring, with the difference that a failure
names an intent item. The queue is the place where a note of a person stays.

## 11. Releases

| release | content |
| --- | --- |
| babregen 0.32.0 | `observe run`, `list`, `promote`, `dismiss`. `add intent --observation`. Keys `signal`, `settled`, `reason`. `PROV16`. `next` names the queue. The page on production walks cases a and b |
| babregen-slm 0.15.0 | the page "Observations" and the step of section 7 |
| babregen 0.33.0 | `observe spans` (reads, groups, prints), the recorder of section 8. `read_spans`, `signals_of` and `statement_of` move from `babregen_slm.live` |
| babregen-slm 0.16.0 | recording of its own calls of babregen, `live` on its own file |
| babregen 0.34.0 | the section "Observations" in the report of a study |
| after the time of use | the stop rule of section 10, then the article |

Every release has the follow-ups of a babregen release: the examples tag, the pages of
babregen-slm and the pin of the article.

## 12. What was checked for 0.32.0

- The durable evaluations of the new unit `observe` (`tests/test_regen_eval_observe.py`)
  and of the writers (`WRT-13`), the check (`CHK-17`), the new keys (`SPC-11`) and
  `next` (`STA-4`).
- `make verify` on the branch: 2435 tests passed, 1 skipped, and the pages rendered.
  `babregen check` on the tool itself: 29 units, 0 errors, 0 warnings.
- The closed loop on a scratch copy of mathregen at the tag `babregen-v0.31.0`, by
  commands only, on 2026-12-19. It is no part of the test suite.
  - Case a: a build of mathregen with a fault in `nth_prime` was installed into a fresh
    environment. `observe run --python --write` reported 3 failed evaluations of
    `primes`, wrote one record each for `PRI-1` and `PRI-2` and ended with exit code 1.
    A second run wrote nothing. Both records were promoted with `commit:<sha>`. An
    interpreter without the package was refused with exit code 2.
  - Case b: `add evidence primes` without an intent item, about a caller that reads the
    message of the `ValueError`. `add decision`, a new evaluation and
    `add intent --observation` made it `PRI-4` and promoted the record. `stale` named
    `primes` with the added intent item, the added decision and the changed evaluation
    file, and `next` named `babregen run mathregen.primes`.
  - The gate: `babregen score` rejected a candidate with another wording of the message
    (10 passed, 1 failed) and accepted one that keeps it (11 passed). After the commit
    `stale` named no unit, and `check --strict` reported 0 errors and 0 warnings.
  - The regeneration: a first `babregen run primes` ended as `aborted` with `http_400`,
    because the server of LM Studio answered every request with `fetch failed`. After a
    reload of the model the run of babregen 0.32.0 with Qwen4-35B-A3B and seed 1 was
    accepted at the first attempt in 28 seconds. The bundle held `PRI-4`, the candidate
    raises its `ValueError` with the words that the item pins, and all 11 durable
    evaluations passed.

## 13. Deviations from the plan

- The plan put the place of the package into `origin`. A record names the version and no
  path. A path of one machine in a tracked file helps nobody and shows a home directory.
- The plan let the settling replace the `status` line. The decision `writers-only-append`
  forbids it, so `add evidence` writes no `status` line and settling appends.
- `became` may name a repair. The plan did not say what a failed scheduled run becomes.
- A signal is written once whatever the status of its record. The plan said once while
  the record is observed, which would bring a dismissed failure back every night.
- `judge.run_pytest` and `judge.evaluate` got the keyword `options`, so that the run can
  switch off the `pythonpath` setting of pytest.
- `add intent --observation` checks the day of the settlement before it appends the
  item. A first version appended the item and then refused the promotion.
- The walk of cases a and b is the page `docs/production.qmd`. The tutorials that use
  babregen-examples get their section when the examples have the tag of the release.

## 14. What is not built, and why

- A command that drafts an intent item from an observation. Rejected in ADR 0003,
  section 11: code cannot write an invariant from one call, and a model would read text
  of a consumer.
- A regeneration that an observation starts without a person (open decision 5 of ADR
  0003). An observation is no authority.
- Writing records from spans in babregen. It needs a judgement, and babregen asks no
  model.
- A command that settles a suggestion record. Rejecting a suggestion is still an appended
  line. The pattern of `observe dismiss` would fit and is outside this ADR.

## 15. Open decisions

1. The numbers of the stop rule (eight weeks, 20 sessions, one promotion, half
   dismissed). Recommended as written. They are set before the time of use starts.
2. Whether the recorder of section 8 lives in babregen or in babregen-slm. Recommended:
   babregen, because any consumer of a project can then write the format without the SDK.
3. Whether `observe run` reads the place of the package from inside the pytest process.
   Today it asks the interpreter before the run, and a `conftest.py` that changes the
   path can still put the source tree first. Recommended: leave it and say so, as the
   page does.
4. The exception as a log record in the conventions of OpenTelemetry (open decision 6 of
   ADR 0003). It is decided with `observe spans` in 0.33.0.

## Sources

1. Fowler, C.: Regenerative Software. O'Reilly, Early Release, chapter 5.
2. Fowler, C.: The Specification Is Not a Document, 2026-08-19.
   <https://chadfowler.com/regenerative-software/3mtgs36dnq22o/>
3. ADR 0003 of babregen, `docs/adr/0003-live-layer.md`, with its sources.
