# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Read a run directory for review: the record, the final attempt and the failures.

A run directory is what ``babregen score`` or ``babregen run`` wrote. This module reads
it and nothing else: ``run.toml``, the failing evaluations that the runner printed into
``evaluations-<n>.txt`` after the line `SUMMARY`, the dependents that failed, and the
list of files. It never judges and never writes.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import babregen._git as _git  # noqa: PLR0402 - the check reads "from babregen import" as the root package
from babregen._tools import ConfigurationError, read_toml
from babregen.judge import sha256

__all__ = [
    "SUMMARY",
    "Attempt",
    "Failure",
    "Run",
    "candidate_file",
    "dependents_failures",
    "evaluation_failures",
    "evaluation_outcomes",
    "evaluation_skips",
    "failing_evaluations",
    "failure_kind",
    "file_at",
    "read_run",
    "runs_document",
    "session_replies",
]

SUMMARY = "babregen: failing evaluations"
"""The line after which ``evaluations-<n>.txt`` lists the failing evaluations: the text
that the runner prints (a pinned part of the stability contract)."""

_PROGRESS = re.compile(
    r"^([.FEsxX]+) +\[ *\d+%\]$", re.MULTILINE
)  # a progress line of pytest -q
_SKIPPED = "babregen: skipped evaluations"  # the line of the judge before the skips
_INDENT = "    "


@dataclass(frozen=True)
class Failure:
    """One failing evaluation as the runner printed it.

    Attributes:
        kind (str): ``FAILED`` or ``ERROR``.
        nodeid (str): The pytest node id.
        crash (tuple[str, ...]): The crash lines, at most 10, without their indent.

    Examples:
        ```{python}
        from babregen.review.runs import failing_evaluations

        text = "5 failed in <time>\\nbabregen: failing evaluations\\nFAILED t.py::a\\n    t.py:3: assert 1 == 2\\n"
        print(failing_evaluations(text))
        ```
    """

    kind: str
    nodeid: str
    crash: tuple[str, ...]


@dataclass(frozen=True)
class Attempt:
    """One ``[[attempt]]`` of ``run.toml``.

    Attributes:
        n (int): Position of the attempt, from 1.
        wrote_module (bool): Whether a module was written and evaluated.
        evaluations_passed (int): Evaluations that passed; 0 if no module was written.
        evaluations_failed (int): Evaluations that failed; 0 if none was written.
        evaluations_errors (int): Evaluation errors; 0 if none was written.
        candidate_class (str): Why no module was evaluated (``no_module``,
            ``truncated``, ...); empty if one was, and always empty for ``score`` runs.
        evaluations_skipped (int): Evaluations that did not run to a verdict, for which the
            rule ``accept/2`` rejects a run; 0 if none was written and for a run record of
            a release before 0.17.0, which has no such count.

    Examples:
        ```{python}
        from babregen.review.runs import Attempt

        print(Attempt(1, True, 5, 5, 0, ""))
        ```
    """

    n: int
    wrote_module: bool
    evaluations_passed: int
    evaluations_failed: int
    evaluations_errors: int
    candidate_class: str
    evaluations_skipped: int = 0


