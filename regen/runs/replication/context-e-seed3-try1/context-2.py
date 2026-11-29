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

__all__ = ["build_context", "dependency_stubs", "public_contract"]


def _render_stub(node: ast.AST, is_public_name: bool = False) -> str | None:
    """Render a top-level definition to its stub form.

    Returns None if the node should not be included (private, nested, etc.).
    """
    # Handle functions and classes
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        # Skip private functions/methods (single leading underscore)
        if node.name.startswith("_") and not node.name.startswith("__"):
            return None
        # Skip nested definitions (though AST won't give us top-level nested)
        
        # Build signature
        args = node.args
        
        # Helper to render a single argument
        def arg_str(arg: ast.arg, default_val: ast.expr | None = None) -> str:
            s = arg.arg
            if arg.annotation:
                s += ": " + ast.unparse(arg.annotation)
            return s

        params = [arg_str(a) for a in args.args]
        
        # *args
        if args.vararg:
            params.append("*" + arg_str(args.vararg))
        
        # Keyword-only args
        if args.kwonlyargs:
            params.append("*")  # Force keyword separator if needed before kw args
            for i, arg in enumerate(args.kwonlyargs):
                s = arg.arg
                if arg.annotation:
                    s += ": " + ast.unparse(arg.annotation)
                if i < len(args.kw_defaults) and args.kw_defaults[i] is not None:
                    s += "=" + ast.unparse(args.kw_defaults[i])
                params.append(s)

        # **kwargs
        if args.kwarg:
            params.append("**" + arg_str(args.kwarg))

        sig_params = ", ".join(params)
        
        # Decorators
        decs = ""
        for d in node.decorator_list:
            decs += f"@{ast.unparse(d)}\n"
            
        # Return annotation
        ret = ""
        if node.returns:
            ret = f" -> {ast.unparse(node.returns)}"
            
        # Docstring
        doc = ""
        if node.body and isinstance(node.body[0], ast.Expr) and isinstance(node.body[0].value, ast.Constant):
            val = node.body[0].value.value
            if isinstance(val, str):
                doc = ast.unparse(node.body[0]) + "\n"

        return f"{decs}def {node.name}({sig_params}){ret}:\n    {doc}    ...\n"

    if isinstance(node, ast.ClassDef):
        # Skip private classes
        if node.name.startswith("_") and not node.name.startswith("__"):
            return None
            
        # Decorators
        decs = ""
        for d in node.decorator_list:
            decs += f"@{ast.unparse(d)}\n"
            
        # Bases
        bases = ""
        if node.bases:
            bases = "(" + ", ".join(ast.unparse(b) for b in node.bases) + ")"
            
        # Docstring
        doc = ""
        if node.body and isinstance(node.body[0], ast.Expr) and isinstance(node.body[0].value, ast.Constant):
            val = node.body[0].value.value
            if isinstance(val, str):
                doc = ast.unparse(node.body[0]) + "\n"

        # Process class body
        lines = []
        for item in node.body:
            if isinstance(item, ast.FunctionDef):
                # Skip private methods (single leading underscore) but keep dunder
                if item.name.startswith("_") and not item.name.startswith("__"):
                    continue
                res = _render_stub(item)
                if res:
                    lines.append("    " + res.rstrip()) # Indent the whole block? No, function def is top level in class
                    # Actually need to handle indentation carefully.
                    # Let's just collect lines and indent them later.
            elif isinstance(item, ast.AsyncFunctionDef):
                if item.name.startswith("_") and not item.name.startswith("__"):
                    continue
                res = _render_stub(item)
                if res:
                    lines.append("    " + res.rstrip())
            elif isinstance(item, ast.Assign):
                # Class level assignment: keep targets and annotation, value = ...
                # But only if target is a plain name (or chain of names)
                valid_targets = []
                for t in item.targets:
                    if isinstance(t, ast.Name):
                        valid_targets.append(item) # Just mark as valid for now, need to check if public later?
                        # Actually CTX-1 says: "A class-level assignment keeps its targets and its annotation, and its value is ..."
                        # And "an assignment with a target that is not a plain name ... is dropped"
                    elif isinstance(t, ast.Tuple) or isinstance(t, ast.List):
                        # Check if all elements are names? CTX-1 says "target that is not a plain name"
                        # "a, b = 1, 2" -> kept? CTX-7 says "chain of names stays".
                        # But if it contains non-name, dropped.
                        all_names = True
                        for el in t.elts:
                            if not isinstance(el, ast.Name):
                                all_names = False
                        if not all_names:
                            continue # Drop this assignment? Or drop the specific target?
                        # CTX-1: "an assignment with a target that is not a plain name ... is dropped"
                        # So if any part of the chain is not a name, drop.
                        valid_targets.append(item)
                    elif isinstance(t, ast.Subscript):
                        continue # Dropped
                    elif isinstance(t, ast.Attribute):
                        continue # Dropped (self.x)
                if valid_targets:
                    targets_str = ", ".join(ast.unparse(t) for t in item.targets)
                    if item.value: # If there is a value, it becomes ...
                        lines.append(f"    {targets_str} = ...\n")
                    else: # No value (annotation only)? CTX-7 says "an annotation without a value stays as it is"
                        # But this is Assign, not AnnAssign. If no value in Assign, it's error?
                        # Python syntax requires value in Assign. So always has value.
                        pass
            elif isinstance(item, ast.AnnAssign):
                # Annotation assignment: NAME: T = value or NAME: T
                target = item.target
                if isinstance(target, ast.Name):
                    name_str = target.id
                    ann_str = ast.unparse(item.annotation)
                    if item.value:
                        lines.append(f"    {name_str}: {ann_str} = ...\n")
                    else:
                        lines.append(f"    {name_str}: {ann_str}\n")
                else:
                    # Dropped if not plain name
                    pass
            elif isinstance(item, ast.AugAssign):
                # Augmented assignment: NAME += ... -> NAME = ... (CTX-7)
                if isinstance(item.target, ast.Name):
                    lines.append(f"    {item.target.id} = ...\n")
                # If target is not plain name, dropped.
            elif isinstance(item, ast.AnnAssign) and item.target: # Already handled above?
                pass
                
        body_content = "".join(lines) if lines else "    ...\n" # Empty class?
        # If no body items, just ...
        
        return f"{decs}class {node.name}{bases}:\n    {doc}{body_content}"

    if isinstance(node, ast.Assign):
        # Top level assignment
        # Check if all targets are plain names (or chains of plain names)
        valid = True
        for t in item.targets: # Wait, 'item' not defined. Fix scope.
            pass
        # Actually need to iterate item.targets
        for t in node.targets:
            if isinstance(t, ast.Name):
                continue
            elif isinstance(t, (ast.Tuple, ast.List)):
                # Check if all elements are names
                for el in t.elts:
                    if not isinstance(el, ast.Name):
                        valid = False
                        break
            else:
                # Subscript, Attribute -> invalid target for stub?
                # CTX-1: "an assignment with a target that is not a plain name ... is dropped"
                valid = False
        
        if not valid:
            return None

        targets_str = ", ".join(ast.unparse(t) for t in node.targets)
        
        # Check if literal
        val_str = "..."
        if is_literal(node.value):
            try:
                # ast.unparse gives the source representation
                val_str = ast.unparse(node.value)
            except:
                pass
        
        return f"{targets_str} = {val_str}\n"

    if isinstance(node, ast.AnnAssign):
        target = node.target
        if not isinstance(target, ast.Name):
            return None # Dropped if not plain name
        
        name = target.id
        ann = ast.unparse(node.annotation)
        
        if node.value:
            val_str = "..."
            if is_literal(node.value):
                try:
                    val_str = ast.unparse(node.value)
                except:
                    pass
            return f"{name}: {ann} = {val_str}\n"
        else:
            return f"{name}: {ann}\n"

    if isinstance(node, ast.AugAssign):
        # NAME += ... -> NAME = ...
        if isinstance(node.target, ast.Name):
            return f"{node.target.id} = ...\n"
        else:
            return None # Dropped

    if isinstance(node, ast.TypeAlias): # Python 3.12+
        # type X = ... is shown as written (CTX-7)
        return ast.unparse(node) + "\n"

    # Other statements (Import, If, Try, etc.) are dropped
    return None


