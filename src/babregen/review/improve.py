# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The review of `babregen improve`: suggestions for the records, accepted one by one.

A proposer writes suggestions. A check without a model runs for each one, and a suggestion
that fails it is not shown. A person accepts, changes or refuses each suggestion on one
offline page. The intake writes one patch for each accepted suggestion, and `apply` commits
each patch alone. No suggestion is planted. The seal, the page, the intake and the check are
those of the gate and the coding (`babregen.review._sealed`), with a draw probability of 0.

There are two kinds of suggestion. An evaluation is one new test function and the intent item
that names it, for surviving mutants with the verdict gap. A sentence is an edit of prose, as a
patch of one file: of a prose field of the unit record or of docstring lines of the module, for
an evaluation that fails in the first scored candidates of a study. The caller gives the facts
of the study and the check of a suggestion, since this module runs no test (see
`babregen.commands.improve`).

A sentence must not carry code of the module or of a candidate into the bundle. `sentence_fault`
refuses a copied line and a number that the bundle does not hold. It cannot see a paraphrase.
"""

from __future__ import annotations

import ast
import difflib
import os
import re
import tempfile
import tomllib
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

import babregen._git as _git  # noqa: PLR0402 - the check reads "from babregen import" as the root package
from babregen._tools import ConfigurationError
from babregen.judge import sha256, utc_now
from babregen.review import _coding_view as _view
from babregen.review import _engine, _sealed, vocab
from babregen.review._engine import esc
from babregen.review.page import Column, Item, MetaField, PageSpec, Question, details
from babregen.spec import toml_string

__all__ = [
    "Checked",
    "Checker",
    "Failed",
    "Result",
    "apply",
    "check",
    "intake",
    "patched",
    "prepare",
    "report",
    "sentence_fault",
]

Checked = _sealed.Checked
"""What `check` found (see `babregen.review.gate.Checked`)."""

Failed = _sealed.Failed
"""Checked content fails: one line for each problem (see `babregen.review.gate.Failed`)."""

_REVIEW = _sealed.Review(
    name="improve",
    ids=("unit", "id"),
    rating_ids=("item",),
    complete=False,
    answer="kind",
    words=vocab.SUGGESTIONS,
    count="items",
    item="suggestion",
    result="decisions.toml",
    rated="rated",
    probability=0.0,
)

_BRIEF = """\
You suggest changes for a unit of regenerative software. improve.toml holds what a study found:
under `mutant` the mutants of a module that survive the evaluations of the unit, each with the
reason why a person rated it as a gap, under `failing` the evaluations that the first candidate
of a generator fails in at least half the runs, and under `intent` the intent items of the unit.

Kind "evaluation", for the mutants. An evaluation is a pytest function that guards a promise of
one intent item. It passes with the original module and fails with the mutant.

Write few functions, each for as many mutants as it really kills. A function imports nothing:
it uses the names that its evaluation file imports already. It uses no name that starts with an
underscore, has a new name that starts with test_ and states the behaviour, and asks only for
what the intent item promises. If no intent item promises what the mutant changes, suggest
nothing for that mutant.

For each function give the unit, the id of the first mutant that it kills, the kind
"evaluation", the id of the intent item, all mutants that it kills, the code and one or two
plain sentences as the reason.

Kind "sentence", for the failing evaluations. A generator writes the module from the unit
record and the docstrings and never sees the module. If the records state the case of a failing
evaluation too briefly, suggest one changed sentence: of the invariant or the reason of an
intent item, of the summary of the unit record, or of docstring lines of the module. Say what
the code must do in words of your own. Copy no line of code of the module and no number that
the records do not hold already. Change nothing but prose. If the records state the case
plainly, suggest nothing.

