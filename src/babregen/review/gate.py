# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The gate on surviving mutants: one page, one question for each item, one submission.

``babregen mutate`` leaves survivors. A person rates them (gap, output, equivalent, or
unknown), with a proposal of an agent beside the evidence. The survivors are not asked one
by one. The place of a survivor is computed without a model from the source (`place`): the
statement that it changes, with a statement whose value only that statement reads. An agent
proposes a verdict for each survivor. The survivors of one place with the same proposed
verdict form one item, and the answer to an item is the verdict of each of its survivors,
unless the rater gives a survivor a verdict of its own (an exception). Each item is planted
with probability `vocab.PLANT_PROBABILITY`: its proposals are written for a verdict that is
not the honest one. The report then counts how many planted proposals the rater followed.
The steps:

1. `prepare` reads the mutation files and writes ``gate.toml`` (the places with an excerpt
   of the real source, and the survivors) and ``BRIEF.md``. The proposer writes the honest
   proposal of every survivor (``sealed/proposals.toml``). The items are formed. `draw`
   decides from a fresh seed which items are drawn and which verdict is planted for each
   (``sealed/draw.toml``). For the survivors of the drawn items the proposer runs once more
   and argues for the planted verdict (``sealed/planted.toml``). The items are added to
   ``gate.toml``, ``seal.toml`` then holds salted hashes of the three sealed files and the
   hash of the page, and ``gate.html`` is written.
2. The person answers on the page and submits or downloads the answers. `intake` checks the
   file against the page, archives it as ``rating.toml``, writes ``verdicts.toml`` (one row
   for each survivor, with the shown and the honest proposal) and removes ``.gitignore``,
   so that ``sealed/`` is committed with the rating. This opens the draw.
3. `check` verifies the places, the hashes, the draw against its seed, the planted
   proposals, the items, the page, the rating and the verdicts.

