# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The place of a line of a module, and the code that a person is shown of it.

Both are read from the syntax tree of the module and use no model.
"""

from __future__ import annotations

import ast
from collections.abc import Collection, Sequence

__all__ = ["AROUND", "excerpt", "numbered", "place", "split_lines"]


def split_lines(text: str) -> list[str]:
    """The lines of `text` as ``grep`` and an editor count them: split at ``\\n`` only.

    ``\\r\\n`` counts as one break, and a final newline ends the last line without starting
    another. ``str.splitlines`` also splits at a form feed, at U+0085 and at U+2028, which
    no editor shows as a line, so it must not number the lines of a quote or of a page.

    Args:
        text: The text of a file.

    Returns:
        list[str]: The lines without their breaks.

    Examples:
        ```{python}
        from babregen.decide.place import split_lines

        print(split_lines("one\\x0c\\ntwo\\n"))
        ```
    """
    lines = text.replace("\r\n", "\n").split("\n")
    if lines[-1] == "":
        lines.pop()
    return lines


AROUND = 8
"""The lines that a question shows before and after the lines that matter."""

_DEFINITIONS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
_SCOPES = (*_DEFINITIONS, ast.Lambda, ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)  # fmt: skip
_PARTS = (ast.stmt, ast.ExceptHandler, ast.match_case)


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


def numbered(
    lines: Sequence[str], marked: Collection[int], first: int, last: int
) -> str:
    """The lines `first` to `last` with their numbers, those of `marked` marked ``>``.

    Args:
        lines: The lines of a text, without their breaks.
        marked: The numbers of the lines to mark, from 1.
        first: The first line shown.
        last: The last line shown.

    Returns:
        str: One line for each, as ``mark number  text``.

    Examples:
        ```{python}
        from babregen.decide.place import numbered

        print(numbered(["def f():", "    return 1"], [2], 1, 2))
        ```
    """
    return "\n".join(
        f"{'>' if n in marked else ' '} {n:4d}  {lines[n - 1].rstrip()}"
        for n in range(first, last + 1)
    )


def excerpt(
    source: str, marked: Collection[int], also: Collection[int] = ()
) -> tuple[int, str]:
    """The definition that holds the lines `marked`, numbered, these lines marked ``>``.

    Args:
        source: The text of the module.
        marked: The lines of a place, from 1; the first of them chooses the definition.
        also: Lines that the text holds too, without a mark.

    Returns:
        tuple[int, str]: The first line shown and the text. Without an enclosing
            definition (a module-level statement) a window of a few lines around them.

    Examples:
        ```{python}
        from babregen.decide.place import excerpt

        source = "X = 1\\n\\ndef f():\\n    return 1\\n"
        first, text = excerpt(source, [4])
        print(first)
        print(text)
        ```
    """
    lines = split_lines(source)
    lines_held = [*marked, *also]
    low, high = min(lines_held), max(lines_held)
    span = _definition(ast.parse(source).body, low)
    first, last = (
        span[1:] if span else (max(1, low - AROUND), min(len(lines), high + AROUND))
    )
    first, last = min(first, low), max(last, high)
    return first, numbered(lines, marked, first, last)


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
        from babregen.decide.place import place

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
