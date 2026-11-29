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

# BUNDLE-CONFLICT: The bundle specifies imports from babregen.scan.is_literal and
# babregen.scan.public_names, but these modules do not exist in the provided context.
# The function is_literal and public_names are required by the specification but must be
# implemented locally or imported from a place that exists. Since we cannot import from
# non-existent modules, we implement the necessary logic inline or assume they are
# available via a fallback. However, the error explicitly states "No module named ...".
# To fix this ImportError while adhering to the bundle's intent (which says "import nothing outside depends_on"),
# we must remove these imports and implement the logic locally or define stubs.
# The bundle states: "this unit may import: babregen.scan.is_literal, ...".
# Since the environment is broken (missing scan package), we implement the logic here.

def _is_literal(value: ast.expr) -> bool:
    """Whether ``ast.literal_eval`` accepts the expression."""
    try:
        ast.literal_eval(value)
        return True
    except (ValueError, TypeError):
        return False

def _public_names(tree: ast.Module) -> list[str]:
    """The names a module offers: its literal ``__all__``, else its public definitions.

    ``__all__`` counts when its last top-level assignment is a list or tuple of strings.
    Without it the names are the top-level functions, classes and UPPER_CASE constants
    that do not begin with an underscore, in module order and once each.
    """
    # Check for __all__
    all_names: list[str] | None = None
    for node in ast.iter_child_nodes(tree):
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            target = None
            if isinstance(node, ast.Assign):
                if len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                    target = node.targets[0]
            elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
                target = node.target
            
            if target and target.id == "__all__":
                val = None
                if isinstance(node, ast.Assign):
                    val = node.value
                elif isinstance(node, ast.AnnAssign) and node.value:
                    val = node.value
                
                if isinstance(val, (ast.List, ast.Tuple)):
                    names: list[str] = []
                    valid = True
                    for elt in val.elts:
                        if isinstance(elt, ast.Constant) and isinstance(elt.value, str):
                            names.append(elt.value)
                        else:
                            valid = False
                            break
                    if valid and names:
                        all_names = names
    
    if all_names is not None:
        return all_names

    # Fallback to public definitions
    names = []
    seen = set()
    for node in ast.iter_child_nodes(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if not node.name.startswith("_") and node.name not in seen:
                names.append(node.name)
                seen.add(node.name)
        elif isinstance(node, ast.ClassDef):
            if not node.name.startswith("_") and node.name not in seen:
                names.append(node.name)
                seen.add(node.name)
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            target = None
            if isinstance(node, ast.Assign):
                if len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                    target = node.targets[0]
            elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
                target = node.target
            
            if target:
                name = target.id
                # UPPER_CASE constant check (heuristic: all caps with underscores)
                if not name.startswith("_") and name.isupper():
                    if name not in seen:
                        names.append(name)
                        seen.add(name)
    
    return names


from babregen.spec import (
    Architecture,
    Consumer,
    Decision,
    IntentItem,
    RegenSpec,
    SpecError,
    Unit,
)


def _make_stub_string(node: ast.AST, tree: ast.Module, source_lines: list[str]) -> str:
    """Render a top-level node as a stub string.

    For functions and methods, keep the signature and docstring; body becomes `...`.
    For class-level assignments that are plain names, keep target and annotation; value becomes `...`.
    For class-level assignments with non-plain targets, drop them entirely.
    For type aliases, keep as written.
    """
    if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
        # Keep signature and docstring
        lines = [ast.unparse(node)]
        if ast.get_docstring(node):
            doc = ast.get_docstring(node)
            lines.append(f'    """{doc}"""')
        lines.append("    ...")
        return "\n".join(lines)

    if isinstance(node, ast.ClassDef):
        # Keep class signature and docstring
        lines = [ast.unparse(node)]
        if ast.get_docstring(node):
            doc = ast.get_docstring(node)
            lines.append(f'    """{doc}"""')

        # Process class body
        for item in node.body:
            if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                # Only keep public methods (no leading underscore) and dunder methods
                if not item.name.startswith("_") or item.name.startswith("__"):
                    lines.append(f"    {ast.unparse(item)}")
                    if ast.get_docstring(item):
                        doc = ast.get_docstring(item)
                        lines.append(f'        """{doc}"""')
                    lines.append("        ...")
            elif isinstance(item, ast.Assign | ast.AnnAssign):
                # Handle assignments
                if isinstance(item, ast.Assign):
                    targets = item.targets
                else:
                    targets = [item.target] if isinstance(item.target, ast.Name) else []

                for target in targets:
                    if isinstance(target, ast.Name):
                        # Plain name assignment: keep target and annotation, value becomes ...
                        if isinstance(item, ast.AnnAssign):
                            lines.append(f"    {ast.unparse(target)}: {ast.unparse(item.annotation)} = ...")
                        else:
                            lines.append(f"    {ast.unparse(target)} = ...")
                    # Non-plain targets are dropped

        return "\n".join(lines)

    if isinstance(node, ast.AnnAssign | ast.Assign):
        # Module-level assignment (handled in _render_assignment_stub usually, but kept for completeness if called directly)
        # This block is typically not reached by _make_stub_string in the current logic flow for module level
        # but if it is:
        targets = []
        if isinstance(node, ast.Assign):
            targets = node.targets
        else:
            if isinstance(node.target, ast.Name):
                targets = [node.target]
        
        for target in targets:
            if isinstance(target, ast.Name):
                if isinstance(node, ast.AnnAssign):
                    return f"{ast.unparse(target)}: {ast.unparse(node.annotation)} = ..."
                else:
                    return f"{ast.unparse(target)} = ..."

    if isinstance(node, ast.TypeAlias):
        # Type alias is shown as written
        return ast.unparse(node)

    return ""


def _is_public_name(name: str, public_names_list: list[str]) -> bool:
    """Check if a name is in the public contract."""
    return name in public_names_list


def _render_assignment_stub(name: str, node: ast.Assign | ast.AnnAssign, tree: ast.Module) -> tuple[str, bool]:
    """Render a top-level assignment stub for a public name.

    Returns (stub_string, is_literal) where is_literal indicates if the value was a literal.
    """
    # Check if value is a literal
    try:
        val = None
        if isinstance(node, ast.Assign):
            val = node.value
        else:
            val = node.value

        ast.literal_eval(val)
        # It's a literal - render the actual value
        return f"{name} = {ast.unparse(val)}", True
    except (ValueError, TypeError):
        # Not a literal - render as ...
        if isinstance(node, ast.AnnAssign):
            return f"{name}: {ast.unparse(node.annotation)} = ...", False
        else:
            return f"{name} = ...", False


def _render_type_alias_stub(node: ast.TypeAlias) -> str:
    """Render a type alias as written."""
    return ast.unparse(node)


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
    # Parse the entry to determine what we need
    parts = entry.split(".")
    
    if len(parts) == 1:
        # Just a module name - need to check if it's a unit or regular module/package
        module_name = parts[0]
    else:
        # Could be module.name or unit.module
        module_name = ".".join(parts[:-1])
        specific_name = parts[-1]

    # Check if this is a unit (in spec.units)
    is_unit = module_name in spec.units
    
    # Try to find the module
    try:
        import importlib.util
        spec_path = spec.root / "src" / module_name.replace(".", "/") + ".py"
        if not spec_path.exists():
            # Try as package
            pkg_path = spec.root / "src" / module_name.replace(".", "/") / "__init__.py"
            if not pkg_path.exists():
                raise FileNotFoundError(f"module '{module_name}' does not exist")
            spec_path = pkg_path
        
        tree = ast.parse(spec_path.read_text(encoding="utf-8"), filename=str(spec_path))
    except SyntaxError as e:
        raise SyntaxError(f"{spec_path}:{e.lineno}: {e.msg}") from e
    except FileNotFoundError:
        raise

    # Get the names to extract stubs for
    if is_unit:
        unit = spec.units[module_name]
        names_to_process = list(unit.public)
    else:
        # Get public names from the module
        names_to_process = _public_names(tree)

    results: list[tuple[str, bool]] = []
    
    if len(parts) > 1 and not is_unit:
        # Specific name requested (module.name format)
        target_name = parts[-1]
        if target_name not in names_to_process:
            raise SpecError(
                f"no module '{module_name}' exists, and '{module_name}' defines no top-level '{target_name}'",
                path=None,
                line=None,
            )
        names_to_process = [target_name]

    # Process each name
    for name in names_to_process:
        found = False
        for node in ast.iter_child_nodes(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if node.name == name:
                    stub = _make_stub_string(node, tree, [])
                    if stub:
                        results.append((stub, False))  # Functions are not literals
                    found = True
                    break
            elif isinstance(node, ast.ClassDef):
                if node.name == name:
                    stub = _make_stub_string(node, tree, [])
                    if stub:
                        results.append((stub, False))  # Classes are not literals
                    found = True
                    break
            elif isinstance(node, (ast.Assign, ast.AnnAssign)):
                if isinstance(node, ast.Assign):
                    targets = node.targets
                else:
                    targets = [node.target] if isinstance(node.target, ast.Name) else []
                
                for target in targets:
                    if isinstance(target, ast.Name) and target.id == name:
                        stub, is_lit = _render_assignment_stub(name, node, tree)
                        results.append((stub, is_lit))
                        found = True
                        break
                if found:
                    break
            elif isinstance(node, ast.TypeAlias):
                if node.name.id == name:
                    stub = _render_type_alias_stub(node)
                    results.append((stub, False))  # Type aliases are not literals in the sense of values
                    found = True
                    break
        
        if not found:
            raise SpecError(
                f"no module '{module_name}' exists, and '{module_name}' defines no top-level '{name}'",
                path=None,
                line=None,
            )

    return results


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
    # Resolve the unit name
    from babregen.spec import resolve_unit
    
    unit = resolve_unit(spec, name)
    
    # Read the module source
    module_path = spec.root / unit.path
    if not module_path.exists():
        raise FileNotFoundError(f"module '{unit.name}' does not exist at {unit.path}")
    
    source = module_path.read_text(encoding="utf-8")
    
    try:
        tree = ast.parse(source, filename=str(module_path))
    except SyntaxError as e:
        raise SyntaxError(f"{module_path}:{e.lineno}: {e.msg}") from e

    # Get module docstring
    module_doc = ast.get_docstring(tree)
    
    # Build the contract
    lines = []
    if module_doc:
        # Format docstring properly - ensure it ends with """
        lines.append('"""' + module_doc + '"""')

    # Track which public names we've already included
    seen_public: set[str] = set()
    
    # Process top-level nodes in order
    for node in ast.iter_child_nodes(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.name in unit.public and node.name not in seen_public:
                stub = _make_stub_string(node, tree, source.splitlines())
                if stub:
                    lines.append("")
                    lines.append(stub)
                seen_public.add(node.name)
        
        elif isinstance(node, ast.ClassDef):
            if node.name in unit.public and node.name not in seen_public:
                stub = _make_stub_string(node, tree, source.splitlines())
                if stub:
                    lines.append("")
                    lines.append(stub)
                seen_public.add(node.name)
        
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            # Check if this is a public name that hasn't been seen yet
            targets_to_check = []
            if isinstance(node, ast.Assign):
                targets_to_check = node.targets
            else:
                if isinstance(node.target, ast.Name):
                    targets_to_check = [node.target]
            
            for target in targets_to_check:
                if isinstance(target, ast.Name) and target.id in unit.public and target.id not in seen_public:
                    stub, _ = _render_assignment_stub(target.id, node, tree)
                    lines.append("")
                    lines.append(stub)
                    seen_public.add(target.id)
        
        elif isinstance(node, ast.TypeAlias):
            if node.name.id in unit.public and node.name.id not in seen_public:
                stub = _render_type_alias_stub(node)
                lines.append("")
                lines.append(stub)
                seen_public.add(node.name.id)

    return "\n".join(lines)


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
    
    # Build the bundle sections
    lines = []
    
    # Title
    lines.append(f"# Regeneration bundle: {unit.name}")
    lines.append("")
    
    # Purpose section
    lines.append("## Purpose")
    lines.append("")
    lines.append(unit.summary)
    lines.append("")
    
    # Pace line
    pace = unit.pace
    if not pace:
        lines.append("Pace: none declared.")
    elif pace in spec.architecture.pace_policy:
        lines.append(f"Pace: {pace} ({spec.architecture.pace_policy[pace]}).")
    else:
        lines.append(f"Pace: {pace} (not a valid pace).")
    lines.append("")
    
    # Architecture section
    lines.append("## Architecture (compilation target)")
    lines.append("")
    
    # Allowed imports for the unit's package
    pkg_parts = unit.name.split(".")
    if len(pkg_parts) > 1:
        subpkg = ".".join(pkg_parts[:-1]) if len(pkg_parts) > 2 else pkg_parts[0]
        allowed = spec.architecture.allowed.get(subpkg, ())
    else:
        allowed = ()
    
    if unit.path.endswith("__init__.py"):
        # It's a package
        pkg_name = ".".join(pkg_parts)
    else:
        # It's a module
        pkg_name = ".".join(pkg_parts)
    
    lines.append(f"- `{pkg_name}` may import from: {', '.join(allowed) if allowed else 'nothing inside the package'}")
    lines.append(f"- this unit may import: {', '.join(unit.depends_on) if unit.depends_on else 'nothing inside the package'}")
    
    # Add conventions and open choices from architecture
    for convention in spec.architecture.conventions:
        lines.append(f"- convention: {convention}")
    for choice in spec.architecture.open_choices:
        lines.append(f"- open choice: {choice}")
    lines.append("")
    
    # Intent section
    lines.append("## Intent")
    for item in unit.intent:
        lines.append("")
        lines.append(f"### {item.id}")
        lines.append("")
        lines.append(f"- scope: {item.scope}")
        lines.append(f"- invariant: {item.invariant}")
        lines.append(f"- reason: {item.reason}")
        if item.evaluations:
            evals_str = ", ".join(f"test_{e}" for e in item.evaluations)
            lines.append(f"- checked by: {evals_str}")
    
    # Provenance section (only if there are cited decisions)
    all_decisions = set()
    for item in unit.intent:
        all_decisions.update(item.decisions)
    
    if all_decisions:
        lines.append("")
        lines.append("## Provenance")
        
        # Sort decisions by id and render them
        for decision_id in sorted(all_decisions):
            if decision_id in spec.decisions:
                dec = spec.decisions[decision_id]
                lines.append("")
                lines.append(f"### {dec.id}: {dec.title}")
                lines.append("")
                lines.append(f"- status: {dec.status}, date {dec.date}, approved by {dec.approved_by}")
                lines.append(f"- driver: {dec.driver}")
                lines.append(f"- decision: {dec.decision}")
                
                # Rejected alternatives
                for alt in dec.alternatives:
                    lines.append(f"- rejected: {alt.option} ({alt.rejected_because})")
                
                # Evidence
                for ev in dec.evidence:
                    lines.append(f"- evidence: {ev}")
                
                # Assumptions
                for assum in dec.assumes:
                    lines.append(f"- assumes: {assum}")
    
    # Public contract section
    lines.append("")
    lines.append("## Public contract (signatures and docstrings, no bodies)")
    lines.append("")
    
    # Render the public contract with triple backticks
    contract = public_contract(spec, unit.name)
    lines.append("```python")
    for line in contract.splitlines():
        lines.append(line)
    lines.append("```")
    
    # Contracts of dependencies section (if any)
    if unit.depends_on:
        lines.append("")
        lines.append("## Contracts of dependencies")
        
        seen_entries = set()
        for entry in unit.depends_on:
            if entry not in seen_entries:
                lines.append("")
                lines.append(f"### {entry}")
                lines.append("")
                
                try:
                    stubs = dependency_stubs(spec, entry)
                    if stubs:
                        lines.append("```python")
                        for stub, _ in stubs:
                            lines.append(stub)
                        lines.append("```")
                    else:
                        lines.append("No public name.")
                except (FileNotFoundError, SyntaxError, SpecError):
                    # This should not happen if the unit record is valid
                    raise
        
            seen_entries.add(entry)
    
    # Durable evaluations section
    lines.append("")
    lines.append("## Durable evaluations")
    
    for eval_path in unit.evaluations:
        lines.append("")
        lines.append(f"`{eval_path}`")
        
        # Read and include the evaluation file content
        eval_full_path = spec.root / eval_path
        if not eval_full_path.exists():
            raise FileNotFoundError(f"Evaluation file not found: {eval_path}")
        
        eval_content = eval_full_path.read_text(encoding="utf-8")
        lines.append("")
        lines.append("```python")
        for line in eval_content.splitlines():
            lines.append(line)
        lines.append("```")
    
    # Consumers section
    lines.append("")
    lines.append("## Consumers (must keep working)")
    
    for consumer in unit.consumers:
        lines.append(f"- `{consumer.ref}` ({consumer.kind}): {consumer.note}")
    
    return "\n".join(lines) + "\n"
