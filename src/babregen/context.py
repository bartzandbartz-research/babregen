# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The regeneration bundle of one unit: everything a generator needs, no bodies.

The bundle is deterministic Markdown, joined from parts that each come from one node of
the record graph (`bundle_parts`). There are two bundles (`BUNDLES`): the full one, with
all records of the unit, and the contract bundle, with signatures and docstrings only,
which says what a generator does without the other records. A run records the SHA-256 of the bundle as
``bundle_sha256`` and the SHA-256 of every part in its table ``[nodes]``.
"""

from __future__ import annotations

import ast
import copy
from collections import Counter
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from pathlib import Path

from babregen.scan import is_literal, public_names
from babregen.spec import (
    PACES,
    Decision,
    RegenSpec,
    SpecError,
    Unit,
    module_path,
    resolve_unit,
)

__all__ = [
    "BEFORE",
    "BUNDLES",
    "Part",
    "build_context",
    "bundle_parts",
    "bundle_section",
    "decision_lines",
    "public_contract",
]


_ELLIPSIS = ast.Constant(Ellipsis)

BUNDLES = ("full", "contract")

BEFORE = "before"
"""The name of the full bundle of an earlier commit, the second bundle of a follow-up
study: `babregen.judge.base_inputs` builds it as the full bundle of the commit it reads."""
"""The bundles of a unit: all its records, or the signatures and docstrings of the unit
and of what it may import."""


def _parse(spec: RegenSpec, rel: str) -> ast.Module:
    """The syntax tree of a file of the repository.

    Raises:
        SyntaxError: If the file does not parse; the message is ``<file>:<line>: <reason>``.
    """
    path = spec.root / rel
    try:
        return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    except SyntaxError as exc:
        raise SyntaxError(f"{rel}:{exc.lineno}: {exc.msg}") from None
    except UnicodeDecodeError as exc:
        raise SyntaxError(f"{rel}: not valid UTF-8 ({exc.reason})") from None


def _is_docstring(node: ast.stmt) -> bool:
    return (
        isinstance(node, ast.Expr)
        and isinstance(node.value, ast.Constant)
        and isinstance(node.value.value, str)
    )


def _without_value(node: ast.Assign | ast.AnnAssign) -> ast.stmt | None:
    """The assignment with its value replaced by ``...``, or None for a target that is no name.

    The targets and the annotation are the contract; the value is implementation, and
    so is a target such as ``registry[key]`` or ``self.x``, which holds an expression.
    """
    if isinstance(node, ast.Assign):
        if not all(isinstance(t, ast.Name) for t in node.targets):
            return None
        return ast.copy_location(ast.Assign(node.targets, _ELLIPSIS), node)
    if not isinstance(node.target, ast.Name):
        return None
    value = None if node.value is None else _ELLIPSIS
    return ast.copy_location(
        ast.AnnAssign(node.target, node.annotation, value, node.simple), node
    )


def _contract_stub(node: ast.AST) -> ast.AST:
    """Copy of a def or class with every body reduced to its docstring and ``...``.

    In a class, an assignment to plain names keeps its targets and annotation and its
    value becomes ``...``: an expression survives in the stub only in the signature
    (parameters, annotations, defaults, decorators, bases) and in docstrings.
    """
    node = copy.deepcopy(node)

    def strip(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        doc = ast.get_docstring(fn, clean=False)
        body: list[ast.stmt] = [ast.Expr(ast.Constant(doc))] if doc else []
        fn.body = body + [ast.Expr(_ELLIPSIS)]

    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        strip(node)
    elif isinstance(node, ast.ClassDef):
        kept: list[ast.stmt] = []
        for index, child in enumerate(node.body):
            if index == 0 and _is_docstring(child):
                kept.append(child)
            elif isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if (
                    not child.name.startswith("_")
                    or child.name == "__init__"
                    or child.name.startswith("__")
                ):
                    strip(child)
                    kept.append(child)
            elif isinstance(child, (ast.AnnAssign, ast.Assign)):
                stub = _without_value(child)
                if stub is not None:
                    kept.append(stub)
        node.body = kept or [ast.Expr(_ELLIPSIS)]
    return node


def _bound(node: ast.stmt) -> list[str]:
    """The plain names that a top-level assignment, augmented assignment or alias binds."""
    if isinstance(node, ast.Assign):
        return [t.id for t in node.targets if isinstance(t, ast.Name)]
    if isinstance(node, (ast.AnnAssign, ast.AugAssign)) and isinstance(
        node.target, ast.Name
    ):
        return [node.target.id]
    if isinstance(node, ast.TypeAlias):
        return [node.name.id]
    return []


def _assigned_stub(
    node: ast.stmt, names: Collection[str], many: Collection[str]
) -> ast.stmt | None:
    """Stub of a top-level assignment that binds a name of `names`, else None.

    Only the targets in `names` are shown. A name of `many` is bound more than once, and
    an augmented assignment has no value of its own: both give ``NAME = ...``. Otherwise
    the value stays when it is a literal (the name is declared public, so its value is
    contract) and is ``...`` when it is not; an annotation without a value stays without
    one, and a type alias stays as written.
    """
    bound = [n for n in _bound(node) if n in names]
    if not bound:
        return None
    if isinstance(node, ast.AugAssign) or any(n in many for n in bound):
        targets: list[ast.expr] = [ast.Name(n, ast.Store()) for n in bound]
        return ast.copy_location(ast.Assign(targets, _ELLIPSIS), node)
    if isinstance(node, ast.TypeAlias):
        return node
    if isinstance(node, ast.AnnAssign):
        keep = node.value is None or is_literal(node.value)
        value = node.value if keep else _ELLIPSIS
        return ast.copy_location(
            ast.AnnAssign(node.target, node.annotation, value, node.simple), node
        )
    assert isinstance(node, ast.Assign)  # `bound` is empty for any other statement
    value = node.value if is_literal(node.value) else _ELLIPSIS
    return ast.copy_location(
        ast.Assign(
            [t for t in node.targets if isinstance(t, ast.Name) and t.id in names],
            value,
        ),
        node,
    )


def _stubs(tree: ast.Module, names: Collection[str]) -> list[tuple[str, bool]]:
    """The contract stubs of the top-level names `names` of a module, in module order.

    Each stub is ``(source, is_assignment)``: a def or class (reduced by `_contract_stub`)
    or an assignment that binds one of the names (`_assigned_stub`). A name has at most
    one assignment stub, at its first binding, and none when a def or class binds it.
    """
    body = tree.body
    wanted = set(names) - {
        n.name
        for n in body
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
    }
    count = Counter(n for node in body for n in _bound(node) if n in wanted)
    many = {n for n, c in count.items() if c > 1}
    blocks: list[tuple[str, bool]] = []
    for node in body:
        if (
            isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
            and node.name in names
        ):
            blocks.append((ast.unparse(_contract_stub(node)), False))
        elif (stub := _assigned_stub(node, wanted, many)) is not None:
            blocks.append((ast.unparse(stub), True))
            wanted.difference_update(_bound(node))
    return blocks


def _join(blocks: list[tuple[str, bool]]) -> str:
    """Join stubs: assignments that follow each other by a newline, all else by two blank lines."""
    text = ""
    previous = False
    for index, (source, assigned) in enumerate(blocks):
        if index:
            text += "\n" if assigned and previous else "\n\n\n"
        text += source
        previous = assigned
    return text + "\n"


def _locate_entry(spec: RegenSpec, entry: str) -> tuple[Path, str, str | None]:
    """The file, the module and the name (or ``None``) that a ``depends_on`` entry denotes."""
    arch = spec.architecture

    def module_file(name: str) -> Path | None:
        path = spec.root / module_path(spec.root, arch.source_dir, arch.package, name)
        return path if path.is_file() else None

    path, module, name = module_file(entry), entry, None
    if path is None and "." in entry:
        module, _, name = entry.rpartition(".")
        path = module_file(module)
        if path is None:
            raise FileNotFoundError(
                f"depends_on entry '{entry}': module '{entry}' does not exist, "
                f"and neither does module '{module}'"
            )
    if path is None:
        raise FileNotFoundError(
            f"depends_on entry '{entry}': module '{entry}' does not exist"
        )
    return path, module, name


def _import_phrase(spec: RegenSpec, entries: Sequence[str]) -> str:
    """What the unit may import, as the bundle says it: modules and names apart.

    A whole-module entry is its dotted name (``babregen.spec``). The entries that name
    a definition of one module are one item ``from <module>: <name>, <name>``, set at the
    place of the first of them. Items are separated by ``; ``, so that a dotted name is
    never read as a module that holds a package or a definition.
    """
    groups: dict[str, list[str]] = {}  # module -> names, in order of first appearance
    items: list[tuple[str, bool]] = []  # (module, whether it is a group of names)
    for entry in dict.fromkeys(entries):
        _, module, name = _locate_entry(spec, entry)
        if name is None:
            items.append((module, False))
            continue
        if module not in groups:
            groups[module] = []
            items.append((module, True))
        groups[module].append(name)
    phrase = [
        f"from {module}: {', '.join(groups[module])}" if grouped else module
        for module, grouped in items
    ]
    return "; ".join(phrase) or "nothing inside the package"


def dependency_stubs(spec: RegenSpec, entry: str) -> list[tuple[str, bool]]:
    """The contract stubs of one ``depends_on`` entry.

    A ``module.name`` entry gives the one name; a module that is a unit gives its
    ``public``; any other module or package gives its ``__all__`` or else its public
    top-level functions and classes. The module docstring is not part of it.

    Raises:
        FileNotFoundError: If the entry names no module of the package; the message says
            that the module does not exist.
        SyntaxError: If the module does not parse.
        SpecError: If a ``module.name`` entry names something the module does not define;
            ``check`` reports both errors as ``COMPILE08``.
    """
    path, module, name = _locate_entry(spec, entry)
    tree = _parse(spec, path.relative_to(spec.root).as_posix())
    if name is not None:
        names = {name}
    elif entry in spec.units:
        names = set(spec.units[entry].public)
    else:
        names = set(public_names(tree))
    blocks = _stubs(tree, names)
    if name is not None and not blocks:
        raise SpecError(
            f"depends_on entry '{entry}': no module '{entry}' exists, and "
            f"'{module}' defines no top-level '{name}'"
        )
    return blocks


def public_contract(spec: RegenSpec, name: str) -> str:
    """The public contract of a unit: module docstring, signatures and docstrings, no bodies.

    Every expression other than a parameter, an annotation, a default value, a decorator,
    a base class or a docstring is replaced by ``...``; a class-level assignment keeps its
    targets and annotation and has ``...`` for its value. A name of ``public`` that a
    top-level assignment binds is shown as ``NAME = <value>`` when the value is a literal
    (``ast.literal_eval`` accepts it) and as ``NAME = ...`` otherwise, with its annotation;
    that value is contract because the name is declared public. A name has one stub or
    none: a name that is bound more than once is ``NAME = ...`` at its first binding, a
    type alias is shown as written, and a name that only an import or a statement inside
    ``if`` or ``try`` binds has no stub.

    Args:
        spec: The loaded spec.
        name: Dotted module name, or its unique suffix.

    Returns:
        str: Python source of the contract stubs.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import load_spec, make_sample_repo, public_contract

        with TemporaryDirectory() as tmp:
            spec = load_spec(make_sample_repo(Path(tmp) / "demo"))
            print(public_contract(spec, "core.calc"))
        ```
    """
    unit = resolve_unit(spec, name)
    tree = _parse(spec, unit.path)
    blocks: list[tuple[str, bool]] = []
    doc = ast.get_docstring(tree, clean=False)
    if doc:
        blocks.append((f'"""{doc}"""', False))
    blocks += _stubs(tree, unit.public)
    return _join(blocks)


def decision_lines(decision: Decision) -> list[str]:
    """One decision record as the lines of the bundle: heading, fields, a blank line.

    Args:
        decision: The decision record.

    Returns:
        list[str]: The lines, without line ends.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import load_spec, make_sample_repo
        from babregen.context import decision_lines

        with TemporaryDirectory() as tmp:
            spec = load_spec(make_sample_repo(Path(tmp) / "demo"))
            for key in sorted(spec.decisions)[:1]:
                print(decision_lines(spec.decisions[key])[0])
        ```
    """
    lines = [f"### {decision.id}: {decision.title}", ""]
    lines.append(
        f"- status: {decision.status}, date {decision.date.isoformat()}, approved by {decision.approved_by}"
    )
    lines.append(f"- driver: {decision.driver}")
    lines.append(f"- decision: {decision.decision}")
    for alt in decision.alternatives:
        lines.append(f"- rejected: {alt.option} ({alt.rejected_because})")
    for ref in decision.evidence:
        lines.append(f"- evidence: {ref}")
    for assumption in decision.assumes:
        lines.append(f"- assumes: {assumption}")
    return lines + [""]


@dataclass(frozen=True)
class Part:
    """A run of lines of the bundle that comes from one node of the record graph.

    Attributes:
        node: The id of the node, ``<kind>:<name>``, or ``""`` for the headings between
            the nodes.
        lines: The lines, without line ends.

    Examples:
        ```{python}
        from babregen.context import Part

        part = Part("conventions", ("- convention: be nice",))
        print(part.node, len(part.lines))
        ```
    """

    node: str
    lines: tuple[str, ...]


def _contract_parts(spec: RegenSpec, unit: Unit) -> list[Part]:
    """The public contract of a unit and the contracts of its dependencies."""
    parts: list[Part] = []

    def add(node: str, lines: list[str]) -> None:
        parts.append(Part(node, tuple(lines)))

    add(
        "",
        ["## Public contract (signatures and docstrings, no bodies)", "", "```python"],
    )
    add(f"contract:{unit.name}", [public_contract(spec, unit.name).rstrip()])
    add("", ["```", ""])
    if unit.depends_on:
        add("", ["## Contracts of dependencies", ""])
        for entry in dict.fromkeys(unit.depends_on):
            _, module, leaf = _locate_entry(spec, entry)
            lines = [f"### {entry if leaf is None else f'{leaf} (from {module})'}", ""]
            stubs = dependency_stubs(spec, entry)
            if stubs:
                lines += ["```python", _join(stubs).rstrip(), "```", ""]
            else:
                lines += ["No public name.", ""]
            add(f"dependency:{entry}", lines)
    return parts


def bundle_parts(spec: RegenSpec, name: str, variant: str = "full") -> list[Part]:
    """The bundle of one unit as parts, each from one node of the record graph.

    The lines of all parts, joined by line ends, are the bundle: `build_context` joins
    them and adds nothing. The nodes are ``unit`` (title, task and purpose), ``pace``,
    ``allowed``, ``imports``, ``conventions``, ``open-choices``, one ``intent`` for each
    intent item, one ``decision`` for each decision that an intent item cites, ``contract``,
    one ``dependency`` for each entry of ``depends_on``, one ``evaluation`` for each
    evaluation file, and ``consumers``. A node that several units share has the same id
    and the same lines in each of them.

    The ``contract`` bundle is the title with its own task, then the parts ``contract``
    and ``dependency`` of the full bundle with their headings, and nothing else.

    Args:
        spec: The loaded spec.
        name: Dotted module name, or its unique suffix.
        variant: One of `BUNDLES`.

    Returns:
        list[Part]: The parts in the order of the bundle.

    Raises:
        ValueError: If `variant` is not one of `BUNDLES`.
        FileNotFoundError: If an evaluation file or a module of ``depends_on`` does not exist.
        SyntaxError: If the module or a dependency does not parse.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import load_spec, make_sample_repo
        from babregen.context import bundle_parts

        with TemporaryDirectory() as tmp:
            spec = load_spec(make_sample_repo(Path(tmp) / "demo"))
            print([part.node for part in bundle_parts(spec, "core.calc") if part.node])
        ```
    """
    if variant not in BUNDLES:
        raise ValueError(f"bundle {variant!r} is not one of {', '.join(BUNDLES)}")
    unit = resolve_unit(spec, name)
    if variant == "contract":
        title = Part(
            "",
            (
                f"# Regeneration bundle: {unit.name}",
                "",
                (
                    f"Write `{unit.path}` from scratch. Keep every public name and "
                    "signature of the contract below. Import only the standard library "
                    "and the modules whose contracts are shown."
                ),
                "",
            ),
        )
        return [title, *_contract_parts(spec, unit)]
    arch = spec.architecture
    sub = unit.name.split(".")[1] if unit.name.count(".") else "__init__"
    if not unit.pace:
        pace_line = "Pace: none declared."
    elif unit.pace not in PACES:
        pace_line = f"Pace: {unit.pace} (not a valid pace)."
    else:
        pace_line = f"Pace: {unit.pace} ({arch.pace_policy.get(unit.pace, '')})."
    parts: list[Part] = []

    def add(node: str, lines: list[str]) -> None:
        parts.append(Part(node, tuple(lines)))

    add(
        f"unit:{unit.name}",
        [
            f"# Regeneration bundle: {unit.name}",
            "",
            (
                f"Write `{unit.path}` from scratch. You do not get the current implementation. "
                "Keep every public name and signature of the contract below, satisfy every "
                "intent item, and import nothing outside `depends_on`."
            ),
            "",
            "## Purpose",
            "",
            unit.summary,
            "",
        ],
    )
    add(f"pace:{unit.pace or 'none'}", [pace_line, ""])
    add("", ["## Architecture (compilation target)", ""])
    add(
        f"allowed:{sub}",
        [
            f"- `allowed`, what `{sub}` may import: {', '.join(arch.allowed.get(sub, ())) or 'nothing inside the package'}"
        ],
    )
    add(
        f"imports:{unit.name}",
        [
            f"- `depends_on`, what this unit may import: {_import_phrase(spec, unit.depends_on)}"
        ],
    )
    if arch.conventions:
        add("conventions", [f"- convention: {c}" for c in arch.conventions])
    if arch.open_choices:
        add("open-choices", [f"- open choice: {c}" for c in arch.open_choices])
    add("", ["", "## Intent", ""])
    for item in unit.intent:
        lines = [
            f"### {item.id}",
            "",
            f"- scope: {item.scope}",
            f"- invariant: {item.invariant}",
            f"- reason: {item.reason}",
            f"- evaluations: {', '.join(item.evaluations)}",
        ]
        if item.decisions:
            lines.append(f"- decisions: {', '.join(item.decisions)}")
        add(f"intent:{unit.name}#{item.id}", lines + [""])
    decisions = sorted({d for item in unit.intent for d in item.decisions})
    if decisions:
        add("", ["## Provenance", ""])
        for key in decisions:
            if key in spec.decisions:
                add(f"decision:{key}", decision_lines(spec.decisions[key]))
    parts += _contract_parts(spec, unit)
    add("", ["## Durable evaluations", ""])
    for rel in unit.evaluations:
        path = spec.root / rel
        if not path.is_file():
            raise FileNotFoundError(
                f"unit {unit.name}: evaluation file {rel} does not exist"
            )
        add(
            f"evaluation:{rel}",
            [
                f"`{rel}`",
                "",
                "```python",
                path.read_text(encoding="utf-8").rstrip(),
                "```",
                "",
            ],
        )
    add("", ["## Consumers (must keep working)", ""])
    if unit.consumers:
        add(
            f"consumers:{unit.name}",
            [f"- `{c.ref}` ({c.kind}): {c.note}" for c in unit.consumers],
        )
    return parts


