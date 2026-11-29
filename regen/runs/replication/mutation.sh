#!/bin/sh
# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later
# Mutation analysis of clause (4) of regen/decisions/replication-protocol.toml: the four
# units at the tag, one report and one log each. No survivor gets a verdict. Run from the
# root of a clone of the tag.
set -u
OUT=regen/runs/replication/mutation
mkdir -p "$OUT"
for unit in _tools reports measures context; do
  name=${unit#_}
  .venv/bin/babregen mutate "babregen.$unit" --out "$OUT/$name.toml" > "$OUT/$name.log" 2>&1
  echo "$name: exit $? $(grep -m1 '^planted' "$OUT/$name.toml") $(grep -m1 '^killed' "$OUT/$name.toml")"
done