@dataclass(frozen=True)
class Run:
    """A run directory, read.

    Attributes:
        path (Path): The directory.
        name (str): Its name.
        record (dict[str, object]): The parsed ``run.toml``.
        run_sha256 (str): SHA-256 of ``run.toml``.
        protocol (str): ``score``, ``regeneration`` or ``canary``.
        unit (str): The unit stem.
        base (str): The commit the run judged against.
        status (str): ``completed`` or ``aborted``.
        accepted (bool | None): The verdict, ``None`` if the run has none.
        final_attempt (int | None): The attempt of the final module, ``None`` if there
            is none.
        attempts (tuple[Attempt, ...]): The attempts in order.
        has_report (bool): Whether ``report.md`` exists.
        files (tuple[str, ...]): The names of the files in the directory, sorted.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen.review.runs import read_run

        record = (
            'unit = "calc"\\nprotocol = "score"\\nstatus = "completed"\\n'
            '[base]\\ncommit = "' + "a" * 40 + '"\\n[final]\\nattempt = 1\\n'
            "[[attempt]]\\nn = 1\\nwrote_module = true\\n"
        )

        with TemporaryDirectory() as tmp:
            (Path(tmp) / "run.toml").write_text(record)
            print(read_run(Path(tmp)).files)
        ```
    """

    path: Path
    name: str
    record: dict[str, object]
    run_sha256: str
    protocol: str
    unit: str
    base: str
    status: str
    accepted: bool | None
    final_attempt: int | None
    attempts: tuple[Attempt, ...]
    has_report: bool
    files: tuple[str, ...]

    @property
    def final(self) -> Attempt | None:
        """The final attempt, or ``None``."""
        return self.attempt(self.final_attempt) if self.final_attempt else None

    def attempt(self, n: int) -> Attempt:
        """The attempt `n`.

        Raises:
            ConfigurationError: If the run has no such attempt.
        """
        for attempt in self.attempts:
            if attempt.n == n:
                return attempt
        raise ConfigurationError(f"{self.path}: the run has no attempt {n}")


def _int(table: dict[str, object], key: str) -> int:
    value = table.get(key, 0)
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def read_run(path: Path) -> Run:
    """Read the run directory `path`.

    Args:
        path: A directory with a ``run.toml``.

    Returns:
        Run: The run.

    Raises:
        ConfigurationError: If there is no readable ``run.toml`` or it lacks ``unit``,
            ``protocol``, ``status`` or ``[base]``.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen.review.runs import read_run

        record = (
            'unit = "calc"\\nprotocol = "score"\\nstatus = "completed"\\n'
            'accepted = false\\n[base]\\ncommit = "' + "a" * 40 + '"\\n'
            '[final]\\nattempt = 1\\n[[attempt]]\\nn = 1\\nwrote_module = true\\n'
            "evaluations_passed = 5\\nevaluations_failed = 5\\nevaluations_errors = 0\\n"
        )
        with TemporaryDirectory() as tmp:
            (Path(tmp) / "run.toml").write_text(record)
            run = read_run(Path(tmp))
            print(run.protocol, run.final_attempt, run.final.evaluations_failed)
        ```
    """
    file = path / "run.toml"
    record = read_toml(file, "the run record")
    try:
        base = record["base"]["commit"]
        unit, protocol, status = record["unit"], record["protocol"], record["status"]
    except (KeyError, TypeError) as exc:
        raise ConfigurationError(f"{file}: not a run record (missing {exc})") from exc
    attempts = tuple(
        Attempt(
            n=_int(table, "n"),
            wrote_module=table.get("wrote_module") is True,
            evaluations_passed=_int(table, "evaluations_passed"),
            evaluations_failed=_int(table, "evaluations_failed"),
            evaluations_errors=_int(table, "evaluations_errors"),
            candidate_class=str(table.get("candidate_class", "")),
            evaluations_skipped=_int(table, "evaluations_skipped"),
        )
        for table in record.get("attempt", [])
    )
    final = record.get("final", {}).get("attempt")
    accepted = record.get("accepted")
    return Run(
        path=path,
        name=path.name,
        record=record,
        run_sha256=sha256(file),
        protocol=protocol,
        unit=unit,
        base=base,
        status=status,
        accepted=accepted if isinstance(accepted, bool) else None,
        final_attempt=final if isinstance(final, int) else None,
        attempts=attempts,
        has_report=(path / "report.md").is_file(),
        files=tuple(sorted(p.name for p in path.iterdir() if p.is_file())),
    )


