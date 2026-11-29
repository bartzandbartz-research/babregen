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


def _render_stub(node: ast.AST, is_public_name: bool = False, force_rebound: bool = False) -> str | None:
    """Render a top-level definition to its stub form.

    Returns None if the node should not be included (private, nested, etc.).
    If force_rebound is True, assignments are rendered as NAME = ... regardless of value.
    """
    # Handle functions and classes
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        # Skip private functions/methods (single leading underscore) but keep dunder
        if node.name.startswith("_") and not node.name.startswith("__"):
            return None
        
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
        # Skip private classes (single leading underscore) but keep dunder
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
                    # Indent the whole block by 4 spaces
                    lines.append("    " + res.rstrip())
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
                        valid_targets.append(t)
                    elif isinstance(t, (ast.Tuple, ast.List)):
                        # Check if all elements are names
                        all_names = True
                        for el in t.elts:
                            if not isinstance(el, ast.Name):
                                all_names = False
                        if all_names:
                            valid_targets.append(t)
                    # else: Subscript, Attribute -> invalid target for stub? Dropped.
                
                if valid_targets:
                    targets_str = ", ".join(ast.unparse(t) for t in valid_targets)
                    # Value is always ... for class level assignments (CTX-1)
                    lines.append(f"    {targets_str} = ...\n")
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
                # else: Dropped if not plain name
            elif isinstance(item, ast.AugAssign):
                # Augmented assignment: NAME += ... -> NAME = ... (CTX-7)
                if isinstance(item.target, ast.Name):
                    lines.append(f"    {item.target.id} = ...\n")
                # If target is not plain name, dropped.
                
        body_content = "".join(lines) if lines else "    ...\n" # Empty class?
        
        return f"{decs}class {node.name}{bases}:\n{doc}{body_content}"

    if isinstance(node, ast.Assign):
        # Top level assignment
        valid_targets = []
        for t in node.targets:
            if isinstance(t, ast.Name):
                valid_targets.append(t)
            elif isinstance(t, (ast.Tuple, ast.List)):
                # Check if all elements are names
                all_names = True
                for el in t.elts:
                    if not isinstance(el, ast.Name):
                        all_names = False
                if all_names:
                    valid_targets.append(t)
            # else: Subscript, Attribute -> invalid target for stub? Dropped.
        
        if not valid_targets:
            return None

        targets_str = ", ".join(ast.unparse(t) for t in valid_targets)
        
        # Check if literal or force_rebound
        val_str = "..."
        if not force_rebound and is_literal(node.value):
            try:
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
        
        if force_rebound:
            # Force value to ... and remove annotation? No, CTX-7 says "no annotation is kept" for rebound.
            # But wait, the test expects "NAME = ..." without annotation for rebound.
            return f"{name} = ...\n"
        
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


