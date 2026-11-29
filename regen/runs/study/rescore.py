# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Reproduction, clause (11) of regen/decisions/study-protocol.toml.

Every archived final candidate of a run of clause (9) is scored again with
`babregen score UNIT CANDIDATE --base <base commit of the run> --timeout <scoring timeout
of the run> --out regen/runs/study/rescore/NAME`, and the new run.toml is compared
with the record of the run: the verdict, the exit code, the hash of the candidate, the
evaluation counts of its attempt, the unit-test and dependent counts of [final], and the
scoring environment of [tool]. The comparison follows the loop of docs/drivers.qmd
(section "Scoring a whole archive again"), restricted to the final candidate as the clause
says. Usage, from the root of the clone of the tag, after the last run:

    .venv/bin/python regen/runs/study/rescore.py

Writes rescore/NAME/, rescore/NAME.log and rescore/summary.toml. The exit code is the
number of runs that differ. Standard library only. It is rescore.py of the pilot
(regen/runs/replication/, branch archive/v1) with the paths of this study.
"""

import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path.cwd()
ARCHIVE = ROOT / "regen" / "runs" / "study"
OUT = ARCHIVE / "rescore"
COUNTS = ("sha256", "evaluations_passed", "evaluations_failed", "evaluations_errors")
FINAL = (
    "sha256",
    "unit_tests_passed", "unit_tests_failed", "unit_tests_errors",
    "dependents_passed", "dependents_failed",
)  # fmt: skip


def main() -> None:
    OUT.mkdir(exist_ok=True)
    lines, differ = [], 0
    for record in sorted(ARCHIVE.glob("*-e-seed*-try*/run.toml")):
        name = record.parent.name
        run = tomllib.loads(record.read_text(encoding="utf-8"))
        skip = (
            "the run was aborted" if run["status"] != "completed"
            else "the run wrote no module" if "final" not in run
            else None
        )  # fmt: skip
        entry = ["[[run]]", f'name = "{name}"']
        if skip:
            entry += ['result = "skipped"', f'reason = "{skip}"']
            print("skipped", name, f"({skip})", flush=True)
            lines += entry + [""]
            continue
        n = run["final"]["attempt"]
        (candidate,) = record.parent.glob(f"*-{n}.py")
        call = [
            str(Path(sys.executable).parent / "babregen"), "score",
            f"babregen.{run['unit']}", str(candidate.relative_to(ROOT)),
            "--base", run["base"]["commit"],
            "--timeout", str(run["tool"]["scoring_timeout_s"]),
            "--out", str((OUT / name).relative_to(ROOT)),
        ]  # fmt: skip
        with open(OUT / f"{name}.log", "wb") as log:
            log.write(("$ " + " ".join(call) + "\n").encode())
            log.flush()
            code = subprocess.run(
                call, stdout=log, stderr=subprocess.STDOUT, check=False
            ).returncode
        problems = []
        again_file = OUT / name / "run.toml"
        if not again_file.is_file():
            problems.append("score was refused")
        else:
            again = tomllib.loads(again_file.read_text(encoding="utf-8"))
            attempt = next(a for a in run["attempt"] if a["n"] == n)
            for key in ("python", "pytest", "packages_sha256"):
                if again["tool"][key] != run["tool"][key]:
                    problems.append(f"{key} is not that of the run")
            if again["babregen_version"] != run["babregen_version"]:
                problems.append("babregen_version is not that of the run")
            if again["base"]["commit"] != run["base"]["commit"]:
                problems.append("base commit is not that of the run")
            if any(again["attempt"][0][k] != attempt[k] for k in COUNTS):
                problems.append("evaluations of the final attempt")
            if any(again["final"][k] != run["final"][k] for k in FINAL):
                problems.append("unit tests or dependents of [final]")
            if again["accepted"] != run["accepted"]:
                problems.append("verdict")
            if code != (0 if run["accepted"] else 1):
                problems.append(f"exit code {code}")
        result = "DIFFERS" if problems else "reproduced"
        entry += [
            f'result = "{result}"',
            f"accepted = {str(run['accepted']).lower()}",
            f"final_attempt = {n}",
            f'candidate = "{candidate.relative_to(ARCHIVE).as_posix()}"',
            f"exit_code = {code}",
        ]
        if problems:
            entry.append("problems = [" + ", ".join(f'"{p}"' for p in problems) + "]")
        print(result, name, "; ".join(problems), flush=True)
        differ += bool(problems)
        lines += entry + [""]
    (OUT / "summary.toml").write_text("\n".join(lines), encoding="utf-8")
    sys.exit(differ)


if __name__ == "__main__":
    main()