def failing_evaluations(text: str) -> tuple[Failure, ...]:
    """Parse the block of failing evaluations of an ``evaluations-<n>.txt``.

    The block opens with the line `SUMMARY` (the last one counts) and holds lines
    ``FAILED <nodeid>`` or ``ERROR <nodeid>``, each followed by indented crash lines.

    Args:
        text: The content of ``evaluations-<n>.txt``.

    Returns:
        tuple[Failure, ...]: The failures in the order printed; empty if there is no block.

    Examples:
        ```{python}
        from babregen.review.runs import failing_evaluations

        text = "babregen: failing evaluations\\nERROR t.py\\n    ImportError: no module\\n"
        print(failing_evaluations(text)[0].crash)
        ```
    """
    return _block(text, SUMMARY, ("FAILED", "ERROR"))


def _block(text: str, opening: str, kinds: tuple[str, ...]) -> tuple[Failure, ...]:
    """The entries after the last line `opening`: ``<kind> <nodeid>`` and indented lines."""
    lines = text.splitlines()
    starts = [i for i, line in enumerate(lines) if line == opening]
    if not starts:
        return ()
    found: list[Failure] = []
    kind = nodeid = ""
    crash: list[str] = []
    for line in [*lines[starts[-1] + 1 :], ""]:
        head = line.split(" ", 1)
        if line.startswith(_INDENT) and nodeid:
            crash.append(line[len(_INDENT) :])
            continue
        if nodeid:
            found.append(Failure(kind, nodeid, tuple(crash)))
            nodeid, crash = "", []
        if head[0] in kinds and len(head) == 2:
            kind, nodeid = head
        else:
            break
    return tuple(found)


def evaluation_failures(run: Run, n: int | None = None) -> tuple[Failure, ...]:
    """The failing evaluations of an attempt of `run`.

    Args:
        run: The run.
        n: The attempt; the final attempt if omitted.

    Returns:
        tuple[Failure, ...]: What ``evaluations-<n>.txt`` lists; empty if the run has no
            such attempt or the file is missing.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen.review.runs import read_run

        record = (
            'unit = "calc"\\nprotocol = "score"\\nstatus = "completed"\\n'
            '[base]\\ncommit = "' + "a" * 40 + '"\\n[final]\\nattempt = 1\\n'
            "[[attempt]]\\nn = 1\\nwrote_module = true\\n"
        )
        from babregen.review.runs import evaluation_failures

        text = "babregen: failing evaluations\\nFAILED t.py::a\\n    t.py:3: boom\\n"
        with TemporaryDirectory() as tmp:
            (Path(tmp) / "run.toml").write_text(record)
            (Path(tmp) / "evaluations-1.txt").write_text(text)
            print(evaluation_failures(read_run(Path(tmp)))[0].nodeid)
        ```
    """
    n = n or run.final_attempt
    file = run.path / f"evaluations-{n}.txt"
    if not n or not file.is_file():
        return ()
    return failing_evaluations(file.read_text(encoding="utf-8"))


def evaluation_outcomes(run: Run, n: int | None = None) -> str:
    """The outcome of every evaluation of an attempt of `run`, in the order pytest ran them.

    The judge runs pytest quietly, so ``evaluations-<n>.txt`` holds progress lines: one
    character for each evaluation (``.`` passed, ``F`` failed, ``E`` error, ``s`` skipped,
    ``x`` and ``X`` expected failures) and the percentage in brackets. The lines before
    the block `SUMMARY` are joined. The file names only the evaluations that failed, so a
    position has a name only where the reader matches it with `evaluation_failures`.

    Args:
        run: The run.
        n: The attempt; the final attempt if omitted.

    Returns:
        str: One character for each evaluation; empty if the run has no such attempt, the
            file is missing or it holds no progress line.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen.review.runs import evaluation_outcomes, read_run

        record = (
            'unit = "calc"\\nprotocol = "score"\\nstatus = "completed"\\n'
            '[base]\\ncommit = "' + "a" * 40 + '"\\n[final]\\nattempt = 1\\n'
            "[[attempt]]\\nn = 1\\nwrote_module = true\\n"
        )
        text = ".F.                    [100%]\\n1 failed, 2 passed in <time>\\n"
        with TemporaryDirectory() as tmp:
            (Path(tmp) / "run.toml").write_text(record)
            (Path(tmp) / "evaluations-1.txt").write_text(text)
            print(evaluation_outcomes(read_run(Path(tmp))))
        ```
    """
    n = n or run.final_attempt
    file = run.path / f"evaluations-{n}.txt"
    if not n or not file.is_file():
        return ""
    text = file.read_text(encoding="utf-8")
    return "".join(_PROGRESS.findall(text.split(f"\n{SUMMARY}\n", 1)[0]))