For each sentence give the unit, the name of the failing evaluation as the id, the kind
"sentence", the id of the intent item that names the evaluation, as the code a unified diff of
one file with paths relative to the project root, and one or two plain sentences as the
reason."""
"""The brief that `prepare` writes to BRIEF.md for the proposer."""


@dataclass(frozen=True)
class Result:
    """What the check of one suggested evaluation found.

    Attributes:
        why (str): Why the suggestion fails the check, or the empty string.
        kills (tuple[str, ...]): The mutants that the function kills.
        passes (int): On how many accepted rebuilds of the study it passes.
        rebuilds (int): How many accepted rebuilds it ran on.
        fails (tuple[tuple[str, str], ...]): For each accepted rebuild on which it fails
            the run and the line of the function that fails there.
        stale (tuple[str, ...]): For a sentence, the units that `babregen stale` names
            once it is applied.

    Examples:
        ```{python}
        from babregen.review.improve import Result

        print(Result("kills no mutant").why)
        ```
    """

    why: str
    kills: tuple[str, ...] = ()
    passes: int = 0
    rebuilds: int = 0
    fails: tuple[tuple[str, str], ...] = ()
    stale: tuple[str, ...] = ()


Checker = Callable[[Mapping[str, object], Mapping[str, object]], Result]
"""The check of a suggestion, from the manifest and a row with unit, id, kind, intent, code and
the claimed kills. An evaluation passes only if every claimed mutant is killed."""

_PROSE = ("invariant", "reason")
"""The prose fields of an intent item. The summary of the unit record is the third one."""
_LIMIT = (
    "For a sentence the column function names the evaluation that fails in first "
    "candidates. The check of a sentence finds a copied line and cannot find a "
    "paraphrase, and the cause of the failures is not known: a sentence is a trial "
    "whose effect only new runs show."
)
_TOKEN = re.compile(r"\w+|[^\w\s]")
_NUMBER = re.compile(r"\d+(?:\.\d+)?")
_LONG = re.compile(r"\d+\.\d{7,}")
"""A number that the page shortens to six digits."""
_LEAK_TOKENS = 4
"""A line of the module or of a candidate with at least this many tokens must not be copied."""
_LEAK_RUN = 6
"""Nor may this many tokens in a row of a longer line, such as the right side of an assignment."""
_LEAK_DIGITS = 5
"""A number with at least this many significant digits must be one of the bundle."""


def patched(files: Mapping[str, str], patch: str) -> dict[str, str]:
    """The files that a unified diff changes, with their new texts.

    A hunk is placed by its lines and not by its line numbers, so that a patch still
    applies after another one moved the lines. The lines that a hunk removes or keeps
    must stand in the file exactly once.

    Args:
        files: The texts that the patch may change, by the path that the patch names
            after ``+++ b/``.
        patch: The unified diff.

    Returns:
        dict[str, str]: The new text of each file that differs.

    Raises:
        ValueError: With the reason as a phrase, if the text is no unified diff, names
            another file or does not apply.

    Examples:
        ```{python}
        from babregen.review.improve import patched

        patch = "--- a/r.toml\\n+++ b/r.toml\\n@@ -1 +1 @@\\n-a = 1\\n+a = 2\\n"
        print(patched({"r.toml": "a = 1\\nb = 1\\n"}, patch))
        ```
    """
    path, hunks = "", []
    lines = patch.splitlines()
    for number, line in enumerate(lines):
        following = lines[number + 1] if number + 1 < len(lines) else ""
        if line.startswith("--- ") and following.startswith("+++ "):
            continue
        if line.startswith("+++ ") and number and lines[number - 1].startswith("--- "):
            path = line[4:].split("\t")[0].strip().removeprefix("b/")
            if path not in files:
                raise ValueError(f"changes {path}, which it must not change")
        elif line.startswith("@@") and path:
            hunks.append((path, [], []))
        elif hunks and line[:1] in ("", " ", "-", "+"):
            if line[:1] != "+":
                hunks[-1][1].append(line[1:])
            if line[:1] != "-":
                hunks[-1][2].append(line[1:])
        elif hunks and not line.startswith("\\"):
            raise ValueError("is no unified diff")
    if not hunks:
        raise ValueError("is no unified diff")
    out = dict(files)
    for path, old, new in hunks:
        text = out[path].split("\n")
        places = [
            at
            for at in range(len(text) - len(old) + 1)
            if old and text[at : at + len(old)] == old
        ]
        if len(places) != 1:
            raise ValueError(
                f"does not apply to {path}: the lines of a hunk are there "
                f"{len(places)} times"
            )
        text[places[0] : places[0] + len(old)] = new
        out[path] = "\n".join(text)
    return {path: text for path, text in out.items() if text != files[path]}


def _bare_record(text: str) -> dict:
    """A unit record without its prose fields."""
    data = tomllib.loads(text)
    data.pop("summary", None)
    for item in data.get("intent", []):
        for key in _PROSE:
            item.pop(key, None)
    return data


def _bare_module(source: str) -> list[str]:
    """The lines of a module without the lines of its docstrings."""
    lines: list[str | None] = list(source.split("\n"))
    for node in ast.walk(ast.parse(source)):
        kinds = (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
        if isinstance(node, kinds) and ast.get_docstring(node, clean=False) is not None:
            for at in range(node.body[0].lineno - 1, node.body[0].end_lineno or 0):
                lines[at] = None
    return [line for line in lines if line is not None]


def _bare_tree(source: str) -> str:
    """The code of a module without its docstrings, so that a statement that shares a line
    with a docstring counts as code."""
    tree = ast.parse(source)
    for node in ast.walk(tree):
        kinds = (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
        if isinstance(node, kinds) and ast.get_docstring(node, clean=False) is not None:
            del node.body[0]
    return ast.dump(tree)


def _added(old: str, new: str) -> list[str]:
    """The lines that a positional diff of two texts adds."""
    was, now = old.split("\n"), new.split("\n")
    diff = difflib.SequenceMatcher(None, was, now, autojunk=False)
    return [
        line
        for tag, _, _, start, end in diff.get_opcodes()
        if tag in ("replace", "insert")
        for line in now[start:end]
    ]


def _docstrings(source: str) -> str:
    """The docstrings of a module as Python reads them, which is how a bundle shows them."""
    kinds = (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
    return "\n".join(
        ast.get_docstring(node, clean=False) or ""
        for node in ast.walk(ast.parse(source))
        if isinstance(node, kinds)
    )


def _prose(text: str) -> dict[tuple[str, str], str]:
    """The decoded values of the prose fields of a unit record."""
    data = tomllib.loads(text)
    found = {("", "summary"): str(data.get("summary", ""))}
    for item in data.get("intent", []):
        for key in _PROSE:
            found[(str(item.get("id")), key)] = str(item.get(key, ""))
    return found


def _tokens(text: str) -> str:
    return " " + " ".join(_TOKEN.findall(text)) + " "


def sentence_fault(
    record: str,
    old: Mapping[str, str],
    new: Mapping[str, str],
    sources: Sequence[str],
    bundle: str,
) -> str:
    """Why changed files are no edit of prose that may reach the bundle, or ``""``.

    The unit record must be the same without the summary and without the invariant and
    the reason of each intent item. Any other file is a module and must be the same
    without the lines of its docstrings. What is added may not hold a line of at least four
    tokens of one of the `sources`, read without their docstrings, or six tokens in a row
    of a longer line, and no number with at least five significant digits, unless the
    bundle holds it already. Added are the changed prose fields of the record, with their
    values as TOML reads them, and the lines that a positional diff of a module and of
    its docstrings adds.

    The rule finds a copy. It does not find a paraphrase: a sentence that says in words
    what a line of the module does passes.

    Args:
        record: The path of the unit record among the files.
        old: The texts before the change, by path.
        new: The texts of the changed files, by path.
        sources: The module of the unit and the candidates of the study.
        bundle: The bundle of the unit before the change.

    Returns:
        str: The reason as a phrase, or the empty string.

    Examples:
        ```{python}
        from babregen.review.improve import sentence_fault

        old = {"r.toml": 'summary = "Adds two numbers."\\npace = "slow"\\n'}
        new = {"r.toml": old["r.toml"].replace("slow", "fast")}
        print(sentence_fault("r.toml", old, new, [], ""))
        ```
    """
    added: list[str] = []
    for path, text in new.items():
        try:
            if path == record:
                same = _bare_record(old[path]) == _bare_record(text)
            else:
                same = _bare_module(old[path]) == _bare_module(text) and (
                    _bare_tree(old[path]) == _bare_tree(text)
                )
        except (SyntaxError, tomllib.TOMLDecodeError):
            return f"leaves {path} unreadable"
        if not same:
            return (
                f"changes more than a prose field of {path}"
                if path == record
                else f"changes a line of {path} that is no docstring line"
            )
        if path == record:
            was = _prose(old[path])
            added += [v for k, v in _prose(text).items() if v != was.get(k)]
        else:
            added += _added(old[path], text)
            added += _added(_docstrings(old[path]), _docstrings(text))
    text, held = _tokens("\n".join(added)), _tokens(bundle)
    for source in sources:
        try:
            lines = _bare_module(source)
        except SyntaxError:  # a candidate that does not parse is still a candidate
            lines = source.split("\n")
        for line in lines:
            tokens = _TOKEN.findall(line)
            size = min(len(tokens), _LEAK_RUN)
            for at in range(len(tokens) - size + 1) if size >= _LEAK_TOKENS else ():
                copy = " " + " ".join(tokens[at : at + size]) + " "
                if copy in text and copy not in held:
                    return (
                        f"copies from the line `{line.strip()}` of the module or a "
                        "candidate"
                    )
    numbers = set(_NUMBER.findall(bundle))
    for number in _NUMBER.findall("\n".join(added)):
        digits = number.replace(".", "").lstrip("0")
        digits = digits if "." in number else digits.rstrip("0")
        if len(digits) >= _LEAK_DIGITS and number not in numbers:
            return f"holds the number {number}, which the bundle does not hold"
    return ""


def _normal(code: object) -> str:
    return str(code).replace("\r\n", "\n").strip("\n") + "\n"


def _slot(row: Mapping[str, object]) -> str:
    return f"{row['unit']}:{row['id']}"


def _rows(data: Mapping[str, object], key: str) -> list[dict]:
    return _engine.tables(data, key, optional=True)


_FILE = re.compile(r"(?m)^\+\+\+ (?:b/)?(\S+)")
"""The file that a patch changes."""


def _about(item: Mapping[str, object]) -> str:
    """What the proposal of an item is about: its first mutant, or its evaluation."""
    kills = item["kills"]
    return str(kills[0] if kills else item["function"])  # type: ignore[index]


def _function(code: str) -> str:
    """The name of the one function of a suggestion, after `check` accepted it."""
    return next(n.name for n in ast.parse(code).body if isinstance(n, ast.FunctionDef))


class _Session(_sealed.Session):
    def __init__(self, root: Path, directory: Path | str, checker: Checker | None):
        path, rel = _engine.review_dir(root, directory)
        manifest = path / "improve.toml"
        if not manifest.is_file():
            raise ConfigurationError(
                f"{rel}: no improve.toml (run `babregen improve prepare`)"
            )
        self.data = _sealed.load(manifest, "improve")
        super().__init__(
            _REVIEW, root.resolve(), path, str(self.data["babregen_version"])
        )
        self.checker = checker
        self.recheck = False
        self.results: dict[str, Result] = {}
        self.items = _rows(self.data, "item")
        self.dropped = _rows(self.data, "dropped")

    @property
    def names(self) -> list[str]:
        return [str(item["id"]) for item in self.items]

    @property
    def asked(self) -> list[str]:
        return [_slot(row) for row in _rows(self.data, "mutant")] + [
            f"{row['unit']}:{row['evaluation']}" for row in _rows(self.data, "failing")
        ]

    def members(self, name: str) -> list[str]:
        # the proposal of an item is the one of its first mutant or of its evaluation
        return next(
            [f"{item['unit']}:{_about(item)}"]
            for item in self.items
            if item["id"] == name
        )

    def grouped(self) -> None:
        if self.items:
            return
        assert self.checker is not None
        honest = _sealed.honest_proposals(self)
        mutants = {_slot(row) for row in _rows(self.data, "mutant")}
        items: list[dict] = []
        dropped: list[dict] = []
        for slot in self.asked:
            if slot not in honest:
                continue
            row = {**honest[slot], "code": _normal(honest[slot]["code"])}
            first = str(row["id"])
            kind = "evaluation" if slot in mutants else "sentence"
            claimed = dict.fromkeys([first, *row.get("kills", ())] * (slot in mutants))
            if row["kind"] != kind:
                why = f"is no {kind}, which {first} asks for"
            else:
                found = self.checker(self.data, {**row, "kills": tuple(claimed)})
                why = found.why
            name = first if kind == "sentence" or why else _function(row["code"])
            if not why and any(
                (i["kind"], i["function"]) == (kind, name) for i in items
            ):
                why = "has the name of another suggestion"
            if not why:
                item = {
                    "id": f"I{len(items) + 1}",
                    "unit": row["unit"],
                    "kind": kind,
                    "intent": row["intent"],
                    "path": (
                        _FILE.search(row["code"])[1]  # type: ignore[index]
                        if kind == "sentence"
                        else self._intent(row)["path"]
                    ),
                    "function": name,
                    "code": row["code"],
                    "reason": row["reason"],
                    # the mutant of the proposal comes first
                    "kills": [first, *(k for k in found.kills if k != first)]
                    * (slot in mutants),
                    "passes": found.passes,
                    "rebuilds": found.rebuilds,
                    "fails_on": [run for run, _ in found.fails],
                    "fails_with": [line for _, line in found.fails],
                    "stale": list(found.stale),
                }
                accepted = {"item": item["id"], "decision": "accept"}
                try:
                    _applicable(self, [item], {"rating": [accepted]})
                except ConfigurationError as exc:
                    why = f"cannot be applied: {exc}"
            if why:
                dropped.append({"unit": row["unit"], "id": first, "why": why})
                continue
            items.append(item)
        if not items:
            self.path(_sealed.SEALED, "proposals.toml").unlink()
            lines = [f"{d['unit']} {d['id']}: {d['why']}" for d in dropped]
            raise ConfigurationError(
                "no suggestion passed the checks, so there is nothing to review"
                + "".join(f"\n  {line}" for line in lines or ["none was made"])
                + "\nrun the command again to ask the proposer once more"
            )
        self.items, self.dropped = items, dropped

    def _intent(self, row: Mapping[str, object]) -> Mapping[str, object]:
        return next(
            i
            for i in _rows(self.data, "intent")
            if (i["unit"], i["id"]) == (row["unit"], row["intent"])
        )

    def _link(self, path: object, text: str, line: int = 0) -> str:
        """A link to a file of the project, relative to the review directory. A `line`
        is kept as ``data-line`` for an interface that opens the file in an editor."""
        href = esc(Path(os.path.relpath(self.root / str(path), self.dir)).as_posix())
        at = f' data-line="{line}"' * bool(line)
        return f'<a href="{href}" title="{href}"{at}>{esc(text)}</a>'

    def open_gaps(self, decisions: Mapping[str, Mapping] | None = None) -> list[dict]:
        """The mutants that no suggestion kills: no shown one, or with `decisions` (by
        item) no accepted or changed one."""
        killed = {
            (item["unit"], ident)
            for item in self.items
            for row in [(decisions or {}).get(item["id"], item)]
            if row.get("decision") != "refuse"
            for ident in row["kills"]
        }
        return [
            m for m in _rows(self.data, "mutant") if (m["unit"], m["id"]) not in killed
        ]

    def _open_html(self) -> str:
        gaps = self.open_gaps()
        if not gaps:
            return ""
        rows = "".join(
            f"<li>{esc(m['unit'])} {esc(m['id'])}, line {m['line']}: "
            f"<code>{esc(m['original'])}</code> becomes <code>{esc(m['mutated'])}</code>. "
            f"{esc(m['reason'])}</li>"
            for m in gaps
        )
        return (
            f"<p><strong>{len(gaps)} of {len(_rows(self.data, 'mutant'))} gaps are still "
            "without an evaluation</strong>: no suggestion that is shown here kills "
            f"{esc(', '.join(str(m['id']) for m in gaps))}.</p>"
            + details(
                "The gaps that are still without an evaluation", f"<ul>{rows}</ul>"
            )
        )

    def settled(self) -> None:
        self.data = {**self.data, "item": self.items, "dropped": self.dropped}
        _sealed.dump(self.path(self.manifest), "improve", self.data)

    def faults(self, rating: Mapping[str, object]) -> list[str]:
        out, names = [], []
        by_id = {str(item["id"]): item for item in self.items}
        for row in _rows(rating, "rating"):
            item = by_id.get(str(row["item"]))
            if item is None:
                continue
            tests = item["kind"] == "evaluation"
            edited = str(row["code"]).strip() and _normal(row["code"]) != item["code"]
            if row["decision"] != "change":
                if edited:
                    out.append(
                        f"{item['id']}: the text is edited but the decision is "
                        f"{row['decision']}"
                    )
                if row["decision"] == "accept" and tests:
                    names.append(item["function"])
                continue
            if not edited:
                out.append(
                    f"{item['id']}: the decision is change but nothing is edited"
                )
                continue
            code = _normal(row["code"])
            if self.recheck:
                assert self.checker is not None
                asked = {k: item[k] for k in ("unit", "kind", "intent")}
                asked |= {"id": _about(item), "code": code, "kills": ()}
                found = self.checker(self.data, asked)
                self.results[str(item["id"])] = found
                if found.why:
                    out.append(f"{item['id']}: the edited text {found.why}")
                    continue
            try:
                names += [_function(code)] if tests else []
            except (SyntaxError, StopIteration):
                out.append(f"{item['id']}: the edited text is no function")
        out += [
            f"two accepted suggestions have the function {name}"
            for name in sorted({n for n in names if names.count(n) > 1})
        ]
        if not out and all(str(r["item"]) in by_id for r in _rows(rating, "rating")):
            try:
                _applicable(self, self.items, rating)
            except ConfigurationError as exc:
                out.append(
                    f"the accepted suggestions do not apply together: {exc}. Two of "
                    "them change the same lines: the page names them. Accept one of "
                    "them and refuse the other"
                )
        return out

    def _stops_html(self, failing: Mapping[str, object]) -> str:
        """Where the first candidates fail an evaluation: its lines up to each line that
        stops, marked, and for each run what pytest shows there, with its files."""
        study, file = self.data["study"], str(failing["file"])
        kept = {
            (c["run"], Path(str(c["path"])).stem.rsplit("-", 1)[-1]): c["path"]
            for c in _rows(self.data, "candidate")
        }
        places: dict[int, list[str]] = {}
        first: dict[int, str] = {}
        for run, n, shows in zip(
            failing["runs"], failing["attempts"], failing["shows"], strict=True  # type: ignore[arg-type]
        ):
            at = _view.CRASH_AT.match(shows)
            line = int(at[2]) if at and at[1] == file else 0
            said = _LONG.sub(
                lambda m: f"{float(m[0]):.6g}", shows[at.end() :] if line else shows
            )
            files = ", ".join(
                self._link(path, words)
                for path, words in (
                    (kept.get((run, n)), "candidate"),
                    (f"{study}/{run}/evaluations-{n}.txt", "test output"),
                    (f"{study}/{run}/run.toml", "record of the run"),
                )
                if path
            )
            first.setdefault(
                line, f"In {esc(run)} pytest shows <code>{esc(said)}</code>."
            )
            places.setdefault(line, []).append(
                f"<tr><td>{esc(run)}</td><td><code>{esc(said)}</code></td>"
                f"<td>{files}</td></tr>"
            )
        source = _at_commit(self, file).split("\n")
        spans = [
            (node.lineno, node.end_lineno or node.lineno)
            for node in ast.walk(ast.parse("\n".join(source)))
            if isinstance(node, ast.FunctionDef) and node.name == failing["evaluation"]
        ]
        top, end = spans[0] if spans else (0, 0)
        where = self._link(file, file, top)
        out = lead = ""
        for line, rows in sorted(places.items(), key=lambda p: -len(p[1])):
            if top <= line <= end and line:
                out += f"<p>In {len(rows)} of these runs it stops at line {line}:</p>"
                lead = lead or (
                    f"<p>Most often it stops at line {line} of "
                    f"{self._link(file, file, line)}, "
                    f"<code>{esc(source[line - 1].strip())}</code>, in {len(rows)} of "
                    f"these runs. {first[line]}</p>"
                )
            else:
                out += (
                    f"<p>In {len(rows)} of these runs it fails at another place, "
                    "which the test output names:</p>"
                )
            out += (
                "<table><tr><th>run</th><th>what pytest shows there</th>"
                f"<th>files of the first scored candidate</th></tr>{''.join(rows)}</table>"
            )
        code = "\n".join(
            (
                f'<span class="m">{n:4d}  {esc(source[n - 1])}</span>'
                if n in places
                else f"{n:4d}  {esc(source[n - 1])}"
            )
            for n in range(top, end + 1)
        )
        shown = details(
            f"The evaluation: lines {top} to {end} of {file}",
            f"<p>From {where}. A line at which a first candidate stops is marked.</p>"
            f'<pre class="change">{code}</pre>',
        ) * bool(top)
        return lead + shown + details("The runs that fail it, with their files", out)

    def _change_html(self, item: Mapping[str, object]) -> str:
        """The change of a sentence as two texts: the lines as they are now and as they
        are suggested, with the words that differ marked."""
        hunks: list[tuple[int, list[str], list[str]]] = []
        for line in str(item["code"]).splitlines():
            if found := re.match(r"@@ -(\d+)", line):
                hunks.append((int(found[1]), [], []))
            elif hunks and not line.startswith(("--- ", "+++ ")):
                if line[:1] != "+":
                    hunks[-1][1].append(line[1:])
                if line[:1] != "-":
                    hunks[-1][2].append(line[1:])
        out = ""
        for at, old, new in hunks:
            a = re.findall(r"\s+|\S+", "\n".join(old))
            b = re.findall(r"\s+|\S+", "\n".join(new))
            now, then = [], []
            for tag, a0, a1, b0, b1 in difflib.SequenceMatcher(
                None, a, b, autojunk=False
            ).get_opcodes():
                gone, came = esc("".join(a[a0:a1])), esc("".join(b[b0:b1]))
                now.append(gone if tag == "equal" else f'<span class="d">{gone}</span>')
                then.append(
                    came if tag == "equal" else f'<span class="a">{came}</span>'
                )
            out += (
                f"<p>Now, from line {at} of "
                f"{self._link(item['path'], str(item['path']), at)}. "
                + (
                    "What the suggestion removes is marked in red and struck "
                    "through:</p>"
                    if 'class="d"' in "".join(now)
                    else "The suggestion removes nothing:</p>"
                )
                + f'<pre class="change words">{"".join(now)}</pre>'
                "<p>Suggested. What is new is marked in green:</p>"
                f'<pre class="change words">{"".join(then)}</pre>'
            )
        return out

    def _sentence_item(self, item: Mapping[str, object]) -> Item:
        failing = next(
            f
            for f in _rows(self.data, "failing")
            if (f["unit"], f["evaluation"]) == (item["unit"], item["function"])
        )
        stale = ", ".join(item["stale"]) or "no unit"  # type: ignore[arg-type]
        return Item(
            str(item["id"]),
            f"{item['id']}: a sentence for {item['function']}",
            summary_html=(
                f"<p>{esc(item['unit'])}, intent item {esc(item['intent'])}: "
                f"{esc(self._intent(item)['invariant'])}</p>"
            ),
            facts_html=(
                "<p data-sentence><strong>changes prose of "
                f"{self._link(item['path'], str(item['path']))} and nothing else; "
                f"{self._link(failing['file'], str(item['function']))} fails in the first scored "
                f"candidate of {failing['count']} of {failing['scored']} runs</strong>"
                f"</p>{self._rivals_html(item)}"
                f"<p>The model says: {esc(item['reason'])}</p>"
                + self._change_html(item)
                + self._stops_html(failing)
                + f"<p>Once it is applied, <code>babregen stale</code> names {esc(stale)}: "
                "only new runs of it show what the sentence changes.</p>"
            ),
            consts={"item": str(item["id"]), "kind": "sentence"},
            code=str(item["code"]),
        )

    def rivals(self, item: Mapping[str, object]) -> list[str]:
        """The sentences that do not apply together with `item`: they change the same
        lines of its file, so at most one of them can be accepted as it stands."""
        out = []
        for other in self.items:
            if other is item or (other["kind"], other["path"]) != (
                "sentence",
                item["path"],
            ):
                continue
            both = [
                {"item": one["id"], "decision": "accept", "code": ""}
                for one in (item, other)
            ]
            try:
                _patches(self, self.items, {"rating": both})
            except ConfigurationError:
                out.append(str(other["id"]))
        return out

    def _rivals_html(self, item: Mapping[str, object]) -> str:
        rivals = self.rivals(item)
        if not rivals:
            return ""
        names = " and ".join(rivals)
        return (
            f'<p class="error">{esc(item["id"])} and {esc(names)} change the same lines '
            f"of {esc(item['path'])}. Accept at most one of them and refuse the other. "
            "To keep both sentences, choose change for one and write both into its "
            "text.</p>"
        )

    def page_spec(self, shown: Mapping[str, dict]) -> PageSpec:
        diffs = {_slot(m): m for m in _rows(self.data, "mutant")}
        dropped = "".join(
            f"<li>{esc(d['unit'])} {esc(d['id'])}: {esc(d['why'])}</li>"
            for d in _rows(self.data, "dropped")
        )
        kinds = {str(item["kind"]) for item in self.items}
        intro = (
            (
                "<p>A suggested evaluation is one additional durable evaluation: a test "
                "function that is added to the evaluation file of its unit and from then "
                "on judges every rebuild of the unit. It closes a gap that the gate "
                "found, because mutants that survive the present evaluations fail it. "
                "Each one passed these checks: it imports nothing, uses no private "
                "name, passes twice with the original module and fails with every "
                "mutant that it claims.</p>"
            )
            * ("evaluation" in kinds)
            + (
                "<p>A suggested sentence changes prose that a generator reads: a field "
                "of the unit record or docstring lines of the module. It is meant for "
                "an evaluation that the first candidate of many runs fails. It adds no "
                "evaluation and changes no code. A check refuses a sentence that "
                "copies a line of the module or of a candidate. <strong>A check cannot "
                "see a paraphrase</strong>: read whether a new sentence says what the "
                "unit must do, or how the module does it.</p>"
                + details(
                    "What was checked for each sentence, and what was not",
                    "<ul><li>The change was applied in a copy. There <code>babregen "
                    "check</code> reports nothing new but the two warnings that every "
                    "change of prose gives until the unit is run again: PROV08 (the "
                    "newest archived run judged other records) and PROV09 (it replaced "
                    "another module). <code>babregen help PROV08</code> explains one. "
                    "The code and the evaluations are unchanged.</li>"
                    "<li>The sentence copies no line of the module or of a candidate of "
                    "the study and holds no long number that the records do not hold."
                    "</li><li>The cause of the failures is not known. A sentence is a "
                    "trial, and only new runs show its effect.</li></ul>",
                )
            )
            * ("sentence" in kinds)
            + "<p>A language model wrote these suggestions. No suggestion is planted. "
            "A check does not say that a promise is right. Accept, change or refuse "
            "each suggestion on its own and give a reason.</p>"
            + (details("Suggestions that are not shown", f"<ul>{dropped}</ul>"))
            * bool(dropped)
            + self._open_html()
        )
        rebuilt = {(r["unit"], r["run"]): r for r in _rows(self.data, "rebuild")}
        items = []
        for item in self.items:
            if item["kind"] == "sentence":
                items.append(self._sentence_item(item))
                continue
            intent = self._intent(item)
            rebuilds = (
                f"passes on {item['passes']} of {item['rebuilds']} accepted rebuilds"
                if item["rebuilds"]
                else "no accepted rebuild to compare with"
            )
            mutants = "".join(
                f"<p><strong>{esc(ident)}</strong>: {esc(m['reason'])}</p>"
                f"<pre>{esc(m['diff'])}</pre>"
                for ident in item["kills"]
                for m in [diffs[f"{item['unit']}:{ident}"]]
            )
            items.append(
                Item(
                    str(item["id"]),
                    f"{item['id']}: {item['function']}",
                    summary_html=(
                        f"<p>{esc(item['unit'])}, intent item {esc(item['intent'])}: "
                        f"{esc(intent['invariant'])}</p>"
                    ),
                    facts_html=(
                        f"<p><strong>kills {esc(', '.join(item['kills']))}; "
                        f"{rebuilds}</strong></p>"
                        + "".join(
                            f"<p>It fails on the accepted rebuild {link}: "
                            f"<code>{esc(line)}</code></p>"
                            for run, line in zip(
                                item.get("fails_on", ()),
                                item.get("fails_with", ()),
                                strict=True,
                            )
                            for link in [
                                self._link(
                                    rebuilt[(item["unit"], run)]["path"], str(run)
                                )
                            ]
                        )
                        + (
                            "<p>If you accept it, such a rebuild is rejected from then "
                            "on. Accept it only if the intent item promises what the "
                            "function asks for at that line.</p>"
                        )
                        * bool(item.get("fails_on"))
                        + f"<p>The model says: {esc(item['reason'])}</p>"
                        f"<p>The function goes to <code>{esc(item['path'])}</code> and "
                        "its name into the list of the intent item.</p>"
                        + details("The changes that it kills", mutants)
                    ),
                    consts={"item": str(item["id"]), "kind": str(item["kind"])},
                    code=str(item["code"]),
                )
            )
        what = " and ".join(
            words
            for kind, words in (
                ("evaluation", "additional durable evaluations"),
                ("sentence", "changed sentences"),
            )
            if kind in kinds
        )
        text = " or ".join(
            words
            for kind, words in (
                ("evaluation", "The additional durable evaluation"),
                ("sentence", "your own wording, as a patch"),
            )
            if kind in kinds
        )
        return PageSpec(
            title=f"Suggestions for {what} for {self.data['study']}",
            items=tuple(items),
            questions=(
                Question("decision", "Your decision", choices=vocab.DECISIONS),
                Question(
                    "reason",
                    "Reason",
                    kind="text",
                    help="One or two sentences: does the intent item promise what the "
                    "suggestion asks for, and why do you accept, change or refuse it? The "
                    "reason goes into the commit of an accepted suggestion and into the "
                    "report.",
                ),
                Question(
                    "code",
                    text[0].upper() + text[1:],
                    kind="code",
                    required=False,
                    help="Edit it only for the decision change. For an evaluation edit "
                    "the function. For a sentence edit the lines that start with +: "
                    "they are the new text, and each of them keeps its +. Leave every "
                    "other line as it is. The edited text is checked again.",
                ),
            ),
            start_key="shown_at",
            save_key="rated_at",
            meta=(MetaField("rater", "Your name"),),
            kind="improve-rating",
            file_prefix="improve",
            after=(
                f"babregen improve intake {self.name} FILE",
                f"git add {self.name}",
                f'git commit -m "improve: answers of {Path(self.name).name}"',
                f"babregen improve apply {self.name}",
            ),
            intro_html=intro,
            top=(
                Column("format", "const", value=1),
                Column("rater", "meta"),
                Column("page_sha256", "meta"),
                Column("exported_at", "meta"),
            ),
            columns=(
                Column("item", "item"),
                Column("decision", "state"),
                Column("reason", "state"),
                Column("code", "state"),
                Column("shown_at", "state"),
                Column("rated_at", "state"),
                Column("proposal", "item", name="kind"),
            ),
        )


# ----------------------------------------------------------------------------- patches


def _registered(text: str, intent: str, name: str, where: str) -> str:
    """The unit record with `name` appended to the list `evaluations` of one intent item."""
    wanted = tomllib.loads(text)
    items = wanted.get("intent", [])
    at = next(n for n, item in enumerate(items) if item.get("id") == intent)
    blocks = re.split(r"(?m)^(?=\[\[)", text)
    index = [n for n, b in enumerate(blocks) if b.startswith("[[intent]]")][at]
    block = blocks[index]
    if "evaluations" not in items[at]:
        header, _, rest = block.partition("\n")
        block = f"{header}\nevaluations = [{toml_string(name)}]\n{rest}"
    elif found := re.search(r"(?ms)^evaluations\s*=\s*\[(.*?)\]", block):
        inner = found[1]
        if "\n" in inner:
            head = inner.rstrip().rstrip(",")
            inner = f"{head},\n    {toml_string(name)},\n"
        else:
            inner = ", ".join(filter(None, [inner.strip(), toml_string(name)]))
        block = block[: found.start(1)] + inner + block[found.end(1) :]
    blocks[index] = block
    out = "".join(blocks)
    items[at].setdefault("evaluations", []).append(name)
    try:
        same = tomllib.loads(out) == wanted
    except tomllib.TOMLDecodeError:  # a comment in the list can hold a bracket
        same = False
    if not same:
        raise ConfigurationError(
            f"{where}: cannot add {name} to the evaluations of {intent}"
        )
    return out


_LINE = re.compile(r"[^\n]*\n|[^\n]+\Z")
"""A line as git reads one: with its line end, which the last line may lack."""


def _diff(old: str, new: str, path: str) -> str:
    """The unified diff of one file, as ``git apply`` reads it."""
    lines = difflib.unified_diff(
        _LINE.findall(old), _LINE.findall(new), f"a/{path}", f"b/{path}"
    )
    return "".join(
        line if line.endswith("\n") else line + "\n\\ No newline at end of file\n"
        for line in lines
    )


def _at_commit(s: _Session, path: str) -> str:
    """The text of a file at the commit at which the suggestions were prepared."""
    raw = _git.blob(s.root, str(s.data["commit"]), path)
    if raw is None:
        raise ConfigurationError(f"{path}: not in the commit {s.data['commit']}")
    return raw.decode("utf-8")


def _changed_input(s: _Session) -> str:
    """The first input that is not as it was when the directory was started, or ``""``."""
    for row in _rows(s.data, "input"):
        path = s.root / str(row["path"])
        if not path.is_file() or sha256(path) != row["sha256"]:
            return str(row["path"])
    return ""


def _record(s: _Session, unit: str) -> str:
    """The unit record among the inputs: the one whose name ends the unit."""
    for row in _rows(s.data, "input"):
        path = str(row["path"])
        if path.startswith("regen/units/") and f".{unit}".endswith(
            f".{Path(path).stem}"
        ):
            return path
    raise ConfigurationError(f"improve.toml: no record of {unit} among the inputs")


def _patches(
    s: _Session,
    shown: Sequence[Mapping[str, object]],
    rating: Mapping[str, object],
) -> list[tuple[str, str, str]]:
    """For each accepted suggestion: the item, the name of its patch file and the patch.

    The sentences come first and the evaluations after them, each in the order of the
    page. Each patch starts from the files with the patches before it applied, so that
    they apply one after the other.

    Raises:
        ConfigurationError: If a patch does not apply after the ones before it.
    """
    prefix = _git.prefix(s.root)
    items = {str(item["id"]): item for item in shown}
    files: dict[str, str] = {}
    out = []
    rows = [r for r in _rows(rating, "rating") if r["decision"] != "refuse"]
    for row in sorted(rows, key=lambda r: items[str(r["item"])]["kind"] != "sentence"):
        item = items[str(row["item"])]
        code = _normal(row["code"]) if row["decision"] == "change" else item["code"]
        path, name = str(item["path"]), str(item["function"])
        if item["kind"] == "sentence":
            old = {path: files.get(path) or _at_commit(s, path)}
            try:
                new = patched(old, str(code))
            except ValueError as exc:
                raise ConfigurationError(f"{item['id']} {exc}") from None
        else:
            name = _function(str(code))
            record = _record(s, str(item["unit"]))
            old = {p: files.get(p) or _at_commit(s, p) for p in (path, record)}
            new = {
                path: old[path].rstrip("\n") + "\n\n\n" + str(code),
                record: _registered(old[record], str(item["intent"]), name, record),
            }
        patch = "".join(_diff(old[p], new[p], prefix + p) for p in new)
        files.update(new)
        slug = name.removeprefix("test_")[:60]
        slug = f"sentence-{slug[:51]}" if item["kind"] == "sentence" else slug
        out.append((str(item["id"]), f"patches/{len(out) + 1}-{slug}.patch", patch))
    return out


def _states(s: _Session, patches: Sequence[bytes]) -> list[dict[str, str]]:
    """The hash of every input before the first patch and after each one.

    The patches are applied by git in a temporary directory, to the inputs as the commit
    of the suggestions holds them.

    Raises:
        ConfigurationError: If a patch does not apply after the ones before it.
    """
    hashes = {str(r["path"]): str(r["sha256"]) for r in _rows(s.data, "input")}
    prefix = _git.prefix(s.root)
    states = [hashes]
    with tempfile.TemporaryDirectory(prefix="babregen-patches-") as tmp:
        top = Path(tmp)
        # without a repository of its own git may take one above the directory
        _git.out(top, "init", "-q")
        for path in hashes:
            file = top / (prefix + path)
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(_at_commit(s, path).encode())
        for patch in patches:
            (top / ".next.patch").write_bytes(patch)
            _git.out(top, "apply", ".next.patch")
            states.append({path: sha256(top / (prefix + path)) for path in hashes})
    return states


def _applicable(
    s: _Session,
    shown: Sequence[Mapping[str, object]],
    rating: Mapping[str, object],
) -> None:
    """Build the patches of the accepted suggestions and apply them one after another.

    Raises:
        ConfigurationError: If one cannot be built or does not apply.
    """
    _states(s, [text.encode() for _, _, text in _patches(s, shown, rating)])


def _decisions(s: _Session, rating: Mapping[str, object]) -> tuple[list[dict], dict]:
    """The rows of decisions.toml and the texts of the patches by their names."""
    patches = {item: (name, text) for item, name, text in _patches(s, s.items, rating)}
    items = {str(item["id"]): item for item in s.items}
    rows = []
    for row in _rows(rating, "rating"):
        item = items[str(row["item"])]
        name, text = patches.get(str(row["item"]), ("", ""))
        function = item["function"]
        if row["decision"] == "change" and item["kind"] == "evaluation":
            function = _function(_normal(row["code"]))
        found = s.results.get(str(item["id"]))
        rows.append(
            {
                **{k: item[k] for k in ("unit", "kind", "intent", "path")},
                "item": item["id"],
                "function": function,
                "decision": row["decision"],
                "reason": row["reason"],
                "kills": list(found.kills) if found else item["kills"],
                "passes": found.passes if found else item["passes"],
                "rebuilds": found.rebuilds if found else item["rebuilds"],
                "patch": name,
                "patch_sha256": _engine.sha256_bytes(text.encode()) if name else "",
            }
        )
    return rows, dict(patches.values())


# ------------------------------------------------------------------------------- steps


def prepare(
    root: Path,
    directory: Path | str,
    proposer: Sequence[str],
    checker: Checker,
    material: Mapping[str, object] | None = None,
    rater: str | None = None,
) -> tuple[Path, int, int, int]:
    """Ask the proposer, check its suggestions, seal and write the page ``improve.html``.

    A step whose file exists is not repeated, as in the gate.

    Args:
        root: The project root.
        directory: The review directory, below ``regen/runs/``.
        proposer: The program and its arguments; ``{pass}`` and ``{dir}`` are replaced.
        checker: The check of one suggestion.
        material: The facts of the study, as the keys of the file kind ``improve`` without
            ``babregen_version`` and ``created``; needed to start the directory.
        rater: The name that the field "Your name" starts with.

    Returns:
        tuple[Path, int, int, int]: The page, its size, the number of suggestions that it
            shows and the number that failed a check.

    Raises:
        ConfigurationError: If the directory is not started and there is no `material`,
            it holds files but no ``improve.toml``, a file that the suggestions are made
            from changed before the seal, or no suggestion passes the checks.
        Failed: If the proposer does not deliver.

    Examples:
        ```{python}
        from babregen.review.improve import prepare

        print(prepare.__name__)
        ```
    """
    _sealed.require_proposer(proposer)
    path, _ = _engine.review_dir(root, directory)
    if not (path / "improve.toml").is_file():
        if material is None:
            raise ConfigurationError(f"{directory}: not started")
        if path.is_dir() and any(path.iterdir()):
            raise ConfigurationError(
                f"{directory}: holds files but no improve.toml; nothing is overwritten, "
                "so give a directory that does not exist yet"
            )
        _sealed.start(path)
        (path / "BRIEF.md").write_text(_BRIEF + "\n", encoding="utf-8")
        _sealed.dump(
            path / "improve.toml",
            "improve",
            {
                "babregen_version": _engine.running_version(),
                "created": utc_now(),
                **material,
            },
        )
    s = _Session(root, directory, checker)
    # a sealed directory asks no proposer and keeps its page
    if not s.path("seal.toml").is_file() and (changed := _changed_input(s)):
        raise ConfigurationError(
            f"{changed}: changed since this directory was started, so the proposer is "
            "not asked; give a directory that does not exist yet"
        )
    try:
        _, size = _sealed.prepare(s, proposer, directory, rater)
    except Failed:
        raise Failed(
            [f"{directory}: the proposer did not deliver; see sealed/propose.log"]
        ) from None
    return s.page, size, len(s.items), len(_rows(s.data, "dropped"))


def intake(
    root: Path, directory: Path | str, file: Path | str, checker: Checker
) -> list[dict]:
    """Take in the answers of the page and write the patches. Nothing else is written.

    An edited function is checked again. The files that the suggestions were made from
    must be as they were then.

    Args:
        root: The project root.
        directory: The review directory.
        file: The downloaded file of the page.
        checker: The check of one suggestion, for an edited one.

    Returns:
        list[dict]: The rows of ``decisions.toml``.

    Raises:
        ConfigurationError: If a file changed since `prepare`, or the answers were taken
            in already.
        Failed: If the file is invalid or an edited function fails its check.

    Examples:
        ```{python}
        from babregen.review.improve import intake

        print(intake.__name__)
        ```
    """
    s = _Session(root, directory, checker)
    if changed := _changed_input(s):
        raise ConfigurationError(
            f"{changed}: changed since the suggestions were prepared"
        )
    s.recheck = True
    data, _ = _sealed.take_in(s, file)
    rows, patches = _decisions(s, data)
    s.path("patches").mkdir(exist_ok=True)
    for name, text in patches.items():
        s.path(name).write_text(text, encoding="utf-8")
    _sealed.dump(
        s.path("decisions.toml"),
        "improve-decisions",
        {"rater": data["rater"], "written_at": utc_now(), "suggestion": rows},
    )
    _sealed.unseal(s)
    return rows


def check(root: Path, directory: Path | str) -> Checked:
    """Verify a directory of suggestions as far as it has come, as the gate does.

    The inputs are read from the commit at which the suggestions were prepared, so an
    applied patch is no finding.

    Args:
        root: The project root.
        directory: The review directory.

    Returns:
        Checked: What fails, what could not be verified here, and how far it came.

    Examples:
        ```{python}
        from babregen.review.improve import check

        print(check.__name__)
        ```
    """
    s = _Session(root, directory, None)
    problems = [
        f"{row['path']}: not the file of the commit of improve.toml"
        for row in _rows(s.data, "input")
        if _engine.sha256_bytes(_at_commit(s, str(row["path"])).encode())
        != row["sha256"]
    ]

    def results(data: dict[str, object], opened: _sealed.Opened) -> list[str]:
        written = _sealed.load(s.path("decisions.toml"), "improve-decisions")
        rows, patches = _decisions(s, data)
        out = []
        counted = ("kills", "passes", "rebuilds")  # of an edited text: by a run
        for old, new in zip(_rows(written, "suggestion"), rows, strict=False):
            skip = counted if old["decision"] == "change" else ()
            if {k: v for k, v in old.items() if k not in skip} != {
                k: v for k, v in new.items() if k not in skip
            }:
                out.append(f"decisions.toml: {new['item']} is not what the rating says")
        if len(_rows(written, "suggestion")) != len(rows):
            out.append("decisions.toml: it does not hold each suggestion once")
        for name, text in patches.items():
            if not s.path(name).is_file() or s.path(name).read_text("utf-8") != text:
                out.append(f"{name}: not the patch that the rating gives")
        return out

    return _sealed.check(s, problems, results)


def apply(root: Path, directory: Path | str) -> list[tuple[str, str]]:
    """Apply each accepted patch that is not applied yet and commit it alone.

    Nothing is applied unless the tree is clean, nothing is staged in the whole
    repository and the files that the suggestions were made from are as they were then,
    or as the first patches leave them. Which patches are applied is read from these
    files. A commit that fails is undone.

    Args:
        root: The project root.
        directory: The review directory, committed with its answers.

    Returns:
        list[tuple[str, str]]: For each commit the item and the new commit; none if
            every accepted patch is applied.

    Raises:
        ConfigurationError: If there are no decisions, the tree is not clean, a patch is
            not the one of the decisions, a file changed since `prepare`, or git fails.

    Examples:
        ```{python}
        from babregen.review.improve import apply

        print(apply.__name__)
        ```
    """
    s = _Session(root, directory, None)
    if not s.path("decisions.toml").is_file():
        raise ConfigurationError(f"{directory}: the answers are not taken in")
    rows = _rows(
        _sealed.load(s.path("decisions.toml"), "improve-decisions"), "suggestion"
    )
    dirty = [path for _, path in _git.status_entries(s.root, ["."])]
    # `git commit` commits the whole index, also what lies outside the project
    staged = _git.out(s.root, "diff", "--cached", "--name-only", "--no-relative")
    if dirty or staged:
        raise ConfigurationError(
            "the tree is not clean; commit the review directory and everything else "
            f"first ({', '.join((dirty or staged.splitlines())[:5])})"
        )
    rows = sorted(
        (row for row in rows if row["patch"]),
        key=lambda row: int(Path(str(row["patch"])).name.split("-")[0]),
    )
    paths = [s.path(str(row["patch"])) for row in rows]
    for row, path in zip(rows, paths, strict=True):
        if not path.is_file() or sha256(path) != row["patch_sha256"]:
            raise ConfigurationError(
                f"{row['patch']}: missing or not the patch of decisions.toml"
            )
    if not rows:
        return []
    states = _states(s, [path.read_bytes() for path in paths])
    now = {
        path: sha256(s.root / path) if (s.root / path).is_file() else ""
        for path in states[0]
    }
    if now not in states:
        changed = [p for p in now if all(now[p] != state[p] for state in states)]
        changed += [p for p in now if now[p] != states[0][p]]
        raise ConfigurationError(
            f"{changed[0]}: changed since the suggestions were prepared"
        )
    applied = states.index(now)
    top = Path(_git.out(s.root, "rev-parse", "--show-toplevel"))
    items = [str(row["item"]) for row in rows]
    done = []
    for number in range(applied, len(rows)):
        row, head = rows[number], _git.commit_of(s.root)
        _git.out(top, "apply", "--index", str(paths[number]))
        try:
            _git.out(
                s.root,
                "commit",
                "-q",
                "-m",
                (
                    f"docs: change a sentence of {row['unit']} for {row['intent']}"
                    if row["kind"] == "sentence"
                    else f"test: add {row['function']} for {row['unit']} {row['intent']}"
                ),
                "-m",
                f"Suggestion {row['item']} of {s.rel()}"
                + f", for the evaluation {row['function']} that fails in first candidates"
                * (row["kind"] == "sentence")
                + f", accepted with the reason: {row['reason']}",
            )
        except ConfigurationError as exc:
            # a commit that stands in spite of the failure counts
            kept = number + (_git.commit_of(s.root) != head)
            if kept == number:
                before, after = states[number], states[number + 1]
                touched = [p for p in before if before[p] != after[p]]
                # the tree was clean, so HEAD holds what was there before this patch
                _git.out(s.root, "checkout", "-q", head, "--", *touched)
            raise ConfigurationError(
                f"{exc}\ncommitted: {', '.join(items[:kept]) or 'none'}; not "
                f"committed: {', '.join(items[kept:]) or 'none'}. Run `babregen improve "
                "apply` again to apply the rest."
            ) from None
        done.append((items[number], _git.commit_of(s.root)))
    return done


def report(root: Path, directory: Path | str) -> str:
    """What a directory of suggestions says, as Markdown.

    Args:
        root: The project root.
        directory: The review directory.

    Returns:
        str: One table with a row for each suggestion, what is not shown, the gaps that
            are still without an evaluation, and for sentences the limit of the check.

    Examples:
        ```{python}
        from babregen.review.improve import report

        print(report.__name__)
        ```
    """
    s = _Session(root, directory, None)
    decisions = {}
    if s.path("decisions.toml").is_file():
        data = _sealed.load(s.path("decisions.toml"), "improve-decisions")
        decisions = {r["item"]: r for r in _rows(data, "suggestion")}
    lines = [
        f"# Suggestions for `{s.data['study']}`",
        "",
        "| no. | kind | unit | intent | function | kills | rebuilds | decision | reason |",
        "|:--|:--|:--|:--|:--|:--|:--|:--|:--|",
    ]
    for item in s.items:
        row = decisions.get(item["id"], item)
        # the rebuilds of an edited text are counted and not named
        named = () if row.get("decision") == "change" else item.get("fails_on", ())
        failed = ", ".join(named)
        rebuilds = f"{row['passes']} of {row['rebuilds']}" + (
            f", fails on {failed}" if failed else ""
        )
        lines.append(
            f"| {item['id']} | {item['kind']} | {item['unit']} | {item['intent']} "
            f"| `{row['function']}` | {', '.join(row['kills']) or '-'} "
            f"| {rebuilds if item['kind'] == 'evaluation' else '-'} "
            f"| {row.get('decision', 'open')} "
            f"| {str(row['reason'] if decisions else '').replace('|', '/')} |"
        )
    if dropped := _rows(s.data, "dropped"):
        lines += ["", "Not shown, since a check failed:", ""]
        lines += [f"- {d['unit']} {d['id']}: {d['why']}" for d in dropped]
    if any(item["kind"] == "sentence" for item in s.items):
        lines += [
            "",
            _LIMIT,
        ]
    if gaps := s.open_gaps(decisions):
        lines += ["", "Still without an evaluation:", ""]
        lines += [
            f"- {m['unit']} {m['id']}, line {m['line']}: `{m['original']}` becomes "
            f"`{m['mutated']}`"
            for m in gaps
        ]
    return "\n".join(lines) + "\n"
