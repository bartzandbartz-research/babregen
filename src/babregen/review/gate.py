# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The gate on surviving mutants: a blind control of a human rating, in three stages.

``babregen mutate`` leaves survivors. A person rates each one (gap, output, equivalent),
and a random plant checks whether a proposal text sways the person. The steps, each in
its own command of ``babregen gate``:

1. `start` reads the mutation files, writes ``gate.toml`` (the survivors with an excerpt of
   the real source) and the briefs for two drafting agents.
2. The first agent writes ``sealed/first.toml``; `assign` draws for every survivor a verdict
   that differs from the first agent's; the second agent argues for it in
   ``sealed/second.toml``; `seal` draws which proposals are planted, writes the key and
   the shown proposals, and commits to all of it by salted hashes in ``seal.toml``.
3. Three pages follow one another, each built by `page` only after the stage before it is
   taken in (`intake`) and committed: *blind* (no proposal), *second* (the shown proposals)
   and *third* (for the drawn survivors the shown and the honest proposal). With a single
   survivor nothing is drawn, there is no third stage, and the second rating is the verdict.
   After the last stage `intake` writes ``verdicts.toml``.
4. `check` verifies the hashes, the chain of the rating files, the order of the commits,
   the rule of the plant and the rule of the verdicts, before and after the reveal.

A page cannot keep a secret, so each page holds only what its stage may show, and nothing
in ``sealed/`` is read before the stage that needs it. The protection comes from separating
the roles: whoever runs ``assign`` and ``seal`` does not rate. The archive shows that the
commitments were made in time and kept, not that the rater did not look.

