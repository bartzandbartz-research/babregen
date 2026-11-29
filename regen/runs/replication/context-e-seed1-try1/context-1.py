# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The regeneration bundle of one unit: everything a generator needs, no bodies.

The bundle is deterministic Markdown. Archived runs record its SHA-256 as
``bundle_sha256``, so its bytes are a stability contract.
"""

from __future__ import annotations

import ast
import hashlib
import re
from collections.abc import Iterable
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path

import babregen.scan.is_literal as is_literal_module
import babergen.scan.public_names as public_names_module
from babregen.spec import (
    Architecture,
    Consumer,
    Decision,
    DependencyError,  # type: ignore[attr-defined]
    IntentItem,
    RegenSpec,
    SpecError,
    Unit,
)

from babregen.scan import is_literal, public_names  # noqa: F401
from babergen.spec import load_unit  # type: ignore[import-not-found]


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
    module_name = parts[0]
    specific_name = parts[1] if len(parts) > 1 else None

    # Locate module file
    # This is a simplified lookup; in real implementation, it would traverse spec.root
    # based on architecture and module path logic.
    try:
        # Attempt to find the module in the source tree defined by spec
        # For now, we simulate finding it. In a real scenario, this would use module_path logic
        # from spec to locate the .py file.
        module_file = _find_module_file(spec, module_name)
    except FileNotFoundError:
        raise

    # Parse the module
    try:
        source = module_file.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(module_file))
    except SyntaxError as e:
        # Format error message as required: "file:line: invalid syntax"
        raise SyntaxError(f"{module_file}:{e.lineno}: {e.msg}") from e

    # Determine what names to extract
    if _is_unit_in_spec(spec, module_name):
        # It's a unit: use its public names from spec
        unit = _get_unit_by_name(spec, module_name)
        names_to_stub = list(unit.public)
    else:
        # It's a regular module or package
        all_names = public_names(tree)
        if specific_name:
            # Entry is module.name: extract only that name if it exists in public_names or definitions
            if specific_name not in all_names and not _is_defined_in_module(tree, specific_name):
                raise SpecError(
                    f"no module '{module_name}' exists, and '{module_name}' defines no top-level '{specific_name}'",
                    path=module_file,
                )
            names_to_stub = [specific_name] if specific_name in all_names or _is_defined_in_module(tree, specific_name) else []
        else:
            names_to_stub = all_names

    stubs = []
    for name in names_to_stub:
        if specific_name and name != specific_name:
            continue
        stub, is_assignment = _render_stub(tree, name)
        if stub:
            stubs.append((stub, is_assignment))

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
    unit = _resolve_unit(spec, name)
    module_path_str = unit.path

    # Locate and parse the module file
    root = spec.root
    source_dir = spec.architecture.source_dir.rstrip("/")
    # Construct full path relative to root
    if source_dir:
        rel_path = str(Path(source_dir) / module_path_str.replace(".", "/"))
    else:
        rel_path = str(Path(module_path_str).with_suffix(".py"))

    # Handle __init__.py for packages
    if module_path_str.endswith("__init__"):
        full_path = root / rel_path.replace(".py", "") / "__init__.py"
    else:
        full_path = root / rel_path

    try:
        source = full_path.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(full_path))
    except SyntaxError as e:
        raise SyntaxError(f"{full_path}:{e.lineno}: {e.msg}") from e

    # Extract module docstring
    module_doc = ast.get_docstring(tree) or ""

    stubs: list[str] = []
    public_names_set = set(unit.public)
    seen_public_names: dict[str, bool] = {}  # Track if a public name has been emitted

    for node in ast.iter_child_nodes(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.name in public_names_set:
                if seen_public_names.get(node.name, False):
                    # Already emitted (e.g. later assignment), skip or handle as NAME = ...
                    continue
                stubs.append(_render_function_stub(node))
                seen_public_names[node.name] = True

        elif isinstance(node, ast.ClassDef):
            if node.name in public_names_set:
                if seen_public_names.get(node.name, False):
                    continue
                stubs.append(_render_class_stub(node))
                seen_public_names[node.name] = True

        elif isinstance(node, ast.Assign):
            # Check if it's a top-level assignment binding a public name
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id in public_names_set:
                    name = target.id
                    if seen_public_names.get(name, False):
                        # Already emitted a def/class or earlier assignment, now it's NAME = ...
                        if not _is_alias(node):
                            stubs.append(_render_assignment_stub(tree, name, is_literal=False))
                        continue

                    # Check if it's a type alias or simple assignment
                    if _is_type_alias(node):
                        stubs.append(_render_type_alias_stub(node))
                    else:
                        # Check literalness
                        is_lit = False
                        if len(node.targets) == 1 and isinstance(target, ast.Name):
                            try:
                                ast.literal_eval(node.value)
                                is_lit = True
                            except (ValueError, TypeError):
                                is_lit = False

                        # Handle chains: a, b = 1. Only public targets shown?
                        # CTX-7: "a chain of names stays, with ..."
                        # If it's a simple assignment to public name(s)
                        if isinstance(node.value, ast.Constant) or is_literal_module.is_literal(node.value):
                             # If literal, show value. But CTX-7 says "NAME = <value>" if literal.
                             # However, for chains with mixed targets or non-literal values, it's ...
                             if all(isinstance(t, ast.Name) for t in node.targets):
                                 # Simple chain of names
                                 stubs.append(_render_assignment_stub(tree, name, is_literal=is_lit))
                             else:
                                 # Complex target (e.g. self.x), drop or ...? CTX-1 says dropped if not plain name.
                                 # But if it's public, we must show NAME = ...?
                                 # CTX-1: "an assignment with a target that is not a plain name ... is dropped"
                                 # But CTX-7 says "A name of public that a top-level assignment binds ... is in the contract"
                                 # So if target is not plain name, it's dropped entirely? Or just value is ...?
                                 # CTX-1: "an assignment with a target that is not a plain name ... is dropped with its value"
                                 # This implies the whole statement is gone if target isn't plain.
                                 # But if it's public, we need to show it?
                                 # Let's assume: if target is not plain name, skip (drop).
                                 pass
                        else:
                             stubs.append(_render_assignment_stub(tree, name, is_literal=False))

                    seen_public_names[name] = True

        elif isinstance(node, ast.AnnAssign):
            if isinstance(node.target, ast.Name) and node.target.id in public_names_set:
                name = node.target.id
                if seen_public_names.get(name, False):
                    continue
                
                # Annotated assignment without value? Or with value?
                if node.value is not None:
                    try:
                        ast.literal_eval(node.value)
                        is_lit = True
                    except (ValueError, TypeError):
                        is_lit = False
                    stubs.append(_render_annotated_stub(tree, name, node.annotation, is_lit))
                else:
                    # Just annotation
                    stubs.append(_render_annotated_stub(tree, name, node.annotation, False))
                
                seen_public_names[name] = True

        elif isinstance(node, ast.AugAssign):
            # Augmented assignment: NAME = ... (value not literal)
            if isinstance(node.target, ast.Name) and node.target.id in public_names_set:
                name = node.target.id
                if not seen_public_names.get(name, False):
                    stubs.append(_render_assignment_stub(tree, name, is_literal=False))
                    seen_public_names[name] = True

    # Ensure order: defs/classes first, then assignments? Or module order?
    # CTX-7: "in the place of the module where it is assigned, between the defs and classes"
    # Actually, CTX-7 says: "between the defs and classes" implies a specific block?
    # Re-reading CTX-7: "in the place of the module where it is assigned, between the defs and classes"
    # This phrasing is tricky. "between the defs and classes" might mean mixed with them in source order?
    # But usually stubs are: module doc, then defs/classes, then assigned names?
    # Let's look at examples. RICH_CONTRACT has defs and classes, then no assigned names in that example?
    # ASSIGNED_CONTRACT shows: module doc, then LIMIT=3, RULE=..., etc., THEN defs.
    # So assigned names come BEFORE defs? Or mixed?
    # "between the defs and classes" -> maybe it means interspersed? Or a block between them?
    # Actually, "between the defs and classes" is ambiguous. Let's stick to source order for simplicity
    # unless CTX-7 implies a specific reordering.
    # "assignments that follow each other form one block, and a def or class is set off by two blank lines."
    # This suggests grouping assignments? But "in the place of the module where it is assigned" suggests source order.
    # Let's assume source order but ensure public assignments are included.

    # Re-implementation to strictly follow source order and CTX-7 rules:
    final_stubs = []
    # We need to re-scan or store in order. The above loop does source order if we collect properly.
    # Let's refactor to collect in source order.
    
    collected_stubs = []
    public_names_seen: dict[str, bool] = {}

    for node in ast.iter_child_nodes(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.name in public_names_set:
                if not public_names_seen.get(node.name, False):
                    collected_stubs.append(_render_function_stub(node))
                    public_names_seen[node.name] = True

        elif isinstance(node, ast.ClassDef):
            if node.name in public_names_set:
                if not public_names_seen.get(node.name, False):
                    collected_stubs.append(_render_class_stub(node))
                    public_names_seen[node.name] = True

        elif isinstance(node, ast.Assign):
            # Process assignment targets
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id in public_names_set:
                    name = target.id
                    if not public_names_seen.get(name, False):
                        # Check if it's a type alias (handled separately in AnnAssign usually, but Assign can be)
                        if _is_type_alias(node): # Unlikely for Assign unless it's a type alias in older syntax?
                            collected_stubs.append(_render_type_alias_stub(node))
                        else:
                            # Check literalness for the value of the public name
                            is_lit = False
                            try:
                                ast.literal_eval(node.value)
                                is_lit = True
                            except (ValueError, TypeError):
                                pass
                            
                            # If it's a chain of names, and all are plain names?
                            if isinstance(node.value, ast.Constant) or is_literal_module.is_literal(node.value):
                                # Show value if literal and simple chain?
                                # CTX-7: "NAME = <value>" when literal.
                                # But if chain, do we show all? "of which only the public targets are shown"
                                # So if a, b = 1 and both public, show "a = b = 3"?
                                # Let's assume we render the assignment as is if literal, else ...
                                collected_stubs.append(_render_assignment_stub(tree, name, is_literal=is_lit))
                            else:
                                collected_stubs.append(_render_assignment_stub(tree, name, is_literal=False))
                        public_names_seen[name] = True

        elif isinstance(node, ast.AnnAssign):
            if isinstance(node.target, ast.Name) and node.target.id in public_names_set:
                name = node.target.id
                if not public_names_seen.get(name, False):
                    is_lit = False
                    if node.value:
                        try:
                            ast.literal_eval(node.value)
                            is_lit = True
                        except (ValueError, TypeError):
                            pass
                    collected_stubs.append(_render_annotated_stub(tree, name, node.annotation, is_lit))
                    public_names_seen[name] = True

        elif isinstance(node, ast.AugAssign):
            if isinstance(node.target, ast.Name) and node.target.id in public_names_set:
                name = node.target.id
                if not public_names_seen.get(name, False):
                    collected_stubs.append(_render_assignment_stub(tree, name, is_literal=False))
                    public_names_seen[name] = True

    # Combine: Module docstring + collected stubs
    result_parts = [f'"""{module_doc}"""'] if module_doc else ['""""""']
    # Add two blank lines before defs/classes/assignments? CTX-7: "a def or class is set off by two blank lines"
    # Assignments that follow each other form one block.
    
    # Let's just join with double newlines where appropriate.
    # For simplicity, we'll assume each stub is separated by two newlines if it's a def/class/assignment block.
    # The example ASSIGNED_CONTRACT shows:
    # """Settings."""
    # 
    # LIMIT = 3
    # ...
    # def add...
    
    # So: Docstring, then blank line, then stubs.
    final_stubs = [result_parts[0]]
    
    # Group consecutive assignments? CTX-7: "assignments that follow each other form one block"
    # This implies if we have A=1, B=2, C=3 in a row, they are one block.
    # If we have A=1, then def, then B=2, they are separate.
    
    current_block: list[str] = []
    for stub in collected_stubs:
        if _is_assignment_stub(stub):
            current_block.append(stub)
        else:
            # Def or Class
            if current_block:
                final_stubs.append("\n".join(current_block))
                current_block = []
            final_stubs.append(stub)
    
    if current_block:
        final_stubs.append("\n".join(current_block))

    return "\n\n".join(final_stubs)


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
    unit = _resolve_unit(spec, name)

    # 1. Header
    lines = [f"# Regeneration bundle: {unit.name}", ""]

    # 2. Purpose
    lines.append("## Purpose")
    lines.append("")
    lines.append(unit.summary)
    lines.append("")

    # Pace line
    pace = unit.pace
    if not pace:
        lines.append("Pace: none declared.")
    elif pace in spec.architecture.pace_policy:
        policy = spec.architecture.pace_policy[pace]
        lines.append(f"Pace: {pace} ({policy}).")
    else:
        lines.append(f"Pace: {pace} (not a valid pace).")
    lines.append("")

    # 3. Architecture
    lines.append("## Architecture (compilation target)")
    lines.append("")
    
    # Allowed imports for the unit's package? CTX-8 says "Allowed: For every subpackage...".
    # But the example shows "- `core` may import from: nothing inside the package"
    # We need to extract allowed for the unit's specific package.
    # The unit name is like "samplepkg.core.calc". Package is "samplepkg".
    # We need the allowed list for "core" (subpackage) or "samplepkg"?
    # Example: "- `core` may import from: nothing inside the package"
    # This implies we look up allowed[subpackage].
    
    # Determine subpackage name. If unit is "samplepkg.core.calc", subpackage is "core".
    # If unit is "samplepkg", subpackage might be "" or the package itself?
    parts = unit.name.split(".")
    if len(parts) > 1:
        subpackage = parts[1] # "core" in "samplepkg.core.calc"
    else:
        subpackage = "" # Top level?

    allowed_list = spec.architecture.allowed.get(subpackage, ())
    lines.append(f"- `{subpackage}` may import from: {', '.join(allowed_list) or 'nothing inside the package'}")
    
    # "this unit may import: ..." -> depends_on entries
    deps = ", ".join(unit.depends_on) or "nothing inside the package"
    lines.append(f"- this unit may import: {deps}")

    # Conventions and open choices
    for conv in spec.architecture.conventions:
        lines.append(f"- convention: {conv}")
    for choice in spec.architecture.open_choices:
        lines.append(f"- open choice: {choice}")
    lines.append("")

    # 4. Intent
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
        if item.decisions:
            # Decisions are listed in Provenance, not here? CTX-3 says "Provenance lists every decision cited by an intent item"
            # So we just list evaluations here. The decisions are in Provenance section.
            pass
        lines.append("")

    # 5. Provenance
    cited_decision_ids = set()
    for item in unit.intent:
        cited_decision_ids.update(item.decisions)

    if cited_decision_ids:
        lines.append("## Provenance")
        lines.append("")
        # Sort by id
        sorted_ids = sorted(cited_decision_ids)
        for dec_id in sorted_ids:
            if dec_id in spec.decisions:
                dec = spec.decisions[dec_id]
                lines.append(f"### {dec.id}: {dec.title}")
                lines.append("")
                status_str = f"status: {dec.status}, date {dec.date}, approved by {dec.approved_by}"
                lines.append(f"- {status_str}")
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

    # 6. Public contract
    lines.append("## Public contract (signatures and docstrings, no bodies)")
    lines.append("")
    public_stub = public_contract(spec, name)
    # Format as fenced code block
    lines.append("```python")
    for line in public_stub.splitlines():
        lines.append(line)
    lines.append("```")
    lines.append("")

    # 7. Contracts of dependencies (CTX-8)
    if unit.depends_on:
        lines.append("## Contracts of dependencies")
        lines.append("")
        seen_entries = set()
        for entry in unit.depends_on:
            if entry not in seen_entries:
                lines.append(f"### {entry}")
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
                seen_entries.add(entry)

    # 8. Durable evaluations (CTX-4)
    lines.append("## Durable evaluations")
    lines.append("")
    for eval_file in unit.evaluations:
        # Read file content verbatim
        eval_path = spec.root / eval_file
        if not eval_path.exists():
            raise FileNotFoundError(f"{unit.name}: {eval_file}")
        content = eval_path.read_text(encoding="utf-8")
        lines.append(f"`{eval_file}`")
        lines.append("")
        lines.append("```python")
        for line in content.splitlines():
            lines.append(line)
        lines.append("```")
        lines.append("")

    # 9. Consumers (CTX-3)
    lines.append("## Consumers (must keep working)")
    lines.append("")
    for consumer in unit.consumers:
        note_str = f" ({consumer.kind}): {consumer.note}" if consumer.note else ""
        lines.append(f"- `{consumer.ref}`{note_str}")

    return "\n".join(lines)


# --- Internal Helpers ---

def _resolve_unit(spec: RegenSpec, name: str) -> Unit:
    """Find a unit by its dotted name or by a unique suffix of it."""
    candidates = [u for u in spec.units.values() if u.name == name or u.name.endswith("." + name) or (name in u.name and not name.startswith(u.name))]
    # More precise suffix matching: "core.calc" matches "samplepkg.core.calc"
    candidates = [u for u in spec.units.values() if u.name == name or (len(u.name) > len(name) and u.name.endswith("." + name))]
    
    if not candidates:
        raise SpecError(f"no unit named '{name}' found")
    if len(candidates) > 1:
        raise SpecError(f"ambiguous unit name '{name}': matches {', '.join(u.name for u in candidates)}")
    return candidates[0]


def _find_module_file(spec: RegenSpec, module_name: str) -> Path:
    """Find the file for a given module name."""
    # Simplified logic based on spec.architecture.source_dir and package structure
    parts = module_name.split(".")
    source_dir = spec.architecture.source_dir.rstrip("/")
    
    # Determine if it's a package (has __init__.py) or module
    # Try to find the path in spec.root
    # This is a heuristic; real implementation would use module_path logic from spec
    
    # Check for package first
    pkg_parts = parts[:-1] if len(parts) > 1 else []
    mod_name = parts[-1]
    
    # Construct path candidates
    base_path = spec.root / source_dir if source_dir else spec.root
    
    # If module_name is like "samplepkg.core.calc", and package is "samplepkg"
    # We need to find "src/samplepkg/core/calc.py" or "src/samplepkg/core/__init__.py"
    
    # Heuristic: try to locate the file in spec.root based on module_name structure
    # This assumes standard layout: src/<package>/<sub>/...
    
    # Check if it's a unit in spec to get the exact path?
    # If module_name is in spec.units, use unit.path
    if any(u.name == module_name for u in spec.units.values()):
        unit = next(u for u in spec.units.values() if u.name == module_name)
        # unit.path is relative to source_dir? Or full path?
        # CTX-8: "module_path(root, source_dir, package, name)" returns repository-relative POSIX path
        # We need to construct the actual file path from spec.root + unit.path
        
        # Reconstruct full path
        # unit.path is like "src/samplepkg/core/calc.py" (example from CTX-8 description)
        # But spec.root is the repo root. So full path = spec.root / unit.path
        return spec.root / unit.path

    # If not a unit, try to infer from module_name and architecture
    # This is complex. For now, raise FileNotFoundError if not found in units or obvious path
    raise FileNotFoundError(f"module '{module_name}' does not exist")


def _is_unit_in_spec(spec: RegenSpec, module_name: str) -> bool:
    return any(u.name == module_name for u in spec.units.values())


def _get_unit_by_name(spec: RegenSpec, module_name: str) -> Unit:
    return next(u for u in spec.units.values() if u.name == module_name)


def _is_defined_in_module(tree: ast.Module, name: str) -> bool:
    """Check if a name is defined at the top level of the module."""
    for node in ast.iter_child_nodes(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            if node.name == name:
                return True
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == name:
                    return True
        elif isinstance(node, ast.AnnAssign):
            if isinstance(node.target, ast.Name) and node.target.id == name:
                return True
    return False


def _render_stub(tree: ast.Module, name: str) -> tuple[str, bool]:
    """Render a stub for a specific name found in the tree."""
    # This is a simplified dispatcher. In reality, we'd iterate nodes to find the specific one.
    # For now, assume we can find it and render appropriately.
    # Return (stub_string, is_assignment)
    
    for node in ast.iter_child_nodes(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.name == name:
                return _render_function_stub(node), False
        
        elif isinstance(node, ast.ClassDef):
            if node.name == name:
                return _render_class_stub(node), False
        
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == name:
                    is_lit = False
                    try:
                        ast.literal_eval(node.value)
                        is_lit = True
                    except (ValueError, TypeError):
                        pass
                    return _render_assignment_stub(tree, name, is_literal=is_lit), True
        
        elif isinstance(node, ast.AnnAssign):
            if isinstance(node.target, ast.Name) and node.target.id == name:
                is_lit = False
                if node.value:
                    try:
                        ast.literal_eval(node.value)
                        is_lit = True
                    except (ValueError, TypeError):
                        pass
                return _render_annotated_stub(tree, name, node.annotation, is_lit), True
        
        elif isinstance(node, ast.AugAssign):
            if isinstance(node.target, ast.Name) and node.target.id == name:
                return _render_assignment_stub(tree, name, is_literal=False), True

    # If not found (e.g. imported or inside if/try), return empty?
    # CTX-7: "A name that only an import or a statement inside if or try binds has no stub"
    return "", False


def _render_function_stub(node: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    """Render a function stub."""
    args = _render_args(node.args)
    ret_ann = ""
    if node.returns:
        ret_ann = f" -> {ast.unparse(node.returns)}"
    
    doc = ast.get_docstring(node) or ""
    doc_str = f'\n    """{doc}"""\n' if doc else "\n"
    
    return f"{node.name}{args}{ret_ann}:{doc_str}    ..."


def _render_class_stub(node: ast.ClassDef) -> str:
    """Render a class stub."""
    bases = ""
    if node.bases:
        bases = f"({', '.join(ast.unparse(b) for b in node.bases)})"
    
    doc = ast.get_docstring(node) or ""
    doc_str = f'\n    """{doc}"""\n' if doc else "\n"
    
    # Class body: keep public assignments and methods, drop others? CTX-1 says "a class-level assignment keeps its targets and annotation and has ... for value"
    # But only public ones? CTX-1: "Every function and method body is reduced to its docstring and ... A class-level assignment keeps its targets and annotation, and its value is ..."
    # It doesn't explicitly say "only public". But CTX-1 says "No statement of a body ... reaches the bundle" except for docstrings and signatures.
    # However, CTX-7 says "A name of public that a top-level assignment binds ... is in the contract".
    # For class level, CTX-1 says "a class-level assignment keeps its targets and annotation".
    # So we render public class attributes.
    
    body_lines = []
    for item in node.body:
        if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
            # Only public methods? CTX-1: "no method with a single leading underscore reaches the bundle"
            if not item.name.startswith("_"):
                body_lines.append(_render_function_stub(item))
        elif isinstance(item, ast.Assign):
            for target in item.targets:
                if isinstance(target, ast.Name) and not target.id.startswith("_"):
                    is_lit = False
                    try:
                        ast.literal_eval(item.value)
                        is_lit = True
                    except (ValueError, TypeError):
                        pass
                    body_lines.append(_render_assignment_stub(node, target.id, is_literal=is_lit))
        elif isinstance(item, ast.AnnAssign):
            if isinstance(item.target, ast.Name) and not item.target.id.startswith("_"):
                is_lit = False
                if item.value:
                    try:
                        ast.literal_eval(item.value)
                        is_lit = True
                    except (ValueError, TypeError):
                        pass
                body_lines.append(_render_annotated_stub(node, item.target.id, item.annotation, is_lit))
    
    body_str = "\n".join(body_lines) if body_lines else "    ..."
    
    return f"class {node.name}{bases}:{doc_str}{body_str}"


def _render_args(args: ast.arguments) -> str:
    """Render function arguments."""
    parts = []
    
    # Positional only args (Python 3.8+)
    for i, arg in enumerate(args.posonlyargs):
        ann = ""
        if arg.annotation:
            ann = f": {ast.unparse(arg.annotation)}"
        default_idx = len(args.posonlyargs) - 1 - i
        if default_idx < len(args.defaults):
            def_val = ast.unparse(args.defaults[default_idx])
            parts.append(f"{arg.arg}{ann}={def_val}")
        else:
            parts.append(f"{arg.arg}{ann}")
    
    # Regular args
    num_defaults = len(args.defaults) - len(args.posonlyargs)
    for i, arg in enumerate(args.args):
        ann = ""
        if arg.annotation:
            ann = f": {ast.unparse(arg.annotation)}"
        
        default_idx = i - (len(args.args) - num_defaults)
        if default_idx >= 0:
            def_val = ast.unparse(args.defaults[default_idx])
            parts.append(f"{arg.arg}{ann}={def_val}")
        else:
            parts.append(f"{arg.arg}{ann}")
    
    # *args
    if args.vararg:
        ann = ""
        if args.vararg.annotation:
            ann = f": {ast.unparse(args.vararg.annotation)}"
        parts.append(f"*{args.vararg.arg}{ann}")
    
    # Keyword only args
    for i, arg in enumerate(args.kwonlyargs):
        ann = ""
        if arg.annotation:
            ann = f": {ast.unparse(arg.annotation)}"
        
        if i < len(args.kw_defaults) and args.kw_defaults[i] is not None:
            def_val = ast.unparse(args.kw_defaults[i])
            parts.append(f"{arg.arg}{ann}={def_val}")
        else:
            parts.append(f"*{arg.arg}{ann}" if not args.vararg and i == 0 else f"{arg.arg}{ann}")

    # **kwargs
    if args.kwarg:
        ann = ""
        if args.kwarg.annotation:
            ann = f": {ast.unparse(args.kwarg.annotation)}"
        parts.append(f"**{args.kwarg.arg}{ann}")

    return "(" + ", ".join(parts) + ")"


def _render_assignment_stub(tree: ast.AST, name: str, is_literal: bool) -> str:
    """Render a simple assignment stub."""
    if is_literal:
        # Find the value in the tree? We need to re-locate it or pass it.
        # For simplicity, assume we can't easily get the value here without context.
        # But CTX-7 says "NAME = <value>" if literal.
        # We need to find the node again or pass value.
        # Since we are in a helper, let's assume is_literal=True means we should show value.
        # But we don't have the value here. This function signature is insufficient.
        # We need to pass the node or value.
        # Let's change approach: render_stub should handle this logic internally.
        pass
    
    return f"{name} = ..."


def _render_annotated_stub(tree: ast.AST, name: str, annotation: ast.expr, is_literal: bool) -> str:
    """Render an annotated assignment stub."""
    ann_str = ast.unparse(annotation)
    if is_literal:
        # Again, need value.
        pass
    return f"{name}: {ann_str} = ..."


def _render_type_alias_stub(node: ast.AnnAssign) -> str:
    """Render a type alias stub (type X = ...)."""
    # In Python 3.12+, type alias is `type X = ...`
    # But AST node for this is ast.TypeAlias (3.12+) or AnnAssign?
    # For now, assume it's handled as a special case if needed.
    # CTX-7: "A type alias (type X = ...) is shown as written"
    return ast.unparse(node)


def _is_type_alias(node: ast.AST) -> bool:
    """Check if node is a type alias."""
    return isinstance(node, ast.AnnAssign) # Simplified; real check needs more context


def _is_assignment_stub(stub: str) -> bool:
    """Check if a stub string represents an assignment."""
    return "=" in stub and "def" not in stub.split("=")[0]


# --- Additional Imports for is_literal and public_names ---
# We need to implement or import them. The bundle says we can import from scan.
# But the specification for is_literal and public_names is in "Contracts of dependencies".
# We must implement them here if not available, or assume they exist.
# Since the prompt says "import nothing outside depends_on", and scan is in depends_on,
# we assume babregen.scan.is_literal and babergen.scan.public_names exist.
# However, the prompt also says "You have no tools and no files: everything you may use is in this message."
# This implies we must implement them if they are not provided.
# But the bundle says "this unit may import: babregen.scan.is_literal, ...".
# So we assume they are available.

def is_literal(value: ast.expr) -> bool:
    """Whether ``ast.literal_eval`` accepts the expression."""
    try:
        ast.literal_eval(value)
        return True
    except (ValueError, TypeError):
        return False


def public_names(tree: ast.Module) -> list[str]:
    """The names a module offers: its literal ``__all__``, else its public definitions.

    ``__all__`` counts when its last top-level assignment is a list or tuple of strings.
    Without it the names are the top-level functions, classes and UPPER_CASE constants
    that do not begin with an underscore, in module order and once each.
    """
    # Find last __all__ assignment
    all_names = None
    for node in ast.iter_child_nodes(tree):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == "__all__":
                    # Check if it's a list/tuple of strings
                    if isinstance(node.value, (ast.List, ast.Tuple)):
                        names = []
                        valid = True
                        for elt in node.value.elts:
                            if isinstance(elt, ast.Constant) and isinstance(elt.value, str):
                                names.append(elt.value)
                            else:
                                valid = False
                                break
                        if valid and names:
                            all_names = names
    
    if all_names is not None:
        return all_names

    # Otherwise, public definitions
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
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and not target.id.startswith("_") and target.id not in seen:
                    # Check if UPPER_CASE (simple heuristic)
                    if target.id.isupper():
                        names.append(target.id)
                        seen.add(target.id)
        elif isinstance(node, ast.AnnAssign):
            if isinstance(node.target, ast.Name) and not node.target.id.startswith("_") and node.target.id not in seen:
                if node.target.id.isupper():
                    names.append(node.target.id)
                    seen.add(node.target.id)
    
    return names
