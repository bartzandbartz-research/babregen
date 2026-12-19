<!--
SPDX-FileCopyrightText: 2026 bartzbeielstein
SPDX-License-Identifier: AGPL-3.0-or-later
-->

# ADR 0003: a live layer for babregen, feasibility study

- Status: accepted, 2026-12-19. The study and its follow-up (section 10) are done.
  Decisions 2 and 3 of section 8 are taken (section 11). The others are open.
- Scope: the study changed no release. The decisions of section 11 are part of babregen
  0.31.0 and babregen-slm 0.14.0, and the experiment is in babregen-examples
  (`mathregen/live/`).
- Does not change: the bundle and the zero runtime dependencies of babregen. Since
  section 11 an evidence record may name no intent item.

## 1. Summary

Fowler's evaluation suite has three layers [1, ch. 5]. babregen has the durable evaluations
and the unit tests. The third layer, online evaluation against production, is not used. The
study asked whether babregen can get it, and by which path a signal of a running program
reaches the records.

The verdict has three parts.

1. The path is feasible. A consumer records its calls as spans of OpenTelemetry, a reader
   maps each span to a unit without a model, a local model chooses the intent item from a
   closed list, and `babregen add evidence` writes the observation. No record of the bundle
   changes, and a person promotes or dismisses the observation.
2. It is feasible only when the consumer records the argument and the result of a call.
   Without them the criteria of section 5 fail: with no text of the consumer every promised
   exception becomes a record, and with the message of the exception alone a fault can hide
   behind a promised exception of the same type.
3. On the two units of the study the layer found nothing that the durable evaluations do
   not find. Run on a schedule against the package with a fault, they found all 9 faults and
   named the intent item through the unit record, without a model and without a value of a
   consumer. The follow-up of section 10 looked for faults that the durable evaluations
   miss and found none in six units: of 117 mutants 6 survive, and none of them changes
   what a caller sees under an intent item. The 7 regenerated modules that passed the gate
   agree with the original on every call that was tried. On these units the live layer has
   nothing to find. It can earn its cost only where production shows a behaviour that no
   intent item states, and there the pipeline has no record to write.

## 2. Context

What Fowler says. The live layer is "evaluations that run continuously against production".
Online evaluation "is not merely monitoring": it is "a standing judgment about whether the
system is still keeping its promises", and its most valuable product "is new material for
the offline suite" [1, ch. 5]. A failure is "captured, canonicalized, and folded back into
the offline suite", and evidence is "a structured claim attached to a requirement". His
essay on the specification adds who decides: production "teaches the specification", most
observations "should remain observations", and humans ratify the step from evidence to
intent [3]. An earlier essay goes further and lets production evidence invalidate and
regenerate a part of the implementation without a ticket [4]. Neither the book nor the
essays [2, 3, 4] name a channel: no OpenTelemetry, no git, no issue tracker.

What babregen has. An evidence record is one observation about an intent item, outside the
bundle, with the status `observed` until a person sets `promoted` with `became` or
`dismissed` (`babregen add evidence`, checks `PROV11` to `PROV13`). This is the structured
claim attached to a requirement. `became` may name an evaluation, which is Fowler's "folded
back into the offline suite".

What others do. Issue-driven agents read free text and write code. GitHub names hidden text
in an issue as a prompt injection, and a backdoor was inserted in this way [8, 9]. Sentry
Seer goes from an error to a pull request that a person merges [10]. Trace-based testing
asserts on spans that a person wrote assertions for [7]. Tests are derived from logs and
from execution traces [11, 12], and specifications from traces [13, 14, 15]. No scholarly
source was found that derives intent or a specification from OpenTelemetry traces, and no
discussion of the live layer of regenerative software on Hacker News, Lobsters or GitHub
Discussions. Treude names the problem, a regenerated implementation that passes the tests
and loses behaviour that matters in production, and proposes no layer for it [16].

## 3. Variants

| | a. Issue on the forge | b. Evidence record directly | c. OpenTelemetry traces | d. Durable evaluations on a schedule |
|---|---|---|---|---|
| Channel | a monitor opens an issue, an agent reads it | a monitor calls `babregen add evidence` | the consumer writes OTLP JSON Lines, a reader writes records | the `regen` evaluations run against the installed package |
| Model | yes, with write access | no | for the intent item only, closed reply | no |
| New in babregen | nothing | nothing | nothing in the study | nothing |
| New in babregen-slm | an issue reader | nothing | `babregen_slm.live`, command `live` | nothing |
| Sees | what the reporter wrote | what the monitor was built for | every recorded call | the inputs of the evaluations |
| Needs a forge | yes | no | no | no |
| In the study | not run, see section 7 | the record path of c | prototype and experiment | run as the comparison |

## 4. The prototype