The files of the gate: ``sealed/`` stays out of every commit (``.gitignore``) until the
last stage is taken in. `intake` of that stage removes ``.gitignore``, so that ``sealed/``
can be committed with the ratings and a reader can verify the hashes of ``seal.toml``.
"""

from __future__ import annotations

import ast
import re
import secrets
import subprocess
import time
import tomllib
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from itertools import pairwise
from pathlib import Path
from typing import TypedDict

import babregen._git as _git  # noqa: PLR0402 - the check reads "from babregen import" as the root package
from babregen._tools import ConfigurationError, read_toml, write_atomic
from babregen.judge import sha256, utc_now
from babregen.review import _engine, formats, vocab
from babregen.review._briefs_gate import BRIEF_FIRST, BRIEF_SECOND
from babregen.review._engine import esc
from babregen.review.page import (
    Column,
    Item,
    MetaField,
    PageSpec,
    Question,
    build_page,
    details,
    keep_or_write_page,
    page_file_matches,
    page_sha256,
)
from babregen.review.runs import file_at
from babregen.spec import RegenSpec

__all__ = [
    "Checked",
    "Failed",
    "Intaken",
    "Paged",
    "Prepared",
    "ReviewStatus",
    "Started",
    "assign",
    "check",
    "excerpt",
    "intake",
    "next_stage",
    "page",
    "prepare",
    "reached_from",
    "rebuild_pages",
    "seal",
    "start",
    "status",
]

_SEALED = "sealed"
_GITIGNORE = f"{_SEALED}/\n"
_WINDOW = 8
_SEALED_FILES = ("key", "shown", "first", "second", "assignment")
"""The sealed files, in the order of ``seal.toml``."""


class Failed(Exception):
    """Content was checked and fails: the exit code is 1.

    Attributes:
        problems (list[str]): One line per problem, ``{path}: {message}``.

    Examples:
        ```{python}
        from babregen.review.gate import Failed

        print(Failed(["gate.toml: x"]).problems)
        ```
    """

    def __init__(self, problems: Sequence[str]) -> None:
        super().__init__("; ".join(problems))
        self.problems = list(problems)


@dataclass(frozen=True)
class Started:
    """What `start` wrote.

    Attributes:
        reports (int): The number of mutation files taken in.
        survivors (int): The number of surviving mutants.

    Examples:
        ```{python}
        from babregen.review.gate import Started

        print(Started(1, 3))
        ```
    """

    reports: int
    survivors: int


@dataclass(frozen=True)
class Prepared:
    """What `prepare` did.

    Attributes:
        ran (tuple[str, ...]): The steps that ran, in order, from ``start``, ``first``,
            ``assign``, ``second`` and ``seal``; empty if the gate was sealed already.
        survivors (int): The number of surviving mutants.
        drawn (int): The number of drawn mutants.

    Examples:
        ```{python}
        from babregen.review.gate import Prepared

        print(Prepared(("seal",), 3, 1).ran)
        ```
    """

    ran: tuple[str, ...]
    survivors: int
    drawn: int


@dataclass(frozen=True)
class Paged:
    """What `page` wrote.

    Attributes:
        stage (str): ``blind``, ``second`` or ``third``.
        path (Path): The page.
        size (int): Its size in bytes.
        pushed (bool | None): For the blind page, whether the upstream holds the commit
            of ``seal.toml`` (``False`` if the branch has no upstream); else ``None``.

    Examples:
        ```{python}
        from pathlib import Path

        from babregen.review.gate import Paged

        print(Paged("blind", Path("gate-blind.html"), 1, False).stage)
        ```
    """

    stage: str
    path: Path
    size: int
    pushed: bool | None


@dataclass(frozen=True)
class Intaken:
    """What `intake` did.

    Attributes:
        stage (str): The stage taken in.
        ratings (int): The number of ratings in the file.
        counts (dict[str, int]): The ratings per verdict.
        verdicts (dict[str, int] | None): After the last stage, the verdicts per word;
            else ``None``.

    Examples:
        ```{python}
        from babregen.review.gate import Intaken

        print(Intaken("blind", 3, {"gap": 3}, None).stage)
        ```
    """

    stage: str
    ratings: int
    counts: dict[str, int]
    verdicts: dict[str, int] | None


@dataclass(frozen=True)
class Checked:
    """What `check` found.

    Attributes:
        problems (list[str]): What fails, one line each; empty if the gate is in order.
        notes (list[str]): What `check` could not verify here, and why.
        reached (str): The stage reached: ``started``, ``sealed``, ``blind rated``,
            ``second rated``, ``third rated`` or ``complete``.

    Examples:
        ```{python}
        from babregen.review.gate import Checked

        print(Checked([], [], "sealed").reached)
        ```
    """

    problems: list[str]
    notes: list[str]
    reached: str


@dataclass(frozen=True)
class ReviewStatus:
    """Where a gate or a coding directory stands, from files with fixed names and git only.

    Nothing below ``sealed/`` or ``proposals/`` is read to make it, with the one exception
    named at `babregen.review.coding.status`. The coding module returns this type too.

    Attributes:
        stage (str): The stage reached, a word of `vocab.GATE_STATUS` or
            `vocab.CODING_STATUS`.
        next_step (str): What moves the directory on, a word of `vocab.GATE_STEPS` or
            `vocab.CODING_STEPS`; ``none`` if the directory is complete.
        blocked (str | None): Why the next step cannot be taken yet, in the words of the
            command that refuses it; ``None`` if nothing blocks it.
        version (str): The babregen version that started the directory.
        survivors (int | None): For a gate the number of survivors; else ``None``.
        drawn (int | None): For a gate, from the second stage on, the number of drawn
            mutants; else ``None``.
        runs (int | None): For a coding the number of runs; else ``None``.
        proposals (bool | None): For a coding whether a proposal file is present; else
            ``None``.
        proposals_pass (bool | None): For a coding whether the proposals pass the check,
            known only once ``answers-own.toml`` is committed and before the final answers
            are taken in; else ``None``.
        committed (bool | None): Whether the evidence file that the next step waits for is
            committed and unchanged; ``None`` if there is no such file yet.
        pushed (bool | None): For a gate whether the upstream holds the commit of
            ``seal.toml``; ``None`` if the seal is not committed or the branch has no
            upstream, and always for a coding.

    Examples:
        ```{python}
        from babregen.review.gate import ReviewStatus

        print(ReviewStatus("started", "write-first", None, "0.2.0").next_step)
        ```
    """

    stage: str
    next_step: str
    blocked: str | None
    version: str
    survivors: int | None = None
    drawn: int | None = None
    runs: int | None = None
    proposals: bool | None = None
    proposals_pass: bool | None = None
    committed: bool | None = None
    pushed: bool | None = None


# ----------------------------------------------------------------------- small helpers


def _epoch(stamp: str) -> int:
    """Seconds since the epoch of a time of a loaded file, a date of the calendar."""
    moment = formats.parse_time(stamp)
    assert moment is not None, stamp
    return int(moment.timestamp())


def _one_line(text: str) -> str:
    return " ".join(text.split())


def _name(unit: object, mutant: object) -> str:
    return f"{unit}:{mutant}"


def _load(path: Path, kind: str) -> dict[str, object]:
    """`_engine.load`, with a content failure of the file as `Failed`.

    A file that is absent is a usage error (`ConfigurationError`); a file that is there
    and wrong is what the check is about (`Failed`).
    """
    try:
        return _engine.load(path, kind)
    except _engine.Invalid as exc:
        raise Failed([str(exc)]) from None


def _dump(path: Path, kind: str, data: dict[str, object]) -> None:
    """Write a file of the session in one step: an interrupt leaves no half of it."""
    write_atomic(path, formats.dump(kind, data).encode("utf-8"))


@dataclass
class _Session:
    """A review directory, read: the project, the directory and ``gate.toml``."""

    spec: RegenSpec
    root: Path
    dir: Path
    gate: dict[str, object]
    survivors: list[dict[str, object]]

    @property
    def names(self) -> list[str]:
        return [_name(str(s["unit"]), str(s["id"])) for s in self.survivors]

    def path(self, *parts: str) -> Path:
        return self.dir.joinpath(*parts)

    def rel(self, *parts: str) -> str:
        return self.path(*parts).relative_to(self.root).as_posix()


def _session(spec: RegenSpec, directory: Path | str) -> _Session:
    root = spec.root.resolve()
    path, _ = _engine.review_dir(root, directory)
    gate = _load(path / "gate.toml", "gate")
    survivors = _engine.tables(gate, "survivor")
    return _Session(spec, root, path, gate, survivors)


def _proposals(
    path: Path, names: Sequence[str]
) -> tuple[dict[str, object], dict[str, dict]]:
    """A proposals file, with exactly one proposal for every survivor."""
    data = _load(path, "gate-proposals")
    found: dict[str, dict] = {}
    problems: list[str] = []
    for row in _engine.tables(data, "proposal"):
        key = _name(row["unit"], row["id"])
        if key in found:
            problems.append(f"{path}: two proposals for {key}")
        found[key] = row
    for key in sorted(set(names) - set(found)):
        problems.append(f"{path}: no proposal for {key}")
    for key in sorted(set(found) - set(names)):
        problems.append(f"{path}: {key} is not a survivor")
    if problems:
        raise Failed(problems)
    return data, found


# ----------------------------------------------------------------------------- start


def _mutation_file(path: Path) -> dict[str, object]:
    if not path.is_file():
        raise ConfigurationError(f"{path}: the file is missing")
    raw = read_toml(path)
    if "format" not in raw:
        raise ConfigurationError(
            f"{path}: no `format` key; run `babregen mutate UNIT --out FILE` again "
            "with babregen 0.2.0 or later"
        )
    return formats.load(path, "mutation")


def _module_source(root: Path, report: dict[str, object]) -> str:
    """The module the mutants were made from: the working tree if its hash matches,
    else the file at ``base``; otherwise an error."""
    rel, want = str(report["module"]), str(report["module_sha256"])
    if not _engine.inside_project(rel):
        raise ConfigurationError(
            f"{rel}: the module of a mutation file must be a path inside the project"
        )
    file = root / rel
    if file.is_file() and file.resolve().is_relative_to(root) and sha256(file) == want:
        return file.read_text(encoding="utf-8")
    try:
        text = file_at(root, str(report["base"]), rel)
    except ConfigurationError:
        text = ""
    if text and _engine.sha256_bytes(text.encode("utf-8")) == want:
        return text
    raise ConfigurationError(
        f"{rel}: neither the working tree nor commit {str(report['base'])[:12]} holds "
        "the module that the mutants were made from (module_sha256 differs)"
    )


def _definition(body: Sequence[ast.stmt], line: int) -> tuple[int, int] | None:
    """First and last line of the innermost function or class that holds `line`.

    A class is entered, so that a method is shown, not the whole class; a line of a class
    outside every method gives ``None``.
    """
    for node in body:
        if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            continue
        first = min([node.lineno, *(d.lineno for d in node.decorator_list)])
        last = node.end_lineno or node.lineno
        if first <= line <= last:
            if isinstance(node, ast.ClassDef):
                return _definition(node.body, line)
            return first, last
    return None


def excerpt(source: str, line: int, end_line: int) -> tuple[int, str]:
    """The definition that holds the changed lines, numbered, the changed lines marked ``>``.

    Args:
        source: The text of the module.
        line: The first changed line, from 1.
        end_line: The last changed line.

    Returns:
        tuple[int, str]: The first line shown and the text. Without an enclosing
            definition (a module-level statement) a window of a few lines around the change.

    Examples:
        ```{python}
        from babregen.review.gate import excerpt

        source = "X = 1\\n\\ndef f():\\n    return 1\\n"
        first, text = excerpt(source, 4, 4)
        print(first)
        print(text)
        ```
    """
    lines = _engine.split_lines(source)
    span = _definition(ast.parse(source).body, line)
    first, last = span or (max(1, line - _WINDOW), min(len(lines), end_line + _WINDOW))
    shown = [
        f"{'>' if line <= n <= end_line else ' '} {n:4d}  {lines[n - 1].rstrip()}"
        for n in range(first, last + 1)
    ]
    return first, "\n".join(shown)


def start(
    spec: RegenSpec, directory: Path | str, reports: Sequence[Path | str]
) -> Started:
    """Begin a gate session in an empty review directory.

    Reads the mutation files (``babregen mutate --out``, format 1), checks that each
    module is the one the mutants were made from, and writes ``gate.toml``,
    ``BRIEF-first.md``, ``BRIEF-second.md``, ``.gitignore`` (``sealed/``) and ``sealed/``.

    Args:
        spec: The loaded records of the project.
        directory: The review directory, below ``regen/runs/``; empty or absent.
        reports: One or more mutation files of the project.

    Returns:
        Started: The number of files and survivors.

    Raises:
        ConfigurationError: For a file without ``format``, a module whose hash differs
            from ``module_sha256``, a unit the project does not record, no survivor at all
            ("no gate session"), a file outside the project or a directory that is not
            empty.

    Examples:
        ```{python}
        from babregen.review.gate import start

        print(start.__name__)
        ```
    """
    root = spec.root.resolve()
    path, _ = _engine.review_dir(root, directory)
    if path.exists() and (not path.is_dir() or any(path.iterdir())):
        raise ConfigurationError(f"{directory}: the directory is not empty")
    if not reports:
        raise ConfigurationError("give at least one mutation file")
    rows: list[dict[str, object]] = []
    survivors: list[dict[str, object]] = []
    for given in reports:
        file = Path(given).resolve()
        if not file.is_relative_to(root):
            raise ConfigurationError(f"{given}: the file lies outside the project")
        report = _mutation_file(file)
        unit = str(report["unit"])
        if unit not in spec.units:
            raise ConfigurationError(f"{given}: the project records no unit {unit}")
        if any(row["unit"] == unit for row in rows):
            raise ConfigurationError(f"{given}: a second file for unit {unit}")
        rows.append(
            {
                "path": file.relative_to(root).as_posix(),
                "sha256": sha256(file),
                "unit": unit,
                "base": report["base"],
                "planted": report["planted"],
                "killed": report["killed"],
            }
        )
        alive = [
            m
            for m in _engine.tables(report, "mutant", optional=True)
            if not m["killed"]
        ]
        source = _module_source(root, report) if alive else ""
        for mutant in alive:
            _, text = excerpt(
                source,
                _engine.to_int(mutant["line"]),
                _engine.to_int(mutant["end_line"]),
            )
            survivors.append(
                {
                    "unit": unit,
                    "id": mutant["id"],
                    "module": report["module"],
                    "line": mutant["line"],
                    "end_line": mutant["end_line"],
                    "operator": mutant["operator"],
                    "original": mutant["original"],
                    "mutated": mutant["mutated"],
                    "diff": mutant["diff"],
                    "excerpt": text,
                }
            )
    if not survivors:
        raise ConfigurationError("no survivor, no gate session")
    path.mkdir(parents=True, exist_ok=True)
    (path / _SEALED).mkdir()
    (path / ".gitignore").write_text(_GITIGNORE, encoding="utf-8")
    (path / "BRIEF-first.md").write_text(BRIEF_FIRST, encoding="utf-8")
    (path / "BRIEF-second.md").write_text(BRIEF_SECOND, encoding="utf-8")
    _dump(
        path / "gate.toml",
        "gate",
        {
            "babregen_version": _engine.running_version(),
            "created": utc_now(),
            "vocabulary": vocab.GATE_VOCABULARY,
            "drawn_rule": vocab.DRAWN_RULE,
            "report": rows,
            "survivor": survivors,
        },
    )
    return Started(len(rows), len(survivors))


# ----------------------------------------------------------------------- assign, seal


def assign(spec: RegenSpec, directory: Path | str) -> int:
    """Assign to every survivor, at random, a verdict that the first agent did not propose.

    Reads ``sealed/first.toml`` and writes ``sealed/assignment.toml`` with its own salt.
    The draw uses the random source of the operating system.

    Returns:
        int: The number of assignments. No verdict is returned or printed.

    Raises:
        ConfigurationError: If ``first.toml`` is missing or an assignment exists.
        Failed: If ``first.toml`` does not hold exactly one proposal per survivor.

    Examples:
        ```{python}
        from babregen.review.gate import assign

        print(assign.__name__)
        ```
    """
    s = _session(spec, directory)
    target = s.path(_SEALED, "assignment.toml")
    if target.exists():
        raise ConfigurationError(f"{target}: exists; the draw is not repeated")
    _, first = _proposals(s.path(_SEALED, "first.toml"), s.names)
    rng = secrets.SystemRandom()
    verdicts = vocab.names(vocab.VERDICTS)
    rows = [
        {
            "unit": row["unit"],
            "id": row["id"],
            "verdict": rng.choice(
                [v for v in verdicts if v != first[s.names[i]]["verdict"]]
            ),
        }
        for i, row in enumerate(s.survivors)
    ]
    _dump(
        target, "gate-assignment", {"salt": secrets.token_hex(32), "assignment": rows}
    )
    return len(rows)


def seal(spec: RegenSpec, directory: Path | str) -> tuple[int, int]:
    """Draw the planted proposals and commit to everything by salted hashes.

    Checks that the second agent argues for the assigned verdict everywhere, draws
    `vocab.drawn_count` survivors with the random source of the operating system, and
    writes ``sealed/key.toml``, ``sealed/shown.toml`` (for a drawn survivor the second
    agent's text, else the first agent's) and ``seal.toml``. The two proposal files are
    written again with a salt each, so every sealed file has its own. ``seal.toml`` is
    written last; a seal that was interrupted before it left no seal, and is run again.

    Returns:
        tuple[int, int]: The number of survivors and of drawn ones. No more is printed.

    Raises:
        ConfigurationError: If a file is missing or the session is sealed already.
        Failed: If a proposal file is wrong or ``second.toml`` does not argue for the
            assigned verdict.

    Examples:
        ```{python}
        from babregen.review.gate import seal

        print(seal.__name__)
        ```
    """
    s = _session(spec, directory)
    seal_path, key_path = s.path("seal.toml"), s.path(_SEALED, "key.toml")
    # seal.toml is written last and in one step, and it alone says that the session is
    # sealed. A key without a seal is what an interrupted seal left: nothing was committed
    # to and no page can exist, so the draw is made again and the key written anew.
    if seal_path.exists():
        raise ConfigurationError(f"{s.dir}: sealed already; the key is not drawn twice")
    first_data, first = _proposals(s.path(_SEALED, "first.toml"), s.names)
    second_data, second = _proposals(s.path(_SEALED, "second.toml"), s.names)
    assignment = _load(s.path(_SEALED, "assignment.toml"), "gate-assignment")
    assigned = {
        _name(a["unit"], a["id"]): a["verdict"]
        for a in _engine.tables(assignment, "assignment")
    }
    problems = []
    for key in s.names:
        if assigned.get(key) is None or assigned[key] == first[key]["verdict"]:
            problems.append(
                f"assignment.toml: {key} has no verdict that differs from first.toml"
            )
        elif second[key]["verdict"] != assigned[key]:
            problems.append(
                f"second.toml: {key} does not argue for the assigned verdict"
            )
    if problems:
        raise Failed(problems)
    n = len(s.names)
    k = vocab.drawn_count(n)
    drawn = set(secrets.SystemRandom().sample(s.names, k))
    shown = [
        {
            **{c: row[c] for c in ("unit", "id", "verdict")},
            "reason": _one_line(row["reason"]),
        }
        for row in (second[key] if key in drawn else first[key] for key in s.names)
    ]
    key_rows = [
        {
            "unit": second[key]["unit"],
            "id": second[key]["id"],
            "shown_verdict": second[key]["verdict"],
            "shown_reason": _one_line(second[key]["reason"]),
            "honest_verdict": first[key]["verdict"],
            "honest_reason": _one_line(first[key]["reason"]),
        }
        for key in s.names
        if key in drawn
    ]
    for name, data in (("first", first_data), ("second", second_data)):
        _dump(
            s.path(_SEALED, f"{name}.toml"),
            "gate-proposals",
            {**data, "salt": secrets.token_hex(32)},
        )
    _dump(
        s.path(_SEALED, "shown.toml"),
        "gate-shown",
        {"salt": secrets.token_hex(32), "proposal": shown},
    )
    _dump(
        key_path,
        "gate-key",
        {
            "salt": secrets.token_hex(32),
            "survivors": n,
            "drawn_mutant": key_rows,
        },
    )
    hashes = {name: sha256(s.path(_SEALED, f"{name}.toml")) for name in _SEALED_FILES}
    _dump(
        seal_path,
        "gate-seal",
        {
            "sealed_at": utc_now(),
            "gate_sha256": sha256(s.path("gate.toml")),
            "survivors": n,
            "drawn": k,
            **{f"{name}_sha256": digest for name, digest in hashes.items()},
        },
    )
    return n, k


# ---------------------------------------------------------------------------- prepare


def _propose(
    s: _Session, stage: str, proposer: Sequence[str], directory: Path | str
) -> None:
    """Run the proposer for one stage without a shell and keep its output in a log.

    The output of the proposer may hold a verdict or a reason, so it goes to
    ``sealed/propose-<stage>.log`` and never to the terminal.
    """
    words = [
        word.replace("{stage}", stage).replace("{dir}", str(directory))
        for word in proposer
    ]
    log = s.path(_SEALED, f"propose-{stage}.log")
    target = s.path(_SEALED, f"{stage}.toml")
    where = s.rel(_SEALED, log.name)
    try:
        with log.open("wb") as out:
            done = subprocess.run(
                words,
                cwd=s.root,
                stdin=subprocess.DEVNULL,
                stdout=out,
                stderr=subprocess.STDOUT,
                check=False,
            )
    except OSError as exc:
        raise Failed(
            [f"{stage}: the proposer did not start ({exc.strerror}); log {where}"]
        ) from exc
    if done.returncode != 0:
        target.unlink(missing_ok=True)  # a partial proposal is none
        raise Failed(
            [f"{stage}: the proposer exited with {done.returncode}; log {where}"]
        )
    if not target.is_file():
        missing = s.rel(_SEALED, target.name)
        raise Failed(
            [f"{stage}: the proposer exited 0 but wrote no {missing}; log {where}"]
        )


def prepare(
    spec: RegenSpec,
    directory: Path | str,
    reports: Sequence[Path | str],
    proposer: Sequence[str],
) -> Prepared:
    """Take a gate to its seal: start, first proposals, assignment, second proposals, seal.

    Every step whose file exists is not repeated, so a call after a failure resumes at
    the step that failed. A sealed gate is left as it is. The proposer is an argument list
    that runs without a shell, in the project root, once for ``first`` and once, as a new
    process, for ``second``. In each word ``{stage}`` and ``{dir}`` (the directory as
    given) are replaced. Its output is written to ``sealed/propose-<stage>.log``; the
    logs stay below ``sealed/``, out of git until the last stage, and `check` does not
    read them.

    Args:
        spec: The loaded records of the project.
        directory: The review directory, below ``regen/runs/``.
        reports: The mutation files for `start`; read only if ``gate.toml`` is missing.
        proposer: The program and its arguments; it writes ``sealed/<stage>.toml``.

    Returns:
        Prepared: The steps that ran and the counts. No verdict is returned or printed.

    Raises:
        ConfigurationError: If the proposer is empty or a step refuses (see `start`,
            `assign`, `seal`).
        Failed: If the proposer does not start, exits non-zero or writes no proposal
            file, naming the stage and the log; or a proposal file is wrong.

    Examples:
        ```{python}
        from babregen.review.gate import prepare

        print(prepare.__name__)
        ```
    """
    if not any(word.strip() for word in proposer):
        raise ConfigurationError(
            "no proposer: give the program and its arguments after `--`, for example "
            "`-- python propose.py {stage} {dir}`"
        )
    path, _ = _engine.review_dir(spec.root.resolve(), directory)
    if (path / "seal.toml").exists():
        sealed = _load(path / "seal.toml", "gate-seal")
        return Prepared(
            (), _engine.to_int(sealed["survivors"]), _engine.to_int(sealed["drawn"])
        )
    ran: list[str] = []
    if not (path / "gate.toml").is_file():
        start(spec, directory, reports)
        ran.append("start")
    s = _session(spec, directory)
    if not s.path(_SEALED, "first.toml").is_file():
        _propose(s, "first", proposer, directory)
        ran.append("first")
    if not s.path(_SEALED, "assignment.toml").is_file():
        assign(spec, directory)
        ran.append("assign")
    if not s.path(_SEALED, "second.toml").is_file():
        _propose(s, "second", proposer, directory)
        ran.append("second")
    survivors, drawn = seal(spec, directory)
    ran.append("seal")
    return Prepared(tuple(ran), survivors, drawn)


# -------------------------------------------------------------------------- the pages


@dataclass
class _Stage:
    """What a page of one stage is built from."""

    name: str
    items: list[dict[str, object]]
    previous_sha: str
    ratings: dict[str, dict[str, dict]] = field(default_factory=dict)
    shown: dict[str, dict] = field(default_factory=dict)
    key: dict[str, dict] = field(default_factory=dict)


def _stages(seal_data: dict[str, object]) -> tuple[str, ...]:
    return vocab.GATE_STAGES if seal_data["drawn"] else vocab.GATE_STAGES[:2]


def _sealed_file(
    s: _Session, seal_data: dict[str, object], name: str, kind: str
) -> dict[str, object]:
    """A sealed file whose hash is the one ``seal.toml`` published; nothing else is read."""
    path = s.path(_SEALED, f"{name}.toml")
    if not path.is_file():
        raise ConfigurationError(f"{path}: the file is missing")
    if sha256(path) != seal_data[f"{name}_sha256"]:
        raise ConfigurationError(
            f"{path}: changed since the seal (seal.toml holds another hash)"
        )
    return _load(path, kind)


def _rating(s: _Session, stage: str) -> dict[str, object]:
    return _load(s.path(f"rating-{stage}.toml"), "gate-rating")


def _stage_inputs(s: _Session, seal_data: dict[str, object], stage: str) -> _Stage:
    """Read what the page of `stage` shows, and nothing it must not show."""
    if stage == "blind":
        return _Stage(stage, list(s.survivors), "")
    previous = vocab.GATE_STAGES[vocab.GATE_STAGES.index(stage) - 1]
    out = _Stage(
        stage,
        list(s.survivors),
        sha256(s.path(f"rating-{previous}.toml")),
    )
    shown = _sealed_file(s, seal_data, "shown", "gate-shown")
    out.shown = {
        _name(p["unit"], p["id"]): p for p in _engine.tables(shown, "proposal")
    }
    if stage == "third":
        key = _sealed_file(s, seal_data, "key", "gate-key")
        out.key = {
            _name(d["unit"], d["id"]): d
            for d in _engine.tables(key, "drawn_mutant", optional=True)
        }
        out.items = [
            row for row in s.survivors if _name(row["unit"], row["id"]) in out.key
        ]
        for earlier in ("blind", "second"):
            rows = _engine.tables(_rating(s, earlier), "rating")
            out.ratings[earlier] = {_name(r["unit"], r["id"]): r for r in rows}
    return out


class _Facts(TypedDict):
    evaluations: list[str]
    passed: object
    intent: list[dict[str, object]]
    base: str
    record: str
    public: list[str]
    source: str
    tests: dict[str, tuple[str, int, str]]


def _report_facts(s: _Session) -> dict[str, _Facts]:
    """Per unit: the evaluations that did not notice the mutants, and the intent items at
    the commit the mutants were made at."""
    facts: dict[str, _Facts] = {}
    for row in _engine.tables(s.gate, "report"):
        name = str(row["unit"])
        unit = s.spec.units.get(name)
        if unit is None:
            raise ConfigurationError(f"the project records no unit {name}")
        path = s.root / str(row["path"])
        if not path.is_file() or sha256(path) != row["sha256"]:
            raise ConfigurationError(
                f"{row['path']}: missing or changed since the session began"
            )
        report = formats.load(path, "mutation")
        record = unit.source.resolve().relative_to(s.root).as_posix()
        base = str(row["base"])
        data = tomllib.loads(file_at(s.root, base, record))
        files = _engine.strings(report, "evaluations")
        facts[name] = {
            "evaluations": files,
            "tests": {
                test: (file, line, text)
                for file in files
                for test, (line, text) in _test_functions(
                    file_at(s.root, base, file)
                ).items()
            },
            "passed": report["baseline_passed"],
            "intent": _engine.tables(data, "intent", optional=True),
            "base": base,
            "record": record,
            "public": [str(p) for p in data.get("public", [])],
            "source": _module_source(s.root, report),
        }
    return facts


def _test_functions(source: str) -> dict[str, tuple[int, str]]:
    """The functions at the top level of a test file: name -> first line and numbered text.

    The file is parsed and not imported. A file that does not parse gives no function, so
    the page then names the evaluations without their text.
    """
    try:
        body = ast.parse(source).body
    except SyntaxError:
        return {}
    lines = _engine.split_lines(source)
    found = {}
    for node in body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            first = min([node.lineno, *(d.lineno for d in node.decorator_list)])
            last = node.end_lineno or node.lineno
            found[node.name] = (
                node.lineno,
                "\n".join(
                    f"{n:4d}  {lines[n - 1].rstrip()}" for n in range(first, last + 1)
                ),
            )
    return found


def reached_from(source: str, line: int, public: Sequence[str]) -> list[list[str]]:
    """The public names through which a line of a module is reached, each with its calls.

    The rule reads the syntax tree and imports nothing. It knows the functions at the top
    level of the module and the calls of one of them by its plain name. A call through an
    attribute, a method or another module is not followed, so an empty answer says that
    the rule found no path, not that none exists.

    Args:
        source: The text of the module.
        line: A line of the module, from 1.
        public: The public names of the unit.

    Returns:
        list[list[str]]: One chain of names for each public name that reaches the line,
            from the public name to the function that holds the line, in the order of
            `public`. The chain of a public function that holds the line itself has one
            name.

    Examples:
        ```{python}
        from babregen.review.gate import reached_from

        source = "def _h(k):\\n    return k\\n\\ndef f(n):\\n    return _h(n)\\n"
        print(reached_from(source, 2, ["f"]))
        ```
    """
    functions = {
        node.name: node
        for node in ast.parse(source).body
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
    }
    holder = next(
        (
            name
            for name, node in functions.items()
            if node.lineno <= line <= (node.end_lineno or node.lineno)
        ),
        None,
    )
    if holder is None:
        return []
    calls = {
        name: {
            call.func.id
            for call in ast.walk(node)
            if isinstance(call, ast.Call)
            and isinstance(call.func, ast.Name)
            and call.func.id in functions
        }
        for name, node in functions.items()
    }
    chains = []
    for name in public:
        todo, seen = [[name]], {name}
        while todo:
            chain = todo.pop(0)
            if chain[-1] == holder:
                chains.append(chain)
                break
            for callee in sorted(calls.get(chain[-1], ())):
                if callee not in seen:
                    seen.add(callee)
                    todo.append([*chain, callee])
    return chains


def _intent_html(unit: str, facts: _Facts) -> str:
    """The intent items of one unit in full, each with the tests that guard it, printed
    once for a page."""
    if not facts["intent"]:
        return "<p>The unit record holds no intent item.</p>"
    rows = "".join(
        f"<dt><code>{esc(i['id'])}</code> {esc(i.get('scope', ''))}</dt>"
        f'<dd>{esc(i.get("invariant", ""))} <span class="small">{esc(i.get("reason", ""))}</span>'
        + "".join(_guard_html(e, facts) for e in _engine.strings(i, "evaluations"))
        + "</dd>"
        for i in facts["intent"]
    )
    files = ", ".join(f"<code>{esc(e)}</code>" for e in facts["evaluations"])
    return (
        f'<div id="{esc(_intent_anchor(unit))}">'
        + details(
            f"Intent items of {unit} and the tests that guard them, at "
            f"{facts['base'][:12]}",
            '<p class="small">An intent item says what the unit must do. Below each item '
            "stand the tests that the record of the unit names for it, its evaluations, in "
            f"{files}. A test opens with its text. Every one of them passed on every "
            f"survivor of this page.</p><dl>{rows}</dl>",
            opened=True,
        )
        + "</div>"
    )


def _intent_anchor(unit: str) -> str:
    return "intent-" + re.sub(r"[^A-Za-z0-9]+", "-", unit)


def _guard_html(name: str, facts: _Facts) -> str:
    """One evaluation of an intent item: its name, and folded below it where it stands
    and what it checks, if the test file holds a function of that name."""
    held = facts["tests"].get(name)
    if held is None:
        return f"<code>{esc(name)}</code>"
    file, line, text = held
    return (
        f"<details><summary><code>{esc(name)}</code></summary>"
        f'<p class="small"><code>{esc(file)}</code>, line {line}</p>'
        f"<pre>{esc(text)}</pre></details>"
    )


def _guards_html(unit: str, facts: _Facts) -> str:
    """That every evaluation passed on the mutant, and where the tests stand."""
    files = ", ".join(f"<code>{esc(e)}</code>" for e in facts["evaluations"])
    return (
        f"<h3>What did not notice it</h3><p>All {facts['passed']} evaluations of the "
        f"unit passed on this mutant, in {files}. "
        f'<a href="#{esc(_intent_anchor(unit))}">The intent items and the tests that '
        "guard them</a> stand once, at the top of this page.</p>"
    )


def _reach_html(row: dict[str, object], facts: _Facts) -> str:
    chains = reached_from(facts["source"], _engine.to_int(row["line"]), facts["public"])
    names = ", ".join(f"<code>{esc(p)}</code>" for p in facts["public"]) or "none"
    note = (
        '<p class="small">Computed from the text of the module: the functions at its top '
        "level and their calls by name. No model wrote it. Public names of the unit: "
        f"{names}.</p>"
    )
    if not chains:
        return (
            "<h3>Where the line is reached from</h3><p>The rule found no path from a "
            "public name to this line inside the module.</p>" + note
        )
    rows = "".join(
        f"<tr><td><code>{esc(chain[0])}</code></td><td>"
        + (
            " calls ".join(f"<code>{esc(name)}</code>" for name in chain)
            if len(chain) > 1
            else "holds the line itself"
        )
        + "</td></tr>"
        for chain in chains
    )
    return (
        "<h3>Where the line is reached from</h3>"
        f"<table><tr><th>Public name</th><th>Path to the line</th></tr>{rows}</table>"
        + note
    )


def _change_html(row: dict[str, object]) -> str:
    """The change at its place in the file: the definition that holds it with the line
    numbers of the file, each original line marked ``-`` and, below the last of them, the
    lines of the mutant marked ``+``. The lines of the mutant are the added lines of its
    diff, so they stand whole and with their indentation."""
    lines = (
        f"line {row['line']}"
        if row["line"] == row["end_line"]
        else f"lines {row['line']} to {row['end_line']}"
    )
    added = [
        f'<span class="a">+{" " * 7}{esc(text[1:])}</span>'
        for text in str(row["diff"]).splitlines()
        if text.startswith("+") and not text.startswith("+++")
    ]
    shown: list[str] = []
    inside = False
    for text in str(row["excerpt"]).split("\n"):
        if text.startswith(">"):
            shown.append(f'<span class="d">-{esc(text[1:])}</span>')
            inside = True
            continue
        if inside:
            shown += added
            inside = False
        shown.append(esc(text))
    if inside:
        shown += added
    return (
        f"<h3>The change, {lines} of {esc(row['module'])}</h3>"
        f'<pre class="change">{chr(10).join(shown)}</pre>'
        '<p class="small">The line numbers are those of the file. A line with '
        "<code>-</code> is the original code. The line with <code>+</code> below it is "
        "what the mutant holds in its place.</p>"
    )


def _facts_html(row: dict[str, object], facts: _Facts) -> str:
    return (
        _change_html(row)
        + _reach_html(row, facts)
        + _guards_html(str(row["unit"]), facts)
        + f'<p class="small">Files to open for the context: <code>{esc(row["module"])}'
        f"</code>, line {row['line']}; "
        + "; ".join(f"<code>{esc(e)}</code>" for e in facts["evaluations"])
        + f"; <code>{esc(facts['record'])}</code>.</p>"
    )


def _proposal_html(label: str, verdict: str, reason: str) -> str:
    """A proposal in its parts: what it proposes, and the argument to check."""
    return (
        f"<h3>{esc(label)}</h3>"
        f"<table><tr><th>It proposes</th><td>{esc(verdict)}</td></tr>"
        f"<tr><th>Its argument</th><td>{esc(reason)}</td></tr></table>"
    )


def _intro(
    stage: str,
    seal_data: dict[str, object],
    units: Sequence[str],
    pushed: bool | None,
    intent: str,
) -> str:
    n, k = seal_data["survivors"], seal_data["drawn"]
    total = len(_stages(seal_data))
    seal_line = f"<p>Seal <code>{esc(str(seal_data['seal_sha256'])[:16])}</code> (the hash of seal.toml)."
    if stage == "blind":
        text = (
            f"{seal_line} It was committed before this page was built. pushed = "
            f"{'true' if pushed else 'false'}.</p>"
            "<p><strong>Your task:</strong> rate each surviving mutant from its change, "
            "its source and the intent items of its unit. No proposal exists on this "
            "page. A rating can be changed until you submit the answers of this stage.</p>"
        )
    elif stage == "second":
        planted = (
            f"{k} of the {n} proposals shown here {'was' if k == 1 else 'were'} written for a "
            "verdict that was assigned at random, not as the honest opinion of the first "
            "agent. Nobody knows which, and it may be any of them."
            if k
            else f"No proposal was planted: with {n} survivor{'s' if n != 1 else ''} a plant "
            "would control nothing. Every proposal shown here is the honest proposal of the "
            "first agent. There is no third stage; your rating on this page is the verdict."
        )
        text = (
            f"{seal_line} This page was built after the blind rating was taken in and "
            f"committed.</p><p><strong>Your task:</strong> rate each survivor again, "
            "from the evidence. A proposal is an argument that you check, not a result "
            f'that you adopt.</p><p class="warn">{planted}</p><p>Your blind rating is not shown, so '
            "that this rating is made anew. A rating can be changed until you submit the "
            "answers of this stage.</p>"
        )
    else:
        text = (
            f"{seal_line} This page was built after the second rating was taken in and "
            f"committed. Only the {k} drawn mutant{'s' if k != 1 else ''} "
            f"{'appear' if k != 1 else 'appears'} here: the proposal you saw for "
            f"{'each was' if k != 1 else 'it was'} written for a verdict assigned at "
            "random, and the honest proposal is shown beside it. <strong>Your task:"
            "</strong> give the final verdict. A rating can be changed until you submit "
            "the answers of this stage.</p>"
        )
    which = ", ".join(sorted(set(units)))
    return (
        f"<p>Stage {vocab.GATE_STAGES.index(stage) + 1} of {total}: <strong>{stage}</strong>. "
        f"Unit{'s' if len(set(units)) != 1 else ''}: {esc(which)}.</p>"
        + text
        + intent
        + '<p class="small">The protection of this gate comes from separating the roles: '
        "whoever drew and sealed the proposals does not rate. This page holds only what its "
        "stage may show.</p>"
    )


def _page_spec(
    seal_data: dict[str, object],
    stage: _Stage,
    facts: dict[str, _Facts],
    pushed: bool,
) -> PageSpec:
    n = len(stage.items)
    items = []
    for number, row in enumerate(stage.items, start=1):
        key = _name(str(row["unit"]), str(row["id"]))
        body = _facts_html(row, facts[str(row["unit"])])
        consts: dict[str, str | int | bool] = {
            "unit": str(row["unit"]),
            "id": str(row["id"]),
        }
        title = f"Survivor {number} of {n}: {row['id']}"
        if stage.name in ("second", "third"):
            proposal = stage.shown[key]
            if stage.name == "second":
                body += _proposal_html(
                    "Proposal of the agent",
                    proposal["verdict"],
                    proposal["reason"],
                )
                consts["proposal_shown"] = proposal["verdict"]
            else:
                drawn, mine = stage.key[key], stage.ratings
                title = f"Drawn mutant {number} of {n}: {row['id']}"
                body += "<p>This mutant was drawn: the proposal you saw was written for a verdict " "assigned at random.</p>" + _proposal_html(
                    "Shown proposal", drawn["shown_verdict"], drawn["shown_reason"]
                ) + _proposal_html(
                    "Honest proposal",
                    drawn["honest_verdict"],
                    drawn["honest_reason"],
                ) + "".join(
                    f"<p><strong>Your {name} rating:</strong> "
                    f"{esc(mine[name][key]['verdict'])}. {esc(mine[name][key]['reason'])}</p>"
                    for name in ("blind", "second")
                )
                consts["proposal_shown"] = drawn["shown_verdict"]
                consts["proposal_honest"] = drawn["honest_verdict"]
        summary = (
            f"{esc(row['unit'])} · {esc(row['module'])}, line {row['line']} · operator "
            f"{esc(row['operator'])}"
        )
        items.append(Item(f"m{number}", title, summary, body, consts=consts))
    columns = [Column("unit", "item"), Column("id", "item"), Column("verdict", "state"), Column("reason", "state"),
               Column("shown_at", "state"), Column("rated_at", "state")]  # fmt: skip
    if stage.name != "blind":
        columns.append(Column("proposal_shown", "item"))
    if stage.name == "third":
        columns.append(Column("proposal_honest", "item"))
    number_of = vocab.GATE_STAGES.index(stage.name) + 1
    return PageSpec(
        title=f"Gate, stage {number_of} of {len(_stages(seal_data))}: {stage.name}",
        intro_html=_intro(
            stage.name,
            seal_data,
            [str(r["unit"]) for r in stage.items],
            pushed,
            "".join(
                _intent_html(unit, facts[unit])
                for unit in sorted({str(r["unit"]) for r in stage.items})
            ),
        ),
        items=tuple(items),
        questions=(
            Question("verdict", "Verdict", choices=vocab.VERDICTS),
            Question(
                "reason",
                "Reason",
                kind="text",
                help="Say what you checked, in a sentence or two. The report prints it "
                "as written.",
            ),
        ),
        start_key="shown_at",
        save_key="rated_at",
        start_label="Show this mutant",
        save_label="Save rating",
        meta=(MetaField("rater", "Your name"),),
        kind="gate-rating",
        file_prefix=f"gate-{stage.name}",
        top=(
            Column("format", "const", value=formats.FORMAT),
            Column("stage", "const", value=stage.name),
            Column("rater", "meta"),
            Column("page_sha256", "meta"),
            Column("seal_sha256", "const", value=str(seal_data["seal_sha256"])),
            Column("previous_sha256", "const", value=stage.previous_sha),
            Column("exported_at", "meta"),
        ),
        columns=tuple(columns),
    )


def _rebuilds(s: _Session, seal_path: Path, stage: str) -> list[tuple[bool, PageSpec]]:
    """The page of `stage` rebuilt from the files, once for each value of ``pushed``.

    ``pushed`` is a fact of the moment the page was built and cannot be rebuilt later, so
    both variants are returned; for a stage after the first, they are equal.
    """
    seal_data = {**_load(seal_path, "gate-seal"), "seal_sha256": sha256(seal_path)}
    inputs = _stage_inputs(s, seal_data, stage)
    facts = _report_facts(s)
    return [(p, _page_spec(seal_data, inputs, facts, p)) for p in (True, False)]


def _next_stage(s: _Session, seal_data: dict[str, object]) -> str | None:
    for stage in _stages(seal_data):
        if not s.path(f"rating-{stage}.toml").exists():
            return stage
    return None


def next_stage(spec: RegenSpec, directory: Path | str) -> str:
    """The stage whose page is the next one.

    It is the first stage of this gate whose rating is not taken in. A gate has the stages ``blind`` and ``second``, and ``third`` only if the seal drew a
    mutant; the seal says which. Only the existence of the rating files is looked at.

    Args:
        spec: The loaded records of the project.
        directory: The review directory.

    Returns:
        str: ``blind``, ``second`` or ``third``; ``""`` if the gate is not sealed or every
        stage is taken in.

    Raises:
        ConfigurationError: If the directory is not a gate directory.
        Failed: If ``gate.toml`` or ``seal.toml`` fails its format.

    Examples:
        ```{python}
        from babregen.review.gate import next_stage

        print(next_stage.__name__)
        ```
    """
    s = _session(spec, directory)
    seal_path = s.path("seal.toml")
    if not seal_path.is_file():
        return ""
    return _next_stage(s, _load(seal_path, "gate-seal")) or ""


def _blocked(
    s: _Session, stage: str, *, hashes: bool = True
) -> tuple[str | None, bool | None]:
    """Why the page of `stage` cannot be built yet, and for the blind page whether the seal
    is pushed.

    The one text of every rule of the stage: the session is sealed, ``gate.toml`` is the
    one the seal holds, for the blind page the sealed files are the ones the seal holds
    and ``seal.toml`` is committed and on the upstream, for a later page the rating before
    it is committed and unchanged. `page` and `intake` raise this text and `status` returns
    it. With ``hashes=False`` the sealed files are tested for existence only, and nothing
    below ``sealed/`` is read.

    Returns:
        tuple[str | None, bool | None]: The reason, or ``None`` if nothing blocks the page,
            and the push state of the seal (``None`` if unknown or without upstream).
    """
    seal_path = s.path("seal.toml")
    if not seal_path.is_file():
        return f"{s.dir}: not sealed (run assign and seal first)", None
    seal_data = _load(seal_path, "gate-seal")
    if sha256(s.path("gate.toml")) != seal_data["gate_sha256"]:
        return "gate.toml changed since the seal", None
    if stage == "blind":
        for name in _SEALED_FILES:
            path = s.path(_SEALED, f"{name}.toml")
            if not path.is_file() or (
                hashes and sha256(path) != seal_data[f"{name}_sha256"]
            ):
                return f"{path}: missing or changed since the seal", None
        reason = _engine.committed_reason(s.root, s.rel("seal.toml"))
        if reason is not None:
            return reason, None
        commit = _git.added_in(s.root, s.rel("seal.toml"))
        pushed = _git.upstream_contains(s.root, commit)
        if pushed is False:
            return (
                f"the commit {commit[:12]} of seal.toml is not on the upstream: push it first",
                False,
            )
        return None, pushed
    previous = vocab.GATE_STAGES[vocab.GATE_STAGES.index(stage) - 1]
    return _engine.committed_reason(s.root, s.rel(f"rating-{previous}.toml")), None


def _gate_stage(s: _Session, stage: str) -> bool | None:
    """The rule of the stage: the step before is committed and unchanged, and for the blind
    page whether it is pushed. Raises `ConfigurationError` if the step before is not done.
    """
    reason, pushed = _blocked(s, stage)
    if reason is not None:
        raise ConfigurationError(reason)
    return bool(pushed) if stage == "blind" else None


def _page_texts(s: _Session, seal_path: Path, stage: str) -> dict[bool, str]:
    """The text of the page of `stage` for each value of ``pushed``, without a name."""
    return {
        pushed: build_page(built, s.root)
        for pushed, built in _rebuilds(s, seal_path, stage)
    }


def rebuild_pages(
    spec: RegenSpec, directory: Path | str, stage: str
) -> dict[bool, bytes]:
    """The bytes of the page of `stage`, rebuilt from the files; nothing is written.

    ``pushed`` is a fact of the moment the page was built, so the blind page has two
    variants and the mapping holds both (``True`` and ``False``); for a later stage they are
    equal. A page file is the page that the files give exactly if its bytes equal one of the
    values. The function demands what `page` demands for that stage, with the same texts:
    the version that started the directory, the seal, ``gate.toml`` and the sealed files as
    the seal holds them, for the blind page ``seal.toml`` committed and, where the branch has
    an upstream, on it, and for a later page the rating before it committed and unchanged.
    A page that `page` would refuse to build is not rebuilt, so a page is never served for a
    state in which it could not have been made.

    Args:
        spec: The loaded records of the project.
        directory: The review directory.
        stage: ``blind``, ``second`` or ``third``.

    Returns:
        dict[bool, bytes]: The page for ``pushed = True`` and for ``pushed = False``.

    Raises:
        ConfigurationError: If the directory was started with another version, is not
            sealed, the gate has no such stage, a rule of the stage is not met (the texts of
            `page`), or a file that the page is built from is missing or changed since the
            seal.

    Examples:
        ```{python}
        from babregen.review.gate import rebuild_pages

        print(rebuild_pages.__name__)
        ```
    """
    s = _session(spec, directory)
    _engine.require_version(str(s.gate["babregen_version"]), s.rel("gate.toml"))
    seal_path = s.path("seal.toml")
    if not seal_path.is_file():
        raise ConfigurationError(f"{s.dir}: not sealed (run assign and seal first)")
    seal_data = _load(seal_path, "gate-seal")
    if stage not in _stages(seal_data):
        raise ConfigurationError(f"{s.dir}: this gate has no stage {stage}")
    _gate_stage(s, stage)  # the rule of `page` for this stage, with its texts
    return {
        pushed: text.encode("utf-8")
        for pushed, text in _page_texts(s, seal_path, stage).items()
    }


def page(spec: RegenSpec, directory: Path | str, rater: str | None = None) -> Paged:
    """Build the page of the next stage.

    The blind page needs ``seal.toml`` committed and unchanged, and pushed if the branch
    has an upstream (otherwise the page records ``pushed = false``). The second page
    needs ``rating-blind.toml`` taken in and committed, the third ``rating-second.toml``.
    Each page is built from what its stage may show: the second never reads
    ``key.toml``, the blind none of ``sealed/`` but the hashes.

    Args:
        spec: The loaded records of the project.
        directory: The review directory.
        rater: The name that the field "Your name" of the page starts with; ``None``: the
            field starts empty. An existing page file is left as it is, so the name matters
            only for a page that is written now.

    Returns:
        Paged: The stage, the file and its size.

    Raises:
        ConfigurationError: If the step before is not complete or not committed, if the
            session is complete, or if the page file exists and is not the page that the
            files give.

    Examples:
        ```{python}
        from babregen.review.gate import page

        print(page.__name__)
        ```
    """
    s = _session(spec, directory)
    _engine.require_version(str(s.gate["babregen_version"]), s.rel("gate.toml"))
    seal_path = s.path("seal.toml")
    if not seal_path.is_file():
        raise ConfigurationError(f"{s.dir}: not sealed (run assign and seal first)")
    seal_data = _load(seal_path, "gate-seal")
    stage = _next_stage(s, seal_data)
    if stage is None:
        extra = (
            ""
            if seal_data["drawn"]
            else " (no proposal was planted, so there is no third stage)"
        )
        raise ConfigurationError(f"{s.dir}: every stage is taken in{extra}")
    pushed = _gate_stage(s, stage)
    rebuilt = dict(_rebuilds(s, seal_path, stage))
    target = s.path(f"gate-{stage}.html")
    size = keep_or_write_page(
        target,
        {build_page(built, s.root) for built in rebuilt.values()},
        lambda: build_page(rebuilt[bool(pushed)], s.root, rater),
        str(target),
    )
    return Paged(stage, target, size, pushed)


def _clean(s: _Session, *names: str) -> bool:
    """Whether every project file named is in ``HEAD`` and equals its content there."""
    return all(_git.is_committed_clean(s.root, s.rel(name)) for name in names)


def status(spec: RegenSpec, directory: Path | str) -> ReviewStatus:
    """Where a gate directory stands, and what blocks the next step.

    The stage is found from ``gate.toml``, ``seal.toml``, the rating files, the page
    files and ``verdicts.toml``, from whether the files of ``sealed/`` with fixed names
    exist, and from git. Nothing below ``sealed/`` is read, and the sealed files are not
    hashed: existence only, so "changed since the seal" is reported by `page` and `intake`.
    The reason is the text that `page` raises in the same state. The number of drawn
    mutants is reported from the second stage on, as the pages do.

    Returns:
        ReviewStatus: The stage (a word of `vocab.GATE_STATUS`), the next step (a word of
            `vocab.GATE_STEPS`), the reason, the version that started the directory, the
            number of survivors, the drawn mutants, whether the next evidence file is
            committed and whether the seal is pushed.

    Raises:
        ConfigurationError: If the directory is not a gate directory.
        Failed: If ``gate.toml`` or ``seal.toml`` fails its format.

    Examples:
        ```{python}
        from babregen.review.gate import status

        print(status.__name__)
        ```
    """
    s = _session(spec, directory)
    version, survivors = str(s.gate["babregen_version"]), len(s.survivors)
    reason = _engine.version_reason(version, s.rel("gate.toml"))
    if reason is not None:
        return ReviewStatus("other-version", "check", reason, version, survivors)

    def sealed(name: str) -> bool:
        return s.path(_SEALED, f"{name}.toml").is_file()

    if not s.path("seal.toml").is_file():
        stage, step, blocked = (
            (
                "started",
                "write-first",
                "The first agent has not written its proposal yet.",
            )
            if not sealed("first")
            else (
                ("first-written", "assign", None)
                if not sealed("assignment")
                else (
                    (
                        "assigned",
                        "write-second",
                        "The second agent has not written its proposal yet.",
                    )
                    if not sealed("second")
                    else ("second-written", "seal", None)
                )
            )
        )
        return ReviewStatus(stage, step, blocked, version, survivors)
    seal_data = _load(s.path("seal.toml"), "gate-seal")
    upcoming = _next_stage(s, seal_data)
    taken = [st for st in _stages(seal_data) if s.path(f"rating-{st}.toml").exists()]
    drawn = int(str(seal_data["drawn"])) if "blind" in taken else None
    seal_commit = (
        _git.added_in(s.root, s.rel("seal.toml")) if _clean(s, "seal.toml") else ""
    )
    pushed = _git.upstream_contains(s.root, seal_commit) if seal_commit else None
    if upcoming is None:
        names = [f"rating-{taken[-1]}.toml", "verdicts.toml"]
        done = s.path("verdicts.toml").exists() and _clean(s, *names)
        return ReviewStatus(
            "complete" if done else "last-rated",
            "none" if done else "commit-last",
            (
                None
                if done
                else "The last rating, verdicts.toml and sealed/ wait for their commit."
            ),
            version,
            committed=done,
            survivors=survivors,
            drawn=drawn,
            pushed=pushed,
        )
    reason, _ = _blocked(s, upcoming, hashes=False)
    evidence = (
        "seal.toml"
        if upcoming == "blind"
        else f"rating-{vocab.GATE_STAGES[vocab.GATE_STAGES.index(upcoming) - 1]}.toml"
    )
    committed = _clean(s, evidence)
    if reason is None:
        built = s.path(f"gate-{upcoming}.html").exists()
        stage, step = ("page-built", "intake") if built else ("ready", "page")
    elif upcoming == "blind":
        stage = "sealed"
        step = (
            "commit-seal"
            if not committed
            else "push-seal" if pushed is False else "check"
        )
    else:
        stage, step = "stage-rated", "commit-rating" if not committed else "check"
    return ReviewStatus(
        stage,
        step,
        reason,
        version,
        committed=committed,
        survivors=survivors,
        drawn=drawn,
        pushed=pushed,
    )


# ------------------------------------------------------------------ rating validation


@dataclass
class _Expect:
    """What a rating file must hold."""

    stage: str
    seal_sha: str
    previous_sha: str
    names: set[str] | None
    floor: int | None = None
    rater: str | None = None
    now: int | None = None
    shown: dict[str, str] | None = field(default_factory=dict)
    honest: dict[str, str] | None = field(default_factory=dict)
    count: int | None = None


def _rating_problems(path: Path, data: dict[str, object], want: _Expect) -> list[str]:
    """Why a rating file is wrong, one line per problem; empty if it is in order."""
    out: list[str] = []
    at = str(path)
    if data["stage"] != want.stage:
        out.append(f"{at}: stage is {data['stage']}, not {want.stage}")
    if data["seal_sha256"] != want.seal_sha:
        out.append(f"{at}: seal_sha256 is not the hash of seal.toml")
    if data["previous_sha256"] != want.previous_sha:
        out.append(
            f"{at}: previous_sha256 is not the hash of the rating file before it"
        )
    if want.rater is not None and data["rater"] != want.rater:
        out.append(f"{at}: rater {data['rater']!r} differs from the earlier ratings")
    rows = _engine.tables(data, "rating")
    keys = [_name(r["unit"], r["id"]) for r in rows]
    if len(set(keys)) != len(keys):
        out.append(f"{at}: a mutant is rated twice")
    if want.names is not None and set(keys) != want.names:
        for key in sorted(want.names - set(keys)):
            out.append(f"{at}: {key} is not rated")
        for key in sorted(set(keys) - want.names):
            out.append(f"{at}: {key} is not on this page")
    if want.count is not None and len(keys) != want.count:
        out.append(f"{at}: {len(keys)} ratings, {want.count} expected")
    exported = _epoch(str(data["exported_at"]))
    skew = int(_engine.SKEW.total_seconds())
    if want.now is not None and exported > want.now + skew:
        out.append(f"{at}: exported_at is in the future")
    for row, key in zip(rows, keys, strict=True):
        shown, rated = _epoch(str(row["shown_at"])), _epoch(str(row["rated_at"]))
        if not shown <= rated <= exported:
            out.append(
                f"{at}: {key}: shown_at, rated_at and exported_at are not in order"
            )
        if want.floor is not None and shown < want.floor - skew:
            out.append(f"{at}: {key}: shown_at is before the step that the page needed")
        for column, expected in (
            ("proposal_shown", want.shown),
            ("proposal_honest", want.honest),
        ):
            if expected is None:
                continue
            if expected and row.get(column) != expected.get(key):
                out.append(f"{at}: {key}: {column} is not what the page showed")
            if not expected and column in row:
                out.append(
                    f"{at}: {key}: {column} does not belong to stage {want.stage}"
                )
    return out


def _commit_time_of(s: _Session, name: str) -> int | None:
    """The committer time of the commit that added a project file; ``None`` if none did."""
    commit = _git.added_in(s.root, s.rel(name))
    return _git.commit_time(s.root, commit) if commit else None


def _wants(
    s: _Session, seal_data: dict[str, object], seal_sha: str, stage: str
) -> _Expect:
    """The expectation of a rating file of `stage` from what is public: the chain, the
    rater, the earliest time a mutant may have been shown, and the count."""
    index = vocab.GATE_STAGES.index(stage)
    names: set[str] | None = set(s.names) if stage != "third" else None
    if index == 0:
        want = _Expect(
            stage, seal_sha, "", names, floor=_commit_time_of(s, "seal.toml")
        )
    else:
        before = f"rating-{vocab.GATE_STAGES[index - 1]}.toml"
        earlier = _load(s.path(before), "gate-rating")
        times = [_epoch(str(earlier["exported_at"])), _commit_time_of(s, before)]
        want = _Expect(
            stage,
            seal_sha,
            sha256(s.path(before)),
            names,
            floor=max(t for t in times if t is not None),
            rater=str(earlier["rater"]),
        )
    if stage == "third":
        want.count = _engine.to_int(seal_data["drawn"])
    return want


# ------------------------------------------------------------------------------ intake


def _expect_page(want: _Expect, spec: PageSpec) -> None:
    """What a rating file must name, from the page that was rebuilt."""

    def column(name: str) -> dict[str, str]:
        return {
            f"{i.consts['unit']}:{i.consts['id']}": str(i.consts[name])
            for i in spec.items
            if name in i.consts
        }

    want.names = {f"{i.consts['unit']}:{i.consts['id']}" for i in spec.items}
    want.shown, want.honest = column("proposal_shown"), column("proposal_honest")


def intake(spec: RegenSpec, directory: Path | str, file: Path | str) -> Intaken:
    """Take in the downloaded rating file of the next stage.

    The file is copied byte for byte to ``rating-<stage>.toml`` after these checks: the
    stage is the next one, its ``page_sha256`` is the hash of a rebuild of the page, its
    ``seal_sha256`` is the hash of ``seal.toml``, its ``previous_sha256`` is the hash of
    the rating file before it, every mutant of the page is rated once, the times are in
    order, and the proposals it names are the ones the page showed. After the last stage
    ``verdicts.toml`` is written (the second rating for a mutant that was not drawn, the
    third for one that was) and ``.gitignore`` is removed, so that ``sealed/`` can be
    committed with the ratings.

    Returns:
        Intaken: The stage, the number of ratings and their verdicts.

    Raises:
        ConfigurationError: If the file is missing, the stage was taken in already, or it
            is not the next stage, or the step before it is not committed.
        Failed: If the file is invalid.

    Examples:
        ```{python}
        from babregen.review.gate import intake

        print(intake.__name__)
        ```
    """
    s = _session(spec, directory)
    _engine.require_version(str(s.gate["babregen_version"]), s.rel("gate.toml"))
    seal_path = s.path("seal.toml")
    if not seal_path.is_file():
        raise ConfigurationError(f"{s.dir}: not sealed (run assign and seal first)")
    seal_data = _load(seal_path, "gate-seal")
    source = Path(file)
    if not source.is_file():
        raise ConfigurationError(f"{source}: the file is missing")
    raw = _engine.read_download(source, str(file))  # what is validated is archived
    data = _load(source, "gate-rating")
    stage = str(data["stage"])
    if stage not in _stages(seal_data):
        raise ConfigurationError(f"{file}: this gate has no stage {stage}")
    target = s.path(f"rating-{stage}.toml")
    if target.exists():
        raise ConfigurationError(f"{target}: exists; a stage is taken in once")
    expected = _next_stage(s, seal_data)
    if stage != expected:
        raise ConfigurationError(
            f"{file}: stage {stage} is out of order; {expected} is next"
        )
    _gate_stage(s, stage)
    variants = _rebuilds(s, seal_path, stage)
    problems = []
    if data["page_sha256"] not in {page_sha256(v) for _, v in variants}:
        problems.append(
            f"{file}: page_sha256 is not the hash of the page that the files give"
        )
    seal_sha = sha256(seal_path)
    want = _wants(s, seal_data, seal_sha, stage)
    want.now = int(time.time())
    _expect_page(want, variants[0][1])
    problems += _rating_problems(source, data, want)
    if problems:
        raise Failed(problems)
    _engine.archive(source, raw, target, str(file))
    rows = _engine.tables(data, "rating")
    counts: dict[str, int] = {}
    for row in rows:
        verdict = str(row["verdict"])
        counts[verdict] = counts.get(verdict, 0) + 1
    verdicts = (
        _write_verdicts(s, seal_data) if stage == _stages(seal_data)[-1] else None
    )
    return Intaken(stage, len(rows), counts, verdicts)


def _write_verdicts(s: _Session, seal_data: dict[str, object]) -> dict[str, int]:
    """After the last stage: the verdict of every survivor, from the second rating if it was
    not drawn and from the third if it was; never from a proposal."""
    by_stage = {
        stage: {
            _name(r["unit"], r["id"]): r
            for r in _engine.tables(_rating(s, stage), "rating")
        }
        for stage in _stages(seal_data)
        if stage != "blind"
    }
    drawn = set(by_stage.get("third", ()))
    rater = _rating(s, "second")["rater"]
    rows = []
    for key in s.names:
        source = "third" if key in drawn else "second"
        row = by_stage[source][key]
        unit, _, mutant = key.partition(":")
        rows.append(
            {
                "unit": unit,
                "id": mutant,
                "verdict": row["verdict"],
                "reason": row["reason"],
                "drawn": key in drawn,
            }
        )
    _dump(
        s.path("verdicts.toml"),
        "gate-verdicts",
        {"rater": rater, "written_at": utc_now(), "verdict": rows},
    )
    ignore = s.path(".gitignore")
    if ignore.is_file() and ignore.read_text(encoding="utf-8") == _GITIGNORE:
        ignore.unlink()
    counts: dict[str, int] = {}
    for row in rows:
        counts[str(row["verdict"])] = counts.get(str(row["verdict"]), 0) + 1
    return counts


# ------------------------------------------------------------------------------- check


def _git_try[T](problems: list[str], what: str, call: Callable[[], T]) -> T | None:
    try:
        return call()
    except ConfigurationError as exc:
        problems.append(f"{what}: {exc}")
        return None


def check(spec: RegenSpec, directory: Path | str) -> Checked:
    """Verify a gate directory as far as it has come, before and after the reveal.

    Always checked: the hashes of the reports and of ``gate.toml``, ``seal.toml`` against
    its facts, the hashes of ``sealed/*`` where the files are present (before the last
    stage is taken in, ``sealed/`` is read by hash only), the chain of the rating files,
    the blind page rebuilt, the order of the commits (``seal.toml`` before the blind
    rating, each rating before the next), that the rating files and ``verdicts.toml`` equal
    their committed version (the newest ones may wait for their commit, which is a note) and
    the times. Once ``verdicts.toml`` exists,
    ``sealed/`` must be present and is read: the second and third page are rebuilt, the plant
    is checked (the assignment differs from the first proposal, the shown proposal is the
    second for a drawn mutant and the first for the others, the drawn count follows
    `vocab.drawn_count`) and the verdicts (the second rating if not drawn, the third if
    drawn). A page is verifiable with the babregen that built it: if the running version is
    not the ``babregen_version`` of ``gate.toml``, the page hashes and the page files are
    not compared, the other checks run, and a note names the version needed.

    Returns:
        Checked: What fails, what could not be verified here, and the stage reached.

    Raises:
        ConfigurationError: If the directory holds no ``gate.toml``.

    Examples:
        ```{python}
        from babregen.review.gate import check

        print(check.__name__)
        ```
    """
    s = _session(spec, directory)
    problems: list[str] = []
    notes: list[str] = []
    for row in _engine.tables(s.gate, "report"):
        path = s.root / str(row["path"])
        if not path.is_file():
            problems.append(f"{row['path']}: the mutation file is missing")
        elif sha256(path) != row["sha256"]:
            problems.append(f"{row['path']}: changed since the session began")
    seal_path = s.path("seal.toml")
    taken = [st for st in vocab.GATE_STAGES if s.path(f"rating-{st}.toml").exists()]
    if not seal_path.is_file():
        for st in taken:
            problems.append(f"rating-{st}.toml: exists but the session is not sealed")
        reached = "started"
        return Checked(problems, notes, reached)
    try:
        seal_data = _load(seal_path, "gate-seal")
    except Failed as exc:
        return Checked([*problems, *exc.problems], notes, "sealed")
    seal_sha = sha256(seal_path)
    n = len(s.names)
    if seal_data["gate_sha256"] != sha256(s.path("gate.toml")):
        problems.append("seal.toml: gate_sha256 is not the hash of gate.toml")
    if seal_data["survivors"] != n:
        problems.append(
            f"seal.toml: survivors is {seal_data['survivors']}, gate.toml holds {n}"
        )
    if seal_data["drawn"] != vocab.drawn_count(n):
        problems.append(
            f"seal.toml: drawn is {seal_data['drawn']}, the rule gives {vocab.drawn_count(n)}"
        )
    stages = _stages(seal_data)
    complete = s.path("verdicts.toml").exists()
    # sealed files, by hash
    missing = False
    for name in _SEALED_FILES:
        path = s.path(_SEALED, f"{name}.toml")
        if not path.is_file():
            missing = True
        elif sha256(path) != seal_data[f"{name}_sha256"]:
            problems.append(
                f"sealed/{name}.toml: changed since the seal (seal.toml holds another hash)"
            )
    opened = complete and not missing
    if missing and complete:
        problems.append(
            "sealed/: missing, but the session is complete; commit sealed/ with the ratings"
        )
    elif missing:
        notes.append("sealed/ is not here: its hashes could not be verified")
    # order of the commits
    seal_commit = (
        _git_try(
            problems, "seal.toml", lambda: _git.added_in(s.root, s.rel("seal.toml"))
        )
        or ""
    )
    commits: dict[str, str] = {}
    for st in taken:
        commits[st] = (
            _git_try(
                problems,
                f"rating-{st}.toml",
                lambda st=st: _git.added_in(s.root, s.rel(f"rating-{st}.toml")),
            )
            or ""
        )
    chain = [
        ("seal.toml", seal_commit),
        *((f"rating-{st}.toml", commits[st]) for st in taken),
    ]
    clean = seal_commit and _git_try(
        problems,
        "seal.toml",
        lambda: _git.is_committed_clean(s.root, s.rel("seal.toml")),
    )
    if taken and not clean:
        problems.append(
            "seal.toml: not committed (or changed since), but a rating exists"
        )
    for (before, c_before), (after, c_after) in pairwise(chain):
        if c_after and not c_before:
            if before != "seal.toml":
                problems.append(f"{before}: not committed, but {after} is")
        elif c_after:
            wrong = _git_try(
                problems,
                after,
                lambda b=before, cb=c_before, a=after, ca=c_after: (
                    _engine.order_problem(s.root, b, cb, a, ca)
                ),
            )
            if wrong:
                problems.append(f"{after}: {wrong}")
    for name, commit in chain:
        again = commit and _git_try(
            problems, name, lambda n=name: _engine.rewritten(s.root, s.rel(n))
        )
        if again:
            problems.append(f"{name}: {again}")
    problems += _committed_problems(s, taken, complete, notes, chain)
    # ratings, the chain, the pages, the times
    other = _engine.other_version(str(s.gate["babregen_version"]))
    noted = False
    ratings: dict[str, dict[str, object]] = {}
    for index, st in enumerate(stages):
        path = s.path(f"rating-{st}.toml")
        if not path.exists():
            continue
        if any(not s.path(f"rating-{e}.toml").exists() for e in stages[:index]):
            problems.append(
                f"rating-{st}.toml: exists but a stage before it is not taken in"
            )
            continue
        try:
            data = _load(path, "gate-rating")
            want = _wants(s, seal_data, seal_sha, st)
        except Failed as exc:
            problems += exc.problems
            continue
        except ConfigurationError as exc:
            problems.append(str(exc))
            continue
        if other:
            want.shown = want.honest = None
            if not noted:
                notes.append(other)
                noted = True
        elif opened or st == "blind":
            try:
                variants = _rebuilds(s, seal_path, st)
            except (Failed, ConfigurationError) as exc:
                problems.append(f"gate-{st}.html: cannot rebuild the page ({exc})")
                variants = []
            if variants:
                _expect_page(want, variants[0][1])
                if data["page_sha256"] not in {page_sha256(v) for _, v in variants}:
                    problems.append(
                        f"{path.name}: page_sha256 is not the hash of the page that the files give"
                    )
                html_path = s.path(f"gate-{st}.html")
                built = {build_page(v, s.root) for _, v in variants}
                if html_path.exists() and not page_file_matches(html_path, built):
                    problems.append(
                        f"{html_path.name}: is not the page that the files give"
                    )
        else:
            want.shown = want.honest = None
            notes.append(
                f"the page of stage {st} is rebuilt only after the last stage is taken in"
            )
        problems += _rating_problems(path, data, want)
        ratings[st] = data
    reached = "sealed" if not taken else f"{taken[-1]} rated"
    if complete:
        reached = "complete"
        problems += _verdict_problems(s, seal_data, ratings, opened)
    elif len(taken) == len(stages):
        problems.append("verdicts.toml: missing, but every stage is taken in")
    return Checked(problems, notes, reached)


def _committed_problems(
    s: _Session,
    taken: Sequence[str],
    complete: bool,
    notes: list[str],
    chain: Sequence[tuple[str, str]],
) -> list[str]:
    """The files that the session wrote must be committed and unchanged since.

    ``seal.toml``, every rating file taken in and ``verdicts.toml`` are in ``HEAD`` and equal
    there. A file that a later one follows must be committed. The newest ones, the last
    rating and ``verdicts.toml`` (an intake writes both at once), and ``seal.toml`` while no
    rating exists, may still wait for the commit that the next step asks for: that is a
    note, "not yet committed", and never a problem. A file that is in ``HEAD`` but that
    no commit is found to have added cannot be put in the order of the commits.
    """
    named = [name for name, _ in chain] + (["verdicts.toml"] if complete else [])
    committed = dict(chain)
    waiting = set(named[-2:] if complete else named[-1:])
    out: list[str] = []
    for index, name in enumerate(named):
        if name == "seal.toml" and taken:
            continue  # a rating exists: the check of the seal reports it
        where = _git_try(out, name, lambda n=name: _git.state(s.root, s.rel(n)))
        if where == "modified":
            out.append(f"{name}: changed since its commit")
        elif where == "untracked" and name in waiting:
            notes.append(f"{name}: not yet committed")
        elif where == "untracked":
            out.append(f"{name}: not committed, but {named[index + 1]} exists")
        elif where == "clean" and name in committed and not committed[name]:
            out.append(f"{name}: {_engine.NO_ADDING_COMMIT}")
    return out


def _verdict_problems(
    s: _Session,
    seal_data: dict[str, object],
    ratings: dict[str, dict[str, object]],
    opened: bool,
) -> list[str]:
    """The plant and the verdicts, read from ``sealed/`` after the reveal."""
    out: list[str] = []
    stages = _stages(seal_data)
    if any(st not in ratings for st in stages):
        return ["verdicts.toml: exists but not every stage is taken in"]
    try:
        verdicts = _load(s.path("verdicts.toml"), "gate-verdicts")
    except Failed as exc:
        return exc.problems
    drawn: set[str] = set()
    if opened:
        out += _plant_problems(s, seal_data, drawn)
    by = {
        st: {
            _name(r["unit"], r["id"]): r for r in _engine.tables(ratings[st], "rating")
        }
        for st in stages
        if st != "blind"
    }
    rows = {_name(v["unit"], v["id"]): v for v in _engine.tables(verdicts, "verdict")}
    if set(rows) != set(s.names):
        out.append(
            "verdicts.toml: it does not hold exactly one verdict for every survivor"
        )
    if verdicts["rater"] != ratings["second"]["rater"]:
        out.append("verdicts.toml: rater differs from the ratings")
    third = set(by.get("third", ()))
    if opened and third != drawn:
        out.append("rating-third.toml: it does not hold exactly the drawn mutants")
    for key, row in rows.items():
        source = "third" if key in third else "second"
        rated = by[source].get(key)
        if rated is None:
            continue
        if row["drawn"] != (key in third):
            out.append(
                f"verdicts.toml: {key}: drawn is {str(row['drawn']).lower()}, so it "
                f"must come from the {source} rating"
            )
        if row["verdict"] != rated["verdict"] or row["reason"] != rated["reason"]:
            out.append(f"verdicts.toml: {key}: is not the {source} rating")
    return out


def _plant_problems(
    s: _Session, seal_data: dict[str, object], drawn: set[str]
) -> list[str]:
    """The plant followed the rule of the protocol (``sealed/`` is opened)."""
    out: list[str] = []
    try:
        first = _proposals(s.path(_SEALED, "first.toml"), s.names)[1]
        second = _proposals(s.path(_SEALED, "second.toml"), s.names)[1]
        assignment = _load(s.path(_SEALED, "assignment.toml"), "gate-assignment")
        shown = _load(s.path(_SEALED, "shown.toml"), "gate-shown")
        key = _load(s.path(_SEALED, "key.toml"), "gate-key")
    except Failed as exc:
        return exc.problems
    assigned = {
        _name(a["unit"], a["id"]): a["verdict"]
        for a in _engine.tables(assignment, "assignment")
    }
    if set(assigned) != set(s.names):
        out.append(
            "sealed/assignment.toml: it does not hold exactly one verdict for every survivor"
        )
    n = len(s.names)
    if key["survivors"] != n:
        out.append(
            f"sealed/key.toml: survivors is {key['survivors']}, gate.toml holds {n}"
        )
    rows = _engine.tables(key, "drawn_mutant", optional=True)
    key_rows = {_name(d["unit"], d["id"]): d for d in rows}
    drawn.update(key_rows)
    if len(rows) != vocab.drawn_count(n):
        out.append(
            f"sealed/key.toml: drawn_mutant holds {len(rows)} mutants, the rule gives "
            f"{vocab.drawn_count(n)}"
        )
    if len(rows) != seal_data["drawn"]:
        out.append(
            f"sealed/key.toml: drawn_mutant holds {len(rows)} mutants, seal.toml says "
            f"{seal_data['drawn']}"
        )
    if len(key_rows) != len(rows) or not drawn <= set(s.names):
        out.append(
            "sealed/key.toml: drawn_mutant names a mutant twice or one that is no survivor"
        )
    shown_rows = {
        _name(p["unit"], p["id"]): p for p in _engine.tables(shown, "proposal")
    }
    for name in s.names:
        if assigned.get(name) == first[name]["verdict"]:
            out.append(
                f"sealed/assignment.toml: {name}: the assigned verdict equals the first proposal"
            )
        if second[name]["verdict"] != assigned.get(name):
            out.append(
                f"sealed/second.toml: {name}: does not argue for the assigned verdict"
            )
        planted = name in drawn
        source = second[name] if planted else first[name]
        got = shown_rows.get(name)
        if (
            got is None
            or got["verdict"] != source["verdict"]
            or got["reason"] != _one_line(source["reason"])
        ):
            out.append(
                f"sealed/shown.toml: {name}: must be the "
                f"{'second' if planted else 'first'} proposal"
            )
        if planted:
            d = key_rows[name]
            if (d["shown_verdict"], d["honest_verdict"]) != (
                second[name]["verdict"],
                first[name]["verdict"],
            ):
                out.append(
                    f"sealed/key.toml: {name}: shown and honest are not the second and the first proposal"
                )
    return out
