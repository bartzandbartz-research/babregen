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


def _is_public_constant_assignment(node: ast.Assign | ast.AnnAssign) -> bool:
    """Whether a top-level assignment is a plain name (or chain of plain names)."""
    if isinstance(node, ast.AnnAssign):
        target = node.target
        return isinstance(target, ast.Name) and not target.id.startswith("_")
    if isinstance(node, ast.Assign):
        for t in node.targets:
            if not _is_plain_name_chain(t):
                return False
        # Must be public names only
        for t in node.targets:
            if isinstance(t, ast.Name) and t.id.startswith("_"):
                return False
        # Check if any target in chain is private or non-name -> drop entire assignment
        return True
    return False


def _is_plain_name_chain(node: ast.expr) -> bool:
    """Check if node is a chain of plain names (e.g. a = b = 1)."""
    if isinstance(node, ast.Name):
        return True
    if isinstance(node, ast.Assign):  # Should not happen here but for safety
        return all(_is_plain_name_chain(t) for t in node.targets) if hasattr(node, 'targets') else False
    return isinstance(node, ast.Name)


def _extract_public_targets(node: ast.Assign | ast.AnnAssign) -> list[str]:
    """Extract public names from an assignment target chain."""
    names = []
    if isinstance(node, ast.AnnAssign):
        if isinstance(node.target, ast.Name) and not node.target.id.startswith("_"):
            names.append(node.target.id)
        return names

    if isinstance(node, ast.Assign):
        for target in node.targets:
            _collect_names(target, names)
    return [n for n in names if not n.startswith("_")]


def _collect_names(node: ast.expr, collector: list[str]) -> None:
    """Collect plain names from an assignment target."""
    if isinstance(node, ast.Name):
        collector.append(node.id)
    elif isinstance(node, ast.Tuple | ast.List):
        for elt in node.elts:
            _collect_names(elt, collector)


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
    targets = _extract_public_targets(node)
    if not targets:
        return None

    # If any target in the chain is non-name or private, drop entire assignment
    for t in _flatten_targets(node):
        if not isinstance(t, ast.Name) or t.id.startswith("_"):
            return None

    # Check if it's a chain with mixed types (non-name in between)
    for target in node.targets if isinstance(node, ast.Assign) else [node.target]:
        if not _is_plain_name_chain(target):
            return None

    # For public names that are plain, render as NAME = ... or with literal
    if isinstance(node, ast.AnnAssign):
        target = node.target
        if isinstance(target, ast.Name) and not target.id.startswith("_"):
            ann = ast.unparse(node.annotation)
            val_str = _render_value(node.value) if node.value else ""
            return f"{target.id}: {ann} = {val_str}" if node.value else f"{target.id}: {ann}"
    elif isinstance(node, ast.Assign):
        # Only render if all targets are plain public names and no non-name in chain
        for t in node.targets:
            if not _is_plain_name_chain(t):
                return None
        # For simplicity, render first target as NAME = ...
        first_target = node.targets[0]
        if isinstance(first_target, ast.Name) and not first_target.id.startswith("_"):
            return f"{first_target.id} = ..."
    return None


def _flatten_targets(node: ast.expr) -> list[ast.expr]:
    """Flatten assignment targets to individual nodes."""
    result = []
    if isinstance(node, ast.Name):
        result.append(node)
    elif isinstance(node, (ast.Tuple, ast.List)):
        for elt in node.elts:
            result.extend(_flatten_targets(elt))
    elif isinstance(node, ast.Subscript):
        # Drop subscript targets (d[k] = 1)
        pass
    elif isinstance(node, ast.Attribute):
        # Drop attribute targets (self.x = 1)
        pass
    elif isinstance(node, ast.Assign):
        for t in node.targets:
            result.extend(_flatten_targets(t))
    return result


