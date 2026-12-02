#!/usr/bin/env bash
# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# The operator of a mutation gate, as a script: it starts the gate if it is not started,
# lets a local model write the two proposals, and runs `gate assign` and `gate seal`.
#
#     bash regen/runs/study/operate_gate.sh GATE_DIR PROPOSER_MODEL [MUTATION_REPORT ...]
#
# It prints what the commands print and never a verdict or a reason. The rater may start it
# and must not open GATE_DIR/sealed/ before the last rating is taken in. The commit of
# seal.toml is not part of the script.
set -euo pipefail
if [ $# -lt 2 ]; then
    sed -n '5,12p' "$0"
    exit 2
fi
gate=$1
model=$2
shift 2
here=$(dirname "$0")

# A step whose file exists is not repeated, so the script can be started again after a failure.
if [ ! -f "$gate/gate.toml" ]; then
    uv run babregen gate start "$gate" "$@"
fi
if [ ! -f "$gate/sealed/first.toml" ]; then
    uv run python "$here/propose_gate.py" first "$gate" --model "$model"
fi
if [ ! -f "$gate/sealed/assignment.toml" ]; then
    uv run babregen gate assign "$gate"
fi
if [ ! -f "$gate/sealed/second.toml" ]; then
    # A new request without the text of the first one: the second agent is a fresh session.
    uv run python "$here/propose_gate.py" second "$gate" --model "$model"
fi
if [ ! -f "$gate/seal.toml" ]; then
    uv run babregen gate seal "$gate"
else
    echo "$gate is sealed already; nothing to do"
fi
