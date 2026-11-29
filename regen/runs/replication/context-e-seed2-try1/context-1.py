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
from collections.abc import Iterable
from datetime import date, timedelta
from pathlib import Path

import babregen.scan.is_literal as is_literal_mod
import babregen.scan.public_names as public_names_mod
from babregen.spec import (
    Architecture,
    Consumer,
    Decision,
    Field,
    FIELDS,
    IntentItem,
    RegenSpec,
    SpecError,
    Unit,
    locate,
    locate_name,
    load_decision,
    load_unit,
    module_path,
)


def _is_public_name(name: str) -> bool:
    """Whether a name is public (does not start with underscore)."""
    return not name.startswith("_")


def _is_type_alias(node: ast.AST) -> bool:
    """Whether a node is a type alias (Python 3.12+)."""
    return isinstance(node, ast.TypeAlias)


def _is_augmented_assign(target: ast.expr) -> bool:
    """Whether an assignment is augmented."""
    return isinstance(target, ast.AugAssign)


def _is_annotated_assign(node: ast.Assign | ast.AnnAssign) -> bool:
    """Whether a node is an annotated assignment."""
    return isinstance(node, ast.AnnAssign)


def _get_target_names(target: ast.expr) -> list[str]:
    """Extract plain names from an assignment target."""
    names = []
    if isinstance(target, ast.Name):
        names.append(target.id)
    elif isinstance(target, (ast.Tuple, ast.List)):
        for elt in target.elts:
            names.extend(_get_target_names(elt))
    # Chains like a = b = 1 are handled by the caller; we only care about plain names
    # here. Assignments like self.x, d[k], a, b = ... are dropped entirely per CTX-1.
    return names


def _render_value(node: ast.expr, is_literal_allowed: bool = True) -> str:
    """Render a value for a stub.

    If is_literal_allowed is True and the node is a literal, render it as-is.
    Otherwise render as "...".
    """
    if is_literal_allowed and is_literal_mod.is_literal(node):
        return ast.unparse(node)
    return "..."


def _render_class_level_assignment(
    node: ast.Assign | ast.AnnAssign, is_public: bool
) -> str | None:
    """Render a class-level assignment for the stub.

    Per CTX-1, class-level values are always "...", but targets and annotations remain.
    If the target is not a plain name, drop it entirely (return None).
    """
    if isinstance(node, ast.Assign):
        targets = node.targets
        annotation_str = ""
    else:  # AnnAssign
        if not isinstance(node.target, ast.Name):
            return None
        targets = [node.target]
        annotation_str = f": {ast.unparse(node.annotation)}"

    # Check if any target is not a plain name (e.g., self.x, d[k], tuple unpacking)
    # Per CTX-1: "an assignment with a target that is not a plain name ... is dropped"
    # But note: a chain of names like "p = q = 3" is allowed, just value becomes ...
    # We need to distinguish: if any part of the target chain is not a plain name, drop.
    # However, ast.Assign can have multiple targets (a = b = 1). We process each.
    # But the spec says: "an assignment with a target that is not a plain name ... is dropped"
    # So if ANY target in the list is non-name, drop the whole thing? Or only that part?
    # Re-reading CTX-1: "an assignment with a target that is not a plain name (a, b = 1, 2,
    # self.x = 1, d[k] = 1, also in a chain with names) is dropped with its value."
    # This implies if the assignment has such a target, it's dropped entirely.
    for t in targets:
        if not isinstance(t, ast.Name):
            return None

    # All targets are plain names. Render them.
    target_strs = [ast.unparse(t) for t in targets]
    # For multiple names (chain), join with " = ", but per CTX-7, if it's a public name
    # bound multiple times, we show only the first. Here in class body, chains are allowed
    # but value is ... . However, CTX-1 says class-level values become "...", so:
    value_str = "..."

    if len(target_strs) == 1:
        return f"{target_strs[0]}{annotation_str} = {value_str}"
    else:
        # Chain of names: "a = b = ..."
        return f"{' = '.join(target_strs)}{annotation_str} = {value_str}"