def _is_type_alias(node: ast.AnnAssign) -> bool:
    """Check if an AnnAssign is a type alias (type X = ...)."""
    return isinstance(node, ast.AnnAssign) and hasattr(ast, 'TypeAlias')


def _render_function_stub(node: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    """Render a function stub with docstring and ... body."""
    params = []
    for arg in node.args.posonlyargs:
        if arg.annotation:
            params.append(f"{arg.arg}: {ast.unparse(arg.annotation)}")
        else:
            params.append(arg.arg)

    for arg in node.args.args:
        if arg.annotation:
            params.append(f"{arg.arg}: {ast.unparse(arg.annotation)}")
        else:
            params.append(arg.arg)

    if node.args.vararg:
        if node.args.vararg.annotation:
            params.append(f"*{node.args.vararg.arg}: {ast.unparse(node.args.vararg.annotation)}")
        else:
            params.append(f"*{node.args.vararg.arg}")

    for kw in node.args.kwonlyargs:
        if kw.annotation:
            params.append(f"{kw.arg}: {ast.unparse(kw.annotation)}")
        else:
            params.append(kw.arg)

    if node.args.kwarg:
        if node.args.kwarg.annotation:
            params.append(f"**{node.args.kwarg.arg}: {ast.unparse(node.args.kwarg.annotation)}")
        else:
            params.append(f"**{node.args.kwarg.arg}")

    if node.args.defaults:
        # Handle defaults for positional args
        num_defaults = len(node.args.defaults)
        num_args_with_defaults = len(node.args.args) - num_defaults + len(node.args.posonlyargs)
        for i, default in enumerate(node.args.defaults):
            idx = num_args_with_defaults - len(node.args.defaults) + i
            if idx < len(params):
                # This is complex; simplified approach: attach defaults to last args
                pass

    # Simplified: just render parameters with annotations and ... for defaults
    param_strs = []
    all_args = node.args.posonlyargs + node.args.args
    for i, arg in enumerate(all_args):
        if arg.annotation:
            p = f"{arg.arg}: {ast.unparse(arg.annotation)}"
        else:
            p = arg.arg

        # Check for default
        if node.args.defaults and i >= len(all_args) - len(node.args.defaults):
            default_idx = i - (len(all_args) - len(node.args.defaults))
            if default_idx < len(node.args.defaults):
                try:
                    ast.literal_eval(node.args.defaults[default_idx])
                    p += f"={ast.unparse(node.args.defaults[default_idx])}"
                except (ValueError, TypeError):
                    p += "=..."

        param_strs.append(p)

    if node.args.kwonlyargs:
        param_strs.append("*")
        for kw in node.args.kwonlyargs:
            if kw.annotation:
                p = f"{kw.arg}: {ast.unparse(kw.annotation)}"
            else:
                p = kw.arg
            if node.args.kw_defaults and node.args.kw_defaults[kw.args.index(kw)]:
                try:
                    ast.literal_eval(node.args.kw_defaults[kw.args.index(kw)])
                    p += f"={ast.unparse(node.args.kw_defaults[kw.args.index(kw)])}"
                except (ValueError, TypeError):
                    p += "=..."
            param_strs.append(p)

    if node.args.kwarg:
        if node.args.kwarg.annotation:
            param_strs.append(f"**{node.args.kwarg.arg}: {ast.unparse(node.args.kwarg.annotation)}")
        else:
            param_strs.append(f"**{node.args.kwarg.arg}")

    sig_params = ", ".join(param_strs)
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

    # Check for duplicates or non-public
    valid_targets = []
    for t in targets:
        if t in seen_public and t not in [n for n in valid_targets]:
            # Already seen, render as ...
            return f"{t} = ...\n"

    # Check if it's a type alias
    if isinstance(node, ast.AnnAssign):
        # Check for type alias pattern: type X = ... is handled differently
        pass

    # Render each target
    result_parts = []
    for t in targets:
        if isinstance(node, ast.AnnAssign):
            ann = ast.unparse(node.annotation)
            val_str = _render_value(node.value) if node.value else ""
            if t in seen_public:
                result_parts.append(f"{t} = ...\n")
            else:
                if val_str:
                    result_parts.append(f"{t}: {ann} = {val_str}\n")
                else:
                    result_parts.append(f"{t}: {ann}\n")
        elif isinstance(node, ast.Assign):
            if t in seen_public:
                result_parts.append(f"{t} = ...\n")
            else:
                val_str = _render_value(node.value) if node.value else ""
                result_parts.append(f"{t} = {val_str}\n")

    return "".join(result_parts)


def _public_contract_module(tree: ast.Module, public_names_set: set[str]) -> str:
    """Generate the public contract stub from a module AST."""
    lines = []

    # Module docstring
    if tree.body and isinstance(tree.body[0], ast.Expr) and isinstance(tree.body[0].value, ast.Constant):
        docstring = tree.body[0].value.value
        # Format as triple-quoted string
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
        # Try to locate the module in the spec's architecture or as a unit
        arch = spec.architecture
        # Check if it's a unit (in spec.units)
        is_unit = False
        for unit_name, unit in spec.units.items():
            if unit_name == module_name or unit_name.startswith(module_name + "."):
                is_unit = True
                break

        # Determine the source file path for the module
        # For simplicity, assume standard src layout
        pkg = arch.package
        source_dir = arch.source_dir

        # Construct potential paths
        if target_name is None:
            # Module or package
            path = module_path(spec.root, source_dir, pkg, module_name)
        else:
            # Specific name in a module - we still need the module path first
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
        # Format error message like CTX-1 requires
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
                        for t in targets:
                            if isinstance(node, ast.AnnAssign):
                                val = node.value
                            else:
                                # For Assign, check if value is literal for target_name
                                val = node.value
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
            # Return a placeholder if no public names found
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
    # Write the purpose from unit.summary (folded prose)
    summary = unit.summary.strip()
    # Ensure single paragraph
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
    # Get the subpackage of the unit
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
        # Group by module and format as "from <module>: name, name"
        from collections import defaultdict

        module_names = defaultdict(list)
        for entry in depends_on:
            if "." in entry:
                mod, name = entry.rsplit(".", 1)
                module_names[mod].append(name)
            else:
                # Module itself
                pass

        import_lines = []
        processed_modules = set()
        for entry in depends_on:
            if "." in entry:
                mod, name = entry.rsplit(".", 1)
                if mod not in processed_modules:
                    # Check if this module has other names already added
                    existing = [n for e in depends_on if e.startswith(mod + ".") and e != entry]
                    names = [n for n in module_names[mod]]
                    if len(names) > 1:
                        import_lines.append(f"from {mod}: {', '.join(names)}")
                    else:
                        import_lines.append(f"from {mod}: {name}")
                    processed_modules.add(mod)
                else:
                    # Already handled in a group
                    pass
            else:
                if entry not in processed_modules:
                    import_lines.append(entry)
                    processed_modules.add(entry)

        # Rebuild properly: group entries by module
        mod_groups = {}
        for entry in depends_on:
            if "." in entry:
                mod, name = entry.rsplit(".", 1)
                if mod not in mod_groups:
                    mod_groups[mod] = []
                mod_groups[mod].append(name)
            else:
                # Standalone module
                if entry not in mod_groups:
                    mod_groups[entry] = None  # None indicates module itself

        formatted = []
        for mod, names in mod_groups.items():
            if names is None:
                formatted.append(mod)
            else:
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
        # Sort decisions by id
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

                # Rejected alternatives
                for alt in decision.alternatives:
                    lines.append(f"- rejected: {alt.option} ({alt.rejected_because})")

                # Evidence
                for evidence in decision.evidence:
                    lines.append(f"- evidence: {evidence}")

                # Assumes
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

            # Determine header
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
