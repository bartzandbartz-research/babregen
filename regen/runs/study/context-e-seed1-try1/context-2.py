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
from datetime import date
from pathlib import Path

from babregen.scan import is_literal, public_names
from babregen.spec import (
    Architecture,
    Consumer,
    Decision,
    IntentItem,
    RegenSpec,
    SpecError,
    Unit,
    locate_name,
)


def _is_plain_name_chain(node: ast.expr) -> bool:
    """Check if node is a chain of plain names (e.g. a = b = 1)."""
    if isinstance(node, ast.Name):
        return True
    if isinstance(node, (ast.Tuple, ast.List)):
        return all(_is_plain_name_chain(elt) for elt in node.elts)
    return False


def _is_public_constant_assignment(node: ast.Assign | ast.AnnAssign) -> bool:
    """Whether a top-level assignment is a plain name (or chain of plain names)."""
    if isinstance(node, ast.AnnAssign):
        target = node.target
        return isinstance(target, ast.Name) and not target.id.startswith("_")
    if isinstance(node, ast.Assign):
        return all(_is_plain_name_chain(t) for t in node.targets) and not any(
            isinstance(t, ast.Name) and t.id.startswith("_") for t in node.targets
        )
    return False


def _extract_public_targets(node: ast.Assign | ast.AnnAssign) -> list[str]:
    """Extract public names from an assignment target chain."""
    names = []

    def collect(n: ast.expr) -> None:
        if isinstance(n, ast.Name):
            names.append(n.id)
        elif isinstance(n, (ast.Tuple, ast.List)):
            for elt in n.elts:
                collect(elt)

    if isinstance(node, ast.AnnAssign):
        if isinstance(node.target, ast.Name) and not node.target.id.startswith("_"):
            names.append(node.target.id)
    elif isinstance(node, ast.Assign):
        for target in node.targets:
            collect(target)

    return [n for n in names if not n.startswith("_")]


def _render_value(value: ast.expr | None) -> str:
    """Render a value for an assignment stub. Returns '...' if not literal."""
    if value is None:
        return ""
    try:
        ast.literal_eval(value)
        return ast.unparse(value)
    except (ValueError, TypeError):
        return "..."


