# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The gate on surviving mutants: one page, one question for each survivor, one submission.

``babregen mutate`` leaves survivors. A person rates each one (gap, output, equivalent, or
unknown), with a proposal of an agent beside the evidence. Each proposal is planted with
probability `vocab.PLANT_PROBABILITY`: written for a verdict that is not the honest one. The
report then counts how many planted proposals the rater followed. The steps:

1. `prepare` reads the mutation files and writes ``gate.toml`` (the survivors with an
   excerpt of the real source) and ``BRIEF.md``. The proposer writes the honest proposal of
   every survivor (``sealed/proposals.toml``). `draw` decides from a fresh seed which
   survivors are drawn and which verdict is planted for each (``sealed/draw.toml``). For
   the drawn survivors the proposer runs once more and argues for the planted verdict
   (``sealed/planted.toml``). ``seal.toml`` then holds salted hashes of the three sealed
   files and the hash of the page, and ``gate.html`` is written.
2. The person answers on the page and submits or downloads the answers. `intake` checks the
   file against the page, archives it as ``rating.toml``, writes ``verdicts.toml`` (each
   rating with the shown and the honest proposal) and removes ``.gitignore``, so that
   ``sealed/`` is committed with the rating. This opens the draw.
3. `check` verifies the hashes, the draw against its seed, the planted proposals, the page,
   the rating and the verdicts.

