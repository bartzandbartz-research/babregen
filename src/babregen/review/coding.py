# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Coding the failures of rejected runs: ``start``, ``check``, ``page`` and ``intake``.

A person codes why a run was rejected: one of five categories, with a confidence, an
answer about the gap report where the run has one, and one line of reason. The rater
answers first, on their own. Only after saving does the page show the proposal of an agent
(grouped causes with quotes that `check` compared with their files, and the verdict of a
second agent) and ask for a final answer. A run without a proposal has no second step.

The four functions share one review directory ``DIR`` below ``regen/runs/``:

- `start` writes ``coding.toml``, the two briefs and ``proposals/``;
- `check` reads the proposals and checks them against the run files and the files at the
  commit the run was judged against, and, once present, ``answers.toml``;
- `page` writes ``coding.html``, deterministic, only if every proposal passes;
- `intake` takes the downloaded file in as ``answers.toml``, byte for byte.

Problems of the content are returned as `Problem` (printed ``path:line: message``); a
malformed manifest, a missing file or an order that is out of turn raises
`ConfigurationError`.
"""

from __future__ import annotations

import html
import re
import tomllib
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path, PurePosixPath

from babregen import __version__
from babregen._tools import ConfigurationError
from babregen.judge import sha256, utc_now
from babregen.review import _git, formats, vocab
from babregen.review._briefs_coding import (
    PROCEDURE,
    RULES,
    brief_check_text,
    brief_text,
)
from babregen.review.page import (
    Column,
    Item,
    MetaField,
    PageSpec,
    Question,
    build_page,
    details,
    page_sha256,
    terms_table,
)
from babregen.review.runs import (
    Run,
    candidate_file,
    dependents_failures,
    evaluation_failures,
    read_run,
)

__all__ = [
    "ANSWERS",
    "Evidence",
    "Problem",
    "check",
    "intake",
    "page",
    "start",
    "summary_table",
]

MANIFEST = "coding.toml"
ANSWERS = "answers.toml"
"""The name of the answers file that `intake` writes into the review directory."""
PAGE = "coding.html"
PROPOSALS = "proposals"
SKEW = timedelta(seconds=120)
"""How far the clock of the browser may run ahead of this machine."""

_QUOTE_LINES = (1, 6)
_EXCERPT_MIN = 20
_GROUPS = (1, 6)
_PINNED = ("tests/", "src/")
_FORM = "%Y-%m-%dT%H:%M:%SZ"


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
    entries: tuple[_Entry, ...]

    def rel_of(self, *parts: str) -> str:
        return "/".join((self.rel, *parts))


def _below_runs(root: Path, given: Path | str, what: str) -> tuple[Path, str]:
    """The resolved path and its project-relative form, which must lie below regen/runs/."""
    base = root.resolve() / "regen" / "runs"
    path = Path(given).resolve()
    try:
        relative = path.relative_to(base)
    except ValueError:
        relative = None
    if relative is None or not relative.parts:
        raise ConfigurationError(
            f"{given}: {what} must lie below regen/runs/ of the project"
        )
    return path, path.relative_to(root.resolve()).as_posix()


def _review_dir(root: Path, directory: Path | str) -> tuple[Path, str]:
    """The review directory: below regen/runs/ and holding no ``run.toml``."""
    path, rel = _below_runs(root, directory, "a review directory")
    base = root.resolve() / "regen" / "runs"
    for parent in (path, *path.parents):
        if parent == base:
            break
        if (parent / "run.toml").exists():
            raise ConfigurationError(
                f"{directory}: lies in a run directory (run.toml); a review directory "
                "holds no run.toml"
            )
    if path.is_dir() and any(path.rglob("run.toml")):
        raise ConfigurationError(
            f"{directory}: holds a run.toml; a review directory holds none"
        )
    return path, rel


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
            outside ``regen/runs/``, a run is named twice, or ``directory`` is not empty.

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
    path, rel = _review_dir(root, directory)
    if not runs:
        raise ConfigurationError("name at least one run directory")
    if path.exists() and (not path.is_dir() or any(path.iterdir())):
        raise ConfigurationError(
            f"{rel}: is not empty; a coding starts in an empty directory"
        )
    tables: list[dict[str, object]] = []
    seen: set[str] = set()
    for given in runs:
        run_path, run_rel = _below_runs(root, given, "a run")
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
            "babregen_version": __version__,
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
    path, rel = _review_dir(root, directory)
    manifest = path / MANIFEST
    if not manifest.is_file():
        raise ConfigurationError(
            f"{rel}: no {MANIFEST}; start it with `babregen coding start`"
        )
    data = formats.load(manifest, "coding")
    entries = []
    for index, table in enumerate(data["run"]):  # type: ignore[arg-type]
        run_path, _ = _below_runs(root, root / str(table["path"]), "a run")
        if not (run_path / "run.toml").is_file():
            raise ConfigurationError(f"{rel}: the run {table['path']} has no run.toml")
        entries.append(_Entry(table, read_run(run_path), index))
    return _Coding(
        root.resolve(), path, rel, manifest.read_text(encoding="utf-8"), tuple(entries)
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
        for number, raw in enumerate(text.splitlines(), 1):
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
        pure = PurePosixPath(name)
        if not name or pure.is_absolute() or ".." in pure.parts or "\\" in name:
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
                return _git.show(self.root, run.base, name).splitlines()
            except ConfigurationError:
                return None
        file = (run.path / name).resolve()
        if not file.is_file() or not file.is_relative_to(run.path.resolve()):
            return None
        return file.read_text(encoding="utf-8", errors="replace").splitlines()

    def text(self, run: Run, name: str) -> str | None:
        found = self.lines(run, name)
        return None if found is None else "\n".join(found)


def _quote_problem(reader: _Reader, run: Run, quote: dict[str, object]) -> str:
    """Why `quote` does not match its file, or the empty string (the rules of a quote)."""
    name, number, text = str(quote["file"]), int(quote["line"]), str(quote["text"])  # type: ignore[call-overload]
    wanted = [part.strip() for part in text.split("\n")]
    low, high = _QUOTE_LINES
    if not low <= len(wanted) <= high:
        return f"a quote has {low} to {high} lines, this one {len(wanted)}"
    if not any(wanted):
        return "a quote must not be blank"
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
        return formats.load(path, kind)
    except ConfigurationError as exc:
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
    for key in ("proposed_by", "dominant_cause", "reason"):
        if _blank(data[key]):
            bad(lines.key(key), f"{key} is empty")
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
    quotes: list[dict[str, object]] = list(data.get("quote", []))  # type: ignore[call-overload]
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
        if "gap_report_comment" in data and _blank(data["gap_report_comment"]):
            bad(lines.key("gap_report_comment"), "gap_report_comment is empty")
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
    groups: list[dict[str, object]] = list(data["group"])  # type: ignore[call-overload]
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
        if chosen["evaluations"] != max(int(g["evaluations"]) for g in groups):  # type: ignore[call-overload]
            bad(
                lines.key("dominant_group"),
                "the dominant group is not the one with the most evaluations",
            )
    distinct = {test for group in groups for test in group["tests"]}  # type: ignore[union-attr]
    if len(distinct) != data["evaluations_failed"]:
        bad(
            lines.table("group", 0),
            f"the groups name {len(distinct)} distinct evaluations, evaluations_failed is "
            f"{data['evaluations_failed']}",
        )
    for index, group in enumerate(groups):
        at, tag = lines.table("group", index), f"group {index + 1}"
        for key in ("title", "expected", "delivered"):
            if _blank(group[key]):
                bad(lines.key(key, at), f"{tag}: {key} is empty")
        if len(group["tests"]) != group["evaluations"]:  # type: ignore[arg-type]
            bad(at, f"{tag}: tests and evaluations differ in number")
        grouped: list[dict[str, object]] = list(group.get("quote", []))  # type: ignore[call-overload]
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
    if _blank(data["checked_by"]) or _blank(data["comment"]):
        found.append("checked_by and comment must not be empty")
    return [Problem(rel, 1, message) for message in found]


def _evidence(
    ctx: _Coding, reader: _Reader, only: str | None
) -> tuple[dict[str, Evidence], list[Problem]]:
    """Check the manifest against the run directories and every proposal and second check."""
    problems: list[Problem] = []
    found: dict[str, Evidence] = {}
    manifest = _Lines(ctx.manifest_text)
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
        at = manifest.table("run", entry.index)
        manifest_rel = ctx.rel_of(MANIFEST)
        if entry.table["run_sha256"] != entry.run.run_sha256:
            problems.append(
                Problem(
                    manifest_rel, at, f"{entry.name}: run.toml changed since the start"
                )
            )
        if entry.table["has_report"] != entry.run.has_report:
            problems.append(
                Problem(
                    manifest_rel, at, f"{entry.name}: report.md was added or removed"
                )
            )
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


def _e(text: object) -> str:
    return html.escape(str(text), quote=True)


def _code(text: str) -> str:
    """Escaped text in which a `span` between backticks becomes ``<code>``."""
    return re.sub(r"`([^`]+)`", r"<code>\1</code>", _e(text))


def _numbered(text: str) -> str:
    lines = text.splitlines()
    width = len(str(len(lines)))
    body = "\n".join(f"{n:>{width}}  {_e(line)}" for n, line in enumerate(lines, 1))
    return f"<pre>{body}</pre>"


def _file_details(label: str, text: str) -> str:
    count = len(text.splitlines())
    return details(f"{label} ({count} lines)", _numbered(text))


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
            )
        else:
            why = f" ({attempt.candidate_class})" if attempt.candidate_class else ""
            parts.append(f"attempt {attempt.n}: no module written{why}")
    return "; ".join(parts)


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
            "evaluations pass"
        )
    else:
        head = "no module was written"
    summary = (
        f"<p>Unit <code>{_e(run.unit)}</code> &middot; protocol {_e(run.protocol)} &middot; "
        f'{head}</p><p class="small">{_e(_history(run))}.</p>'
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
            items = "".join(
                f"<li><code>{_e(f.kind)} {_e(f.nodeid)}</code>"
                + (f"<pre>{_e(chr(10).join(f.crash))}</pre>" if f.crash else "")
                + "</li>"
                for f in failures
            )
            parts.append(f"<ul>{items}</ul>")
            if len(failures) != listed:
                parts.append(
                    f'<p class="small">The file lists {len(failures)}, run.toml counts {listed}.</p>'
                )
        else:
            parts.append(
                f'<p class="small">The file lists none; run.toml counts {listed}.</p>'
            )
        record = run.record.get("final", {})
        counts = (
            f"Dependents: {record.get('dependents_passed', 0)} passed, "
            f"{record.get('dependents_failed', 0)} failed. Unit tests: "
            f"{record.get('unit_tests_passed', 0)} passed, "
            f"{record.get('unit_tests_failed', 0)} failed, "
            f"{record.get('unit_tests_errors', 0)} errors."
        )
        parts.append(f"<p>{_e(counts)}</p>")
        if failed := dependents_failures(run):
            parts.append(
                "<ul>"
                + "".join(f"<li><code>FAIL {_e(line)}</code></li>" for line in failed)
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
                f'<p class="small">{_e(name)} is not in the repository at {run.base[:7]}.</p>'
            )
    parts.append("<h3>Files, with line numbers</h3>" + "".join(pieces))
    parts.append(details("The categories", terms_table(vocab.CATEGORIES)))
    return summary, "".join(parts)


def _quote_html(quote: dict[str, object]) -> str:
    label = f"{str(quote['role']).capitalize()}: {quote['file']}, line {quote['line']}"
    return f'<p class="small"><strong>{_e(label)}</strong></p><pre>{_e(quote["text"])}</pre>'


def _after(entry: _Entry, evidence: Evidence) -> str:
    """The block revealed after the own answer: the proposal and the second agent."""
    data = evidence.proposal
    assert data is not None
    total = data["evaluations_total"]
    out = [
        f"<h3>Proposal of {_e(data['proposed_by'])}</h3>",
        '<p class="small">babregen compared every quote with its file.</p>',
    ]
    for number, group in enumerate(data["group"], 1):  # type: ignore[arg-type]
        lead = ", proposed as dominant" if number == data["dominant_group"] else ""
        out += [
            (
                f"<h4>Cause {number}: {_e(group['title'])} <span class=\"small\">fails "
                f"{group['evaluations']} of {total} evaluations{lead}</span></h4>"
            ),
            f"<p><strong>Expected:</strong> {_e(group['expected'])}</p>",
            f"<p><strong>Delivered:</strong> {_e(group['delivered'])}</p>",
        ]
        quotes = list(group.get("quote", []))
        out += [_quote_html(q) for q in quotes if q["role"] != "records"]
        records = [q for q in quotes if q["role"] == "records"]
        if records:
            out += [_quote_html(q) for q in records]
        else:
            out.append(
                "<p><strong>Records:</strong> no passage found. Searched for: "
                f"{_e(group['records_searched'])}</p>"
            )
        tests = "".join(f"<li><code>{_e(t)}</code></li>" for t in group["tests"])
        out.append(
            details("The failing evaluations of this cause", f"<ul>{tests}</ul>")
        )
    if "gap_report" in data:
        out += [
            "<h4>Gap report</h4>",
            (
                '<p>Proposed answer to "does it name the dominant cause?": '
                f"<strong>{_e(data['gap_report'])}</strong>. "
                f"{_e(data['gap_report_comment'])}</p>"
            ),
        ]
        out += [_quote_html(q) for q in data.get("quote", [])]  # type: ignore[union-attr]
    out += [
        f"<p><strong>Dominant cause:</strong> {_e(data['dominant_cause'])}</p>",
        (
            f"<p><strong>Proposed category:</strong> {_e(data['category'])} "
            f"(confidence of the proposer: {_e(data['confidence'])}). "
            f"<strong>Why:</strong> {_e(data['reason'])}</p>"
        ),
    ]
    second = evidence.second
    if second is None:
        out.append('<p class="small">No second agent checked this proposal.</p>')
    elif second["agrees"]:
        out.append(
            f"<p><strong>Second agent ({_e(second['checked_by'])}):</strong> agrees. "
            f"{_e(second['comment'])}</p>"
        )
    else:
        out.append(
            f"<p><strong>Second agent ({_e(second['checked_by'])}) disagrees</strong> and "
            f"reads the run as {_e(second['category'])}. {_e(second['comment'])}</p>"
        )
    return "".join(out)


def _intro() -> str:
    steps = "".join(f"<li>{_code(step)}</li>" for step in PROCEDURE)
    rules = "".join(f"<li>{_code(rule)}</li>" for rule in RULES)
    return (
        "<h2>How to code</h2>"
        "<p>Press <em>Start this run</em> on a run, read the facts, and answer on your own: "
        "category, confidence, the gap report where the run has one, and one line of reason. "
        "<em>Save my answer</em> locks these for good. Only then does a run that has a "
        "proposal show it, with the check of a second agent, and ask for your final answer; "
        "a reason is required if the final category differs from your own. Nothing is "
        "selected for you. Fill in your name above, answer every run, then download the "
        "file.</p><h3>Categories</h3>"
        + terms_table(vocab.CATEGORIES)
        + "<h3>Confidence</h3>"
        + terms_table(vocab.CONFIDENCE, hints=False)
        + "<h3>Does the gap report name the dominant cause?</h3>"
        + terms_table(vocab.GAP_ANSWERS, hints=False)
        + f"<h3>Procedure per run</h3><ol>{steps}</ol><h3>Rules</h3><ul>{rules}</ul>"
    )


def _spec(ctx: _Coding, reader: _Reader, found: dict[str, Evidence]) -> PageSpec:
    items = []
    count = len(ctx.entries)
    for number, entry in enumerate(ctx.entries, 1):
        evidence = found.get(entry.name, Evidence())
        summary, facts = _facts(entry, reader)
        items.append(
            Item(
                f"run-{number}",
                f"Run {number} of {count}: {entry.name}",
                summary_html=summary,
                facts_html=facts,
                after_html=_after(entry, evidence) if evidence.proposal else None,
                skip=() if entry.run.has_report else ("own_gap_report",),
                consts={
                    "name": entry.name,
                    "run_sha256": entry.run.run_sha256,
                    "proposal_sha256": evidence.proposal_sha256,
                },
            )
        )
    state = "state"
    keys = [
        f.key
        for f in next(
            t for t in formats.FIELDS["coding-answers"] if t.type == "table"
        ).items
    ]
    source = {"name": "item", "run_sha256": "item", "proposal_sha256": "item"}
    return PageSpec(
        title=f"Coding of {count} rejected {'run' if count == 1 else 'runs'}",
        intro_html=_intro(),
        items=tuple(items),
        first=(
            Question(
                "own_category", "1. Category of the run", choices=vocab.CATEGORIES
            ),
            Question("own_confidence", "2. Your confidence", choices=vocab.CONFIDENCE),
            Question(
                "own_gap_report",
                "3. Does the gap report (report.md) name the dominant cause?",
                choices=vocab.GAP_ANSWERS,
            ),
            Question("own_reason", "4. Reason, one line", kind="line"),
            Question("note", "Note (optional)", kind="text", required=False),
        ),
        start_key="started_at",
        first_key="own_saved_at",
        start_label="Start this run",
        first_label="Save my answer",
        second=(
            Question("final_category", "5. Final category", choices=vocab.CATEGORIES),
            Question(
                "final_confidence", "6. Final confidence", choices=vocab.CONFIDENCE
            ),
            Question(
                "final_reason",
                "7. Reason (required if the final category differs from your own)",
                kind="line",
                required=False,
                differs=("final_category", "own_category"),
            ),
        ),
        second_key="final_saved_at",
        second_label="Save final",
        revisions_key="revisions",
        meta=(MetaField("coder", "Your name"),),
        kind="coding-answers",
        file_prefix="coding",
        top=(
            Column("format", "const", value=formats.FORMAT),
            Column("page_sha256", "meta"),
            Column("coder", "meta"),
            Column("exported_at", "meta"),
        ),
        columns=tuple(Column(key, source.get(key, state)) for key in keys),
    )


def _build(
    ctx: _Coding, only: str | None = None
) -> tuple[PageSpec | None, list[Problem], dict[str, Evidence]]:
    reader = _Reader(ctx.root)
    found, problems = _evidence(ctx, reader, only)
    if problems or only is not None:
        return None, problems, found
    return _spec(ctx, reader, found), problems, found


# --- the answers -----------------------------------------------------------------


def _time(value: str) -> datetime | None:
    try:
        return datetime.strptime(value, _FORM).replace(tzinfo=UTC)
    except ValueError:
        return None


def _answer_problems(
    ctx: _Coding,
    path: Path,
    rel: str,
    found: dict[str, Evidence],
    digest: str,
) -> list[Problem]:
    """Validate an answers file (a downloaded file or ``answers.toml``) against the inputs."""
    problems: list[Problem] = []
    data = _load(path, rel, "coding-answers", problems)
    if data is None:
        return problems
    lines = _Lines(path.read_text(encoding="utf-8"))

    def bad(line: int, message: str) -> None:
        problems.append(Problem(rel, line, message))

    if data["page_sha256"] != digest:
        bad(
            lines.key("page_sha256"),
            "page_sha256 is not that of the page rebuilt from the inputs; the page, a "
            "proposal or a run changed, or the file is from another page",
        )
    rows: list[dict[str, object]] = list(data["run"])  # type: ignore[call-overload]
    names = [str(row["name"]) for row in rows]
    expected = [entry.name for entry in ctx.entries]
    if names != expected:
        bad(
            lines.table("run"),
            f"the file holds the runs {names}, the page has {expected}",
        )
        return problems
    now = datetime.now(UTC)
    exported = _time(str(data["exported_at"]))
    if exported is None or exported > now + SKEW:
        bad(lines.key("exported_at"), "exported_at is not a time in the past")
    for entry, row in zip(ctx.entries, rows, strict=True):
        at, name = lines.table("run", entry.index), entry.name
        evidence = found.get(name, Evidence())

        def wrong(key: str, message: str, at: int = at, name: str = name) -> None:
            bad(lines.key(key, at), f"{name}: {message}")

        if row["run_sha256"] != entry.run.run_sha256:
            wrong("run_sha256", "run_sha256 is not the hash of run.toml")
        if row["proposal_sha256"] != evidence.proposal_sha256:
            wrong(
                "proposal_sha256",
                "proposal_sha256 is not the hash of the proposal file",
            )
        times = [_time(str(row[key])) for key in ("started_at", "own_saved_at")]
        if None in times:
            wrong("started_at", "started_at and own_saved_at must be times")
        elif times[0] > times[1]:  # type: ignore[operator]
            wrong("own_saved_at", "own_saved_at is before started_at")
        if _blank(row["own_reason"]):
            wrong("own_reason", "own_reason is empty")
        if bool(row["own_gap_report"]) != entry.run.has_report:
            wrong(
                "own_gap_report",
                "own_gap_report is asked exactly when the run has a report.md",
            )
        final_keys = (
            "final_saved_at",
            "final_category",
            "final_confidence",
            "final_reason",
        )
        if evidence.proposal is None:
            if any(row[key] for key in final_keys) or row["revisions"] != 0:
                wrong(
                    "final_saved_at",
                    "the run has no proposal, so it has no final answer",
                )
            last = times[1]
        else:
            for key in final_keys[:3]:
                if not row[key]:
                    wrong(key, f"{key} is missing; the run has a proposal")
            last = _time(str(row["final_saved_at"]))
            if last is None or times[1] is None or last < times[1]:
                wrong(
                    "final_saved_at",
                    "final_saved_at must be a time not before own_saved_at",
                )
            if row["final_category"] != row["own_category"] and _blank(
                row["final_reason"]
            ):
                wrong(
                    "final_reason",
                    "final_reason is required: the final category differs from the own one",
                )
        if last is not None and exported is not None and last > exported:
            wrong("final_saved_at", "a run was saved after exported_at")
        if row["revisions"] < 0:  # type: ignore[operator]
            wrong("revisions", "revisions is negative")
    return problems


def _seconds(start: str, end: str) -> str:
    a, b = _time(start), _time(end)
    return (
        "-" if a is None or b is None or not end else str(int((b - a).total_seconds()))
    )


def summary_table(data: dict[str, object], found: dict[str, Evidence]) -> str:
    """The table printed after an intake: answers and the values derived from them.

    The derived values are computed here and stored nowhere: ``revised`` (the final
    category differs from the own one), ``followed`` (the final category is that of the
    proposal), ``own matched`` (the own category is that of the proposal) and the seconds
    of the two steps.

    Args:
        data: The parsed answers file.
        found: The checked proposals by run name.

    Returns:
        str: The table as text, one row per run.

    Examples:
        ```{python}
        from babregen.review.coding import summary_table

        print(summary_table({"run": []}, {}))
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
        "s own",
        "s final",
    )
    rows = [header]
    for row in data["run"]:  # type: ignore[attr-defined]
        proposal = found.get(row["name"], Evidence()).proposal
        has = proposal is not None and bool(row["final_category"])
        theirs = str(proposal["category"]) if proposal else "-"
        rows.append(
            (
                str(row["name"]),
                str(row["own_category"]),
                str(row["final_category"]) if has else "-",
                theirs,
                (
                    ("yes" if row["final_category"] != row["own_category"] else "no")
                    if has
                    else "-"
                ),
                ("yes" if row["final_category"] == theirs else "no") if has else "-",
                ("yes" if row["own_category"] == theirs else "no") if proposal else "-",
                _seconds(str(row["started_at"]), str(row["own_saved_at"])),
                (
                    _seconds(str(row["own_saved_at"]), str(row["final_saved_at"]))
                    if has
                    else "-"
                ),
            )
        )
    widths = [max(len(r[i]) for r in rows) for i in range(len(header))]
    return "\n".join(
        "  ".join(c.ljust(w) for c, w in zip(r, widths, strict=True)).rstrip()
        for r in rows
    )


# --- the commands ----------------------------------------------------------------


def check(root: Path, directory: Path | str, run: str | None = None) -> list[Problem]:
    """Check the proposals, the checks of second agents and, if present, ``answers.toml``.

    Args:
        root: The project root.
        directory: The review directory.
        run: Only this run's proposal; ``answers.toml`` is then not checked.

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
    spec, problems, found = _build(ctx, run)
    answers = ctx.path / ANSWERS
    if spec is not None and answers.is_file():
        problems += _answer_problems(
            ctx, answers, ctx.rel_of(ANSWERS), found, page_sha256(spec)
        )
    return problems


def page(root: Path, directory: Path | str) -> tuple[Path | None, list[Problem]]:
    """Write ``coding.html`` if every proposal passes `check`.

    Args:
        root: The project root.
        directory: The review directory.

    Returns:
        tuple[Path | None, list[Problem]]: The page file and no problems, or ``None``
            and the problems. A run without a proposal is allowed; its section has no
            second step.

    Raises:
        ConfigurationError: If the page would load an external resource or contain the
            absolute path of the project (for example from a run file).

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
            file, problems = page(root, where)
            print(file.name, problems)
        ```
    """
    ctx = _open(root, directory)
    spec, problems, _ = _build(ctx)
    if spec is None:
        return None, problems
    target = ctx.path / PAGE
    target.write_text(build_page(spec, ctx.root), encoding="utf-8")
    return target, []


def intake(
    root: Path, directory: Path | str, file: Path | str
) -> tuple[list[Problem], str]:
    """Take the downloaded answers in as ``answers.toml``, byte for byte.

    The file is checked first: its format, the vocabularies, the order of the times, the
    reason of a changed final answer, and that its ``page_sha256`` equals a rebuild of the
    page from the inputs.

    Args:
        root: The project root.
        directory: The review directory.
        file: The downloaded ``coding-<hash8>.toml``.

    Returns:
        tuple[list[Problem], str]: The problems and an empty text, or no problems and the
            summary table.

    Raises:
        ConfigurationError: If ``answers.toml`` exists (a second intake is refused) or
            ``file`` cannot be read.

    Examples:
        ```{python}
        from babregen.review.coding import intake

        print(callable(intake))
        ```
    """
    ctx = _open(root, directory)
    target = ctx.path / ANSWERS
    if target.exists():
        raise ConfigurationError(
            f"{ctx.rel_of(ANSWERS)}: exists; an intake is taken once"
        )
    source = Path(file)
    if not source.is_file():
        raise ConfigurationError(f"{file}: cannot read the file")
    spec, problems, found = _build(ctx)
    if spec is None:
        return problems, ""
    problems = _answer_problems(ctx, source, str(file), found, page_sha256(spec))
    if problems:
        return problems, ""
    raw = source.read_bytes()
    target.write_bytes(raw)
    return [], summary_table(tomllib.loads(raw.decode("utf-8")), found)