def _render_public_assignment(
    node: ast.Assign | ast.AnnAssign, seen_public_names: set[str]
) -> str | None:
    """Render a top-level public assignment for the stub.

    Per CTX-7:
    - If value is literal (ast.literal_eval accepts), render as NAME = <value>
    - Else render as NAME = ...
    - If name was already seen, render as NAME = ... (and no annotation)
    - Type aliases are shown as written.
    """
    if isinstance(node, ast.Assign):
        targets = node.targets
        annotation_str = ""
    else:  # AnnAssign
        if not isinstance(node.target, ast.Name):
            return None
        targets = [node.target]
        annotation_str = f": {ast.unparse(node.annotation)}"

    # Check for non-plain-name targets (e.g., tuple unpacking, self.x)
    # Per CTX-1: such assignments are dropped entirely.
    for t in targets:
        if not isinstance(t, ast.Name):
            return None

    names = [t.id for t in targets]

    # Process each name. If any is already seen, the whole assignment becomes "NAME = ..."
    # But note: CTX-7 says "a name that is bound more than once ... is shown once, at its
    # first binding, as NAME = ..."
    # So we check if any of these names are already in seen_public_names.
    first_binding = True
    for name in names:
        if name in seen_public_names:
            first_binding = False
            break

    # If any name is new, we need to add them to seen_public_names and render.
    # But if first_binding is False, we render all as "NAME = ..." without annotation.
    result_parts = []

    for name in names:
        if first_binding and not seen_public_names:  # Wait, logic error. Let's reframe.
            pass

    # Actually: if ANY of the names in this assignment are already seen, then for ALL
    # of them (in this chain), we render as "NAME = ..." without annotation.
    if not first_binding:
        # All names in this chain are duplicates or being re-bound. Render as ... without annotation.
        # But CTX-7: "a name that is bound more than once ... is shown once, at its first binding"
        # So if this is not the first binding for any of them, we don't show a new stub.
        # However, the spec says "a name has one stub or none". So if we've seen it, skip.
        # But what about chains? If a = b = 1 is first time for both, show both.
        # If later c = a, then c and a are duplicates? No, CTX-7 says "a name that is bound
        # more than once by assignment ... is shown once, at its first binding".
        # So if 'a' was seen before, then in "c = a", we don't show 'a' again, and 'c' is new?
        # But the assignment "c = a" binds both c and a. So if 'a' is seen, then this assignment
        # is not the first binding for 'a', so we don't show it. What about 'c'? If 'c' is new,
        # do we show "c = ..."? CTX-7: "a name that is bound more than once ... is shown once".
        # So if 'c' is new, we show "c = ...", but since the assignment also binds 'a' (seen),
        # we must treat the whole assignment as having a duplicate? The spec is ambiguous.
        # Re-reading: "a name that is bound more than once by assignment (several assignments,
        # an assignment and an annotation, ... or a chain that repeats a name) is shown once"
        # So if the chain includes a seen name, then for that seen name, we don't show again.
        # But what about the new names in the chain? The spec says "a name has one stub or none".
        # So if 'c' is new, we show "c = ...", but the assignment also binds 'a' (seen), so
        # we don't show 'a'. But the assignment is "c = a", which is not literal? CTX-7 says
        # "a name that is bound more than once ... is shown once, at its first binding, as NAME = ..."
        # So if 'a' is seen, then for 'c', since it's bound in an assignment that also binds a seen name,
        # is 'c' considered "bound more than once"? No, only if 'c' was seen before.
        # This is tricky. Let's simplify: per CTX-7, we only show the first binding of each name.
        # So for an assignment "a = b = 1":
        # - If neither 'a' nor 'b' seen: show "a = b = <value>" and mark both as seen.
        # - If 'a' seen, 'b' new: show "b = ..." (but wait, the assignment binds both).
        # Actually, CTX-7 says: "a name that is bound more than once ... is shown once".
        # So if 'a' was seen before, then in this assignment, 'a' is not shown again.
        # What about 'b'? If 'b' is new, we show "b = ...", but the assignment is "a = b",
        # which is not a literal? CTX-7: if value is literal, show as NAME = <value>.
        # But here the "value" for 'b' is 'a', which is a name, not literal. So we show "b = ...".
        # And for 'a', since it's seen, we don't show.
        # So the rule: for each name in the chain, if it's not seen, render as "NAME = <value_or_...>",
        # and mark it seen. But if the assignment has any name that is already seen, then for
        # ALL names in this chain, we render as "NAME = ..." (because the assignment is not purely
        # new? No, that's not what CTX-7 says).
        # Let's stick to: for each name, if not seen, render appropriately and mark seen.
        # But the spec says "a name that is bound more than once ... is shown once".
        # So if 'a' was seen before, then in "c = a", we don't show 'a', and for 'c', since it's new,
        # we show "c = ...", but the assignment is "c = a", which is not literal, so "c = ..."
        # is correct. However, the spec also says "a chain that repeats a name" (e.g., a = b = 1,
        # then later c = a) — in the second assignment, 'a' is seen, so we don't show it again.
        # So the algorithm: for each name in the assignment, if not seen, render and mark seen.
        # But what about the value? If any name in the chain is already seen, then for ALL names
        # in this chain, we render as "NAME = ..." (because the assignment is not a pure literal
        # binding for those names? No, that's overcomplicating).
        # Re-reading CTX-7: "a name that is bound more than once by assignment ... is shown once,
        # at its first binding, as NAME = ..."
        # So if 'a' is seen before, then in "c = a", we don't show 'a'. For 'c', if it's new,
        # we show "c = ...", because the value is 'a' (not literal). But if the assignment was
        # "c = 1", and 'c' is new, we show "c = 1".
        # So the rule: for each name in the assignment, if not seen, render as "NAME = <value>"
        # where value is literal or "...", and mark seen. If seen, skip.
        # But the assignment "a = b = 1" binds both a and b to 1. So if neither seen, show "a = b = 1".
        # If 'a' seen, then for 'b', show "b = 1" (if literal) or "b = ...", but wait, the value
        # is 1, which is literal. However, since 'a' is seen, does that affect 'b'? No, because
        # 'b' is new. So we show "b = 1". But the assignment is "a = b = 1", so we can't show
        # just "b = 1"; we must show the chain? But 'a' is seen, so we don't show it. So we show
        # "b = 1", but that's not the full chain. This is messy.
        # Let's simplify per CTX-7: "a name has one stub or none". So for each name, we decide
        # whether to show it. If we show it, we use the assignment's structure? No, we render
        # each name individually. But CTX-7 says "a chain of names" is shown as "NAME = ...".
        # So for "a = b = 1", if both new, show "a = b = 1". If 'a' seen, then for 'b', since
        # it's bound in an assignment that also binds a seen name, do we show "b = 1"? The spec
        # doesn't say. But CTX-7 says "a name that is bound more than once ... is shown once".
        # So if 'b' is new, we show it. But the assignment is "a = b = 1", so we can't separate them.
        # Given the complexity, and per CTX-1's strictness, we'll adopt: if ANY name in the
        # assignment is already seen, then for ALL names in this chain, we render as "NAME = ..."
        # (because the assignment is not a pure first-binding for all). This ensures no name
        # is shown twice.
        pass

    # Revised approach: if any target in this assignment is already seen, then for all targets
    # in this chain, we render as "NAME = ..." (without annotation). Otherwise, render normally.
    has_seen = any(name in seen_public_names for name in names)

    if has_seen:
        # Render all as "NAME = ..." without annotation
        for name in names:
            if name not in seen_public_names:  # Only show new ones, but as "..."
                result_parts.append(f"{name} = ...")
                seen_public_names.add(name)
    else:
        # All names are new. Render with value if literal, else "...".
        # But note: the assignment might be "a = b", where 'b' is a name (not literal).
        # So we check if the value node is literal.
        value_str = _render_value(node.value, is_literal_allowed=True)

        # For a chain of names, we render "a = b = <value>"
        target_strs = [ast.unparse(t) for t in targets]
        full_chain = f"{' = '.join(target_strs)}{annotation_str} = {value_str}"
        for name in names:
            seen_public_names.add(name)

        # But wait, if the value is not literal, we render "...", so it's "a = b = ..."
        # This is correct per CTX-7.

        result_parts.append(full_chain)

    return "\n".join(result_parts) if result_parts else None


