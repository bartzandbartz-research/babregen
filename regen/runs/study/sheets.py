# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The coding sheets of clause (12) of regen/decisions/study-protocol.toml.

Writes one sheet coding/sheets/NAME.md for every completed run of clause (9) that was not
accepted. A sheet is filled from run.toml and from the score files of the run only:
per attempt the counts of the evaluations, the failing evaluations as evaluations-<n>.txt
lists them below "babregen: failing evaluations" with the first line of each failure, or,
where pytest ended before it listed one, its last line that starts with "E"; the class of
a reply that wrote no module; for the final candidate the lines of dependents.txt and the
counts of the unit tests. A sheet holds no text of a model (no reply, no report.md, no
candidate) and no proposed category or cause. Standard library only. Usage, from any
directory, after the last run:

    python regen/runs/study/sheets.py
"""

import tomllib
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "coding" / "sheets"
MARK = "babregen: failing evaluations"


def failures(path: Path) -> list[tuple[str, str]]:
    """(the FAILED or ERROR line, the first line below it) for every listed failure."""
    text = path.read_text(encoding="utf-8")
    _, found, tail = text.partition(MARK)
    if not found:
        return []
    items: list[tuple[str, str]] = []
    lines = tail.splitlines()
    for i, line in enumerate(lines):
        if line.startswith(("FAILED ", "ERROR ")):
            first = ""
            if i + 1 < len(lines) and lines[i + 1].startswith((" ", "\t")):
                first = lines[i + 1].strip()
            items.append((line.strip(), first))
    return items


def last_error(path: Path) -> str:
    """The last line of the score file that starts with "E "."""
    found = [
        line[1:].strip()
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.startswith("E ")
    ]
    return found[-1] if found else ""


def code(text: str) -> str:
    """One line as inline code; a backquote in it is kept readable."""
    return "`` " + text + " ``" if "`" in text else "`" + text + "`"


def sheet(record: Path) -> str:
    run = tomllib.loads(record.read_text(encoding="utf-8"))
    directory, name = record.parent, record.parent.name
    final = run.get("final")
    out = [
        f"# Coding sheet: {name}",
        "",
        "Filled by `sheets.py` from `run.toml` and the score files of the run. It holds no",
        "text of a model and no proposed category or cause. The codebook is",
        "`coding/CODEBOOK.md`; the run directory is `" + name + "/`.",
        "",
        "## Run",
        "",
        f"- unit: `babregen.{run['unit']}`",
        f"- seed: {run['generator']['seed']}",
        f"- base commit: `{run['base']['commit']}`",
        f"- status: {run['status']}; accepted: {str(run['accepted']).lower()}; rule: {run['rule']}",
        f"- attempts: {len(run.get('attempt', []))}",
        "- final attempt: " + (str(final["attempt"]) if final else "none (no attempt wrote a module)"),
        "",
    ]
    for a in run.get("attempt", []):
        n = a["n"]
        mark = " (final)" if final and final["attempt"] == n else ""
        out += [f"## Attempt {n}{mark}", ""]
        if not a["wrote_module"]:
            out += [f"- wrote no module; class of the reply: `{a['candidate_class']}`", ""]
            continue
        scores = directory / f"evaluations-{n}.txt"
        out += [
            f"- candidate: `{name}/{run['unit']}-{n}.py`; score file: `{name}/evaluations-{n}.txt`",
            f"- evaluations: {a['evaluations_passed']} passed, {a['evaluations_failed']} failed, "
            f"{a['evaluations_errors']} errors",
        ]
        listed = failures(scores)
        if listed:
            out += ["", "Failing evaluations, each with the first line of its failure:", ""]
            for head, first in listed:
                out.append(f"- {code(head)}")
                if first:
                    out.append(f"  - {code(first)}")
        elif a["evaluations_failed"] or a["evaluations_errors"]:
            out += [
                "",
                "The score file lists no failing evaluation. Its last line that starts with \"E\":",
                "",
                f"- {code(last_error(scores))}",
            ]
        out.append("")
    if final:
        out += [
            "## Final candidate: unit tests and dependents",
            "",
            f"- unit tests: {final['unit_tests_passed']} passed, {final['unit_tests_failed']} failed, "
            f"{final['unit_tests_errors']} errors (`{name}/unit_tests.txt`; no criterion of accept/1)",
            f"- dependents: {final['dependents_passed']} passed, {final['dependents_failed']} failed "
            f"(`{name}/dependents.txt`)",
            "",
        ]
        dependents = directory / "dependents.txt"
        if dependents.is_file():
            rows = [
                line.strip()
                for line in dependents.read_text(encoding="utf-8").splitlines()
                if line.startswith(("PASS", "FAIL"))
            ]
            out += [f"- {code(row)}" for row in rows] + [""]
    return "\n".join(out)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for record in sorted(HERE.glob("*-e-seed*-try*/run.toml")):
        run = tomllib.loads(record.read_text(encoding="utf-8"))
        if run["status"] != "completed" or run.get("accepted"):
            continue
        (OUT / f"{record.parent.name}.md").write_text(sheet(record), encoding="utf-8")
        print("sheet", record.parent.name)


if __name__ == "__main__":
    main()
