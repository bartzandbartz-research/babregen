# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The canary and the runs of regen/decisions/replication-protocol.toml.

Clause (5) fixes the generator, (6) the options, (7) the cells, (8) the canary, (9) the
tries and (14) the names; the unit babregen._tools is written tools in names. Usage, from
the root of a clone of the freeze tag, with the model loaded in LM Studio with a context
length of 131072 tokens and one concurrent prediction:

    python regen/runs/replication/run_replication.py canary|runs [--units U,U] [--dry-run]

--units restricts the runs to some units, so that two machines can share the cells; the
second run of seed 1 of context belongs to the unit context.

Adapted from run_ladder.py of the ladder study (babregen's predecessor, spotregen 0.15.0):
tool, package, protocol record and archive directory changed, nothing else. A try that
already has a run.toml is read, not run again. It changes nothing outside
regen/runs/replication/.
"""

import socket
import subprocess
import sys
import tomllib
from pathlib import Path

# Clause (5).
MODEL = "qwen3.5-122b-a10b"
SHA256 = "d7bc12a483079e6688ac41c40e23adf1be573bd588ca1d5c7d4582ed5cb18f39"
LETTER = "e"
# Clause (6).
OPTIONS = [
    "--template", "chatml",
    "--reasoning", "off",
    "--context-length", "131072",
    "--max-tokens", "32768",
    "--attempts", "3",
    "--temperature", "0.7",
    "--top-p", "0.8",
    "--top-k", "20",
    "--session-timeout", "5400",
    "--score-timeout", "120",
    "--protocol", "replication-protocol",
]  # fmt: skip
# Clause (2), from boring to scary, and clause (7).
UNITS = ["_tools", "reports", "measures", "context"]
SEEDS = [1, 2, 3]
# Clause (9): these classes stop the runs; every other class is repeated.
STOPPING = {"internal", "egress", "model_mismatch"}
TRIES = 3
TIMEOUTS = 2

ROOT = Path.cwd()
ARCHIVE = ROOT / "regen" / "runs" / "replication"
HOST = socket.gethostname().split(".")[0]


def label(unit: str) -> str:
    """The name of a unit in run names (clause 14)."""
    return unit.lstrip("_")


def command(unit: str, seed: int, out: Path, canary: bool) -> list[str]:
    """The call of the driver for one try."""
    call = [
        str(Path(sys.executable).parent / "babregen"),
        "local",
        f"babregen.{unit}",
        "--model", MODEL,
        "--model-sha256", SHA256,
        *OPTIONS,
        "--seed", str(seed),
        "--host", HOST,
        "--out", str(out.relative_to(ROOT)),
    ]  # fmt: skip
    return call + (["--canary"] if canary else [])


def attempt(unit: str, seed: int, out: Path, canary: bool, dry: bool) -> dict:
    """Run one try, unless its run.toml exists, and return the run record."""
    record = out / "run.toml"
    if not record.is_file():
        call = command(unit, seed, out, canary)
        print("$ " + " ".join(call), flush=True)
        if dry:
            return {"status": "dry-run"}
        with open(f"{out}.log", "ab") as log:
            code = subprocess.run(
                call, stdout=log, stderr=subprocess.STDOUT, check=False
            ).returncode
        print(f"  exit code {code}", flush=True)
    if not record.is_file():
        sys.exit(
            f"STOP: {out.name} was refused before its first session; see {out}.log"
        )
    with open(record, "rb") as handle:
        return tomllib.load(handle)


def cell(name: str, unit: str, seed: int, dry: bool) -> str:
    """Run the tries of one cell and return how the cell ended."""
    classes: list[str] = []
    for k in range(1, TRIES + 1):
        run = attempt(unit, seed, ARCHIVE / f"{name}-try{k}", False, dry)
        if run["status"] == "dry-run":
            return "dry-run"
        if run["status"] == "completed":
            return f"completed in try {k}, accepted = {str(run['accepted']).lower()}"
        kind = str(run.get("abort_class", "unknown"))
        classes.append(kind)
        print(f"  {name}-try{k} aborted: {kind}", flush=True)
        if kind in STOPPING or kind == "unknown":
            sys.exit(f"STOP: {name}-try{k} aborted with class {kind}; clause (9)")
        if classes.count("timeout") == TIMEOUTS:
            return "timed out (" + ", ".join(classes) + ")"
    return "aborted (" + ", ".join(classes) + ")"


def main() -> None:
    if len(sys.argv) < 2 or sys.argv[1] not in ("canary", "runs"):
        sys.exit(__doc__)
    what, dry = sys.argv[1], "--dry-run" in sys.argv[2:]
    units = UNITS
    if "--units" in sys.argv[2:]:
        units = sys.argv[sys.argv.index("--units") + 1].split(",")
        if not set(units) <= set(UNITS):
            sys.exit(f"--units: not a unit of clause (2): {units}")
    if not (ROOT / "regen" / "decisions" / "replication-protocol.toml").is_file():
        sys.exit("start this script in the root of a clone of the freeze tag")
    ARCHIVE.mkdir(parents=True, exist_ok=True)
    if what == "canary":
        run = attempt("context", 1, ARCHIVE / f"canary-{LETTER}", True, dry)
        print(f"canary-{LETTER}: {run['status']}", flush=True)
        return
    cells = [(f"{label(u)}-{LETTER}-seed{s}", u, s) for u in units for s in SEEDS]
    if "context" in units:
        cells.append((f"context-{LETTER}-seed1-again", "context", 1))
    for name, unit, seed in cells:
        print(f"{name}: {cell(name, unit, seed, dry)}", flush=True)
    print(f"all {len(cells)} cells have ended", flush=True)


if __name__ == "__main__":
    main()