A page cannot keep a secret, so the page holds the shown proposals of each item and
nothing that tells a planted proposal from an honest one. The draw and the honest proposals
lie in ``sealed/``, which stays out of every commit (``.gitignore``) until the intake. Only
`prepare` reads it before the intake, and `check` after it. The protection is that nobody
opens ``sealed/`` before the submission; the files cannot enforce it.
"""

from __future__ import annotations

import ast
import re
import tomllib
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TypedDict

from babregen._tools import ConfigurationError, read_toml
from babregen.judge import sha256, utc_now
from babregen.review import _engine, _sealed, formats, vocab
from babregen.review._briefs_gate import BRIEF
from babregen.review._engine import ReviewStatus, esc
from babregen.review.page import Column, Item, MetaField, PageSpec, Question, details
from babregen.review.runs import file_at
from babregen.spec import RegenSpec

Checked = _sealed.Checked
"""What `check` found: ``problems``, ``notes`` and ``reached`` (``started``, ``sealed`` or
``complete``). The class is the same for the gate and the coding."""
Failed = _sealed.Failed
"""The exception of a gate whose content was checked and fails; the exit code is 1. Its
``problems`` hold one line each, ``{path}: {message}``."""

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
    "page_problem",
    "place",
    "prepare",
    "reached_from",
    "status",
]

_WINDOW = 8
_REVIEW = _sealed.Review(
    "gate", ("unit", "id"), ("item",), True, "verdict", vocab.names(vocab.VERDICTS),
    "items", "item", "verdicts.toml", "rated",
)  # fmt: skip
_DEFINITIONS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
_SCOPES = (*_DEFINITIONS, ast.Lambda, ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)  # fmt: skip
_PARTS = (ast.stmt, ast.ExceptHandler, ast.match_case)


@dataclass(frozen=True)
class Prepared:
    """What `prepare` did.

    It names no drawn item and not their number: the person who prepares may rate.

    Attributes:
        survivors (int): The number of surviving mutants.
        items (int): The number of items, one question each.
        page (Path): The page, ``gate.html``.
        size (int): The size of the page in bytes.
        sealed_now (bool): Whether this call sealed the gate; ``False`` if it was sealed
            already and only the page was kept or written again.

    Examples:
        ```{python}
        from pathlib import Path

        from babregen.review.gate import Prepared

        print(Prepared(3, 2, Path("gate.html"), 1, True).items)
        ```
    """

    survivors: int
    items: int
    page: Path
    size: int
    sealed_now: bool


@dataclass(frozen=True)
class Intaken:
    """What `intake` did.

    Attributes:
        ratings (int): The number of answers in the file, one for each item.
        exceptions (int): The survivors that got a verdict of their own.
        counts (dict[str, int]): The survivors per word of `vocab.RATINGS`.
        planted (tuple[dict[str, object], ...]): The opened draw: for each drawn item
            ``item``, ``survivors`` (their ids), ``proposal`` (the planted verdict that the
            page showed), ``honest`` (the verdict of the honest proposals), ``verdict``
            (the answer to the item) and ``followed`` (whether the answer is the planted
            verdict).

    Examples:
        ```{python}
        from babregen.review.gate import Intaken

        print(Intaken(2, 0, {"gap": 3}, ()).ratings)
        ```
    """

    ratings: int
    exceptions: int
    counts: dict[str, int]
    planted: tuple[dict[str, object], ...]


# ------------------------------------------------------------------------ the session


def _name(unit: object, mutant: object) -> str:
    return f"{unit}:{mutant}"


@dataclass
class _Session(_sealed.Session):
    """A gate directory, read: the project and the survivors of ``gate.toml``."""

    spec: RegenSpec
    gate: dict[str, object]
    survivors: list[dict[str, object]]

    @property
    def items(self) -> list[dict[str, object]]:
        return _engine.tables(self.gate, "item", optional=True)

    @property
    def names(self) -> list[str]:
        return [str(item["id"]) for item in self.items]

    @property
    def asked(self) -> list[str]:
        return [_name(s["unit"], s["id"]) for s in self.survivors]

    def members(self, name: str) -> list[str]:
        item = next(i for i in self.items if i["id"] == name)
        return [_name(item["unit"], m) for m in _engine.strings(item, "survivors")]

    @property
    def together(self) -> list[list[str]]:
        found: dict[str, list[str]] = {}
        for item in self.items:
            found.setdefault(str(item["place"]), []).append(str(item["id"]))
        return list(found.values())

    def grouped(self) -> None:
        self.gate["item"] = _items(self, _sealed.honest_proposals(self))

    def settled(self) -> None:
        _sealed.dump(self.path("gate.toml"), "gate", self.gate)

    def faults(self, rating: Mapping[str, object]) -> list[str]:
        out = []
        for row in _engine.tables(rating, "rating"):
            mine = self.members(str(row["item"])) if row["item"] in self.names else []
            seen: set[str] = set()
            for apart in _engine.tables(row, "except", optional=True):
                name = _name(apart["unit"], apart["id"])
                if name not in mine:
                    why = "is no survivor of the item"
                elif len(mine) < 2:
                    why = "is the one survivor of the item and has an exception"
                elif name in seen:
                    why = "has two exceptions"
                elif apart["verdict"] == row["verdict"]:
                    why = "has an exception that repeats the verdict of the item"
                else:
                    why = ""
                seen.add(name)
                out += [f"{row['item']}: {name} {why}"] if why else []
        return out

    def page_spec(self, shown: Mapping[str, dict]) -> PageSpec:
        return _page_spec(self, shown)


def _items(s: _Session, honest: Mapping[str, Mapping[str, object]]) -> list[dict]:
    """The items: the survivors of one place whose honest proposals name one verdict, in
    the order of the places."""
    unit = {str(p["id"]): p["unit"] for p in _engine.tables(s.gate, "place")}
    asked = (
        (str(r["id"]), place, str(honest[_name(r["unit"], r["id"])]["verdict"]))
        for place in unit
        for r in s.survivors
        if r["place"] == place
    )
    return [
        {"id": ident, "unit": unit[place], "place": place, "survivors": ids}
        for ident, place, _, ids in _sealed.groups(asked)
    ]


def _review_dir(root: Path, directory: Path | str) -> Path:
    """The review directory, which must not be one of an earlier babregen."""
    path, rel = _engine.review_dir(root, directory)
    if old := _engine.old_gate(path):
        raise ConfigurationError(f"{rel}: {old}")
    return path


def _session(spec: RegenSpec, directory: Path | str) -> _Session:
    root = spec.root.resolve()
    path = _review_dir(root, directory)
    gate = _sealed.load(path / "gate.toml", "gate")
    return _Session(
        _REVIEW,
        root,
        path,
        str(gate["babregen_version"]),
        spec,
        gate,
        _engine.tables(gate, "survivor"),
    )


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


def _module_source(root: Path, report: Mapping[str, object]) -> str:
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


def _definition(body: Sequence[ast.stmt], line: int) -> tuple[str, int, int] | None:
    """Name, first and last line of the innermost function that holds `line`.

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
            return node.name, first, last
    return None


def _numbered(
    lines: Sequence[str], marked: Collection[int], first: int, last: int
) -> str:
    """The lines `first` to `last` with their numbers, those of `marked` marked ``>``."""
    return "\n".join(
        f"{'>' if n in marked else ' '} {n:4d}  {lines[n - 1].rstrip()}"
        for n in range(first, last + 1)
    )


def excerpt(source: str, marked: Collection[int]) -> tuple[int, str]:
    """The definition that holds the lines `marked`, numbered, these lines marked ``>``.

    Args:
        source: The text of the module.
        marked: The lines of a place, from 1; the first of them chooses the definition.

    Returns:
        tuple[int, str]: The first line shown and the text. Without an enclosing
            definition (a module-level statement) a window of a few lines around them.

    Examples:
        ```{python}
        from babregen.review.gate import excerpt

        source = "X = 1\\n\\ndef f():\\n    return 1\\n"
        first, text = excerpt(source, [4])
        print(first)
        print(text)
        ```
    """
    lines = _engine.split_lines(source)
    low, high = min(marked), max(marked)
    span = _definition(ast.parse(source).body, low)
    first, last = (
        span[1:] if span else (max(1, low - _WINDOW), min(len(lines), high + _WINDOW))
    )
    first, last = min(first, low), max(last, high)
    return first, _numbered(lines, marked, first, last)