def evaluation_skips(run: Run, n: int | None = None) -> tuple[Failure, ...]:
    """The evaluations of an attempt of `run` that did not run to a verdict.

    The judge of babregen 0.17.0 lists them in ``evaluations-<n>.txt`` after the line
    ``babregen: skipped evaluations``, each as ``SKIPPED <nodeid>`` with the reason on
    indented lines, and its rule ``accept/2`` rejects a run that has one.

    Args:
        run: The run.
        n: The attempt; the final attempt if omitted.

    Returns:
        tuple[Failure, ...]: The entries, of kind ``SKIPPED``, with the reason as ``crash``;
            empty if the run has no such attempt, the file is missing or it lists none.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen.review.runs import evaluation_skips, read_run

        record = (
            'unit = "calc"\\nprotocol = "score"\\nstatus = "completed"\\n'
            '[base]\\ncommit = "' + "a" * 40 + '"\\n[final]\\nattempt = 1\\n'
            "[[attempt]]\\nn = 1\\nwrote_module = true\\nevaluations_skipped = 1\\n"
        )
        text = "babregen: skipped evaluations\\nSKIPPED t.py::a\\n    skipped: no node\\n"
        with TemporaryDirectory() as tmp:
            (Path(tmp) / "run.toml").write_text(record)
            (Path(tmp) / "evaluations-1.txt").write_text(text)
            run = read_run(Path(tmp))
            print(run.final.evaluations_skipped, evaluation_skips(run)[0].crash)
        ```
    """
    n = n or run.final_attempt
    file = run.path / f"evaluations-{n}.txt"
    if not n or not file.is_file():
        return ()
    return _block(file.read_text(encoding="utf-8"), _SKIPPED, ("SKIPPED",))


def dependents_failures(run: Run) -> tuple[str, ...]:
    """The lines ``FAIL ...`` of ``dependents.txt``, without the word ``FAIL``.

    Args:
        run: The run.

    Returns:
        tuple[str, ...]: One entry per failed dependent; empty if there is none or the
            file is missing.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen.review.runs import read_run

        record = (
            'unit = "calc"\\nprotocol = "score"\\nstatus = "completed"\\n'
            '[base]\\ncommit = "' + "a" * 40 + '"\\n[final]\\nattempt = 1\\n'
            "[[attempt]]\\nn = 1\\nwrote_module = true\\n"
        )
        from babregen.review.runs import dependents_failures

        with TemporaryDirectory() as tmp:
            (Path(tmp) / "run.toml").write_text(record)
            (Path(tmp) / "dependents.txt").write_text("PASS a\\nFAIL docs b\\n")
            print(dependents_failures(read_run(Path(tmp))))
        ```
    """
    file = run.path / "dependents.txt"
    if not file.is_file():
        return ()
    return tuple(
        line[5:]
        for line in file.read_text(encoding="utf-8").splitlines()
        if line.startswith("FAIL ")
    )


