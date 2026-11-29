#!/bin/sh
# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later
# The stages of the machine part of regen/decisions/study-protocol.toml on the run machine,
# started with nohup from the root of the clone of v0.1.0; every stage writes its start, end
# and exit code to regen/runs/study/stages.log, and a stage that does not end with 0 stops
# the chain. Usage: sh regen/runs/study/stage.sh STAGE...
#   pytest    clause (8): the test suite of the tag in the venv of the clone (setup/pytest.log)
#   controls  clause (4)          mutation  clause (5)
#   manifest  clause (8): the manifest of the model folder as docs/drivers.qmd defines it,
#             compared with the value under assumes
#   overlong  clause (8): one prompt longer than the context length (setup/overlong.py)
#   canary    clause (8)          runs      clauses (9), (10)       rescore   clause (11)
set -u
A=regen/runs/study
PATH="$HOME/.local/bin:$PATH"
MODEL_DIR="$HOME/.lmstudio/models/mlx-community/Qwen3.5-122B-A10B-4bit"
EXPECTED=d7bc12a483079e6688ac41c40e23adf1be573bd588ca1d5c7d4582ed5cb18f39
stamp() { date -u +%Y-%m-%dT%H:%M:%SZ; }
for stage in "$@"; do
  echo "== $(stamp) $stage start" >> "$A/stages.log"
  case "$stage" in
    pytest)   mkdir -p "$A/setup"; uv run --no-sync pytest tests/ -q -p no:cacheprovider > "$A/setup/pytest.log" 2>&1; code=$? ;;
    controls) mkdir -p "$A/controls"; sh "$A/controls.sh" > "$A/controls/controls.log" 2>&1; code=$? ;;
    mutation) mkdir -p "$A/mutation"; sh "$A/mutation.sh" > "$A/mutation/mutation.log" 2>&1; code=$? ;;
    manifest) mkdir -p "$A/setup"
              out="$PWD/$A/setup"
              (cd "$MODEL_DIR" && find . -maxdepth 1 -type f ! -name '.*' ! -name README.md \
                | sed 's|^\./||' | LC_ALL=C sort | tr '\n' '\0' | xargs -0 shasum -a 256) > "$out/model-manifest.txt"
              (cd "$out" && shasum -a 256 model-manifest.txt > model-manifest.sha256)
              got=$(cut -d' ' -f1 "$out/model-manifest.sha256")
              if [ "$got" = "$EXPECTED" ]; then echo "equal to the value under assumes" >> "$out/model-manifest.sha256"; code=0
              else echo "DIFFERS from the value under assumes: $EXPECTED" >> "$out/model-manifest.sha256"; code=1; fi ;;
    overlong) mkdir -p "$A/setup"; .venv/bin/python "$A/setup/overlong.py" > "$A/setup/overlong.log" 2>&1; code=$? ;;
    canary)   .venv/bin/python "$A/run_study.py" canary > "$A/canary-e.launch.log" 2>&1; code=$? ;;
    runs)     .venv/bin/python "$A/run_study.py" runs > "$A/runs.log" 2>&1; code=$? ;;
    rescore)  mkdir -p "$A/rescore"; .venv/bin/python "$A/rescore.py" > "$A/rescore/rescore.log" 2>&1; code=$? ;;
    *)        echo "unknown stage $stage" >> "$A/stages.log"; exit 2 ;;
  esac
  echo "== $(stamp) $stage exit $code" >> "$A/stages.log"
  [ "$code" = 0 ] || exit "$code"
done
