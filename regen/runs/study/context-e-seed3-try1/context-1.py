# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The regeneration bundle of one unit: everything a generator needs, no bodies.

The bundle is deterministic Markdown. Archived runs record its SHA-256 as
``bundle_sha256``, so its bytes are a stability contract.
"""

from __future__ import annotations

import ast
import dataclasses
import hashlib
import re
from datetime import date
from pathlib import Path
from typing import Iterable

from babregen.scan import is_literal, public_names
from babregen.spec import (
    Architecture,
    Consumer,
    Decision,
    IntentItem,
    RegenSpec,
    SpecError,
    Unit,
)


def _render_value(node: ast.expr | None) -> str:
    """Render a value node for a public assignment stub.

    If the node is None (annotation only), returns '...'.
    If ast.literal_eval accepts it, returns the unparsed node.
    Otherwise returns '...'.
    """
    if node is None:
        return "..."
    try:
        ast.literal_eval(node)
        return ast.unparse(node)
    except (ValueError, TypeError):
        return "..."


def _is_public_name_binding(stmt: ast.stmt) -> tuple[list[str], ast.expr | None] | None:
    """Check if a statement is a top-level public assignment.

    Returns (targets, value) for simple assignments or type aliases.
    Returns None for augmented assignments, imports, or complex targets.
    """
    if isinstance(stmt, ast.AnnAssign):
        # Annotation assignment: NAME: T = value or NAME: T
        if isinstance(stmt.target, ast.Name):
            return [stmt.target.id], stmt.value
        return None

    if isinstance(stmt, ast.Assign):
        # Simple assignment: NAME = value or A = B = value
        targets = []
        for t in stmt.targets:
            if isinstance(t, ast.Name):
                targets.append(t.id)
            else:
                # Complex target like a, b = 1 or d[k] = 1
                return None
        if not targets:
            return None
        return targets, stmt.value

    if isinstance(stmt, ast.TypeAlias):
        # type NAME = value
        return [stmt.name.id], stmt.value

    return None


def _render_class_stub(cls: ast.ClassDef, public_names_set: set[str]) -> str:
    """Render a class stub with no body text.

    Keeps docstring, public methods (no leading underscore), dunder methods,
    and class-level assignments to plain names. Class-level values become '...'.
    """
    lines: list[str] = []
    if cls.docstring:
        doc = ast.unparse(cls)
        # Extract just the class definition and docstring, then replace body with ...
        pass

    # Build signature line
    base_str = ""
    if cls.bases:
        bases = ", ".join(ast.unparse(b) for b in cls.bases)
        base_str = f"({bases})"

    lines.append(f"class {cls.name}{base_str}:")
    if cls.docstring:
        lines.append(f'    """{cls.docstring}"""')

    # Process class-level assignments and methods
    has_content = False

    for node in cls.body:
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
            # Late string or other expression: dropped
            continue

        if isinstance(node, ast.FunctionDef) or isinstance(node, ast.AsyncFunctionDef):
            # Public method (no leading underscore) or dunder
            if node.name.startswith("_") and not node.name.startswith("__"):
                continue  # Private method

            # Render signature with ... body
            args = _render_args(node.args)
            returns = ""
            if node.returns:
                returns = f" -> {ast.unparse(node.returns)}"
            lines.append(f"    def {node.name}{args}{returns}:")
            if node.docstring:
                lines.append(f'        """{node.docstring}"""')
            lines.append("        ...")
            has_content = True

        elif isinstance(node, ast.AnnAssign):
            if isinstance(node.target, ast.Name):
                target = node.target.id
                # Keep annotation, value becomes ...
                ann_str = ast.unparse(node.annotation)
                lines.append(f"    {target}: {ann_str} = ...")
                has_content = True

        elif isinstance(node, ast.Assign):
            targets_ok = []
            for t in node.targets:
                if isinstance(t, ast.Name):
                    targets_ok.append(t.id)
            if targets_ok:
                # Chain of names or single name: value becomes ...
                target_str = " = ".join(targets_ok)
                lines.append(f"    {target_str} = ...")
                has_content = True

        elif isinstance(node, ast.ClassDef):
            # Nested class: dropped entirely (CTX-1)
            pass

        elif isinstance(node, ast.If):
            # Assignments inside if: dropped (CTX-1)
            pass

        elif isinstance(node, ast.AugAssign):
            # Augmented assignment: dropped (value not literal)
            pass

    if cls.docstring and not has_content:
        # Ensure class is not empty in output if it had docstring
        pass

    return "\n".join(lines)


def _render_args(args: ast.arguments) -> str:
    """Render function arguments as a string."""
    parts = []

    # Positional args
    for i, arg in enumerate(args.posonlyargs):
        s = arg.arg
        if arg.annotation:
            s += f": {ast.unparse(arg.annotation)}"
        parts.append(s)

    for i, arg in enumerate(args.args):
        s = arg.arg
        if arg.annotation:
            s += f": {ast.unparse(arg.annotation)}"
        parts.append(s)

    # *args
    if args.vararg:
        s = f"*{args.vararg.arg}"
        if args.vararg.annotation:
            s += f": {ast.unparse(args.vararg.annotation)}"
        parts.append(s)

    # Keyword-only args
    if args.kwonlyargs:
        parts.append("*")

    for i, arg in enumerate(args.kwonlyargs):
        s = arg.arg
        if arg.annotation:
            s += f": {ast.unparse(arg.annotation)}"
        parts.append(s)

    # **kwargs
    if args.kwarg:
        s = f"**{args.kwarg.arg}"
        if args.kwarg.annotation:
            s += f": {ast.unparse(args.kwarg.annotation)}"
        parts.append(s)

    return f"({', '.join(parts)})"


def _render_function_stub(func: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    """Render a function stub with no body text."""
    is_async = isinstance(func, ast.AsyncFunctionDef)
    prefix = "async " if is_async else ""

    bases_str = ""
    # Decorators
    decs = []
    for d in func.decorator_list:
        decs.append(ast.unparse(d))

    args_str = _render_args(func.args)
    returns = ""
    if func.returns:
        returns = f" -> {ast.unparse(func.returns)}"

    lines = []
    for d in decs:
        lines.append(f"@{d}")

    if is_async:
        lines.append(f"async def {func.name}{args_str}{returns}:")
    else:
        lines.append(f"def {func.name}{args_str}{returns}:")

    if func.docstring:
        lines.append(f'    """{func.docstring}"""')

    lines.append("    ...")
    return "\n".join(lines)


def _render_public_assignment(name: str, value: ast.expr | None, annotation: ast.expr | None) -> str:
    """Render a public assignment stub.

    If value is literal, render NAME = <value>.
    Else render NAME = ... or NAME: T = ...
    """
    if value is not None:
        val_str = _render_value(value)
        if annotation:
            return f"{name}: {ast.unparse(annotation)} = {val_str}"
        return f"{name} = {val_str}"
    else:
        if annotation:
            return f"{name}: {ast.unparse(annotation)}"
        return f"{name} = ..."


def _render_module_stub(tree: ast.Module, public_set: set[str]) -> str:
    """Render the module stub: docstring, public assignments, defs, classes."""
    lines = []

    # Module docstring
    if tree.docstring:
        lines.append(f'"""{tree.docstring}"""')

    # Group for assignments, defs, classes
    current_block: list[str] = []
    has_pending = False

    def flush_block():
        nonlocal current_block, has_pending
        if current_block:
            lines.append("\n".join(current_block))
            current_block = []
            has_pending = False

    # Track processed names to handle rebindings
    processed_names: dict[str, bool] = {}  # name -> is_def_or_class

    for node in tree.body:
        if isinstance(node, ast.FunctionDef) or isinstance(node, ast.AsyncFunctionDef):
            flush_block()
            lines.append(_render_function_stub(node))
            processed_names[node.name] = True

        elif isinstance(node, ast.ClassDef):
            flush_block()
            lines.append(_render_class_stub(node, public_set))
            processed_names[node.name] = True

        elif isinstance(node, ast.Import) or isinstance(node, ast.ImportFrom):
            # Imports have no stub
            pass

        elif isinstance(node, (ast.AnnAssign, ast.Assign, ast.TypeAlias)):
            result = _is_public_name_binding(node)
            if result:
                targets, value = result
                for target in targets:
                    if target in public_set and not processed_names.get(target, False):
                        # Check for re-binding: if already seen as def/class or assigned before
                        if target in processed_names and processed_names[target]:
                            # Already a def/class or first assignment: skip if later
                            continue

                        if target in processed_names and isinstance(processed_names[target], bool):
                            # If already assigned, render as ... for subsequent ones?
                            # CTX-7: "A name that is bound more than once ... is shown once, at its first binding"
                            # So we only render the first occurrence.
                            pass
                        else:
                            ann = None
                            if isinstance(node, ast.AnnAssign):
                                ann = node.annotation
                            stub = _render_public_assignment(target, value, ann)
                            current_block.append(stub)
                            processed_names[target] = True  # Mark as seen

            elif isinstance(node, ast.AugAssign):
                # Augmented assignment: render as NAME = ... if public and first time?
                # CTX-7 says augmented assignment alone is NAME = ...
                if isinstance(node.target, ast.Name):
                    name = node.target.id
                    if name in public_set and not processed_names.get(name, False):
                        current_block.append(f"{name} = ...")
                        processed_names[name] = True

        elif isinstance(node, ast.Expr):
            # Late strings or other expressions: dropped
            pass

    if current_block:
        lines.append("\n".join(current_block))

    return "\n\n\n".join(lines)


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
    unit = spec.units.get(name)
    if not unit:
        # Try to find by suffix
        candidates = [u for u in spec.units if name == u or u.endswith("." + name)]
        if len(candidates) != 1:
            raise SpecError(
                f"unit '{name}' matches {len(candidates)} unit(s)",
                path=None,
                line=None,
            )
        unit = candidates[0]

    # Read the module source
    mod_path = spec.root / unit.path
    try:
        content = mod_path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        raise SyntaxError(f"{unit.path}: not valid UTF-8")

    try:
        tree = ast.parse(content, filename=str(mod_path))
    except SyntaxError as e:
        # Format error message like "path:line: msg"
        raise SyntaxError(f"{mod_path}:{e.lineno}: {e.msg}")

    public_set = set(unit.public)
    return _render_module_stub(tree, public_set)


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
    parts = entry.split(".")
    module_name = ".".join(parts)
    target_name = None

    # Check if it's a module.name entry (last part is the name)
    # But we need to distinguish: if the module exists, and last part is a name in it
    # Strategy: try to resolve as module first. If that fails, maybe it's module.name
    # Actually, the spec says: "module.name" where module is a module or package.
    # So we try to import the full string as a module? No, it's "module.name" meaning
    # definition 'name' in 'module'.

    # Determine if entry is "module.name" or just "module"
    # If it's a unit, treat as module -> public names
    # If it's not a unit, try to load the module

    is_module_name_entry = False
    if len(parts) > 1:
        # Could be module.name or just a deeply nested module name
        # We check if the prefix is a known unit or exists as module
        possible_module = ".".join(parts[:-1])
        target_name = parts[-1]

        # Check if possible_module is a unit
        is_unit = any(u.name == possible_module for u in spec.units.values())

        # Try to find the module
        mod_path = _find_module_path(spec, possible_module)
        if mod_path:
            is_module_name_entry = True

    if not is_module_name_entry and entry in spec.units:
        # Entry is a unit -> use its public names
        unit = spec.units[entry]
        mod_path = _find_module_path(spec, entry)
        if not mod_path:
            raise FileNotFoundError(f"module '{entry}' does not exist")

        tree = _parse_module(mod_path, entry)
        public_set = set(unit.public)
        stubs: list[tuple[str, bool]] = []

        # Render each public name
        processed = set()
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if node.name in public_set and node.name not in processed:
                    stubs.append((_render_function_stub(node), False))
                    processed.add(node.name)
            elif isinstance(node, ast.ClassDef):
                if node.name in public_set and node.name not in processed:
                    stubs.append((_render_class_stub(node, public_set), False))
                    processed.add(node.name)
            elif isinstance(node, (ast.AnnAssign, ast.Assign, ast.TypeAlias)):
                res = _is_public_name_binding(node)
                if res:
                    targets, value = res
                    for t in targets:
                        if t in public_set and t not in processed:
                            stub = _render_public_assignment(t, value, None)
                            if isinstance(node, ast.AnnAssign):
                                stub = _render_public_assignment(t, value, node.annotation)
                            stubs.append((stub, True))
                            processed.add(t)

        return stubs

    # Not a unit -> try to load as module
    mod_path = _find_module_path(spec, entry)
    if not mod_path:
        raise FileNotFoundError(f"module '{entry}' does not exist")

    tree = _parse_module(mod_path, entry)
    public_set = set(public_names(tree))

    if is_module_name_entry and target_name:
        # Render only that one name
        stubs: list[tuple[str, bool]] = []
        found = False
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if node.name == target_name:
                    stubs.append((_render_function_stub(node), False))
                    found = True
                    break
            elif isinstance(node, ast.ClassDef):
                if node.name == target_name:
                    stubs.append((_render_class_stub(node, public_set), False))
                    found = True
                    break
            elif isinstance(node, (ast.AnnAssign, ast.Assign, ast.TypeAlias)):
                res = _is_public_name_binding(node)
                if res:
                    targets, value = res
                    for t in targets:
                        if t == target_name:
                            ann = None
                            if isinstance(node, ast.AnnAssign):
                                ann = node.annotation
                            stubs.append((_render_public_assignment(t, value, ann), True))
                            found = True
                            break
            if found:
                break

        if not found:
            raise SpecError(
                f"no module '{entry}' exists, or it defines no top-level '{target_name}'",
                path=None,
                line=None,
            )
        return stubs

    # Module without specific name -> render all public names (like new-unit rule)
    stubs: list[tuple[str, bool]] = []
    processed = set()
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.name in public_set and node.name not in processed:
                stubs.append((_render_function_stub(node), False))
                processed.add(node.name)
        elif isinstance(node, ast.ClassDef):
            if node.name in public_set and node.name not in processed:
                stubs.append((_render_class_stub(node, public_set), False))
                processed.add(node.name)
        elif isinstance(node, (ast.AnnAssign, ast.Assign, ast.TypeAlias)):
            res = _is_public_name_binding(node)
            if res:
                targets, value = res
                for t in targets:
                    if t in public_set and t not in processed:
                        ann = None
                        if isinstance(node, ast.AnnAssign):
                            ann = node.annotation
                        stubs.append((_render_public_assignment(t, value, ann), True))
                        processed.add(t)

    return stubs


def _find_module_path(spec: RegenSpec, dotted_name: str) -> Path | None:
    """Find the path of a module given its dotted name."""
    # Check if it's a unit first (for units, path is derived from spec)
    for u in spec.units.values():
        if u.name == dotted_name:
            return spec.root / u.path

    # Try to construct path from package structure
    parts = dotted_name.split(".")
    source_dir = spec.architecture.source_dir.rstrip("/")

    # Check for __init__.py (package)
    pkg_path = spec.root / source_dir
    for part in parts:
        pkg_path = pkg_path / part

    # Check if it's a package (__init__.py)
    init_file = pkg_path / "__init__.py"
    if init_file.exists():
        return init_file

    # Check if it's a module (.py)
    mod_file = spec.root / source_dir
    for part in parts:
        mod_file = mod_file / part
    py_file = mod_file.with_suffix(".py")

    if py_file.exists():
        return py_file

    return None


def _parse_module(path: Path, entry_desc: str) -> ast.Module:
    """Parse a module file with proper error handling."""
    try:
        content = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        raise SyntaxError(f"{path}: not valid UTF-8")

    try:
        return ast.parse(content, filename=str(path))
    except SyntaxError as e:
        raise SyntaxError(f"{path}:{e.lineno}: {e.msg}")


def build_context(spec: RegenSpec, name: str) -> str:
    """The regeneration bundle of one unit, as Markdown.

    The bundle is everything a generator needs and nothing it must not copy: the
    architecture (allowed dependencies, conventions, open choices), the unit's purpose
    with its pace and the policy of that pace, its intent, the decisions behind it, the
    public contract without implementation bodies, the contracts of the modules it may
    import (``depends_on``), the source of its durable evaluations and the list of its
    consumers. Whether a regenerated file is accepted is decided by the rule ``accept/1``,
    `babregen.judge.accept`, and by nothing else.

    Args:
        spec: The loaded spec.
        name: Dotted module name, or its unique suffix.

    Returns:
        str: The Markdown bundle.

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
        ```
    """
    unit = spec.units.get(name)
    if not unit:
        # Try to find by suffix
        candidates = [u for u in spec.units if name == u.name or u.name.endswith("." + name)]
        if len(candidates) != 1:
            raise SpecError(
                f"unit '{name}' matches {len(candidates)} unit(s)",
                path=None,
                line=None,
            )
        unit = candidates[0]

    # Resolve pace policy
    pace = unit.pace
    if not pace:
        pace_line = "Pace: none declared."
    elif pace in spec.architecture.pace_policy:
        policy = spec.architecture.pace_policy[pace]
        pace_line = f"Pace: {pace} ({policy})."
    else:
        pace_line = f"Pace: {pace} (not a valid pace)."

    # Build sections
    lines = [f"# Regeneration bundle: {unit.name}", ""]

    # Purpose
    lines.append("## Purpose")
    lines.append("")
    lines.append(unit.summary)
    lines.append("")
    lines.append(pace_line)
    lines.append("")

    # Architecture
    lines.append("## Architecture (compilation target)")
    lines.append("")

    # Allowed imports for the unit's package
    pkg = spec.architecture.package
    allowed_for_pkg = spec.architecture.allowed.get(pkg, ())
    if not allowed_for_pkg:
        lines.append(f"- `{pkg}` may import from: nothing inside the package")
    else:
        lines.append(f"- `{pkg}` may import from: {', '.join(allowed_for_pkg)}")

    # What this unit may import
    deps = list(unit.depends_on)
    if not deps:
        lines.append("- this unit may import: nothing inside the package")
    else:
        # Group by module
        from collections import defaultdict
        module_names: dict[str, list[str]] = defaultdict(list)
        pure_modules: list[str] = []

        for dep in deps:
            parts = dep.split(".")
            if len(parts) > 1 and any(u.name == ".".join(parts[:-1]) for u in spec.units.values()):
                # Check if it's a unit or a known module with a name target
                mod = ".".join(parts[:-1])
                target = parts[-1]
                if any(u.name == mod for u in spec.units.values()):
                    module_names[mod].append(target)
                else:
                    # Try to see if it's a module.name pattern where module exists as file
                    mod_path = _find_module_path(spec, mod)
                    if mod_path:
                        module_names[mod].append(target)
                    else:
                        pure_modules.append(dep)
            elif len(parts) == 1 or not _find_module_path(spec, ".".join(parts[:-1])):
                pure_modules.append(dep)

        # Format the line
        items = []
        for mod in pure_modules:
            items.append(mod)

        # Sort module_names by first appearance order? The spec says "in the order of the record"
        # We need to track order. Let's reprocess in original order
        seen_mods: dict[str, list[str]] = {}
        for dep in deps:
            parts = dep.split(".")
            if len(parts) > 1 and any(u.name == ".".join(parts[:-1]) for u in spec.units.values()):
                mod = ".".join(parts[:-1])
                target = parts[-1]
                if mod not in seen_mods:
                    seen_mods[mod] = []
                seen_mods[mod].append(target)

        for mod in pure_modules:
            items.append(mod)

        # Add module.name entries
        for mod, targets in seen_mods.items():
            if len(targets) == 1:
                items.append(f"from {mod}: {targets[0]}")
            else:
                items.append(f"from {mod}: {', '.join(targets)}")

        lines.append(f"- this unit may import: {'; '.join(items)}")

    # Conventions
    for conv in spec.architecture.conventions:
        lines.append(f"- convention: {conv}")

    # Open choices
    for choice in spec.architecture.open_choices:
        lines.append(f"- open choice: {choice}")

    lines.append("")

    # Intent
    lines.append("## Intent")
    lines.append("")
    for item in unit.intent:
        lines.append(f"### {item.id}")
        lines.append("")
        lines.append(f"- scope: {item.scope}")
        lines.append(f"- invariant: {item.invariant}")
        lines.append(f"- reason: {item.reason}")
        if item.evaluations:
            lines.append(f"- checked by: {', '.join(item.evaluations)}")
        lines.append("")

    # Provenance (only if decisions cited)
    all_cited = set()
    for item in unit.intent:
        all_cited.update(item.decisions)

    if all_cited:
        lines.append("## Provenance")
        lines.append("")
        # Sort decisions by id
        cited_decisions = [spec.decisions[d] for d in sorted(all_cited) if d in spec.decisions]
        for dec in cited_decisions:
            lines.append(f"### {dec.id}: {dec.title}")
            lines.append("")
            status_str = f"{dec.status}, date {dec.date}, approved by {dec.approved_by}"
            lines.append(f"- status: {status_str}")
            lines.append(f"- driver: {dec.driver}")
            lines.append(f"- decision: {dec.decision}")

            # Rejected alternatives
            for alt in dec.alternatives:
                lines.append(f"- rejected: {alt.option} ({alt.rejected_because})")

            # Evidence
            for ev in dec.evidence:
                lines.append(f"- evidence: {ev}")

            # Assumes
            for assum in dec.assumes:
                lines.append(f"- assumes: {assum}")

            lines.append("")

    # Public contract
    lines.append("## Public contract (signatures and docstrings, no bodies)")
    lines.append("")
    try:
        contract = public_contract(spec, unit.name)
        lines.append("```python")
        lines.append(contract)
        lines.append("```")
    except (SyntaxError, FileNotFoundError):
        # This shouldn't happen for the unit itself in normal flow
        raise

    lines.append("")

    # Contracts of dependencies (if any)
    if unit.depends_on:
        lines.append("## Contracts of dependencies")
        lines.append("")

        seen_entries: set[str] = set()
        for entry in unit.depends_on:
            if entry in seen_entries:
                continue
            seen_entries.add(entry)

            # Determine header
            parts = entry.split(".")
            if len(parts) > 1:
                # Check if it's module.name pattern
                mod = ".".join(parts[:-1])
                target = parts[-1]
                # Is it a unit or known module?
                if any(u.name == mod for u in spec.units.values()):
                    header = f"### {target} (from {mod})"
                else:
                    mod_path = _find_module_path(spec, mod)
                    if mod_path:
                        header = f"### {target} (from {mod})"
                    else:
                        # Fallback: treat as module.name anyway?
                        header = f"### {target} (from {mod})"
            else:
                header = f"### {entry}"

            lines.append(header)
            lines.append("")

            try:
                stubs = dependency_stubs(spec, entry)
                if not stubs:
                    lines.append("No public name.")
                else:
                    lines.append("```python")
                    for stub, _ in stubs:
                        lines.append(stub)
                    lines.append("```")
            except (FileNotFoundError, SyntaxError, SpecError):
                raise

            lines.append("")

    # Durable evaluations
    lines.append("## Durable evaluations")
    lines.append("")

    # Evaluation files in order
    for eval_file in unit.evaluations:
        lines.append(f"`{eval_file}`")

    # Add the content of each evaluation file
    for eval_file in unit.evaluations:
        eval_path = spec.root / eval_file
        if not eval_path.exists():
            raise FileNotFoundError(f"Evaluation file '{eval_file}' for unit '{unit.name}' does not exist")
        eval_content = eval_path.read_text(encoding="utf-8")
        lines.append("")
        lines.append("```python")
        for line in eval_content.splitlines():
            lines.append(line)
        lines.append("```")

    lines.append("")

    # Consumers
    lines.append("## Consumers (must keep working)")
    lines.append("")
    for consumer in unit.consumers:
        ref = f"`{consumer.ref}`" if not consumer.kind == "external" else consumer.ref
        lines.append(f"- {ref} ({consumer.kind}): {consumer.note}")

    return "\n".join(lines)