def build_context(spec: RegenSpec, name: str, variant: str = "full") -> str:
    """The regeneration bundle of one unit, as Markdown.

    The bundle is everything a generator needs and nothing it must not copy: the
    architecture (allowed dependencies, conventions, open choices), the unit's purpose
    with its pace and the policy of that pace, its intent, the decisions behind it, the
    public contract without implementation bodies, the contracts of the modules it may
    import (``depends_on``), the source of its durable evaluations and the list of its
    consumers. Whether a regenerated file is accepted is decided by the rule ``accept/2``,
    `babregen.judge.accept`, and by nothing else.

    With `variant` ``contract`` the bundle holds the public contract and the contracts of
    the dependencies only (`bundle_parts`).

    Args:
        spec: The loaded spec.
        name: Dotted module name, or its unique suffix.
        variant: One of `BUNDLES`.

    Returns:
        str: The Markdown bundle.

    Raises:
        ValueError: If `variant` is not one of `BUNDLES`.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import build_context, load_spec, make_sample_repo

        with TemporaryDirectory() as tmp:
            spec = load_spec(make_sample_repo(Path(tmp) / "demo"))
            bundle = build_context(spec, "core.calc")
            print(bundle.splitlines()[0])
            print("def add(a: int, b: int) -> int:" in bundle, "return a + b" in bundle)
            print("## Intent" in build_context(spec, "core.calc", "contract"))
        ```
    """
    parts = bundle_parts(spec, name, variant)
    lines = [line for part in parts for line in part.lines]
    return "\n".join(lines) + "\n"