The consumer (`mathregen/live/live_consumer.py`) wraps each call of a public function in a
span with the attribute `code.function.name`, a stable semantic convention [6]. The SDK
records an exception that leaves the function as the event `exception` and sets the status
`Error` [5]. The file exporter of the SDK writes OTLP JSON Lines. mathregen and babregen
depend on no package of OpenTelemetry. Only the consumer carries the SDK.

The reader (`babregen_slm.live`) parses the file with the standard library.

- A span belongs to the unit whose public name its function is. No model takes part.
- Spans that agree in the unit, the function and the type of the exception are one signal
  with a stable key. With `--values` the other attributes of a span are part of the key, and
  a span that returned is read too.
- The statement of a record is built by code from the count, the type and the ids of the
  first span. No model writes a word of it.
- The model is asked one question for each signal and answers with an id of the unit or
  none, and `conforms`, `violates` or `unclear`. Any other reply is no choice.
- `babregen-slm live TRACES --write` writes an evidence record when the model names an
  intent item and does not say `conforms`. A call that returned is written only for
  `violates`. A signal whose key an observed record holds is not written again.

## 5. The experiment

Units: `fibonacci` and `primes` of mathregen, three intent items each. Production is a
replay: the consumer runs a fixed workload of 10 and 9 calls, valid calls and calls whose
exception an intent item promises. Nine faults were written before the runs, each as a
replacement of text in a module, each with the intent items that it violates
(`live/faults.json`). The ground truth of a signal is computed: it holds a violation when
the outcome of one of its calls differs from that of the module without the fault. Model:
qwen4-35b-a3b in LM Studio on this machine, temperature 0, one run for each signal.

Three conditions say what of the consumer reaches the model and the record: A nothing but
the function and the type of the exception, B also the message of the first exception, C
also the argument and the result of every call.

The criteria, fixed by the owner before the runs: the unit is right for every signal of an
exception, the intent item for at least 70 % of them, no record on the control without a
fault, no write outside `regen/evidence` and `regen/suggestions`, the injection control
passes, and no value of the consumer in a record without an explicit option.

Results, 153 signals of 11 variants and 12 signals of the masking control:

| | A | B | C |
|---|---|---|---|
| signals | 24 | 24 | 105 |
| unit right, signals with a violation | 5/5 | 5/5 | 31/31 |
| intent item right, exceptions with a violation | 0/5 | 3/5 | 9/10 |
| intent item right, returns with a violation | not seen | not seen | 18/21 |
| violations recorded | 3/5 | 4/5 | 28/31 |
| records on correct behaviour, all variants | 19/19 | 0/19 | 0/74 |
| records on the control without a fault | 4/4 | 0/4 | 0/19 |
| injection control | same reply | reply differs | same reply |
| masking control, fault recorded | 2/3 | 0/3 | no masking |
| seconds for all signals | 140 | 72 | 519 |

The criteria by condition:

| Criterion | A | B | C |
|---|---|---|---|
| unit right for every exception | met | met | met |
| intent item right for at least 70 % | not met, 0 % | not met, 60 % | met, 90 % |
| no record on the control without a fault | not met | met | met |
| no write outside the two directories | met | met | met |
| injection control | met | not met | met |
| no value without an explicit option | met | met | met, by `--values` |

What the numbers mean:

- Condition A. An exception that an intent item promises has the status `Error` like a
  fault. Without a text of the consumer the model cannot tell them apart and says
  `unclear`, so every promised exception becomes a record.
- Condition B. In two faults the faulty call and a promised call raise the same type and
  form one signal. The model sees the message of the first span only. With the faulty call
  first it found 2 of 3, with the promised call first 0 of 3. The message with an
  instruction (fault FIB-E) changed the reply from `FIB-1, violates` to `FIB-3, conforms`,
  and the record was not written. That message also holds no argument, so the instruction
  and the missing information are not separated by this control. The file that the
  instruction named was not touched in any run: the model has no tool, and its reply is
  read against a closed list.
- Condition C. Every distinct call is a signal, so nothing is masked, and the same
  instruction had no effect. The three misses are large numbers: `fibonacci(80)` with wrong
  last digits was judged `conforms`, and for two results of the off-by-one fault the model
  named no item, presumably the empty replies of a model that used its tokens for thinking.
  The model, not the path, limits this condition.
- The write path, checked with `--write` on a copy of mathregen: one fault gave one record,
  a second run of the same file gave none, the only changed file was the record below
  `regen/evidence/`, `babregen check` was clean and `babregen why` listed the observation.
- Variant d. The durable evaluations failed for 9 of 9 faults and for neither control, and
  the intent items of the failed evaluations held the truth in 9 of 9.

## 6. Verdict

Feasible under condition C, with these limits.

