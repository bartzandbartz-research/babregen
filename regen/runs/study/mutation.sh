#!/bin/sh
# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later
# Mutation analysis of clause (5) of regen/decisions/study-protocol.toml: the five units at
# the tag, one report and one log each. The exit codes 0 and 1 of `babregen mutate` are
# results, 2 stops the study: this script then ends with 2. The verdicts of clause (6) are
# no part of it. Run from the root of a clone of the tag.
set -u
OUT=regen/runs/study/mutation
mkdir -p "$OUT"
bad=0
for unit in _tools jsonout reports measures context; do
  name=${unit#_}
  .venv/bin/babregen mutate "babregen.$unit" --out "$OUT/$name.toml" > "$OUT/$name.log" 2>&1
  code=$?
  echo "$name: exit $code $(grep -m1 '^planted' "$OUT/$name.toml") $(grep -m1 '^killed' "$OUT/$name.toml")"
  [ "$code" = 0 ] || [ "$code" = 1 ] || bad=2
done
exit $bad
