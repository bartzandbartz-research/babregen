
## Unreleased


### Bug Fixes

* **BREAKING:** **spec:** one scanner, a detail on SpecError, blank values, and honest records ([1b56801](https://gitlab.git.nrw/thomas.bartz-beielstein/babregen/-/commit/1b56801bca9eaaad6488730c53dea60ce5916f7c))
* **write:** symbolic links, read-only records, long ids, byte-exact dry runs and stricter values ([9f606d1](https://gitlab.git.nrw/thomas.bartz-beielstein/babregen/-/commit/9f606d131d89681b9609f73704e58af9e71af615))


### Code Refactoring

* **spec:** one declarative table FIELDS replaces the key sets and type rules ([a8a2362](https://gitlab.git.nrw/thomas.bartz-beielstein/babregen/-/commit/a8a23625c41a28436cdbdb472c50e44b48862fde))
* **BREAKING:** read a run record as babregen writes it, nothing else ([f9ea803](https://gitlab.git.nrw/thomas.bartz-beielstein/babregen/-/commit/f9ea8037cc98900c3d7d763e96c1757e806dfeb8))
* **cli:** one structure for the commands, in a deliberate order ([5474149](https://gitlab.git.nrw/thomas.bartz-beielstein/babregen/-/commit/547414913a0b98304e3f5c7318c6e02345489fa9))


### Documentation

* add ADR 0001 and the plan for babregen 0.0.1 ([101252c](https://gitlab.git.nrw/thomas.bartz-beielstein/babregen/-/commit/101252c16f4d04d6eef8df07d58a431874573eb4))
* **schema:** show the JSON output exactly as the command prints it ([9465395](https://gitlab.git.nrw/thomas.bartz-beielstein/babregen/-/commit/94653955b64c0f890eeb428ac2f41c3af5fb85c4))
* **changelog:** regenerate the Unreleased preview and state what is new and breaking against spotregen 0.15.0 ([b3cda3b](https://gitlab.git.nrw/thomas.bartz-beielstein/babregen/-/commit/b3cda3b345f355ab249583d2bf057e899f0e45a2))
* **plan:** mark phases 2 to 4 done, and state the writers, explain and example in the changelog ([dda1509](https://gitlab.git.nrw/thomas.bartz-beielstein/babregen/-/commit/dda1509177508cb100aed9c81b8bd96fa7be62ec))
* **changelog:** refresh the Unreleased preview ([e7e67ba](https://gitlab.git.nrw/thomas.bartz-beielstein/babregen/-/commit/e7e67ba9e27a850d944133dfe98012391cd835fd))
* **regen:** declare the changelog and the plan as consumers of write ([8c7786a](https://gitlab.git.nrw/thomas.bartz-beielstein/babregen/-/commit/8c7786af86a83fed114307d38ddf97cf2e49aac3))
* name spotregen's ADR 0001 as the predecessor's, with its URL; mark breaking commits in the changelog template ([36b8e9d](https://gitlab.git.nrw/thomas.bartz-beielstein/babregen/-/commit/36b8e9d380547c78e267384d5cf1f56255653def))


### Features

* **BREAKING:** import spotregen 0.15.0 as babregen, without the 0.13 migration and the 0.12 fallbacks ([6077eb6](https://gitlab.git.nrw/thomas.bartz-beielstein/babregen/-/commit/6077eb64a86973e34a17d2d03e96ab58ccd9fd86))
* **BREAKING:** **spec:** fold prose fields when they are loaded ([3ca2793](https://gitlab.git.nrw/thomas.bartz-beielstein/babregen/-/commit/3ca2793cbaeef5c3b953f00621e875c20da1cbd8))
* **scripts:** convert spotregen 0.15 records, convert babregen's own, drop the study records ([a6b1c1d](https://gitlab.git.nrw/thomas.bartz-beielstein/babregen/-/commit/a6b1c1df1ae3f4d0e6d4a13cedbe6c934cd6d55b))
* **schema:** JSON Schema of the three record kinds, derived from FIELDS ([3f636dc](https://gitlab.git.nrw/thomas.bartz-beielstein/babregen/-/commit/3f636dc68e50d8f7cf14b801dfdbf6f180945f5d))
* **BREAKING:** **checks:** suggest a similar name, and place a wrong name at its own line ([fbcac2f](https://gitlab.git.nrw/thomas.bartz-beielstein/babregen/-/commit/fbcac2f5792889faff2ab073e869af9ae4b22a7e))
* **cli:** babregen check --format json, and the JSON error document ([6f4f5e6](https://gitlab.git.nrw/thomas.bartz-beielstein/babregen/-/commit/6f4f5e647c3a85c4388ac7ba44946bb8ae945737))
* **explain:** babregen explain ID and babregen example KIND ([dbae374](https://gitlab.git.nrw/thomas.bartz-beielstein/babregen/-/commit/dbae374d28c1b60be43bcba5394b48e7b4bd0cf8))
* **BREAKING:** **write:** new-decision, add-intent and add-consumer; scaffold becomes write ([8aaa237](https://gitlab.git.nrw/thomas.bartz-beielstein/babregen/-/commit/8aaa237f9108f73c3417b0aa9d55cbef65494026))


## Before 0.0.1

babregen 0.0.1 starts from spotregen 0.15.0, the last release of its predecessor (tag
`v0.15.0` of `https://git-ce.rwth-aachen.de/thomas.bartz-beielstein/spotregen`). The history
of spotregen is not carried over; the history of babregen starts after the baseline tag
`v0.0.0`. New against spotregen 0.15.0: the schema as one table (`spec.FIELDS`) and
`babregen schema` with the editor files (`regen/schemas/`, `.taplo.toml`, `.vscode/`, the page
`docs/editor.qmd`); suggestions for a name that matches nothing; `check --format json`;
`explain ID` and `example KIND`, which need no `regen/` tree; the writers `new-decision`,
`add-intent` and `add-consumer` (and `new-unit`), which only create a file or append one block
and have `--dry-run`; the page `docs/commands.qmd`; the conversion script
`scripts/convert_spotregen_0_15.py`; one registration function per command.
Breaking against spotregen 0.15.0:

* the name: the package, the command, the environment variables and the key
  `babregen_version` of `run.toml`;
* prose fields are folded when they are loaded, a blank line in one is an error, and so is a
  line break in a name (spotregen kept the line breaks and needed a backslash at every line
  end); records are converted once with `scripts/convert_spotregen_0_15.py`;
* a blank required text, an empty prose entry and an empty `[pace]` policy are errors;
* a run record is read as babregen writes it (`status`, `started` as
  `YYYY-MM-DDTHH:MM:SSZ`), and the migration of 0.12 records is gone;
* `EVAL03` and `PROV01` report the line of the wrong name, `Finding` has a sixth field
  `suggestion`, and `SpecError` has the attributes `detail` and `suggestion`;
* the archived runs of spotregen are not carried over;
* the module `babregen.scaffold` is `babregen.write` (`scaffold_unit` and `write_unit` keep their
  names and are importable from `babregen`), and the drafts of `new-unit` carry two more comment
  lines; the writers have a stability clause: they only create or append.