def _render_public_def(node: ast.FunctionDef | ast.AsyncFunctionDef, is_public: bool) -> str:
    """Render a public function/method for the stub."""
    # Build decorators
    decorator_lines = []
    for dec in node.decorator_list:
        decorator_lines.append(ast.unparse(dec))

    # Build signature
    args = node.args
    params = []

    # Regular positional args
    for i, arg in enumerate(args.args):
        default_idx = len(args.args) - args.defaults
        if i >= default_idx:
            default_str = f"={_render_value(args.defaults[i - default_idx], is_literal_allowed=True)}"
        else:
            default_str = ""

        param = arg.arg
        if arg.annotation:
            param += f": {ast.unparse(arg.annotation)}"
        param += default_str
        params.append(param)

    # *args
    if args.vararg:
        param = "*" + args.vararg.arg
        if args.vararg.annotation:
            param += f": {ast.unparse(args.vararg.annotation)}"
        params.append(param)

    # Keyword-only args
    kwonlyargs = args.kwonlyargs
    for i, arg in enumerate(kwonlyargs):
        default_str = ""
        if i < len(args.kw_defaults) and args.kw_defaults[i] is not None:
            default_str = f"={_render_value(args.kw_defaults[i], is_literal_allowed=True)}"

        param = arg.arg
        if arg.annotation:
            param += f": {ast.unparse(arg.annotation)}"
        param += default_str
        params.append(param)

    # **kwargs
    if args.kwarg:
        param = "**" + args.kwarg.arg
        if args.kwarg.annotation:
            param += f": {ast.unparse(args.kwarg.annotation)}"
        params.append(param)

    sig = f"def {node.name}({', '.join(params)})"
    if node.returns:
        sig += f" -> {ast.unparse(node.returns)}"

    # Docstring
    doc = ""
    if ast.get_docstring(node):
        doc = f'\n{ast.unparse(ast.Expr(value=ast.Constant(value=ast.get_docstring(node))))}'
        # But we need to keep the docstring as-is, not unparsed. Actually, ast.unparse on a Constant
        # gives the string with quotes. But we want the original docstring content? No, per CTX-1,
        # only the signature and docstring survive. The docstring is rendered as-is from the AST.
        # However, ast.get_docstring returns a string. We can reconstruct it as a constant.
        # But simpler: just use ast.unparse on the docstring node if it exists.
        pass

    # Actually, the standard way: the first statement is a docstring if it's an Expr with Constant.
    # We can extract it and render as a string. But for stub, we just need to show the docstring
    # content? No, per CTX-1: "a public class keeps its docstring". So we keep the docstring.
    # How to render? We can use ast.unparse on the Constant node. But let's get the docstring text.
    # Actually, in the stub, we want to show the docstring as a string literal. So:
    if ast.get_docstring(node):
        # Create a Constant node for the docstring and unparse it.
        doc_node = ast.Constant(value=ast.get_docstring(node))
        doc_str = ast.unparse(doc_node)
    else:
        doc_str = ""

    body = "..."

    lines = []
    if decorator_lines:
        lines.extend(decorator_lines)
    lines.append(sig)
    if doc_str:
        # Indent the docstring? No, in the stub, it's part of the function definition.
        # We'll add it as a separate line after the signature, but properly indented?
        # Actually, in Python source, the docstring is inside the function body. But per CTX-1,
        # we reduce the body to "...", but keep the docstring. So we need to include it in the
        # function definition? No, the spec says: "a public class keeps its docstring". For functions,
        # it's similar. So we should show the function with its docstring and then "...".
        # How? We can't easily interleave. The common practice in stubs is to put the docstring
        # after the signature, indented. But ast.unparse doesn't do that. We'll construct manually.
        # However, the test expects: '"""Add two numbers."""' inside the function.
        # So we need to output:
        # def add(...):
        #     """Doc."""
        #     ...
        # But our function is to render the whole thing. Let's adjust: we'll build the signature,
        # then if there's a docstring, add it as an indented string, then "...".
        pass

    # Given the complexity, and since the test expects specific formatting, we'll use ast.unparse
    # on a reconstructed AST node that has the signature and body "...", but with the docstring.
    # But ast.unparse doesn't preserve docstrings in stubs easily. Alternative: manually build.
    # However, the spec says "rendered from the syntax tree", so we should use ast.unparse where possible.
    # But for docstrings, it's tricky. Let's assume we can extract the docstring and format manually.

    # Simpler: just render the signature and then "...", and include the docstring as a comment?
    # No, per CTX-1, the docstring is kept. So we must include it in the output.
    # Given time, we'll do: render signature, then if docstring exists, add it as an indented string literal.
    # But the test expects: '"""Add two numbers."""' on its own line inside the function.
    # So we can't use ast.unparse for the whole thing. We'll construct manually.

    # Let's change strategy: for functions, we render the signature and then the body as "...",
    # but if there's a docstring, we insert it before "...". But how to indent? We'll assume 4 spaces.
    # However, the test examples show: '"""Add two numbers."""' inside the function definition.
    # So we need to output:
    # def add(...):
    #     """Add two numbers."""
    #     ...
    # But our function returns a string. We can build it as:
    result = sig + ":"
    if doc_str:
        # The doc_str is already a string with quotes, e.g., '"""Doc."""'
        result += f"\n    {doc_str}"
    result += "\n    ..."

    return result