A page cannot keep a secret, so the page holds the shown proposal of each survivor and
nothing that tells a planted proposal from an honest one. The draw and the honest proposals
lie in ``sealed/``, which stays out of every commit (``.gitignore``) until the intake. Only
`prepare` reads it before the intake, and `check` after it. The protection is that nobody
opens ``sealed/`` before the submission; the files cannot enforce it.
"""

from __future__ import annotations

import ast
import re
import secrets
import subprocess
import time
import tomllib
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TypedDict

import babregen._git as _git  # noqa: PLR0402 - the check reads "from babregen import" as the root package
from babregen._tools import ConfigurationError, read_toml, write_atomic
from babregen.judge import sha256, utc_now
from babregen.review import _engine, formats, vocab
from babregen.review._briefs_gate import BRIEF
from babregen.review._engine import ReviewStatus, esc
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
    "Prepared",
    "ReviewStatus",
    "check",
    "draw",
    "excerpt",
    "intake",
    "new_seed",
    "page_problem",
    "prepare",
    "reached_from",
    "status",
]

_SEALED = "sealed"
_GITIGNORE = f"{_SEALED}/\n"
_WINDOW = 8
_SEALED_FILES = ("proposals", "planted", "draw")
"""The sealed files, in the order of ``seal.toml``."""
_PASSES = {"honest": "proposals", "planted": "planted"}
"""The passes of the proposer, each with the sealed file that it writes."""
_NOT_DELIVERED = (
    "the proposer did not deliver; the details are in sealed/propose.log, which the "
    "rater does not open. Run the command again."
)
"""What `prepare` says for every failure of a pass: no pass and no mutant is named."""
_NOT_THE_PAGE = "gate.html: is not the page that the files give"
"""What `check` and `page_problem` say of a page file that is not the rebuild."""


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
class Prepared:
    """What `prepare` did.

    It names no drawn mutant and not their number: the person who prepares may rate.

    Attributes:
        survivors (int): The number of surviving mutants.
        page (Path): The page, ``gate.html``.
        size (int): The size of the page in bytes.
        sealed_now (bool): Whether this call sealed the gate; ``False`` if it was sealed
            already and only the page was kept or written again.

    Examples:
        ```{python}
        from pathlib import Path

        from babregen.review.gate import Prepared

        print(Prepared(3, Path("gate.html"), 1, True).survivors)
        ```
    """

    survivors: int
    page: Path
    size: int
    sealed_now: bool


@dataclass(frozen=True)
class Intaken:
    """What `intake` did.

    Attributes:
        ratings (int): The number of ratings in the file.
        counts (dict[str, int]): The ratings per word of `vocab.RATINGS`.
        planted (tuple[dict[str, object], ...]): The opened draw: for each drawn mutant
            ``unit``, ``id``, ``proposal`` (the planted verdict that the page showed),
            ``honest`` (the verdict of the honest proposal), ``verdict`` (the rating) and
            ``followed`` (whether the rating is the planted verdict).

    Examples:
        ```{python}
        from babregen.review.gate import Intaken

        print(Intaken(3, {"gap": 3}, ()).ratings)
        ```
    """

    ratings: int
    counts: dict[str, int]
    planted: tuple[dict[str, object], ...]


@dataclass(frozen=True)
class Checked:
    """What `check` found.

    Attributes:
        problems (list[str]): What fails, one line each; empty if the gate is in order.
        notes (list[str]): What `check` could not verify here, and why.
        reached (str): How far the gate has come: ``started``, ``sealed`` or ``complete``.

    Examples:
        ```{python}
        from babregen.review.gate import Checked

        print(Checked([], [], "sealed").reached)
        ```
    """

    problems: list[str]
    notes: list[str]
    reached: str


# ----------------------------------------------------------------------- small helpers


def _epoch(stamp: object) -> int:
    """Seconds since the epoch of a time of a loaded file, a date of the calendar."""
    moment = formats.parse_time(str(stamp))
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
        return [_name(s["unit"], s["id"]) for s in self.survivors]

    def path(self, *parts: str) -> Path:
        return self.dir.joinpath(*parts)

    def rel(self, *parts: str) -> str:
        return self.path(*parts).relative_to(self.root).as_posix()


def _review_dir(root: Path, directory: Path | str) -> Path:
    """The review directory, which must not be one of an earlier babregen."""
    path, rel = _engine.review_dir(root, directory)
    if _engine.old_gate(path):
        raise ConfigurationError(f"{rel}: {_engine.OLD_GATE}")
    return path


def _session(spec: RegenSpec, directory: Path | str) -> _Session:
    root = spec.root.resolve()
    path = _review_dir(root, directory)
    gate = _load(path / "gate.toml", "gate")
    return _Session(spec, root, path, gate, _engine.tables(gate, "survivor"))


def _proposals(
    path: Path, names: Sequence[str]
) -> tuple[dict[str, object], dict[str, dict]]:
    """A proposals file, with exactly one proposal for every mutant of `names`."""
    data = _load(path, "gate-proposals")
    found: dict[str, dict] = {}
    problems: list[str] = []
    for row in _engine.tables(data, "proposal", optional=True):
        key = _name(row["unit"], row["id"])
        if key in found:
            problems.append(f"{path}: two proposals for {key}")
        found[key] = {**row, "reason": _one_line(row["reason"])}
    for key in sorted(set(names) - set(found)):
        problems.append(f"{path}: no proposal for {key}")
    for key in sorted(set(found) - set(names)):
        problems.append(f"{path}: {key} is not asked for")
    if problems:
        raise Failed(problems)
    return data, found


# -------------------------------------------------------------------------- manifest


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


def _start(
    spec: RegenSpec, directory: Path | str, reports: Sequence[Path | str]
) -> None:
    """Begin a gate in an empty review directory.

    Reads the mutation files (``babregen mutate --out``, format 1), checks that each
    module is the one the mutants were made from, and writes ``gate.toml``, ``BRIEF.md``,
    ``.gitignore`` (``sealed/``) and ``sealed/``.

    Raises:
        ConfigurationError: For a file without ``format``, a module whose hash differs
            from ``module_sha256``, a unit the project does not record, no survivor at all
            ("no gate"), a file outside the project or a directory that is not empty.
    """
    root = spec.root.resolve()
    path = _review_dir(root, directory)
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
        raise ConfigurationError("no survivor, no gate")
    path.mkdir(parents=True, exist_ok=True)
    (path / _SEALED).mkdir()
    (path / ".gitignore").write_text(_GITIGNORE, encoding="utf-8")
    (path / "BRIEF.md").write_text(BRIEF, encoding="utf-8")
    _dump(
        path / "gate.toml",
        "gate",
        {
            "babregen_version": _engine.running_version(),
            "created": utc_now(),
            "vocabulary": vocab.GATE_VOCABULARY,
            "report": rows,
            "survivor": survivors,
        },
    )


# ---------------------------------------------------------- proposals, draw and seal


def _propose(
    s: _Session, name: str, proposer: Sequence[str], directory: Path | str
) -> None:
    """Run the proposer for one pass without a shell and keep its output in a log.

    The output of the proposer may hold a verdict or a reason, so it is appended to
    ``sealed/propose.log`` and never goes to the terminal. Both passes share the log, so
    that the names of the files do not say whether the second pass ran.
    """
    words = [
        word.replace("{pass}", name).replace("{dir}", str(directory))
        for word in proposer
    ]
    target = s.path(_SEALED, f"{_PASSES[name]}.toml")
    try:
        with s.path(_SEALED, "propose.log").open("ab") as out:
            done = subprocess.run(
                words,
                cwd=s.root,
                stdin=subprocess.DEVNULL,
                stdout=out,
                stderr=subprocess.STDOUT,
                check=False,
            )
    except OSError as exc:
        raise Failed([f"the proposer did not start ({exc.strerror})"]) from exc
    if done.returncode != 0:
        target.unlink(missing_ok=True)  # a partial proposal is none
        raise Failed([f"the proposer exited with {done.returncode}"])
    if not target.is_file():
        raise Failed([f"the proposer exited 0 but wrote no {target.name}"])


def draw(
    seed: str, honest: Mapping[str, str], probability: float = vocab.PLANT_PROBABILITY
) -> dict[str, str]:
    """The drawn mutants of a gate and the verdict that is planted for each.

    The rule uses SHA-256 only, so that a reader computes the same draw from the sealed
    seed with any tool. A mutant ``unit:id`` is drawn if the first eight hexadecimal digits
    of the hash of ``seed:unit:id:drawn``, read as a number and divided by 16**8, are below
    `probability`. Its planted verdict is one of the two verdicts that are not the honest
    one, in the order of `vocab.VERDICTS`: the first if the hash of ``seed:unit:id:verdict``
    is an even number, else the second. Each mutant is drawn on its own.

    Args:
        seed: The seed of the draw, 64 hexadecimal digits.
        honest: For each mutant ``unit:id`` the verdict of its honest proposal.
        probability: The probability with which a mutant is drawn.

    Returns:
        dict[str, str]: For each drawn mutant the planted verdict, in the order of
            `honest`. It is never the honest verdict.

    Examples:
        ```{python}
        from babregen.review.gate import draw

        honest = {f"unit:M{n:03d}": "gap" for n in range(1, 41)}
        print(draw("0" * 64, honest))
        ```
    """

    def number(name: str, what: str) -> int:
        text = f"{seed}:{name}:{what}".encode()
        return int(_engine.sha256_bytes(text), 16)

    words = vocab.names(vocab.VERDICTS)
    out: dict[str, str] = {}
    for name, verdict in honest.items():
        if int(f"{number(name, 'drawn'):064x}"[:8], 16) / 16**8 < probability:
            others = [word for word in words if word != verdict]
            out[name] = others[number(name, "verdict") % len(others)]
    return out


def new_seed() -> str:
    """A fresh seed for the draw of a gate.

    `prepare` calls the function by this name, so a test that needs a known draw replaces
    it.

    Returns:
        str: 64 hexadecimal digits from the random source of the operating system.

    Examples:
        ```{python}
        from babregen.review.gate import new_seed

        print(len(new_seed()))
        ```
    """
    return secrets.token_hex(32)


@dataclass
class _Opened:
    """The sealed files, read: the honest proposals, the planted ones and the draw."""

    honest: dict[str, dict]
    planted: dict[str, dict]
    draw: dict[str, object]

    @property
    def drawn(self) -> dict[str, str]:
        """For each drawn mutant the verdict that the draw assigned."""
        return {
            _name(d["unit"], d["id"]): str(d["verdict"])
            for d in _engine.tables(self.draw, "drawn", optional=True)
        }

    @property
    def shown(self) -> dict[str, dict]:
        """The proposal that the page shows for each survivor."""
        return {**self.honest, **self.planted}


def _open(s: _Session, seal_data: Mapping[str, object] | None = None) -> _Opened:
    """Read ``sealed/``. With `seal_data`, each file must have the hash that the seal holds.

    Raises:
        ConfigurationError: If a file is missing or changed since the seal.
        Failed: If a file fails its format, or the proposals are not one for each
            survivor and one for each drawn mutant.
    """
    for name in _SEALED_FILES if seal_data else ():
        path = s.path(_SEALED, f"{name}.toml")
        if not path.is_file():
            raise ConfigurationError(f"{path}: the file is missing")
        if sha256(path) != seal_data[f"{name}_sha256"]:
            raise ConfigurationError(
                f"{path}: changed since the seal (seal.toml holds another hash)"
            )
    opened = _Opened(
        _proposals(s.path(_SEALED, "proposals.toml"), s.names)[1],
        {},
        _load(s.path(_SEALED, "draw.toml"), "gate-draw"),
    )
    if opened.drawn or seal_data:
        path = s.path(_SEALED, "planted.toml")
        opened.planted = _proposals(path, list(opened.drawn))[1]
    return opened


def _seal(s: _Session) -> None:
    """Commit to the sealed files and to the page by hashes, in ``seal.toml``.

    The two proposal files are written again with a salt each, so that equal content
    gives different hashes; without a drawn mutant ``planted.toml`` is written with no
    proposal, so that every gate holds the same files. ``seal.toml`` is written last and
    alone says that the gate is sealed.
    """
    opened = _open(s)
    by = _load(s.path(_SEALED, "proposals.toml"), "gate-proposals")["proposed_by"]
    for name, rows in (("proposals", opened.honest), ("planted", opened.planted)):
        _dump(
            s.path(_SEALED, f"{name}.toml"),
            "gate-proposals",
            {
                "salt": secrets.token_hex(32),
                "proposed_by": by,
                "proposal": list(rows.values()),
            },
        )
    _dump(
        s.path("seal.toml"),
        "gate-seal",
        {
            "sealed_at": utc_now(),
            "gate_sha256": sha256(s.path("gate.toml")),
            "survivors": len(s.names),
            **{
                f"{name}_sha256": sha256(s.path(_SEALED, f"{name}.toml"))
                for name in _SEALED_FILES
            },
            "page_sha256": page_sha256(_page_spec(s, opened.shown)),
        },
    )


def prepare(
    spec: RegenSpec,
    directory: Path | str,
    reports: Sequence[Path | str],
    proposer: Sequence[str],
    rater: str | None = None,
) -> Prepared:
    """Take a gate from the mutation files to its page, in one call.

    The steps: the manifest ``gate.toml`` with ``BRIEF.md``; the honest proposal of every
    survivor; the draw (`draw`, with a fresh seed); for the drawn survivors the planted
    proposals; the seal; the page ``gate.html``. Every step whose file exists is not
    repeated, so a call after a failure resumes at the step that failed. A sealed gate is
    left as it is, and only a missing page is written again.

    The proposer is an argument list that runs without a shell, in the project root. In
    each word ``{pass}`` and ``{dir}`` (the directory as given) are replaced. It runs once
    with the pass ``honest`` and writes ``sealed/proposals.toml``: one proposal for every
    survivor of ``gate.toml``. If a survivor was drawn it runs once more, as a new process,
    with the pass ``planted``: it reads ``sealed/draw.toml`` and writes
    ``sealed/planted.toml``, one proposal for every ``[[drawn]]`` mutant with the verdict
    given there. Both files have the kind ``gate-proposals`` without a ``salt``. The output
    of the proposer goes to ``sealed/propose.log``. A proposal file that is wrong is
    removed, whether this call or an earlier one wrote it, so that the pass runs again.

    A pass that fails says so in one fixed sentence, whatever failed: the pass and the
    mutant would tell the draw to the person who prepares, who may be the rater. The
    details are appended to ``sealed/propose.log``.

    Args:
        spec: The loaded records of the project.
        directory: The review directory, below ``regen/runs/``.
        reports: The mutation files; read only if ``gate.toml`` is missing.
        proposer: The program and its arguments.
        rater: The name that the field "Your name" of the page starts with; ``None``: the
            field starts empty. A page file that exists is left as it is.

    Returns:
        Prepared: The number of survivors and the page. No verdict and no drawn mutant is
            returned or printed.

    Raises:
        ConfigurationError: If the proposer is empty, the directory is one of an earlier
            babregen or of another version, a mutation file is refused, or the page file
            exists and is not the page that the files give.
        Failed: If the proposer does not start, exits non-zero, writes no proposal file
            or a wrong one: one sentence that names the log, and neither pass nor mutant.

    Examples:
        ```{python}
        from babregen.review.gate import prepare

        print(prepare.__name__)
        ```
    """
    if not any(word.strip() for word in proposer):
        raise ConfigurationError(
            "no proposer: give the program and its arguments after `--`, for example "
            "`-- python propose.py {pass} {dir}`"
        )
    path = _review_dir(spec.root.resolve(), directory)
    if not (path / "gate.toml").is_file():
        _start(spec, directory, reports)
    s = _session(spec, directory)
    _engine.require_version(str(s.gate["babregen_version"]), s.rel("gate.toml"))
    sealed_now = not s.path("seal.toml").exists()
    if sealed_now:
        s.path(_SEALED).mkdir(exist_ok=True)
        try:
            _proposed(s, proposer, directory)
        except Failed as failed:
            # which pass failed, and for which mutant, would tell the draw: the log holds it
            with s.path(_SEALED, "propose.log").open("a", encoding="utf-8") as log:
                log.writelines(f"prepare: {line}\n" for line in failed.problems)
            raise Failed([f"{directory}: {_NOT_DELIVERED}"]) from None
        _seal(s)
    built = _sealed_page(s)
    page = s.path("gate.html")
    size = keep_or_write_page(
        page,
        {build_page(built, s.root)},
        lambda: build_page(built, s.root, rater),
        str(page),
    )
    return Prepared(len(s.survivors), page, size, sealed_now)


def _sealed_page(s: _Session) -> PageSpec:
    """The page of a sealed gate, rebuilt from the sealed files, which must have the
    hashes of ``seal.toml``."""
    seal_data = _load(s.path("seal.toml"), "gate-seal")
    return _page_spec(s, _open(s, seal_data).shown)


def page_problem(spec: RegenSpec, directory: Path | str) -> str | None:
    """Why ``gate.html`` of a sealed gate is not the page that the files give.

    The page is rebuilt in memory, as `prepare` builds it, and compared with the file;
    the name of the rater in the file does not count. Nothing is written and no proposer
    runs, so a server asks this before it serves the page. ``sealed/`` is read for the
    rebuild, and the answer tells nothing of it: it is ``None`` or one of two fixed
    sentences.

    Args:
        spec: The loaded records of the project.
        directory: The review directory, below ``regen/runs/``.

    Returns:
        str | None: ``None`` if the file is the page; else that the file is missing, or
            that it is not the page that the files give.

    Raises:
        ConfigurationError: If the directory is one of an earlier babregen or of another
            version, the gate is not sealed, or a sealed file is missing or changed since
            the seal.
        Failed: If ``gate.toml``, ``seal.toml`` or a sealed file fails its format.

    Examples:
        ```{python}
        from babregen.review.gate import page_problem

        print(page_problem.__name__)
        ```
    """
    s = _session(spec, directory)
    _engine.require_version(str(s.gate["babregen_version"]), s.rel("gate.toml"))
    built = build_page(_sealed_page(s), s.root)
    page = s.path("gate.html")
    if not page.is_file():
        return "gate.html: the file is missing"
    return None if page_file_matches(page, {built}) else _NOT_THE_PAGE


def _proposed(s: _Session, proposer: Sequence[str], directory: Path | str) -> None:
    """The honest pass, the draw and, if a survivor was drawn, the planted pass.

    Raises:
        Failed: If a pass fails, with the pass and the mutant in each line. `prepare`
            writes the lines to the log and raises one fixed sentence in their place.
    """
    _pass(s, "honest", proposer, directory, dict.fromkeys(s.names, ""))
    target = s.path(_SEALED, "draw.toml")
    if not target.is_file():
        honest = _proposals(s.path(_SEALED, "proposals.toml"), s.names)[1]
        seed = new_seed()
        drawn = draw(seed, {key: row["verdict"] for key, row in honest.items()})
        rows = [
            {**{c: honest[key][c] for c in ("unit", "id")}, "verdict": verdict}
            for key, verdict in drawn.items()
        ]
        _dump(
            target,
            "gate-draw",
            {
                "salt": secrets.token_hex(32),
                "seed": seed,
                "probability": vocab.PLANT_PROBABILITY,
                "drawn": rows,
            },
        )
    asked = {
        _name(d["unit"], d["id"]): str(d["verdict"])
        for d in _engine.tables(_load(target, "gate-draw"), "drawn", optional=True)
    }
    if asked:
        _pass(s, "planted", proposer, directory, asked)


def _pass(
    s: _Session,
    name: str,
    proposer: Sequence[str],
    directory: Path | str,
    asked: Mapping[str, str],
) -> None:
    """One pass of the proposer, unless its file is there and right.

    `asked` names the mutants that need a proposal, each with the verdict that the
    proposal must argue for, or ``""`` if the proposer chooses it. A file that is there
    is checked like a new one: a wrong file that an interrupted call or the other pass
    left is removed, and the pass runs. A wrong file of this pass is removed too, so that
    the next call runs the pass again.
    """
    target = s.path(_SEALED, f"{_PASSES[name]}.toml")

    def wrong() -> list[str]:
        try:
            found = _proposals(target, list(asked))[1]
        except Failed as failed:
            return failed.problems
        return [
            f"{target}: {key} does not argue for the verdict of the draw"
            for key, verdict in asked.items()
            if verdict and found[key]["verdict"] != verdict
        ]

    if target.is_file() and wrong():
        target.unlink()
    if target.is_file():
        return
    try:
        _propose(s, name, proposer, directory)
        problems = wrong()
    except Failed as failed:
        problems = failed.problems
    if problems:
        target.unlink(missing_ok=True)
        raise Failed([f"pass {name}: {line}" for line in problems])


# ---------------------------------------------------------------------------- the page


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
                f"{row['path']}: missing or changed since the gate began"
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


def _page_spec(s: _Session, shown: Mapping[str, dict]) -> PageSpec:
    """The one page of a gate: every survivor with its evidence and its shown proposal."""
    facts = _report_facts(s)
    units = sorted({str(row["unit"]) for row in s.survivors})
    chance = round(1 / vocab.PLANT_PROBABILITY)
    intro = (
        f"<p>Unit{'s' if len(units) != 1 else ''}: {esc(', '.join(units))}.</p>"
        "<p><strong>Your task:</strong> a surviving mutant is a small change of the code "
        "that every evaluation of its unit passed. Say for each one what that means: "
        "<strong>gap</strong>, <strong>output</strong> or <strong>equivalent</strong>, as "
        "each question defines them, or <strong>unknown</strong> if you cannot decide. "
        "Give your reason in one or two sentences. A proposal is an argument that you "
        "check against the evidence, not a result that you adopt. An answer can be changed "
        "until you submit the answers.</p>"
        f'<p class="warn">Each proposal on this page is, with probability 1 in {chance}, '
        "written for a verdict that is not the honest opinion of the agent. Nobody knows "
        "which until the answers are submitted.</p>"
        + "".join(_intent_html(unit, facts[unit]) for unit in units)
    )
    items = []
    for number, row in enumerate(s.survivors, start=1):
        proposal = shown[_name(row["unit"], row["id"])]
        items.append(
            Item(
                f"m{number}",
                f"Survivor {number} of {len(s.survivors)}: {row['id']}",
                f"{esc(row['unit'])} · {esc(row['module'])}, line {row['line']} · "
                f"operator {esc(row['operator'])}",
                _facts_html(row, facts[str(row["unit"])])
                + _proposal_html(
                    "Proposal of the agent", proposal["verdict"], proposal["reason"]
                ),
                consts={
                    "unit": str(row["unit"]),
                    "id": str(row["id"]),
                    "proposal": str(proposal["verdict"]),
                },
            )
        )
    return PageSpec(
        title="Gate: the surviving mutants",
        intro_html=intro,
        items=tuple(items),
        questions=(
            Question("verdict", "Verdict", choices=vocab.RATINGS),
            Question(
                "reason",
                "Reason",
                kind="text",
                help="Say what you checked, in one or two sentences. The report prints "
                "it as written.",
            ),
        ),
        start_key="shown_at",
        save_key="rated_at",
        start_label="Show this mutant",
        save_label="Save rating",
        meta=(MetaField("rater", "Your name"),),
        kind="gate-rating",
        file_prefix="gate",
        top=(
            Column("format", "const", value=formats.FORMAT),
            Column("rater", "meta"),
            Column("page_sha256", "meta"),
            Column("exported_at", "meta"),
        ),
        columns=(
            Column("unit", "item"),
            Column("id", "item"),
            Column("verdict", "state"),
            Column("reason", "state"),
            Column("shown_at", "state"),
            Column("rated_at", "state"),
            Column("proposal", "item"),
        ),
    )


# ------------------------------------------------------------------------------ status


def status(spec: RegenSpec, directory: Path | str) -> ReviewStatus:
    """Where a gate directory stands, and what moves it on.

    The stage is found from ``gate.toml``, ``seal.toml``, ``gate.html``, ``rating.toml``
    and ``verdicts.toml`` and from git. Nothing below ``sealed/`` is read or hashed, and
    the answer does not say whether a mutant was drawn.

    Returns:
        ReviewStatus: The stage (a word of `vocab.GATE_STATUS`), the next step (a word of
            `vocab.GATE_STEPS`), the reason that blocks it, the version that started the
            directory, the number of survivors and, once the rating is taken in, whether
            the result files are committed.

    Raises:
        ConfigurationError: If the directory is not a gate directory, or one of an
            earlier babregen.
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
    if not s.path("seal.toml").is_file():
        return ReviewStatus("started", "prepare", None, version, survivors)
    if not s.path("rating.toml").exists():
        seal_data = _load(s.path("seal.toml"), "gate-seal")
        if sha256(s.path("gate.toml")) != seal_data["gate_sha256"]:
            step, blocked = "check", "gate.toml changed since the seal"
        elif not s.path("gate.html").is_file():
            step = "prepare"
            blocked = "gate.html is missing: `babregen gate prepare` writes it again"
        else:
            step, blocked = "intake", None
        return ReviewStatus("sealed", step, blocked, version, survivors)
    names = ("seal.toml", "rating.toml", "verdicts.toml")
    done = s.path("verdicts.toml").exists() and all(
        _git.is_committed_clean(s.root, s.rel(name)) for name in names
    )
    return ReviewStatus(
        "complete" if done else "rated",
        "none" if done else "commit",
        (
            None
            if done
            else "The rating, verdicts.toml and sealed/ wait for their commit."
        ),
        version,
        survivors,
        committed=done,
    )


