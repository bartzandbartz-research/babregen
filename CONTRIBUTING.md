# Contributing to babregen

## Setup

Python 3.13 or later and `uv` are required. Always run tooling through `uv run`.

```bash
git clone git@gitlab.git.nrw:thomas.bartz-beielstein/babregen.git
cd babregen
make sync            # uv lock + uv sync --group dev
make test-fast       # tests without the slow end-to-end tests
```

## Rules

* The runtime dependency list stays empty (standard library only). `make guard`
  fails otherwise. Development tools go into `[dependency-groups] dev` with lower
  bounds only, never an upper cap.
* The tool never imports the modules it describes.
* The behaviour-stability contract (ADR 0001, decision 10: the check IDs and levels,
  the line format and the summary lines, the exit codes, the schema, the rule
  `accept/1`, the Markdown of `deletion-test` and `measures`, the bytes of the context
  bundle) is pinned by tests. Change it only deliberately, with a `!` commit and a
  CHANGELOG entry.
* Every new file carries the SPDX header (`uv run reuse lint` must pass).
* Public symbols carry Google-style docstrings with a live `{python}` Examples
  block on `make_sample_repo`, and appear in `_quarto.yml`
  (`docs/check_api_coverage.py` enforces this).
* The documentation names only what the tree has: `tests/test_docs.py` compares the table of
  the seven primitives in `README.md` and `docs/schema.qmd` with `checks.CHECKS`, checks
  every command, option and check ID that a page shows, and runs the first example of
  `QUICKSTART.md`.
* Conventional Commits: `type(scope): subject`, `!` for breaking changes.
* `cli.build_parser` defines every command and every option, those of `local` included;
  the driver module is imported only when `local` runs, so building the parser and
  `babregen local --help` load no driver.
* The `local` driver is non-deterministic and never belongs in `make guard`. No core
  module imports `babregen.drivers`; `judge` holds what `local`, `score` and `mutate`
  share.

## Before a push

```bash
make verify          # guard + lint + test (with coverage) + doc
```

Release steps: [RELEASING.md](RELEASING.md).