def _inner(node: ast.AST) -> list[ast.AST]:
    """The parts that a compound statement holds: its statements, the handlers of a
    ``try`` and the cases of a ``match``. A definition holds none: it counts as one
    statement of the scope around it."""
    if isinstance(node, _DEFINITIONS):
        return []
    return [c for c in ast.iter_child_nodes(node) if isinstance(c, _PARTS)]


def _first(node: ast.AST) -> int:
    """The first line of a part; a definition starts at its first decorator."""
    if isinstance(node, ast.match_case):
        return node.pattern.lineno
    return min(d.lineno for d in [node, *getattr(node, "decorator_list", [])])


def _own(node: ast.AST) -> range:
    """The lines of a part itself: all of a simple statement, and of a compound
    statement or a definition the header, up to the first part that it holds."""
    first = _first(node)
    held = node.body if isinstance(node, _DEFINITIONS) else _inner(node)
    last = min(map(_first, held)) - 1 if held else getattr(node, "end_lineno", first)
    return range(first, max(first, last or first) + 1)


def _names(
    node: ast.AST, scope: ast.AST | None = None, skip: Sequence[ast.AST] = ()
) -> tuple[set[str], set[str]]:
    """The names that a part reads from its function, and the names that it binds.

    The parts that a compound statement holds are left out. A scope inside the part (a
    definition, a lambda, a comprehension) reads from the function what it reads and
    does not bind itself; its decorators, bases, defaults and first iterable are
    expressions of the function. `scope` is the scope whose own names are asked for.
    """
    read: set[str] = set()
    bound: set[str] = set()
    free: set[str] = set()
    todo = [node]
    while todo:
        at = todo.pop()
        if any(at is other for other in skip):
            continue
        if isinstance(at, _SCOPES) and at is not scope:
            args = getattr(at, "args", None)
            early = [
                *getattr(at, "decorator_list", ()),
                *getattr(at, "bases", ()),
                *getattr(at, "keywords", ()),
                *([*args.defaults, *filter(None, args.kw_defaults)] if args else ()),
                *(g.iter for g in getattr(at, "generators", ())[:1]),
            ]
            inner_read, inner_bound = _names(at, at, early)
            read |= inner_read - inner_bound
            bound |= {at.name} if isinstance(at, _DEFINITIONS) else set()
            todo += early
            continue
        if at is not node and isinstance(at, _PARTS) and scope is None:
            continue
        if isinstance(at, ast.Name):
            (read if isinstance(at.ctx, ast.Load) else bound).add(at.id)
        elif isinstance(at, ast.arg):
            bound.add(at.arg)
        elif isinstance(at, ast.Global | ast.Nonlocal):
            free |= set(at.names)
        elif isinstance(at, ast.AugAssign) and isinstance(at.target, ast.Name):
            read.add(at.target.id)
        todo += ast.iter_child_nodes(at)
    return read, bound - free


def place(source: str, line: int) -> tuple[int, ...]:
    """The place of a line of a module: the lines of its statement and of its feeders.

    The rule reads the syntax tree and uses no model. The statement of a line is the
    innermost statement that holds it; of a compound statement (``if``, ``for``, ``with``,
    ...) only the header counts, a handler of a ``try`` and a case of a ``match`` count
    as statements, and a definition inside a function counts as one statement whose
    lines are its decorators and its header. Inside a function, a statement that assigns
    exactly one name which exactly one other statement of the same function reads belongs
    to the place of that reader: a change of it can only act through the reader. A name
    that a definition, a lambda or a comprehension binds itself is not read from the
    function. At the level of a module or of a class no statement is joined to another,
    because a name there can be read from anywhere. A mutant has a line and no column,
    so statements that share a line share a place. Two survivors with the same place
    change the same computation, and the gate asks them together.

    Args:
        source: The text of the module.
        line: A line of the module, from 1.

    Returns:
        tuple[int, ...]: The lines of the place, sorted. They hold `line`. A line that
            belongs to no statement, such as the line of an ``else``, is a place of its
            own.

    Examples:
        ```{python}
        from babregen.review.gate import place

        source = "def f(x):\\n    bound = x + 1\\n    ok = x < bound\\n    return ok, x\\n"
        print(place(source, 2), place(source, 3), place(source, 4))
        ```
    """
    tree = ast.parse(source)
    scope: ast.AST = max(
        (
            node
            for node in ast.walk(tree)
            if isinstance(node, _DEFINITIONS)
            and _first(node.body[0]) <= line <= (node.end_lineno or node.lineno)
        ),
        key=lambda node: node.lineno,
        default=tree,
    )
    units: list[ast.AST] = []
    todo: list[ast.AST] = list(scope.body)  # type: ignore[attr-defined]
    while todo:
        units.append(todo.pop())
        todo += _inner(units[-1])
    own = [_own(node) for node in units]
    group = list(range(len(units)))

    def join(one: int, other: int) -> None:
        old, new = group[one], group[other]
        group[:] = [new if g == old else g for g in group]

    reads = [_names(node)[0] for node in units]
    function = isinstance(scope, ast.FunctionDef | ast.AsyncFunctionDef)
    for index, node in enumerate(units if function else ()):
        targets = (
            node.targets
            if isinstance(node, ast.Assign)
            else [node.target] if isinstance(node, ast.AnnAssign) and node.value else []
        )
        if len(targets) != 1 or not isinstance(targets[0], ast.Name):
            continue
        readers = [
            n for n, found in enumerate(reads) if n != index and targets[0].id in found
        ]
        if len(readers) == 1:
            join(index, readers[0])
    at: dict[int, int] = {}
    for index, lines in enumerate(own):
        for number in lines:
            join(index, at.setdefault(number, index))
    held = [group[n] for n, lines in enumerate(own) if line in lines]
    found = {
        n for index, lines in enumerate(own) if group[index] in held for n in lines
    }
    return tuple(sorted(found | {line}))


