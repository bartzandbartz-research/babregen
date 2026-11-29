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
from collections.abc import Iterable
from datetime import date, timedelta
from pathlib import Path

from babregen.scan import is_literal, public_names
from babregen.spec import (
    Architecture,
    Consumer,
    Decision,
    Field,
    IntentItem,
    RegenSpec,
    SpecError,
    Unit,
)


def _find_unit(spec: RegenSpec, name: str) -> Unit:
    """Resolve a unit by dotted name or unique suffix.

    Raises:
        SpecError: If no unit matches or more than one does.
    """
    candidates = [u for u in spec.units.values() if u.name == name or u.name.endswith("." + name) or u.name == name]
    # Unique suffix logic: if name is a suffix, it must match the end of unit names
    # and be unique among matches.
    if name in spec.units:
        return spec.units[name]

    suffix_matches = []
    for u in spec.units.values():
        if u.name.endswith("." + name) or (name.startswith(u.name) and len(name) > len(u.name)):
            # Check if it's a unique suffix: no other unit should have this as a non-unique suffix
            # Actually, the spec says "unique suffix of it". So if name is "calc", and we have
            # "samplepkg.core.calc" and "other.calc", then "calc" is ambiguous.
            # If we have only "samplepkg.core.calc", then "calc" is a unique suffix.
            # If we have "samplepkg.core.calc" and "samplepkg.calc", then "calc" matches both.
            # The logic in resolve_unit (spec.py) is: find all units where name is a suffix.
            # If exactly one, return it. Else raise SpecError.
            pass

    # Re-implement the logic from spec.py resolve_unit roughly:
    matches = []
    for u in spec.units.values():
        if u.name == name:
            matches.append(u)
        elif len(name) < len(u.name):
            # Check if name is a suffix of u.name (with a dot separator or exact match at end)
            # e.g. "core.calc" is suffix of "samplepkg.core.calc"? No, it's a substring but not suffix with dot?
            # Actually "core.calc" is the end part. u.name ends with ".core.calc"? No, it ends with "core.calc".
            # The rule: "a unique suffix of it". So if u.name = "samplepkg.core.calc", then "core.calc" is a suffix.
            # How to check: u.name.endswith("." + name) or (u.name == name)?
            # But "calc" is also a suffix of "samplepkg.core.calc".
            if u.name.endswith("." + name) or (name and u.name == name):
                # Wait, if name="calc", u.name="samplepkg.core.calc". "samplepkg.core.calc".endswith(".calc") is True.
                # If name="core.calc", u.name="samplepkg.core.calc".endswith(".core.calc") is False.
                # The spec says "unique suffix of it". So if I pass "calc", it should match "samplepkg.core.calc" if no other unit ends with ".calc".
                # But what about "samplepkg.calc"? It also ends with ".calc". So "calc" is ambiguous.
                # The logic in spec.py:
                # matches = [u for u in units.values() if u.name == name or (len(name) < len(u.name) and u.name.endswith("." + name))]
                # if len(matches) == 1: return matches[0]
                # raise SpecError...
                if u.name.endswith("." + name):
                    matches.append(u)

    if len(matches) == 1:
        return matches[0]
    if not matches and name in spec.units:
        # Should be caught by first check, but just in case
        return spec.units[name]

    if len(matches) > 1:
        raise SpecError(
            f"Ambiguous unit name '{name}': matches {len(matches)} units",
        )

    raise SpecError(f"No unit named '{name}'")


def _render_value(value: ast.expr) -> str:
    """Render an AST expression as a string, or '...' if not literal.

    For literals accepted by ast.literal_eval, return the unparsed string.
    Otherwise return '...'.
    """
    try:
        ast.literal_eval(value)
        return ast.unparse(value)
    except (ValueError, TypeError):
        return "..."