def bundle_section(bundle: str, heading: str) -> str:
    """One section of a regeneration bundle: its heading line and the lines below it.

    A section begins with the first line that starts with `heading` and ends before the
    next heading line of the bundle, a line that starts with ``## `` or ``### ``. The
    section ``## Intent`` is therefore the heading and the text before the first intent
    item, and ``### <id>`` is one intent item or one decision.

    Args:
        bundle: The bundle, as `build_context` returns it.
        heading: The beginning of the heading line, with its number signs.

    Returns:
        str: The lines of the section, each with its line break.

    Raises:
        ValueError: If no line of the bundle starts with `heading`.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import build_context, load_spec, make_sample_repo
        from babregen.context import bundle_section

        with TemporaryDirectory() as tmp:
            spec = load_spec(make_sample_repo(Path(tmp) / "demo"))
            bundle = build_context(spec, "samplepkg.core.calc")
            print(bundle_section(bundle, "## Public contract").splitlines()[0])
        ```
    """
    lines = bundle.splitlines(keepends=True)
    first = next((n for n, line in enumerate(lines) if line.startswith(heading)), None)
    if first is None:
        raise ValueError(f"the bundle has no heading that starts with {heading!r}")
    last = next(
        (
            n
            for n in range(first + 1, len(lines))
            if lines[n].startswith(("## ", "### "))
        ),
        len(lines),
    )
    return "".join(lines[first:last])
