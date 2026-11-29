#!/bin/sh
# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later
# The stages of the replication on the run machine, started with nohup from the root of
# the clone of study-v1; every stage writes its start, end and exit code to
# regen/runs/replication/stages.log. Usage: sh regen/runs/replication/stage.sh STAGE
#   setup     the test suite of the tag in the venv of the clone (setup/pytest.log)
#   controls  clause (3)     mutation  clause (4)     canary  clause (8)
#   runs      clauses (7), (9)                        rescore clause (10)
set -u
A=regen/runs/replication
PATH="$HOME/.local/bin:$PATH"
stamp() { date -u +%Y-%m-%dT%H:%M:%SZ; }
for stage in "$@"; do
  echo "== $(stamp) $stage start" >> "$A/stages.log"
  case "$stage" in
    setup)    mkdir -p "$A/setup"; uv run --no-sync pytest tests/ -q -p no:cacheprovider > "$A/setup/pytest.log" 2>&1; code=$? ;;
    controls) sh "$A/controls.sh" > "$A/controls/controls.log" 2>&1; code=$? ;;
    mutation) sh "$A/mutation.sh" > "$A/mutation/mutation.log" 2>&1; code=$? ;;
    canary)   .venv/bin/python "$A/run_replication.py" canary > "$A/canary-e.launch.log" 2>&1; code=$? ;;
    runs)     .venv/bin/python "$A/run_replication.py" runs > "$A/runs.log" 2>&1; code=$? ;;
    rescore)  .venv/bin/python "$A/rescore.py" > "$A/rescore/rescore.log" 2>&1; code=$? ;;
    *)        echo "unknown stage $stage" >> "$A/stages.log"; exit 2 ;;
  esac
  echo "== $(stamp) $stage exit $code" >> "$A/stages.log"
  [ "$code" = 0 ] || exit "$code"
done
