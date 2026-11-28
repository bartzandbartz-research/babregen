# babregen

Tooling for **Regenerative Software** in the sense of Chad Fowler: code is
disposable, the knowledge around it is the asset. A module is safely replaceable
when it can be deleted and rebuilt from knowledge that lives outside its
implementation. `babregen` reads that knowledge from a tracked `regen/` tree and
checks it against the source tree.

* Standard library only: zero runtime dependencies, Python 3.13 or later.
* It never imports the modules it describes; it reads the source with `ast`.
* A deterministic static check (`babregen check`) for `make guard`, plus reports
  (`deletion-test`, `context`, `compact`), writers that create or append a record without
  rewriting it (`new-unit`, `new-decision`, `add-intent`, `add-consumer`), `explain` and
  `example` that teach the format, three measures (`measures` for the
  pace, the intent coverage and the specification size of every unit, `mutate` for the
  mutation score of one unit), `score` to judge a candidate module by the acceptance rule
  `accept/1`, and one non-deterministic driver (`local`) that regenerates a unit with a
  local model from a clean working tree and archives the run under `regen/runs/`.

## The seven primitives

The tool presents Fowler's seven primitives. Each has a record artefact, a family of check
IDs named after it, and a command that a reader can run. A test reads the IDs from the
table of checks, so this table cannot go stale.

| primitive | record artefact | IDs | command |
|:--|:--|:--|:--|
| intent | `[[intent]]` of `regen/units/<stem>.toml` | `INTENT01`–`INTENT02` | `context` (section Intent) |
| compilation | `regen/architecture.toml`; unit `public` and `depends_on` | `COMPILE01`–`COMPILE08` | `check` |
| evaluation | evaluation files; unit `evaluations`, item `evaluations` | `EVAL01`–`EVAL05` | `mutate`, `score` |
| provenance | `regen/decisions/<id>.toml`; `regen/runs/*/run.toml` | `PROV01`–`PROV10` | `context` (section Provenance), `check` |
| pace | unit `pace`; `[pace]` of `architecture.toml` | `PACE01`–`PACE04` | `measures` (column pace), `context` (the policy of the pace) |
| deletion | `[[consumers]]` of a unit | `DELETE01`–`DELETE03` | `deletion-test`, `score`, `local` |
| compaction | `known_cycles`; decision `status` | `COMPACT01`–`COMPACT07` | `compact` |

## Install

```bash
uv add --dev babregen
```

## Use

```bash
babregen check [--strict] [--format json]  # the static check: exit 1 on errors
babregen deletion-test UNIT          # blast radius and knowledge gaps
babregen context UNIT [-o FILE]      # regeneration bundle, no bodies
babregen compact                     # compaction candidates
babregen measures                    # pace, intent coverage and specification size
babregen mutate UNIT [--out FILE]    # mutation score: planted mutants
babregen new-unit MODULE --pace P [--dry-run]
babregen new-decision ID --title T --driver T --decision T --approved-by NAME [--dry-run]
babregen add-intent UNIT --scope T --invariant T --reason T [--evaluation NAME]... [--dry-run]
babregen add-consumer UNIT REF [--kind K] [--note T] [--dry-run]
babregen explain ID                  # what a check means: a wrong and a right fragment, the fix
babregen example KIND                # one complete, commented record of a kind
babregen schema KIND [-o FILE]       # JSON Schema of architecture, unit or decision, for editors
babregen score UNIT FILE [--base REV] # judge a candidate module: evaluations, unit tests, dependents
babregen local UNIT --model M --model-sha256 HEX --context-length N --protocol ID [...]
                                      # regenerate with a local LM Studio model
```

`--root DIR` selects the repository (default: search upwards for
`regen/architecture.toml`); `python -m babregen` works as well. A repository
carries:

* `regen/architecture.toml`: the compilation target (allowed imports, accepted
  cycles, pace policy, conventions, scan directories).
* `regen/units/<stem>.toml`: one regenerable unit with intent, evaluations and
  consumers. The unit is `<package>.<stem>` and the module path follows from the name.
* `regen/decisions/<id>.toml`: provenance records.

A command that writes a record only creates a file or appends one complete block; it never
rewrites existing text, checks the result with the strict loader first, prompts for nothing and
has `--dry-run`. Every command, with one example each, is on the page
[docs/commands.qmd](docs/commands.qmd).

The loaders are strict: a key outside the schema stops the tool with exit code 2.
The schema, the prose folding and the stability contract are described in
[docs/schema.qmd](docs/schema.qmd#sec-stability).

The schema, the check IDs and the tutorials are in the documentation,
<https://advm1.gm.fh-koeln.de/~bartz/babregen/>. A minimal repository for trying
it out is built by `babregen.make_sample_repo`.

## Develop

```bash
make sync && make test-fast     # environment and fast tests
make verify                     # guard + lint + test + doc, the pre-release verification
```

See [CONTRIBUTING.md](CONTRIBUTING.md) and [RELEASING.md](RELEASING.md). The design
is recorded in [ADR 0001](docs/adr/0001-babregen-package.md) and, for what it
carries over, in the ADRs of spotregen 0.15.0
(<https://git-ce.rwth-aachen.de/thomas.bartz-beielstein/spotregen/-/tree/v0.15.0/docs/adr>); [QUICKSTART.md](QUICKSTART.md) walks
through an example on the sample repository.

## License

AGPL-3.0-or-later.