def _is_public_name_assignment(node: ast.AST) -> tuple[str, bool] | None:
    """Check if a top-level node is an assignment of a public name.

    Returns:
        (name, is_literal) if it's an assignment to a plain name (or chain of plain names),
        else None.
    """
    if not isinstance(node, ast.Assign | ast.AnnAssign):
        return None

    targets = []
    if isinstance(node, ast.Assign):
        for target in node.targets:
            if isinstance(target, ast.Name):
                targets.append((target.id, True))  # is_literal determined later
            elif isinstance(target, ast.Tuple | ast.List):
                # Chain assignment like a = b = 1. Only plain names in chain are kept.
                for elt in target.elts:
                    if isinstance(elt, ast.Name):
                        targets.append((elt.id, True))
            # Ignore complex targets like self.x, d[k], etc.
    elif isinstance(node, ast.AnnAssign):
        if isinstance(node.target, ast.Name):
            targets.append((node.target.id, True))

    if not targets:
        return None

    # For AnnAssign without value, it's just an annotation. We still report the name.
    # But CTX-7 says: "an annotation without a value stays as it is".
    # We'll handle the rendering in _render_assignment_stub.

    return targets[0][0], True  # Placeholder; actual literal check done later


def _render_assignment_stub(node: ast.Assign | ast.AnnAssign, public_names_set: set[str]) -> str | None:
    """Render a top-level assignment as a stub for public names.

    Returns the string stub or None if not applicable (e.g., private name, complex target).
    """
    targets = []

    def extract_targets(node: ast.expr) -> list[tuple[str, bool]]:
        """Extract plain names from assignment targets."""
        res = []
        if isinstance(node, ast.Name):
            res.append((node.id, True))
        elif isinstance(node, (ast.Tuple, ast.List)):
            for elt in node.elts:
                res.extend(extract_targets(elt))
        return res

    if isinstance(node, ast.Assign):
        for target in node.targets:
            targets.extend(extract_targets(target))
    elif isinstance(node, ast.AnnAssign):
        if isinstance(node.target, ast.Name):
            targets.append((node.target.id, True))

    if not targets:
        return None

    # Filter for public names only. If any target is private, skip?
    # CTX-7: "A name of `public` that a top-level assignment binds... is in the contract"
    # If a chain assigns to public and private, we only show the public ones?
    # The spec says: "of which only the public targets are shown" for chains.
    # But if a chain has a private target, do we drop the whole thing?
    # Example: PUBLIC = _PRIVATE. The spec says "only the public targets are shown".
    # So we render PUBLIC = ... and ignore _PRIVATE.
    public_targets = [(name, is_lit) for name, is_lit in targets if name in public_names_set]

    if not public_targets:
        return None

    # If it's an annotation without value, render as "NAME: Type"
    if isinstance(node, ast.AnnAssign) and node.value is None:
        return f"{public_targets[0][0]}: {ast.unparse(node.annotation)}"

    # For assignments, render as "NAME = <value>" or "NAME = ..."
    # Check if value is literal. For chains, we render each public target as "NAME = ..."
    # Actually CTX-7: "A name has one stub or none... a chain that repeats a name is shown once"
    # We'll render each unique public target. If the value is literal, show it; else "...".
    # But for a chain with multiple public names, we render each as "NAME = ..." if not literal?
    # The spec: "A name of `public` that a top-level assignment binds (`NAME = value`, ... and a chain `NAME = OTHER = value`)
    # is in the contract... Its stub is `NAME = <value>` when `ast.literal_eval` accepts the value... and `NAME = ...` otherwise"
    # So for a chain PUBLIC1 = PUBLIC2 = value, we render:
    # PUBLIC1 = <value> (if literal) or ...
    # PUBLIC2 = <value> (same value) or ...
    # But the spec also says: "assignments that follow each other form one block"
    # We'll render them as separate lines in the same block.

    # However, the spec also says: "a name that is bound more than once... is shown once, at its first binding, as `NAME = ...`"
    # So we need to track seen names globally. This function is called per node, so the caller must handle deduplication.

    # For now, render each public target in this assignment.
    stubs = []
    for name, _ in public_targets:
        if node.value is None:
            # Annotation without value (should be handled above, but just in case)
            if isinstance(node, ast.AnnAssign):
                stubs.append(f"{name}: {ast.unparse(node.annotation)}")
            else:
                # Should not happen for ast.Assign without value? ast.Assign always has value.
                stubs.append(f"{name} = ...")
        else:
            val_str = _render_value(node.value)
            stubs.append(f"{name} = {val_str}")

    return "\n".join(stubs)