def failure_kind(run: Run) -> tuple[str, ...]:
    """What failed in a run, as names: two failed runs with equal names are of one kind.

    The names are taken from the final attempt, in four steps. A run without a final
    module has ``no module``. Else it has the node ids of the evaluations that failed or
    did not run, each without the values of its parameters in ``[...]``. A run that no
    evaluation rejected has the failed dependents, each as ``dependent: <name>``. A run
    that lists neither, such as one that ran out of time, has ``no failure is listed``.
    Unit tests are left out, since they do not decide the verdict.

    Args:
        run: The run.

    Returns:
        tuple[str, ...]: The sorted names, each once.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen.review.runs import failure_kind, read_run

        record = (
            'unit = "calc"\\nprotocol = "score"\\nstatus = "completed"\\n'
            '[base]\\ncommit = "' + "a" * 40 + '"\\n[final]\\nattempt = 1\\n'
            "[[attempt]]\\nn = 1\\nwrote_module = true\\n"
        )
        text = "babregen: failing evaluations\\nFAILED t.py::a[1]\\nFAILED t.py::a[2]\\n"
        with TemporaryDirectory() as tmp:
            (Path(tmp) / "run.toml").write_text(record)
            (Path(tmp) / "evaluations-1.txt").write_text(text)
            print(failure_kind(read_run(Path(tmp))))
        ```
    """
    if run.final is None:
        return ("no module",)
    found = (*evaluation_failures(run), *evaluation_skips(run))
    names = {re.sub(r"\[.*\]$", "", f.nodeid) for f in found}
    if not names:
        names = {f"dependent: {name}" for name in dependents_failures(run)}
    return tuple(sorted(names)) or ("no failure is listed",)


def candidate_file(run: Run, n: int) -> Path | None:
    """The kept module of attempt `n` (``<stem>-<n>.py``), or ``None``.

    Args:
        run: The run.
        n: The attempt.

    Returns:
        Path | None: The file, if exactly one ``*-<n>.py`` exists in the directory.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen.review.runs import read_run

        record = (
            'unit = "calc"\\nprotocol = "score"\\nstatus = "completed"\\n'
            '[base]\\ncommit = "' + "a" * 40 + '"\\n[final]\\nattempt = 1\\n'
            "[[attempt]]\\nn = 1\\nwrote_module = true\\n"
        )
        from babregen.review.runs import candidate_file

        with TemporaryDirectory() as tmp:
            (Path(tmp) / "run.toml").write_text(record)
            (Path(tmp) / "calc-1.py").write_text("X = 1\\n")
            print(candidate_file(read_run(Path(tmp)), 1).name)
        ```
    """
    found = sorted(run.path.glob(f"*-{n}.py"))
    return found[0] if len(found) == 1 else None


def file_at(root: Path, commit: str, path: str) -> str:
    """The text of a project file at `commit`, wherever the project lies in its repository.

    Args:
        root: The project root; it may be a subfolder of the repository.
        commit: A commit-ish, usually ``[base].commit`` of a run.
        path: The file, relative to `root`, with ``/`` separators.

    Returns:
        str: The content.

    Raises:
        ConfigurationError: If the file does not exist at `commit`.

    Examples:
        ```{python}
        import subprocess
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import make_sample_repo
        from babregen.review.runs import file_at

        with TemporaryDirectory() as tmp:
            root = make_sample_repo(Path(tmp) / "demo")
            git = ["git", "-c", "user.name=t", "-c", "user.email=t@e.org"]
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            subprocess.run(["git", "add", "."], cwd=root, check=True)
            subprocess.run([*git, "commit", "-qm", "x"], cwd=root, check=True)
            print(file_at(root, "HEAD", "regen/architecture.toml").splitlines()[0])
        ```
    """
    done = _git.run(root, "show", f"{commit}:{_git.prefix(root)}{path}")
    if done.returncode != 0:
        raise ConfigurationError(f"{path}: not in the repository at {commit}")
    return done.stdout