def _described(
    root: Path, reports: Sequence[Mapping[str, object]]
) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    """The tables ``[[place]]`` and ``[[survivor]]`` of the manifest, from the mutation
    files and the source that the mutants were made from."""
    places: dict[tuple[str, tuple[int, ...]], dict[str, object]] = {}
    survivors: list[dict[str, object]] = []
    for report in reports:
        alive = [
            m
            for m in _engine.tables(report, "mutant", optional=True)
            if not m["killed"]
        ]
        source = _module_source(root, report) if alive else ""
        for mutant in alive:
            lines = place(source, _engine.to_int(mutant["line"]))
            found = places.setdefault(
                (str(report["unit"]), lines),
                {
                    "id": f"P{len(places) + 1}",
                    "unit": report["unit"],
                    "line": lines[0],
                    "end_line": lines[-1],
                    "excerpt": excerpt(source, lines)[1],
                },
            )
            keys = ("id", "line", "end_line", "operator", "original", "mutated", "diff")
            survivors.append(
                {
                    "unit": report["unit"],
                    "module": report["module"],
                    "place": found["id"],
                }
                | {key: mutant[key] for key in keys}
            )
    return list(places.values()), survivors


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
    read: list[dict[str, object]] = []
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
        read.append(report)
    places, survivors = _described(root, read)
    if not survivors:
        raise ConfigurationError("no survivor, no gate")
    _sealed.start(path)
    (path / "BRIEF.md").write_text(BRIEF, encoding="utf-8")
    _sealed.dump(
        path / "gate.toml",
        "gate",
        {
            "babregen_version": _engine.running_version(),
            "created": utc_now(),
            "vocabulary": vocab.GATE_VOCABULARY,
            "report": rows,
            "place": places,
            "survivor": survivors,
        },
    )


# --------------------------------------------------------------- the draw and the page


def draw(
    seed: str,
    honest: Mapping[str, str],
    probability: float = vocab.PLANT_PROBABILITY,
    together: Sequence[Sequence[str]] = (),
) -> dict[str, str]:
    """The drawn items of a gate and the verdict that is planted for each.

    The rule uses SHA-256 only, so that a reader computes the same draw from the sealed
    seed with any tool. An item ``I<n>`` is drawn if the first eight hexadecimal digits of
    the hash of ``seed:I<n>:drawn``, read as a number and divided by 16**8, are below
    `probability`. Its planted verdict is one of the two verdicts that are not the honest
    one, in the order of `vocab.VERDICTS`: the first if the hash of ``seed:I<n>:verdict``
    is an even number, else the second. A drawn item plants every survivor of it.

    The items of one place show different verdicts, because the honest verdict separates
    them. They do so after the draw too: a verdict that another item of the place shows
    is not planted, and an item for which no verdict is left is not drawn. Two equal
    verdicts at one place would tell that one of them is planted.

    Args:
        seed: The seed of the draw, 64 hexadecimal digits.
        honest: For each item the verdict of its honest proposals.
        probability: The probability with which an item is drawn.
        together: For each place with more than one item, the ids of its items.

    Returns:
        dict[str, str]: For each drawn item the planted verdict, in the order of
            `honest`. It is never the honest verdict.

    Examples:
        ```{python}
        from babregen.review.gate import draw

        honest = {f"I{n}": "gap" for n in range(1, 41)}
        print(draw("0" * 64, honest))
        ```
    """
    return _sealed.draw(seed, honest, _REVIEW.words, probability, together)