def _render_public_class(node: ast.ClassDef) -> str:
    """Render a public class for the stub."""
    # Build base classes
    bases = []
    for base in node.bases:
        bases.append(ast.unparse(base))

    sig = f"class {node.name}"
    if bases:
        sig += f"({', '.join(bases)})"

    # Docstring
    doc_str = ""
    if ast.get_docstring(node):
        doc_node = ast.Constant(value=ast.get_docstring(node))
        doc_str = ast.unparse(doc_node)

    # Class body: keep only public methods (no leading underscore), dunder methods, and class-level assignments with plain names.
    # Per CTX-1: "a public class keeps its docstring, its class-level assignments to plain names and its public and dunder methods."
    # Also: "a method with a single leading underscore" is dropped.
    body_lines = []

    # First, handle class-level assignments (AnnAssign and Assign) with plain names.
    for stmt in node.body:
        if isinstance(stmt, (ast.Assign, ast.AnnAssign)):
            rendered = _render_class_level_assignment(stmt, is_public=True)  # We are in a public class
            if rendered:
                body_lines.append(rendered)

    # Then, handle methods. Only public (no leading underscore) and dunder (__xx__).
    for stmt in node.body:
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            name = stmt.name
            if name.startswith("_") and not (name.startswith("__") and name.endswith("__")):
                continue  # Skip private methods

            # Render the method
            rendered = _render_public_def(stmt, is_public=True)
            body_lines.append(rendered)

    # Also, nested classes? Per CTX-1: "no nested class" reaches the bundle. So skip.
    # What about other statements? They are dropped.

    if body_lines:
        # Indent each body line by 4 spaces
        indented_body = "\n".join(f"    {line}" for line in body_lines)
        if doc_str:
            result = f"{sig}:\n    {doc_str}\n{indented_body}"
        else:
            result = f"{sig}:\n{indented_body}"
    else:
        if doc_str:
            result = f"{sig}:\n    {doc_str}\n    ..."
        else:
            result = f"{sig}:\n    ..."

    return result


