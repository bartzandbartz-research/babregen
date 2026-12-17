# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Coding the failures of rejected runs: ``start``, ``check``, ``page`` and ``intake``.

A person codes why a run was rejected: one of five categories, with a confidence, an
answer about the gap report where the run has one, and one line of reason. It takes two
stages, each with its own offline page, as the gate does:

1. *own*: the first page is built from the run directories only (facts and evidence, the
   form) and holds no proposal. A saved answer is final. Nothing below ``proposals/`` is
   read to build, check or take in this stage, so proposals may also be written after the
   own answers.
2. *final*: only after ``answers-own.toml`` is taken in and committed, the second page
   shows, for every run that has a proposal, the facts, the own answer, the proposal of an
   agent (grouped causes with quotes that `check` compared with their files, and the
   verdict of a second agent) and asks for a final answer. A run without a proposal is
   finished after the first stage. The final answers carry the hash of the own answers
   (a chain).

The four functions share one review directory ``DIR`` below ``regen/runs/``:

- `start` writes ``coding.toml``, the two briefs and ``proposals/``;
- `check` verifies what exists: the proposals against the run files and the files at the
  commit the run was judged against, and, as far as they are there, both pages and both
  answers files against a rebuild, the chain and the order of the commits;
- `page` writes ``coding-own.html``, then ``coding-final.html``, deterministic;
- `intake` takes the downloaded answers of the next stage in, byte for byte, as
  ``answers-own.toml`` and ``answers-final.toml``.

The first page does not contain the proposal, but a rater who operates the commands alone
can open ``proposals/`` in the file system: the roles are to be separated, as for the gate.