# ------------------------------------------------------------------------------ intake


def _rating_problems(
    path: Path,
    data: dict[str, object],
    s: _Session,
    seal_data: Mapping[str, object],
    shown: Mapping[str, dict] | None,
    now: int | None = None,
) -> list[str]:
    """Why a rating file is wrong, one line per problem; empty if it is in order.

    `shown` holds the proposals of the page, or ``None`` while ``sealed/`` is not read.
    `now` is given by the intake, which also refuses a file exported in the future.
    """
    out: list[str] = []
    at = str(path)
    if data["page_sha256"] != seal_data["page_sha256"]:
        out.append(f"{at}: page_sha256 is not the hash of the page that the seal names")
    rows = _engine.tables(data, "rating")
    keys = [_name(r["unit"], r["id"]) for r in rows]
    if len(set(keys)) != len(keys):
        out.append(f"{at}: a mutant is rated twice")
    for key in sorted(set(s.names) - set(keys)):
        out.append(f"{at}: {key} is not rated")
    for key in sorted(set(keys) - set(s.names)):
        out.append(f"{at}: {key} is not on the page")
    exported = _epoch(data["exported_at"])
    skew = int(_engine.SKEW.total_seconds())
    if now is not None and exported > now + skew:
        out.append(f"{at}: exported_at is in the future")
    floor = _epoch(seal_data["sealed_at"]) - skew
    for row, key in zip(rows, keys, strict=True):
        shown_at, rated = _epoch(row["shown_at"]), _epoch(row["rated_at"])
        if not shown_at <= rated <= exported:
            out.append(
                f"{at}: {key}: shown_at, rated_at and exported_at are not in order"
            )
        if shown_at < floor:
            out.append(f"{at}: {key}: shown_at is before the seal")
        if shown and key in shown and row["proposal"] != shown[key]["verdict"]:
            out.append(f"{at}: {key}: proposal is not what the page showed")
    return out