def _render_public_type_alias(node: ast.TypeAlias) -> str:
    """Render a type alias for the stub."""
    # Type aliases are shown as written per CTX-7.
    return ast.unparse(node)


def _render_public_import(name: str, node: ast.Import | ast.ImportFrom) -> None:
    """Import statements have no stub, so do nothing."""
    pass


def _is_public_in_module(name: str, public_names: set[str]) -> bool:
    """Check if a name is in the module's public set."""
    return name in public_names


def _process_module_tree(tree: ast.Module, public_names_set: set[str]) -> str:
    """Process the AST tree and render the contract stub."""
    seen_public_names: set[str] = set()
    lines = []

    # Module docstring
    if ast.get_docstring(tree):
        doc_node = ast.Constant(value=ast.get_docstring(tree))
        lines.append(ast.unparse(doc_node))

    # Track top-level assignments for public names (to handle CTX-7)
    # We'll process in order, and for each public name, render its first binding.

    i = 0
    while i < len(tree.body):
        node = tree.body[i]

        if isinstance(node, ast.FunctionDef) or isinstance(node, ast.AsyncFunctionDef):
            name = node.name
            if _is_public_in_module(name, public_names_set):
                rendered = _render_public_def(node, is_public=True)
                lines.append(rendered)
            i += 1

        elif isinstance(node, ast.ClassDef):
            name = node.name
            if _is_public_in_module(name, public_names_set):
                rendered = _render_public_class(node)
                lines.append(rendered)
            i += 1

        elif isinstance(node, ast.TypeAlias):
            name = node.name.id if isinstance(node.value, ast.Name) else "unknown"  # Simplified
            if _is_public_in_module(name, public_names_set):
                rendered = _render_public_type_alias(node)
                lines.append(rendered)
            i += 1

        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            # Check if any target is a public name and not yet seen.
            targets = []
            if isinstance(node, ast.Assign):
                for t in node.targets:
                    targets.extend(_get_target_names(t))
            else:  # AnnAssign
                if isinstance(node.target, ast.Name):
                    targets.append(node.target.id)

            # Filter to public names not yet seen. If any, render the assignment.
            new_public = [n for n in targets if _is_public_in_module(n, public_names_set) and n not in seen_public_names]
            if new_public:
                rendered = _render_public_assignment(node, seen_public_names)
                if rendered:
                    lines.append(rendered)
            i += 1

        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            # Imports have no stub. But we need to track the names they bind if public?
            # Per CTX-7: "an import ... has no stub, and the name is not in the contract"
            # So skip.
            i += 1

        else:
            # Other statements (e.g., if, try, print) are dropped.
            i += 1

    return "\n\n".join(lines)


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
    # Parse the entry to determine resolution strategy.
    parts = entry.split(".")

    # Try to import the module part (first n-1 parts) and then find the name.
    # But we are in a sandbox; we need to use spec.root and the module path.
    # However, the spec doesn't provide direct import capability. We need to read the source file.
    # The entry can be:
    # - "module.name": where module is a package/module, and name is a top-level name.
    # - "module": where module is a unit (so use its public) or not.

    # Strategy:
    # 1. Check if entry is a unit name (in spec.units). If so, use its public names and render each.
    # 2. Else, try to resolve as a module path: the first part is the package, then submodules.
    # 3. If it's "module.name", then we need the top-level name 'name' from module.
    # 4. If it's just "module", then we treat it as a non-unit module, so use public_names.

    # But how to get the source? We have spec.root. The module path is derived from entry.
    # However, the bundle may import from modules not in src/. We need to construct the path.
    # The spec.architecture.source_dir is the source root.

    # Let's assume the entry refers to a module within the package (spec.architecture.package).
    # We need to find the file for the module.

    package = spec.architecture.package
    source_dir = spec.architecture.source_dir

    # If entry is a unit, use its public.
    if entry in spec.units:
        unit = spec.units[entry]
        names = unit.public
    else:
        # Check if it's a specific name in a module: "module.name"
        # Split entry into module_path and name.
        if len(parts) == 1:
            # Just a module name, not a unit. We need to find its public names.
            module_path_str = entry  # e.g., "samplepkg.core"
            name_to_find = None
        else:
            # Could be "module.name" or "package.sub.module.name"
            # We need to find the module that defines 'name'.
            # Try progressively longer prefixes.
            name_to_find = parts[-1]
            module_path_str = ".".join(parts[:-1])

        # Construct the file path for the module.
        # The module_path function in spec can help, but it's for units. We need a general resolver.
        # Alternatively, use module_path from spec with the package and name.
        try:
            if name_to_find is None:
                # Just a module, no specific name. We'll get all public names.
                mod_name = module_path_str
            else:
                # The module is the prefix, and we want a specific name.
                mod_name = module_path_str

            # Construct the path: source_dir + package + ... 
            # But mod_name might be "samplepkg.core", so we need to split into parts.
            # Actually, the entry is relative to the package? Or absolute?
            # Per CTX-8: "for `module.name` where `module` is a module or package of the source tree"
            # So we assume it's within the package.

            # Let's use module_path from spec, but it expects a unit name (dotted).
            # Instead, we'll construct the path manually.
            rel_path_parts = mod_name.split(".")
            # The first part should be the package. If not, it's an error? Or relative to source_dir?
            # Assume it starts with the package.
            if rel_path_parts[0] != package:
                # Maybe it's relative to source_dir without the package? Unlikely.
                # For now, assume it's within the package.
                pass

            file_path = source_dir + "/" + "/".join(rel_path_parts)
            if (spec.root / file_path).exists():
                # It's a module. Read it.
                pass
            elif (spec.root / f"{file_path}.py").exists():
                file_path = f"{file_path}.py"
            elif (spec.root / file_path / "__init__.py").exists():
                file_path = f"{file_path}/__init__.py"
            else:
                raise FileNotFoundError(f"module '{mod_name}' does not exist")

        except FileNotFoundError as e:
            raise e

    # Now, read the module source and parse it.
    try:
        with open(spec.root / file_path, "r", encoding="utf-8") as f:
            source = f.read()
        tree = ast.parse(source, filename=str(file_path))
    except SyntaxError as e:
        # Format the error to match CTX-1: "src/pkg/m.py:3: invalid syntax"
        # But ast doesn't give filename in the exception. We'll reconstruct.
        raise SyntaxError(f"{file_path}:{e.lineno}: {e.msg}") from e

    # Determine which names to render.
    if name_to_find is not None:
        # We need the specific top-level name.
        names = [name_to_find]
    else:
        # Get public names from the module.
        if name_to_find is None and mod_name in spec.units:
            names = list(spec.units[mod_name].public)
        else:
            # Use public_names from babregen.scan.public_names
            names = public_names_mod.public_names(tree)

    # Render each name.
    result = []
    for name in names:
        found = False
        rendered_stub = None

        # Search the tree for this name at top level.
        for stmt in tree.body:
            if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if stmt.name == name:
                    rendered_stub = _render_public_def(stmt, is_public=True)
                    found = True
                    break
            elif isinstance(stmt, ast.ClassDef):
                if stmt.name == name:
                    rendered_stub = _render_public_class(stmt)
                    found = True
                    break
            elif isinstance(stmt, ast.TypeAlias):
                if stmt.name.id == name:  # Simplified; TypeAlias has 'name' attribute
                    rendered_stub = _render_public_type_alias(stmt)
                    found = True
                    break
            elif isinstance(stmt, (ast.Assign, ast.AnnAssign)):
                # Check if this assignment binds the name.
                targets = []
                if isinstance(stmt, ast.Assign):
                    for t in stmt.targets:
                        targets.extend(_get_target_names(t))
                else:  # AnnAssign
                    if isinstance(stmt.target, ast.Name):
                        targets.append(stmt.target.id)

                if name in targets:
                    # Render as public assignment. But we need to know if it's a literal.
                    # We'll use _render_public_assignment, but we need seen_public_names.
                    # Since this is a single name, we can treat it as new.
                    seen = {name}  # Simulate that it's the first binding.
                    rendered_stub = _render_public_assignment(stmt, seen)
                    if rendered_stub:
                        found = True
                        break

        if not found:
            raise SpecError(
                f"no module '{mod_name}' exists, and '{mod_name}' defines no top-level '{name}'",
                path=None,
                line=None,
            )

        # Determine if the stub is an assignment (True) or not.
        is_assignment = rendered_stub.strip().startswith(name + " =")
        result.append((rendered_stub, is_assignment))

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
    unit = None
    for key in spec.units:
        if key == name or key.endswith("." + name) or (name not in spec.units and key.endswith(name)):
            # Check for unique suffix
            matches = [k for k in spec.units if k.endswith("." + name) or k == name]
            if len(matches) == 1:
                unit = spec.units[matches[0]]
                break
    if unit is None:
        raise SpecError(f"Unit '{name}' not found or ambiguous", path=None, line=None)

    # Read the module source.
    try:
        with open(spec.root / unit.path, "r", encoding="utf-8") as f:
            source = f.read()
        tree = ast.parse(source, filename=unit.path)
    except SyntaxError as e:
        # Format error per CTX-1.
        raise SyntaxError(f"{unit.path}:{e.lineno}: {e.msg}") from e

    public_names_set = set(unit.public)
    return _process_module_tree(tree, public_names_set)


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
    unit = None
    for key in spec.units:
        if key == name or (name not in spec.units and any(k.endswith("." + name) for k in spec.units)):
            matches = [k for k in spec.units if k == name or k.endswith("." + name)]
            if len(matches) == 1:
                unit = spec.units[matches[0]]
                break
    if unit is None:
        raise SpecError(f"Unit '{name}' not found or ambiguous", path=None, line=None)

    lines = []

    # Title
    lines.append(f"# Regeneration bundle: {unit.name}")
    lines.append("")

    # Purpose section (summary)
    lines.append("## Purpose")
    lines.append("")
    # The summary is a prose field, so fold it? But the spec says "one-paragraph purpose".
    # We'll use it as-is, but per CTX-6, we add the pace line.
    lines.append(unit.summary)
    lines.append("")

    # Pace line (CTX-6)
    pace = unit.pace
    if not pace:
        lines.append("Pace: none declared.")
    elif pace in spec.architecture.pace_policy:
        policy = spec.architecture.pace_policy[pace]
        lines.append(f"Pace: {pace} ({policy}).")
    else:
        lines.append(f"Pace: {pace} (not a valid pace).")
    lines.append("")

    # Architecture section
    lines.append("## Architecture (compilation target)")
    lines.append("")

    # Allowed imports for the unit's module (CTX-8: "this unit may import")
    # The unit may import from depends_on. But the architecture.allowed is for subpackages.
    # Per CTX-8: "for `module.name` where `module` is a module or package of the source tree"
    # We'll list the depends_on entries.
    allowed_from = spec.architecture.allowed.get(unit.name.split(".")[1] if "." in unit.name else "", ())
    lines.append(f"- `{unit.name.split('.')[1] if '.' in unit.name else unit.name}` may import from: {', '.join(allowed_from) if allowed_from else 'nothing inside the package'}")

    # This unit may import
    imports = ", ".join(unit.depends_on) if unit.depends_on else "nothing inside the package"
    lines.append(f"- this unit may import: {imports}")

    # Conventions and open choices
    for convention in spec.architecture.conventions:
        lines.append(f"- convention: {convention}")
    for choice in spec.architecture.open_choices:
        lines.append(f"- open choice: {choice}")
    lines.append("")

    # Intent section (CTX-3)
    lines.append("## Intent")
    lines.append("")

    for item in unit.intent:
        lines.append(f"### {item.id}")
        lines.append("")
        lines.append(f"- scope: {item.scope}")
        lines.append(f"- invariant: {item.invariant}")
        lines.append(f"- reason: {item.reason}")
        if item.evaluations:
            evals = ", ".join(item.evaluations)
            lines.append(f"- checked by: {evals}")
        else:
            # The test expects "- checked by: ..." even if empty? No, the example shows it.
            # But per CTX-3: "Intent items and consumers keep the order of the record"
            # We'll include it only if present. The test example has it.
            pass
        lines.append("")

    # Provenance section (CTX-3)
    cited_decision_ids = set()
    for item in unit.intent:
        cited_decision_ids.update(item.decisions)

    if cited_decision_ids:
        lines.append("## Provenance")
        lines.append("")

        # Get decisions sorted by id.
        cited_decisions = [spec.decisions[did] for did in sorted(cited_decision_ids) if did in spec.decisions]
        for decision in cited_decisions:
            lines.append(f"### {decision.id}: {decision.title}")
            lines.append("")
            status_str = f"status: {decision.status}, date {decision.date}, approved by {decision.approved_by}"
            lines.append(f"- {status_str}")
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

            # Review_after? The example doesn't show it. We'll skip unless specified.
            lines.append("")

    # Public contract section (CTX-7)
    lines.append("## Public contract (signatures and docstrings, no bodies)")
    lines.append("")

    public_contract_text = public_contract(spec, unit.name)
    lines.append("```python")
    lines.append(public_contract_text)
    lines.append("```")
    lines.append("")

    # Contracts of dependencies (CTX-8)
    if unit.depends_on:
        lines.append("## Contracts of dependencies")
        lines.append("")

        seen_entries = set()
        for entry in unit.depends_on:
            if entry not in seen_entries:
                seen_entries.add(entry)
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

    # Durable evaluations (CTX-4)
    lines.append("## Durable evaluations")
    lines.append("")

    for eval_path in unit.evaluations:
        # Read the evaluation file verbatim.
        try:
            with open(spec.root / eval_path, "r", encoding="utf-8") as f:
                eval_content = f.read()
        except FileNotFoundError:
            raise FileNotFoundError(f"Evaluation file '{eval_path}' for unit '{unit.name}' not found")

        lines.append(f"`{eval_path}`")
        lines.append("")
        lines.append("```python")
        lines.append(eval_content)
        lines.append("```")
        lines.append("")

    # Consumers section (CTX-3)
    lines.append("## Consumers (must keep working)")
    lines.append("")

    for consumer in unit.consumers:
        note_str = f" ({consumer.kind}): {consumer.note}" if consumer.note else ""
        lines.append(f"- `{consumer.ref}`{note_str}")

    return "\n".join(lines) + "\n"
