# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# babregen - local build, test, documentation and release workflow.
#
# There is no CI. Everything runs on this machine; `make verify` is the pre-release verification the
# deleted GitHub Actions workflows used to provide. git is touched only by the
# release targets - never by test, lint, doc or build.
#
# Release runbook: RELEASING.md
#
# This Makefile is SELF-CONTAINED and belongs to this repository alone. It is an
# independent copy of the spotforecast2-safe Makefile (ADR 0001 of the predecessor spotregen,
# section 10, https://git-ce.rwth-aachen.de/thomas.bartz-beielstein/spotregen/-/blob/v0.15.0/docs/adr/0001-spotregen-package.md): no
# include, no shared makefile fragment, no cross-repo coupling of any kind. The
# copies are free to diverge, and divergence is expected rather than a defect.
# There is no semantic-release and no CI release job; releases are cut here.

# ---------------------------------------------------------------------------
# Project settings - the only section that changes when porting
# ---------------------------------------------------------------------------
PKG            := babregen
SITE           := _site
RELEASE_BRANCH := main

# Token policy (ADR 0001 of the predecessor spotregen, section 10): for the very first release (0.0.1) only,
# a short-lived account-scoped token is exported as TWINE_PASSWORD for that one
# shell and never written to disk or a repository (Secret Detection is active).
# Afterwards a project-scoped token goes into ~/.pypirc under [babregen] (chmod
# 600) and the account token is revoked.
#
# Index-server alias in ~/.pypirc. That file holds one PROJECT-SCOPED API token
# per alias, which is why the alias must be named: twine otherwise looks for a
# [pypi] section, does not find one, and stops mid-`ship` on an interactive
# "Enter your API token:" prompt. Do NOT move the token into the environment
# (.zshrc): an env token has to be account-wide rather than project-scoped, it
# is exported to every process, and .zshrc tends to end up in a dotfiles repo.
TWINE_REPOSITORY ?= babregen

# The Quarto CLI version this project was last audited against. Renders are not
# blocked on a mismatch, but `make doc` warns so version drift is never silent.
QUARTO_VERSION := 1.11.9

# The documentation site is the branch gh-pages of the repository, served by GitHub Pages.
DEPLOY_REMOTE  ?= origin
DEPLOY_BRANCH  ?= gh-pages
DEPLOY_URL     ?= https://bartzandbartz-research.github.io/babregen/
# ---------------------------------------------------------------------------

# Release version, supplied by the maintainer: make release VERSION=0.0.1
VERSION        ?=

# Every pipeline target ends with a "==> Next:" hint naming the typical next
# command, so the RELEASING.md runbook is mirrored in the terminal. Hints are
# suppressed when a target runs inside a larger one: `ship`, `release` and
# `publish-test` pass IN_PIPELINE=1 to their sub-makes, and targets that also
# run as prerequisites or usual companions (make verify)
# additionally check $(MAKECMDGOALS). Hints print only on success - a failing
# step keeps its own "Fix:" message as the last word.
IN_PIPELINE    ?=

# make stops BETWEEN recipe lines on failure, but not INSIDE one: a line like
# `a; b; c` runs b and c even after a fails, and reports only c's status. The
# fix is `set -eo pipefail;` at the head of every multi-command recipe line, and
# `&&` rather than `;` between commands that must not run out of order.
#
# NOT .SHELLFLAGS: macOS ships GNU Make 3.81, which ignores that variable
# entirely (it arrived in 3.82). Anything relying on it fails open and silent.
SHELL          := /bin/bash

# twine reads both. Non-interactive turns a missing credential into an error
# with a message instead of a prompt that silently blocks an unattended `ship`.
export TWINE_REPOSITORY
export TWINE_NON_INTERACTIVE := 1

# Commits that git-cliff can parse. Anything else is silently dropped from the
# changelog, so `check-commits` refuses the release instead.
CONVENTIONAL_RE := ^(feat|fix|docs|style|refactor|perf|test|build|ci|chore|revert)(\([a-zA-Z0-9_./-]+\))?!?: .+

.DEFAULT_GOAL := help
.PHONY: help sync test test-fast format lint lint-report guard no-runtime-deps \
        check-quarto doc doc-publish build verify verify-log preflight check-commits \
        docs-stubs changelog-preview release release-commit ship publish publish-test github-release \
        freeze-commit clean regen-check regen-eval regen-score