def _get_public_items(tree: ast.Module, public_names_list: list[str]) -> list[tuple[str, ast.AST]]:
    """Extract public names and their AST nodes from the module.

    Returns a list of (name, node) for top-level public definitions and assignments.
    """
    items = []
    
    # Track seen names to handle multiple bindings (CTX-7: only first binding shown)
    seen_names = set()
    
    # Map name to node (for first binding only)
    name_to_node = {}
    
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) or isinstance(node, ast.AsyncFunctionDef):
            name = node.name
            if name in public_names_list and name not in seen_names:
                seen_names.add(name)
                name_to_node[name] = node
                
        elif isinstance(node, ast.ClassDef):
            name = node.name
            if name in public_names_list and name not in seen_names:
                seen_names.add(name)
                name_to_node[name] = node
                
        elif isinstance(node, ast.TypeAlias): # Python 3.12+
            if isinstance(node.target, ast.Name):
                name = node.target.id
                if name in public_names_list and name not in seen_names:
                    seen_names.add(name)
                    name_to_node[name] = node
                
        elif isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Name) and t.id in public_names_list:
                    name = t.id
                    if name not in seen_names:
                        seen_names.add(name)
                        # If later we find another binding, we'll mark this as rebound
                        name_to_node[name] = node
                    
        elif isinstance(node, ast.AnnAssign):
            if isinstance(node.target, ast.Name) and node.target.id in public_names_list:
                name = node.target.id
                if name not in seen_names:
                    seen_names.add(name)
                    name_to_node[name] = node
                    
        elif isinstance(node, ast.AugAssign):
            if isinstance(node.target, ast.Name) and node.target.id in public_names_list:
                name = node.target.id
                if name not in seen_names:
                    seen_names.add(name)
                    # AugAssign is always "NAME = ..."
                    name_to_node[name] = node
    
    return [(name, node) for name, node in name_to_node.items()]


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
    # Check if entry is a known unit (exact match or unique suffix)
    matched_unit = None
    candidates = [u for un, u in spec.units.items() if un == entry or (entry in un and len(entry.split('.')) > 0)]
    
    if len(candidates) == 1:
        matched_unit = candidates[0]
    elif len(candidates) > 1:
        # Ambiguous? The spec says "An entry that names no unit, or more than one, yields ... SpecError"
        # But for dependency_stubs, the entry comes from depends_on which should be valid.
        # If it's ambiguous, we raise SpecError? Or just pick the first?
        # The bundle says: "An entry that names no module ... yields FileNotFoundError"
        # Let's assume the caller ensures it's resolvable. If not, raise SpecError.
        # But we need to know the module path to import it.
        raise SpecError(f"ambiguous unit name '{entry}'")

    if matched_unit:
        # It's a unit, so we want its 'public' names
        module_file = spec.root / matched_unit.path
        if not module_file.exists():
            raise FileNotFoundError(f"module '{matched_unit.name}' does not exist")
        
        tree = ast.parse(module_file.read_text())
        public_names_list = list(matched_unit.public)
        
        stubs = []
        # Map name to node
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                name = node.name
                if name in public_names_list:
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
                        if name in public_names_list:
                            stub_text = _render_stub(node)
                            if stub_text:
                                is_assign = True
                                stubs.append((stub_text, is_assign))
        
        return stubs

    # If not a unit, treat as module.path or just module
    parts = entry.split(".")
    is_specific_name = len(parts) > 1
    
    # Find module file
    source_dir = spec.architecture.source_dir.rstrip("/")
    
    def find_module_path(module_name: str) -> Path | None:
        # Convert dotted name to path
        parts = module_name.split(".")
        
        # Try as package (has __init__.py) or module (.py)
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

    # Determine target module path and name to extract
    if is_specific_name:
        base_module = ".".join(parts[:-1])
        name_part = parts[-1]
    else:
        base_module = entry
        name_part = None
    
    module_file = find_module_path(base_module)
    
    if not module_file:
        raise FileNotFoundError(f"module '{base_module}' does not exist")
    
    tree = ast.parse(module_file.read_text())
    
    if is_specific_name and name_part:
        # Find specific name in tree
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
    
    # Pre-scan to find all names and their binding counts/types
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
    final_nodes = {} # name -> (node, is_rebound)
    
    for name, bindings in name_bindings.items():
        first_type, first_node = bindings[0]
        
        if first_type in ("def", "class", "alias"):
            # Def/class/alias keep their stub. Later assignments are ignored.
            final_nodes[name] = (first_node, False)
        else:
            # Check if there are more bindings of the same name later?
            if len(bindings) > 1:
                # Check if any later binding is a def/class/alias? If so, first assignment is dropped?
                # CTX-7: "A def or class keeps its stub and a later assignment of its name has none."
                # So if a def comes after an assign, the assign is dropped? Or the def is kept and assign ignored?
                # "a later assignment of its name has none" -> the assignment is not shown.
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

    # Generate stubs
    output_lines = []
    
    # Add module docstring if present
    if tree.body and isinstance(tree.body[0], ast.Expr) and isinstance(tree.body[0].value, ast.Constant):
        if isinstance(tree.body[0].value.value, str):
            output_lines.append(ast.unparse(tree.body[0]) + "\n")
    
    # Iterate tree.body in order and render if name is in final_nodes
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
        
        if name and name in final_nodes:
            # Check if we should render
            is_rebound = False
            n, rebound = final_nodes[name]
            if n == node:
                is_rebound = rebound
            
            # Render based on type and rebinding status
            if node_type in ("def", "class"):
                # Def/class always keep their stub (unless private? handled in _render_stub)
                stub = _render_stub(node)
                
                if stub:
                    # Add spacing
                    if last_was_def_class and (node_type == "def" or node_type == "class"):
                        output_lines.append("\n") # Two blank lines? CTX-7: "a def or class is set off by two blank lines"
                    output_lines.append(stub)
                    last_was_def_class = True
                    
            elif node_type == "alias":
                stub = _render_stub(node)
                if stub:
                    output_lines.append(stub)
                    last_was_def_class = False
                    
            elif node_type in ("assign", "ann_assign", "aug_assign"):
                stub = _render_stub(node, force_rebound=is_rebound)
                if stub:
                    output_lines.append(stub)
                    last_was_def_class = False

    return "".join(output_lines)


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
    # Resolve unit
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
    
    # Extract package name from unit.name (first part)
    pkg_name = unit.name.split(".")[0] # e.g. "samplepkg"
    
    # Allowed imports for the package? arch.allowed is dict[str, tuple[str, ...]]
    allowed_for_pkg = arch.allowed.get(pkg_name, ())
    allowed_str = ", ".join(allowed_for_pkg) if allowed_for_pkg else "nothing inside the package"
    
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
            lines.append(f"- checked by: {', '.join(item.evaluations)}")
        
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