def session_replies(path: Path) -> tuple[str, ...]:
    """The replies of the model in the sessions of a run, in the order of the log.

    Args:
        path: A run directory. Its ``sessions.jsonl`` holds one session in each line.

    Returns:
        tuple[str, ...]: The text of each reply: the completion text, or the content of
            the message for a chat reply. Empty if the run has no session log. A line that
            is no session with a reply is left out.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen.review.runs import session_replies

        line = '{"reply": {"choices": [{"text": "def f(): ..."}]}}'
        with TemporaryDirectory() as tmp:
            (Path(tmp) / "sessions.jsonl").write_text(line + "\\n")
            print(session_replies(Path(tmp)))
        ```
    """
    file = path / "sessions.jsonl"
    if not file.is_file():
        return ()
    found: list[str] = []
    for line in file.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            choice = json.loads(line)["reply"]["choices"][0]
            text = choice.get("text") or choice["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError, AttributeError):
            continue
        if isinstance(text, str):
            found.append(text)
    return tuple(found)


def _plain(value: object) -> object:
    """A loaded TOML value as JSON holds it: a date or a time is its ISO text."""
    if isinstance(value, dict):
        return {key: _plain(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_plain(item) for item in value]
    if isinstance(value, date):
        return value.isoformat()
    return value


def runs_document(directory: Path, *, replies: bool = False) -> dict[str, object]:
    """The run directories below `directory` as the document of ``babregen runs``.

    A report reads the document in place of the files of the runs. It holds each run
    record as it is written and what follows from the files next to it.

    Args:
        directory: A directory whose subdirectories with a ``run.toml`` are the runs,
            such as a study directory or its ``controls``.
        replies: Whether each run also lists the replies of its sessions.

    Returns:
        dict[str, object]: ``format`` (the integer 1), ``directory`` and ``runs``, sorted by
            name. A run has ``name``, ``record`` (the loaded ``run.toml``, a date or a time
            as its ISO text), ``final_attempt`` (the number of the attempt of the final
            module, or None) and ``attempts``. An attempt has ``n``, ``evaluations_pass``
            (it wrote a module, at least one evaluation passed, and none failed or ended
            in an error) and ``failing`` (``kind`` and ``nodeid`` of each failing
            evaluation of its ``evaluations-<n>.txt``, in the order printed). With
            `replies` a run has ``replies``, as `session_replies` returns them.

    Raises:
        ConfigurationError: If `directory` is no directory, or a ``run.toml`` below it
            is no run record.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen.review.runs import runs_document

        record = (
            'unit = "calc"\\nprotocol = "score"\\nstatus = "completed"\\n'
            '[base]\\ncommit = "' + "a" * 40 + '"\\n[final]\\nattempt = 1\\n'
            "[[attempt]]\\nn = 1\\nwrote_module = true\\nevaluations_passed = 3\\n"
        )
        with TemporaryDirectory() as tmp:
            (Path(tmp) / "calc-1").mkdir()
            (Path(tmp) / "calc-1" / "run.toml").write_text(record)
            print(runs_document(Path(tmp))["runs"][0]["attempts"])
        ```
    """
    if not directory.is_dir():
        raise ConfigurationError(f"{directory}: not a directory")
    runs: list[dict[str, object]] = []
    for path in sorted(p for p in directory.iterdir() if (p / "run.toml").is_file()):
        run = read_run(path)
        attempts: list[dict[str, object]] = []
        for attempt in run.attempts:
            file = path / f"evaluations-{attempt.n}.txt"
            text = (
                file.read_text(encoding="utf-8", errors="replace")
                if file.is_file()
                else ""
            )
            attempts.append(
                {
                    "n": attempt.n,
                    "evaluations_pass": attempt.wrote_module
                    and attempt.evaluations_passed > 0
                    and not (attempt.evaluations_failed or attempt.evaluations_errors),
                    "failing": [
                        {"kind": failure.kind, "nodeid": failure.nodeid}
                        for failure in failing_evaluations(text)
                    ],
                }
            )
        entry: dict[str, object] = {
            "name": run.name,
            "record": _plain(run.record),
            "final_attempt": run.final_attempt,
            "attempts": attempts,
        }
        if replies:
            entry["replies"] = list(session_replies(path))
        runs.append(entry)
    return {"format": 1, "directory": directory.as_posix(), "runs": runs}
