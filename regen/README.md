# regen/ of babregen

babregen checks itself with the tool it ships (spotregen ADR 0001, section 9; the schema is in
`docs/schema.qmd`). `make guard` runs `uv run babregen check` first, and `make regen-eval`
runs the durable evaluations (`pytest -m regen`).

## Units

Four units are recorded, the units of the study. A record is named by its file:
`units/checks.toml` is `babregen.checks`, and the module path follows from the name.

| Record | Unit | Durable evaluations |
|---|---|---|
| `units/checks.toml` | `babregen.checks`, the static check | `tests/test_regen_eval_checks.py` |
| `units/context.toml` | `babregen.context`, the regeneration bundle | `tests/test_regen_eval_context.py` |
| `units/scan.toml` | `babregen.scan`, the static scan of consumers | `tests/test_regen_eval_scan.py` |
| `units/judge.toml` | `babregen.judge`, the acceptance rule `accept/1` and `run.toml` | `tests/test_regen_eval_judge.py` |

`babregen measures` shows that every intent item of the four units is covered.

**Narrowing `depends_on`.** An entry is narrowed to `module.name` only when the unit
touches nothing else of that module, also not through attributes of the objects it
receives. A module of data types stays whole: `babregen.spec` is a whole-module entry in
all four units, because they read the fields of `Architecture`, `IntentItem`, `Consumer`
and `Alternative` through attributes, and a generator that saw only the imported names
would have to guess those fields. `babregen.scan.*` and `babregen.context.*` are narrowed.

## Architecture

`architecture.toml` is the compilation target: `[allowed]` lists, for every module of the
package, the modules it may import, and it matches the imports exactly (`COMPILE02` for an
import that is not listed, `COMPACT02` for an edge that nothing uses). `spec` imports
nothing; `scan` builds on `spec`; `checks`, `context`, `measures`, `scaffold` and
`reports` build on `spec` and `scan`; `judge` judges a candidate and `mutation` runs
pytest through it; only `cli` imports the drivers, inside the `local` command. No import
cycle is accepted. `[pace]` holds the verification policy of each pace.

## Decisions

| Record | Status | What it records |
|---|---|---|
| `regen-tool-babregen` | active | the tool is a released package (spotregen ADR 0001) |
| `intent-follows-fowler` | active | an intent item has scope, invariant and reason |
| `runs-bind-to-hashes` | active | an archived run is bound to the hashes of the bundle and the module it judged |
| `one-acceptance-rule` | active | one acceptance rule, `accept/1`, implemented once in `judge` |
| `pilot-gaps-0.13` | active | the four gaps of `context` and `scan` that are closed before the rerun |
| `pilot-protocol` | superseded | the protocol of the pilot on 0.12.0; the protocol of the rerun replaces it |
| `rerun-protocol` | superseded | the protocol of the rerun on 0.13: freeze, units, controls, mutation analysis, generators, options, outcome and analysis; the ladder protocol replaces it |
| `ladder-protocol` | active | the protocol of the ladder study on 0.15: three boring units with characterisation tests and `context` as a bridge, one generator, a blind gate with seeded wrong proposals |
| `tools-provenance`, `reports-provenance`, `measures-provenance` | active | the provenance of the three new units, written by hand by the maintainer |

## Runs

`runs/` holds the runs that `babregen local`, `babregen score` and `babregen mutate`
archive. It does not exist in 0.0.1: the archived runs of spotregen 0.15.0 stay in the
spotregen repository (tag `v0.15.0`) as evidence. A `run.toml` binds its verdict to the
bundle and module it judged, so `babregen check` reports `PROV08` and `PROV09` for a unit
whose bundle or module has changed since the run.