help:  ## Show available targets
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | \
		awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-14s\033[0m %s\n", $$1, $$2}'
	@echo ""
	@echo "  Release pipeline (runbook: RELEASING.md - each step prints what to do next):"
	@echo "    make preflight  ->  make release VERSION=X.Y.Z  ->  make ship VERSION=X.Y.Z"

sync:  ## Resolve dependencies and install the dev environment
	uv lock
	uv sync --group dev

test: sync  ## Run the full test suite with coverage (floor: [tool.coverage.report])
	uv run pytest tests/ -v --tb=short \
		--cov=src/$(PKG) --cov-branch --cov-report=term
	@test -n "$(IN_PIPELINE)$(filter verify,$(MAKECMDGOALS))" || { \
		echo ""; \
		echo "==> Next: make verify   # the full pre-release verification (guard lint test doc) before any push"; }

test-fast: sync  ## Run the test suite without the slow end-to-end tests
	uv run pytest tests/ -q -m "not slow"
	@echo ""
	@echo "==> Next: make test     # full suite with coverage - the slow tests were skipped here"

format:  ## Auto-format: black + isort
	uv run black src/ tests/ scripts/ docs/
	uv run isort src/ tests/ scripts/ docs/
	@echo ""
	@echo "==> Next: make lint     # confirm the tree is clean under black/isort/ruff"

# black, isort and ruff are blocking: the tree is clean under all three, so a
# failure here is always something you just introduced. ty is reported only.
lint:  ## Check formatting, imports and ruff (blocking); summarize ty findings
	@echo "==> black --check"
	@uv run black --check src/ tests/ scripts/ docs/ || { \
		echo ""; \
		echo "  FAILED: files are not black-formatted."; \
		echo "  Fix: make format"; \
		exit 1; }
	@echo "==> isort --check-only"
	@uv run isort --check-only src/ tests/ scripts/ docs/ || { \
		echo ""; \
		echo "  FAILED: imports are not isort-ordered."; \
		echo "  Fix: make format"; \
		exit 1; }
	@echo "==> ruff check"
	@uv run ruff check src/ tests/ scripts/ docs/ || { \
		echo ""; \
		echo "  FAILED: ruff found problems."; \
		echo "  Fix: uv run ruff check --fix <path>"; \
		exit 1; }
	@$(MAKE) --no-print-directory lint-report
	@test -n "$(IN_PIPELINE)$(filter verify,$(MAKECMDGOALS))" || \
		echo "==> Next: make verify   # the full pre-release verification before any push"

# ty is young and reports rather than blocks. STRICT=1 makes it block.
lint-report:  ## Count ruff and ty findings (STRICT=1 makes them blocking)
	@set -eo pipefail; \
	ruff_out=$$(uv run ruff check --quiet --output-format=concise src/ tests/ scripts/ docs/ || true); \
	ruff_n=$$(printf '%s' "$$ruff_out" | grep -c . || true); \
	ty_out=$$(uv run ty check src/ 2>&1 || true); \
	ty_n=$$(printf '%s\n' "$$ty_out" | sed -n 's/^Found \([0-9][0-9]*\) diagnostic.*/\1/p' | tail -1); \
	ty_n=$${ty_n:-0}; \
	echo ""; \
	echo "  ruff : $$ruff_n findings  (detail: uv run ruff check src/ tests/)"; \
	echo "  ty   : $$ty_n findings  (detail: uv run ty check src/)"; \
	if [ -n "$(STRICT)" ] && [ $$((ruff_n + ty_n)) -gt 0 ]; then \
		echo ""; \
		echo "  FAILED: STRICT=1 and the tree is not clean under ruff/ty."; \
		exit 1; \
	fi; \
	echo "  (ty is reporting only - rerun with STRICT=1 to make it blocking)"; \
	echo ""

guard: sync  ## Compliance checks: regen spec, SPDX, no runtime deps, API reference sync + coverage
	@$(MAKE) --no-print-directory regen-check
	@echo "==> reuse lint (SPDX headers)"
	@uv run reuse lint || { \
		echo ""; \
		echo "  FAILED: files are missing SPDX headers or a license."; \
		echo "  Fix: add the two SPDX-FileCopyrightText/SPDX-License-Identifier lines"; \
		echo "       to each file listed above."; \
		exit 1; }
	@$(MAKE) --no-print-directory no-runtime-deps
	uv run python docs/quartodoc_build.py
	uv run quartodoc interlinks
	@git diff --exit-code --stat -- docs/reference/ || { \
		echo ""; \
		echo "  FAILED: docs/reference is stale - a docstring or signature changed."; \
		echo "  Fix: make docs-stubs    # regenerates and commits the stubs"; \
		exit 1; \
	}
	@uv run python docs/check_api_coverage.py || { \
		echo ""; \
		echo "  FAILED: a public symbol is not rendered on the API site."; \
		echo "  Fix: add it to the relevant section of _quarto.yml, then: make docs-stubs"; \
		exit 1; }
	@test -n "$(IN_PIPELINE)$(filter verify,$(MAKECMDGOALS))" || { \
		echo ""; \
		echo "==> Next: make verify   # the full pre-release verification before any push"; }

# The tool is stdlib only; a runtime dependency would end the "no transitive
# deps" argument of ADR 0001 for the checks of a safety-critical repository.
no-runtime-deps:  ## Fail if [project].dependencies is not empty
	@echo "==> no runtime dependencies"
	@uv run python -c "import sys, tomllib; d = tomllib.load(open('pyproject.toml', 'rb'))['project'].get('dependencies', []); print('  dependencies:', d); sys.exit(1 if d else 0)" || { \
		echo ""; \
		echo "  FAILED: [project].dependencies must stay empty (stdlib only, ADR 0001)."; \
		echo "  Fix: remove the dependency or move it to [dependency-groups] dev."; \
		exit 1; }

# Dogfooding: babregen checks its own regen/ tree (architecture, units, decisions)
# with the tool it ships. Deterministic, stdlib only, runs first in `guard`.
regen-check:  ## Check regen/ against the source tree (architecture, intent, consumers, provenance)
	@echo "==> babregen check"
	@uv run babregen check || { \
		echo ""; \
		echo "  FAILED: regen/ and the source tree disagree."; \
		echo "  Fix: declare the consumer or dependency, add the evaluation, or record"; \
		echo "       the architecture change in regen/decisions/ (see docs/schema.qmd)."; \
		exit 1; }

# The quick look: the durable evaluations in the environment of the developer, with every
# plugin and the whole PATH. It is not what the judge sees; regen-score is.
regen-eval: sync  ## Run the durable evaluations (pytest -m regen), in the developer's environment
	uv run pytest tests/ -m regen -p no:cacheprovider

# Dogfooding of the judge: every unit is scored against its own module, in the scoring
# environment (fixed PATH plus the declared tools, no plugin autoload) and by the rule that
# does not accept a skipped evaluation. The tree must be committed. It needs the tools the
# units declare in `requires` (node) and takes several minutes.
regen-score: sync  ## Score every unit against its own module, as the judge does (needs a committed tree)
	@echo "==> babregen score, every unit against its own module"
	@uv run python scripts/score_units.py || { \
		echo ""; \
		echo "  FAILED: the judge does not accept a unit of babregen itself."; \
		echo "  Fix: read the line of the unit above. A skipped evaluation needs a tool"; \
		echo "       that the unit must declare in requires, or it is no evaluation."; \
		exit 1; }

check-quarto:
	@set -eo pipefail; \
	have=$$(quarto --version 2>/dev/null || echo "not installed"); \
	if [ "$$have" != "$(QUARTO_VERSION)" ]; then \
		echo "WARNING: quarto $$have found, $(QUARTO_VERSION) is the audited pin"; \
	fi

doc: sync check-quarto  ## Build the API reference and render the Quarto site into _site/
	uv run python docs/quartodoc_build.py
	uv run quartodoc interlinks
	uv run quarto render --no-cache
	@test -n "$(IN_PIPELINE)$(filter verify doc-publish,$(MAKECMDGOALS))" || { \
		echo ""; \
		echo "==> Next: preview $(SITE)/index.html locally,"; \
		echo "    then publish with: make doc-publish   (DRY_RUN=1 to preview)"; }

# The site is one commit without a parent: the branch holds what the last render wrote.
# The commit is built with an index of its own, so no file of the working tree changes.
doc-publish: doc  ## Render and push _site/ to the branch gh-pages (DRY_RUN=1 to preview)
	@touch $(SITE)/.nojekyll
	@export GIT_INDEX_FILE="$$(git rev-parse --absolute-git-dir)/pages-index" && \
		git read-tree --empty && git --work-tree=$(SITE) add -A -f . && \
		commit=$$(git commit-tree $$(git write-tree) -m "docs: the site as rendered") && \
		echo "$$(git ls-tree -r $$commit | wc -l | tr -d ' ') files in the commit $$commit" && \
		{ test -n "$(DRY_RUN)" || git push -q -f $(DEPLOY_REMOTE) $$commit:refs/heads/$(DEPLOY_BRANCH); }
	@test -z "$(DRY_RUN)" || echo "DRY_RUN: nothing was pushed"
	@echo "Published: $(DEPLOY_URL)"
	@test -n "$(IN_PIPELINE)" || { \
		echo ""; \
		echo "==> Next: make freeze-commit   # commit any _freeze/ churn the render left"; }

build:  ## Build the wheel and sdist into dist/
	rm -rf dist
	uv build
	@test -n "$(IN_PIPELINE)" || { \
		echo ""; \
		echo "==> Next: make publish-test    # rehearse the upload against TestPyPI"; \
		echo "    or publish for real:  make publish   (needs a token, see RELEASING.md)"; }

verify: guard lint test doc  ## Full pre-release verification: guard, lint, test with coverage, doc
	@echo "==> verify: all checks passed"
	@test -n "$(IN_PIPELINE)" || \
		echo "==> Next: safe to push - or start a release with: make preflight"

# For a run whose output is not watched, such as a background job. A wrapper of the form
# `make verify > log; echo done` ends with the exit code of its last command and so reports
# success after a failed verify. This target keeps the output in verify.log, writes the exit
# code of verify as the last line of the log, and exits with that code.
verify-log:  ## verify with its output in verify.log; exits with the exit code of verify
	@$(MAKE) --no-print-directory verify > verify.log 2>&1; rc=$$?; \
	echo "VERIFY_EXIT=$$rc" >> verify.log; \
	grep -E '^(FAILED|ERROR)|AssertionError|Error [0-9]+$$' verify.log | tail -n 20; \
	tail -n 1 verify.log; exit $$rc

# ---------------------------------------------------------------------------
# Release - three commands, end to end:
#
#   make preflight                 what is unreleased, and is the tree ready
#   make release VERSION=X.Y.Z     verify + bump + changelog, STOPS for review
#   make ship VERSION=X.Y.Z        tag -> GitHub -> PyPI -> docs, in that order
#
# Everything below wraps the git, uv and twine calls so the maintainer never
# types them by hand. `ship` is the point of no return: a PyPI version number
# cannot be reused.
# ---------------------------------------------------------------------------

preflight:  ## Report release readiness: tags, version, unreleased commits, tree state
	@git fetch --prune --tags
	@set -eo pipefail; \
	cur=$$(grep -m1 '^version = ' pyproject.toml | cut -d'"' -f2); \
	tag=$$(git describe --tags --abbrev=0 2>/dev/null || echo ""); \
	echo ""; \
	echo "  version in pyproject.toml : $$cur"; \
	echo "  latest tag                : $${tag:-none}"; \
	if [ -n "$$tag" ] && [ "v$$cur" != "$$tag" ]; then \
		echo "  WARNING: version and tag disagree - fix the tags before releasing,"; \
		echo "           git-cliff would otherwise read the wrong commit range"; \
	fi; \
	echo ""; \
	echo "  unreleased commits:"; \
	if [ -n "$$tag" ]; then \
		git log --oneline "$$tag..HEAD" | sed 's/^/    /'; \
	else \
		git log --oneline | sed 's/^/    /'; \
	fi; \
	echo ""; \
	if [ -n "$$(git status --porcelain)" ]; then \
		echo "  working tree is DIRTY - commit your work before 'make release':"; \
		git status --short | sed 's/^/    /'; \
		echo "  (for regenerated API stubs use: make docs-stubs)"; \
	else \
		echo "  working tree is clean - ready for 'make release VERSION=X.Y.Z'"; \
	fi; \
	echo ""
	@$(MAKE) --no-print-directory check-commits ALLOW_UNPARSED=1
	@set -eo pipefail; \
	echo ""; \
	if [ -n "$$(git status --porcelain)" ]; then \
		echo "==> Next: commit your work first ('make docs-stubs' for stale API stubs),"; \
		echo "    then re-run: make preflight"; \
	else \
		echo "==> Next: pick the version yourself (nothing derives it any more) and stage it:"; \
		echo "    make release VERSION=X.Y.Z"; \
	fi

# git-cliff drops commits it cannot parse and exits 0 while doing it - the
# release still "succeeds" with a changelog that is missing entries. This turns
# that warning into a stop. ALLOW_UNPARSED=1 proceeds anyway, for the case where
# the offending commit is already pushed and rewording it would rewrite history.
check-commits:  ## Verify every commit since the last tag parses as a Conventional Commit
	@set -eo pipefail; \
	tag=$$(git describe --tags --abbrev=0 2>/dev/null || echo ""); \
	bad=$$(git log --no-merges --pretty=%s $${tag:+$$tag..HEAD} | \
		grep -vE '$(CONVENTIONAL_RE)' || true); \
	if [ -z "$$bad" ]; then \
		echo "==> all commits since $${tag:-the root} parse as Conventional Commits"; \
	else \
		echo ""; \
		echo "  These commits do NOT parse as Conventional Commits, and git-cliff"; \
		echo "  would silently drop them from CHANGELOG.md:"; \
		echo ""; \
		printf '%s\n' "$$bad" | sed 's/^/      /'; \
		echo ""; \
		echo "  Fix, if the commit is NOT yet pushed:"; \
		echo "      git rebase -i $${tag:-HEAD~5}    # mark 'reword', use 'type(scope): subject'"; \
		echo "  Fix, if it IS pushed (do not rewrite published history):"; \
		echo "      ALLOW_UNPARSED=1 make release VERSION=X.Y.Z"; \
		echo "      then add the missing entry to CHANGELOG.md by hand at the review step"; \
		echo ""; \
		test -n "$(ALLOW_UNPARSED)" || exit 1; \
		echo "  ALLOW_UNPARSED=1 - continuing; remember to hand-edit CHANGELOG.md"; \
	fi

docs-stubs:  ## Regenerate the quartodoc reference stubs and commit them if they changed
	uv run python docs/quartodoc_build.py
	uv run quartodoc interlinks
	@set -eo pipefail; \
	if [ -z "$$(git status --porcelain -- docs/reference)" ]; then \
		echo "==> docs/reference already current"; \
	else \
		git add docs/reference && \
		git commit -m "docs(api): regenerate quartodoc reference stubs" && \
		echo "==> committed regenerated stubs"; \
	fi
	@echo ""
	@echo "==> Next: re-run what sent you here - make preflight before a release,"
	@echo "    make guard or make verify during development"

changelog-preview:  ## Refresh the "Unreleased" preview at the top of CHANGELOG.md from the commits since the last tag
	@python3 -c "import pathlib, re; p = pathlib.Path('CHANGELOG.md'); p.write_text(re.sub(r'(?ms)^## Unreleased\n.*?(?=^## |\Z)', '', p.read_text()))"
	uvx git-cliff --unreleased --prepend CHANGELOG.md
	@echo ""
	@echo "==> Next: review the preview; make release VERSION=X.Y.Z replaces it by the release section"

release:  ## Stage a release: make release VERSION=X.Y.Z (bumps + changelog, no commit)
	@test -n "$(VERSION)" || { \
		echo "ERROR: set VERSION, e.g. make release VERSION=0.0.1"; exit 1; }
	@echo "$(VERSION)" | grep -qE '^[0-9]+\.[0-9]+\.[0-9]+$$' || { \
		echo "ERROR: VERSION must be X.Y.Z, got '$(VERSION)'"; exit 1; }
	@test -z "$$(git status --porcelain)" || { \
		echo "ERROR: working tree is dirty - commit or stash first"; exit 1; }
	@test "$$(git rev-parse --abbrev-ref HEAD)" = "$(RELEASE_BRANCH)" || { \
		echo "ERROR: releases are cut from $(RELEASE_BRANCH)"; exit 1; }
	@git fetch --prune --tags
	@git rev-parse -q --verify "refs/tags/v$(VERSION)" >/dev/null && { \
		echo "ERROR: tag v$(VERSION) already exists"; exit 1; } || true
	$(MAKE) --no-print-directory check-commits
	$(MAKE) verify IN_PIPELINE=1
	$(MAKE) --no-print-directory regen-score  # no release whose own judge rejects one of its units
	uv run python scripts/update_version.py --set $(VERSION)
	uv lock  # the lock records the project's own version; keep it in the release commit
	@python3 -c "import pathlib, re; p = pathlib.Path('CHANGELOG.md'); p.write_text(re.sub(r'(?ms)^## Unreleased\n.*?(?=^## |\Z)', '', p.read_text()))"  # the preview goes; the release section replaces it
	uvx git-cliff --tag v$(VERSION) --unreleased --prepend CHANGELOG.md
	@grep -q '^## \[$(VERSION)\]' CHANGELOG.md || { \
		echo ""; \
		echo "ERROR: git-cliff wrote no '## [$(VERSION)]' section to CHANGELOG.md."; \
		echo "       Every commit in the range was skipped, or the range is empty."; \
		echo "       Fix: make check-commits    # shows which subjects fail to parse"; \
		echo "       Undo the bump: git checkout -- pyproject.toml CHANGELOG.md"; \
		exit 1; }
	@git --no-pager diff --stat
	@echo ""
	@echo "==> Staged $(VERSION) - nothing is committed yet."
	@echo "==> Next: review the '## [$(VERSION)]' section in CHANGELOG.md (edit it freely), then"
	@echo "    publish end to end:      make ship VERSION=$(VERSION)"
	@echo "    rehearse upload first:   make build && make publish-test"
	@echo "    abandon this release:    git checkout -- pyproject.toml CHANGELOG.md"

release-commit:  ## Commit, tag and push the staged release (called by `ship`)
	@test -n "$(VERSION)" || { echo "ERROR: set VERSION"; exit 1; }
	git commit -am "chore(release): $(VERSION)"
	git tag -a "v$(VERSION)" -m "Release $(VERSION)"
	git push origin $(RELEASE_BRANCH) --follow-tags
	@test -n "$(IN_PIPELINE)" || { \
		echo ""; \
		echo "==> Next: v$(VERSION) is tagged and pushed - do NOT run 'make ship' now,"; \
		echo "    it would try to commit again. Finish the remaining steps one by one:"; \
		echo "    make build && make publish && make doc-publish && make freeze-commit"; }

# Recursive $(MAKE) rather than prerequisites: the order here is load-bearing
# and prerequisite order is not guaranteed under `make -j`.
ship: ## Publish a staged release end to end: GitHub tag, then PyPI, then docs
	@test -n "$(VERSION)" || { \
		echo "ERROR: set VERSION, e.g. make ship VERSION=0.0.1"; exit 1; }
	@grep -q '^version = "$(VERSION)"$$' pyproject.toml || { \
		echo "ERROR: pyproject.toml is not at $(VERSION)."; \
		echo "       Run 'make release VERSION=$(VERSION)' first."; exit 1; }
	$(MAKE) --no-print-directory regen-check  # the reviewed CHANGELOG.md is a doc that the check reads
	$(MAKE) release-commit VERSION=$(VERSION) IN_PIPELINE=1
	$(MAKE) build IN_PIPELINE=1
	$(MAKE) publish IN_PIPELINE=1
	$(MAKE) doc-publish IN_PIPELINE=1
	$(MAKE) freeze-commit IN_PIPELINE=1
	@echo ""
	@echo "==> shipped $(VERSION)"
	@echo "    GitHub: tag v$(VERSION) on $(RELEASE_BRANCH)"
	@echo "    PyPI:   https://pypi.org/project/babregen/$(VERSION)/"
	@echo "    Docs:   $(DEPLOY_URL)"
	@echo "==> Next (optional): make github-release VERSION=$(VERSION)"
	@echo "    attaches the changelog section to the pushed tag as a GitHub Release"

publish:  ## Upload dist/ to PyPI (called by `ship`; token from ~/.pypirc)
	@test -n "$$TWINE_PASSWORD" || \
	grep -qE '^\[$(TWINE_REPOSITORY)\]' $(HOME)/.pypirc 2>/dev/null || { \
		echo "ERROR: no [$(TWINE_REPOSITORY)] section in ~/.pypirc, and TWINE_PASSWORD is unset."; \
		echo "  Without one, twine stops here and prompts for a token by hand."; \
		echo ""; \
		if [ "$(TWINE_REPOSITORY)" = "testpypi" ]; then \
			echo "  Fix: TestPyPI is a separate site with its own account. Mint a token at"; \
			echo "       https://test.pypi.org/manage/account/token/"; \
			url=https://test.pypi.org/legacy/; \
		else \
			echo "  Fix: mint a PROJECT-SCOPED token at"; \
			echo "       https://pypi.org/manage/project/babregen/settings/"; \
			url=https://upload.pypi.org/legacy/; \
		fi; \
		echo "  then add to ~/.pypirc (chmod 600):"; \
		echo ""; \
		echo "      [$(TWINE_REPOSITORY)]"; \
		echo "      repository = $$url"; \
		echo "      username = __token__"; \
		echo "      password = pypi-<the token>"; \
		echo ""; \
		echo "  and add '$(TWINE_REPOSITORY)' to the index-servers list under [distutils]."; \
		exit 1; }
	@set -eo pipefail; \
	ver=$$(grep -m1 '^version = ' pyproject.toml | cut -d'"' -f2); \
	ls dist/*.whl >/dev/null 2>&1 || { \
		echo "ERROR: dist/ holds no wheel."; \
		echo "  Fix: make build"; exit 1; }; \
	stale=$$(ls dist/ | grep -vF "$$ver" || true); \
	if [ -n "$$stale" ]; then \
		echo "ERROR: dist/ holds artifacts that are not version $$ver:"; \
		printf '%s\n' "$$stale" | sed 's/^/      /'; \
		echo "  Fix: make build    # rm -rf dist, then rebuild"; \
		exit 1; \
	fi; \
	if curl -fsS -o /dev/null "https://pypi.org/pypi/babregen/$$ver/json" 2>/dev/null; then \
		echo "ERROR: babregen $$ver is already on PyPI - a version cannot be re-uploaded."; \
		echo "  Fix: cut a new version with 'make release VERSION=X.Y.Z' instead."; \
		exit 1; \
	fi
	uvx twine check dist/*
	uvx twine upload dist/*
	@test -n "$(IN_PIPELINE)" || { \
		echo ""; \
		echo "==> Next: make doc-publish     # the re-render puts the new version on the site"; }

publish-test:  ## Rehearse the upload against TestPyPI (needs [testpypi] in ~/.pypirc)
	TWINE_REPOSITORY=testpypi $(MAKE) publish IN_PIPELINE=1
	@echo ""
	@echo "==> Next: rehearsal done - the real upload happens inside: make ship VERSION=X.Y.Z"

# Optional: the tag pushed by `release-commit` is what GitHub needs. This only
# adds a Release object with the changelog section attached, and requires
# `gh auth login` once.
github-release:  ## Optional: create a GitHub Release object from the pushed tag
	@test -n "$(VERSION)" || { echo "ERROR: set VERSION"; exit 1; }
	@awk '/^## \[$(VERSION)\]/{f=1;print;next} /^## \[/{if(f)exit} f' \
		CHANGELOG.md > .release-notes.md
	@test -s .release-notes.md || { \
		echo "ERROR: no '## [$(VERSION)]' section found in CHANGELOG.md"; \
		rm -f .release-notes.md; exit 1; }
	gh release create "v$(VERSION)" --title "v$(VERSION)" --notes-file .release-notes.md
	@rm -f .release-notes.md
	@echo ""
	@echo "==> GitHub Release v$(VERSION) created - the release is complete."

# A render refreshes _freeze/ execute-results, and the repo tracks them (there
# is no CI cache behind that directory). Called by `ship`; a no-op when clean.
freeze-commit:  ## Commit and push freeze-cache churn left by a render
	@set -eo pipefail; \
	if [ -z "$$(git status --porcelain -- _freeze)" ]; then \
		echo "==> freeze cache clean - nothing to commit"; \
	else \
		git add _freeze && \
		git commit -m "docs: refresh freeze cache after the release render" && \
		git push origin $(RELEASE_BRANCH); \
	fi
	@test -n "$(IN_PIPELINE)" || { \
		echo ""; \
		echo "==> Done - the pipeline ends here."; \
		echo "    Optional: make github-release VERSION=X.Y.Z"; }

clean:  ## Remove build, render and SBOM artifacts (keeps the _freeze cache)
	rm -rf $(SITE) .quarto dist artifacts junit.xml
