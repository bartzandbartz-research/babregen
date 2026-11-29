# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Descriptive summary of the machine part, clause (15) of regen/decisions/study-protocol.toml.

Reads the run.toml of every run of clause (9), the files evaluations-<n>.txt (the lines
FAILED and ERROR below "babregen: failing evaluations"; where pytest stopped before it
collected a test, its last "E" line), the mutation reports, the
controls and rescore/summary.toml, and writes summary.toml next to this file. It derives
and judges nothing: every value is copied or summed from the archive. The verdicts of
clause (6) and the categories of clause (12) are no part of it. Standard library
only. Usage, from any directory:

    python regen/runs/study/summarize.py
"""

import json
import tomllib
from pathlib import Path

HERE = Path(__file__).resolve().parent
UNITS = ["tools", "jsonout", "reports", "measures", "context"]


def load(path: Path) -> dict:
    return tomllib.loads(path.read_text(encoding="utf-8"))


def failing(path: Path) -> list[str]:
    """The test ids that the score file lists as failing evaluations."""
    text = path.read_text(encoding="utf-8")
    _, found, tail = text.partition("babregen: failing evaluations")
    if not found:
        return []
    return [
        line.split(" ", 1)[1].strip()
        for line in tail.splitlines()
        if line.startswith(("FAILED ", "ERROR "))
    ]


def last_error(path: Path) -> str:
    """The last line of pytest that starts with "E ", for a score file without a listing."""
    lines = [
        line[1:].strip()
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.startswith("E ")
    ]
    return lines[-1] if lines else ""


def value(v) -> str:
    return json.dumps(v, ensure_ascii=False)


def main() -> None:
    out = [
        "# Written by summarize.py from the archive; see its docstring. Seconds and tokens are",
        "# sums over the sessions of a run, the report session included.",
        "",
    ]
    for unit in UNITS:
        m = load(HERE / "mutation" / f"{unit}.toml")
        survivors = [x["id"] for x in m["mutant"] if not x["killed"]]
        lines = [x["line"] for x in m["mutant"] if not x["killed"]]
        bundle = HERE / f"{unit}-e-seed1-try1" / "bundle.md"
        out += [
            "[[unit]]",
            f"name = {value(unit)}",
            f"unit = {value(m['unit'])}",
            f"bundle_bytes = {bundle.stat().st_size}",
            f"control_positive_accepted = {value(load(HERE / 'controls' / f'{unit}-positive' / 'run.toml')['accepted'])}",
            f"control_negative_accepted = {value(load(HERE / 'controls' / f'{unit}-negative' / 'run.toml')['accepted'])}",
            f"mutants_planted = {m['planted']}",
            f"mutants_killed = {m['killed']}",
            f"survivors = {value(survivors)}",
            f"survivor_lines = {value(lines)}",
            "",
        ]
    rescore = {r["name"]: r["result"] for r in load(HERE / "rescore" / "summary.toml")["run"]}
    for record in sorted(HERE.glob("*-e-seed*-try*/run.toml")):
        run, name = load(record), record.parent.name
        sessions = run.get("session", [])
        out += [
            "[[run]]",
            f"name = {value(name)}",
            f"unit = {value(run['unit'])}",
            f"seed = {run['generator']['seed']}",
            f"status = {value(run['status'])}",
        ]
        if "accepted" in run:
            out.append(f"accepted = {value(run['accepted'])}")
        out += [
            f"attempts = {len(run.get('attempt', []))}",
            f"sessions = {len(sessions)}",
            f"seconds = {round(sum(s['seconds'] for s in sessions), 1)}",
            f"prompt_tokens = {sum(s['prompt_tokens'] for s in sessions)}",
            f"completion_tokens = {sum(s['completion_tokens'] for s in sessions)}",
            f"started = {value(run['started'])}",
            f"finished = {value(run['finished'])}",
        ]
        if "final" in run:
            final = run["final"]
            out += [
                f"final_attempt = {final['attempt']}",
                f"unit_tests = {value([final['unit_tests_passed'], final['unit_tests_failed'], final['unit_tests_errors']])}  # passed, failed, errors",
                f"dependents = {value([final['dependents_passed'], final['dependents_failed']])}  # passed, failed",
            ]
        if name in rescore:
            out.append(f"reproduction = {value(rescore[name])}")
        out.append("")
        for a in run.get("attempt", []):
            out += ["[[run.attempt]]", f"n = {a['n']}", f"wrote_module = {value(a['wrote_module'])}"]
            if a["wrote_module"]:
                out += [
                    f"evaluations = {value([a['evaluations_passed'], a['evaluations_failed'], a['evaluations_errors']])}  # passed, failed, errors",
                ]
                scores = record.parent / f"evaluations-{a['n']}.txt"
                listed = failing(scores)
                out.append(f"failing = {value(listed)}")
                if not listed and a["evaluations_errors"]:
                    # pytest stopped before it collected a test (the candidate does not import)
                    out.append(f"error = {value(last_error(scores))}")
            else:
                out.append(f"candidate_class = {value(a['candidate_class'])}")
            out.append("")
    (HERE / "summary.toml").write_text("\n".join(out), encoding="utf-8")


if __name__ == "__main__":
    main()
