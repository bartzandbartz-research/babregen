# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Score every unit of this repository against its own module.

The module of a unit is the positive control of its evaluations: `babregen score` must
accept it. The test suite cannot show that, because it runs in the environment of the
developer, with every plugin and the whole ``PATH``. Scoring runs the evaluation files a
unit lists with a fixed ``PATH``, no plugin autoload and a fixed hash seed, and its rule
does not accept an evaluation that was skipped. An evaluation that needs a tool the unit
does not declare in ``requires`` is green in the test suite and rejects the unit here.

It is invoked by ``make regen-score``.

Usage:
    uv run python scripts/score_units.py [--timeout SECONDS] [UNIT ...]

Exit code 0 if every unit is accepted, 1 otherwise.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
import time
import tomllib
from pathlib import Path

from babregen.spec import load_spec

ROOT = Path(__file__).resolve().parent.parent


def _counts(record: Path) -> str:
    """The counts of the one attempt and of the final module, as ``run.toml`` holds them."""
    data = tomllib.loads(record.read_text(encoding="utf-8"))
    attempt = (data.get("attempt") or [{}])[0]
    names = ("passed", "failed", "errors", "skipped")
    shown = [f"{attempt.get(f'evaluations_{name}', 0)} {name}" for name in names]
    failed = data.get("final", {}).get("dependents_failed", 0)
    return ", ".join(shown) + (f", {failed} dependents failed" if failed else "")


def main(argv: list[str] | None = None) -> int:
    """Score the named units, or all of them, and print one line for each."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("units", nargs="*", metavar="UNIT")
    parser.add_argument(
        "--timeout",
        type=float,
        default=900.0,
        help="seconds each pytest run may take (default: 900; the evaluations of the "
        "judge take longer than the 120 s of a scoring)",
    )
    args = parser.parse_args(argv)
    spec = load_spec(ROOT)
    unknown = [name for name in args.units if name not in spec.units]
    if unknown:
        print(f"score_units: no such unit: {', '.join(unknown)}", file=sys.stderr)
        return 2
    rejected = []
    with tempfile.TemporaryDirectory(prefix="babregen-score-units-") as tmp:
        for name in args.units or sorted(spec.units):
            unit = spec.units[name]
            out = Path(tmp) / name
            start = time.monotonic()
            done = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "babregen",
                    "score",
                    name,
                    unit.path,
                    "--timeout",
                    str(args.timeout),
                    "--out",
                    str(out),
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            record = out / "run.toml"
            if record.is_file():
                said = _counts(record)
            else:  # no verdict: a missing tool, a dirty tree, a usage error
                lines = (done.stdout + done.stderr).strip().splitlines()
                said = lines[-1] if lines else "no output"
            verdict = {0: "accepted", 1: "REJECTED"}.get(
                done.returncode, f"NO VERDICT (exit {done.returncode})"
            )
            seconds = time.monotonic() - start
            print(f"{name}: {verdict}, {said} ({seconds:.0f} s)", flush=True)
            if done.returncode != 0:
                rejected.append(name)
    total = len(args.units or spec.units)
    print(f"score_units: {total - len(rejected)} of {total} units accepted")
    for name in rejected:
        print(f"  not accepted: {name}")
    return 1 if rejected else 0


if __name__ == "__main__":
    sys.exit(main())