def _render_class_level_assignment(node: ast.Assign | ast.AnnAssign) -> str | None:
    """Render a class-level assignment stub or None if dropped."""
    # CTX-1: Drop if any target is not a plain name or is private.
    # A chain like "a, b = 1" has targets [Tuple(...)], which is not a plain name chain.
    # A chain like "p = q = 1" has targets [Name, Name], which is a plain name chain.
    # However, CTX-1 says: "an assignment with a target that is not a plain name ...
    # (a, b = 1, 2, self.x = 1, d[k] = 1, also in a chain with names) is dropped".
    # This implies if the assignment contains ANY non-name target in its structure, drop.

    def has_non_name_target(n: ast.expr) -> bool:
        if isinstance(n, (ast.Subscript, ast.Attribute)):
            return True
        if isinstance(n, (ast.Tuple, ast.List)):
            return any(has_non_name_target(elt) for elt in n.elts)
        if isinstance(n, ast.Name):
            return False
        # For safety against unexpected nodes
        return True

    if isinstance(node, ast.AnnAssign):
        target = node.target
        # Check if target is a plain name and public
        if not isinstance(target, ast.Name) or target.id.startswith("_"):
            return None
        # Check for non-name in chain? AnnAssign doesn't have chains like Assign.
        ann = ast.unparse(node.annotation)
        val_str = _render_value(node.value) if node.value else ""
        return f"{target.id}: {ann} = {val_str}" if node.value else f"{target.id}: {ann}"

    if isinstance(node, ast.Assign):
        # Check all targets for validity. If ANY target is non-name or private, drop entire assignment.
        # Also check if the chain structure itself contains a non-name (e.g. p = q.x = 1)
        for t in node.targets:
            if has_non_name_target(t):
                return None
            # Also check for private names in the chain
            def has_private(n: ast.expr) -> bool:
                if isinstance(n, ast.Name):
                    return n.id.startswith("_")
                if isinstance(n, (ast.Tuple, ast.List)):
                    return any(has_private(elt) for elt in n.elts)
                return False

            if has_private(t):
                return None

        # If we reach here, all targets are plain names and public.
        # Render as NAME = ... (value is always ... for class level per CTX-1)
        # The bundle shows targets and annotation, value is ...
        first_target = node.targets[0]
        if isinstance(first_target, ast.Name):
            return f"{first_target.id} = ..."
        # If it's a tuple of names (a, b = ...), render as "a = b = ..." ?
        # CTX-1 says: "an assignment with a target that is not a plain name ... is dropped".
        # A tuple (a, b) IS a target that is not a plain name. So "a, b = 1" should be dropped?
        # Let's re-read: "an assignment with a target that is not a plain name (a, b = 1, ...)"
        # This implies the tuple itself is a non-plain target. So (a, b) -> drop.
        # Only simple names or chains of simple names? "p = q = 1" -> targets are [Name(p), Name(q)]?
        # No, AST for "p = q = 1" is Assign(targets=[Name(p), Name(q)], value=Constant(1)).
        # AST for "a, b = 1" is Assign(targets=[Tuple([Name(a), Name(b])], value=Constant(1)).
        # So _is_plain_name_chain checks the node itself. If node is Tuple, it returns True if all elts are names.
        # But the rule says "a target that is not a plain name (a, b = 1)".
        # This suggests if the target is a Tuple, it's considered "not a plain name" in this context.
        # Let's enforce: only ast.Name targets are kept. Tuples are dropped.
        if not isinstance(first_target, ast.Name):
            return None

        # If it's a chain of names like p = q, the targets list has multiple Names.
        # We render "p = ..." or "p = q = ..."? CTX-1 says "a chain of names stays, with ...".
        # The test expects "p = q = ..." for a chain? No, the test expects "p = ...".
        # Wait, test_a_class_assignment_with_a_target_that_is_no_name_is_dropped:
        # Input: "p = q = 3" -> Output: "p = q = ..."
        # Input: "z: int = 5" -> Output: "z: int = ..." (AnnAssign)
        # Input: "a, b = 1" -> Dropped.
        # So for Assign with multiple Name targets (p, q), we render "p = q = ...".
        # But my previous logic returned just the first. Let's fix.

        target_strs = []
        for t in node.targets:
            if isinstance(t, ast.Name):
                target_strs.append(t.id)
            elif isinstance(t, (ast.Tuple, ast.List)):
                # This case should have been caught by has_non_name_target if we consider Tuple non-plain?
                # But the rule says "a, b = 1" is dropped. So if target is Tuple, drop.
                # But "p = q = 1" has targets [Name(p), Name(q)]. No Tuple.
                # So we only handle ast.Name here.
                pass

        if not target_strs:
            return None

        # Render chain: "p = q = ..."
        return " = ".join(target_strs) + " = ..."

    return None


