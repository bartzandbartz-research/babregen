# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The results of the long commands, read from the files that the commands wrote.

A long job runs ``mutate``, ``score`` or ``local`` as a subprocess. When it has ended, the
functions here read what the command wrote below ``regen/runs/``, the mutation report or
``run.toml``, and make the tables, the texts and the list of files of the result page from
those files; nothing is taken from the terminal output. The overview finds the same files
again after a restart of the server, so the job record is not the only place of a result.
"""

from __future__ import annotations

import os
import tomllib
from collections.abc import Callable
from pathlib import Path

from babregen.ui.jobs import Outcome

__all__ = [
    "MAX_DIFFS",
    "MAX_FILES",
    "collect_local",
    "collect_mutate",
    "collect_score",
    "free_path",
    "run_dirs",
]

MAX_FILES = 200
"""The most files of one run that a job lists for its commit button. A run with more lists
none and says how many there are; nothing is cut silently."""

MAX_DIFFS = 20
"""How many survivors of a mutation report are shown with their diff."""

_NOT_RUNS = ("mutate", "gate", "coding", "context", "schemas")


def free_path(directory: Path, stem: str, suffix: str) -> Path:
    """A path in `directory` that does not exist: ``stem+suffix``, else ``stem-r2+suffix``,
    ``-r3``, so that a repeated run never overwrites an earlier one."""
    path, k = directory / f"{stem}{suffix}", 2
    while path.exists():
        path, k = directory / f"{stem}-r{k}{suffix}", k + 1
    return path


def _toml(path: Path) -> dict:
    return tomllib.loads(path.read_text(encoding="utf-8"))


def _files_below(root: Path, directory: Path) -> list[str]:
    """Every file below `directory`, as paths below the project; a ``sealed`` or
    ``proposals`` directory is not entered."""
    found: list[str] = []
    for here, dirs, files in os.walk(directory):
        dirs[:] = sorted(d for d in dirs if d not in ("sealed", "proposals"))
        found += [
            (Path(here) / name).relative_to(root).as_posix() for name in sorted(files)
        ]
    return found


def collect_mutate(root: Path, out: str) -> Callable[[int], Outcome]:
    """The collector of a ``mutate`` job that was told to write the report `out`."""

    def collect(code: int) -> Outcome:
        path = root / out
        if not path.is_file():
            return Outcome(message="The command wrote no report.")
        data = _toml(path)
        planted, killed = int(data["planted"]), int(data["killed"])
        survivors = [m for m in data.get("mutant", []) if not m.get("killed")]
        facts = [[
            data["unit"], data["module"], planted, killed, len(survivors),
            "yes" if data.get("dirty") else "no", str(data.get("base", ""))[:12],
        ]]  # fmt: skip
        tables = [
            {
                "title": "Mutation report",
                "headers": [
                    "unit",
                    "module",
                    "planted",
                    "killed",
                    "survivors",
                    "dirty",
                    "base",
                ],
                "rows": facts,
            }
        ]
        texts = []
        if survivors:
            rows = [
                [
                    m["id"],
                    m["line"],
                    m["operator"],
                    f"{m['original']} -> {m['mutated']}",
                ]
                for m in survivors
            ]
            tables.append(
                {
                    "title": "Survivors",
                    "headers": ["id", "line", "operator", "change"],
                    "rows": rows,
                }
            )
            texts = [
                {
                    "title": f"{m['id']} at line {m['line']}",
                    "text": str(m.get("diff", "")),
                }
                for m in survivors[:MAX_DIFFS]
            ]
        return Outcome(
            summary=f"{killed} of {planted} mutants killed",
            message=f"The report is {out}.",
            tables=tuple(tables),
            texts=tuple(texts),
            files=(out,),
        )

    return collect


def _run_tables(data: dict) -> tuple[dict, ...]:
    head = [
        [
            data.get("unit", ""), data.get("protocol", ""), data.get("status", ""),
            str(data.get("accepted", "")), data.get("rule", ""),
            data.get("abort_class", ""), data.get("abort_reason", ""),
        ]
    ]  # fmt: skip
    tables = [
        {
            "title": "Run",
            "headers": [
                "unit",
                "protocol",
                "status",
                "accepted",
                "rule",
                "abort class",
                "abort reason",
            ],
            "rows": head,
        }
    ]
    attempts = [
        [a.get("n"), a.get("wrote_module"), a.get("evaluations_passed", ""),
         a.get("evaluations_failed", ""), a.get("evaluations_errors", "")]
        for a in data.get("attempt", [])
    ]  # fmt: skip
    if attempts:
        tables.append(
            {
                "title": "Attempts",
                "headers": [
                    "attempt",
                    "wrote a module",
                    "evaluations passed",
                    "failed",
                    "errors",
                ],
                "rows": attempts,
            }
        )
    final = data.get("final")
    if final:
        keys = ("attempt", "unit_tests_passed", "unit_tests_failed", "unit_tests_errors",
                "dependents_passed", "dependents_failed")  # fmt: skip
        tables.append(
            {
                "title": "Final module",
                "headers": list(keys),
                "rows": [[final.get(k, "") for k in keys]],
            }
        )
    return tuple(tables)


def _run_outcome(root: Path, directories: list[str]) -> Outcome:
    if not directories:
        return Outcome(message="The command wrote no run directory.")
    first = root / directories[0] / "run.toml"
    data = _toml(first) if first.is_file() else {}
    if data.get("status") == "aborted":
        summary = f"aborted: {data.get('abort_class', '')}"
    elif "accepted" in data:
        summary = "accepted" if data["accepted"] else "rejected"
    else:
        summary = str(data.get("status", "finished"))
    files = [f for d in directories for f in _files_below(root, root / d)]
    message = "The run is " + ", ".join(directories) + "."
    if len(files) > MAX_FILES:
        # No silent cut: a list that leaves files out would let one commit take part of a run.
        message += (
            f" It wrote {len(files)} files, more than the {MAX_FILES} that the commit button "
            "of one job handles, so none is listed and there is no button. Commit them "
            "in a terminal."
        )
        files = []
    return Outcome(
        summary=summary,
        message=message,
        tables=_run_tables(data),
        files=tuple(files),
    )


def collect_score(root: Path, out: str) -> Callable[[int], Outcome]:
    """The collector of a ``score`` job that was told to write the run directory `out`."""
    return lambda code: _run_outcome(
        root, [out] if (root / out / "run.toml").is_file() else []
    )


def run_dirs(root: Path) -> set[str]:
    """The directories directly below ``regen/runs/`` that are no fixed place of another
    kind of result: the run directories, also one that a stopped command left without a
    ``run.toml``."""
    base = root / "regen" / "runs"
    if not base.is_dir():
        return set()
    return {
        p.relative_to(root).as_posix()
        for p in base.iterdir()
        if p.is_dir() and p.name not in _NOT_RUNS
    }


def collect_local(root: Path, before: set[str]) -> Callable[[int], Outcome]:
    """The collector of a ``local`` job: the run directories that are new since `before`."""
    return lambda code: _run_outcome(root, sorted(run_dirs(root) - before))