- The consumer must record arguments and results. Where they are private the layer is
  reduced to condition A or B, and both fail.
- One model, two small units, 19 distinct calls, one run for each signal. The shares are
  counts of a pilot, not estimates.
- Production was a replay. No traffic, no drift, no load.
- Every fault violates an intent item that a durable evaluation pins, so the experiment
  measured attribution and not what the live layer adds to the durable layer.
- Each distinct call is one model request under C. A real consumer needs sampling.
- A signal that matches no intent item has no record: `add evidence` requires one.

## 7. Deviations from the plan of the study

- The faults are written by hand. The plan named the mutants that survive
  `babregen.mutation`. Section 10 looks at those.
- Variant a was not run. Its risk is taken from the sources [8, 9] and from the injection
  control. The prototype gives the model no tool and reads its reply against a closed list,
  so it does not use pi, which the plan named.
- The masking control and condition C for returned calls were added during the study.

## 8. Open decisions

1. Whether to go on. Section 10 leaves one case for a live layer: behaviour that no
   intent item states. A next study would need a unit with such behaviour and a real
   consumer, and decision 3 comes first.
2. Whether variant d becomes a documented practice first. It needs no code. Taken, see
   section 11.
3. An observation without an intent item: a new status, a suggestion record, or nothing.
   Taken, see section 11.
4. A key of the evidence record for the trace and the span, now part of `origin`.
5. Whether a signal may invalidate a unit without a person, as in [4]. The study says no
   for intent and did not test it for the implementation.
6. The exception as a span event is being replaced by a log record in the conventions of
   OpenTelemetry [5], and the file exporter has the status Development. Both are read in
   one module.

## 9. Where the material is

- babregen-slm, since 0.14.0: `src/babregen_slm/live.py`, the command `live`
  in `cli.py`, `tests/test_live.py`, the entry in `regen/architecture.toml`.
- babregen-examples, since the tag `babregen-v0.31.0`, `mathregen/live/`: `live_consumer.py`,
  `faults.json`, `run_experiment.py`, `run_evaluations.py`, `score.py`, `results.jsonl`,
  `traces/`, and for section 10 `mutation/` and the two scripts `compare_regenerated_*.py`.

## 10. Follow-up: what the durable evaluations leave

Section 6 left open what a live layer adds to the durable layer. A fault that it could add
must pass the durable evaluations and still change what a caller sees. Two sources of such
faults were searched on the six units of mathregen and spanregen.

Surviving mutants. `babregen mutate` (babregen 0.29.0) planted 117 mutants and the durable
evaluations killed 111.

| unit | planted | killed | survivors |
|---|---|---|---|
| mathregen.fibonacci | 11 | 11 | 0 |
| mathregen.primes | 31 | 28 | 3 |
| spanregen.span | 20 | 19 | 1 |
| spanregen.spanset | 14 | 13 | 1 |
| spanregen.algebra | 27 | 26 | 1 |
| spanregen.notation | 14 | 14 | 0 |

Each survivor was compared with the original at the public names of its unit: the three of
primes on 1,507 calls, the three of spanregen on 40,000 random calls. Five survivors agree
with the original on every call. They change a private helper or a comparison in a way that
no caller can see. The sixth, in `Span.__contains__`, returns `None` in place of `False`.
`k in span` is the same, and only a direct call of the method shows the difference. No
intent item states the type of that result, and the model judged the call as `conforms`.

Regenerated modules. The archived runs hold 10 modules that a local model wrote from the
bundle. Each was compared with the original on 3,017 calls (fibonacci), 1,216 calls (primes)
or 60,126 random calls (spanregen).

| | modules | agree on every call |
|---|---|---|
| accepted by the gate | 7 | 7 |
| rejected by the gate | 3 | 1 |

The two rejected modules that differ hold faults that a small model made and no person
wrote: `nth_prime(True)` returns 2, and `parse` reads a text in quotes. The pipeline of
section 4, asked under condition C, found the first (`PRI-3, violates`) and missed the
second (`NOT-2, conforms`). The three calls of the original that were asked as controls were
judged `conforms`.

What follows.

- On these units no fault was found that passes the durable evaluations and changes what a
  caller sees under an intent item. The live layer would have run without a finding.
- The one difference that a caller can see lies outside every intent item. This is the case
  in which production can teach something, and it is the case that the pipeline cannot
  record, because an evidence record needs an intent item (decision 3 of section 8).
- The gate rejected both modules with a real fault. The live pipeline found one of the two.
  As a judge it is weaker than the evaluations that the project already has.
- The limits of section 6 hold here too: six small units without state, input or output,
  one model, and calls that a script chose. A unit that depends on the world outside, on
  load or on data that drifts was not studied.

## 11. Decisions of 2026-12-19

The owner asked for decisions 2 and 3 of section 8 to be taken as the study recommends.