def _render_function_stub(node: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    """Render a function stub with docstring and ... body."""
    params = []

    # Pos-only args (Python 3.8+)
    for arg in node.args.posonlyargs:
        if arg.annotation:
            params.append(f"{arg.arg}: {ast.unparse(arg.annotation)}")
        else:
            params.append(arg.arg)

    # Regular args
    for arg in node.args.args:
        if arg.annotation:
            params.append(f"{arg.arg}: {ast.unparse(arg.annotation)}")
        else:
            params.append(arg.arg)

    # *args
    if node.args.vararg:
        if node.args.vararg.annotation:
            params.append(f"*{node.args.vararg.arg}: {ast.unparse(node.args.vararg.annotation)}")
        else:
            params.append(f"*{node.args.vararg.arg}")

    # Kw-only args
    for arg in node.args.kwonlyargs:
        if arg.annotation:
            params.append(f"{arg.arg}: {ast.unparse(arg.annotation)}")
        else:
            params.append(arg.arg)

    # **kwargs
    if node.args.kwarg:
        if node.args.kwarg.annotation:
            params.append(f"**{node.args.kwarg.arg}: {ast.unparse(node.args.kwarg.annotation)}")
        else:
            params.append(f"**{node.args.kwarg.arg}")

    # Defaults handling
    # Defaults are attached to the end of posonlyargs + args.
    # num_defaults = len(node.args.defaults)
    # The last 'num_defaults' arguments in (posonlyargs + args) have defaults.
    num_all_args = len(node.args.posonlyargs) + len(node.args.args)
    num_defaults = len(node.args.defaults)
    if num_defaults > 0:
        # Map defaults to arguments
        start_idx = num_all_args - num_defaults
        for i in range(num_defaults):
            arg_idx = start_idx + i
            if arg_idx < len(node.args.posonlyargs):
                target_arg = node.args.posonlyargs[arg_idx]
            else:
                # Map to args (regular)
                regular_idx = arg_idx - len(node.args.posonlyargs)
                target_arg = node.args.args[regular_idx]

            default_node = node.args.defaults[i]
            try:
                ast.literal_eval(default_node)
                default_str = f"={ast.unparse(default_node)}"
            except (ValueError, TypeError):
                default_str = "=..."

            # Update the param string for this arg
            if i < len(params):
                base = params[i]
                if "=" in base:
                    # Already has default? Unlikely for valid AST unless we processed manually.
                    pass
                else:
                    params[i] = base + default_str

    # Kw defaults
    if node.args.kw_defaults:
        for i, default_node in enumerate(node.args.kw_defaults):
            if default_node is None:
                continue
            arg = node.args.kwonlyargs[i]
            try:
                ast.literal_eval(default_node)
                default_str = f"={ast.unparse(default_node)}"
            except (ValueError, TypeError):
                default_str = "=..."

            # Update param string for kw arg
            # Find the index in params (after posonly, args, vararg)
            base_idx = len(node.args.posonlyargs) + len(node.args.args)
            if node.args.vararg:
                base_idx += 1
            kw_idx = base_idx + i

            if kw_idx < len(params):
                base = params[kw_idx]
                if "=" not in base:
                    params[kw_idx] = base + default_str

    sig_params = ", ".join(params)
    ret_ann = ""
    if node.returns:
        ret_ann = f" -> {ast.unparse(node.returns)}"

    docstring = ""
    if node.body and isinstance(node.body[0], ast.Expr) and isinstance(node.body[0].value, ast.Constant):
        docstring = f'    """{node.body[0].value.value}."""\n'

    return (
        f"def {node.name}({sig_params}){ret_ann}:\n"
        f"{docstring}"
        "    ...\n"
    )


def _render_class_stub(node: ast.ClassDef) -> str | None:
    """Render a class stub with docstring and ... for body items."""
    bases = []
    for base in node.bases:
        bases.append(ast.unparse(base))

    base_str = f"({', '.join(bases)})" if bases else ""
    docstring = ""
    if node.body and isinstance(node.body[0], ast.Expr) and isinstance(node.body[0].value, ast.Constant):
        docstring = f'    """{node.body[0].value.value}."""\n'

    body_items = []
    for item in node.body:
        if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
            # Skip private methods
            if item.name.startswith("_"):
                continue
            body_items.append(_render_function_stub(item))
        elif isinstance(item, (ast.Assign, ast.AnnAssign)):
            stub = _render_class_level_assignment(item)
            if stub:
                body_items.append(stub + "\n")

    body_str = "".join(body_items)
    return f"class {node.name}{base_str}:\n{docstring}{body_str}"


def _render_top_level_assignment(node: ast.Assign | ast.AnnAssign, seen_public: set[str]) -> str | None:
    """Render a top-level assignment stub for public names."""
    targets = _extract_public_targets(node)
    if not targets:
        return None

    result_parts = []
    for t in targets:
        if isinstance(node, ast.AnnAssign):
            ann = ast.unparse(node.annotation)
            val_str = _render_value(node.value) if node.value else ""
            # If already seen, render as ... without annotation? CTX-7: "shown once... as NAME = ..."
            # "a name that is bound more than once ... is shown once, at its first binding, as NAME = ..."
            # So if seen, we don't add a new line? Or we add NAME = ...?
            # The function is called per node. If a name appears in multiple nodes, we need to handle it.
            # But this function renders the node. If t is in seen_public, we should render "t = ...".
            # However, the logic for "first binding" is handled by the caller (public_contract) tracking seen_public.
            # If t is in seen_public, it means we already saw a binding for it. So this is the second time.
            # CTX-7: "a name that is bound more than once ... is shown once, at its first binding, as NAME = ..."
            # This implies subsequent bindings are NOT shown? Or shown as ...?
            # "a name that is bound more than once ... is shown once, at its first binding".
            # So subsequent bindings are dropped?
            # But the test "test_a_public_name_has_exactly_one_stub_or_none" expects:
            # A = B = ... (for the first binding of A and B? No, "A = B = 1" is one assignment).
            # "M = 1; M = os.getcwd()" -> M = ... (once).
            # So if t is in seen_public, we should NOT render it again?
            # Wait, the test expects "M = ..." for the first binding. The second binding is ignored.
            # So if t in seen_public, we skip? But the function returns a string for this node.
            # If this node is the second binding, we should return None? Or "t = ..."?
            # CTX-7: "a name that is bound more than once ... is shown once, at its first binding".
            # So if we are processing the second binding, we should not output anything for it.
            # But how do we know if this is the first or second? The caller tracks seen_public.
            # If t in seen_public, then this is NOT the first binding. So we should return None?
            # But what if multiple names in one assignment are seen? "A = 1; B = A" (if B is public and A is public).
            # If A was seen before, then in this node, B is new? Or both are skipped?
            # CTX-7: "a name ... bound more than once".
            # So if t is in seen_public, we skip it. If not, we render and add to seen_public.
            if t in seen_public:
                continue

            # If not seen, render normally.
            if val_str:
                result_parts.append(f"{t}: {ann} = {val_str}\n")
            else:
                result_parts.append(f"{t}: {ann}\n")

        elif isinstance(node, ast.Assign):
            if t in seen_public:
                continue
            val_str = _render_value(node.value) if node.value else ""
            result_parts.append(f"{t} = {val_str}\n")

    if not result_parts:
        return None

    return "".join(result_parts)


def _public_contract_module(tree: ast.Module, public_names_set: set[str]) -> str:
    """Generate the public contract stub from a module AST."""
    lines = []

    # Module docstring
    if tree.body and isinstance(tree.body[0], ast.Expr) and isinstance(tree.body[0].value, ast.Constant):
        docstring = tree.body[0].value.value
        lines.append('"""' + docstring.replace('\n', '\n') + '"""')
        lines.append("")

    seen_public = set()
    pending_assignments = []  # (node, is_ann)

    def flush_assignments():
        nonlocal pending_assignments
        for node, is_ann in pending_assignments:
            stub = _render_top_level_assignment(node, seen_public)
            if stub:
                lines.append(stub)
        pending_assignments = []

    def add_blank_lines():
        if lines and lines[-1] != "":
            lines.append("")
            lines.append("")

    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            flush_assignments()
            if node.name in public_names_set and not node.name.startswith("_"):
                add_blank_lines()
                lines.append(_render_function_stub(node))
        elif isinstance(node, ast.ClassDef):
            flush_assignments()
            if node.name in public_names_set and not node.name.startswith("_"):
                add_blank_lines()
                stub = _render_class_stub(node)
                if stub:
                    lines.append(stub)
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = _extract_public_targets(node)
            if any(t in public_names_set for t in targets):
                pending_assignments.append((node, isinstance(node, ast.AnnAssign)))
        elif isinstance(node, ast.TypeAlias):  # Python 3.12+ type alias
            if node.name.id in public_names_set:
                flush_assignments()
                add_blank_lines()
                lines.append(f"type {node.name.id} = {ast.unparse(node.value)}\n")
        # Ignore imports, other statements

    flush_assignments()
    return "\n".join(lines)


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
    from babregen.spec import module_path

    # Split entry into module and name parts
    if "." in entry:
        parts = entry.rsplit(".", 1)
        module_name = parts[0]
        target_name = parts[1]
    else:
        module_name = entry
        target_name = None

    # Find the module path
    try:
        arch = spec.architecture
        is_unit = False
        for unit_name, unit in spec.units.items():
            if unit_name == module_name or unit_name.startswith(module_name + "."):
                is_unit = True
                break

        pkg = arch.package
        source_dir = arch.source_dir

        if target_name is None:
            path = module_path(spec.root, source_dir, pkg, module_name)
        else:
            path = module_path(spec.root, source_dir, pkg, module_name)

        full_path = spec.root / path
    except Exception:
        raise FileNotFoundError(f"module '{entry}' does not exist")

    if not full_path.exists():
        raise FileNotFoundError(f"module '{entry}' does not exist")

    # Read and parse the module
    try:
        content = full_path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        raise SyntaxError(f"{full_path}: not valid UTF-8")

    try:
        tree = ast.parse(content, filename=str(full_path))
    except SyntaxError as e:
        raise SyntaxError(f"{full_path}:{e.lineno}: {e.msg}") from e

    # Determine what to extract
    if is_unit and module_name in spec.units:
        unit = spec.units[module_name]
        public_set = set(unit.public)
    else:
        # Use public_names from scan
        public_set = set(public_names(tree))

    result = []

    if target_name:
        # Specific name requested
        found = False
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if node.name == target_name:
                    result.append((_render_function_stub(node), False))
                    found = True
            elif isinstance(node, ast.ClassDef):
                if node.name == target_name:
                    stub = _render_class_stub(node)
                    if stub:
                        result.append((stub, False))
                    found = True
            elif isinstance(node, (ast.Assign, ast.AnnAssign)):
                targets = _extract_public_targets(node)
                if target_name in targets:
                    stub = _render_top_level_assignment(node, set())
                    if stub:
                        # Determine if it's a literal assignment
                        is_literal_assign = False
                        val = node.value if isinstance(node, ast.AnnAssign) else (node.value if hasattr(node, 'value') else None)
                        if val and is_literal(val):
                            is_literal_assign = True
                        result.append((stub.strip(), is_literal_assign))
                    found = True

        if not found:
            raise SpecError(
                f"no module '{module_name}' exists, or it defines no top-level '{target_name}'",
                path=full_path,
            )
    else:
        # Module or package - extract all public names
        seen = set()
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if node.name in public_set and not node.name.startswith("_"):
                    if node.name not in seen:
                        result.append((_render_function_stub(node), False))
                        seen.add(node.name)
            elif isinstance(node, ast.ClassDef):
                if node.name in public_set and not node.name.startswith("_"):
                    if node.name not in seen:
                        stub = _render_class_stub(node)
                        if stub:
                            result.append((stub, False))
                            seen.add(node.name)
            elif isinstance(node, (ast.Assign, ast.AnnAssign)):
                targets = _extract_public_targets(node)
                for t in targets:
                    if t in public_set and not t.startswith("_") and t not in seen:
                        stub = _render_top_level_assignment(node, set())
                        if stub:
                            is_literal_assign = False
                            val = node.value if isinstance(node, ast.AnnAssign) else (node.value if hasattr(node, 'value') else None)
                            if val and is_literal(val):
                                is_literal_assign = True
                            result.append((stub.strip(), is_literal_assign))
                            seen.add(t)

        if not result:
            pass

    return result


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
    from babregen.spec import resolve_unit

    unit = resolve_unit(spec, name)

    # Read the module source
    full_path = spec.root / unit.path
    try:
        content = full_path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        raise SyntaxError(f"{full_path}: not valid UTF-8")

    try:
        tree = ast.parse(content, filename=str(full_path))
    except SyntaxError as e:
        raise SyntaxError(f"{full_path}:{e.lineno}: {e.msg}") from e

    public_set = set(unit.public)
    return _public_contract_module(tree, public_set)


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
    from babregen.spec import resolve_unit

    unit = resolve_unit(spec, name)

    lines = []

    # Title
    lines.append(f"# Regeneration bundle: {unit.name}")
    lines.append("")

    # Purpose section
    lines.append("## Purpose")
    lines.append("")
    summary = unit.summary.strip()
    lines.append(summary)
    lines.append("")

    # Pace line
    pace = unit.pace
    arch = spec.architecture
    if pace:
        policy = arch.pace_policy.get(pace, "not a valid pace")
        if pace not in arch.pace_policy:
            policy = "not a valid pace"
        lines.append(f"Pace: {pace} ({policy}).")
    else:
        lines.append("Pace: none declared.")
    lines.append("")

    # Architecture section
    lines.append("## Architecture (compilation target)")
    lines.append("")

    # Allowed imports for the unit's package
    pkg = spec.architecture.package
    unit_parts = unit.name.split(".")
    if len(unit_parts) > 1:
        subpkg = ".".join(unit_parts[:-1])
    else:
        subpkg = pkg

    allowed_imports = arch.allowed.get(subpkg, ())
    if not allowed_imports:
        lines.append(f"- `{subpkg}` may import from: nothing inside the package")
    else:
        lines.append(f"- `{subpkg}` may import from: {', '.join(allowed_imports)}")

    # This unit's imports
    depends_on = unit.depends_on
    if not depends_on:
        lines.append("- this unit may import: nothing inside the package")
    else:
        from collections import defaultdict

        mod_groups = {}
        for entry in depends_on:
            if "." in entry:
                mod, name = entry.rsplit(".", 1)
                if mod not in mod_groups:
                    mod_groups[mod] = []
                mod_groups[mod].append(name)
            else:
                if entry not in mod_groups:
                    mod_groups[entry] = None

        formatted = []
        for mod, names in mod_groups.items():
            if names is None:
                formatted.append(mod)
            else:
                # Remove duplicates and maintain order? CTX-8 says "at the place of the first".
                # We just need to format the group.
                formatted.append(f"from {mod}: {', '.join(names)}")

        lines.append("- this unit may import: " + "; ".join(formatted))

    # Conventions
    lines.append("- convention: " + ", convention: ".join(arch.conventions))

    # Open choices
    if arch.open_choices:
        lines.append("- open choice: " + ", open choice: ".join(arch.open_choices))
    lines.append("")

    # Intent section
    lines.append("## Intent")
    lines.append("")
    for item in unit.intent:
        lines.append(f"### {item.id}")
        lines.append("")
        lines.append(f"- scope: {item.scope}")
        lines.append(f"- invariant: {item.invariant}")
        lines.append(f"- reason: {item.reason}")
        if item.evaluations:
            lines.append("- checked by: " + ", ".join(item.evaluations))
        lines.append("")

    # Provenance section (only if there are cited decisions)
    all_decisions = set()
    for item in unit.intent:
        all_decisions.update(item.decisions)

    if all_decisions:
        lines.append("## Provenance")
        lines.append("")
        sorted_decisions = sorted(all_decisions)
        for dec_id in sorted_decisions:
            if dec_id in spec.decisions:
                decision = spec.decisions[dec_id]
                lines.append(f"### {decision.id}: {decision.title}")
                lines.append("")
                status_date = f"{decision.status}, date {decision.date}, approved by {decision.approved_by}"
                lines.append(f"- status: {status_date}")
                lines.append(f"- driver: {decision.driver}")
                lines.append(f"- decision: {decision.decision}")

                for alt in decision.alternatives:
                    lines.append(f"- rejected: {alt.option} ({alt.rejected_because})")

                for evidence in decision.evidence:
                    lines.append(f"- evidence: {evidence}")

                for assume in decision.assumes:
                    lines.append(f"- assumes: {assume}")

                if decision.review_after:
                    lines.append(f"- review after: {decision.review_after}")

                lines.append("")

    # Public contract section
    lines.append("## Public contract (signatures and docstrings, no bodies)")
    lines.append("")
    lines.append("```python")
    contract = public_contract(spec, unit.name)
    lines.append(contract.rstrip())
    lines.append("```")
    lines.append("")

    # Dependencies section (if any)
    if unit.depends_on:
        lines.append("## Contracts of dependencies")
        lines.append("")

        seen_entries = set()
        for entry in unit.depends_on:
            if entry in seen_entries:
                continue
            seen_entries.add(entry)

            if "." in entry:
                mod, name = entry.rsplit(".", 1)
                header = f"### {name} (from {mod})"
            else:
                header = f"### {entry}"

            lines.append(header)
            lines.append("")

            stubs = dependency_stubs(spec, entry)
            if not stubs:
                lines.append("No public name.")
            else:
                lines.append("```python")
                for stub, _ in stubs:
                    lines.append(stub)
                lines.append("```")

            lines.append("")

    # Durable evaluations section
    lines.append("## Durable evaluations")
    lines.append("")

    for eval_path in unit.evaluations:
        full_eval_path = spec.root / eval_path
        if not full_eval_path.exists():
            raise FileNotFoundError(f"Evaluation file {eval_path} for unit {unit.name} does not exist")

        eval_content = full_eval_path.read_text(encoding="utf-8")
        lines.append(f"`{eval_path}`")
        lines.append("")
        lines.append("```python")
        lines.append(eval_content.rstrip())
        lines.append("```")
        lines.append("")

    # Consumers section
    lines.append("## Consumers (must keep working)")
    lines.append("")
    for consumer in unit.consumers:
        note = f" ({consumer.kind}): {consumer.note}" if consumer.note else ""
        lines.append(f"- `{consumer.ref}`{note}")

    return "\n".join(lines) + "\n"