def prepare(
    spec: RegenSpec,
    directory: Path | str,
    reports: Sequence[Path | str],
    proposer: Sequence[str],
    rater: str | None = None,
) -> Prepared:
    """Take a gate from the mutation files to its page, in one call.

    The steps: the manifest ``gate.toml`` with ``BRIEF.md``; the honest proposal of every
    survivor; the items; the draw (`draw`, with a fresh seed); for the survivors of the
    drawn items the planted proposals; the seal, which adds the items to ``gate.toml``; the
    page ``gate.html``. Every step whose file exists is not repeated, so a call after a
    failure resumes at the step that failed. A sealed gate is left as it is, and only a
    missing page is written again.

    The proposer is an argument list that runs without a shell, in the project root. In
    each word ``{pass}`` and ``{dir}`` (the directory as given) are replaced. It runs once
    with the pass ``honest`` and writes ``sealed/proposals.toml``: one proposal for every
    survivor of ``gate.toml``. If an item was drawn it runs once more, as a new process,
    with the pass ``planted``: it reads ``sealed/draw.toml`` and writes
    ``sealed/planted.toml``, one proposal for every ``[[drawn]]`` mutant with the verdict
    given there. Both files have the kind ``gate-proposals`` without a ``salt``. The output
    of the proposer goes to ``sealed/propose.log``. A proposal file that is wrong is
    removed, whether this call or an earlier one wrote it, so that the pass runs again.

    A pass that fails says so in one fixed sentence, whatever failed: the pass and the
    mutant would tell the draw to the person who prepares, who may be the rater. The
    details are appended to ``sealed/propose.log``. The items stand in ``gate.toml`` only
    from the seal on, so a preparation that failed leaves the same files whichever pass
    failed.

    Args:
        spec: The loaded records of the project.
        directory: The review directory, below ``regen/runs/``.
        reports: The mutation files; read only if ``gate.toml`` is missing.
        proposer: The program and its arguments.
        rater: The name that the field "Your name" of the page starts with; ``None``: the
            field starts empty. A page file that exists is left as it is.

    Returns:
        Prepared: The numbers of survivors and of items, and the page. No verdict and no
            drawn item is returned or printed.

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
    _sealed.require_proposer(proposer)
    path = _review_dir(spec.root.resolve(), directory)
    if not (path / "gate.toml").is_file():
        _start(spec, directory, reports)
    s = _session(spec, directory)
    sealed_now, size = _sealed.prepare(s, proposer, directory, rater)
    return Prepared(len(s.survivors), len(s.items), s.page, size, sealed_now)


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
    return _sealed.page_problem(_session(spec, directory))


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
                for test, (line, text) in _engine.test_functions(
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
    """That every evaluation passed on the survivors, and where the tests stand."""
    files = ", ".join(f"<code>{esc(e)}</code>" for e in facts["evaluations"])
    return (
        f"<h3>What did not notice them</h3><p>All {facts['passed']} evaluations of the "
        f"unit passed on every survivor of this place, in {files}. "
        f'<a href="#{esc(_intent_anchor(unit))}">The intent items and the tests that '
        "guard them</a> stand once, at the top of this page.</p>"
    )


def _reach_html(line: int, facts: _Facts) -> str:
    chains = reached_from(facts["source"], line, facts["public"])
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


def _lines(first: object, last: object) -> str:
    return f"line {first}" if first == last else f"lines {first} to {last}"


def _code_html(*texts: str) -> str:
    """Numbered code, the marked lines in the colour of a mark, each text a block."""
    return '<pre class="change">' + "\n       ...\n".join(
        "\n".join(
            f'<span class="m">{esc(row)}</span>' if row.startswith(">") else esc(row)
            for row in text.split("\n")
        )
        for text in texts
    ) + "</pre>"  # fmt: skip


def _marked_html(
    place_: Mapping[str, object],
    module: object,
    facts: _Facts,
    whole: dict[tuple[str, int], str],
) -> str:
    """The marked lines of a place with `_WINDOW` lines around each of them. The whole
    function stands once on a page, folded, at its first place that does not show it;
    `whole` holds the anchor of each function by module and first line, for the later
    places."""
    line = _engine.to_int(place_["line"])
    definition = _definition(ast.parse(facts["source"]).body, line)
    if definition is None:
        return _code_html(str(place_["excerpt"]))
    name, first, last = definition
    lines = _engine.split_lines(facts["source"])
    marked = place(facts["source"], line)
    spans: list[list[int]] = []
    for n in marked:
        low, high = max(first, n - _WINDOW), min(last, n + _WINDOW)
        if spans and low <= spans[-1][1] + 1:
            spans[-1][1] = high
        else:
            spans.append([low, high])
    shown = _code_html(*(_numbered(lines, marked, a, b) for a, b in spans))
    if spans == [[first, last]]:
        return shown
    label = f"the whole function {name}, lines {first} to {last}"
    key = (str(module), first)
    if key in whole:
        return shown + f'<p><a href="#{whole[key]}">See {esc(label)}</a>.</p>'
    whole[key] = "function-" + re.sub(r"\W+", "-", f"{module}-{first}")
    return shown + f'<div id="{whole[key]}">' + details(
        f"T{label[1:]}", _code_html(_numbered(lines, marked, first, last))
    ) + "</div>"  # fmt: skip


def _place_html(
    place: Mapping[str, object],
    module: object,
    title: str,
    facts: _Facts,
    whole: dict[tuple[str, int], str],
) -> str:
    """What the items of one place share, shown once above the first of them: the code
    around the place with the line numbers of the file, where it is reached from, and
    that no evaluation noticed its survivors."""
    return (
        f'<div class="place" id="place-{esc(place["id"])}"><h2>{esc(title)}: '
        f"{_lines(place['line'], place['end_line'])} of {esc(module)}</h2>"
        + _marked_html(place, module, facts, whole)
        + '<p class="small">The line numbers are those of the file. The marked lines are '
        "the place: the statement that the survivors below change, with a statement "
        "whose value only that statement reads.</p>"
        + _reach_html(_engine.to_int(place["line"]), facts)
        + _guards_html(str(place["unit"]), facts)
        + f'<p class="small">Files to open for the context: <code>{esc(module)}</code>, '
        f"line {place['line']}; "
        + "; ".join(f"<code>{esc(e)}</code>" for e in facts["evaluations"])
        + f"; <code>{esc(facts['record'])}</code>.</p></div>\n"
    )


def _members_html(rows: Sequence[Mapping[str, object]], source: str) -> str:
    """The change of each survivor of an item: the lines of the file that hold the changed
    expression, marked ``-`` with their numbers, and below them the added lines of its
    diff, marked ``+``. Survivors of the same lines share the ``-`` lines, and each of
    their ``+`` lines starts with its id and its operator."""
    lines = _engine.split_lines(source)
    same: dict[tuple[int, int], list[Mapping[str, object]]] = {}
    for row in rows:
        first, last = _engine.to_int(row["line"]), _engine.to_int(row["end_line"])
        same.setdefault((first, last), []).append(row)
    blocks = []
    for (first, last), members in same.items():
        names = [
            f"<strong>{esc(r['id'])}</strong> {esc(r['operator'])}" for r in members
        ]
        head = (
            _lines(first, last)
            if len(members) > 1
            else f"<strong>{esc(members[0]['id'])}</strong>  operator "
            f"{esc(members[0]['operator'])}, {_lines(first, last)}"
        )
        added = []
        for row, name in zip(members, names, strict=True):
            new = [
                text[1:]
                for text in str(row["diff"]).splitlines()
                if text.startswith("+") and not text.startswith("+++")
            ]
            for number, text in enumerate(new):
                front = " " * 7
                if len(members) > 1:
                    front = f" {name}  " if not number else " " * 7
                    text = text.lstrip() if not number else text
                added.append(f'<span class="a">+{front}{esc(text)}</span>')
        removed = [
            f'<span class="d">- {n:4d}  {esc(lines[n - 1].rstrip())}</span>'
            for n in range(first, last + 1)
        ]
        blocks.append("\n".join([head, *removed, *added]))
    return (
        f'<h3>The change of each survivor</h3><pre class="change">'
        f"{(chr(10) * 2).join(blocks)}</pre>"
        '<p class="small">A line with <code>-</code> is a line of the file that holds '
        "the changed code, with its number. The lines with <code>+</code> are the "
        "statement as the mutant holds it. They are written from the syntax tree, so a "
        "statement of several lines may stand on one, without its comments.</p>"
    )


_FIXED = (
    "<p>This proposal is the honest opinion of the agent: the items of this place "
    "already show every verdict, and a proposal written for another one would repeat "
    "one of them.</p>"
)


def _proposal_html(
    rows: Sequence[Mapping[str, object]], shown: Mapping[str, dict], fixed: bool
) -> str:
    """The proposal of an item: the verdict, the argument for its first survivor, open, and
    those for the others folded together. An item that no draw can plant says so
    (`fixed`)."""
    found = [shown[_name(row["unit"], row["id"])] for row in rows]
    head = f"<h3>Proposal of the agent: {esc(found[0]['verdict'])}</h3>"
    head += _FIXED if fixed else ""
    first = f"<p>{esc(found[0]['reason'])}</p>"
    if len(rows) == 1:
        return head + details(f"Its argument for {rows[0]['id']}", first, True)
    others = "".join(
        f"<p><strong>{esc(row['id'])}</strong>: {esc(p['reason'])}</p>"
        for row, p in zip(rows[1:], found[1:], strict=True)
    )
    rest = len(rows) - 1
    return (
        f"{head}<p>Its argument, for {esc(rows[0]['id'])} (the first of {len(rows)}):</p>"
        + first
        + details(
            f"The argument{'s' if rest > 1 else ''} for the other "
            f"{rest} survivor{'s' if rest > 1 else ''}",
            others,
        )
    )


def _page_spec(s: _Session, shown: Mapping[str, dict]) -> PageSpec:
    """The one page of a gate: every place with its code, and every item with the changes
    of its survivors and their shown proposals."""
    facts = _report_facts(s)
    units = sorted({str(row["unit"]) for row in s.survivors})
    chance = round(1 / vocab.PLANT_PROBABILITY)
    intro = (
        f"<p>Unit{'s' if len(units) != 1 else ''}: {esc(', '.join(units))}.</p>"
        "<p><strong>Your task:</strong> a surviving mutant is a small change of the code "
        "that every evaluation of its unit passed. Say for each item what its survivors "
        "mean: <strong>gap</strong>, <strong>output</strong> or "
        "<strong>equivalent</strong>, as each question defines them, or "
        "<strong>unknown</strong> if you cannot decide. Give your reason in one or two "
        "sentences. Survivors that change the same statement, or a statement that only "
        "it reads, are asked together if the agent proposes the same verdict for them. "
        "Your answer to an item is the verdict of each of its survivors; a survivor that "
        "you judge differently gets its own verdict in the folded block below the reason. "
        "A proposal is an "
        "argument that you check against the evidence, not a result that you adopt. An "
        "answer can be changed until you submit the answers.</p>"
        f'<p class="warn">The proposal of each item is, with probability 1 in {chance}, '
        "written for a verdict that is not the honest opinion of the agent. Nobody knows "
        "which until the answers are submitted. The one exception is an item that says "
        "that its proposal is the honest one.</p>"
        + "".join(_intent_html(unit, facts[unit]) for unit in units)
    )
    places = _engine.tables(s.gate, "place")
    fixed = _engine.unplantable(s.gate, "place", vocab.VERDICTS)
    items = []
    whole: dict[tuple[str, int], str] = {}
    for number, item in enumerate(s.items, 1):
        ids = _engine.strings(item, "survivors")
        rows = [
            r
            for i in ids
            for r in s.survivors
            if (r["unit"], r["id"]) == (item["unit"], i)
        ]
        at = next(n for n, p in enumerate(places) if p["id"] == item["place"])
        first = all(other["place"] != item["place"] for other in s.items[: number - 1])
        count = "1 survivor" if len(ids) == 1 else f"{len(ids)} survivors"
        title = f"Place {at + 1} of {len(places)}"
        items.append(
            Item(
                f"i{number}",
                f"Item {number} of {len(s.items)}: {count} of {item['unit']}",
                f"{esc(count)}: {esc(', '.join(ids))} · {esc(title.lower())}, "
                f"{_lines(places[at]['line'], places[at]['end_line'])}",
                _members_html(rows, facts[str(item["unit"])]["source"])
                + _proposal_html(rows, shown, item["id"] in fixed),
                consts={
                    "item": str(item["id"]),
                    "unit": str(item["unit"]),
                    "proposal": str(shown[_name(item["unit"], ids[0])]["verdict"]),
                },
                parts=tuple(
                    (str(r["id"]), f"{r['id']}, {_lines(r['line'], r['end_line'])}")
                    for r in rows
                ),
                lead_html=(
                    _place_html(
                        places[at],
                        rows[0]["module"],
                        title,
                        facts[str(item["unit"])],
                        whole,
                    )
                    if first
                    else ""
                ),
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
            Question(
                "exceptions",
                "Judge one of the {n} survivors differently",
                kind="apart",
                choices=vocab.RATINGS,
                required=False,
                of="verdict",
                help='Leave "as the group" for a survivor that gets the verdict above.',
            ),
        ),
        part_columns=(
            Column("unit", "item"),
            Column("id", "part"),
            Column("verdict", "state"),
        ),
        start_key="shown_at",
        save_key="rated_at",
        start_label="Show this item",
        save_label="Save rating",
        meta=(MetaField("rater", "Your name"),),
        kind="gate-rating",
        file_prefix="gate",
        after=(
            f"babregen gate intake {s.name} FILE",
            f"git add {s.name}",
            f'git commit -m "gate: answers of {Path(s.name).name}"',
        ),
        top=(
            Column("format", "const", value=formats.FORMAT),
            Column("rater", "meta"),
            Column("page_sha256", "meta"),
            Column("exported_at", "meta"),
        ),
        columns=(
            Column("item", "item"),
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
    the answer does not say whether an item was drawn.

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
    return _sealed.status(s, survivors=len(s.survivors))


# ------------------------------------------------------------------------------ intake


def _verdict_rows(
    s: _Session, data: Mapping[str, object], opened: _sealed.Opened
) -> list[dict[str, object]]:
    """The rows of ``verdicts.toml``: one for each survivor of the manifest."""
    rows = []
    for rating in _engine.tables(data, "rating"):
        apart = {
            _name(e["unit"], e["id"]): e["verdict"]
            for e in _engine.tables(rating, "except", optional=True)
        }
        for name in s.members(str(rating["item"])):
            rows.append(
                {
                    "name": name,
                    "verdict": apart.get(name, rating["verdict"]),
                    "reason": rating["reason"],
                    "proposal": rating["proposal"],
                    "honest": opened.honest[name]["verdict"],
                    "item": rating["item"],
                    "group": rating["verdict"],
                }
            )
    by_name = {str(row.pop("name")): row for row in rows}
    return [
        {"unit": r["unit"], "id": r["id"]} | by_name[_name(r["unit"], r["id"])]
        for r in s.survivors
    ]


def intake(spec: RegenSpec, directory: Path | str, file: Path | str) -> Intaken:
    """Take in the rating file of the page, and open the draw.

    The file is copied byte for byte to ``rating.toml`` after these checks: its
    ``page_sha256`` is the hash that ``seal.toml`` holds and the hash of a rebuild of the
    page from the sealed files, every item is rated once, the times are in order and not
    before the seal, the proposals it names are the ones the page showed, and an exception
    names a survivor of its item, once, with another verdict than that of the item. Then
    ``verdicts.toml`` is written, one row for each survivor: ``verdict`` (the answer to
    its item, or its exception), ``reason`` (that of the item), ``proposal`` (the verdict
    that the page showed), ``honest`` (the verdict of the honest proposal), ``item`` and
    ``group`` (the answer to the item). A rating that followed a planted proposal stands.
    ``.gitignore`` is removed, so that ``sealed/`` is committed with the rating.

    Returns:
        Intaken: The number of answers and of exceptions, the survivors per verdict and
            the drawn items.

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
    data, opened = _sealed.take_in(s, file)
    rows = _verdict_rows(s, data, opened)
    _sealed.dump(
        s.path("verdicts.toml"),
        "gate-verdicts",
        {"rater": data["rater"], "written_at": utc_now(), "verdict": rows},
    )
    _sealed.unseal(s)
    counts: dict[str, int] = {}
    for row in rows:
        counts[str(row["verdict"])] = counts.get(str(row["verdict"]), 0) + 1
    planted = []
    for item in s.items:
        mine = [r for r in rows if r["item"] == item["id"]]
        if mine[0]["proposal"] != mine[0]["honest"]:
            planted.append(
                {
                    "item": item["id"],
                    "survivors": [r["id"] for r in mine],
                    "proposal": mine[0]["proposal"],
                    "honest": mine[0]["honest"],
                    "verdict": mine[0]["group"],
                    "followed": _engine.follows(mine[0], "group"),
                }
            )
    exceptions = sum(1 for row in rows if row["verdict"] != row["group"])
    return Intaken(len(s.items), exceptions, counts, tuple(planted))


