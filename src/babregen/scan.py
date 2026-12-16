# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Static scan of the source tree: who imports a unit, and what a file defines.

Everything here reads files with `ast` and regular expressions; nothing imports the
code it describes. The helpers without a leading underscore are shared with the
other modules of the package and are not part of the public API; `find_importers` is.
"""

from __future__ import annotations

import ast
import re
from collections.abc import Iterable, Iterator
from pathlib import Path

from babregen.spec import RegenSpec, Unit

__all__ = ["find_importers"]


def module_name(path: Path, src_root: Path) -> str:
    """Dotted module name of a file below the source directory."""
    parts = list(path.relative_to(src_root).with_suffix("").parts)
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def parse_file(path: Path) -> ast.Module | None:
    """Parse a Python file; None if it is unreadable or does not parse."""
    try:
        return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    except (SyntaxError, UnicodeDecodeError):
        return None


def _from_target(node: ast.ImportFrom, package: str) -> str:
    """Absolute module of a ``from ... import`` statement; `package` resolves relative ones."""
    if not node.level:
        return node.module or ""
    base = package.split(".")
    base = base[: len(base) - (node.level - 1)]
    return ".".join(base + ([node.module] if node.module else []))


def imports_with_lines(
    tree: ast.Module, module: str, is_package: bool
) -> list[tuple[str, tuple[str, ...], int]]:
    """Absolute ``(module, imported names, line)`` triples of every import statement."""
    found: list[tuple[str, tuple[str, ...], int]] = []
    package = module if is_package else module.rpartition(".")[0]
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.extend((alias.name, (), node.lineno) for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            names = tuple(alias.name for alias in node.names)
            found.append((_from_target(node, package), names, node.lineno))
    return found


def imports_of(
    tree: ast.Module, module: str, is_package: bool
) -> list[tuple[str, tuple[str, ...]]]:
    """Absolute ``(module, imported names)`` pairs of every import statement in `tree`."""
    return [(t, n) for t, n, _ in imports_with_lines(tree, module, is_package)]


def _references(pairs: Iterable[tuple[str, tuple[str, ...]]], unit: str) -> bool:
    """Whether any import pair names the module `unit` or its leaf through its parent."""
    parent, _, leaf = unit.rpartition(".")
    for target, names in pairs:
        if target == unit or target.startswith(unit + "."):
            return True
        if target == parent and leaf in names:
            return True
    return False


def top_level_names(tree: ast.Module) -> set[str]:
    """Names defined at module level: defs, classes and assignment targets."""
    names: set[str] = set()
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, ast.Assign):
            names.update(t.id for t in node.targets if isinstance(t, ast.Name))
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            names.add(node.target.id)
        elif isinstance(node, ast.TypeAlias):
            names.add(node.name.id)
    return names


def is_literal(value: ast.expr) -> bool:
    """Whether ``ast.literal_eval`` accepts the expression."""
    try:
        ast.literal_eval(value)
    except (ValueError, TypeError, SyntaxError, MemoryError, RecursionError):
        return False
    return True


def public_names(tree: ast.Module) -> list[str]:
    """The names a module offers: its literal ``__all__``, else its public definitions.

    ``__all__`` counts when its last top-level assignment is a list or tuple of strings.
    Without it the names are the top-level functions, classes and UPPER_CASE constants
    that do not begin with an underscore, in module order and once each.
    """
    listed: list[str] | None = None
    names: list[str] = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.append(node.name)
            continue
        if isinstance(node, ast.Assign):
            targets = node.targets
        elif isinstance(node, ast.AnnAssign):
            targets = [node.target]
        else:
            continue
        plain = [t.id for t in targets if isinstance(t, ast.Name)]
        value = node.value
        if "__all__" in plain and value is not None and is_literal(value):
            literal = ast.literal_eval(value)
            if isinstance(literal, (list, tuple)) and all(
                isinstance(n, str) for n in literal
            ):
                listed = list(literal)
        names += [n for n in plain if n.isupper()]
    if listed is not None:
        return listed
    return [n for n in dict.fromkeys(names) if not n.startswith("_")]


def _evaluations(
    tree: ast.Module,
) -> list[tuple[str, ast.FunctionDef | ast.AsyncFunctionDef, ast.ClassDef | None]]:
    """The tests of a module: name (``Class::name`` for methods), node and enclosing class."""
    found: list[
        tuple[str, ast.FunctionDef | ast.AsyncFunctionDef, ast.ClassDef | None]
    ] = []
    for node in tree.body:
        if isinstance(
            node, (ast.FunctionDef, ast.AsyncFunctionDef)
        ) and node.name.startswith("test"):
            found.append((node.name, node, None))
        elif isinstance(node, ast.ClassDef) and node.name.startswith("Test"):
            found.extend(
                (f"{node.name}::{m.name}", m, node)
                for m in node.body
                if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef))
                and m.name.startswith("test")
            )
    return found


def evaluation_lines(tree: ast.Module) -> dict[str, int]:
    """Test function names of a module with their line, ``Class::name`` for methods."""
    return {name: node.lineno for name, node, _ in _evaluations(tree)}


def _is_regen_marker(node: ast.expr) -> bool:
    """Whether an expression is ``pytest.mark.regen``, bare or called."""
    if isinstance(node, ast.Call):
        node = node.func
    return (
        isinstance(node, ast.Attribute)
        and node.attr == "regen"
        and isinstance(node.value, ast.Attribute)
        and node.value.attr == "mark"
        and isinstance(node.value.value, ast.Name)
        and node.value.value.id == "pytest"
    )


def is_regen_marked(tree: ast.Module) -> bool:
    """Whether a module carries ``pytest.mark.regen`` as a pytest would see it.

    True when a module-level ``pytestmark`` (a single marker or a list or tuple) holds
    the marker, or when every test of the module (``evaluation_lines``) carries it as a
    decorator on the function or on its ``Test*`` class, and there is at least one
    test. A comment or string that merely contains the words does not count.

    The match is syntactic. It looks for the attribute chain ``pytest.mark.regen`` on the
    name ``pytest``, so ``import pytest as pt`` and ``from pytest import mark`` are not
    recognised (the check reports EVAL04 for such a file, and the fix is to write
    ``pytest.mark.regen``). A ``pytestmark`` assigned inside an ``if`` or a class body
    is not seen either, and neither is a marker bound to another name first.
    """
    for node in tree.body:
        targets: list[ast.expr] = []
        value: ast.expr | None = None
        if isinstance(node, ast.Assign):
            targets, value = node.targets, node.value
        elif isinstance(node, ast.AnnAssign):
            targets = [node.target]
            value = node.value
        if value is None or not any(
            isinstance(t, ast.Name) and t.id == "pytestmark" for t in targets
        ):
            continue
        items = value.elts if isinstance(value, (ast.List, ast.Tuple)) else [value]
        if any(_is_regen_marker(item) for item in items):
            return True
    tests = _evaluations(tree)
    return bool(tests) and all(
        any(
            _is_regen_marker(d)
            for d in (*node.decorator_list, *(cls.decorator_list if cls else ()))
        )
        for _, node, cls in tests
    )


def _dotted(node: ast.expr) -> str | None:
    """The dotted text of a chain of attributes on a name (``a.b.c``), or None."""
    parts: list[str] = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if not isinstance(node, ast.Name):
        return None
    return ".".join([node.id, *reversed(parts)])


def _own(nodes: Iterable[ast.AST]) -> Iterator[ast.AST]:
    """The nodes of `nodes` that belong to their own scope.

    A nested function, class, lambda or comprehension is a scope of its own: the node
    itself is yielded (a def or a class binds its name), its body is not.
    """
    stack = list(nodes)
    while stack:
        node = stack.pop()
        yield node
        if not isinstance(
            node,
            (
                ast.FunctionDef,
                ast.AsyncFunctionDef,
                ast.ClassDef,
                ast.Lambda,
                ast.ListComp,
                ast.SetComp,
                ast.DictComp,
                ast.GeneratorExp,
            ),
        ):
            stack.extend(ast.iter_child_nodes(node))


def _binds(
    nodes: Iterable[ast.AST], creators: frozenset[ast.alias] = frozenset()
) -> set[str]:
    """Names that `nodes` bind in their own scope: targets, imports, defs and classes.

    The import names in `creators` create the alias of the unit and do not shadow it.
    A name declared ``global`` or ``nonlocal`` is not bound here.
    """
    bound: set[str] = set()
    declared: set[str] = set()
    for node in _own(nodes):
        if isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
            bound.add(node.id)
        elif isinstance(node, ast.alias) and node not in creators:
            bound.add(node.asname or node.name.split(".")[0])
        elif isinstance(
            node,
            (ast.ExceptHandler, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef),
        ):
            if node.name:
                bound.add(node.name)
        elif isinstance(node, (ast.Global, ast.Nonlocal)):
            declared.update(node.names)
    return bound - declared


def _globals(nodes: Iterable[ast.AST]) -> frozenset[str]:
    """Names that `nodes` declare ``global`` in their own scope."""
    return frozenset(
        name
        for node in _own(nodes)
        if isinstance(node, ast.Global)
        for name in node.names
    )


def _arguments(args: ast.arguments) -> list[ast.arg]:
    """Every parameter of a function or lambda."""
    every = [*args.posonlyargs, *args.args, *args.kwonlyargs, args.vararg, args.kwarg]
    return [a for a in every if a is not None]


class _Attributes(ast.NodeVisitor):
    """Collects ``<alias>.X`` uses, leaving out an alias that the enclosing scope rebinds."""

    def __init__(self, aliases: set[str], creators: frozenset[ast.alias]) -> None:
        self.aliases = aliases
        self.creators = creators
        self.hidden: frozenset[str] = frozenset()
        self.found: set[tuple[str, int]] = set()

    def visit_Attribute(self, node: ast.Attribute) -> None:
        alias = _dotted(node.value)
        if alias in self.aliases and alias.split(".")[0] not in self.hidden:
            self.found.add((node.attr, node.lineno))
        self.generic_visit(node)

    def _inside(
        self,
        bound: set[str],
        parts: Iterable[ast.AST],
        module_level: frozenset[str] = frozenset(),
    ) -> None:
        saved = self.hidden
        self.hidden = (self.hidden - module_level) | bound
        for part in parts:
            self.visit(part)
        self.hidden = saved

    def visit_FunctionDef(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        # Decorators, defaults and annotations are read where the def stands.
        args = node.args
        outside = [
            *node.decorator_list,
            *args.defaults,
            *(d for d in args.kw_defaults if d is not None),
            *(a.annotation for a in _arguments(args) if a.annotation is not None),
            *([node.returns] if node.returns is not None else []),
        ]
        for part in outside:
            self.visit(part)
        bound = {a.arg for a in _arguments(args)} | _binds(node.body, self.creators)
        self._inside(bound, node.body, _globals(node.body))

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self.visit_FunctionDef(node)

    def visit_Lambda(self, node: ast.Lambda) -> None:
        for default in (*node.args.defaults, *node.args.kw_defaults):
            if default is not None:
                self.visit(default)
        self._inside({a.arg for a in _arguments(node.args)}, [node.body])

    def _comprehension(
        self,
        node: ast.ListComp | ast.SetComp | ast.GeneratorExp | ast.DictComp,
        parts: list[ast.expr],
    ) -> None:
        generators = node.generators
        targets = {n for g in generators for n in _binds([g.target])}
        # The first iterable is evaluated outside; the rest inside, like the element.
        self.visit(generators[0].iter)
        self._inside(
            targets,
            [
                *[g.iter for g in generators[1:]],
                *[c for g in generators for c in g.ifs],
                *parts,
            ],
        )

    def visit_ListComp(self, node: ast.ListComp) -> None:
        self._comprehension(node, [node.elt])

    def visit_SetComp(self, node: ast.SetComp) -> None:
        self._comprehension(node, [node.elt])

    def visit_GeneratorExp(self, node: ast.GeneratorExp) -> None:
        self._comprehension(node, [node.elt])

    def visit_DictComp(self, node: ast.DictComp) -> None:
        self._comprehension(node, [node.key, node.value])


def used_names(
    tree: ast.Module, module: str, is_package: bool, unit: str
) -> list[tuple[str, int]]:
    """The names of the module `unit` that a file uses, with the line of each use.

    A name is used by ``from <unit> import X`` (relative imports are resolved against
    `module`), at the line of the import, and by ``<alias>.X``, at the line of the use,
    where ``<alias>`` is bound by ``import <unit> [as alias]`` (without ``as``, the
    dotted name itself) or by ``from <parent> import <leaf> [as alias]``. Dunder names,
    ``from <unit> import *`` and the attributes of attributes are ignored. An alias that
    a function or a comprehension binds again (as a parameter, or as an assignment,
    loop, ``with``, ``except`` or ``except*`` or walrus target, an import of something
    else, a ``def`` or a ``class``) is not the unit inside it, and a function nested in
    it inherits that. The import that creates the alias, also inside a function, is not
    such a rebinding, and a name declared ``global`` or ``nonlocal`` is not local. The tree is read,
    nothing is run.

    What this does not see, so DELETE03 never reports it: ``getattr(unit, "_x")``; a
    string annotation (``"unit.Foo"``); ``import pkg`` followed by
    ``pkg.sub.unit._x`` (such a file is no consumer of the unit either, see
    `find_importers`); an import from a private submodule of a package unit
    (``from pkg.unit.internal import secret``); and an alias that is rebound at module
    or class level.

    Args:
        tree: The parsed file.
        module: Dotted module name of the file, to resolve relative imports (the file
            name without ``.py`` for a file outside the source directory).
        is_package: Whether the file is an ``__init__.py``.
        unit: Dotted module name of the unit whose names are collected.

    Returns:
        list[tuple[str, int]]: ``(name, line)`` pairs, each once, in line order and by
            name within a line.

    Examples:
        ```{python}
        import ast

        from babregen.scan import used_names

        source = (
            "from samplepkg.core import calc as c\n"
            "from samplepkg.core.calc import _helper\n"
            "c.add(1, 2)\n"
        )
        print(used_names(ast.parse(source), "scripts.x", False, "samplepkg.core.calc"))
        ```
    """
    package = module if is_package else module.rpartition(".")[0]
    parent, _, leaf = unit.rpartition(".")
    aliases: set[str] = set()
    creators: set[ast.alias] = set()
    found: set[tuple[str, int]] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == unit:
                    aliases.add(alias.asname or unit)
                    creators.add(alias)
        elif isinstance(node, ast.ImportFrom):
            target = _from_target(node, package)
            for alias in node.names:
                if target == unit and alias.name != "*":
                    found.add((alias.name, node.lineno))
                elif target == parent and alias.name == leaf:
                    aliases.add(alias.asname or leaf)
                    creators.add(alias)
    attributes = _Attributes(aliases, frozenset(creators))
    attributes.visit(tree)
    found |= attributes.found
    return sorted(
        (
            (name, line)
            for name, line in found
            if not (name.startswith("__") and name.endswith("__"))
        ),
        key=lambda pair: (pair[1], pair[0]),
    )


def defined_evaluations(root: Path | str, unit: Unit) -> dict[str, tuple[str, int]]:
    """The evaluations a unit defines, by name, with the file and the line of each.

    This is the one definition of "an evaluation the unit defines": ``check`` (``EVAL03``,
    ``COMPACT05``) and ``measures`` (coverage) both read it. An evaluation is a top-level
    ``test*`` function or a ``test*`` method of a top-level ``Test*`` class (named
    ``Class::name``) in one of the unit's evaluation files. A file that does not exist,
    cannot be read or does not parse defines nothing, and a name that two files define
    belongs to the first of them in the order of `unit.evaluations`. The files are read,
    never run.

    Args:
        root: Repository root.
        unit: The unit whose ``evaluations`` files are read.

    Returns:
        dict[str, tuple[str, int]]: Evaluation name to ``(file as written in the record,
            1-based line of the definition)``, in the order of the files.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import load_spec, make_sample_repo
        from babregen.scan import defined_evaluations

        with TemporaryDirectory() as tmp:
            root = make_sample_repo(Path(tmp) / "demo")
            unit = load_spec(root).units["samplepkg.core.calc"]
            print(defined_evaluations(root, unit))
        ```
    """
    found: dict[str, tuple[str, int]] = {}
    for rel in unit.evaluations:
        path = Path(root) / rel
        tree = parse_file(path) if path.is_file() else None
        if tree is not None:
            for name, line in evaluation_lines(tree).items():
                found.setdefault(name, (rel, line))
    return found


def _python_files(root: Path, scan_dirs: Iterable[str]) -> list[Path]:
    """Python files below the scan directories, skipping caches and virtualenvs."""
    files: list[Path] = []
    for name in scan_dirs:
        base = root / name
        if base.is_dir():
            files.extend(
                p
                for p in base.rglob("*.py")
                if "__pycache__" not in p.parts and ".venv" not in p.parts
            )
    return sorted(files)


def _reexports(src_root: Path, unit: str, public: Iterable[str]) -> dict[str, set[str]]:
    """Packages whose ``__init__.py`` re-exports public names of `unit`, with those names.

    A package re-exports a name when its ``__init__.py`` imports it from the unit or from a
    package that re-exports it. The search runs until no package gains a name, so it
    follows any number of packages. It ends for a cycle of re-exports, because the sets
    of names only grow and are bounded by `public`, and a cycle that never reaches the
    unit re-exports nothing.
    """
    wanted = set(public)
    found: dict[str, set[str]] = {}
    if not wanted or not src_root.is_dir():
        return found
    imports: dict[str, list[tuple[str, tuple[str, ...]]]] = {}
    for path in sorted(src_root.rglob("__init__.py")):
        tree = parse_file(path)
        if tree is not None:
            package = module_name(path, src_root)
            imports[package] = imports_of(tree, package, True)
    changed = True
    while changed:
        changed = False
        for package, pairs in imports.items():
            for target, names in pairs:
                source = wanted if target == unit else found.get(target, set())
                gained = (source & set(names)) - found.get(package, set())
                if gained:
                    found.setdefault(package, set()).update(gained)
                    changed = True
    return found


def find_importers(
    root: Path | str,
    unit: str,
    public: Iterable[str] = (),
    *,
    source_dir: str = "src",
    scan_dirs: Iterable[str] = ("src", "tests", "scripts"),
    doc_globs: Iterable[str] = (),
) -> list[str]:
    """Every file below `root` that depends on the module `unit`.

    Python files under `scan_dirs` count when an import statement names the module, or
    imports one of its `public` names through a package that re-exports it
    (``from samplepkg.core import add``), also when that package re-exports it from
    another package that re-exports it, through any number of packages (a cycle of
    re-exports ends the search). Documents matched by
    `doc_globs` count when their text names the module, imports its leaf from the parent
    package or imports a re-exported public name. Attribute access through an imported
    package (``samplepkg.core.add``) is not detected.

    Args:
        root: Repository root.
        unit: Dotted module name.
        public: Public names of the unit, used to follow package re-exports.
        source_dir: Directory (relative to `root`) that holds the package.
        scan_dirs: Directories whose Python files are scanned.
        doc_globs: Glob patterns of documents whose text is scanned.

    Returns:
        list[str]: Repository-relative paths, Python files first, excluding the unit's
            own file.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import find_importers, make_sample_repo

        with TemporaryDirectory() as tmp:
            root = make_sample_repo(Path(tmp) / "demo")
            hits = find_importers(
                root, "samplepkg.core.calc", ["add"], doc_globs=["docs/*.qmd"]
            )
            print(hits)
        ```
    """
    root = Path(root)
    src_root = root / source_dir
    reexports = _reexports(src_root, unit, public)
    hits: list[str] = []
    for path in _python_files(root, scan_dirs):
        tree = parse_file(path)
        if tree is None:
            continue
        in_src = src_root in path.parents
        module = module_name(path, src_root) if in_src else path.stem
        if in_src and module == unit:
            continue
        pairs = imports_of(tree, module, path.name == "__init__.py")
        via_package = any(
            t in reexports and reexports[t] & set(n) for t, n in pairs if module != t
        )
        if _references(pairs, unit) or via_package:
            hits.append(path.relative_to(root).as_posix())
    parent, _, leaf = unit.rpartition(".")
    alternatives = [
        rf"{re.escape(unit)}\b",
        rf"from\s+{re.escape(parent)}\s+import\s+[^\n]*\b{re.escape(leaf)}\b",
    ]
    for package, names in reexports.items():
        names_re = "|".join(re.escape(n) for n in sorted(names))
        alternatives.append(
            rf"from\s+{re.escape(package)}\s+import\s+[^\n]*\b(?:{names_re})\b"
        )
    pattern = re.compile("|".join(alternatives))
    documents = sorted(
        {p for pattern_ in doc_globs for p in root.glob(pattern_) if p.is_file()}
    )
    for path in documents:
        if (
            "_site" in path.parts
            or "_freeze" in path.parts
            or "reference" in path.parts
        ):
            continue
        if pattern.search(path.read_text(encoding="utf-8", errors="replace")):
            hits.append(path.relative_to(root).as_posix())
    return hits


def spec_importers(spec: RegenSpec, unit: Unit) -> list[str]:
    """`find_importers` with the scan settings of the spec's architecture."""
    arch = spec.architecture
    return find_importers(
        spec.root,
        unit.name,
        unit.public,
        source_dir=arch.source_dir,
        scan_dirs=arch.scan_dirs,
        doc_globs=arch.doc_globs,
    )