def _verdict_rows(
    data: Mapping[str, object], opened: _Opened
) -> list[dict[str, object]]:
    """The rows of ``verdicts.toml``: each rating with the shown and the honest proposal."""
    return [
        {
            "unit": row["unit"],
            "id": row["id"],
            "verdict": row["verdict"],
            "reason": row["reason"],
            "proposal": row["proposal"],
            "honest": opened.honest[_name(row["unit"], row["id"])]["verdict"],
        }
        for row in _engine.tables(data, "rating")
    ]


def intake(spec: RegenSpec, directory: Path | str, file: Path | str) -> Intaken:
    """Take in the rating file of the page, and open the draw.

    The file is copied byte for byte to ``rating.toml`` after these checks: its
    ``page_sha256`` is the hash that ``seal.toml`` holds and the hash of a rebuild of the
    page from the sealed files, every survivor is rated once, the times are in order and
    not before the seal, and the proposals it names are the ones the page showed. Then
    ``verdicts.toml`` is written: for every survivor the rating, its reason, the verdict of
    the shown proposal and the verdict of the honest proposal. A rating that followed a
    planted proposal stands. ``.gitignore`` is removed, so that ``sealed/`` is committed
    with the rating.

    Returns:
        Intaken: The number of ratings, their counts and the drawn mutants.

    Raises:
        ConfigurationError: If the file is missing, the gate is not sealed, a rating was
            taken in already, a sealed file is missing or changed since the seal, or the
            directory was started with another version.
        Failed: If the file is invalid.

    Examples:
        ```{python}
        from babregen.review.gate import intake

        print(intake.__name__)
        ```
    """
    s = _session(spec, directory)
    _engine.require_version(str(s.gate["babregen_version"]), s.rel("gate.toml"))
    seal_path, target = s.path("seal.toml"), s.path("rating.toml")
    if not seal_path.is_file():
        raise ConfigurationError(f"{s.dir}: not sealed (run `babregen gate prepare`)")
    if target.exists():
        raise ConfigurationError(f"{target}: exists; a gate is taken in once")
    seal_data = _load(seal_path, "gate-seal")
    if sha256(s.path("gate.toml")) != seal_data["gate_sha256"]:
        raise ConfigurationError("gate.toml changed since the seal")
    source = Path(file)
    raw = _engine.read_download(source, str(file))  # what is validated is archived
    data = _load(source, "gate-rating")
    opened = _open(s, seal_data)
    problems = _rating_problems(
        source, data, s, seal_data, opened.shown, int(time.time())
    )
    if page_sha256(_page_spec(s, opened.shown)) != seal_data["page_sha256"]:
        problems.append(
            "seal.toml: page_sha256 is not the hash of the page that the files give"
        )
    if problems:
        raise Failed(problems)
    _engine.archive(source, raw, target, str(file))
    rows = _verdict_rows(data, opened)
    _dump(
        s.path("verdicts.toml"),
        "gate-verdicts",
        {"rater": data["rater"], "written_at": utc_now(), "verdict": rows},
    )
    ignore = s.path(".gitignore")
    if ignore.is_file() and ignore.read_text(encoding="utf-8") == _GITIGNORE:
        ignore.unlink()
    counts: dict[str, int] = {}
    for row in rows:
        counts[str(row["verdict"])] = counts.get(str(row["verdict"]), 0) + 1
    planted = tuple(
        {
            **{
                key: row[key] for key in ("unit", "id", "proposal", "honest", "verdict")
            },
            "followed": row["verdict"] == row["proposal"],
        }
        for row in rows
        if row["proposal"] != row["honest"]
    )
    return Intaken(len(rows), counts, planted)


