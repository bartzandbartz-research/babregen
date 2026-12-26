# regen/ of babregen

babregen checks itself with the tool it ships (ADR 0001 of the predecessor spotregen, section 9;
the schema is in `docs/schema.qmd`). `make guard` runs `uv run babregen check` first, and
`make regen-eval` runs the durable evaluations (`pytest -m regen`).

## Units

26 units are recorded. A record is named by its file: `units/checks.toml` is
`babregen.checks`, and the module path follows from the name. Every unit has pace `slow`,
except `babregen.explain`, which is `medium`. The subpackage `babregen.review` has one record per
module that has durable evaluations (`review.formats`, `review.page`, `review.runs`,
`review.coding`, `review.gate`); its private modules (`_git`, `_assets`, the briefs), `vocab`
and the modules of `commands` have none, as `drivers` and `mutation` have none.

| Record | Unit | Durable evaluations | Unit tests |
|---|---|---|---|
| `units/spec.toml` | `babregen.spec`, the schema `FIELDS` and the loaders | `tests/test_regen_eval_spec.py`, `tests/test_fold.py` | `tests/test_spec.py`, `tests/test_locate.py` |
| `units/scan.toml` | `babregen.scan`, the static scan of consumers | `tests/test_regen_eval_scan.py` | `tests/test_scan.py` |
| `units/checks.toml` | `babregen.checks`, the static check | `tests/test_regen_eval_checks.py` | `tests/test_checks.py` |
| `units/context.toml` | `babregen.context`, the regeneration bundle | `tests/test_regen_eval_context.py` | `tests/test_context.py` |
| `units/events.toml` | `babregen.events`, the events of a run: one line for each step in `events.jsonl` | `tests/test_regen_eval_events.py` | `tests/test_trace_cli.py` |
| `units/graph.toml` | `babregen.graph`, the record graph: the nodes behind a bundle, their hashes, the stale units | `tests/test_regen_eval_graph.py` | `tests/test_graph_cli.py` |
| `units/reports.toml` | `babregen.reports`, the deletion test | `tests/test_regen_eval_reports.py` | `tests/test_reports.py` |
| `units/measures.toml` | `babregen.measures`, intent coverage and specification size | `tests/test_regen_eval_measures.py` | `tests/test_measures.py` |
| `units/judge.toml` | `babregen.judge`, the acceptance rule `accept/2` and `run.toml` | `tests/test_regen_eval_judge.py` | `tests/test_judge.py` |
| `units/write.toml` | `babregen.write`, the commands that write a record | `tests/test_regen_eval_write.py` | `tests/test_write.py` |
| `units/schema.toml` | `babregen.schema`, the JSON Schema derived from `FIELDS` | `tests/test_regen_eval_schema.py` | none |
| `units/explain.toml` | `babregen.explain`, the texts of `explain` and `example` | `tests/test_regen_eval_explain.py` | none |
| `units/jsonout.toml` | `babregen.jsonout`, the JSON documents of `check --format json` | `tests/test_regen_eval_jsonout.py` | none |
| `units/cli.toml` | `babregen.cli`, the command line | `tests/test_regen_eval_cli.py` | `tests/test_cli.py` |
| `units/_tools.toml` | `babregen._tools`, the early failures of the commands | `tests/test_regen_eval__tools.py` | `tests/test_local.py` |
| `units/review.formats.toml` | `babregen.review.formats`, the file formats of the two human steps | `tests/test_regen_eval_review_formats.py` | none |
| `units/review.page.toml` | `babregen.review.page`, the offline page engine | `tests/test_regen_eval_review_page.py` | none |
| `units/review.runs.toml` | `babregen.review.runs`, the reader of a run directory | `tests/test_regen_eval_review_runs.py` | none |
| `units/review.coding.toml` | `babregen.review.coding`, the coding of failures | `tests/test_regen_eval_review_coding.py`, `tests/test_regen_eval_review_coding_cli.py` | none |
| `units/review.gate.toml` | `babregen.review.gate`, the gate on surviving mutants | `tests/test_regen_eval_review_gate.py`, `tests/test_regen_eval_review_gate_check.py`, `tests/test_regen_eval_review_gate_git.py` | `tests/test_cli_gate.py` |
| `units/_git.toml` | `babregen._git`, the one function that starts git and its time limits | `tests/test_regen_eval__git.py` | none |
| `units/figures.toml` | `babregen.figures`, bar charts of counts as SVG and as PDF | `tests/test_regen_eval_figures.py` | none |
| `units/redraft.toml` | `babregen.redraft`, the draft of `unit` against the unit record of a commit | `tests/test_regen_eval_redraft.py` | `tests/test_redraft.py` |
| `units/study.toml` | `babregen.study`, the reader of a study directory and the writer of its report | `tests/test_regen_eval_study.py` | none |
| `units/studyfacts.toml` | `babregen.studyfacts`, the facts of a study, counted against its plan | `tests/test_regen_eval_studyfacts.py` | none |
| `units/studyplan.toml` | `babregen.studyplan`, the tracked file of a study, `regen/ui.toml` | `tests/test_regen_eval_studyplan.py` | none |

`babregen check --measures` shows that every intent item of every unit is covered.