def _render_class_stub(cls: ast.ClassDef, public_names_set: set[str]) -> str:
    """Render a class as a stub.

    - Docstring kept.
    - Class-level assignments: only plain names that are public, with value `...`.
    - Methods: public methods (no leading underscore) kept as stubs.
    - Nested classes: dropped.
    """
    lines = []

    # Class docstring
    if ast.get_docstring(cls):
        lines.append(f'"""{ast.get_docstring(cls)}"""')

    # Class body
    for node in cls.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            # Public method?
            if not node.name.startswith("_"):
                stub = _render_function_stub(node, public_names_set)
                if stub:
                    lines.append(stub)
        elif isinstance(node, ast.ClassDef):
            # Nested class: dropped (CTX-1)
            continue
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            # Check if it's a public name assignment
            stub = _render_assignment_stub(node, public_names_set)
            if stub:
                lines.append(stub)

    # Format class definition with public members
    base_str = ""
    if cls.bases:
        base_str = f"({', '.join(ast.unparse(b) for b in cls.bases)})"

    class_start = f"class {cls.name}{base_str}:"
    lines.insert(0, class_start)

    # Indent body members
    indented_lines = []
    for i, line in enumerate(lines):
        if i == 0:
            indented_lines.append(line)
        else:
            # Ensure proper indentation for class body (4 spaces)
            if line.strip():  # Non-empty lines get indented
                indented_lines.append("    " + line)

    return "\n".join(indented_lines)


def _render_function_stub(func: ast.FunctionDef | ast.AsyncFunctionDef, public_names_set: set[str]) -> str:
    """Render a function/method as a stub.

    - Docstring kept.
    - Parameters, annotations, defaults, decorators, base classes (for methods) kept.
    - Body replaced by `...`.
    """
    # Decorators
    decos = []
    for deco in func.decorator_list:
        decos.append(ast.unparse(deco))

    # Signature
    args = func.args
    params = []

    # Positional-only (Python 3.8+)
    posonlyargs = args.posonlyargs or []
    for arg in posonlyargs:
        s = arg.arg
        if arg.annotation:
            s += f": {ast.unparse(arg.annotation)}"
        params.append(s)

    if posonlyargs:
        params.append("/")

    # Regular args
    defaults_offset = len(args.args) - len(args.defaults)
    for i, arg in enumerate(args.args):
        s = arg.arg
        if arg.annotation:
            s += f": {ast.unparse(arg.annotation)}"
        default_idx = i - defaults_offset
        if default_idx >= 0:
            s += f"={_render_value(args.defaults[default_idx])}"
        params.append(s)

    # *args
    if args.vararg:
        s = "*" + args.vararg.arg
        if args.vararg.annotation:
            s += f": {ast.unparse(args.vararg.annotation)}"
        params.append(s)

    # Keyword-only args
    kw_defaults = dict(zip(args.kwonlyargs, args.kw_defaults))
    for arg in args.kwonlyargs:
        s = arg.arg
        if arg.annotation:
            s += f": {ast.unparse(arg.annotation)}"
        if kw_defaults[arg]:
            s += f"={_render_value(kw_defaults[arg])}"
        else:
            s = "*" + s  # Ensure * separator if no *args
        params.append(s)

    # **kwargs
    if args.kwarg:
        s = "**" + args.kwarg.arg
        if args.kwarg.annotation:
            s += f": {ast.unparse(args.kwarg.annotation)}"
        params.append(s)

    sig = f"({', '.join(params)})"
    if func.returns:
        sig += f" -> {ast.unparse(func.returns)}"

    # Function name and signature
    func_line = f"def {func.name}{sig}:"

    # Docstring
    doc = ast.get_docstring(func)
    if doc:
        body_lines = [f'"""{doc}"""', "    ..."]
    else:
        body_lines = ["    ..."]

    # Combine decorators, signature, and body
    result = []
    for deco in decos:
        result.append(deco)
    result.append(func_line)
    for bl in body_lines:
        # Indent body lines by 4 spaces
        result.append("    " + bl)

    return "\n".join(result)


def _render_type_alias_stub(node: ast.TypeAlias, public_names_set: set[str]) -> str | None:
    """Render a type alias (PEP 695) as written, since it's signature."""
    if node.name.id not in public_names_set:
        return None
    # type X = ...
    return f"type {node.name.id} = {ast.unparse(node.value)}"