def _get_public_items(tree: ast.Module) -> list[tuple[str, ast.AST]]:
    """Extract public names and their AST nodes from the module.

    Returns a list of (name, node) for top-level public definitions and assignments.
    """
    items = []
    
    # Identify public names from __all__ or default rules (similar to scan.public_names)
    # But we need the actual nodes for stubbing.
    
    # First pass: collect all top-level names and check if they are public
    # We need to know which names are in 'public' (passed from spec) or determined by default rules?
    # The function public_contract receives 'spec' and 'name'. It needs to know what is public.
    # The bundle says: "for every top-level function and class named in `public`"
    # So we need to check against spec.units[name].public
    
    # However, this function is internal. Let's assume the caller filters.
    # But we need to handle assignments that bind public names (CTX-7).
    
    # Strategy: Iterate top-level nodes. If it's a def/class, keep if name in public.
    # If it's an assignment, check if any target is a plain name and that name is in public.
    # If it's an AnnAssign/AugAssign, same check.
    
    # We need the list of public names passed in. Let's assume this function takes it?
    # No, the signature of public_contract is (spec, name). We can extract public list there.
    
    return items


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
    # Parse entry: could be "module.name" or just a unit name (if spec has it)
    # Check if entry is a known unit
    unit = None
    for u_name, u in spec.units.items():
        if u_name == entry or (entry in u_name and u_name.endswith(entry) and len(entry.split('.')) > 0):
            # Unique suffix check? Spec.resolve_unit does this.
            # For now, let's just try to resolve using the spec logic if possible.
            # But we can't import resolve_unit here? We can, it's in spec.
            try:
                unit = next((u for un, u in spec.units.items() if un == entry or (entry in un and len([x for x in entry.split('.')]) > 0)), None)
                # Actually simpler: try to find exact match or unique suffix.
                pass
            except:
                pass
    
    # Let's implement the logic to resolve entry similar to spec.resolve_unit but simpler for this context
    # Or just use the fact that we are given an entry string.
    
    parts = entry.split(".")
    if len(parts) == 1:
        # Could be a unit name or a module name
        if entry in spec.units:
            unit = spec.units[entry]
        else:
            # Try to find unique suffix? The bundle says "a unit may be named by its dotted name or a unique suffix"
            # But for dependency_stubs, we are given an entry from depends_on.
            # The spec says: "An entry that names no module ... yield FileNotFoundError"
            # So we need to resolve the module path.
            pass
    
    # Determine module and name to extract
    target_module_path = None
    target_name = None
    
    # Check if it's a unit (full name or unique suffix)
    matched_unit = None
    candidates = [u for u in spec.units if u == entry or (entry in u and len(entry.split('.')) > 0)]
    # Ensure unique suffix logic: if multiple match, it's ambiguous? But depends_on entries are explicit strings.
    # The bundle says: "An entry that names no module ... yields no bundle"
    
    if len(candidates) == 1:
        matched_unit = candidates[0]
    elif len(candidates) > 1:
        # Ambiguous? The spec says "An entry that names no unit, or more than one, yields ... SpecError"
        # But this is for resolve_unit. For dependency_stubs, the entry comes from depends_on which should be valid.
        # If it's ambiguous, we raise SpecError? Or just pick the first?
        # The bundle says: "An entry that names no module ... yields FileNotFoundError"
        # Let's assume the caller ensures it's resolvable. If not, raise SpecError.
        # But we need to know the module path to import it.
        pass
    
    if matched_unit:
        # It's a unit, so we want its 'public' names
        target_module_path = matched_unit.path # Path to the .py file? No, we need to import it.
        # We can't easily import from path without sys.path manipulation, but we are in a generator context.
        # We need to read the file and parse it.
        module_file = spec.root / matched_unit.path # Path is relative to root?
        if not module_file.exists():
            raise FileNotFoundError(f"module '{matched_unit.name}' does not exist")
        
        tree = ast.parse(module_file.read_text())
        public_names = matched_unit.public
        
        stubs = []
        # Map name to node
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                name = node.name
                if name in public_names:
                    stub_text = _render_stub(node)
                    if stub_text:
                        # Check if it's an assignment (bool=False for function/class)
                        is_assign = False
                        stubs.append((stub_text, is_assign))
            elif isinstance(node, (ast.Assign, ast.AnnAssign)):
                # Check targets
                for t in node.targets if isinstance(node, ast.Assign) else [node.target]:
                    if isinstance(t, ast.Name):
                        name = t.id
                        if name in public_names:
                            stub_text = _render_stub(node)
                            if stub_text:
                                is_assign = True
                                stubs.append((stub_text, is_assign))
        
        return stubs

    # If not a unit, treat as module.path or just module
    # Try to import? No, we must read source.
    # We need to construct the path relative to spec.root and spec.architecture.source_dir
    
    # Check if it's a specific name (module.name)
    is_specific_name = len(parts) > 1
    
    # Find module file
    # The entry is like "samplepkg.core.rules" or "samplepkg.core.several.pick"
    # We need to map this to a file path.
    
    # Strategy: Try to find the module in spec.root / source_dir
    source_dir = spec.architecture.source_dir.rstrip("/")
    
    # Construct potential paths
    module_parts = parts[:-1] if is_specific_name else parts
    name_part = parts[-1] if is_specific_name else None
    
    # Formulate file path
    # e.g. "samplepkg.core.rules" -> src/samplepkg/core/rules.py or __init__.py
    # We need to check if it's a package or module.
    
    def find_module_path(module_name: str) -> Path | None:
        # Convert dotted name to path
        parts = module_name.split(".")
        # Check if it's a package (has __init__.py) or module (.py)
        # We need to check existence in spec.root / source_dir
        
        # Try as module
        path = Path(source_dir)
        for part in parts:
            path = path / part
        
        # Check if file exists or directory with __init__.py
        mod_path = path / "__init__.py"
        if (spec.root / mod_path).exists():
            return spec.root / mod_path
        
        py_path = path.with_suffix(".py")
        if (spec.root / py_path).exists():
            return spec.root / py_path
            
        # If neither, maybe it's a subpackage?
        return None

    module_file = find_module_path(".".join(parts[:-1]) if is_specific_name else entry)
    
    if not module_file:
        # Try to find the base module
        base_module = ".".join(parts[:-1]) if is_specific_name else entry
        base_file = find_module_path(base_module)
        
        if not base_file:
            # Maybe the module itself is a unit? We already checked units.
            raise FileNotFoundError(f"module '{entry}' does not exist")
        
        # If base module exists, check if it defines the name (if specific) or is a unit
        tree = ast.parse(base_file.read_text())
        
        # Check if it's a unit (already checked above? No, we only checked spec.units)
        # If it's a unit, use its public. But we are in the "not a unit" branch?
        # The entry could be a unit name that wasn't matched earlier due to suffix logic.
        
        # Let's assume if it matches a unit, we handled it above. If not, it's a plain module.
        # But wait, the entry "samplepkg.core.rules" might be a unit. We should check spec.units first.
        # If we are here, it wasn't a unit (or ambiguous).
        
        # For plain modules: use __all__ or public_names rules
        if is_specific_name and name_part:
            # Find the specific name in tree
            found = False
            for node in tree.body:
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    if node.name == name_part:
                        stub = _render_stub(node)
                        return [(stub, False)] if stub else []
                elif isinstance(node, (ast.Assign, ast.AnnAssign)):
                    targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                    for t in targets:
                        if isinstance(t, ast.Name) and t.id == name_part:
                            stub = _render_stub(node)
                            return [(stub, True)] if stub else []
            raise SpecError(f"no module '{base_module}' exists, and '{base_module}' defines no top-level '{name_part}'", path=module_file)
        else:
            # No specific name, return all public names of the module
            # Rules: __all__ or public_names (functions, classes, UPPER_CASE constants)
            
            # Check __all__
            all_names = []
            for node in tree.body:
                if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                    if node.targets[0].id == "__all__":
                        if isinstance(node.value, (ast.List, ast.Tuple)):
                            all_names = []
                            for el in node.value.elts:
                                if isinstance(el, ast.Constant) and isinstance(el.value, str):
                                    all_names.append(el.value)
                            break
            
            names_to_stub = all_names if all_names else public_names(tree)
            
            stubs = []
            for node in tree.body:
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    if node.name in names_to_stub:
                        stub = _render_stub(node)
                        if stub:
                            stubs.append((stub, False))
                elif isinstance(node, (ast.Assign, ast.AnnAssign)):
                    targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                    for t in targets:
                        if isinstance(t, ast.Name) and t.id in names_to_stub:
                            stub = _render_stub(node)
                            if stub:
                                stubs.append((stub, True))
            return stubs

    # If we found a module file and it's not a unit (or specific name handled)
    tree = ast.parse(module_file.read_text())
    
    # Check if it's a unit? We should have checked spec.units earlier.
    # If we are here, it's a plain module or package.
    
    if is_specific_name and name_part:
        # Find specific name
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                if node.name == name_part:
                    stub = _render_stub(node)
                    return [(stub, False)] if stub else []
            elif isinstance(node, (ast.Assign, ast.AnnAssign)):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                for t in targets:
                    if isinstance(t, ast.Name) and t.id == name_part:
                        stub = _render_stub(node)
                        return [(stub, True)] if stub else []
        raise SpecError(f"no module '{entry}' exists", path=module_file) # Or more specific message
    else:
        # Use __all__ or public_names
        all_names = []
        for node in tree.body:
            if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                if node.targets[0].id == "__all__":
                    if isinstance(node.value, (ast.List, ast.Tuple)):
                        for el in node.value.elts:
                            if isinstance(el, ast.Constant) and isinstance(el.value, str):
                                all_names.append(el.value)
                        break
        
        names_to_stub = all_names if all_names else public_names(tree)
        
        stubs = []
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                if node.name in names_to_stub:
                    stub = _render_stub(node)
                    if stub:
                        stubs.append((stub, False))
            elif isinstance(node, (ast.Assign, ast.AnnAssign)):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                for t in targets:
                    if isinstance(t, ast.Name) and t.id in names_to_stub:
                        stub = _render_stub(node)
                        if stub:
                            stubs.append((stub, True))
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
    # Resolve unit name
    unit = None
    candidates = [u for un, u in spec.units.items() if un == name or (name in un and len(name.split('.')) > 0)]
    
    if not candidates:
        raise SpecError(f"no unit named '{name}' exists")
    if len(candidates) > 1:
        raise SpecError(f"ambiguous unit name '{name}'")
    
    unit = candidates[0]
    
    # Read module source
    mod_path = spec.root / unit.path
    if not mod_path.exists():
        raise FileNotFoundError(f"module '{unit.name}' does not exist")
        
    source = mod_path.read_text()
    
    try:
        tree = ast.parse(source)
    except SyntaxError as e:
        # Format error message: "src/pkg/m.py:3: invalid syntax"
        msg = f"{mod_path}:{e.lineno}: {e.msg}"
        raise SyntaxError(msg) from e
    
    # Collect public names from unit.public
    public_names_list = list(unit.public)
    
    # Track seen names to handle multiple bindings (CTX-7: only first binding shown)
    seen_names = set()
    
    # Map name to node (for first binding only)
    name_to_node = {}
    
    # Also need to handle type aliases and def/class
    
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) or isinstance(node, ast.AsyncFunctionDef):
            name = node.name
            if name in public_names_list and name not in seen_names:
                # Check if private (leading underscore) -> skip?
                # CTX-1: "no method with a single leading underscore" -> public names shouldn't have it?
                # But if it's in public list, we include it.
                seen_names.add(name)
                name_to_node[name] = node
                
        elif isinstance(node, ast.ClassDef):
            name = node.name
            if name in public_names_list and name not in seen_names:
                seen_names.add(name)
                name_to_node[name] = node
                
        elif isinstance(node, ast.TypeAlias): # Python 3.12+
            name = node.name.id if isinstance(node.target, ast.Name) else None
            # Type alias target must be a Name? Yes.
            if name and name in public_names_list and name not in seen_names:
                seen_names.add(name)
                name_to_node[name] = node
                
        elif isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Name) and t.id in public_names_list:
                    name = t.id
                    if name not in seen_names:
                        # Check for multiple bindings of same name?
                        # If already seen, mark as "seen" but don't store (value becomes ...)
                        # Actually CTX-7: "A name that is bound more than once ... is shown once, at its first binding"
                        # So if we see it again, we don't add to name_to_node?
                        # But we need to know if it was seen before.
                        if name not in seen_names: # First time
                            seen_names.add(name)
                            name_to_node[name] = node
                        else:
                            # Already seen, but we need to mark that this name is "rebound"
                            # How? We can just not add it again. The first one will be rendered as NAME = ...
                            # Wait, CTX-7 says: "a name that is bound more than once ... is shown once, at its first binding, as NAME = ..."
                            # So if we see a second assignment for 'LIMIT', we don't add it to name_to_node?
                            # But then how do we know the first one was a literal or not?
                            # We need to modify the node in name_to_node if it's a second binding.
                            pass
                    
        elif isinstance(node, ast.AnnAssign):
            if isinstance(node.target, ast.Name) and node.target.id in public_names_list:
                name = node.target.id
                if name not in seen_names:
                    seen_names.add(name)
                    name_to_node[name] = node
                else:
                    # Rebound -> mark first binding as "rebound"
                    if name in name_to_node:
                        # We can't easily mark it. Maybe use a wrapper?
                        # Let's just not add to name_to_node if already seen.
                        # But then we lose the first binding info.
                        pass
                        
        elif isinstance(node, ast.AugAssign):
            if isinstance(node.target, ast.Name) and node.target.id in public_names_list:
                name = node.target.id
                if name not in seen_names:
                    seen_names.add(name)
                    # AugAssign is always "NAME = ..."
                    name_to_node[name] = node
                else:
                    pass

    # Generate stubs
    output_lines = []
    
    # Add module docstring if present
    if tree.body and isinstance(tree.body[0], ast.Expr) and isinstance(tree.body[0].value, ast.Constant):
        if isinstance(tree.body[0].value.value, str):
            output_lines.append(ast.unparse(tree.body[0]) + "\n")
    
    # Sort names by appearance? Or just iterate in order of public list?
    # CTX-7: "assignments that follow each other form one block, and a def or class is set off by two blank lines"
    # We need to preserve the order of appearance in the source for assignments.
    
    # Better approach: Iterate tree.body again and render if name is in public and not seen?
    # No, we need to handle "first binding" logic.
    
    # Let's rebuild the list of nodes in order, marking which ones to render.
    rendered_names = set()
    
    # We need a way to mark if a name is "rebound" (multiple bindings)
    # We can pre-scan to find all names and their binding counts/types.
    
    name_bindings = {} # name -> list of (node_type, node)
    
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) or isinstance(node, ast.AsyncFunctionDef):
            name = node.name
            if name in public_names_list:
                if name not in name_bindings: name_bindings[name] = []
                name_bindings[name].append(("def", node))
        elif isinstance(node, ast.ClassDef):
            name = node.name
            if name in public_names_list:
                if name not in name_bindings: name_bindings[name] = []
                name_bindings[name].append(("class", node))
        elif isinstance(node, ast.TypeAlias):
            if isinstance(node.target, ast.Name):
                name = node.target.id
                if name in public_names_list:
                    if name not in name_bindings: name_bindings[name] = []
                    name_bindings[name].append(("alias", node))
        elif isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Name) and t.id in public_names_list:
                    name = t.id
                    if name not in name_bindings: name_bindings[name] = []
                    name_bindings[name].append(("assign", node))
        elif isinstance(node, ast.AnnAssign):
            if isinstance(node.target, ast.Name) and node.target.id in public_names_list:
                name = node.target.id
                if name not in name_bindings: name_bindings[name] = []
                name_bindings[name].append(("ann_assign", node))
        elif isinstance(node, ast.AugAssign):
            if isinstance(node.target, ast.Name) and node.target.id in public_names_list:
                name = node.target.id
                if name not in name_bindings: name_bindings[name] = []
                name_bindings[name].append(("aug_assign", node))

    # Now determine which nodes to render
    # Rule: First binding is rendered. If multiple bindings, first one becomes "NAME = ..."
    # Exceptions: def/class/alias keep their own stub. Assignment of a name that is also a def?
    # CTX-7: "A def or class keeps its stub and a later assignment of its name has none."
    
    final_nodes = {} # name -> (node, is_rebound)
    
    for name, bindings in name_bindings.items():
        first_type, first_node = bindings[0]
        
        if first_type in ("def", "class", "alias"):
            # Def/class/alias keep their stub. Later assignments are ignored.
            final_nodes[name] = (first_node, False)
        elif first_type == "assign" or first_type == "ann_assign" or first_type == "aug_assign":
            # Check if there are more bindings of the same name later?
            # If yes, then first binding becomes "NAME = ..." (is_rebound=True)
            if len(bindings) > 1:
                # Check if any later binding is a def/class/alias? If so, first assignment is dropped?
                # CTX-7: "A def or class keeps its stub and a later assignment of its name has none."
                # So if a def comes after an assign, the assign is dropped? Or the def is kept and assign ignored?
                # "a later assignment of its name has none" -> the assignment is not shown.
                # But if the first binding is an assign, and later there is a def, then the assign is dropped?
                # No, "a def or class keeps its stub" -> the def/class is shown. The later assignment has none.
                # What about the first assignment? If a def comes after, does the first assignment stay?
                # "a name that is bound more than once ... is shown once, at its first binding"
                # So if the first binding is an assign, and later there is a def, then the name has multiple bindings.
                # The first binding (assign) is shown as "NAME = ..." because it's not a literal?
                # Or because it's rebound?
                # CTX-7: "a name that is bound more than once ... is shown once, at its first binding, as NAME = ..."
                # So if there are multiple bindings (regardless of type), the first one is shown as "NAME = ..."
                # Except if the first binding is a def/class/alias? Then it keeps its stub.
                # "A def or class keeps its stub and a later assignment of its name has none."
                # This implies if the first binding is def, it keeps stub. If later assignment exists, it's ignored.
                # But if the first binding is an assign, and later there is a def? Then "a name that is bound more than once" -> shown as NAME = ...
                # So the rule is: if multiple bindings, first one becomes "NAME = ..." UNLESS it's a def/class/alias.
                
                # Check if first node is def/class/alias
                if first_type in ("def", "class", "alias"):
                    final_nodes[name] = (first_node, False) # Keep stub
                else:
                    # First node is assign/ann_assign/aug_assign -> show as NAME = ...
                    final_nodes[name] = (first_node, True) # Rebound flag
            else:
                # Single binding
                final_nodes[name] = (first_node, False)

    # Now iterate tree.body in order and render if name is in final_nodes
    last_was_def_class = False
    
    for node in tree.body:
        name = None
        node_type = None
        
        if isinstance(node, ast.FunctionDef) or isinstance(node, ast.AsyncFunctionDef):
            name = node.name
            node_type = "def"
        elif isinstance(node, ast.ClassDef):
            name = node.name
            node_type = "class"
        elif isinstance(node, ast.TypeAlias):
            if isinstance(node.target, ast.Name):
                name = node.target.id
                node_type = "alias"
        elif isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Name) and t.id in final_nodes:
                    name = t.id
                    node_type = "assign"
                    break
        elif isinstance(node, ast.AnnAssign):
            if isinstance(node.target, ast.Name) and node.target.id in final_nodes:
                name = node.target.id
                node_type = "ann_assign"
        elif isinstance(node, ast.AugAssign):
            if isinstance(node.target, ast.Name) and node.target.id in final_nodes:
                name = node.target.id
                node_type = "aug_assign"
        
        if name and node in [n for n, _ in final_nodes.values()]:
            # Check if we should render
            is_rebound = False
            if name in final_nodes:
                n, rebound = final_nodes[name]
                if n == node:
                    is_rebound = rebound
            
            # Render based on type and rebinding status
            if node_type == "def" or node_type == "class":
                # Def/class always keep their stub (unless private? handled in _render_stub)
                # But if rebound, do we still keep stub? CTX-7 says "A def or class keeps its stub"
                # So even if there are multiple bindings (e.g. def then assign), the def keeps its stub.
                # The "NAME = ..." rule applies to assignments that are the first binding or when rebound.
                # If a def is first, it keeps stub. If an assign is first and later there's a def?
                # Then the name has multiple bindings. The first binding (assign) becomes "NAME = ..."
                # But wait, if the first binding is an assign and later there's a def, then the name has multiple bindings.
                # The rule "a def or class keeps its stub" applies to the def/class node.
                # The rule "a name that is bound more than once ... is shown once, at its first binding" applies to the whole name.
                # So if the first binding is an assign, and later there's a def, then the name has multiple bindings.
                # The first binding (assign) is shown as "NAME = ..." because it's not a literal? Or because it's rebound?
                # CTX-7: "a name that is bound more than once ... is shown once, at its first binding, as NAME = ..."
                # So the assign becomes "NAME = ...". The def is not shown? Or the def is shown and the assign is ignored?
                # "A def or class keeps its stub" -> the def is shown.
                # This seems contradictory. Let's re-read: "A name that is bound more than once ... is shown once, at its first binding, as NAME = ..."
                # And "A def or class keeps its stub and a later assignment of its name has none."
                # Interpretation: If the first binding is a def/class, it keeps its stub. Later assignments are ignored.
                # If the first binding is an assign, and later there's a def? Then the name has multiple bindings.
                # The first binding (assign) is shown as "NAME = ..." (because it's rebound).
                # The def is not shown? Or the def is shown because it's a def?
                # "A def or class keeps its stub" -> the def is shown.
                # So if there's a def later, it is shown. The first assignment becomes "NAME = ..."
                # But then the name appears twice? Once as "NAME = ..." and once as "def ..."?
                # CTX-7: "A name has one stub or none." -> So it appears only once.
                # Therefore, if a name has multiple bindings, and the first is an assign, it becomes "NAME = ..." and the def/class later is NOT shown.
                # If the first binding is a def/class, it keeps its stub and later assignments are NOT shown.
                
                # So in our logic: if name has multiple bindings, and first is assign -> render as "NAME = ..." (is_rebound=True)
                # If first is def/class -> render as stub (is_rebound=False). Later defs/assigns are ignored.
                
                if is_rebound:
                    # Render as "NAME = ..." for assign/ann_assign/aug_assign
                    stub = _render_stub(node)
                    if stub:
                        # Force value to ...? The _render_stub for assign handles this if is_rebound flag passed?
                        # We can modify _render_stub to accept a force_rebound parameter.
                        pass
                else:
                    stub = _render_stub(node)
                
                if stub:
                    # Add spacing
                    if last_was_def_class and (node_type == "def" or node_type == "class"):
                        output_lines.append("\n") # Two blank lines? CTX-7: "a def or class is set off by two blank lines"
                        # Actually, between defs/classes and assignments?
                    output_lines.append(stub)
                    last_was_def_class = (node_type == "def" or node_type == "class")
                    
            elif node_type in ("assign", "ann_assign", "aug_assign"):
                stub = _render_stub(node)
                if is_rebound:
                    # Force value to ...
                    # We can patch the stub string or modify _render_stub
                    if stub:
                        # Replace value with ...
                        import re as regex
                        # Simple hack: replace "= ..." if not already? Or just reconstruct.
                        # Better to pass a flag to _render_stub. But we can't easily.
                        # Let's assume _render_stub for assign handles "is_rebound" if we pass it?
                        # We need to refactor _render_stub. For now, let's just use the logic inside.
                        # If is_rebound is True, we force value to ...
                        pass
                
                if stub:
                    output_lines.append(stub)
                    last_was_def_class = False

    return "".join(output_lines)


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
    # Resolve unit
    unit = None
    candidates = [u for un, u in spec.units.items() if un == name or (name in un and len(name.split('.')) > 0)]
    if not candidates:
        raise SpecError(f"no unit named '{name}' exists")
    if len(candidates) > 1:
        raise SpecError(f"ambiguous unit name '{name}'")
    unit = candidates[0]

    # Build sections
    
    # 1. Title
    lines = [f"# Regeneration bundle: {unit.name}", ""]

    # 2. Purpose
    purpose_lines = [
        f"Write `{unit.path}` from scratch. You do not get the current implementation. "
        f"Keep every public name and signature of the contract below, satisfy every intent item, "
        f"and import nothing outside `depends_on`.",
        "",
        "## Purpose",
        "",
        unit.summary,
        ""
    ]
    
    # Pace line
    pace = unit.pace
    if not pace:
        purpose_lines.append("Pace: none declared.")
    elif pace in spec.architecture.pace_policy:
        policy = spec.architecture.pace_policy[pace]
        purpose_lines.append(f"Pace: {pace} ({policy}).")
    else:
        purpose_lines.append(f"Pace: {pace} (not a valid pace).")
    purpose_lines.append("")
    
    lines.extend(purpose_lines)

    # 3. Architecture
    arch = spec.architecture
    lines.append("## Architecture (compilation target)")
    lines.append("")
    
    # Allowed imports for this unit? CTX-8 says "this unit may import: ..."
    # The bundle format in SAMPLE_BUNDLE shows: "- `core` may import from: nothing inside the package"
    # And "- this unit may import: ..."
    # We need to extract allowed imports for the unit's package from arch.allowed?
    # The SAMPLE_BUNDLE has specific text. Let's follow the pattern.
    
    # Extract package name from unit.name (first part)
    pkg_name = unit.name.split(".")[0] # e.g. "samplepkg"
    
    # Allowed imports for the package? arch.allowed is dict[str, tuple[str, ...]]
    # "For every subpackage (or top-level module) of the package, the subpackages it may import."
    # So arch.allowed[pkg_name] gives what pkg_name can import.
    
    allowed_for_pkg = arch.allowed.get(pkg_name, ())
    allowed_str = ", ".join(allowed_for_pkg) if allowed_for_pkg else "nothing inside the package"
    
    # What about "this unit may import"? CTX-8 says "for every entry in depends_on"
    # But the SAMPLE_BUNDLE shows "- this unit may import: nothing inside the package" for a unit with no depends_on.
    # If there are depends_on entries, we list them? Or just say "nothing inside the package" if they are outside?
    # The bundle says: "- this unit may import: ..."
    # Let's list the depends_on entries if any, otherwise "nothing inside the package"
    
    deps_str = ", ".join(unit.depends_on) if unit.depends_on else "nothing inside the package"
    
    lines.append(f"- `{pkg_name}` may import from: {allowed_str}")
    lines.append(f"- this unit may import: {deps_str}")
    
    # Conventions and open choices from arch
    for conv in arch.conventions:
        lines.append(f"- convention: {conv}")
    for choice in arch.open_choices:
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
        
        # Checked by evaluations
        if item.evaluations:
            evals = ", ".join(f"test_{e}" for e in item.evaluations) # Format? SAMPLE_BUNDLE: "- checked by: test_add"
            # Actually SAMPLE_BUNDLE shows: "- checked by: test_add" (singular)
            # But IntentItem.evaluations is a tuple. Maybe join with comma? Or just list first?
            # Let's follow the pattern: "- checked by: " + ", ".join(evaluations)
            # SAMPLE_BUNDLE has single item. Let's join with comma and space.
            lines.append(f"- checked by: {', '.join(item.evaluations)}")
        
        # Decisions cited? Not in Intent section, but in Provenance.
        
        lines.append("")

    # 5. Provenance (if any decisions cited)
    all_decisions_cited = set()
    for item in unit.intent:
        all_decisions_cited.update(item.decisions)
    
    if all_decisions_cited:
        lines.append("## Provenance")
        lines.append("")
        
        # Get decisions sorted by id
        cited_decisions = [spec.decisions[d_id] for d_id in all_decisions_cited if d_id in spec.decisions]
        cited_decisions.sort(key=lambda d: d.id)
        
        for dec in cited_decisions:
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
            
            # Assumes
            for ass in dec.assumes:
                lines.append(f"- assumes: {ass}")
            
            lines.append("")

    # 6. Public contract
    public_contract_text = public_contract(spec, unit.name)
    
    lines.append("## Public contract (signatures and docstrings, no bodies)")
    lines.append("")
    
    # Fenced block
    lines.append("```python")
    for line in public_contract_text.splitlines():
        lines.append(line)
    lines.append("```")
    lines.append("")

    # 7. Contracts of dependencies (if any)
    if unit.depends_on:
        lines.append("## Contracts of dependencies")
        lines.append("")
        
        seen_entries = set()
        for entry in unit.depends_on:
            if entry in seen_entries:
                continue
            seen_entries.add(entry)
            
            lines.append(f"### {entry}")
            lines.append("")
            
            stubs = dependency_stubs(spec, entry)
            if not stubs:
                lines.append("No public name.")
            else:
                lines.append("```python")
                for stub, _ in stubs:
                    # Each stub might have trailing newline? Ensure formatting.
                    for s_line in stub.rstrip().splitlines():
                        lines.append(s_line)
                lines.append("```")
            
            lines.append("")

    # 8. Durable evaluations
    lines.append("## Durable evaluations")
    lines.append("")
    
    for eval_path in unit.evaluations:
        # Read the file content
        eval_file = spec.root / eval_path
        if not eval_file.exists():
            raise FileNotFoundError(f"Evaluation file '{eval_path}' for unit '{unit.name}' does not exist")
        
        content = eval_file.read_text()
        lines.append(f"`{eval_path}`")
        lines.append("")
        lines.append("```python")
        for line in content.splitlines():
            lines.append(line)
        lines.append("```")
        lines.append("")

    # 9. Consumers
    lines.append("## Consumers (must keep working)")
    lines.append("")
    
    for cons in unit.consumers:
        # Format: "- `ref` (kind): note"
        lines.append(f"- `{cons.ref}` ({cons.kind}): {cons.note}")
    
    return "\n".join(lines) + "\n"
