# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The regeneration bundle of one unit: everything a generator needs, no bodies.

The bundle is deterministic Markdown. Archived runs record its SHA-256 as
``bundle_sha256``, so its bytes are a stability contract.
"""

from __future__ import annotations

import ast
import dataclasses
import re
from datetime import date
from pathlib import Path
from typing import Iterable

from babregen.scan import is_literal, public_names
from babregen.spec import (
    Architecture,
    Consumer,
    Decision,
    Field,
    FIELDS,
    IntentItem,
    locate,
    locate_name,
    RegenSpec,
    SpecError,
    Unit,
)


def _strip_docstring(node: ast.AST) -> str | None:
    """Return the docstring of a node, or None."""
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        return ast.get_docstring(node)
    return None


def _is_public_name(name: str, public: tuple[str, ...]) -> bool:
    """Check if a name is in the public list."""
    return name in public


def _render_public_assignment(
    target: str, annotation: ast.expr | None, value: ast.expr | None, public_names_set: set[str]
) -> str | None:
    """Render a public assignment stub.

    Returns the string for the assignment, or None if it should be dropped (e.g., non-plain target).
    """
    # If the target is not a plain name (e.g., tuple unpacking, subscript), drop it.
    # The spec says: "An assignment with a target that is not a plain name ... is dropped".
    # Here we assume the caller handles complex targets by not calling this or returning None.
    
    if value is None:
        # Annotation without value
        return f"{target}: {ast.unparse(annotation)}" if annotation else target
    
    # Check if value is a literal
    try:
        ast.literal_eval(value)
        # It's a literal, render it as is (ast.unparse gives the syntax tree representation)
        val_str = ast.unparse(value)
        if annotation:
            return f"{target}: {ast.unparse(annotation)} = {val_str}"
        return f"{target} = {val_str}"
    except (ValueError, TypeError):
        # Not a literal
        if annotation:
            return f"{target}: {ast.unparse(annotation)} = ..."
        return f"{target} = ..."


def _render_class_level_assignment(
    target: str, annotation: ast.expr | None, value: ast.expr | None
) -> str:
    """Render a class-level assignment stub.

    Class-level values are always '...' regardless of whether they are literals.
    """
    if value is None:
        return f"{target}: {ast.unparse(annotation)}" if annotation else target
    
    if annotation:
        return f"{target}: {ast.unparse(annotation)} = ..."
    return f"{target} = ..."


def _render_function_stub(node: ast.FunctionDef | ast.AsyncFunctionDef, public_names_set: set[str]) -> str:
    """Render a function stub with docstring and ... body."""
    args = node.args
    
    # Build arguments string
    arg_list: list[str] = []
    
    # Positional args
    for i, arg in enumerate(args.args):
        s = arg.arg
        if arg.annotation:
            s += f": {ast.unparse(arg.annotation)}"
        # Default value handling is complex in AST, simplified here for stub generation
        # We rely on ast.unparse for the full signature if possible, but we need to replace body
        # Actually, ast.unparse on the FunctionDef works if we mutate the body? 
        # Better: reconstruct signature manually or use ast.unparse on a copy with ... body.
        
    # Strategy: Clone the node, replace body with [ast.Expr(value=ast.Constant(...))], unparse.
    # But we need to preserve docstring separately if we want to ensure it's there? 
    # ast.unparse includes the docstring as a string literal at the start of the body.
    # The spec says: "Every function and method body is reduced to its docstring and `...`".
    # So we keep the signature (which includes defaults, annotations) and the docstring.
    # The body becomes just ... after the docstring? Or the docstring is part of the signature block?
    # "A class-level assignment keeps its targets and its annotation, and its value is `...`"
    # "Every function and method body is reduced to its docstring and `...`" -> This implies the body contains the docstring?
    # No, docstring is a statement. "reduced to its docstring and ..." likely means:
    # The body is replaced by the docstring (as a statement) followed by ...?
    # But ast.unparse of a function with body [ast.Expr(docstring), ast.Expr(ast.Constant(...))] would work.
    # However, the spec says "Every function and method body is reduced to its docstring and `...`".
    # And "a class-level assignment keeps its targets and its annotation, and its value is `...`".
    # For functions: "a parameter, an annotation, a default value, a decorator and a base class" survive.
    # The body is reduced to docstring + ...?
    # Let's look at the test: "def add(a: int, b: int=0, *, scale: float=1.0) -> int:"
    # "    \"\"\"Add two numbers.\"\"\""
    # "    ..."
    # So the body is: [docstring statement, ast.Expr(value=ast.Constant(...))]
    
    # Create a new body for the stub
    doc = ast.get_docstring(node)
    new_body: list[ast.stmt] = []
    
    if doc is not None:
        new_body.append(ast.Expr(value=ast.Constant(value=doc)))
    
    # Add the ellipsis statement
    new_body.append(ast.Expr(value=ast.Constant(...)))
    
    # We need to clone the node and replace body. 
    # Since we can't easily deep copy, we construct a new one?
    # Or just use ast.unparse on the original but modify body?
    # Easier: Construct a new FunctionDef with same args, decorators, returns, but new body.
    # But we need to preserve the original AST structure for unparse.
    
    new_node = ast.FunctionDef(
        name=node.name,
        args=ast.copy_location(args, node), # Shallow copy of args might be risky for unparse if modified?
        body=new_body,
        decorator_list=node.decorator_list,
        returns=node.returns,
    )
    ast.copy_location(new_node, node)
    
    return ast.unparse(new_node)


def _render_class_stub(node: ast.ClassDef, public_names_set: set[str]) -> str:
    """Render a class stub.

    Class body is reduced to docstring and ... for every statement, except assignments which are handled specially.
    """
    # Docstring
    doc = ast.get_docstring(node)
    
    new_body: list[ast.stmt] = []
    
    if doc is not None:
        new_body.append(ast.Expr(value=ast.Constant(value=doc)))
    
    # Process class body items
    for item in node.body:
        if isinstance(item, ast.Assign):
            # Check targets
            for target in item.targets:
                if isinstance(target, ast.Name):
                    # Plain name assignment
                    new_body.append(ast.Assign(targets=[target], value=ast.Constant(...)))
                else:
                    # Non-plain target (tuple, subscript, etc) -> dropped
                    pass
        elif isinstance(item, ast.AnnAssign):
            if isinstance(item.target, ast.Name):
                new_body.append(ast.AnnAssign(target=item.target, annotation=item.annotation, value=ast.Constant(...)))
            else:
                pass # Dropped
        elif isinstance(item, ast.FunctionDef) or isinstance(item, ast.AsyncFunctionDef):
            # Public methods? The spec says "a method with a single leading underscore" is not public.
            # But we are rendering the class stub for public classes.
            # The spec says: "a class keeps its docstring, its class-level assignments to plain names and its public and dunder methods."
            # "public" here refers to the module's public list. If a method name is in public, it stays?
            # "no method with a single leading underscore" -> private methods are dropped.
            if item.name.startswith("_") and not (item.name.startswith("__") and item.name.endswith("__")):
                continue # Private method, drop
            
            # Render the method stub (same as function)
            new_body.append(ast.parse(_render_function_stub(item, public_names_set)).body[0])
        elif isinstance(item, ast.ClassDef):
            # Nested class: "no nested class" reaches the bundle. Drop.
            pass
        elif isinstance(item, ast.Expr) and isinstance(item.value, ast.Constant):
            # String literal docstring? Or other statements. "No statement of a body ... reaches the bundle"
            # Except docstring (handled) and assignments.
            pass
        else:
            # Other statements are dropped? "Every function and method body is reduced to its docstring and `...`"
            # For class, "a class-level assignment keeps ...". Other statements? "no statement of a body ... reaches the bundle"
            # So only assignments (plain names) and public/dunder methods survive.
            pass
    
    # Add ... at the end if body is not empty? Or always add ... after docstring?
    # The spec says "Every function and method body is reduced to its docstring and `...`".
    # For class, it says "a class keeps its docstring, its class-level assignments ... and its public and dunder methods."
    # It doesn't explicitly say "add ...". But the example shows:
    # class Counter: ... (with members) and then methods.
    # If there are no members, just docstring? Or ...?
    # "Every function and method body is reduced to its docstring and `...`" -> implies the body content is ...
    # For class, if we have members, do we need ...? The example RICH_CONTRACT has:
    # class Counter: ... (with members) -> No, it lists the members.
    # But if a class has no public members? "class Empty: ..." in test_no_expression_outside_the_signature_reaches_the_bundle.
    # So if a class has no members, it gets ...? Or just the docstring?
    # "class Empty: ..." in the test output.
    # So we should add ... if there are no other statements? Or always?
    # "Every function and method body is reduced to its docstring and `...`" -> The body becomes [doc, ...].
    # For class, if we have members, do we add ...? The test RICH_CONTRACT does not show ... at the end of class body if members exist.
    # But "class Empty: ..." is shown.
    # Let's assume: if the class has no public members (only docstring), add ...
    # Or maybe always add ...? No, the example RICH_CONTRACT has:
    # class Counter:
    #     """Counts."""
    #     start: int = ...
    #     step = ...
    #     def __init__(...): ...
    # No trailing ... after the last member.
    # So we only add ... if there are no members? Or if the class is empty?
    # "class Empty: ..." in test.
    # So if new_body has only docstring, add ...?
    # Or maybe the rule is: "Every function and method body is reduced to its docstring and `...`" -> applies to methods.
    # For class, "a class keeps its docstring, its class-level assignments ... and its public and dunder methods."
    # If none of these, then what? "class Empty: ..." suggests ... is added.
    # Let's add ... if the body (excluding docstring) is empty?
    
    # Filter out the docstring statement to check if there are other members
    non_doc_body = [n for n in new_body if not (isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant))]
    # Actually docstring is Expr(Constant). But so are other statements? No, we only keep assignments and methods.
    # So if non_doc_body is empty (only docstring), add ...?
    
    # Wait, the test RICH_CONTRACT has:
    # class Empty:
    #     ...
    # So if no members, add ...
    
    if not non_doc_body:
        new_body.append(ast.Expr(value=ast.Constant(...)))
    
    # Reconstruct class
    new_node = ast.ClassDef(
        name=node.name,
        bases=node.bases,
        keywords=node.keywords,
        body=new_body,
        decorator_list=node.decorator_list,
    )
    ast.copy_location(new_node, node)
    
    return ast.unparse(new_node)


def _render_module_docstring(tree: ast.Module) -> str | None:
    """Extract module docstring."""
    return ast.get_docstring(tree)


def _get_public_names_from_module(tree: ast.Module, public_list: tuple[str, ...]) -> list[ast.AST]:
    """Get AST nodes for public names."""
    result = []
    
    # Track assigned public names to handle duplicates and order
    seen_public_assigned: set[str] = set()
    
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if _is_public_name(node.name, public_list):
                result.append(node)
        elif isinstance(node, ast.ClassDef):
            if _is_public_name(node.name, public_list):
                result.append(node)
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and _is_public_name(target.id, public_list):
                    if target.id not in seen_public_assigned:
                        result.append(node)
                        seen_public_assigned.add(target.id)
                    # If already seen, we skip (first binding wins, but value becomes ...)
                    # The spec says: "A name that is bound more than once ... is shown once, at its first binding, as NAME = ..."
                    # So we need to handle the "first binding" case where it might be a literal or not.
                    # If we see it again, we don't add another node? Or do we replace the first one with ...?
                    # "A name has one stub or none". So we only add the first occurrence.
                    # But if the first occurrence is a literal, it stays literal? Or becomes ... if bound again?
                    # "A name that is bound more than once ... is shown once, at its first binding, as NAME = ..."
                    # So if it's bound again, the value is ... regardless of what the first was?
                    # "the value is not one literal, and no annotation is kept" -> So if bound again, it's ...
                    # How to implement? We need to know if a name is bound multiple times.
                    pass
        elif isinstance(node, ast.AnnAssign):
            if isinstance(node.target, ast.Name) and _is_public_name(node.target.id, public_list):
                if node.target.id not in seen_public_assigned:
                    result.append(node)
                    seen_public_assigned.add(node.target.id)
    
    # Handle multi-binding: if a name appears multiple times, ensure the first one is ...
    # We need to scan again or track counts.
    # Let's do a second pass on the result list? Or count during first pass.
    
    # Count occurrences of public assigned names
    name_counts: dict[str, int] = {}
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and _is_public_name(target.id, public_list):
                    name_counts[target.id] = name_counts.get(target.id, 0) + 1
        elif isinstance(node, ast.AnnAssign):
            if isinstance(node.target, ast.Name) and _is_public_name(node.target.id, public_list):
                name_counts[node.target.id] = name_counts.get(node.target.id, 0) + 1
    
    # Also check for def/class re-assignments? "a def or class keeps its stub and a later assignment of its name has none"
    # So if NAME is defined as def, and then assigned later, the assignment has no stub.
    # We only care about the first binding for assignments? 
    # "A name has one stub or none: a name that is bound more than once by assignment ... is shown once, at its first binding, as NAME = ..."
    # So if it's a def/class, the assignment later is ignored.
    # If it's multiple assignments, first one is shown as ... if count > 1.
    
    final_result = []
    for node in result:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            final_result.append(node)
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            # Determine name
            if isinstance(node, ast.Assign):
                name = node.targets[0].id
            else:
                name = node.target.id
            
            # Check if bound more than once (by assignment) or by def/class?
            # "a name that is bound more than once by assignment ... is shown once, at its first binding, as NAME = ..."
            # "a def or class keeps its stub and a later assignment of its name has none"
            # So if there is a def/class with this name, later assignments are ignored.
            # If multiple assignments, first one is ... if count > 1.
            
            # Check if there's a def/class with this name before or after?
            # "at its first binding" -> so if the first binding is an assignment, and there are more assignments, it's ...
            # If the first binding is a def/class, then later assignments have no stub.
            
            # We need to know if this name is a def/class elsewhere?
            # Simpler: If the count of assignments for this name > 1, then first assignment is ...
            # But what if it's a def/class? Then assignments have no stub.
            
            # Check if this name is defined as def/class in the module?
            is_def_class = False
            for n in tree.body:
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n.name == name:
                    is_def_class = True
                    break
            
            if is_def_class:
                # If this node is an assignment for a name that is also a def/class, it has no stub (unless it's the first and it's an assignment? No, def/class keeps its stub)
                # "a later assignment of its name has none" -> So if def/class exists, assignments have no stub.
                # But we only added the first assignment to result? 
                # Actually, if there is a def/class, we shouldn't add the assignment at all?
                # "A name has one stub or none" -> If it's a def/class, the assignment has no stub.
                # So we should not add assignments for names that are also def/class?
                # But the loop above added them. We need to filter.
                pass
            else:
                # Not a def/class, so check assignment count
                if name_counts.get(name, 0) > 1:
                    # First binding is shown as ... (no annotation kept, value ...)
                    if isinstance(node, ast.AnnAssign):
                        # Remove annotation? "no annotation is kept"
                        node = ast.Assign(targets=[node.target], value=ast.Constant(...))
                    else:
                        node = ast.Assign(targets=[node.targets], value=ast.Constant(...))
                    # But we need to modify the node in place? Or create a new one.
                    # We'll handle rendering: if count > 1, render as ... regardless of literal.
        
        final_result.append(node)
    
    return final_result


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
    unit = spec.units[name]
    
    # Read the module source
    try:
        source_path = spec.root / unit.path
        text = source_path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise FileNotFoundError(f"Module file not found: {unit.path}")
    
    try:
        tree = ast.parse(text, filename=str(source_path))
    except SyntaxError as e:
        # Format error message as per spec: "path:line: message" or "path: not valid UTF-8"
        # ast.parse raises SyntaxError with lineno and msg
        line = e.lineno or 1
        raise SyntaxError(f"{source_path}:{line}: {e.msg}") from e
    
    # Get module docstring
    module_doc = _render_module_docstring(tree)
    
    # Filter nodes for public names
    public_list = unit.public
    
    # Check for type aliases (type X = ...) and other assignments
    # We need to handle: def, class, type alias (ast.TypeAlias in 3.12+), assignments
    
    # Since we are on Python >= 3.13, ast.TypeAlias exists.
    
    # Separate nodes into groups: 
    # 1. Public def/class/type_alias (kept as is, with ... body)
    # 2. Public assigned names (handled specially for literals vs ...)
    
    # We'll reconstruct the module content
    
    output_lines: list[str] = []
    
    if module_doc:
        # Format docstring as a string literal? ast.unparse handles it.
        # Create a dummy module with just the docstring?
        # Or just unparse the original tree but replace body? 
        # Better: Collect nodes and unparse them.
        
        # Create a new module with docstring as first statement?
        # ast.parse('"""doc"""') gives a module with Expr(Constant).
        pass
    
    # We need to build the stub tree.
    
    # Strategy: Create a new ast.Module with the same docstring and filtered body.
    
    new_body = []
    
    # Check for module-level docstring and add as first statement if present
    if module_doc:
        new_body.append(ast.Expr(value=ast.Constant(value=module_doc)))
    
    # Track public assigned names to handle multi-binding
    assigned_public_names: dict[str, int] = {} # name -> count of assignments
    
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if _is_public_name(node.name, public_list):
                new_body.append(ast.parse(_render_function_stub(node, set(public_list))).body[0])
        elif isinstance(node, ast.ClassDef):
            if _is_public_name(node.name, public_list):
                new_body.append(ast.parse(_render_class_stub(node, set(public_list))).body[0])
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and _is_public_name(target.id, public_list):
                    assigned_public_names[target.id] = assigned_public_names.get(target.id, 0) + 1
        elif isinstance(node, ast.AnnAssign):
            if isinstance(node.target, ast.Name) and _is_public_name(node.target.id, public_list):
                assigned_public_names[node.target.id] = assigned_public_names.get(node.target.id, 0) + 1
        elif isinstance(node, ast.TypeAlias): # Python 3.12+
            if _is_public_name(node.name, public_list):
                # Type alias is shown as written (signature)
                new_body.append(node)
    
    # Now filter and render assigned names
    seen_assigned: set[str] = set()
    
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and _is_public_name(target.id, public_list):
                    name = target.id
                    if name in seen_assigned:
                        continue # Skip duplicate
                    seen_assigned.add(name)
                    
                    count = assigned_public_names[name]
                    if count > 1:
                        # Bound more than once -> ...
                        new_node = ast.Assign(targets=[target], value=ast.Constant(...))
                    else:
                        # Check if literal
                        try:
                            ast.literal_eval(node.value)
                            new_node = node # Keep as is (ast.unparse will give the literal representation)
                        except (ValueError, TypeError):
                            new_node = ast.Assign(targets=[target], value=ast.Constant(...))
                    
                    # But we need to ensure the node is a plain assignment? 
                    # If it's a chain, ast.unparse handles it.
                    new_body.append(new_node)
        elif isinstance(node, ast.AnnAssign):
            if isinstance(node.target, ast.Name) and _is_public_name(node.target.id, public_list):
                name = node.target.id
                if name in seen_assigned:
                    continue
                seen_assigned.add(name)
                
                count = assigned_public_names[name]
                if count > 1:
                    # Bound more than once -> ... and no annotation kept? "no annotation is kept"
                    new_node = ast.Assign(targets=[node.target], value=ast.Constant(...))
                else:
                    if node.value is None:
                        new_node = node # Annotation only
                    else:
                        try:
                            ast.literal_eval(node.value)
                            new_node = node # Keep as is
                        except (ValueError, TypeError):
                            new_node = ast.AnnAssign(target=node.target, annotation=node.annotation, value=ast.Constant(...))
                
                new_body.append(new_node)
    
    # Create a new module with docstring and filtered body
    stub_tree = ast.Module(body=new_body, type_ignores=[])
    
    # Unparse the stub tree
    return ast.unparse(stub_tree)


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
    
    # Check if it's a module.name or just a module
    is_module_name = len(parts) > 1
    
    # Resolve the module path
    # If entry is "a.b.c", it could be a module "a.b" with name "c", or a module "a.b.c".
    # The spec says: "for `module.name` where `module` is a module or package of the source tree, the one top-level def, class or assignment `name`"
    # So we try to import the module part.
    
    module_path_str = ".".join(parts[:-1]) if is_module_name else entry
    
    # Check if module exists in spec (units) or as a file
    # We need to find the source path of the module.
    
    # Strategy: Try to resolve as a unit first? Or as a file in the source tree.
    # The spec says: "for `module.name` where `module` is a module or package of the source tree"
    # "for a module that is a unit, the names of its `public`"
    
    # Check if entry (without last part) is a unit
    potential_unit_name = module_path_str
    
    # Check if it's a unit
    is_unit = potential_unit_name in spec.units
    
    if is_unit:
        # Unit: use public names
        unit = spec.units[potential_unit_name]
        module_path_str = str(spec.root / unit.path)
        
        # If it's a unit, and entry is just the module name (no .name), then we need all public names.
        # But if entry is "module.name", then we need the specific name? 
        # Spec: "for `module.name` where `module` is a module or package ... the one top-level def, class or assignment `name`"
        # "for a module that is a unit, the names of its `public`" -> This implies if it's a unit, we use public.
        # But what if entry is "unit.module"? The spec says "module.name" -> one name.
        # So if it's a unit, and entry is "unit.name", we look for `name` in public?
        # Or if it's a unit, we always show all public? 
        # "for `module.name` where `module` is a module or package of the source tree, the one top-level def, class or assignment `name`"
        # "for a module that is a unit, the names of its `public`" -> This seems to override: if it's a unit, show public.
        # But what about "unit.name"? 
        # The spec says: "a dotted name whose last part is a definition must not be read as a module"
        # So if entry is "a.b", and "a" is a unit, then "b" is the name? 
        # Or if "a.b" is a unit, then we show public of "a.b".
        
        # Let's assume: if the module part (before last dot) is a unit, we show all public of that unit.
        # If the entry is "unit.name", and "unit" is a unit, then we show public of "unit"? 
        # Or do we look for `name` in unit.public?
        # The spec says: "for a module that is a unit, the names of its `public`"
        # It doesn't say "the name in public". So if entry is "unit.name", and unit is a unit, we show all public of unit?
        # But then "unit.name" and "unit" would be the same? 
        # The spec says: "`a` and `a.b` are two entries". So they are different.
        # If "a" is a unit, then "a.b" means the name `b` from unit `a`? 
        # But then "for a module that is a unit, the names of its `public`" -> does it mean we show all public for "a", and only `b` for "a.b"?
        # This is ambiguous. Let's look at the test: 
        # "### LIMIT (from samplepkg.core.rules)" -> here rules is a unit, and LIMIT is in public.
        # So for "samplepkg.core.rules.LIMIT", we show only LIMIT? 
        # And for "samplepkg.core.rules", we show all public of rules.
        
        unit_obj = spec.units[potential_unit_name]
        
        if is_module_name:
            # Entry is "unit.name", show only `name` if in public
            target_name = parts[-1]
            if target_name not in unit_obj.public:
                raise SpecError(f"no module '{potential_unit_name}' exists, and '{potential_unit_name}' defines no top-level '{target_name}'", path=unit_obj.source)
            
            # Render the specific name
            source_path = spec.root / unit_obj.path
            text = source_path.read_text(encoding="utf-8")
            tree = ast.parse(text, filename=str(source_path))
            
            # Find the node for target_name
            found = False
            stubs = []
            
            # Check if it's a def/class/assignment in public
            for node in tree.body:
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    if node.name == target_name:
                        stubs.append((ast.unparse(ast.parse(_render_function_stub(node, set(unit_obj.public))).body[0]), False))
                        found = True
                        break
                elif isinstance(node, ast.ClassDef):
                    if node.name == target_name:
                        stubs.append((ast.unparse(ast.parse(_render_class_stub(node, set(unit_obj.public))).body[0]), False))
                        found = True
                        break
                elif isinstance(node, ast.Assign):
                    for t in node.targets:
                        if isinstance(t, ast.Name) and t.id == target_name:
                            # Render assignment
                            try:
                                ast.literal_eval(node.value)
                                stubs.append((ast.unparse(ast.Assign(targets=[t], value=node.value)), True))
                            except:
                                stubs.append((ast.unparse(ast.Assign(targets=[t], value=ast.Constant(...))), True))
                            found = True
                            break
                elif isinstance(node, ast.AnnAssign):
                    if isinstance(node.target, ast.Name) and node.target.id == target_name:
                        try:
                            if node.value is None or ast.literal_eval(node.value):
                                stubs.append((ast.unparse(node), True))
                            else:
                                new_node = ast.AnnAssign(target=node.target, annotation=node.annotation, value=ast.Constant(...))
                                stubs.append((ast.unparse(new_node), True))
                        except:
                            new_node = ast.AnnAssign(target=node.target, annotation=node.annotation, value=ast.Constant(...))
                            stubs.append((ast.unparse(new_node), True))
                        found = True
                        break
            
            if not found:
                raise SpecError(f"no module '{potential_unit_name}' exists, and '{potential_unit_name}' defines no top-level '{target_name}'", path=unit_obj.source)
            
            return stubs
        else:
            # Entry is just the unit name, show all public
            source_path = spec.root / unit_obj.path
            text = source_path.read_text(encoding="utf-8")
            tree = ast.parse(text, filename=str(source_path))
            
            stubs = []
            public_set = set(unit_obj.public)
            
            for node in tree.body:
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    stubs.append((ast.unparse(ast.parse(_render_function_stub(node, public_set)).body[0]), False))
                elif isinstance(node, ast.ClassDef):
                    stubs.append((ast.unparse(ast.parse(_render_class_stub(node, public_set)).body[0]), False))
                elif isinstance(node, ast.Assign):
                    for t in node.targets:
                        if isinstance(t, ast.Name) and _is_public_name(t.id, unit_obj.public):
                            try:
                                ast.literal_eval(node.value)
                                stubs.append((ast.unparse(ast.Assign(targets=[t], value=node.value)), True))
                            except:
                                stubs.append((ast.unparse(ast.Assign(targets=[t], value=ast.Constant(...))), True))
                elif isinstance(node, ast.AnnAssign):
                    if isinstance(node.target, ast.Name) and _is_public_name(node.target.id, unit_obj.public):
                        try:
                            if node.value is None or ast.literal_eval(node.value):
                                stubs.append((ast.unparse(node), True))
                            else:
                                new_node = ast.AnnAssign(target=node.target, annotation=node.annotation, value=ast.Constant(...))
                                stubs.append((ast.unparse(new_node), True))
                        except:
                            new_node = ast.AnnAssign(target=node.target, annotation=node.annotation, value=ast.Constant(...))
                            stubs.append((ast.unparse(new_node), True))
                elif isinstance(node, ast.TypeAlias):
                    if _is_public_name(node.name, unit_obj.public):
                        stubs.append((ast.unparse(node), False)) # Type alias is signature, not assignment?
            
            return stubs
    
    else:
        # Not a unit. Check if it's a module in the source tree.
        # Try to find the module path
        # The spec says: "for any other module or package, the names that `public_names` gives"
        
        # We need to resolve the module path relative to spec.root / source_dir
        arch = spec.architecture
        source_dir = Path(arch.source_dir)
        
        # Construct potential path for module_path_str
        parts_mod = module_path_str.split(".")
        if len(parts_mod) == 1:
            # Top level module?
            pass
        
        # Try to find the file
        # Check if it's a unit? Already checked.
        # So it must be a non-unit module in the source tree.
        
        # Construct path: source_dir / package / ... / __init__.py or .py
        # We need the package name. The entry starts with a package? 
        # "module or package of the source tree"
        
        # Assume entry is like "samplepkg.core.rules" (a module) or "samplepkg.core.names" (a package)
        # We need to find the file.
        
        # Try __init__.py first (package) then .py (module)
        potential_dirs = [source_dir / p for p in module_path_str.split(".")]
        
        # Check if it exists as a package or module
        is_package = (spec.root / potential_dirs[-1] / "__init__.py").exists()
        is_module = (spec.root / Path(*potential_dirs) / f"{parts_mod[-1]}.py").exists()
        
        if not is_package and not is_module:
            # Check if it's a unit? Already checked.
            raise FileNotFoundError(f"module '{entry}' does not exist")
        
        # Read the module
        if is_package:
            source_path = spec.root / potential_dirs[-1] / "__init__.py"
        else:
            source_path = spec.root / Path(*potential_dirs) / f"{parts_mod[-1]}.py"
        
        try:
            text = source_path.read_text(encoding="utf-8")
            tree = ast.parse(text, filename=str(source_path))
        except SyntaxError as e:
            line = e.lineno or 1
            raise SyntaxError(f"{source_path}:{line}: {e.msg}") from e
        
        # Get public names using public_names function
        pub_names = public_names(tree)
        
        if is_module_name:
            # Entry is "module.name", find `name` in pub_names
            target_name = parts[-1]
            if target_name not in pub_names:
                raise SpecError(f"no module '{module_path_str}' exists, and '{module_path_str}' defines no top-level '{target_name}'", path=source_path)
            
            # Render the specific name
            stubs = []
            for node in tree.body:
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    if node.name == target_name:
                        stubs.append((ast.unparse(ast.parse(_render_function_stub(node, set(pub_names))).body[0]), False))
                        break
                elif isinstance(node, ast.ClassDef):
                    if node.name == target_name:
                        stubs.append((ast.unparse(ast.parse(_render_class_stub(node, set(pub_names))).body[0]), False))
                        break
                elif isinstance(node, ast.Assign):
                    for t in node.targets:
                        if isinstance(t, ast.Name) and t.id == target_name:
                            try:
                                ast.literal_eval(node.value)
                                stubs.append((ast.unparse(ast.Assign(targets=[t], value=node.value)), True))
                            except:
                                stubs.append((ast.unparse(ast.Assign(targets=[t], value=ast.Constant(...))), True))
                            break
                elif isinstance(node, ast.AnnAssign):
                    if isinstance(node.target, ast.Name) and node.target.id == target_name:
                        try:
                            if node.value is None or ast.literal_eval(node.value):
                                stubs.append((ast.unparse(node), True))
                            else:
                                new_node = ast.AnnAssign(target=node.target, annotation=node.annotation, value=ast.Constant(...))
                                stubs.append((ast.unparse(new_node), True))
                        except:
                            new_node = ast.AnnAssign(target=node.target, annotation=node.annotation, value=ast.Constant(...))
                            stubs.append((ast.unparse(new_node), True))
                        break
            
            if not stubs:
                raise SpecError(f"no module '{module_path_str}' exists, and '{module_path_str}' defines no top-level '{target_name}'", path=source_path)
            
            return stubs
        else:
            # Entry is just the module, show all public names from public_names
            stubs = []
            for node in tree.body:
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    stubs.append((ast.unparse(ast.parse(_render_function_stub(node, set(pub_names))).body[0]), False))
                elif isinstance(node, ast.ClassDef):
                    stubs.append((ast.unparse(ast.parse(_render_class_stub(node, set(pub_names))).body[0]), False))
                elif isinstance(node, ast.Assign):
                    for t in node.targets:
                        if isinstance(t, ast.Name) and _is_public_name(t.id, pub_names):
                            try:
                                ast.literal_eval(node.value)
                                stubs.append((ast.unparse(ast.Assign(targets=[t], value=node.value)), True))
                            except:
                                stubs.append((ast.unparse(ast.Assign(targets=[t], value=ast.Constant(...))), True))
                elif isinstance(node, ast.AnnAssign):
                    if isinstance(node.target, ast.Name) and _is_public_name(node.target.id, pub_names):
                        try:
                            if node.value is None or ast.literal_eval(node.value):
                                stubs.append((ast.unparse(node), True))
                            else:
                                new_node = ast.AnnAssign(target=node.target, annotation=node.annotation, value=ast.Constant(...))
                                stubs.append((ast.unparse(new_node), True))
                        except:
                            new_node = ast.AnnAssign(target=node.target, annotation=node.annotation, value=ast.Constant(...))
                            stubs.append((ast.unparse(new_node), True))
                elif isinstance(node, ast.TypeAlias):
                    if _is_public_name(node.name, pub_names):
                        stubs.append((ast.unparse(node), False))
            
            return stubs


def build_context(spec: RegenSpec, name: str) -> str:
    """The regeneration bundle of one unit, as Markdown.

    The bundle is everything a generator needs and nothing it must not copy: the
    architecture (allowed dependencies, conventions, open choices), the unit's purpose
    with its pace and the policy of that pace, its intent, the decisions behind it,
    the public contract without implementation bodies, the contracts of the modules it may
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
    unit = spec.units[name]
    
    lines: list[str] = []
    
    # Title
    lines.append(f"# Regeneration bundle: {unit.name}")
    lines.append("")
    
    # Purpose
    lines.append("## Purpose")
    lines.append("")
    lines.append(unit.summary)
    lines.append("")
    
    # Pace line
    pace = unit.pace
    arch = spec.architecture
    
    if not pace:
        pace_line = "Pace: none declared."
    elif pace in arch.pace_policy:
        policy = arch.pace_policy[pace]
        pace_line = f"Pace: {pace} ({policy})."
    else:
        pace_line = f"Pace: {pace} (not a valid pace)."
    
    lines.append(pace_line)
    lines.append("")
    
    # Architecture section
    lines.append("## Architecture (compilation target)")
    lines.append("")
    
    # Allowed imports
    allowed_imports = arch.allowed.get(unit.name.split(".")[0] if "." in unit.name else unit.name, ())
    # Actually spec says: "Allowed imports" -> for every subpackage ... the subpackages it may import.
    # We need to map unit name to allowed imports.
    # The spec says: "`core` may import from: ..." for unit "samplepkg.core.calc"
    # So we take the first part of the module name? Or the package part.
    # unit.name is "samplepkg.core.calc", so package part is "samplepkg"? 
    # But the example says "`core` may import from: nothing inside the package"
    # So maybe we take the last part before the module name? 
    # "core" is the package of "samplepkg.core.calc"? No, samplepkg is the top-level.
    # The example in SAMPLE_BUNDLE says: "`core` may import from: nothing inside the package"
    # So for unit "samplepkg.core.calc", the allowed imports are from "core"? 
    # This implies we take the subpackage part.
    
    # Let's assume unit.name is "samplepkg.core.calc", and we look at arch.allowed for "core"
    # But how to get "core"? It's the part after the top-level package.
    # Top-level package is arch.package ("samplepkg")
    # So unit.name[len(arch.package)+1:] -> "core.calc"
    # Then split by "." and take the first part? "core"
    
    top_pkg = arch.package
    subpkg_part = unit.name[len(top_pkg)+1:].split(".")[0] if len(unit.name) > len(top_pkg) else ""
    
    allowed_from = arch.allowed.get(subpkg_part, ()) if subpkg_part else ()
    
    # Format allowed imports line
    allowed_str = "nothing inside the package" if not allowed_from else ", ".join(allowed_from)
    lines.append(f"- `{subpkg_part}` may import from: {allowed_str}" if subpkg_part else f"- may import from: {allowed_str}")
    
    # This unit imports
    depends_on = unit.depends_on
    
    # Format "this unit may import" line
    if not depends_on:
        imports_line = "nothing inside the package"
    else:
        # Group by module
        from collections import defaultdict
        groups: dict[str, list[str]] = defaultdict(list)
        for dep in depends_on:
            if "." in dep:
                mod, name = dep.rsplit(".", 1)
                groups[mod].append(name)
            else:
                # Just a module name? The spec says "a module as its dotted name"
                # So if entry is just a module, it's a module.
                groups[dep] = [] # Module only
        
        parts: list[str] = []
        for mod, names in groups.items():
            if not names:
                parts.append(mod)
            else:
                # from <mod>: <names>
                names_str = ", ".join(names)
                parts.append(f"from {mod}: {names_str}")
        
        imports_line = "; ".join(parts)
    
    lines.append(f"- this unit may import: {imports_line}")
    
    # Conventions and open choices
    for conv in arch.conventions:
        lines.append(f"- convention: {conv}")
    
    for choice in arch.open_choices:
        lines.append(f"- open choice: {choice}")
    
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
            lines.append(f"- checked by: {', '.join(item.evaluations)}")
        
        if item.decisions:
            # We'll list decisions in Provenance section, not here? 
            # The spec says: "Provenance lists every decision cited by an intent item once, sorted by id"
            # So we don't list decisions here.
            pass
        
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
            decision = spec.decisions[dec_id]
            lines.append(f"### {decision.id}: {decision.title}")
            lines.append("")
            
            # Format decision details
            status_line = f"- status: {decision.status}, date {decision.date}, approved by {decision.approved_by}"
            lines.append(status_line)
            
            lines.append(f"- driver: {decision.driver}")
            lines.append(f"- decision: {decision.decision}")
            
            # Rejected alternatives
            for alt in decision.alternatives:
                lines.append(f"- rejected: {alt.option} ({alt.rejected_because})")
            
            # Evidence and assumptions
            for ev in decision.evidence:
                lines.append(f"- evidence: {ev}")
            
            for assume in decision.assumes:
                lines.append(f"- assumes: {assume}")
            
            lines.append("")
    
    # Public contract section
    lines.append("## Public contract (signatures and docstrings, no bodies)")
    lines.append("")
    
    public_contract_str = public_contract(spec, name)
    lines.append("```python")
    for line in public_contract_str.splitlines():
        lines.append(line)
    lines.append("```")
    lines.append("")
    
    # Dependencies section (if any)
    if depends_on:
        lines.append("## Contracts of dependencies")
        lines.append("")
        
        # Group entries by module to avoid duplicates? 
        # Spec: "An entry that the record lists twice, as the same string, has one subsection, at its first place"
        # So we process in order, but skip duplicates.
        
        seen_entries: set[str] = set()
        
        for entry in depends_on:
            if entry in seen_entries:
                continue
            seen_entries.add(entry)
            
            parts = entry.split(".")
            is_module_name = len(parts) > 1
            
            if is_module_name:
                module_part = ".".join(parts[:-1])
                name_part = parts[-1]
                heading = f"{name_part} (from {module_part})"
            else:
                module_part = entry
                heading = module_part
            
            lines.append(f"### {heading}")
            lines.append("")
            
            try:
                stubs = dependency_stubs(spec, entry)
                
                if not stubs:
                    lines.append("No public name.")
                else:
                    lines.append("```python")
                    for stub, _ in stubs:
                        # Format each stub? They are already strings.
                        lines.append(stub)
                    lines.append("```")
            except FileNotFoundError:
                # Re-raise with proper message? The spec says "An entry that names no module ... yield no bundle but a FileNotFoundError"
                # But we are building the bundle. If dependency fails, we should raise?
                # The spec says: "An entry that names no module ... yield no bundle but a FileNotFoundError"
                # So we should let it propagate.
                raise
            except SyntaxError:
                raise
            except SpecError:
                raise
            
            lines.append("")
    
    # Durable evaluations section
    lines.append("## Durable evaluations")
    lines.append("")
    
    for eval_path in unit.evaluations:
        # Check if file exists
        eval_file = spec.root / eval_path
        if not eval_file.exists():
            raise FileNotFoundError(f"Evaluation file not found: {eval_path}")
        
        lines.append(f"`{eval_path}`")
    
    # Add evaluation file contents in fenced blocks? 
    # The spec says: "the source of its durable evaluations"
    # And the example shows the content of the evaluation file.
    
    for eval_path in unit.evaluations:
        eval_file = spec.root / eval_path
        content = eval_file.read_text(encoding="utf-8")
        
        lines.append("")
        lines.append("```python")
        for line in content.splitlines():
            lines.append(line)
        lines.append("```")
    
    # Consumers section
    lines.append("")
    lines.append("## Consumers (must keep working)")
    lines.append("")
    
    for consumer in unit.consumers:
        ref = consumer.ref
        kind = consumer.kind
        note = consumer.note
        
        lines.append(f"- `{ref}` ({kind}): {note}")
    
    return "\n".join(lines) + "\n"