# ------------------------------------------------------------------------------- check


def check(spec: RegenSpec, directory: Path | str) -> Checked:
    """Verify a gate directory as far as it has come.

    Always checked: the hashes of the mutation files and of ``gate.toml``, that the places
    and the survivors of ``gate.toml`` are those that the mutation files and the source
    give (`place`), ``seal.toml`` against its facts, and that ``seal.toml``,
    ``rating.toml`` and ``verdicts.toml`` equal their committed version and were committed
    once (a file that waits for its commit is a note). Before the intake nothing below
    ``sealed/`` is read. Once ``rating.toml`` exists, ``sealed/`` must be present and is
    read: its files have the hashes of the seal, the draw is computed again from its seed
    (`draw`), the planted proposals are those of the survivors of the drawn items and
    argue for the verdict of the draw, the items are the groups that the places and the
    honest proposals give, the page is rebuilt and compared with the hash of the seal and
    with ``gate.html``, the rating is checked as the intake checks it, and
    ``verdicts.toml`` must hold for each survivor the answer to its item, or its
    exception, with the shown and the honest proposal. A page is verifiable with the
    babregen that built it: if the running version is not the ``babregen_version`` of
    ``gate.toml``, the page is not compared, the other checks run, and a note names the
    version needed.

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
    for row in _engine.tables(s.gate, "report"):
        path = s.root / str(row["path"])
        if not path.is_file():
            problems.append(f"{row['path']}: the mutation file is missing")
        elif sha256(path) != row["sha256"]:
            problems.append(f"{row['path']}: changed since the gate began")
    if not problems:
        try:
            given = [
                formats.load(s.root / str(row["path"]), "mutation")
                for row in _engine.tables(s.gate, "report")
            ]
            same = _described(s.root, given) == (
                _engine.tables(s.gate, "place"),
                s.survivors,
            )
        except ConfigurationError:
            same = False
        if not same:
            problems.append(
                "gate.toml: the places and the survivors are not those that the "
                "mutation files and the source give"
            )
    listed = sorted(name for item in s.names for name in s.members(item))
    if s.items and listed != sorted(s.asked):
        problems.append("gate.toml: the items do not hold each survivor once")
        return Checked(problems, [], "started")
    at = {_name(r["unit"], r["id"]): r["place"] for r in s.survivors}
    moved = [
        f"gate.toml: the item {item['id']} does not name the place of its survivors"
        for item in s.items
        if any(at[name] != item["place"] for name in s.members(str(item["id"])))
    ]
    if moved:
        return Checked(problems + moved, [], "started")

    def results(data: dict[str, object], opened: _sealed.Opened) -> list[str]:
        verdicts = _sealed.load(s.path("verdicts.toml"), "gate-verdicts")
        out = []
        if verdicts["rater"] != data["rater"]:
            out.append("verdicts.toml: rater differs from the rating")
        if s.items != _items(s, opened.honest):
            out.append(
                "gate.toml: the items are not the groups that the places and the "
                "honest proposals give"
            )
        named = {str(r["item"]) for r in _engine.tables(data, "rating")}
        if set(s.names) == named and (
            _engine.tables(verdicts, "verdict") != _verdict_rows(s, data, opened)
        ):
            out.append(
                "verdicts.toml: it does not hold for each survivor the answer to its "
                "item, or its exception, with the shown and the honest proposal"
            )
        return out

    return _sealed.check(s, problems, results)