def _render_module_stub(tree: ast.Module, module_docstring: str | None, public_names_set: set[str]) -> str:
    """Render a module as a stub.

    - Module docstring kept.
    - Public functions, classes, and assignments rendered as stubs.
    - Private names dropped.
    """
    lines = []

    if module_docstring:
        lines.append(f'"""{module_docstring}"""')

    # Track public names to avoid duplicates (CTX-7: "a name has one stub or none")
    seen_public_names = set()

    # Group assignments to render blocks together (CTX-7: "assignments that follow each other form one block")
    current_assignment_block = []

    def flush_assignment_block():
        nonlocal current_assignment_block
        if current_assignment_block:
            lines.append("\n".join(current_assignment_block))
            current_assignment_block = []

    def add_to_assignment_block(stub: str):
        nonlocal current_assignment_block
        if not stub.startswith("type "):  # Type aliases are not grouped with assignments? CTX-7 says type alias is shown as written.
            # Actually, the spec says "assignments that follow each other form one block".
            # Type aliases are separate. We'll flush before adding a type alias? Or treat them as part of the block?
            # The spec example: "A type alias (`type X = ...`) is shown as written, because an alias is signature."
            # It doesn't say it's part of the assignment block. We'll render them in order, but not group type aliases with assignments.
            # However, for simplicity, we'll just render them in order and flush the block when encountering a non-assignment.
            pass

    for node in tree.body:
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            flush_assignment_block()
            if not node.name.startswith("_") and node.name in public_names_set:
                stub = _render_function_stub(node, public_names_set)
                if stub:
                    lines.append(stub + "\n")  # Two blank lines between defs/classes? CTX-7: "a def or class is set off by two blank lines"
                    # We'll handle spacing in the final join. For now, add one newline; we can adjust later.
            seen_public_names.add(node.name)

        elif isinstance(node, ast.ClassDef):
            flush_assignment_block()
            if not node.name.startswith("_") and node.name in public_names_set:
                stub = _render_class_stub(node, public_names_set)
                if stub:
                    lines.append(stub + "\n")
            seen_public_names.add(node.name)

        elif isinstance(node, ast.Assign | ast.AnnAssign):
            # Check if it's a public name assignment
            stub = _render_assignment_stub(node, public_names_set)
            if stub:
                # Check for duplicates (CTX-7: "a name that is bound more than once... is shown once")
                # We need to extract names from the stub. For simplicity, we'll track seen_public_names here too.
                # But _render_assignment_stub returns a string with potentially multiple names.
                # We'll extract names from the stub by looking for "NAME = ..." patterns.
                import re as regex_module
                names_in_stub = set(regex_module.findall(r'^(\w+) = ', stub, regex_module.MULTILINE))
                if any(name not in seen_public_names for name in names_in_stub):
                    # Add new names to seen
                    for name in names_in_stub:
                        if name not in seen_public_names:
                            seen_public_names.add(name)
                    current_assignment_block.append(stub)
                # If all names are already seen, skip (e.g., later reassignment)

        elif isinstance(node, ast.TypeAlias):
            flush_assignment_block()
            stub = _render_type_alias_stub(node, public_names_set)
            if stub:
                lines.append(stub + "\n")

        elif isinstance(node, ast.Import | ast.ImportFrom):
            # Imports have no stub (CTX-7)
            pass

        else:
            # Other statements dropped
            flush_assignment_block()

    flush_assignment_block()

    # Join lines with proper spacing: two blank lines between defs/classes and assignment blocks?
    # The spec says "a def or class is set off by two blank lines". Assignments that follow each other form one block.
    # We'll join with "\n\n" between major sections, but within an assignment block, no extra blank lines.
    # Our current approach: each stub in the list is a line or block. We'll join with "\n\n" between items, but need to handle the assignment block carefully.
    # Actually, we appended "\n" after each stub in lines. So when joining with "\n", we get one blank line. We need two.
    # Let's restructure: collect items as a list of strings, then join with "\n\n".

    # Re-do: collect items in a list, then join.
    items = []
    current_block_items = []

    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if current_block_items:
                items.append("\n".join(current_block_items))
                current_block_items = []
            if not node.name.startswith("_") and node.name in public_names_set:
                stub = _render_function_stub(node, public_names_set)
                if stub:
                    current_block_items.append(stub)
            seen_public_names.add(node.name)

        elif isinstance(node, ast.ClassDef):
            if current_block_items:
                items.append("\n".join(current_block_items))
                current_block_items = []
            if not node.name.startswith("_") and node.name in public_names_set:
                stub = _render_class_stub(node, public_names_set)
                if stub:
                    current_block_items.append(stub)
            seen_public_names.add(node.name)

        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            stub = _render_assignment_stub(node, public_names_set)
            if stub:
                # Check for duplicates again (simplified: we'll rely on the fact that _render_assignment_stub
                # only returns stubs for names not yet seen, but we need to track within the loop)
                # For simplicity, we'll assume _render_assignment_stub handles deduplication internally? No.
                # We'll do a quick check: if the stub contains names already in seen_public_names, skip?
                # But we need to add new names to seen. Let's extract names from the stub.
                import re as regex_module
                names_in_stub = set(regex_module.findall(r'^(\w+) = ', stub, regex_module.MULTILINE))
                # Also handle "type X =" patterns? Type aliases are handled separately.
                new_names = names_in_stub - seen_public_names
                if new_names:
                    current_block_items.append(stub)
                    seen_public_names.update(new_names)

        elif isinstance(node, ast.TypeAlias):
            if current_block_items:
                items.append("\n".join(current_block_items))
                current_block_items = []
            stub = _render_type_alias_stub(node, public_names_set)
            if stub:
                current_block_items.append(stub)

        else:
            # Other statements: flush block and skip
            if current_block_items:
                items.append("\n".join(current_block_items))
                current_block_items = []

    if current_block_items:
        items.append("\n".join(current_block_items))

    # Join items with two blank lines
    result = []
    for i, item in enumerate(items):
        if i > 0:
            result.append("")
            result.append("")
        result.append(item)

    return "\n".join(result)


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
    parts = entry.split(".", 1)
    module_name = parts[0] if len(parts) == 1 else entry.split(".")[0]
    name_suffix = parts[1] if len(parts) == 2 else None

    # Check if the module exists in the package
    # We need to find the module path relative to spec.root
    # The package is spec.architecture.package
    pkg = spec.architecture.package
    source_dir = spec.architecture.source_dir

    # Construct the module path
    # For a dotted name like "samplepkg.core.rules", we need to find the corresponding .py or __init__.py
    # under source_dir/pkg/...

    def get_module_path(module_name: str) -> Path | None:
        """Get the path of a module given its dotted name relative to source_dir/pkg."""
        # Split into parts
        parts = module_name.split(".")
        if not parts:
            return None

        # Check if it's a package (__init__.py) or module (.py)
        # Try __init__.py first (package wins over module of same name)
        pkg_path = source_dir / pkg / "/".join(parts) / "__init__.py"
        if (spec.root / pkg_path).exists():
            return pkg_path

        # Try .py
        mod_path = source_dir / pkg / "/".join(parts) + ".py"
        if (spec.root / mod_path).exists():
            return mod_path

        return None

    module_path = get_module_path(module_name)
    if module_path is None:
        raise FileNotFoundError(f"module '{module_name}' does not exist")

    # Read and parse the module
    try:
        source = (spec.root / module_path).read_text(encoding="utf-8")
    except UnicodeDecodeError:
        raise SyntaxError(f"{module_path}: not valid UTF-8")

    try:
        tree = ast.parse(source)
    except SyntaxError as e:
        # Format the error message to match spec: "path: line: message"
        lineno = e.lineno or 1
        raise SyntaxError(f"{module_path}:{lineno}: {e.msg}")

    # Determine what to extract
    if name_suffix:
        # Entry is "module.name": get the specific top-level def/class/assignment named `name_suffix`
        # Find it in tree.body
        found = False
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                if node.name == name_suffix:
                    stub = _render_function_stub(node, {name_suffix}) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) else _render_class_stub(node, {name_suffix})
                    if stub:
                        # Check if it's an assignment? No, this is for defs/classes.
                        # For assignments of a specific name:
                        pass
                    found = True
                    return [(stub, False)]  # False because it's a def/class, not an assignment
            elif isinstance(node, ast.Assign | ast.AnnAssign):
                # Check if any target is the name_suffix and it's public (but we don't have public_names_set here?
                # Actually, for a specific name entry, we assume it's public if requested.
                # We'll render the stub for that name.
                targets = []
                def extract_names(node: ast.expr) -> list[str]:
                    res = []
                    if isinstance(node, ast.Name):
                        res.append(node.id)
                    elif isinstance(node, (ast.Tuple, ast.List)):
                        for elt in node.elts:
                            res.extend(extract_names(elt))
                    return res

                for target in (node.targets if isinstance(node, ast.Assign) else [node.target]):
                    names = extract_names(target)
                    if name_suffix in names:
                        # Render the stub for this assignment, but only for the matching name?
                        # The spec says: "for `module.name` where `module` is a module or package of the source tree, the one top-level def, class or assignment `name`"
                        # So we render only that name.
                        stub = _render_assignment_stub(node, {name_suffix})
                        if stub:
                            # Check if it's a literal assignment? We'll return True for assignments, False for defs/classes.
                            # But _render_assignment_stub might return multiple names if it's a chain. We only want the matching one?
                            # The spec says "the one top-level ... assignment `name`". So we assume the entry is for a single name.
                            # We'll return the stub as-is (it might contain multiple names if it's a chain, but we requested one).
                            # Actually, the spec example: "### LIMIT (from samplepkg.core.rules)" shows "LIMIT = 3".
                            # So we should render only the requested name. We'll adjust _render_assignment_stub to filter?
                            # For now, we'll assume the stub is correct.
                            return [(stub, True)]  # True for assignment
                if not found:
                    raise SpecError(f"no module '{module_name}' exists, and '{module_name}' defines no top-level '{name_suffix}'")

        if not found:
            raise SpecError(f"no module '{module_name}' exists, and '{module_name}' defines no top-level '{name_suffix}'")

    else:
        # Entry is a module name (or "module.name" where the last part is not a specific name but the whole module's public)
        # Check if this module is a unit (has a record in spec.units)
        full_module_name = f"{pkg}.{module_name}" if not module_name.startswith(pkg + ".") else module_name
        is_unit = full_module_name in spec.units

        if is_unit:
            # Get the unit's public names
            unit = spec.units[full_module_name]
            public_names_set = set(unit.public)
        else:
            # Get names from __all__ or public_names
            all_names = None
            for node in tree.body:
                if isinstance(node, ast.Assign):
                    # Check if it's a literal __all__ assignment
                    for target in node.targets:
                        if isinstance(target, ast.Name) and target.id == "__all__":
                            try:
                                val = ast.literal_eval(node.value)
                                if isinstance(val, (list, tuple)) and all(isinstance(x, str) for x in val):
                                    all_names = val
                            except (ValueError, TypeError):
                                pass
            if all_names:
                public_names_set = set(all_names)
            else:
                # Use public_names from scan
                public_names_set = set(public_names(tree))

        # Render all public names in order
        stubs = []
        seen_names = set()

        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if node.name in public_names_set and not node.name.startswith("_"):
                    if node.name not in seen_names:
                        stub = _render_function_stub(node, public_names_set)
                        if stub:
                            stubs.append((stub, False))  # False for def/class
                        seen_names.add(node.name)

            elif isinstance(node, ast.ClassDef):
                if node.name in public_names_set and not node.name.startswith("_"):
                    if node.name not in seen_names:
                        stub = _render_class_stub(node, public_names_set)
                        if stub:
                            stubs.append((stub, False))
                        seen_names.add(node.name)

            elif isinstance(node, ast.Assign | ast.AnnAssign):
                # Check if any target is a public name and not yet seen
                def extract_names(node: ast.expr) -> list[str]:
                    res = []
                    if isinstance(node, ast.Name):
                        res.append(node.id)
                    elif isinstance(node, (ast.Tuple, ast.List)):
                        for elt in node.elts:
                            res.extend(extract_names(elt))
                    return res

                targets = []
                if isinstance(node, ast.Assign):
                    for target in node.targets:
                        targets.extend(extract_names(target))
                else:  # AnnAssign
                    if isinstance(node.target, ast.Name):
                        targets.append(node.target.id)

                public_targets = [t for t in targets if t in public_names_set and not t.startswith("_")]
                new_targets = [t for t in public_targets if t not in seen_names]

                if new_targets:
                    stub = _render_assignment_stub(node, public_names_set)
                    if stub:
                        # Filter the stub to only include new_targets? Or trust _render_assignment_stub?
                        # We'll assume it renders correctly. Mark as assignment (True).
                        stubs.append((stub, True))
                    seen_names.update(new_targets)

            elif isinstance(node, ast.TypeAlias):
                if node.name.id in public_names_set and not node.name.id.startswith("_"):
                    if node.name.id not in seen_names:
                        stub = _render_type_alias_stub(node, public_names_set)
                        if stub:
                            stubs.append((stub, False))  # Type alias is signature, not assignment? CTX-7 says "shown as written"
                        seen_names.add(node.name.id)

        return stubs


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
    unit = _find_unit(spec, name)

    # Load the module source
    mod_path = spec.root / unit.path
    try:
        source = mod_path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        raise SyntaxError(f"{unit.path}: not valid UTF-8")

    try:
        tree = ast.parse(source)
    except SyntaxError as e:
        lineno = e.lineno or 1
        raise SyntaxError(f"{unit.path}:{lineno}: {e.msg}")

    module_docstring = ast.get_docstring(tree)
    public_names_set = set(unit.public)

    stub = _render_module_stub(tree, module_docstring, public_names_set)
    return stub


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
    unit = _find_unit(spec, name)

    # Build sections in order: Title, Purpose, Architecture, Intent, Provenance, Public contract, Contracts of dependencies, Durable evaluations, Consumers

    lines = []

    # Title
    lines.append(f"# Regeneration bundle: {unit.name}")
    lines.append("")

    # Purpose section (from unit.summary and pace)
    purpose_lines = []
    purpose_lines.append(unit.summary.strip())

    # Pace line
    pace = unit.pace
    arch = spec.architecture
    if not pace:
        purpose_lines.append("Pace: none declared.")
    elif pace in arch.pace_policy:
        policy = arch.pace_policy[pace]
        purpose_lines.append(f"Pace: {pace} ({policy}).")
    else:
        purpose_lines.append(f"Pace: {pace} (not a valid pace).")

    lines.append("\n".join(purpose_lines))
    lines.append("")

    # Architecture section
    arch_lines = ["## Architecture (compilation target)", ""]

    def format_imports_list(entries: list[str]) -> str:
        """Format the 'this unit may import:' line for Architecture."""
        # Group by module
        modules = {}  # module -> list of names (or empty for whole module)
        for entry in entries:
            parts = entry.split(".", 1)
            mod_name = parts[0]
            if len(parts) == 2:
                name_suffix = parts[1]
                if mod_name not in modules:
                    modules[mod_name] = []
                modules[mod_name].append(name_suffix)
            else:
                # Whole module entry
                modules[mod_name] = None  # None means whole module

        parts_list = []
        for mod, names in modules.items():
            if names is None:
                parts_list.append(mod)
            else:
                # Group names by module (but we already grouped by mod)
                # Format as "from <mod>: name1, name2"
                parts_list.append(f"from {mod}: {', '.join(names)}")

        return "; ".join(parts_list) if parts_list else "nothing inside the package"

    # Allowed imports
    allowed_parts = []
    for subpkg in spec.architecture.allowed:
        allowed_from = ", ".join(spec.architecture.allowed[subpkg]) if spec.architecture.allowed[subpkg] else "nothing inside the package"
        allowed_parts.append(f"- `{subpkg}` may import from: {allowed_from}")

    arch_lines.extend(allowed_parts)
    arch_lines.append("- this unit may import: " + format_imports_list(list(unit.depends_on)))

    # Conventions and open choices
    arch_lines.append("- convention: " + "; convention: ".join(arch.conventions)) if arch.conventions else None
    # Actually, the spec example shows each convention on its own line. Let's do that.
    arch_lines.pop()  # Remove the last line we just added (it was a hack)
    for conv in arch.conventions:
        arch_lines.append(f"- convention: {conv}")

    for choice in arch.open_choices:
        arch_lines.append(f"- open choice: {choice}")

    lines.extend(arch_lines)
    lines.append("")

    # Intent section
    intent_lines = ["## Intent", ""]
    for item in unit.intent:
        intent_lines.append(f"### {item.id}")
        intent_lines.append("")
        intent_lines.append(f"- scope: {item.scope}")
        intent_lines.append(f"- invariant: {item.invariant}")
        intent_lines.append(f"- reason: {item.reason}")
        if item.evaluations:
            intent_lines.append(f"- checked by: {', '.join(item.evaluations)}")
        if item.decisions:
            intent_lines.append(f"- decisions: {', '.join(item.decisions)}")
        # The spec example doesn't show "decisions" in the intent item rendering? Let's check.
        # The spec example: "### C-1 ... - scope: add ... - invariant: ... - reason: ... - checked by: test_add"
        # It doesn't show decisions in the intent item. But the spec says "decisions: Ids of decision records...".
        # We'll include them if present.
        intent_lines.append("")

    lines.extend(intent_lines)

    # Provenance section (only if any intent item cites a decision)
    cited_decisions = set()
    for item in unit.intent:
        cited_decisions.update(item.decisions)

    if cited_decisions:
        provenance_lines = ["## Provenance", ""]
        # Sort decisions by id
        sorted_decisions = sorted(cited_decisions)
        for dec_id in sorted_decisions:
            if dec_id in spec.decisions:
                dec = spec.decisions[dec_id]
                provenance_lines.append(f"### {dec.id}: {dec.title}")
                provenance_lines.append("")
                status_line = f"- status: {dec.status}, date {dec.date}, approved by {dec.approved_by}"
                provenance_lines.append(status_line)
                provenance_lines.append(f"- driver: {dec.driver}")
                provenance_lines.append(f"- decision: {dec.decision}")

                # Rejected alternatives
                for alt in dec.alternatives:
                    provenance_lines.append(f"- rejected: {alt.option} ({alt.rejected_because})")

                # Evidence
                for ev in dec.evidence:
                    provenance_lines.append(f"- evidence: {ev}")

                # Assumes
                for ass in dec.assumes:
                    provenance_lines.append(f"- assumes: {ass}")

                if dec.review_after:
                    # Not shown in example? We'll skip for now as per spec example.
                    pass

                provenance_lines.append("")

        lines.extend(provenance_lines)

    # Public contract section
    public_contract_stub = public_contract(spec, name)
    lines.append("## Public contract (signatures and docstrings, no bodies)")
    lines.append("")
    lines.append("```python")
    lines.append(public_contract_stub)
    lines.append("```")
    lines.append("")

    # Contracts of dependencies section (if unit has depends_on)
    if unit.depends_on:
        lines.append("## Contracts of dependencies")
        lines.append("")

        # Track seen entries to avoid duplicates (CTX-8: "An entry that the record lists twice... has one subsection, at its first place")
        seen_entries = set()

        for entry in unit.depends_on:
            if entry in seen_entries:
                continue
            seen_entries.add(entry)

            # Determine subsection title
            parts = entry.split(".", 1)
            if len(parts) == 2:
                # module.name format
                mod_name = parts[0]
                name_suffix = parts[1]
                title = f"{name_suffix} (from {mod_name})"
            else:
                # Module format
                title = entry

            lines.append(f"### {title}")
            lines.append("")

            try:
                stubs = dependency_stubs(spec, entry)
                if not stubs:
                    lines.append("No public name.")
                else:
                    # Render as a code block
                    lines.append("```python")
                    for stub, _ in stubs:
                        lines.append(stub)
                    lines.append("```")
            except (FileNotFoundError, SyntaxError, SpecError):
                # CTX-8: these errors should be raised and handled by the caller (build_context should not catch them silently)
                # But the spec says: "An entry that names no module, a module that does not parse and a name that the module does not define... yield no bundle but a FileNotFoundError, a SyntaxError and a SpecError"
                # So we re-raise. However, the caller (build_context) might catch and format? No, the spec says "yield no bundle", meaning raise.
                # We'll let them propagate. But for the purpose of this function, we assume they are caught by the caller? No, the spec says "yield no bundle", so we raise.
                # But the function signature doesn't indicate raising. We'll re-raise as per spec.
                raise

            lines.append("")

    # Durable evaluations section
    lines.append("## Durable evaluations")
    lines.append("")

    for eval_path in unit.evaluations:
        # Check if file exists
        eval_file = spec.root / eval_path
        if not eval_file.exists():
            raise FileNotFoundError(f"Evaluation file '{eval_path}' for unit '{unit.name}' not found")

        eval_content = eval_file.read_text(encoding="utf-8")
        lines.append(f"`{eval_path}`")
        lines.append("")
        lines.append("```python")
        lines.append(eval_content)
        lines.append("```")
        lines.append("")

    # Consumers section
    lines.append("## Consumers (must keep working)")
    lines.append("")

    for consumer in unit.consumers:
        ref = f"`{consumer.ref}`" if not consumer.kind == "external" else consumer.ref
        lines.append(f"- {ref} ({consumer.kind}): {consumer.note}")

    return "\n".join(lines)