# ------------------------------------------------------------------------------- check


def _git_try[T](problems: list[str], what: str, call: Callable[[], T]) -> T | None:
    try:
        return call()
    except ConfigurationError as exc:
        problems.append(f"{what}: {exc}")
        return None


def check(spec: RegenSpec, directory: Path | str) -> Checked:
    """Verify a gate directory as far as it has come.

    Always checked: the hashes of the mutation files and of ``gate.toml``, ``seal.toml``
    against its facts, and that ``seal.toml``, ``rating.toml`` and ``verdicts.toml`` equal
    their committed version and were committed once (a file that waits for its commit is a
    note). Before the intake nothing below ``sealed/`` is read. Once ``rating.toml``
    exists, ``sealed/`` must be present and is read: its files have the hashes of the
    seal, the draw is computed again from its
    seed (`draw`), the planted proposals are those of the drawn mutants and argue for the
    verdict of the draw, the page is rebuilt and compared with the hash of the seal and
    with ``gate.html``, the rating is checked as the intake checks it, and
    ``verdicts.toml`` must hold each rating with the shown and the honest proposal. A page
    is verifiable with the babregen that built it: if the running version is not the
    ``babregen_version`` of ``gate.toml``, the page is not compared, the other checks run,
    and a note names the version needed.

    Returns:
        Checked: What fails, what could not be verified here, and how far the gate came.

    Raises:
        ConfigurationError: If the directory holds no ``gate.toml``, or is one of an
            earlier babregen.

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
            problems.append(f"{row['path']}: changed since the gate began")
    seal_path, rating_path = s.path("seal.toml"), s.path("rating.toml")
    rated = rating_path.exists()
    if not seal_path.is_file():
        if rated:
            problems.append("rating.toml: exists but the gate is not sealed")
        return Checked(problems, notes, "started")
    try:
        seal_data = _load(seal_path, "gate-seal")
    except Failed as exc:
        return Checked([*problems, *exc.problems], notes, "sealed")
    if seal_data["gate_sha256"] != sha256(s.path("gate.toml")):
        problems.append("seal.toml: gate_sha256 is not the hash of gate.toml")
    if seal_data["survivors"] != len(s.names):
        problems.append(
            f"seal.toml: survivors is {seal_data['survivors']}, gate.toml holds "
            f"{len(s.names)}"
        )
    for name in ("seal.toml", "rating.toml", "verdicts.toml"):
        if not s.path(name).exists():
            continue
        where = _git_try(problems, name, lambda n=name: _git.state(s.root, s.rel(n)))
        if where == "modified":
            problems.append(f"{name}: changed since its commit")
        elif where == "untracked":
            notes.append(f"{name}: not yet committed")
        elif where == "clean":
            again = _git_try(
                problems, name, lambda n=name: _engine.rewritten(s.root, s.rel(n))
            )
            if again:
                problems.append(f"{name}: {again}")
    if not rated:
        if s.path("verdicts.toml").exists():
            problems.append("verdicts.toml: exists but no rating is taken in")
        return Checked(problems, notes, "sealed")
    missing = False
    for name in _SEALED_FILES:
        path = s.path(_SEALED, f"{name}.toml")
        if not path.is_file():
            missing = True
        elif sha256(path) != seal_data[f"{name}_sha256"]:
            problems.append(
                f"sealed/{name}.toml: changed since the seal (seal.toml holds another hash)"
            )
    if missing:
        problems.append(
            "sealed/: missing, but the rating is taken in; commit sealed/ with the rating"
        )
    else:
        problems += _opened_problems(s, seal_data, notes)
    return Checked(problems, notes, "complete")


def _page_problems(
    s: _Session, seal_data: Mapping[str, object], opened: _Opened
) -> list[str]:
    """The page, rebuilt, against the hash of the seal and against ``gate.html``."""
    try:
        built = _page_spec(s, opened.shown)
    except ConfigurationError as exc:
        return [f"gate.html: cannot rebuild the page ({exc})"]
    out = []
    if page_sha256(built) != seal_data["page_sha256"]:
        out.append(
            "seal.toml: page_sha256 is not the hash of the page that the files give"
        )
    page = s.path("gate.html")
    if page.exists() and not page_file_matches(page, {build_page(built, s.root)}):
        out.append(_NOT_THE_PAGE)
    return out


def _opened_problems(
    s: _Session, seal_data: Mapping[str, object], notes: list[str]
) -> list[str]:
    """The draw, the planted proposals, the page, the rating and the verdicts, read from
    ``sealed/`` after the intake."""
    try:
        opened = _open(s)
        data = _load(s.path("rating.toml"), "gate-rating")
    except Failed as exc:
        return exc.problems
    out: list[str] = []
    honest = {key: str(row["verdict"]) for key, row in opened.honest.items()}
    if opened.draw["probability"] != vocab.PLANT_PROBABILITY:
        out.append(
            f"sealed/draw.toml: probability is {opened.draw['probability']}, the rule "
            f"gives {vocab.PLANT_PROBABILITY}"
        )
    elif opened.drawn != draw(str(opened.draw["seed"]), honest):
        out.append(
            "sealed/draw.toml: the drawn mutants are not those that the seed gives"
        )
    for key, verdict in opened.drawn.items():
        if verdict == honest.get(key):
            out.append(
                f"sealed/draw.toml: {key}: the planted verdict is the honest one"
            )
        if opened.planted[key]["verdict"] != verdict:
            out.append(
                f"sealed/planted.toml: {key} does not argue for the verdict of the draw"
            )
    other = _engine.other_version(str(s.gate["babregen_version"]))
    if other:
        notes.append(other)
    else:
        out += _page_problems(s, seal_data, opened)
    out += _rating_problems(s.path("rating.toml"), data, s, seal_data, opened.shown)
    if not s.path("verdicts.toml").exists():
        return [*out, "verdicts.toml: missing, but the rating is taken in"]
    try:
        verdicts = _load(s.path("verdicts.toml"), "gate-verdicts")
    except Failed as exc:
        return out + exc.problems
    if verdicts["rater"] != data["rater"]:
        out.append("verdicts.toml: rater differs from the rating")
    if set(opened.honest) == {_name(r["unit"], r["id"]) for r in data["rating"]} and (
        _engine.tables(verdicts, "verdict") != _verdict_rows(data, opened)
    ):
        out.append(
            "verdicts.toml: it does not hold each rating with the shown and the honest "
            "proposal"
        )
    return out