Problems of the content are returned as `Problem` (printed ``path:line: message``); a
malformed manifest, a missing file or an order that is out of turn raises
`ConfigurationError`.
"""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import babregen._git as _git  # noqa: PLR0402 - the check reads "from babregen import" as the root package
from babregen._tools import ConfigurationError
from babregen.judge import sha256, utc_now
from babregen.review import _coding_view as _view
from babregen.review import _engine, formats, vocab
from babregen.review._briefs_coding import (
    PROCEDURE,
    RULES,
    brief_check_text,
    brief_text,
)
from babregen.review._engine import esc
from babregen.review.gate import ReviewStatus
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
    terms_table,
)
from babregen.review.runs import (
    Run,
    candidate_file,
    dependents_failures,
    evaluation_failures,
    evaluation_skips,
    file_at,
    read_run,
)
from babregen.spec import RegenSpec

__all__ = [
    "Evidence",
    "Paged",
    "Problem",
    "Taken",
    "check",
    "intake",
    "next_stage",
    "page",
    "proposal_comparison",
    "rebuild_page",
    "start",
    "status",
    "summary_table",
]

MANIFEST = "coding.toml"
PROPOSALS = "proposals"
OWN, FINAL = vocab.CODING_STAGES
SKEW = _engine.SKEW
"""How far the clock of the browser may differ from this machine: `_engine.SKEW`."""


def _answers_file(stage: str) -> str:
    """The archived answers of a stage, as `intake` writes them."""
    return f"answers-{stage}.toml"


def _page_file(stage: str) -> str:
    """The page of a stage, as `page` writes it."""
    return f"coding-{stage}.html"


_QUOTE_LINES = (1, 6)
_EXCERPT_MIN = 20
_GROUPS = (1, 6)
_PINNED = ("tests/", "src/")


@dataclass(frozen=True)
class Problem:
    """One thing that fails a check, printed as ``path:line: message``.

    Attributes:
        path (str): The file, relative to the project root.
        line (int): The line, from 1.
        message (str): What is wrong.

    Examples:
        ```{python}
        from babregen.review.coding import Problem

        print(Problem("regen/runs/x/coding/proposals/r.toml", 7, "no file report.md").format())
        ```
    """

    path: str
    line: int
    message: str

    def format(self) -> str:
        """The problem as ``path:line: message``."""
        return f"{self.path}:{self.line}: {self.message}"


# --- the directory, the manifest and the runs ------------------------------------


@dataclass(frozen=True)
class _Entry:
    """One run of the manifest, with the run read from its directory."""

    table: dict[str, object]
    run: Run
    index: int

    @property
    def name(self) -> str:
        return str(self.table["name"])


@dataclass(frozen=True)
class _Coding:
    root: Path
    path: Path
    rel: str
    manifest_text: str
    version: str
    entries: tuple[_Entry, ...]

    def rel_of(self, *parts: str) -> str:
        return "/".join((self.rel, *parts))


def _refusal(run: Run) -> str:
    """Why `run` cannot be coded, or the empty string."""
    if run.status == "aborted":
        return "was aborted"
    if run.protocol == "canary":
        return "is a canary"
    if run.accepted is True:
        return "was accepted; only rejected runs are coded"
    if run.accepted is None:
        return "has no verdict (accepted is not set); only rejected runs are coded"
    if run.protocol not in vocab.PROTOCOLS:
        return f"has the protocol {run.protocol!r}, which cannot be coded"
    return ""


def start(
    root: Path, directory: Path | str, runs: list[Path] | tuple[Path, ...]
) -> list[str]:
    """Open a coding: write the manifest, the two briefs and ``proposals/``.

    Args:
        root: The project root.
        directory: The review directory ``DIR``; below ``regen/runs/``, holding no
            ``run.toml``, and absent or empty.
        runs: The run directories in the order of the page, each below ``regen/runs/``.

    Returns:
        list[str]: The files written, relative to the project root.

    Raises:
        ConfigurationError: If a run is aborted, a canary or accepted, a path lies
            outside ``regen/runs/``, a run is named twice, no run is named, or
            ``directory`` is not empty.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import make_sample_repo
        from babregen.review.coding import start

        record = (
            'unit = "calc"\\nprotocol = "score"\\nstatus = "completed"\\n'
            'accepted = false\\n[base]\\ncommit = "' + "a" * 40 + '"\\n'
            "[[attempt]]\\nn = 1\\nwrote_module = false\\n"
        )
        with TemporaryDirectory() as tmp:
            root = make_sample_repo(Path(tmp) / "demo")
            run = root / "regen" / "runs" / "rejected"
            run.mkdir(parents=True)
            (run / "run.toml").write_text(record)
            print(start(root, root / "regen" / "runs" / "coding", [run]))
        ```
    """
    path, rel = _engine.review_dir(root, directory)
    if not runs:
        raise ConfigurationError(
            "no run directory was given: name the directories of the rejected runs after "
            "the review directory (babregen coding start DIR RUN...). If no run was "
            "rejected, there is nothing to code"
        )
    if path.exists() and (not path.is_dir() or any(path.iterdir())):
        started = (
            ". A coding is already started here and is unchanged, so nothing is "
            f"lost: go on with it (babregen coding page {rel})"
            if path.is_dir() and (path / "coding.toml").is_file()
            else ""
        )
        raise ConfigurationError(
            f"{rel}: is not empty; a coding starts in an empty directory{started}"
        )
    tables: list[dict[str, object]] = []
    seen: set[str] = set()
    for given in runs:
        run_path, run_rel = _engine.below_runs(root, given, "a run")
        if not (run_path / "run.toml").is_file():
            raise ConfigurationError(f"{given}: no run.toml; not a run directory")
        run = read_run(run_path)
        if refusal := _refusal(run):
            raise ConfigurationError(f"{run_rel}: the run {refusal}")
        if run.name in seen:
            raise ConfigurationError(
                f"{run_rel}: a run named {run.name} is given twice"
            )
        seen.add(run.name)
        table: dict[str, object] = {
            "name": run.name,
            "path": run_rel,
            "run_sha256": run.run_sha256,
            "protocol": run.protocol,
            "unit": run.unit,
            "base": run.base,
        }
        if run.final_attempt is not None:
            table["final_attempt"] = run.final_attempt
        table["has_report"] = run.has_report
        tables.append(table)
    manifest = formats.dump(
        "coding",
        {
            "babregen_version": _engine.running_version(),
            "created": utc_now(),
            "vocabulary": vocab.CODING_VOCABULARY,
            "run": tables,
        },
    )
    path.mkdir(parents=True, exist_ok=True)
    (path / PROPOSALS).mkdir()
    files = {
        MANIFEST: manifest,
        "BRIEF.md": brief_text(rel),
        "BRIEF-CHECK.md": brief_check_text(rel),
    }
    for name, text in files.items():
        (path / name).write_text(text, encoding="utf-8")
    return [f"{rel}/{name}" for name in files]


def _open(root: Path, directory: Path | str) -> _Coding:
    """Read the manifest of a started coding and the run directories it names."""
    path, rel = _engine.review_dir(root, directory)
    manifest = path / MANIFEST
    if not manifest.is_file():
        raise ConfigurationError(
            f"{rel}: no {MANIFEST}; start it with `babregen coding start`"
        )
    data = formats.load(manifest, "coding")
    entries = []
    for index, table in enumerate(_engine.tables(data, "run")):
        run_path, _ = _engine.below_runs(root, root / str(table["path"]), "a run")
        if not (run_path / "run.toml").is_file():
            raise ConfigurationError(f"{rel}: the run {table['path']} has no run.toml")
        entries.append(_Entry(table, read_run(run_path), index))
    return _Coding(
        root.resolve(),
        path,
        rel,
        manifest.read_text(encoding="utf-8"),
        str(data["babregen_version"]),
        tuple(entries),
    )


# --- positions in a TOML file ----------------------------------------------------


class _Lines:
    """Where the tables and keys of a TOML text start, to point a problem at a line."""

    _HEADER = re.compile(r"\[\[\s*([A-Za-z_.]+)\s*\]\]")
    _KEY = re.compile(r"([A-Za-z_][\w-]*)\s*=")

    def __init__(self, text: str) -> None:
        self.tables: dict[str, list[int]] = {}
        self.group_quotes: list[list[int]] = []
        self.keys: dict[tuple[int, str], int] = {}
        section = 0
        for number, raw in enumerate(_engine.split_lines(text), 1):
            line = raw.strip()
            if header := self._HEADER.match(line):
                name = header.group(1)
                self.tables.setdefault(name, []).append(number)
                section = number
                if name == "group":
                    self.group_quotes.append([])
                elif name == "group.quote" and self.group_quotes:
                    self.group_quotes[-1].append(number)
            elif (key := self._KEY.match(line)) and (
                section,
                key.group(1),
            ) not in self.keys:
                self.keys[(section, key.group(1))] = number

    def table(self, name: str, index: int = 0) -> int:
        found = self.tables.get(name, [])
        return found[index] if index < len(found) else 1

    def group_quote(self, group: int, index: int) -> int:
        quotes = self.group_quotes[group] if group < len(self.group_quotes) else []
        return quotes[index] if index < len(quotes) else self.table("group", group)

    def key(self, key: str, section: int = 0) -> int:
        return self.keys.get((section, key), section or 1)


# --- reading evidence ------------------------------------------------------------


class _Reader:
    """Lines of the files a quote may name; run files from the run, tests and sources at base."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self._cache: dict[tuple[str, str], list[str] | None] = {}

    def lines(self, run: Run, name: str) -> list[str] | None:
        """The lines of `name` (``None`` if there is no such file)."""
        if not _engine.inside_project(name):
            return None
        pinned = name.startswith(_PINNED)
        key = (run.base if pinned else str(run.path), name)
        if key not in self._cache:
            self._cache[key] = self._read(run, name, pinned)
        return self._cache[key]

    def _read(self, run: Run, name: str, pinned: bool) -> list[str] | None:
        if pinned:
            _git.prefix(self.root)  # not a repository: an error, not a missing file
            try:
                return _engine.split_lines(file_at(self.root, run.base, name))
            except ConfigurationError:
                return None
        file = (run.path / name).resolve()
        if not file.is_file() or not file.is_relative_to(run.path.resolve()):
            return None
        return _engine.split_lines(file.read_text(encoding="utf-8", errors="replace"))

    def text(self, run: Run, name: str) -> str | None:
        found = self.lines(run, name)
        return None if found is None else "\n".join(found)


def _quote_problem(reader: _Reader, run: Run, quote: dict[str, object]) -> str:
    """Why `quote` does not match its file, or the empty string (the rules of a quote)."""
    name, number, text = (
        str(quote["file"]),
        _engine.to_int(quote["line"]),
        str(quote["text"]),
    )
    wanted = [part.strip() for part in text.split("\n")]
    low, high = _QUOTE_LINES
    if not low <= len(wanted) <= high:
        return f"a quote has {low} to {high} lines, this one {len(wanted)}"
    if number < 1:
        return f"line {number} does not exist; lines count from 1"
    lines = reader.lines(run, name)
    if lines is None:
        where = (
            f"at the base commit {run.base[:12]}"
            if name.startswith(_PINNED)
            else "in the run"
        )
        return f"no file {name} {where}"
    found = [line.strip() for line in lines[number - 1 : number - 1 + len(wanted)]]
    excerpt = (
        len(wanted) == 1
        and len(found) == 1
        and len(wanted[0]) >= _EXCERPT_MIN
        and wanted[0] in found[0]
    )
    if found != wanted and not excerpt:
        return f"{name}:{number} reads {found!r}, quoted {wanted!r}"
    return ""


# --- the proposals ---------------------------------------------------------------


@dataclass(frozen=True)
class Evidence:
    """A proposal of a run that passed, its hash and the check of a second agent.

    Attributes:
        proposal (dict[str, object] | None): The proposal as loaded, or None.
        proposal_sha256 (str): The hash of the proposal file, or the empty string.
        second (dict[str, object] | None): The check of a second agent, or None.

    Examples:
        ```{python}
        from babregen.review.coding import Evidence

        print(Evidence().proposal, Evidence().proposal_sha256 == "")
        ```
    """

    proposal: dict[str, object] | None = None
    proposal_sha256: str = ""
    second: dict[str, object] | None = None


def _load(
    path: Path, rel: str, kind: str, problems: list[Problem]
) -> dict[str, object] | None:
    """A review file written by an agent: a file that fails its format is a problem."""
    try:
        return _engine.load(path, kind)
    except _engine.Invalid as exc:
        problems.append(Problem(rel, 1, str(exc).removeprefix(f"{path}: ")))
        return None


def _blank(value: object) -> bool:
    return not str(value).strip()


def _proposal_problems(
    entry: _Entry, reader: _Reader, data: dict[str, object], text: str, rel: str
) -> list[Problem]:
    run, lines = entry.run, _Lines(text)
    problems: list[Problem] = []

    def bad(line: int, message: str) -> None:
        problems.append(Problem(rel, line, message))

    if data["run"] != entry.name:
        bad(lines.key("run"), f"run is {data['run']!r}, the run is {entry.name!r}")
    if data.get("final_attempt") != run.final_attempt:
        bad(
            lines.key("final_attempt"),
            f"final_attempt is {data.get('final_attempt')!r}, run.toml says {run.final_attempt!r}",
        )
    final = run.final
    failed = final.evaluations_failed + final.evaluations_errors if final else 0
    total = failed + final.evaluations_passed if final else 0
    if data["evaluations_failed"] != failed or data["evaluations_total"] != total:
        bad(
            lines.key("evaluations_failed"),
            f"evaluations_failed/evaluations_total are {data['evaluations_failed']}/"
            f"{data['evaluations_total']}, run.toml says {failed}/{total}",
        )
    gaps = [key for key in ("gap_report", "gap_report_comment") if key in data]
    quotes = _engine.tables(data, "quote", optional=True)
    if not run.has_report:
        if gaps or quotes:
            bad(
                1,
                "the run has no report.md, so there is no gap_report, comment or quote",
            )
    else:
        for key in ("gap_report", "gap_report_comment"):
            if key not in data:
                bad(1, f"missing key `{key}`: the run has a report.md")
        if data.get("gap_report") in ("yes", "partly") and not quotes:
            bad(
                lines.key("gap_report"),
                "gap_report yes or partly needs a quote of report.md",
            )
    for number, quote in enumerate(quotes):
        at = lines.table("quote", number)
        if quote["role"] != "gap report":
            bad(at, "a quote of the proposal itself has the role `gap report`")
        if message := _quote_problem(reader, run, quote):
            bad(at, f"quote {number + 1}: {message}")
    groups = _engine.tables(data, "group")
    low, high = _GROUPS
    if not low <= len(groups) <= high:
        bad(1, f"{len(groups)} groups; a proposal has {low} to {high}")
    dominant = data["dominant_group"]
    if not isinstance(dominant, int) or not 1 <= dominant <= len(groups):
        bad(lines.key("dominant_group"), "dominant_group is not the number of a group")
    else:
        chosen = groups[dominant - 1]
        if chosen["category"] != data["category"]:
            bad(
                lines.key("category"),
                "the category of the run is not that of its dominant group",
            )
        if chosen["evaluations"] != max(
            _engine.to_int(g["evaluations"]) for g in groups
        ):
            bad(
                lines.key("dominant_group"),
                "the dominant group is not the one with the most evaluations",
            )
    distinct = {test for group in groups for test in _engine.strings(group, "tests")}
    if len(distinct) != data["evaluations_failed"]:
        bad(
            lines.table("group", 0),
            f"the groups name {len(distinct)} distinct evaluations, evaluations_failed is "
            f"{data['evaluations_failed']}",
        )
    for index, group in enumerate(groups):
        at, tag = lines.table("group", index), f"group {index + 1}"
        if len(_engine.strings(group, "tests")) != group["evaluations"]:
            bad(at, f"{tag}: tests and evaluations differ in number")
        grouped = _engine.tables(group, "quote", optional=True)
        roles = [quote["role"] for quote in grouped]
        if "score" not in roles or "rebuild" not in roles:
            bad(at, f"{tag}: needs a quote of role score and one of role rebuild")
        if "records" not in roles and _blank(group["records_searched"]):
            bad(at, f"{tag}: needs a records quote or records_searched")
        if not _QUOTE_LINES[0] <= len(grouped) <= _QUOTE_LINES[1]:
            bad(at, f"{tag}: {len(grouped)} quotes; a group has 1 to 6")
        for number, quote in enumerate(grouped):
            if message := _quote_problem(reader, run, quote):
                bad(
                    lines.group_quote(index, number),
                    f"{tag}, quote {number + 1}: {message}",
                )
    return problems


def _second_problems(
    entry: _Entry,
    data: dict[str, object],
    proposal: dict[str, object],
    digest: str,
    rel: str,
) -> list[Problem]:
    found = []
    if data["run"] != entry.name:
        found.append(f"run is {data['run']!r}, the run is {entry.name!r}")
    if data["proposal_sha256"] != digest:
        found.append(
            "proposal_sha256 is not the hash of the proposal file; check the current one"
        )
    if data["agrees"] != (data["category"] == proposal["category"]):
        found.append(
            "agrees must be true exactly when category is the category of the proposal"
        )
    return [Problem(rel, 1, message) for message in found]


def _run_problems(ctx: _Coding, only: str | None) -> list[Problem]:
    """Check the manifest against the run directories: no run changed since the start."""
    problems: list[Problem] = []
    manifest = _Lines(ctx.manifest_text)
    for entry in ctx.entries:
        if only is not None and entry.name != only:
            continue
        at = manifest.table("run", entry.index)
        if entry.table["run_sha256"] != entry.run.run_sha256:
            problems.append(
                Problem(
                    ctx.rel_of(MANIFEST),
                    at,
                    f"{entry.name}: run.toml changed since the start",
                )
            )
        if entry.table["has_report"] != entry.run.has_report:
            problems.append(
                Problem(
                    ctx.rel_of(MANIFEST),
                    at,
                    f"{entry.name}: report.md was added or removed",
                )
            )
    return problems


def _evidence(
    ctx: _Coding, reader: _Reader, only: str | None
) -> tuple[dict[str, Evidence], list[Problem]]:
    """Check every proposal and second check of the runs against the files.

    This is the one place that reads ``proposals/``. The first stage never calls it.
    """
    problems: list[Problem] = []
    found: dict[str, Evidence] = {}
    names = {entry.name for entry in ctx.entries}
    folder = ctx.path / PROPOSALS
    for item in sorted(folder.iterdir()) if folder.is_dir() else []:
        stem = item.name.removesuffix(".check.toml").removesuffix(".toml")
        if item.name.startswith(".") or (item.name.endswith(".toml") and stem in names):
            continue
        problems.append(
            Problem(ctx.rel_of(PROPOSALS, item.name), 1, "is not a proposal of a run")
        )
    for entry in ctx.entries:
        if only is not None and entry.name != only:
            continue
        rel = ctx.rel_of(PROPOSALS, f"{entry.name}.toml")
        path = ctx.path / PROPOSALS / f"{entry.name}.toml"
        second_rel = ctx.rel_of(PROPOSALS, f"{entry.name}.check.toml")
        second_path = ctx.path / PROPOSALS / f"{entry.name}.check.toml"
        if not path.is_file():
            if second_path.is_file():
                problems.append(Problem(second_rel, 1, "a check without a proposal"))
            continue
        before = len(problems)
        data = _load(path, rel, "proposal", problems)
        if data is None:
            continue
        text = path.read_text(encoding="utf-8")
        problems += _proposal_problems(entry, reader, data, text, rel)
        digest = sha256(path)
        second: dict[str, object] | None = None
        if second_path.is_file():
            second = _load(second_path, second_rel, "proposal-check", problems)
            if second is not None:
                problems += _second_problems(entry, second, data, digest, second_rel)
        if len(problems) == before:
            found[entry.name] = Evidence(data, digest, second)
    return found, problems


# --- the page --------------------------------------------------------------------


def _code(text: str) -> str:
    """Escaped text in which a `span` between backticks becomes ``<code>``."""
    return re.sub(r"`([^`]+)`", r"<code>\1</code>", esc(text))


def _numbered(text: str) -> str:
    lines = _engine.split_lines(text)
    width = len(str(len(lines)))
    body = "\n".join(f"{n:>{width}}  {esc(line)}" for n, line in enumerate(lines, 1))
    return f"<pre>{body}</pre>"


def _file_details(label: str, text: str) -> str:
    count = len(_engine.split_lines(text))
    lines = "1 line" if count == 1 else f"{count} lines"
    return details(f"{label} ({lines})", _numbered(text))


def _history(run: Run) -> str:
    parts = []
    for attempt in run.attempts:
        if attempt.wrote_module:
            total = (
                attempt.evaluations_passed
                + attempt.evaluations_failed
                + attempt.evaluations_errors
            )
            parts.append(
                f"attempt {attempt.n}: {attempt.evaluations_passed} of {total} passed"
                + _not_run(attempt.evaluations_skipped)
            )
        else:
            why = f" ({attempt.candidate_class})" if attempt.candidate_class else ""
            parts.append(f"attempt {attempt.n}: no module written{why}")
    return "; ".join(parts)


def _not_run(count: int) -> str:
    """``, N did not run`` for the evaluations of an attempt that had no verdict."""
    return f", {count} did not run" if count else ""


def _facts(entry: _Entry, reader: _Reader) -> tuple[str, str]:
    """The always visible summary and the facts shown after the start of a run."""
    run = entry.run
    final = run.final
    if final:
        total = (
            final.evaluations_passed
            + final.evaluations_failed
            + final.evaluations_errors
        )
        head = (
            f"final attempt {final.n}, <strong>{final.evaluations_passed} of {total}</strong> "
            "evaluations pass" + _not_run(final.evaluations_skipped)
        )
    else:
        head = "no module was written"
    history = _history(run) + "."
    summary = (
        f"<p>Unit <code>{esc(run.unit)}</code> &middot; protocol {esc(run.protocol)} &middot; "
        f"{head}</p>"
        + (
            f"<p>{marks}</p>"
            if (marks := _view.strip(run, history))
            else f'<p class="small">{esc(history)}</p>'
        )
    )
    parts: list[str] = []
    failures = evaluation_failures(run) if final else ()
    if final:
        parts.append(
            f"<h3>Failing evaluations of attempt {final.n} "
            f"(from evaluations-{final.n}.txt)</h3>"
        )
        listed = final.evaluations_failed + final.evaluations_errors
        if failures:
            parts.append(_view.rows_html(run, lambda name: reader.lines(run, name)))
            if len(failures) != listed:
                parts.append(
                    f'<p class="small">The file lists {len(failures)}, run.toml counts {listed}.</p>'
                )
        else:
            parts.append(
                f'<p class="small">The file lists none; run.toml counts {listed}.</p>'
            )
        if final.evaluations_skipped:
            # accept/2 rejects a run for these, also where no evaluation fails
            skips = evaluation_skips(run)
            parts.append(
                f"<h3>Evaluations of attempt {final.n} that did not run to a verdict "
                f"(from evaluations-{final.n}.txt)</h3>"
                "<p>The acceptance rule rejects a run in which an evaluation did not run.</p>"
            )
            if skips:
                items = "".join(
                    f"<li><code>{esc(s.kind)} {esc(s.nodeid)}</code>"
                    + (f"<pre>{esc(chr(10).join(s.crash))}</pre>" if s.crash else "")
                    + "</li>"
                    for s in skips
                )
                parts.append(f"<ul>{items}</ul>")
            if len(skips) != final.evaluations_skipped:
                parts.append(
                    f'<p class="small">The file lists {len(skips)}, run.toml counts '
                    f"{final.evaluations_skipped}.</p>"
                )
        record = _engine.table(run.record, "final", optional=True)
        counts = (
            f"Dependents: {record.get('dependents_passed', 0)} passed, "
            f"{record.get('dependents_failed', 0)} failed. Unit tests: "
            f"{record.get('unit_tests_passed', 0)} passed, "
            f"{record.get('unit_tests_failed', 0)} failed, "
            f"{record.get('unit_tests_errors', 0)} errors."
        )
        parts.append(f"<p>{esc(counts)}</p>")
        if failed := dependents_failures(run):
            parts.append(
                "<ul>"
                + "".join(f"<li><code>FAIL {esc(line)}</code></li>" for line in failed)
                + "</ul>"
            )
    else:
        parts.append(
            "<p>No module was evaluated in this run. The sessions of the run, if it has "
            "them, are in <code>sessions.jsonl</code> of the run directory.</p>"
        )
    shown: list[tuple[str, str | None]] = [
        ("bundle.md (all the generator saw)", "bundle.md")
    ]
    if final and (kept := candidate_file(run, final.n)):
        shown.append((f"{kept.name} (the final rebuild)", kept.name))
    if final:
        shown.append((f"evaluations-{final.n}.txt", f"evaluations-{final.n}.txt"))
    shown += [
        ("report.md (the gap report)", "report.md"),
        ("unit_tests.txt", "unit_tests.txt"),
    ]
    shown += [("dependents.txt", "dependents.txt")]
    tests = sorted(
        {f.nodeid.split("::", 1)[0] for f in failures if f.nodeid.startswith("tests/")}
    )
    pieces = []
    for label, name in shown:
        if name and (text := reader.text(run, name)) is not None:
            pieces.append(_file_details(label, text))
    for name in tests:
        if (text := reader.text(run, name)) is not None:
            pieces.append(
                _file_details(f"{name} @ {run.base[:7]} (an evaluation)", text)
            )
        else:
            pieces.append(
                f'<p class="small">{esc(name)} is not in the repository at {run.base[:7]}.</p>'
            )
    if final:
        parts.append("<h3>What the last repair changed</h3>" + _view.diff_html(run))
    parts.append("<h3>Files, with line numbers</h3>" + "".join(pieces))
    parts.append(details("The categories", terms_table(vocab.CATEGORIES)))
    return summary, "".join(parts)


def _quote_html(quote: dict[str, object]) -> str:
    label = f"{str(quote['role']).capitalize()}: {quote['file']}, line {quote['line']}"
    return f'<p class="small"><strong>{esc(label)}</strong></p><pre>{esc(quote["text"])}</pre>'


def _pairs(pairs: list[tuple[str, object]]) -> str:
    rows = "".join(
        f"<dt>{esc(key)}</dt><dd>{esc(value)}</dd>" for key, value in pairs if value
    )
    return f"<dl>{rows}</dl>"


def _side_by_side(own: dict[str, object], evidence: Evidence) -> str:
    """The own answer and the proposal next to each other, and whether they name one category."""
    data = evidence.proposal
    assert data is not None
    left = _pairs(
        [
            ("Category", own["category"]),
            ("Confidence", own["confidence"]),
            ("The gap report names the dominant cause", own.get("gap_report", "")),
            ("Reason", own["reason"]),
            ("Note", own["note"]),
        ]
    )
    right = _pairs(
        [
            ("Proposed category", data["category"]),
            ("Confidence of the proposer", data["confidence"]),
            ("The gap report names the dominant cause", data.get("gap_report", "")),
            ("Dominant cause", data["dominant_cause"]),
            ("Why", data["reason"]),
        ]
    )
    same = (
        "the same category"
        if own["category"] == data["category"]
        else "different categories"
    )
    return (
        "<h3>Your answer and the proposal</h3>"
        '<div class="two"><div><h4>Your own answer (saved on the first page)</h4>'
        f"{left}</div><div><h4>Proposal of {esc(data['proposed_by'])}</h4>{right}</div></div>"
        f'<p class="small">Your answer and the proposal name {same}.</p>'
    )


def _proposal_html(evidence: Evidence) -> str:
    """The causes of the proposal with their checked quotes, the gap report and the check
    of a second agent: what the second page shows below the two answers."""
    data = evidence.proposal
    assert data is not None
    total = data["evaluations_total"]
    out = []
    second = evidence.second
    if second is None:
        out.append('<p class="small">No second agent checked this proposal.</p>')
    elif second["agrees"]:
        out.append(
            f"<p><strong>Second agent ({esc(second['checked_by'])}):</strong> agrees.</p>"
            + details("Comment of the second agent", f"<p>{esc(second['comment'])}</p>")
        )
    else:
        out.append(
            f"<p><strong>Second agent ({esc(second['checked_by'])}) disagrees</strong> and "
            f"reads the run as {esc(second['category'])}.</p>"
            + details("Comment of the second agent", f"<p>{esc(second['comment'])}</p>")
        )
    out += [
        "<h3>The causes of the proposal</h3>",
        '<p class="small">babregen compared every quote with its file.</p>',
    ]
    for number, group in enumerate(_engine.tables(data, "group"), 1):
        lead = ", proposed as dominant" if number == data["dominant_group"] else ""
        body = [
            f"<p><strong>Expected:</strong> {esc(group['expected'])}</p>",
            f"<p><strong>Delivered:</strong> {esc(group['delivered'])}</p>",
        ]
        quotes = _engine.tables(group, "quote", optional=True)
        body += [_quote_html(q) for q in quotes if q["role"] != "records"]
        records = [q for q in quotes if q["role"] == "records"]
        if records:
            body += [_quote_html(q) for q in records]
        else:
            body.append(
                "<p><strong>Records:</strong> no passage found. Searched for: "
                f"{esc(group['records_searched'])}</p>"
            )
        tests = "".join(
            f"<li><code>{esc(t)}</code></li>" for t in _engine.strings(group, "tests")
        )
        body.append(
            f'<p class="small">The failing evaluations of this cause:</p><ul>{tests}</ul>'
        )
        out.append(
            details(
                f"Cause {number}: {group['title']} (fails {group['evaluations']} of "
                f"{total} evaluations{lead})",
                "".join(body),
            )
        )
    if "gap_report" in data:
        out.append(
            details(
                "Gap report: the comment and the quotes of the proposal",
                f"<p>{esc(data['gap_report_comment'])}</p>"
                + "".join(
                    _quote_html(q) for q in _engine.tables(data, "quote", optional=True)
                ),
            )
        )
    return "".join(out)


def _vocabulary_intro() -> str:
    steps = "".join(f"<li>{_code(step)}</li>" for step in PROCEDURE)
    rules = "".join(f"<li>{_code(rule)}</li>" for rule in RULES)
    return (
        "<h3>Categories</h3>"
        + terms_table(vocab.CATEGORIES)
        + "<h3>Confidence</h3>"
        + terms_table(vocab.CONFIDENCE, hints=False)
        + "<h3>Does the gap report name the dominant cause?</h3>"
        + terms_table(vocab.GAP_ANSWERS, hints=False)
        + f"<h3>Procedure per run</h3><ol>{steps}</ol><h3>Rules</h3><ul>{rules}</ul>"
    )


_INTRO = {
    OWN: (
        "<h2>How to code: stage 1 of 2, your own answer</h2>"
        "<p>Press <em>Start this run</em> on a run, read the facts, and answer on your own: "
        "category, confidence, the gap report where the run has one, and one line of "
        "reason. <em>Save my answer</em> locks these for good. Nothing is selected for you. "
        "This page shows no proposal of an agent. Check your name above, answer every "
        "run, then hand in the answers with the bar at the top: it submits them where an "
        "interface serves this page, and it downloads a file for whoever operates the "
        "commands where the page is opened as a file. For a run that has a proposal, a "
        "second page follows after your answers are taken in: it "
        "shows your answer next to the proposal and asks for a final answer.</p>"
    ),
    FINAL: (
        "<h2>How to code: stage 2 of 2, the final answer</h2>"
        "<p>An agent proposed a coding for each run on this page. A run shows its facts, "
        "your own answer from the first page, the proposal with the quotes that babregen "
        "compared with their files, and the check of a second agent where there is one. "
        "Answer again: the final category and confidence, and a reason, which is required "
        "if the final category differs from your own. <em>Save final answer</em> locks "
        "these for good. Nothing is selected for you. A run without a proposal was "
        "finished after the first stage and is not on this page. Check your name above, "
        "answer every run, then hand in the answers with the bar at the top.</p>"
    ),
}
_ON_DEMAND = "Categories, confidence, the question about the gap report, the procedure and the rules"
_PRINT = (
    '<p class="printnote">This print shows what was open on the screen. A closed row or '
    "file is not printed: open it before printing.</p>"
)
_FROM_ITEM = ("name", "run_sha256", "proposal_sha256")
_NOT_ASKED = {OWN: ("proposal_sha256",), FINAL: ("gap_report",)}


def _spec(
    ctx: _Coding,
    stage: str,
    items: list[Item],
    runs: list[Run],
    questions: tuple[Question, ...],
    previous_sha256: str,
) -> PageSpec:
    """The page of one stage: the items, the questions, and the export table of its file."""
    table = next(t for t in formats.FIELDS["coding-answers"] if t.type == "table")
    keys = [f.key for f in table.items if f.key not in _NOT_ASKED[stage]]
    number = vocab.CODING_STAGES.index(stage) + 1
    what = "own answers" if stage == OWN else "final answers"
    count = len(items)
    return PageSpec(
        title=(
            f"Coding of {count} rejected {'run' if count == 1 else 'runs'}, stage "
            f"{number} of {len(vocab.CODING_STAGES)}: {what}"
        ),
        intro_html=_PRINT
        + _INTRO[stage]
        + details(_ON_DEMAND, _vocabulary_intro())
        + _view.overview([(run, _history(run) + ".") for run in runs]),
        items=tuple(items),
        questions=questions,
        start_key="started_at",
        save_key="saved_at",
        start_label="Start this run",
        save_label="Save my answer" if stage == OWN else "Save final answer",
        meta=(MetaField("coder", "Your name"),),
        kind="coding-answers",
        file_prefix=f"coding-{stage}",
        top=(
            Column("format", "const", value=formats.FORMAT),
            Column("stage", "const", value=stage),
            Column("coder", "meta"),
            Column("page_sha256", "meta"),
            Column("previous_sha256", "const", value=previous_sha256),
            Column("exported_at", "meta"),
        ),
        columns=tuple(
            Column(key, "item" if key in _FROM_ITEM else "state") for key in keys
        ),
    )


_NOTE = Question("note", "Note (optional)", kind="text", required=False)


def _own_spec(ctx: _Coding, reader: _Reader) -> PageSpec:
    """The first page, from the run directories only: no proposal is read or shown."""
    items = []
    count = len(ctx.entries)
    for number, entry in enumerate(ctx.entries, 1):
        summary, facts = _facts(entry, reader)
        items.append(
            Item(
                f"run-{number}",
                f"Run {number} of {count}: {entry.name}",
                summary_html=summary,
                facts_html=facts,
                skip=() if entry.run.has_report else ("gap_report",),
                consts={"name": entry.name, "run_sha256": entry.run.run_sha256},
            )
        )
    questions = (
        Question("category", "1. Category of the run", choices=vocab.CATEGORIES),
        Question("confidence", "2. Your confidence", choices=vocab.CONFIDENCE),
        Question(
            "gap_report",
            "3. Does the gap report (report.md) name the dominant cause?",
            choices=vocab.GAP_ANSWERS,
        ),
        Question("reason", "4. Reason, one line", kind="line"),
        _NOTE,
    )
    return _spec(ctx, OWN, items, [e.run for e in ctx.entries], questions, "")


@dataclass(frozen=True)
class _Final:
    """What the second page and its answers are built from: the checked proposals and the
    own answers that were taken in."""

    found: dict[str, Evidence]
    own: dict[str, dict[str, object]]
    coder: str
    exported: int
    previous_sha256: str

    def entries(self, ctx: _Coding) -> tuple[_Entry, ...]:
        """The runs on the second page: those that have a proposal."""
        return tuple(e for e in ctx.entries if e.name in self.found)


def _final_spec(ctx: _Coding, reader: _Reader, final: _Final) -> PageSpec:
    """The second page: for each run with a proposal, the facts, the own answer, the
    checked proposal and the check of a second agent."""
    items = []
    shown = final.entries(ctx)
    for number, entry in enumerate(shown, 1):
        evidence, own = final.found[entry.name], final.own[entry.name]
        summary, facts = _facts(entry, reader)
        items.append(
            Item(
                f"run-{number}",
                f"Run {number} of {len(shown)}: {entry.name}",
                summary_html=summary,
                facts_html=facts
                + _side_by_side(own, evidence)
                + _proposal_html(evidence),
                consts={
                    "name": entry.name,
                    "run_sha256": entry.run.run_sha256,
                    "proposal_sha256": evidence.proposal_sha256,
                    "own_category": str(own["category"]),
                },
            )
        )
    questions = (
        Question("category", "1. Final category", choices=vocab.CATEGORIES),
        Question("confidence", "2. Final confidence", choices=vocab.CONFIDENCE),
        Question(
            "reason",
            "3. Reason, one line (required if the final category differs from your own)",
            kind="line",
            required=False,
            differs=("category", "own_category"),
        ),
        _NOTE,
    )
    return _spec(
        ctx, FINAL, items, [e.run for e in shown], questions, final.previous_sha256
    )


def _own_answers(ctx: _Coding) -> tuple[dict[str, dict[str, object]], list[Problem]]:
    """The rows of ``answers-own.toml`` by run, if the file is whole; else the problems."""
    rel = ctx.rel_of(_answers_file(OWN))
    problems: list[Problem] = []
    data = _load(ctx.path / _answers_file(OWN), rel, "coding-answers", problems)
    if data is None:
        return {}, problems
    rows = _engine.tables(data, "run")
    if data["stage"] != OWN:
        problems.append(Problem(rel, 1, f"stage is {data['stage']}, not {OWN}"))
    if [str(r["name"]) for r in rows] != [e.name for e in ctx.entries]:
        problems.append(
            Problem(rel, 1, "the file does not hold the runs of the coding")
        )
    return ({str(r["name"]): r for r in rows} if not problems else {}), problems


def _final_inputs(
    ctx: _Coding, found: dict[str, Evidence]
) -> tuple[_Final | None, list[Problem]]:
    """The own answers that were taken in, with the checked proposals: the second stage."""
    own, problems = _own_answers(ctx)
    if problems:
        return None, problems
    path = ctx.path / _answers_file(OWN)
    data = formats.load(path, "coding-answers")
    return (
        _Final(
            found,
            own,
            str(data["coder"]),
            int(_moment(data["exported_at"]).timestamp()),
            sha256(path),
        ),
        [],
    )


def _second_stage(ctx: _Coding, reader: _Reader) -> tuple[_Final | None, list[Problem]]:
    """Check the proposals and read the own answers: what `page` and `intake` build the
    second stage from. It is called only once the own answers are taken in, because it is
    the one place that reads ``proposals/``, apart from `check`. A coding in which no run
    has a proposal gives a `_Final` with no runs: there is no second stage.
    """
    found, problems = _evidence(ctx, reader, None)
    if problems:
        return None, problems
    return _final_inputs(ctx, found)


# --- the answers -----------------------------------------------------------------


def _moment(value: object) -> datetime:
    """A time of a loaded file, which the formats guarantee to be a date of the calendar."""
    moment = formats.parse_time(str(value))
    assert moment is not None, value
    return moment


@dataclass
class _Want:
    """What an answers file of one stage must hold."""

    stage: str
    entries: tuple[_Entry, ...]
    page_sha256: str | None
    previous_sha256: str
    found: dict[str, Evidence] = field(default_factory=dict)
    own: dict[str, dict[str, object]] = field(default_factory=dict)
    coder: str | None = None
    floor: int | None = None


def _answer_problems(ctx: _Coding, path: Path, rel: str, want: _Want) -> list[Problem]:
    """Validate an answers file (a downloaded file or an archived one) against the inputs."""
    problems: list[Problem] = []
    data = _load(path, rel, "coding-answers", problems)
    if data is None:
        return problems
    lines = _Lines(path.read_text(encoding="utf-8"))

    def bad(line: int, message: str) -> None:
        problems.append(Problem(rel, line, message))

    if data["stage"] != want.stage:
        bad(lines.key("stage"), f"stage is {data['stage']}, not {want.stage}")
    if want.page_sha256 is not None and data["page_sha256"] != want.page_sha256:
        bad(
            lines.key("page_sha256"),
            "page_sha256 is not that of the page rebuilt from the inputs; the page, a "
            "proposal or a run changed, or the file is from another page",
        )
    if data["previous_sha256"] != want.previous_sha256:
        bad(
            lines.key("previous_sha256"),
            (
                "previous_sha256 is not the hash of the own answers file"
                if want.previous_sha256
                else "previous_sha256 must be empty: the own answers come first"
            ),
        )
    if want.coder is not None and data["coder"] != want.coder:
        bad(
            lines.key("coder"),
            f"coder {data['coder']!r} differs from the own answers",
        )
    rows = _engine.tables(data, "run")
    names = [str(row["name"]) for row in rows]
    expected = [entry.name for entry in want.entries]
    if names != expected:
        bad(
            lines.table("run"),
            f"the file holds the runs {names}, the page has {expected}",
        )
        return problems
    exported = _moment(data["exported_at"])
    if exported > datetime.now(UTC) + SKEW:
        bad(lines.key("exported_at"), "exported_at is not a time in the past")
    for index, (entry, row) in enumerate(zip(want.entries, rows, strict=True)):
        at, name = lines.table("run", index), entry.name

        def wrong(key: str, message: str, at: int = at, name: str = name) -> None:
            bad(lines.key(key, at), f"{name}: {message}")

        if row["run_sha256"] != entry.run.run_sha256:
            wrong("run_sha256", "run_sha256 is not the hash of run.toml")
        started, saved = _moment(row["started_at"]), _moment(row["saved_at"])
        if started > saved:
            wrong("saved_at", "saved_at is before started_at")
        if saved > exported:
            wrong("saved_at", "a run was saved after exported_at")
        if want.floor is not None and started.timestamp() < want.floor - SKEW.seconds:
            wrong(
                "started_at",
                "started_at is before the own answers were taken in and committed",
            )
        if want.stage == OWN:
            if "proposal_sha256" in row:
                wrong(
                    "proposal_sha256",
                    "proposal_sha256 belongs to stage final: the first page knows no "
                    "proposal",
                )
            if bool(row.get("gap_report")) != entry.run.has_report:
                wrong(
                    "gap_report",
                    "gap_report is asked exactly when the run has a report.md",
                )
            if _blank(row["reason"]):
                wrong("reason", "reason is required: one line")
        else:
            if row.get("proposal_sha256") != want.found[name].proposal_sha256:
                wrong(
                    "proposal_sha256",
                    "proposal_sha256 is not the hash of the proposal file",
                )
            if "gap_report" in row:
                wrong("gap_report", "gap_report belongs to stage own")
            if row["category"] != want.own[name]["category"] and _blank(row["reason"]):
                wrong(
                    "reason",
                    "reason is required: the final category differs from the own one",
                )
    return problems


def _seconds(start: str, end: str) -> str:
    took = formats.seconds(start, end)
    return "-" if took is None else str(took)


def summary_table(
    own: dict[str, object], final: dict[str, object], found: dict[str, Evidence]
) -> str:
    """The table printed after the last intake: both answers and the values derived from them.

    The derived values are computed here and stored nowhere: ``revised`` (the final
    category differs from the own one), ``followed`` (the final category is that of the
    proposal), ``matched`` (the own category is that of the proposal) and the seconds
    of the two steps. A run without a proposal has no final answer and shows ``-``.

    Args:
        own: The parsed file of the own answers.
        final: The parsed file of the final answers.
        found: The checked proposals by run name.

    Returns:
        str: The table as text, one row per run.

    Examples:
        ```{python}
        from babregen.review.coding import summary_table

        print(summary_table({"run": []}, {"run": []}, {}))
        ```
    """
    header = (
        "run",
        "own",
        "final",
        "proposal",
        "revised",
        "followed",
        "matched",
        "seconds own",
        "seconds final",
    )
    later = {row["name"]: row for row in _engine.tables(final, "run")}
    rows = [header]
    for row in _engine.tables(own, "run"):
        proposal = found.get(row["name"], Evidence()).proposal
        last = later.get(row["name"])
        theirs = str(proposal["category"]) if proposal else "-"

        def judged(yes: bool, last: object = last) -> str:
            return "-" if last is None else ("yes" if yes else "no")

        rows.append(
            (
                str(row["name"]),
                str(row["category"]),
                str(last["category"]) if last else "-",
                theirs,
                judged(bool(last and last["category"] != row["category"])),
                judged(bool(last and last["category"] == theirs)),
                ("yes" if row["category"] == theirs else "no") if proposal else "-",
                _seconds(str(row["started_at"]), str(row["saved_at"])),
                (
                    _seconds(str(last["started_at"]), str(last["saved_at"]))
                    if last
                    else "-"
                ),
            )
        )
    widths = [max(len(r[i]) for r in rows) for i in range(len(header))]
    return "\n".join(
        "  ".join(c.ljust(w) for c, w in zip(r, widths, strict=True)).rstrip()
        for r in rows
    )


def proposal_comparison(root: Path, directory: Path | str) -> str:
    """The answers of a finished coding beside the proposals: the table of `summary_table`.

    `intake` prints this table once, after the final answers are taken in. This function
    gives it again at any later time, from the files. It is empty until
    ``answers-final.toml`` exists, so nothing of a proposal is shown before the final
    answers are given. A proposal enters the table only if the hash of its file is the
    ``proposal_sha256`` that the final answer of the run records: that is the proposal
    that was shown, and it passed the check when the answer was taken in. Another run
    shows ``-`` in the columns of the proposal. Like a report, this is no check: `check`
    names what changed since.

    Args:
        root: The project root.
        directory: The review directory of the coding, below ``regen/runs/``.

    Returns:
        str: The table as text, one row per run, or the empty string without final
            answers.

    Raises:
        ConfigurationError: If the directory is no coding directory.

    Examples:
        ```{python}
        from babregen.review.coding import proposal_comparison

        print(proposal_comparison.__name__)
        ```
    """
    ctx = _open(root, directory)
    first, last = (ctx.path / _answers_file(stage) for stage in (OWN, FINAL))
    if not (first.is_file() and last.is_file()):
        return ""
    own = tomllib.loads(first.read_text(encoding="utf-8"))
    final = tomllib.loads(last.read_text(encoding="utf-8"))
    recorded = {
        str(row.get("name", "")): str(row.get("proposal_sha256", ""))
        for row in _engine.tables(final, "run")
    }
    kept: dict[str, Evidence] = {}
    for name, digest in recorded.items():
        file = ctx.path / PROPOSALS / f"{name}.toml"
        if not digest or not file.is_file() or sha256(file) != digest:
            continue
        try:
            kept[name] = Evidence(tomllib.loads(file.read_text("utf-8")), digest)
        except (tomllib.TOMLDecodeError, UnicodeDecodeError):
            continue
    return summary_table(own, final, kept)


# --- the commands ----------------------------------------------------------------


def _next_stage(ctx: _Coding) -> str | None:
    """The first stage whose answers are not taken in; ``None`` if both are."""
    for stage in vocab.CODING_STAGES:
        if not (ctx.path / _answers_file(stage)).exists():
            return stage
    return None


def next_stage(root: Path, directory: Path | str) -> str:
    """The stage whose page is the next one.

    It is ``own`` until ``answers-own.toml`` exists, then ``final`` until ``answers-final.toml``
    does. Only the existence of the files is looked at.

    Args:
        root: The project root.
        directory: The review directory.

    Returns:
        str: ``own`` or ``final``; ``""`` if both are taken in.

    Raises:
        ConfigurationError: If the directory holds no ``coding.toml``.

    Examples:
        ```{python}
        from babregen.review.coding import next_stage

        print(next_stage.__name__)
        ```
    """
    return _next_stage(_open(root, directory)) or ""


def _no_proposal(ctx: _Coding) -> str:
    """Why there is no second page when no run has a proposal: `page` raises it and
    `status` returns it."""
    return (
        f"{ctx.rel}: no run has a proposal, so there is no second stage; a run "
        "without a proposal is finished after the first stage"
    )


def _page_problems(ctx: _Coding, stage: str, spec: PageSpec) -> list[Problem]:
    """The page file of a stage, if it is there, must be the rebuild."""
    target = ctx.path / _page_file(stage)
    if target.is_file() and not page_file_matches(target, {build_page(spec, ctx.root)}):
        return [
            Problem(
                ctx.rel_of(_page_file(stage)), 1, "is not the page that the files give"
            )
        ]
    return []


def _commit_problems(ctx: _Coding, notes: list[str] | None) -> list[Problem]:
    """The answers files must be committed in order, one commit each, and unchanged.

    The own answers are committed before, and not together with, the final answers. The
    newest file may wait for its commit: that is a note, never a problem.
    """
    out: list[Problem] = []
    names = [
        _answers_file(st)
        for st in vocab.CODING_STAGES
        if (ctx.path / _answers_file(st)).is_file()
    ]
    commits: dict[str, str] = {}
    for index, name in enumerate(names):
        rel = ctx.rel_of(name)
        try:
            where = _git.state(ctx.root, rel)
            # also for a file that changed since: its place in the order is checked
            commits[name] = "" if where == "untracked" else _git.added_in(ctx.root, rel)
        except ConfigurationError as exc:
            out.append(Problem(rel, 1, str(exc)))
            continue
        if commits[name]:
            again = _engine.rewritten(ctx.root, rel)
            if again:
                out.append(Problem(rel, 1, again))
        if where == "modified":
            out.append(Problem(rel, 1, "changed since its commit"))
        elif where == "untracked" and index == len(names) - 1:
            if notes is not None:
                notes.append(f"{rel}: not yet committed")
        elif where == "untracked":
            out.append(Problem(rel, 1, f"not committed, but {names[index + 1]} exists"))
        elif not commits[name]:
            out.append(Problem(rel, 1, _engine.NO_ADDING_COMMIT))
    if len(names) == 2 and commits.get(names[0]) and commits.get(names[1]):
        first, second = commits[names[0]], commits[names[1]]
        rel = ctx.rel_of(names[1])
        try:
            wrong = _engine.order_problem(ctx.root, names[0], first, names[1], second)
        except ConfigurationError as exc:
            wrong = str(exc)
        if wrong:
            out.append(Problem(rel, 1, wrong))
    return out


def _floor(ctx: _Coding, final: _Final) -> int:
    """The earliest time the second page may have been started: the own answers were
    exported, and, if they are committed, committed."""
    rel = ctx.rel_of(_answers_file(OWN))
    if _git.is_committed_clean(ctx.root, rel):
        return max(
            final.exported, _git.commit_time(ctx.root, _git.added_in(ctx.root, rel))
        )
    return final.exported


def check(
    root: Path,
    directory: Path | str,
    run: str | None = None,
    *,
    notes: list[str] | None = None,
) -> list[Problem]:
    """Verify what exists of a coding: the proposals, both pages and both answers files.

    Before the own answers are taken in, ``check DIR`` verifies the manifest, the runs and
    the first page and answers, and reads no proposal: it needs none and must not show one
    to the rater. With the own answers in, it also checks every proposal and second check,
    the second page and the final answers against a rebuild, the chain of the hashes, that
    the own answers were committed before and not together with the final answers, that
    committed answers files are unchanged, and the order of the times. ``check DIR RUN``
    checks the proposal of that run only (what the agent that writes it runs).

    Args:
        root: The project root.
        directory: The review directory.
        run: Only this run's proposal; the pages and answers are then not checked.
        notes: A list that `check` appends to: what it could not verify here. If the
            running babregen is not the one that started the session, ``page_sha256`` of
            the answers and the page files are not compared with a rebuild (a page is
            verifiable with the version that built it), and a note names that version;
            everything that does not depend on the rendering is still checked. An
            answers file that waits for its commit is a note too.

    Returns:
        list[Problem]: What fails; empty if everything holds.

    Raises:
        ConfigurationError: If the directory holds no ``coding.toml`` or ``run`` is not
            one of its runs.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import make_sample_repo
        from babregen.review.coding import check, start

        record = (
            'unit = "calc"\\nprotocol = "score"\\nstatus = "completed"\\n'
            'accepted = false\\n[base]\\ncommit = "' + "a" * 40 + '"\\n'
            "[[attempt]]\\nn = 1\\nwrote_module = false\\n"
        )
        with TemporaryDirectory() as tmp:
            root = make_sample_repo(Path(tmp) / "demo")
            run = root / "regen" / "runs" / "rejected"
            run.mkdir(parents=True)
            (run / "run.toml").write_text(record)
            where = root / "regen" / "runs" / "coding"
            start(root, where, [run])
            print(check(root, where))
        ```
    """
    ctx = _open(root, directory)
    if run is not None and run not in {e.name for e in ctx.entries}:
        names = ", ".join(e.name for e in ctx.entries)
        raise ConfigurationError(f"{ctx.rel}: no run named {run}; the runs are {names}")
    reader = _Reader(ctx.root)
    problems = _run_problems(ctx, run)
    if run is not None:
        return problems + _evidence(ctx, reader, run)[1]
    other = _engine.other_version(ctx.version)
    own_in = (ctx.path / _answers_file(OWN)).is_file()
    for stage in vocab.CODING_STAGES[1:]:
        for name in (_answers_file(stage), _page_file(stage)):
            if not own_in and (ctx.path / name).exists():
                problems.append(
                    Problem(
                        ctx.rel_of(name),
                        1,
                        "exists, but the own answers are not taken in",
                    )
                )
    touched = any(
        (ctx.path / name).is_file()
        for st in vocab.CODING_STAGES
        for name in (_answers_file(st), _page_file(st))
    )
    sound = not problems
    own_digest = None
    if sound and not other:
        own_spec = _own_spec(ctx, reader)
        own_digest = page_sha256(own_spec)
        problems += _page_problems(ctx, OWN, own_spec)
    if own_in:
        own_problems = _answer_problems(
            ctx,
            ctx.path / _answers_file(OWN),
            ctx.rel_of(_answers_file(OWN)),
            _Want(OWN, ctx.entries, own_digest, ""),
        )
        found, more = _evidence(ctx, reader, None)
        problems += own_problems + more
        if sound and not more:
            problems += [
                p
                for p in _final_problems(ctx, reader, found, not other)
                if p not in problems
            ]
    problems += _commit_problems(ctx, notes)
    if other and touched and notes is not None:
        notes.append(other)
    return problems


def _final_problems(
    ctx: _Coding, reader: _Reader, found: dict[str, Evidence], compare_pages: bool
) -> list[Problem]:
    """The second page and the final answers, once the proposals pass and the own answers hold."""
    final, problems = _final_inputs(ctx, found)
    if final is None:
        return problems
    if not found:
        return [
            Problem(ctx.rel_of(name), 1, "exists, but no run has a proposal")
            for name in (_page_file(FINAL), _answers_file(FINAL))
            if (ctx.path / name).exists()
        ]
    digest = None
    if compare_pages:
        spec = _final_spec(ctx, reader, final)
        digest = page_sha256(spec)
        problems += _page_problems(ctx, FINAL, spec)
    answers = ctx.path / _answers_file(FINAL)
    if answers.is_file():
        problems += _answer_problems(
            ctx,
            answers,
            ctx.rel_of(_answers_file(FINAL)),
            _final_want(ctx, final, digest),
        )
    return problems


def _final_want(ctx: _Coding, final: _Final, digest: str | None) -> _Want:
    """What the final answers must hold: the runs with a proposal and the chain."""
    return _Want(
        FINAL,
        final.entries(ctx),
        digest,
        final.previous_sha256,
        final.found,
        final.own,
        final.coder,
        _floor(ctx, final),
    )


@dataclass(frozen=True)
class Paged:
    """What `page` wrote.

    Attributes:
        stage (str): ``own`` or ``final``.
        path (Path): The page.
        size (int): Its size in bytes.

    Examples:
        ```{python}
        from pathlib import Path

        from babregen.review.coding import Paged

        print(Paged("own", Path("coding-own.html"), 1).stage)
        ```
    """

    stage: str
    path: Path
    size: int


def _stage_page(
    ctx: _Coding, reader: _Reader, stage: str
) -> tuple[PageSpec | None, _Final | None, list[Problem]]:
    """The page of `stage` as the files give it: what `page`, `rebuild_page` and `intake`
    build, by one sequence of rules and with one text for each refusal.

    The first page is built from the run directories. The second needs the own answers
    taken in and committed and every proposal passing `check`, and it is the only one
    that reads ``proposals/``.

    Returns:
        tuple[PageSpec | None, _Final | None, list[Problem]]: The page, the inputs of
            the second stage (``None`` for the first) and no problems; or no page and
            the problems of a run that changed or of a proposal that fails.

    Raises:
        ConfigurationError: For the second stage, if the own answers are not taken in or
            not committed, or if no run has a proposal (`_no_proposal`).
    """
    problems = _run_problems(ctx, None)
    if problems:
        return None, None, problems
    if stage == OWN:
        return _own_spec(ctx, reader), None, []
    own = ctx.rel_of(_answers_file(OWN))
    if not (ctx.path / _answers_file(OWN)).is_file():
        raise ConfigurationError(f"{own}: the own answers are not taken in")
    _engine.require_committed(ctx.root, own)
    final, problems = _second_stage(ctx, reader)
    if final is None:
        return None, None, problems
    if not final.found:
        raise ConfigurationError(_no_proposal(ctx))
    return _final_spec(ctx, reader, final), final, []


def page(
    root: Path, directory: Path | str, rater: str | None = None
) -> tuple[Paged | None, list[Problem]]:
    """Write the page of the next stage: ``coding-own.html`` or ``coding-final.html``.

    The first page is built from the run directories only: facts and evidence, the form,
    no proposal; nothing below ``proposals/`` is read, so proposals may be written after
    the own answers. The second page is built only after ``answers-own.toml`` is taken in
    and committed, and only if every proposal passes `check`. It holds the runs that have
    a proposal. A page that exists must be the page that the files give.

    Args:
        root: The project root.
        directory: The review directory.
        rater: The name that the field "Your name" of the page starts with; ``None``: the
            field starts empty. An existing page file is left as it is, so the name matters
            only for a page that is written now.

    Returns:
        tuple[Paged | None, list[Problem]]: The page and no problems, or ``None`` and
            the problems (a run changed, a proposal fails).

    Raises:
        ConfigurationError: If the own answers are not committed, no run has a proposal
            (there is no second stage), both stages are taken in, a page file exists
            and is not the page that the files give, or the page would load an external
            resource or contain the absolute path of the project.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import make_sample_repo
        from babregen.review.coding import page, start

        record = (
            'unit = "calc"\\nprotocol = "score"\\nstatus = "completed"\\n'
            'accepted = false\\n[base]\\ncommit = "' + "a" * 40 + '"\\n'
            "[[attempt]]\\nn = 1\\nwrote_module = false\\n"
        )
        with TemporaryDirectory() as tmp:
            root = make_sample_repo(Path(tmp) / "demo")
            run = root / "regen" / "runs" / "rejected"
            run.mkdir(parents=True)
            (run / "run.toml").write_text(record)
            where = root / "regen" / "runs" / "coding"
            start(root, where, [run])
            done, problems = page(root, where)
            print(done.path.name, problems)
        ```
    """
    ctx = _open(root, directory)
    _engine.require_version(ctx.version, ctx.rel_of(MANIFEST))
    stage = _next_stage(ctx)
    if stage is None:
        raise ConfigurationError(f"{ctx.rel}: both stages are taken in")
    spec, _, problems = _stage_page(ctx, _Reader(ctx.root), stage)
    if spec is None:
        return None, problems
    target = ctx.path / _page_file(stage)
    size = keep_or_write_page(
        target,
        {build_page(spec, ctx.root)},
        lambda: build_page(spec, ctx.root, rater),
        ctx.rel_of(_page_file(stage)),
    )
    return Paged(stage, target, size), []


def _joined(problems: list[Problem]) -> str:
    return "; ".join(p.format() for p in problems)


def status(spec: RegenSpec, directory: Path | str) -> ReviewStatus:
    """Where a coding directory stands, and what blocks the next step.

    The stage is found from ``coding.toml``, the page files, the answers files and git.
    Whether a proposal file is present is a test of the files with fixed names; whether
    the proposals pass the check is reported only once ``answers-own.toml`` is committed
    (and until the final answers are taken in), because the first stage reads nothing
    below ``proposals/``. The reason is what `page` raises or returns in the same state:
    a run that changed, the version, the own answers that wait for their commit, or the
    problems of the proposals joined by ``; ``. With no proposal at all the stage is
    ``proposals-pending`` and the reason is that there is no second stage.

    Args:
        spec: The loaded records of the project.
        directory: The review directory.

    Returns:
        ReviewStatus: The stage (a word of `vocab.CODING_STATUS`), the next step (a word of
            `vocab.CODING_STEPS`), the reason, the version that started the directory, the
            number of runs, whether a proposal is present, whether the proposals pass, and
            whether the next evidence file is committed.

    Raises:
        ConfigurationError: If the directory is not a coding directory.

    Examples:
        ```{python}
        from babregen.review.coding import status

        print(status.__name__)
        ```
    """
    ctx = _open(spec.root, directory)
    proposals = any(
        (ctx.path / PROPOSALS / f"{e.name}.toml").is_file() for e in ctx.entries
    )
    runs = len(ctx.entries)
    reason = _engine.version_reason(ctx.version, ctx.rel_of(MANIFEST))
    if reason is not None:
        return ReviewStatus(
            "other-version",
            "check",
            reason,
            ctx.version,
            runs=runs,
            proposals=proposals,
        )
    broken = _joined(_run_problems(ctx, None)) or None
    own, final = _answers_file(OWN), _answers_file(FINAL)
    if not (ctx.path / own).is_file():
        shown = (ctx.path / _page_file(OWN)).is_file()
        stage, step = ("own-page", "intake") if shown else ("started", "page")
        return ReviewStatus(
            stage, step, broken, ctx.version, runs=runs, proposals=proposals
        )
    if not _git.is_committed_clean(ctx.root, ctx.rel_of(own)):
        blocked = broken or _engine.committed_reason(ctx.root, ctx.rel_of(own))
        return ReviewStatus(
            "own-taken",
            "commit-answers",
            blocked,
            ctx.version,
            committed=False,
            runs=runs,
            proposals=proposals,
        )
    if (ctx.path / final).is_file():
        done = _git.is_committed_clean(ctx.root, ctx.rel_of(final))
        return ReviewStatus(
            "complete" if done else "ready",
            "none" if done else "commit-final",
            broken,
            ctx.version,
            committed=done,
            runs=runs,
            proposals=proposals,
        )
    if broken:
        return ReviewStatus(
            "proposals-pending",
            "check",
            broken,
            ctx.version,
            committed=True,
            runs=runs,
            proposals=proposals,
        )
    inputs, problems = _second_stage(ctx, _Reader(ctx.root))
    if inputs is None:
        return ReviewStatus(
            "proposals-pending",
            "check" if proposals else "propose",
            _joined(problems),
            ctx.version,
            proposals_pass=False,
            committed=True,
            runs=runs,
            proposals=proposals,
        )
    if not inputs.found:
        return ReviewStatus(
            "proposals-pending",
            "propose",
            _no_proposal(ctx),
            ctx.version,
            committed=True,
            runs=runs,
            proposals=proposals,
        )
    shown = (ctx.path / _page_file(FINAL)).is_file()
    return ReviewStatus(
        "ready",
        "intake" if shown else "page",
        None,
        ctx.version,
        proposals_pass=True,
        committed=True,
        runs=runs,
        proposals=proposals,
    )


def rebuild_page(spec: RegenSpec, directory: Path | str, stage: str) -> bytes:
    """The bytes of the page of `stage`, rebuilt from the files; nothing is written.

    A page file is the page that the files give exactly if its bytes equal the result.
    The first page reads the run directories only. The second page reads the proposals and
    the own answers, so it can be rebuilt only once the own answers are committed and the
    proposals pass `check`: own answer first, as `page` demands. As `page` does, it refuses a
    directory that was started with another version, with the text of `page`.

    Args:
        spec: The loaded records of the project.
        directory: The review directory.
        stage: ``own`` or ``final``.

    Returns:
        bytes: The page as `page` writes it.

    Raises:
        ConfigurationError: If `stage` is not a stage of a coding, the directory was started
            with another version, a run changed, a
            proposal fails (the reason is the problems joined by ``; ``), the own answers
            are not taken in or not committed, or no run has a proposal.

    Examples:
        ```{python}
        from babregen.review.coding import rebuild_page

        print(rebuild_page.__name__)
        ```
    """
    if stage not in vocab.CODING_STAGES:
        raise ConfigurationError(
            f"{stage}: not a stage of a coding; the stages are own, final"
        )
    ctx = _open(spec.root, directory)
    _engine.require_version(ctx.version, ctx.rel_of(MANIFEST))
    page_spec, _, problems = _stage_page(ctx, _Reader(ctx.root), stage)
    if page_spec is None:
        raise ConfigurationError(_joined(problems))
    return build_page(page_spec, ctx.root).encode("utf-8")


@dataclass(frozen=True)
class Taken:
    """What `intake` took in.

    Attributes:
        stage (str): ``own`` or ``final``.
        path (Path): The answers file that was written.
        runs (int): The number of runs in it.
        summary (str): After the final stage the table of both answers, else the empty
            string.

    Examples:
        ```{python}
        from pathlib import Path

        from babregen.review.coding import Taken

        print(Taken("own", Path("answers-own.toml"), 1, "").runs)
        ```
    """

    stage: str
    path: Path
    runs: int
    summary: str


def intake(
    root: Path, directory: Path | str, file: Path | str
) -> tuple[list[Problem], Taken | None]:
    """Take the downloaded answers of the next stage in, byte for byte.

    The file is checked first: its stage is the next one, its format and vocabularies,
    its ``page_sha256`` equals a rebuild of the page from the inputs, the order of the
    times, the required reasons and, for the final answers, its ``previous_sha256`` is
    the hash of ``answers-own.toml``, which must be committed and unchanged. The own
    answers are taken in without reading any proposal. The file is then copied to
    ``answers-own.toml`` or ``answers-final.toml``.

    Args:
        root: The project root.
        directory: The review directory.
        file: The downloaded ``coding-<stage>-<hash8>.toml``.

    Returns:
        tuple[list[Problem], Taken | None]: The problems and ``None``, or no problems and
            what was taken in. After the final stage ``Taken.summary`` is the table of
            both answers with the derived values.

    Raises:
        ConfigurationError: If the file of that stage exists already (a stage is taken in
            once), the stage is out of order, the own answers are not committed, no run
            has a proposal, or ``file`` cannot be read.

    Examples:
        ```{python}
        from babregen.review.coding import intake

        print(callable(intake))
        ```
    """
    ctx = _open(root, directory)
    _engine.require_version(ctx.version, ctx.rel_of(MANIFEST))
    source = Path(file)
    if not source.is_file():
        raise ConfigurationError(f"{file}: cannot read the file")
    raw = _engine.read_download(source, str(file))  # what is validated is archived
    problems: list[Problem] = []
    data = _load(source, str(file), "coding-answers", problems)
    if data is None:
        return problems, None
    stage = str(data["stage"])
    target = ctx.path / _answers_file(stage)
    if target.exists():
        raise ConfigurationError(
            f"{ctx.rel_of(_answers_file(stage))}: exists; a stage is taken in once"
        )
    expected = _next_stage(ctx)
    if stage != expected:
        raise ConfigurationError(
            f"{file}: stage {stage} is out of order; {expected} is next"
        )
    page_spec, final, problems = _stage_page(ctx, _Reader(ctx.root), stage)
    if page_spec is None:
        return problems, None
    digest = page_sha256(page_spec)
    if final is None:
        want = _Want(OWN, ctx.entries, digest, "")
    else:
        want = _final_want(ctx, final, digest)
    problems = _answer_problems(ctx, source, str(file), want)
    if problems:
        return problems, None
    _engine.archive(source, raw, target, str(file))
    summary = ""
    if final is not None:
        own = tomllib.loads((ctx.path / _answers_file(OWN)).read_text(encoding="utf-8"))
        summary = summary_table(own, tomllib.loads(raw.decode("utf-8")), final.found)
    return [], Taken(stage, target, len(_engine.tables(data, "run")), summary)
