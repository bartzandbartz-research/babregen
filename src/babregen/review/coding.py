# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Coding the rejected runs: one page, one question for each item, one submission.

A person says for each rejected run where the fault lies: in the records, in the generator
or in an evaluation (`vocab.CATEGORIES`), or ``unknown``. The runs are not asked one by one.
The failure pattern of a run is computed without a model from its final attempt
(`failure_pattern`). An agent suggests a category for each run, with one sentence that names
the defect. The runs of one unit with the same pattern and the same suggested category form
one item, and the answer of an item is the category of each of its runs. Each item is
planted with probability `vocab.PLANT_PROBABILITY`: its suggestions are written for a
category that is not the honest one. The steps are those of the gate
(`babregen.review._sealed`):

1. `prepare` reads the run directories and writes ``coding.toml`` (the runs and their
   patterns) and ``BRIEF.md`` (the brief and, for each run, the material of one request).
   The proposer writes the honest suggestions (``sealed/proposals.toml``), the items are
   added to ``coding.toml``, `draw` decides which items are drawn
   (``sealed/draw.toml``), the proposer writes the planted suggestions
   (``sealed/planted.toml``), ``seal.toml`` commits to all of it, and ``coding.html`` is
   written.
2. `intake` checks the file of the page, archives it as ``rating.toml``, writes
   ``categories.toml`` (one row for each run) and opens the draw.
3. `check` verifies the patterns, the hashes, the draw, the page, the rating and the
   categories.

