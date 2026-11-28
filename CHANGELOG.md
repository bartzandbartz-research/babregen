## Unreleased

babregen 0.0.1 starts from spotregen 0.15.0, the last release of its predecessor
(tag `v0.15.0` of `https://git-ce.rwth-aachen.de/thomas.bartz-beielstein/spotregen`). The
history of spotregen is not carried over; the history of babregen starts after the
baseline tag `v0.0.0`.

### Features

* import spotregen 0.15.0 as babregen: the package `babregen`, the console script
  `babregen`, the environment variables `BABREGEN_*`, the run-record key
  `babregen_version`

### Breaking changes

* the name: the package, the command, the environment variables and the key
  `babregen_version` of `run.toml` replace their spotregen counterparts
* the migration of spotregen 0.12 records (`_migrate_0_13`, `docs/migrate-0.13.qmd`) and the
  reading of 0.12 run records (`date` for `started`, dotted unit names) are dropped
* the archived runs of spotregen are not carried over
