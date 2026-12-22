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
* No backward compatibility is promised (decision record `no-backward-compatibility`). Prefer
  the simpler and more usable form, delete the old one, write no code that reads an older
  form, and name every removed name and changed format in the CHANGELOG.
  [docs/schema.qmd](docs/schema.qmd#sec-stability) lists what the tests pin.
* Every new file carries the SPDX header (`uv run reuse lint` must pass).
* Public symbols carry Google-style docstrings with a live `{python}` Examples
  block on `make_sample_repo`, and appear in `_quarto.yml`
  (`docs/check_api_coverage.py` enforces this).
* The documentation names only what the tree has: `tests/test_docs.py` compares the table of
  the seven primitives in `README.md` and `docs/schema.qmd` with `checks.CHECKS`, checks
  every command, option and check ID that a page shows, and runs the first example of
  `QUICKSTART.md`.
* Conventional Commits: `type(scope): subject`, `!` for breaking changes.
* Every command is one module of `babregen.commands` with a `register` function and a
  `@position(n)` that fixes its place in `--help`. Two commands are registered by `cli.py`
  itself: `mutate` and `local` import modules that only `cli` may import, and the options of
  `local` are defined there, so that building the parser and `babregen run --help` load no
  driver module.
* `babregen.review` is the engine of the two human steps (`coding` and `gate`). It builds on
  `_tools`, `judge` and `spec` only, and only the commands `coding` and `gate` import it. Its
  modules with durable evaluations (`formats`, `page`, `runs`, `coding`, `gate`) each have a
  unit record; the file formats are the table `babregen.review.formats.FIELDS`, and a change
  of a file kind or of a vocabulary is named in the CHANGELOG.
* babregen is a command line tool and has no browser interface. The graphical interface is the
  package babregen-slm (`babregen_slm.ui`, `babregen-slm start`; decision record
  `interface-moves-to-babregen-slm`), and the rules of ADR 0002 for the server hold there.
* `babregen.studyplan` reads and writes `regen/ui.toml`, the tracked file of a study with its
  plan. `babregen.studyfacts` counts what a study directory holds against that plan and holds
  the rule that `gate prepare` and `coding start` ask. Neither imports a driver, a judge or a
  mutation module. Each has a unit record, and babregen-slm builds on both, so a change of
  their public names is a change for that package too.
* The `local` driver is non-deterministic and never belongs in `make guard`. No core
  module imports `babregen.drivers`; `judge` holds what `local`, `score` and `mutate`
  share.

## Before a push

```bash
make verify          # guard + lint + test (with coverage) + doc
```

Release steps: [RELEASING.md](RELEASING.md).