A run that the driver or the judge failed (``status = "aborted"``) is a
`vocab.TOOL_FAILURE`: the page lists it, nobody is asked, and no suggestion is written. One
pattern can hold more than one cause, and so can one item; the answer is then ``unknown``.
"""

from __future__ import annotations

import os
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from babregen._tools import ConfigurationError
from babregen.judge import utc_now
from babregen.review import _coding_view as _view
from babregen.review import _engine, _sealed, formats, vocab
from babregen.review._briefs_coding import BRIEF, SECTION
from babregen.review._engine import ReviewStatus, esc
from babregen.review.page import Column, Item, MetaField, PageSpec, Question, details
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

Checked = _sealed.Checked
"""What `check` found: ``problems``, ``notes`` and ``reached`` (``started``, ``sealed`` or
``complete``). The class is the same for the gate and the coding."""
Failed = _sealed.Failed
"""The exception of a coding whose content was checked and fails; the exit code is 1. Its
``problems`` hold one line each, ``{path}: {message}``."""

__all__ = [
    "Checked",
    "Failed",
    "Intaken",
    "Prepared",
    "ReviewStatus",
    "check",
    "draw",
    "failure_pattern",
    "intake",
    "page_problem",
    "prepare",
    "status",
]

_WORDS = vocab.names(vocab.CATEGORIES)
_REVIEW = _sealed.Review(
    "coding", ("run",), ("item",), False, "category", _WORDS, "items", "item",
    "categories.toml", "coded",
)  # fmt: skip
_SHOWN = 5  # failures of an item on the page, two lines each
_LISTED = 10  # lines of error in the material of a run
_PLACE = 12  # the most lines that the place of a suggestion holds
_SECTIONS = (
    "## Intent",
    "## Public contract",
)  # what the material takes from bundle.md
_KIND = re.compile(r"([A-Za-z_][\w.]*):")
_FIXED = (
    "<p>This suggestion is the honest opinion of the agent: the items with these "
    "failures already show every category, and a suggestion written for another one "
    "would repeat one of them.</p>"
)


@dataclass(frozen=True)
class Prepared:
    """What `prepare` did. It names no drawn item and not their number.

    Attributes:
        runs (int): The number of runs.
        items (int): The number of items, one question each.
        page (Path): The page, ``coding.html``.
        size (int): The size of the page in bytes.
        sealed_now (bool): Whether this call sealed the coding.
        largest (int): The characters of the largest request: the brief and the material
            of one run.

    Examples:
        ```{python}
        from pathlib import Path

        from babregen.review.coding import Prepared

        print(Prepared(8, 2, Path("coding.html"), 1, True, 9000).items)
        ```
    """

    runs: int
    items: int
    page: Path
    size: int
    sealed_now: bool
    largest: int


@dataclass(frozen=True)
class Intaken:
    """What `intake` did.

    Attributes:
        ratings (int): The number of answers in the file, one for each item.
        counts (dict[str, int]): The runs per category.
        planted (tuple[dict[str, object], ...]): The opened draw: for each drawn item
            ``item``, ``runs``, ``proposal`` (the planted category that the page showed),
            ``honest``, ``category`` (the answer) and ``followed``.

    Examples:
        ```{python}
        from babregen.review.coding import Intaken

        print(Intaken(2, {"generator": 8}, ()).ratings)
        ```
    """

    ratings: int
    counts: dict[str, int]
    planted: tuple[dict[str, object], ...]


# ------------------------------------------------------------------ runs and patterns


def _by_number(name: str) -> list[tuple[int, str]]:
    """A sort key that reads the digits of a name as numbers."""
    return [
        (int(part), "") if part.isdigit() else (-1, part)
        for part in re.split(r"(\d+)", name)
    ]


def _lines(run: Run, name: str) -> list[str]:
    """The lines of a file of the run directory; empty if there is none."""
    file = run.path / name
    if not file.is_file():
        return []
    return _engine.split_lines(file.read_text(encoding="utf-8", errors="replace"))


def _module_lines(run: Run) -> list[str]:
    """The lines of the module that the final attempt of a run wrote; empty if none is
    kept."""
    file = candidate_file(run, run.final_attempt) if run.final_attempt else None
    return _lines(run, file.name) if file else []


def _failures(run: Run) -> list[tuple[str, str, str]]:
    """What fails in the final attempt: for each fact its line of the pattern, the name
    of the evaluation (empty if it is none) and one line of error."""
    if run.final is None:
        return [("no module", "", "the final attempt wrote no module")]
    out = []
    for f in evaluation_failures(run):
        crash = f.crash[0] if f.crash else ""
        where = _view.CRASH_AT.match(crash)
        text = crash[where.end() :] if where else crash
        kind = _KIND.match(text)
        error = (
            kind[1] if kind else "AssertionError" if text.startswith("assert") else ""
        )
        place = (
            f"{where[1]}:{where[2]}"
            if where and where[1] == f.nodeid.split("::", 1)[0]
            else ""
        )
        line = " ".join(x for x in (f.kind, f.nodeid, error, place) if x)
        out.append((line, f.nodeid, _view.error_line(f.crash)))
    out += [
        (f"SKIPPED {s.nodeid}", s.nodeid, s.crash[0] if s.crash else "did not run")
        for s in evaluation_skips(run)
    ]
    out += [
        (f"FAIL {line}", "", "a dependent fails") for line in dependents_failures(run)
    ]
    return out or [("no failure is listed", "", "the files of the run list no failure")]


def failure_pattern(run: Run) -> tuple[str, ...]:
    """The failure pattern of a run, from the files of its final attempt and no model.

    One line for each failing evaluation: ``FAILED`` or ``ERROR``, its node id, the type of
    the error (the word before the first colon of its crash line; ``AssertionError`` for a
    bare ``assert``) and, if the crash lies in the evaluation file, its file and line. One
    line ``SKIPPED <node id>`` for each evaluation that did not run, and one line ``FAIL
    ...`` for each failing dependent. A run without a module has the pattern ``no module``.
    The lines are sorted, and equal lines count once.

    Args:
        run: The run.

    Returns:
        tuple[str, ...]: The lines; two runs of one unit with equal lines have one pattern.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen.review.coding import failure_pattern
        from babregen.review.runs import read_run

        record = (
            'unit = "calc"\\nprotocol = "score"\\nstatus = "completed"\\n'
            '[base]\\ncommit = "' + "a" * 40 + '"\\n[final]\\nattempt = 1\\n'
            "[[attempt]]\\nn = 1\\nwrote_module = true\\n"
        )
        text = "babregen: failing evaluations\\nFAILED t.py::a\\n    t.py:3: assert 1 == 2\\n"
        with TemporaryDirectory() as tmp:
            (Path(tmp) / "run.toml").write_text(record)
            (Path(tmp) / "evaluations-1.txt").write_text(text)
            print(failure_pattern(read_run(Path(tmp))))
        ```
    """
    return tuple(sorted({line for line, _, _ in _failures(run)}))


def _refusal(run: Run) -> str:
    """Why `run` cannot be coded, or the empty string."""
    if run.protocol == "canary":
        return "is a canary"
    if run.protocol not in vocab.PROTOCOLS:
        return f"has the protocol {run.protocol!r}, which cannot be coded"
    if run.status == "aborted":
        return ""
    if run.accepted is True:
        return "was accepted; only rejected runs are coded"
    if run.accepted is None:
        return "has no verdict (accepted is not set); only rejected runs are coded"
    return ""


def _described(
    runs: Sequence[tuple[Run, str]],
) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    """The tables ``[[run]]`` and ``[[pattern]]`` of the manifest, from the run files."""
    tables: list[dict[str, object]] = []
    patterns: dict[tuple[str, tuple[str, ...]], dict[str, object]] = {}
    for run, rel in runs:
        table: dict[str, object] = {
            "name": run.name,
            "path": rel,
            "run_sha256": run.run_sha256,
            "protocol": run.protocol,
            "unit": run.unit,
            "base": run.base,
        }
        if run.final_attempt is not None:
            table["final_attempt"] = run.final_attempt
        if run.status == "aborted":
            why = f"{run.record.get('abort_class') or 'aborted'}: " + str(
                run.record.get("abort_reason") or "the run was aborted"
            )
            table |= {"pattern": "", "tool_failure": " ".join(why.split())[:300]}
        else:
            lines = failure_pattern(run)
            pattern = patterns.setdefault(
                (run.unit, lines),
                {
                    "id": f"P{len(patterns) + 1}",
                    "unit": run.unit,
                    "sha256": _engine.sha256_bytes("\n".join(lines).encode("utf-8")),
                    "failures": list(lines),
                },
            )
            table["pattern"] = pattern["id"]
        tables.append(table)
    return tables, list(patterns.values())


def _bundle_part(lines: Sequence[str]) -> list[str]:
    """The intent items and the public contract of a bundle, with its line numbers."""
    out, keep = [], False
    for number, line in enumerate(lines, 1):
        if line.startswith("## "):
            keep = line.startswith(_SECTIONS)
        if keep:
            out.append(f"{number:4d}  {line}")
    return out or ["(bundle.md holds no section Intent or Public contract)"]


def _material(root: Path, run: Run) -> str:
    """The section of one run in ``BRIEF.md``: all that a request on the run holds."""
    failures = _failures(run)
    errors = [
        f"{line.split(' ', 1)[0]} {name or line}: {error}"
        for line, name, error in failures
    ]
    if len(errors) > _LISTED:
        errors = [*errors[:_LISTED], f"... and {len(errors) - _LISTED} more"]
    tests: dict[tuple[str, str], str] = {}
    for _, name, _ in failures:
        file, _, test = name.partition("::")
        test = test.split("[", 1)[0]
        if not test or (file, test) in tests:
            continue
        try:
            found = _engine.test_functions(file_at(root, run.base, file)).get(test)
        except ConfigurationError:
            found = None
        if found:
            tests[(file, test)] = found[1]
    module = _module_lines(run)
    parts = [
        f"{SECTION}{run.name}",
        f"Unit `{run.unit}`.",
        "### The records (bundle.md, with its line numbers)",
        "\n".join(_bundle_part(_lines(run, "bundle.md"))),
        "### What fails",
        "\n".join(errors),
        "### The tests that fail",
        "\n\n".join(f"{file}\n{text}" for (file, _), text in tests.items())
        or "(no test function was found)",
        "### The module that the run wrote (with its line numbers)",
        "\n".join(f"{n:4d}  {line}".rstrip() for n, line in enumerate(module, 1))
        or "(the run kept no module)",
    ]
    return "\n\n".join(parts) + "\n"


def _largest(brief: str) -> int:
    """The characters of the largest request: the brief and one section."""
    head, *sections = brief.split(f"\n{SECTION}")
    return len(head) + max((len(SECTION) + len(s) for s in sections), default=0)


def _start(spec: RegenSpec, directory: Path | str, runs: Sequence[Path | str]) -> None:
    """Begin a coding in an empty review directory: ``coding.toml``, ``BRIEF.md``,
    ``.gitignore`` (``sealed/``) and ``sealed/``.

    Raises:
        ConfigurationError: If a run is a canary, accepted or without a verdict, lies
            outside ``regen/runs/`` or is named twice, if no run is given, if every run
            is a tool failure, or if the directory is not empty.
    """
    root = spec.root.resolve()
    path = _review_dir(root, directory)
    if path.exists() and (not path.is_dir() or any(path.iterdir())):
        raise ConfigurationError(f"{directory}: the directory is not empty")
    if not runs:
        raise ConfigurationError(
            "give at least one run directory; if no run was rejected, there is nothing "
            "to code"
        )
    read: list[tuple[Run, str]] = []
    for given in runs:
        run_path, rel = _engine.below_runs(root, given, "a run")
        if not (run_path / "run.toml").is_file():
            raise ConfigurationError(f"{given}: no run.toml; not a run directory")
        run = read_run(run_path)
        if refusal := _refusal(run):
            raise ConfigurationError(f"{rel}: the run {refusal}")
        if any(run.name == other.name for other, _ in read):
            raise ConfigurationError(f"{rel}: a run named {run.name} is given twice")
        read.append((run, rel))
    # seed 2 before seed 10: the digits of a name count as a number
    read.sort(key=lambda pair: _by_number(pair[0].name))
    tables, patterns = _described(read)
    if not patterns:
        raise ConfigurationError(
            "every run given is a tool failure (it was aborted): there is nothing to ask"
        )
    _sealed.start(path)
    material = "".join(
        "\n" + _material(root, run) for run, _ in read if run.status != "aborted"
    )
    (path / "BRIEF.md").write_text(BRIEF + material, encoding="utf-8")
    _sealed.dump(
        path / "coding.toml",
        "coding",
        {
            "babregen_version": _engine.running_version(),
            "created": utc_now(),
            "vocabulary": vocab.CODING_VOCABULARY,
            "run": tables,
            "pattern": patterns,
        },
    )


# ------------------------------------------------------------------------ the session


@dataclass
class _Session(_sealed.Session):
    """A coding directory, read: ``coding.toml`` and the runs that it names."""

    coding: dict[str, object]
    runs: dict[str, Run]

    @property
    def rows(self) -> list[dict[str, object]]:
        return _engine.tables(self.coding, "run")

    @property
    def items(self) -> list[dict[str, object]]:
        return _engine.tables(self.coding, "item", optional=True)

    @property
    def names(self) -> list[str]:
        return [str(item["id"]) for item in self.items]

    @property
    def asked(self) -> list[str]:
        return [str(row["name"]) for row in self.rows if row["pattern"]]

    def members(self, name: str) -> list[str]:
        item = next(i for i in self.items if i["id"] == name)
        return _engine.strings(item, "runs") if item["suggested"] else []

    @property
    def together(self) -> list[list[str]]:
        found: dict[str, list[str]] = {}
        for item in self.items:
            if item["suggested"]:
                found.setdefault(str(item["pattern"]), []).append(str(item["id"]))
        return list(found.values())

    def grouped(self) -> None:
        _group(self)

    def settled(self) -> None:
        _sealed.dump(self.path("coding.toml"), "coding", self.coding)

    def refuse(self, row: dict) -> str:
        return _place_problem(self, row)

    def page_spec(self, shown: Mapping[str, dict]) -> PageSpec:
        return _page_spec(self, shown)


def _review_dir(root: Path, directory: Path | str) -> Path:
    """The review directory, which must not be one of an earlier babregen."""
    path, rel = _engine.review_dir(root, directory)
    if _engine.old_coding(path):
        raise ConfigurationError(f"{rel}: {_engine.OLD_CODING}")
    return path


def _session(spec: RegenSpec, directory: Path | str) -> _Session:
    root = spec.root.resolve()
    path = _review_dir(root, directory)
    coding = _sealed.load(path / "coding.toml", "coding")
    runs = {}
    for row in _engine.tables(coding, "run"):
        run_path, _ = _engine.below_runs(root, root / str(row["path"]), "a run")
        if not (run_path / "run.toml").is_file():
            raise ConfigurationError(f"{row['path']}: the run has no run.toml")
        runs[str(row["name"])] = read_run(run_path)
    return _Session(_REVIEW, root, path, str(coding["babregen_version"]), coding, runs)


_RECORD = ("file", "line", "end_line")
_REBUILD = ("module_line", "module_end_line")


def _place_problem(s: _Session, row: Mapping[str, object]) -> str:
    """Why a place of a suggestion is not a place in its file: the one in ``bundle.md``
    of its run, and the one in the module that the final attempt of the run wrote."""
    run = s.runs[str(row["run"])]
    for keys, name in ((_RECORD, "bundle.md"), (_REBUILD, "the module of the run")):
        given = [key for key in keys if key in row]
        if not given:
            continue
        if len(given) != len(keys):
            return f"{', '.join(keys[:-1])} and {keys[-1]} go together"
        first, last = (_engine.to_int(row[key]) for key in keys[-2:])
        lines = _lines(run, name) if keys is _RECORD else _module_lines(run)
        if not (1 <= first <= last <= len(lines) and last - first < _PLACE):
            return f"lines {first} to {last} are no place of at most {_PLACE} lines in {name}"
    return ""


def _place(
    lines: Sequence[str], row: Mapping[str, object], keys: Sequence[str]
) -> tuple[int, tuple[str, ...]] | None:
    """The first line and the text of a place that a suggestion names; ``None`` if it
    names none."""
    if keys[-1] not in row:
        return None
    first, last = (_engine.to_int(row[key]) for key in keys[-2:])
    return first, tuple(lines[first - 1 : last])


def _groups(
    s: _Session, honest: Mapping[str, Mapping[str, object]]
) -> list[dict[str, object]]:
    """The items: the runs of one pattern whose honest suggestions name one category, and
    the runs of one pattern without a suggestion."""
    asked = (
        (name, str(row["pattern"]), str(honest.get(name, {}).get("category", "")))
        for row in s.rows
        if row["pattern"] and (name := str(row["name"]))
    )
    return [
        {"id": ident, "pattern": pattern, "suggested": bool(category), "runs": names}
        for ident, pattern, category, names in _sealed.groups(asked)
    ]


def _group(s: _Session) -> None:
    """Form the items from the honest suggestions, in memory; the seal writes them to
    ``coding.toml``.

    A suggestion whose place is not in ``bundle.md`` of its run counts as not delivered:
    it is removed from ``sealed/proposals.toml``, and the log says so.
    """
    path = s.path(_sealed.SEALED, "proposals.toml")
    data = _sealed.load(path, "coding-proposals")
    kept = []
    for row in _engine.tables(data, "proposal", optional=True):
        if why := _place_problem(s, row):
            with s.path(_sealed.SEALED, "propose.log").open(
                "a", encoding="utf-8"
            ) as log:
                log.write(f"prepare: {row['run']}: {why}; not delivered\n")
        else:
            kept.append(row)
    _sealed.dump(path, "coding-proposals", {**data, "proposal": kept})
    s.coding["item"] = _groups(s, {str(row["run"]): row for row in kept})


# --------------------------------------------------------------- the draw and the page


def draw(
    seed: str,
    honest: Mapping[str, str],
    probability: float = vocab.PLANT_PROBABILITY,
    together: Sequence[Sequence[str]] = (),
) -> dict[str, str]:
    """The drawn items of a coding and the category that is planted for each.

    The rule is the one of the gate and uses SHA-256 only. An item ``I<n>`` is drawn if the
    first eight hexadecimal digits of the hash of ``seed:I<n>:drawn``, read as a number and
    divided by 16**8, are below `probability`. Its planted category is one of the two
    categories that are not the honest one, in the order of `vocab.CATEGORIES`: the first
    if the hash of ``seed:I<n>:verdict`` is an even number, else the second. An item
    without a suggestion is not in `honest` and is never drawn.

    The items of one failure pattern show different categories, because the honest
    category separates them. They do so after the draw too: a category that another item
    of the pattern shows is not planted, and an item for which no category is left is not
    drawn. Two equal categories in one pattern would tell that one of them is planted.

    Args:
        seed: The seed of the draw, 64 hexadecimal digits.
        honest: For each item with a suggestion the category of its honest suggestions.
        probability: The probability with which an item is drawn.
        together: For each failure pattern with more than one item, the ids of its items.

    Returns:
        dict[str, str]: For each drawn item the planted category, never the honest one.

    Examples:
        ```{python}
        from babregen.review.coding import draw

        honest = {f"I{n}": "generator" for n in range(1, 41)}
        print(draw("0" * 64, honest))
        ```
    """
    return _sealed.draw(seed, honest, _WORDS, probability, together)


def _file_link(s: _Session | None, path: Path, html: str, line: int = 0) -> str:
    """`html` as a link to a file, relative to the review directory. A `line` is kept as
    ``data-line`` for an interface that opens the file in an editor. Without a session,
    or if the file does not exist, `html` stands as it is."""
    if s is None or not path.is_file():
        return html
    href = esc(Path(os.path.relpath(path, s.dir)).as_posix())
    at = f' data-line="{line}"' if line else ""
    return f'<a href="{href}" title="{href}"{at}>{html}</a>'


def _test_link(s: _Session | None, nodeid: str) -> str:
    """The name of an evaluation, linked to the line of the test file that defines it."""
    file, _, name = nodeid.partition("::")
    html = f"<code>{esc(name or nodeid)}</code>"
    path = s.root / file if s and name else None
    if path is None or not path.is_file():
        return html
    opens = re.compile(rf"\s*def {re.escape(name.split('[', 1)[0])}\(")
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    line = next((n for n, text in enumerate(lines, 1) if opens.match(text)), 0)
    return _file_link(s, path, html, line)


def _error_html(s: _Session | None, run: Run, error: str) -> str:
    """One line of error, with its ``file:line`` linked. A line in the module of the unit
    is a line of the rebuild, so the link opens the module of the final attempt in the
    run directory and not the module of the project."""
    where = _view.CRASH_AT.match(error)
    if s is None or not where:
        return f"<code>{esc(error)}</code>"
    module = candidate_file(run, run.final_attempt) if run.final_attempt else None
    rebuilt = module and Path(where[1]).stem == module.name.rsplit("-", 1)[0]
    path = module if rebuilt else s.root / where[1]
    place = _file_link(s, path, esc(f"{where[1]}:{where[2]}"), int(where[2]))
    return f"<code>{place}{esc(error[where.end(2) :])}</code>"


def _fails_html(run: Run, s: _Session | None = None) -> str:
    """What fails in a run: each evaluation with the intent item that names it and one
    line of error, at most `_SHOWN` of them. With a session the evaluation, the line of
    ``bundle.md`` and the place of the error are links."""
    bundle = _lines(run, "bundle.md")
    failures = _failures(run)

    def records(line: int) -> str:
        return _file_link(s, run.path / "bundle.md", "<code>bundle.md</code>", line)

    rows = "".join(
        f"<li>{_test_link(s, name) if name else f'<code>{esc(line)}</code>'}"
        f"{_view.intent_note(bundle, name.split('::', 1)[-1], records) if name else ''}"
        f"<br>{_error_html(s, run, error[:200])}</li>"
        for line, name, error in failures[:_SHOWN]
    )
    kinds = {"SKIPPED": "skipped evaluation", "FAIL": "failing dependent"}
    count: dict[str, int] = {}
    for line, _, _ in failures:
        kind = kinds.get(line.split(" ", 1)[0], "failing evaluation")
        count[kind] = count.get(kind, 0) + 1
    rest = (
        f'<p class="small">The first {_SHOWN} are shown, of '
        + ", ".join(f"{n} {kind}{'s' * (n != 1)}" for kind, n in count.items())
        + ". The test output of the run lists every evaluation.</p>"
        if len(failures) > _SHOWN
        else ""
    )
    return f"<h3>What fails, in {esc(run.name)}</h3><ul>{rows}</ul>{rest}"


def _links(s: _Session, run: Run) -> str:
    """Links to the files of a run, relative to the review directory.

    The text of a link names the file as the page names it elsewhere (``bundle.md``, the
    module, the test output), and its title is the path, which tells the runs apart.
    """
    n = run.final_attempt
    module = candidate_file(run, n) if n else None
    files = [
        ("bundle.md", "bundle.md"),
        *([(module.name, f"module of attempt {n}")] if module else []),
        (f"evaluations-{n}.txt", f"test output of attempt {n}"),
    ]
    out = []
    for name, text in files:
        if (run.path / name).is_file():
            path = esc(Path(os.path.relpath(run.path / name, s.dir)).as_posix())
            out.append(f'<a href="{path}" title="{path}">{esc(text)}</a>')
    return ", ".join(out)


def _span(place: tuple[int, tuple[str, ...]]) -> str:
    first, last = place[0], place[0] + len(place[1]) - 1
    return f"line {first}" if last <= first else f"lines {first} to {last}"


def _causes_html(s: _Session, runs: Sequence[Run], shown: Mapping[str, dict]) -> str:
    """The causes of an item, each below the places that its suggestion names.

    A place of the records stands once, with its lines of ``bundle.md``, above the runs
    that cite it. Below it stand the lines of the rebuild that a suggestion blames, once
    for the runs whose modules hold the same lines there, and then one line for each
    run: its files, the sentence that names its cause, and its argument, folded. The
    tool copies the lines from the files; the agent gives the numbers only.
    """
    cited: dict[object, dict[object, list[Run]]] = {}
    for run in runs:
        row = shown[run.name]
        record = _place(_lines(run, "bundle.md"), row, _RECORD)
        rebuild = _place(_module_lines(run), row, _REBUILD)
        cited.setdefault(record, {}).setdefault(rebuild, []).append(run)
    out = []
    for record, blamed in cited.items():
        count = sum(map(len, blamed.values()))
        runs_ = f"{count} run{'s' * (count != 1)}"
        first = next(iter(blamed.values()))[0]
        out.append(
            "<h4>The records, "
            + _file_link(
                s,
                first.path / "bundle.md",
                "<code>bundle.md</code>",
                record[0] if record else 0,
            )
            + f" {_span(record)}, cited for {runs_}</h4>{_view.quote(*record)}"
            if record
            else f"<h4>No place in the records is named for {runs_}</h4>"
        )
        for rebuild, members in blamed.items():
            names = ", ".join(
                _file_link(
                    s,
                    candidate_file(r, r.final_attempt) or r.path,
                    f"<code>{esc(r.name)}</code>",
                    rebuild[0] if rebuild else 0,
                )
                for r in members
            )
            out.append(
                f'<p class="small">The rebuild, {_span(rebuild)} of the module of '
                f"{names}:</p>{_view.quote(*rebuild, code=True)}"
                if rebuild
                else ""
            )
            out.append(
                "<ul>"
                + "".join(
                    f"<li><code>{esc(r.name)}</code> ({_links(s, r)}): "
                    f"{_view.inline(shown[r.name]['cause'])}"
                    + details(
                        f"Its argument for {r.name}",
                        f"<p>{_view.inline(shown[r.name]['reason'])}</p>",
                    )
                    + "</li>"
                    for r in members
                )
                + "</ul>"
            )
    return f'<div class="cited">{"".join(out)}</div>'


def _item_html(
    s: _Session, item: Mapping[str, object], shown: Mapping[str, dict]
) -> str:
    runs = [s.runs[name] for name in _engine.strings(item, "runs")]
    facts = _fails_html(runs[0], s)
    if not item["suggested"]:
        listed = "".join(
            f"<li><code>{esc(r.name)}</code> ({_links(s, r)})</li>" for r in runs
        )
        return (
            f"{facts}<h3>No suggestion</h3><p>The agent delivered no suggestion for "
            f"these runs.</p><ul>{listed}</ul>"
        )
    term = next(
        t for t in vocab.CATEGORIES if t.name == shown[runs[0].name]["category"]
    )
    fixed = item["id"] in _engine.unplantable(s.coding, "pattern", vocab.CATEGORIES)
    return (
        f"{facts}<h3>Suggestion of the agent: {esc(term.name)}</h3>"
        f"{_FIXED if fixed else ''}"
        f"<p>{esc(term.name)}: {esc(term.definition)} Below stands the cause that it "
        "names for each run, under the lines of the records that it cites and the lines "
        "of the rebuild that it blames. The tool copied the lines from the files of the "
        f"run.</p>{_causes_html(s, runs, shown)}"
    )


def _page_spec(s: _Session, shown: Mapping[str, dict]) -> PageSpec:
    """The one page of a coding: the runs, and every item with its suggestions."""
    chance = round(1 / vocab.PLANT_PROBABILITY)
    asked = {
        name: f"item {n}"
        for n, item in enumerate(s.items, 1)
        for name in _engine.strings(item, "runs")
    }
    failed = [row for row in s.rows if not row["pattern"]]
    intro = (
        "<p><strong>Your task:</strong> a rejected run is a rebuild that failed an "
        "evaluation. Say for each item where the fault lies: <strong>records</strong>, "
        "<strong>generator</strong> or <strong>evaluation</strong>, as each question "
        "defines them, or <strong>unknown</strong> if you cannot decide or the runs of the "
        "item differ. Give your reason in one line. A suggestion is an argument that you "
        "check against the evidence, not a result that you adopt.</p>"
        f'<p class="warn">Each suggestion on this page is, with probability 1 in {chance}, '
        "written for an answer that is not the honest opinion of the agent. Nobody knows "
        "which until the answers are submitted. The one exception is an item that says "
        "that its suggestion is the honest one.</p>"
        + _view.overview(
            [
                (s.runs[str(row["name"])], asked.get(str(row["name"]), "not asked"))
                for row in s.rows
            ]
        )
        + '<p class="small">An item holds the runs of one unit that fail the same '
        "evaluations in the same way and for which the agent suggests the same answer. "
        "Your answer to an item is the category of each of its runs.</p>"
    )
    if failed:
        intro += (
            "<h3>Decided by the tool, not asked</h3><ul>"
            + "".join(
                f"<li><code>{esc(row['name'])}</code>: {esc(vocab.TOOL_FAILURE)} "
                f"({esc(row['tool_failure'])})</li>"
                for row in failed
            )
            + "</ul>"
        )
    units = {str(row["name"]): str(row["unit"]) for row in s.rows}
    items = []
    for number, item in enumerate(s.items, 1):
        names = _engine.strings(item, "runs")
        members = s.members(str(item["id"]))
        count = "1 run" if len(names) == 1 else f"{len(names)} runs"
        items.append(
            Item(
                f"i{number}",
                f"Item {number} of {len(s.items)}: {count} of {units[names[0]]}",
                f"{esc(count)}: {esc(', '.join(names))}",
                _item_html(s, item, shown),
                consts={
                    "item": str(item["id"]),
                    "proposal": str(shown[members[0]]["category"]) if members else "",
                },
            )
        )
    return PageSpec(
        title="Coding: the rejected runs",
        intro_html=intro,
        items=tuple(items),
        questions=(
            Question("category", "Where does the fault lie?", choices=vocab.CODINGS),
            Question(
                "reason",
                "Reason",
                kind="text",
                help="One line: what you checked. The report prints it as written.",
            ),
        ),
        start_key="shown_at",
        save_key="rated_at",
        start_label="Show this item",
        save_label="Save answer",
        meta=(MetaField("rater", "Your name"),),
        kind="coding-rating",
        file_prefix="coding",
        after=(
            f"babregen coding intake {s.name} FILE",
            f"git add {s.name}",
            f'git commit -m "coding: answers of {Path(s.name).name}"',
        ),
        top=(
            Column("format", "const", value=formats.FORMAT),
            Column("rater", "meta"),
            Column("page_sha256", "meta"),
            Column("exported_at", "meta"),
        ),
        columns=(
            Column("item", "item"),
            Column("category", "state"),
            Column("reason", "state"),
            Column("shown_at", "state"),
            Column("rated_at", "state"),
            Column("proposal", "item"),
        ),
    )


# ------------------------------------------------------------------------ the commands


def prepare(
    spec: RegenSpec,
    directory: Path | str,
    runs: Sequence[Path | str],
    proposer: Sequence[str],
    rater: str | None = None,
) -> Prepared:
    """Take a coding from the run directories to its page, in one call.

    The steps: the manifest ``coding.toml`` with ``BRIEF.md``; the honest suggestion of
    every run; the items; the draw; for the runs of the drawn items the planted
    suggestions; the seal; the page ``coding.html``. Every step whose file exists is not
    repeated, so a call after a failure resumes at the step that failed. A sealed coding
    is left as it is, and only a missing page is written again.

    The proposer is an argument list that runs without a shell, in the project root. In
    each word ``{pass}`` and ``{dir}`` (the directory as given) are replaced. It runs once
    with the pass ``honest``, reads ``BRIEF.md`` and writes ``sealed/proposals.toml``: at
    most one proposal for every run of ``coding.toml`` that has a pattern. A run without
    one is asked without a suggestion. If an item was drawn it runs once more, as a new
    process, with the pass ``planted``: it reads ``sealed/draw.toml`` and writes
    ``sealed/planted.toml``, one proposal for every ``[[drawn]]`` run with the category
    given there. Both files have the kind ``coding-proposals`` without a ``salt``. The
    output of the proposer goes to ``sealed/propose.log``. A pass that fails says so in
    one fixed sentence, whatever failed.

    Args:
        spec: The loaded records of the project.
        directory: The review directory, below ``regen/runs/``.
        runs: The run directories; read only if ``coding.toml`` is missing.
        proposer: The program and its arguments.
        rater: The name that the field "Your name" of the page starts with.

    Returns:
        Prepared: The counts and the page. No category and no drawn item is returned.

    Raises:
        ConfigurationError: If the proposer is empty, the directory is one of an earlier
            babregen or of another version, a run is refused, or the page file exists and
            is not the page that the files give.
        Failed: If a pass of the proposer fails: one sentence that names the log.

    Examples:
        ```{python}
        from babregen.review.coding import prepare

        print(prepare.__name__)
        ```
    """
    _sealed.require_proposer(proposer)
    path = _review_dir(spec.root.resolve(), directory)
    if not (path / "coding.toml").is_file():
        _start(spec, directory, runs)
    s = _session(spec, directory)
    sealed_now, size = _sealed.prepare(s, proposer, directory, rater)
    brief = s.path("BRIEF.md")
    largest = _largest(brief.read_text(encoding="utf-8")) if brief.is_file() else 0
    return Prepared(len(s.rows), len(s.items), s.page, size, sealed_now, largest)


def page_problem(spec: RegenSpec, directory: Path | str) -> str | None:
    """Why ``coding.html`` of a sealed coding is not the page that the files give.

    As `babregen.review.gate.page_problem`: the page is rebuilt in memory and compared
    with the file, nothing is written, and the answer is ``None`` or one of two fixed
    sentences.

    Examples:
        ```{python}
        from babregen.review.coding import page_problem

        print(page_problem.__name__)
        ```
    """
    return _sealed.page_problem(_session(spec, directory))


def status(spec: RegenSpec, directory: Path | str) -> ReviewStatus:
    """Where a coding directory stands, and what moves it on.

    Nothing below ``sealed/`` is read, and the answer does not say whether an item was
    drawn.

    Returns:
        ReviewStatus: The stage (a word of `vocab.CODING_STATUS`), the next step (a word
            of `vocab.CODING_STEPS`), the reason that blocks it, the version that started
            the directory, the number of runs and, once the rating is taken in, whether
            the result files are committed.

    Raises:
        ConfigurationError: If the directory is no coding directory, or one of an
            earlier babregen.

    Examples:
        ```{python}
        from babregen.review.coding import status

        print(status.__name__)
        ```
    """
    s = _session(spec, directory)
    return _sealed.status(s, runs=len(s.rows))


def _category_rows(
    s: _Session, data: Mapping[str, object], opened: _sealed.Opened
) -> list[dict[str, object]]:
    """The rows of ``categories.toml``: one for each run of the manifest."""
    ratings = {str(r["item"]): r for r in _engine.tables(data, "rating")}
    item_of = {name: item for item in s.items for name in _engine.strings(item, "runs")}
    rows = []
    for row in s.rows:
        name = str(row["name"])
        out: dict[str, object] = {"run": name, "unit": row["unit"]}
        if not row["pattern"]:
            out |= {
                "pattern": "", "item": "", "category": vocab.TOOL_FAILURE,
                "reason": row["tool_failure"], "cause": "", "proposal": "", "honest": "",
                "planted": False,
            }  # fmt: skip
        else:
            item = item_of[name]
            rating = ratings[str(item["id"])]
            shown = opened.shown.get(name, {})
            honest = str(opened.honest.get(name, {}).get("category", ""))
            out |= {
                "pattern": row["pattern"],
                "item": item["id"],
                "category": rating["category"],
                "reason": rating["reason"],
                "cause": shown.get("cause", ""),
                "proposal": rating["proposal"],
                "honest": honest,
                "planted": rating["proposal"] != honest,
            }
        rows.append(out)
    return rows


def intake(spec: RegenSpec, directory: Path | str, file: Path | str) -> Intaken:
    """Take in the file of the page, and open the draw.

    The file is checked as `babregen.review.gate.intake` checks a rating and copied byte
    for byte to ``rating.toml``. Then ``categories.toml`` is written, one row for each
    run: ``run``, ``unit``, ``pattern``, ``item``, ``category`` (the answer to its item,
    or ``tool failure``), ``reason``, ``cause`` (the sentence that the page showed for the
    run), ``proposal`` (the category that the page showed), ``honest`` (the category of
    the honest suggestion) and ``planted``. An answer that followed a planted suggestion
    stands. ``.gitignore`` is removed, so that ``sealed/`` is committed with the rating.

    Returns:
        Intaken: The number of answers, the runs per category and the drawn items.

    Raises:
        ConfigurationError: If the file is missing, the coding is not sealed, a rating
            was taken in already, a sealed file is missing or changed since the seal, or
            the directory was started with another version.
        Failed: If the file is invalid.

    Examples:
        ```{python}
        from babregen.review.coding import intake

        print(intake.__name__)
        ```
    """
    s = _session(spec, directory)
    data, opened = _sealed.take_in(s, file)
    rows = _category_rows(s, data, opened)
    _sealed.dump(
        s.path("categories.toml"),
        "coding-categories",
        {"rater": data["rater"], "written_at": utc_now(), "category": rows},
    )
    _sealed.unseal(s)
    counts: dict[str, int] = {}
    for row in rows:
        counts[str(row["category"])] = counts.get(str(row["category"]), 0) + 1
    planted = []
    for item in s.items:
        mine = [r for r in rows if r["item"] == item["id"]]
        if mine[0]["planted"]:
            keys = ("item", "proposal", "honest", "category")
            planted.append(
                {
                    **{key: mine[0][key] for key in keys},
                    "runs": [r["run"] for r in mine],
                    "followed": _engine.follows(mine[0], "category"),
                }
            )
    return Intaken(len(s.items), counts, tuple(planted))


def check(spec: RegenSpec, directory: Path | str) -> Checked:
    """Verify a coding directory as far as it has come.

    Always checked: the runs and the patterns of ``coding.toml`` are those that the run
    files give, and what `babregen.review.gate.check` checks of a seal and of the commits.
    Once ``rating.toml`` exists, ``sealed/`` is read: the hashes, the draw against its
    seed, the planted suggestions, the page and the rating, that the items are the groups
    that the honest suggestions give, and that ``categories.toml`` holds for each run the
    answer to its item with the shown and the honest suggestion.

    Returns:
        Checked: What fails, what could not be verified here, and how far the coding came.

    Raises:
        ConfigurationError: If the directory holds no ``coding.toml``, or is one of an
            earlier babregen.

    Examples:
        ```{python}
        from babregen.review.coding import check

        print(check.__name__)
        ```
    """
    s = _session(spec, directory)
    problems: list[str] = []
    read = [(s.runs[str(row["name"])], str(row["path"])) for row in s.rows]
    if _described(read) != (s.rows, _engine.tables(s.coding, "pattern")):
        problems.append(
            "coding.toml: the runs and their failure patterns are not those that the run "
            "files give"
        )
    listed = sorted(n for item in s.items for n in _engine.strings(item, "runs"))
    if s.items and listed != sorted(s.asked):
        problems.append(
            "coding.toml: the items do not hold each run that has a pattern once"
        )
        return Checked(problems, [], "started")

    def results(data: dict[str, object], opened: _sealed.Opened) -> list[str]:
        categories = _sealed.load(s.path("categories.toml"), "coding-categories")
        out = []
        if categories["rater"] != data["rater"]:
            out.append("categories.toml: rater differs from the rating")
        if s.items != _groups(s, opened.honest):
            out.append(
                "coding.toml: the items are not the groups that the honest suggestions "
                "give"
            )
        named = {str(r["item"]) for r in _engine.tables(data, "rating")}
        if set(s.names) == named and (
            _engine.tables(categories, "category") != _category_rows(s, data, opened)
        ):
            out.append(
                "categories.toml: it does not hold for each run the answer to its item "
                "with the shown and the honest suggestion"
            )
        return out

    return _sealed.check(s, problems, results)
