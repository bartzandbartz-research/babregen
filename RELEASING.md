# Releasing babregen

Releases are cut by hand from a developer machine. There is no CI release job and
no semantic-release: the `Makefile` at the repository root is the entire pipeline,
and `make verify` is the pre-release verification. The Makefile is an independent copy of the
spotforecast2-safe one (ADR 0001 of the predecessor spotregen, section 10). The repository has no pipeline:
every check runs on the machine of the maintainer.

```sh
make preflight                  # what is unreleased, and is the tree ready
make release VERSION=0.0.1      # verify + bump + changelog, STOPS for review
make ship VERSION=0.0.1         # tag -> GitHub -> PyPI -> docs
```

## Prerequisites

* `uv`, and the Quarto CLI (`make doc` warns if the version differs from the
  `QUARTO_VERSION` pin in the Makefile).
* Push access to the repository on GitHub. The documentation site is its branch
  `gh-pages`, which GitHub Pages serves.
* A PyPI token. For 0.0.1 only, export a short-lived account-scoped token for
  one shell: `export TWINE_PASSWORD=pypi-...` (never write it to disk or a
  repository; Secret Detection is active). After 0.0.1 exists on PyPI, mint a
  project-scoped token, put it in `~/.pypirc` (chmod 600) under `[babregen]`,
  list `babregen` in `index-servers`, and revoke the account token.
* For a rehearsal, a `[testpypi]` section in `~/.pypirc`.
* Optional, for `make github-release`: `gh auth login`.

## Baseline tag

The first three commits were made by the GitLab wizard and are not Conventional
Commits. Before the first port commit, create an annotated baseline tag so that
`git-cliff` and `check-commits` start after them:

```sh
git tag -a v0.0.0 3b14684 -m "Baseline: GitLab wizard commits"
git fetch --prune --tags
```

## Step 1: `make preflight`

Fetches tags, then reports the version in `pyproject.toml`, the latest tag, the
commits since it and whether the working tree is clean. It warns when the version
and the latest tag disagree. Commit your own work first; `make release` refuses a
dirty tree. For stale API stubs use `make docs-stubs`.

## Step 2: `make release VERSION=X.Y.Z`

The target refuses unless `VERSION` is `X.Y.Z`, the tree is clean, you are on
`main` and the tag does not exist. It runs `verify` (`guard lint test doc`),
writes the version into `pyproject.toml` (`scripts/update_version.py --set`) and
prepends a generated section to `CHANGELOG.md`. It stops there without committing.
The changelog is generated, not written: `git-cliff` (configured in `cliff.toml`) turns the
Conventional Commits since the latest tag into a section, grouped by type, and `make
check-commits` refuses a release with commits that it would drop. Between releases the top of
`CHANGELOG.md` holds an "Unreleased" preview, refreshed with `make changelog-preview`;
`make release` removes the preview and prepends the section of the release in its place.
The history before 0.0.1 (spotregen up to 0.15.0) is a hand-written note at the bottom.
Review the section and edit it by hand where a commit message reads poorly. The
CHANGELOG names every removed name and every changed format: babregen promises no backward
compatibility (decision record `no-backward-compatibility`), and
[docs/schema.qmd](docs/schema.qmd#sec-stability) lists what the tests pin.

## Step 3: `make ship VERSION=X.Y.Z`

In this order, stopping at the first failure: `release-commit` (commit, annotated
tag, push), `build`, `publish` (`twine check`, upload), `doc-publish` (render and
push to the branch `gh-pages`), `freeze-commit`. Rehearse with `make build && make publish-test` first.
Then `make github-release VERSION=X.Y.Z` attaches the changelog section to the
tag as a GitHub Release.

`uv.lock` changes made by `make sync` are included in the release commit
(`git commit -am`); if the lock changed after the release commit, commit it
separately before `make doc-publish`.

## When a step fails

| Step | Failure | Fix |
|---|---|---|
| `check-commits` | a subject is not a Conventional Commit | reword, or `ALLOW_UNPARSED=1 make release ...` and edit `CHANGELOG.md` |
| `guard` / regen | `babregen check` found errors | read the check IDs, see `docs/schema.qmd` |
| `guard` / reuse | missing SPDX header | add the two SPDX lines |
| `guard` / no-runtime-deps | `[project].dependencies` is not empty | stdlib only; move the dependency to the dev group |
| `guard` / stale stubs | a docstring or signature changed | `make docs-stubs` |
| `guard` / API coverage | a public symbol is not on the site | add it to `_quarto.yml`, then `make docs-stubs` |
| `lint` | black, isort or ruff | `make format`, or fix the ruff finding |
| `test` | a test failed or coverage is below 85 % | `uv run pytest tests/ -x --lf` |
| `doc` | a Quarto cell raised | the traceback names the `.qmd` |
| `ship` | `pyproject.toml is not at X.Y.Z` | run `make release VERSION=X.Y.Z` first |

Abandon a staged release before `make ship` with
`git checkout -- pyproject.toml CHANGELOG.md`. If `ship` fails partway, finish the
remaining steps one by one (`make build`, `make publish`, `make doc-publish`,
`make freeze-commit`); re-running `ship` is not safe once the tag exists.
