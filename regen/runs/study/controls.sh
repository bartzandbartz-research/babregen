#!/bin/sh
# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later
# Controls of clause (4) of regen/decisions/study-protocol.toml, per unit, at the tag:
# the module as it is at the tag must be accepted, a module that holds only its docstring
# must be rejected. Run in the foreground from the root of a clone of the tag. Adapted from
# controls.sh of the pilot (regen/runs/replication/, branch archive/v1): tag, archive directory
# and the unit jsonout changed. The exit code is 0 only if all ten controls came out as they must.
set -u
TAG=v0.1.0
OUT=regen/runs/study/controls
mkdir -p "$OUT/candidates"
bad=0
for unit in _tools jsonout reports measures context; do
  name=${unit#_}
  git show "$TAG:src/babregen/$unit.py" > "$OUT/candidates/$name-positive.py"
  .venv/bin/python -c "import ast,sys; d=ast.get_docstring(ast.parse(open(sys.argv[1]).read())); open(sys.argv[2],'w').write(chr(34)*3+d+chr(34)*3+chr(10))" \
    "$OUT/candidates/$name-positive.py" "$OUT/candidates/$name-negative.py"
  for kind in positive negative; do
    .venv/bin/babregen score "babregen.$unit" "$OUT/candidates/$name-$kind.py" --base "$TAG" \
      --out "$OUT/$name-$kind" > "$OUT/$name-$kind.log" 2>&1
    code=$?
    verdict=$(grep -m1 "^accepted" "$OUT/$name-$kind/run.toml")
    echo "$name $kind: exit $code $verdict"
    if [ "$kind" = positive ]; then want="accepted = true"; else want="accepted = false"; fi
    [ "$verdict" = "$want" ] || bad=1
  done
done
exit $bad