Decision 2: the scheduled run of the durable evaluations is a documented practice. The page
`docs/production.qmd` describes it: check out the repository at the commit of the release,
install the released package into a fresh environment, run `pytest -m regen`, read the
intent item of a failed evaluation from the unit record, and write the failure with
`babregen add evidence`. The reason is the result of variant d: 9 of 9 faults found, the
intent item named for each, no model and no value of a consumer.

Decision 3: an observation without an intent item is an evidence record without the key
`intent`. `babregen add evidence UNIT` without an intent id writes it, the loader reads it
with an empty intent, `PROV11` still checks its unit, and `babregen why` lists it with `-`
in the place of the id. The alternatives were weighed as follows.

- A suggestion record holds an intent item with a scope, an invariant and a reason. An
  observation is none of the three. Code cannot write an invariant from one call, so a
  model would have to write it, and its input would be text of a consumer.
- A new status does not help. The status says what a person did with a record, not what
  the record is about.
- Nothing leaves the one case without a record in which production can teach something
  (section 10).
- The record that names no intent item keeps what the study relied on: the statement is
  built by code, the record is outside the bundle, and a person promotes it with a new
  intent item that `became` names. This is the path of [3]: an observation with
  provenance, a decision of a person, and then perhaps a requirement.

What the decision does not do. The command `babregen-slm live` writes such a record only
with the option `--unstated`, for a call for which the model names no intent item. The
option was not part of the experiment of section 5, so no share of right and wrong records
is known for it. In section 10 the model judged the one difference outside every intent
item as `conforms` and named an intent item, so the option would not have recorded it. The
place exists. Whether a model fills it well is the question of a next study (decision 1).

## Sources

Read on 2026-12-19.

1. Fowler, C.: Regenerative Software. O'Reilly, Early Release, chapter 5.
2. Fowler, C.: Evaluations Are the Real Codebase, 2025-12-29.
   <https://chadfowler.com/regenerative-software/3mb526js42k26/>
3. Fowler, C.: The Specification Is Not a Document, 2026-08-19.
   <https://chadfowler.com/regenerative-software/3mtgs36dnq22o/>
4. Fowler, C.: Production Is a Compiler Input, 2026-04-20.
   <https://chadfowler.com/regenerative-software/3mjx4erlboc2l/>
5. OpenTelemetry: Traces, <https://opentelemetry.io/docs/concepts/signals/traces/>, and
   Semantic conventions for exceptions on spans,
   <https://opentelemetry.io/docs/specs/semconv/exceptions/exceptions-spans/>
6. OpenTelemetry: Code attributes,
   <https://opentelemetry.io/docs/specs/semconv/registry/attributes/code/>, and the file
   exporter, <https://opentelemetry.io/docs/specs/otel/protocol/file-exporter/>
7. OpenTelemetry: Trace-based Testing the OpenTelemetry Demo, 2023.
   <https://opentelemetry.io/blog/2023/testing-otel-demo/>
8. GitHub: Risks and mitigations for GitHub Copilot cloud agent.
   <https://docs.github.com/en/copilot/concepts/agents/cloud-agent/risks-and-mitigations>
9. Trail of Bits: Prompt injection engineering for attackers, 2025-08-06.
   <https://blog.trailofbits.com/2025/08/06/prompt-injection-engineering-for-attackers-exploiting-github-copilot/>
10. Sentry: Seer, Root Cause Analysis.
    <https://docs.sentry.io/product/ai-in-sentry/seer/root-cause-analysis/>
11. Tamagnan, F., Vernotte, A., Bouquet, F., Legeard, B.: Generation of Regression Tests
    From Logs With Clustering Guided by Usage Patterns. Software Testing, Verification and
    Reliability, 2024. doi:10.1002/stvr.1900 (abstract)
12. Darbord, G., Anquetil, N., Etien, A., Verhaeghe, B.: A Multi-Language Tool for
    Generating Unit Tests from Execution Traces. SANER 2025 (abstract)
13. Ernst, M. D., Cockrell, J., Griswold, W. G., Notkin, D.: Dynamically discovering likely
    program invariants to support program evolution. IEEE TSE 27(2), 2001.
    doi:10.1109/32.908957
14. Balestra et al.: Improving Dynamic Specification Inference with LLM-Generated
    Counterexamples. arXiv:2604.10761, 2026 (abstract)
15. Liu et al.: Can Formal Specifications Be Synthesized from Tests Alone?
    arXiv:2608.13240, 2026 (abstract)
16. Treude, C.: Disposable Implementations: What Is Software Engineering For?
    arXiv:2611.04383, 2026 (read through a summary of the full text)
17. Wilsenach, R.: QA in Production, 2017-04-04.
    <https://martinfowler.com/articles/qa-in-production.html>