**Narrowing `depends_on`.** An entry is narrowed to `module.name` only when the unit
touches nothing else of that module, and a generator that gets the bundle alone must see the
contract of every type whose attributes the unit reads, through its arguments and through
the objects those return, not only through the names it imports. So a type is listed
wherever the unit reads its fields (`babregen.spec.Unit`, `babregen.spec.IntentItem`,
`babregen.spec.Consumer`, `babregen.spec.Decision`, `babregen.checks.Finding`), and the
whole module is listed only where the unit reads so much of it that naming the parts would
be the module. `babregen.spec` is a whole-module entry in `checks`, `context`, `scan`,
`judge`, `write` and `cli`; `reports`, `measures`, `jsonout`, `explain` and `schema` narrow
it, and `reports` and `measures` have listed the data types they read since 0.1.0 (their
bundles left a rebuild to guess the fields). The bundle shows a narrowed entry as
`from <module>: <name>` and a whole module under its dotted name, so that a rebuild writes
the import it needs. `babregen check` reports an entry that the module does not import
(`COMPACT04`), so a type that a unit reads only through an attribute is also imported, for
an annotation. `tests/test_records_of_the_units.py` pins the types of `reports`,
`measures` and `jsonout`.

## Architecture

`architecture.toml` is the compilation target: `[allowed]` lists, for every module of the
package, the modules it may import, and it matches the imports exactly (`COMPILE02` for an
import that is not listed, `COMPACT02` for an edge that nothing uses). `spec` imports
nothing; `scan` builds on `spec`; `checks`, `context`, `measures`, `write`, `explain`,
`jsonout`, `schema` and `reports` build on `spec` and, where they need it, on `scan` and
`checks` (`checks` hashes the bundle of `context` to compare it with archived runs); `judge`
judges a candidate and `mutation` runs pytest through it; only `cli` imports `mutation` and
the drivers, inside the `run` command, and every other command is a module of `commands`;
the subpackage `review` builds on `spec`, `judge` and `_tools` and only the commands `coding` and
`gate` import it.
No import cycle is accepted. `[pace]` holds the verification policy of each pace.

## Decisions

28 decision records, all active.

| Record | What it records |
|---|---|
| `regen-tool-babregen` | the tool is a released package (ADR 0001 of the predecessor spotregen) |
| `intent-follows-fowler` | an intent item has scope, invariant and reason |
| `runs-bind-to-hashes` | an archived run is bound to the hashes of the bundle and the module it judged |
| `one-acceptance-rule` | one acceptance rule, implemented once in `judge` (as `accept/1` until 0.16) |
| `judge-forms-the-counts` | the judge forms the counts from a record of the runner; it is no sandbox |
| `acceptance-counts-skips` | `accept/2` does not accept a skipped evaluation, and a unit declares the tools its evaluations require |
| `pilot-gaps-0.13` | the four gaps of `context` and `scan` that spotregen found in 0.12 and closed in 0.13; babregen keeps the rules |
| `prose-is-folded` | a prose field is folded when it is loaded |
| `writers-only-append` | the writers only create a file or append one block, and take their prose as options |
| `tools-provenance`, `reports-provenance`, `measures-provenance` | the provenance of three units, written by hand by the maintainer |
| `jsonout-provenance` | the provenance of `jsonout`: a draft by an agent whose `approved_by` the maintainer sets |
| `study-protocol` | the protocol of the study on 0.1.0: five units, one generator, one human rater; the freeze is the release tag |
| `review-pages` | the two human steps are the command groups `coding` and `gate` with offline pages and numbered file formats; a draft by an agent whose `approved_by` the maintainer sets |
| `browser-interface`, `interface-moves-to-babregen-slm` | superseded by `one-page-is-a-second-view` |
| `one-page-is-a-second-view` | `babregen page` shows the walk on a page that babregen serves on this machine; a draft by an agent whose `approved_by` the maintainer sets |
| `bundle-names-keys` | the bundle and the prompts call every object by one name |
| `cite-edits-one-line` | `add decision --cite` may add one id to the one-line list `decisions` of the architecture |
| `git-has-one-starter`, `git-calls-have-a-time-limit` | babregen starts git in one function of `_git`, with a time limit |
| `study-report`, `report-checks-the-archive`, `report-shares-the-study-rules` | `babregen report` reads a study directory, recomputes the hashes of the archive and counts with the rules of `studyfacts` |
| `drafts-are-compared-in-the-report` | the tool compares the draft of a unit record with the record |
| `one-step-coding` | the coding of the rejected runs: one page, one question for each cause, planted suggestions |
| `coding-page-rows`, `report-shows-both-answers`, `coding-report-compares-the-proposal` | superseded by `one-step-coding` |
| `suggestions-are-accepted-by-a-person` | a suggested intent item is a record of its own outside the bundle, and only a person makes it an intent item |

## Runs

`runs/` holds the runs that `babregen run`, `babregen score` and `babregen mutate`
archive. It does not exist in this tree: the runs of spotregen 0.15.0 stay in the spotregen
repository (tag `v0.15.0`) and those of the studies of babregen on branches (`archive/v1`).
A `run.toml` binds its verdict to the bundle and module it judged, so `babregen check`
reports `PROV08` and `PROV09`, both warnings, for a unit whose bundle or module has changed
since the run. Nothing acknowledges an old run, and `babregen check --strict` then exits 1
after every edit; for that reason an archive does not belong in a tree that a strict guard
checks (see the section `check` of `docs/commands.qmd`).
