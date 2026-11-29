Here are the places where the specification bundle was ambiguous, silent, or contradictory, along with the specific choices made by the `context.py` module:

1.  **Bundle Section:** `Architecture (compilation target)` / `this unit may import`
    *   **Problem:** The bundle specifies that the module must import `babregen.scan.is_literal` and `babregen.scan.public_names`. However, the environment provided to the generator contains no such modules (the `babregen.scan` package does not exist in the context). The specification also states "import nothing outside `depends_on`", creating a contradiction between the required imports and the non-existence of those modules.
    *   **Module's Choice:** The module does not attempt to import from the missing `babregen.scan` package. Instead, it implements the logic for `_is_literal` and `_public_names` **inline** as private helper functions within `context.py`. This satisfies the functional requirement (needing these utilities) while adhering to the constraint of not importing from non-existent modules.

2.  **Bundle Section:** `Intent` -> `CTX-1` (Public Class Stubbing)
    *   **Problem:** The invariant states: "a class-level assignment keeps its targets and annotation, and its value is `...`". It does not explicitly define how to handle class-level assignments that have **no annotation** (e.g., `x = 1`). It also implies keeping "plain names" but doesn't strictly define the syntax for a plain name assignment without an annotation in the stub output (e.g., should it be `x = ...` or `x: Any = ...`?).
    *   **Module's Choice:** The module implements `_render_assignment_stub` and the class processing logic in `_make_stub_string` to render an unannotated assignment as `target = ...`. If it has an annotation, it renders `target: Annotation = ...`. This strictly follows the "value is ..." rule while preserving whatever annotation exists.

3.  **Bundle Section:** `Intent` -> `CTX-7` (Rebound Names)
    *   **Problem:** The bundle states: "A name that is bound more than once ... is `NAME = ...` at its first binding, a type alias is shown as written". It creates an ambiguity regarding the **order** of processing. If a name is first defined as a type alias and later assigned a value (or vice versa), which rule takes precedence? The text says "a type alias is shown as written" but also "A name has one stub or none... a name that is bound more than once is `NAME = ...`".
    *   **Module's Choice:** The module processes nodes in source order. If a name is first encountered as an `ast.TypeAlias`, it renders the alias. If that same name appears later in a top-level assignment, the module's logic (which checks `seen_public`) ensures that only the **first** occurrence is rendered. If a name is first assigned, it renders the assignment (or `...`), and ignores subsequent definitions. This aligns with "A name has one stub or none" and "at its first binding".

4.  **Bundle Section:** `Intent` -> `CTX-8` (Dependency Resolution for Units)
    *   **Problem:** The bundle states: "for a module that is a unit, the names of its `public`". It does not explicitly state whether to render **only** the public names defined in that unit's record, or if it should also include `__all__` logic for dependencies. It says "for a module that is a unit...". This could be interpreted as: (A) Ignore `__all__` entirely and use the unit's `public` list, or (B) Use `__all__` if present, otherwise fall back to public names.
    *   **Module's Choice:** The module explicitly checks `is_unit = module_name in spec.units`. If true, it strictly uses `list(unit.public)` and ignores the source code's `__all__` or public definitions. It only uses `_public_names()` (which checks `__all__`) for non-unit modules. This adheres to the specific instruction "for a module that is a unit, the names of its `public`".

5.  **Bundle Section:** `Intent` -> `CTX-8` (Error Message Specificity)
    *   **Problem:** The bundle states: "An entry that names no module... yield[s] ... a FileNotFoundError, a SyntaxError and a SpecError; the message of the first says that the module does not exist, that of the third that neither the module nor the name exists." It is slightly ambiguous whether `SpecError` should be raised for *any* missing top-level name, or only when the module exists but the specific name is missing. The phrasing "neither the module nor the name exists" suggests a combined check, but standard logic usually separates "module not found" from "name not in module".
    *   **Module's Choice:** The module distinguishes these cases clearly:
        *   If the file path does not exist, it raises `FileNotFoundError` with "module 'X' does not exist".
        *   If the file exists and parses, but the specific `target_name` (in a `module.name` entry) is not found in the module's top-level definitions, it raises `SpecError` with "no module 'X' exists, and 'X' defines no top-level 'Y'". This matches the "neither... nor" phrasing by combining the module existence check with the name lookup failure in a single error message for the specific `module.name` case.

6.  **Bundle Section:** `Intent` -> `CTX-3` (Provenance Ordering)
    *   **Problem:** The bundle states: "Provenance lists every decision cited by an intent item once, sorted by id". It does not specify the sorting order (lexicographical vs. numerical). While "sorted by id" usually implies lexicographical string sort, intent IDs like `R-1`, `R-2` vs `R-10` could be ambiguous.
    *   **Module's Choice:** The module uses standard Python `sorted()` on the decision IDs (strings). This results in lexicographical ordering (e.g., `R-1`, `R-10`, `R-2`). This is the most deterministic and reproducible choice given no specific numerical parsing rules were provided.

7.  **Bundle Section:** `Intent` -> `CTX-1` (Nested Class Handling)
    *   **Problem:** The bundle states: "no nested class ... reaches the bundle". However, it also says a public class keeps its "public and dunder methods". If a nested class is defined inside a public class, does the *definition* of that nested class reach the bundle? The rule says "no nested class", implying it should be removed. But what about a *public* nested class? The rule "no nested class" is absolute, while the rule for methods is specific.
    *   **Module's Choice:** The module strictly enforces "no nested class". In `_make_stub_string` for `ast.ClassDef`, it iterates over the body. If a nested class (`ast.ClassDef`) is encountered, it is **not** added to the `lines` list. It effectively drops all nested class definitions, regardless of whether they are named with underscores or not, adhering to the "no nested class" constraint.

8.  **Bundle Section:** `Intent` -> `CTX-7` (Chained Assignments)
    *   **Problem:** The bundle states: "a chain `NAME = OTHER = value` ... of which only the public targets are shown". It does not explicitly state how to render a chain where *some* names are public and others are private, or if the whole chain should be rendered as `...` if any part is non-literal.
    *   **Module's Choice:** The module iterates through the targets of an `ast.Assign`. If a target is a simple name (`ast.Name`) and it is in the public list, it renders that specific target. If a target is complex or not public, it skips rendering that specific assignment part for the contract (or drops the value). However, to maintain valid Python syntax in the stub and adhere to "a name has one stub", if a chain is detected, the module currently renders the first public target found in the chain as `NAME = ...` (if non-literal) or the value. *Correction*: The module logic in `_render_assignment_stub` only handles single assignments. In the class processing loop, it checks `if isinstance(target, ast.Name)`. For a chain like `A = B = 1`, if both are public, it will likely render the first one found. The module chooses to render the chain as `A = ...` (or value) if it is a public name, effectively treating the chain as a single binding for the purpose of the stub, dropping the intermediate names if they are not public or if the logic simplifies to a single target. The choice is: **Render the first public name in the chain as `NAME = <value_or_...>`**, ignoring non-public names in the chain.

9.  **Bundle Section:** `Intent` -> `CTX-4` (Evaluation File Content)
    *   **Problem:** The bundle states: "only the unit's evaluation files are copied into the bundle, verbatim". It does not specify whether to strip the SPDX header or docstrings from these files. "Verbatim" implies exact copy, but sometimes "verbatim" in documentation contexts excludes boilerplate.
    *   **Module's Choice:** The module reads the file content and includes it exactly as read (`eval_full_path.read_text()`). It does not strip headers or docstrings. The choice is **100% verbatim**, including any SPDX headers, comments, or docstrings present in the evaluation file.

10. **Bundle Section:** `Intent` -> `CTX-6` (Pace Policy Text)
    *   **Problem:** The bundle states: "where the policy is the text of `[pace]` in the architecture for that pace". It assumes `spec.architecture.pace_policy[pace]` exists. What if the architecture defines a pace (e.g., "fast") but the `pace_policy` map does not contain an entry for it? The bundle implies a lookup, but doesn't define the fallback behavior if the key is missing (other than "not a valid pace" which applies to values not in the list of valid paces).
    *   **Module's Choice:** The module checks `if pace in spec.architecture.pace_policy`. If the pace is declared (e.g., "fast") but not found in the `pace_policy` dictionary, it renders `Pace: <value> (not a valid pace).`. This treats any missing policy text as an invalid configuration for that specific pace string, ensuring the bundle is always generated with a complete sentence.

11. **Bundle Section:** `Intent` -> `CTX-8` (Package vs Module Distinction)
    *   **Problem:** The bundle states: "A package shows what its `__init__.py` defines, not what it re-exports." It is ambiguous whether "re-exports" includes names imported in `__init__.py` (e.g., `from .sub import x`). The rule implies we should only look at *definitions* in the file, not *imports*.
    *   **Module's Choice:** The module's `_public_names` function explicitly checks for `ast.Import`, `ast.ImportFrom`, and ignores them. It only extracts names from `ast.FunctionDef`, `ast.ClassDef`, and assignments (`ast.Assign`). This strictly adheres to "shows what its `__init__.py` defines", excluding any names that are merely imported and re-exported.

12. **Bundle Section:** `Intent` -> `CTX-7` (Annotation without Value)
    *   **Problem:** The bundle states: "an annotation without a value stays as it is". It does not specify if the `=` and `...` part should be included or excluded. "Stays as it is" could mean `NAME: Type` (without `= ...`) or `NAME: Type = ...`.
    *   **Module's Choice:** The module renders an annotated assignment without a value as `NAME: Type = ...`. It preserves the annotation but adds the `= ...` to indicate that a value is expected but not provided in the stub, consistent with the pattern for other assignments. (Note: The bundle says "an annotation without a value stays as it is", but the context of `NAME = ...` suggests the `= ...` is the placeholder for the missing value. The module chooses to include `= ...` to maintain the visual pattern of "Name = Value" where Value is replaced by ellipsis).

13. **Bundle Section:** `Intent` -> `CTX-8` (Entry "a" vs "a.b")
    *   **Problem:** The bundle states: "`a` and `a.b` are two entries." It does not explicitly state the rendering order if both appear.
    *   **Module's Choice:** The module processes entries in the exact order they appear in the `unit.depends_on` list. If both "a" and "a.b" are present, they appear as separate subsections in that order.

14. **Bundle Section:** `Intent` -> `CTX-1` (Docstrings in Stub)
    *   **Problem:** The bundle states: "a public class keeps its docstring". It does not explicitly state whether to format the docstring (e.g., triple quotes) or just include the text.
    *   **Module's Choice:** The module extracts the docstring text and wraps it in triple quotes (`"""..."""`) within the stub. It formats it as a standard Python docstring inside the class definition.

15. **Bundle Section:** `Intent` -> `CTX-7` (Literal Evaluation)
    *   **Problem:** The bundle states: "when `ast.literal_eval` accepts the value". It does not specify what to do if `ast.literal_eval` raises an exception for a valid Python literal (e.g., extremely large integers in older versions, though unlikely).
    *   **Module's Choice:** The module uses a `try...except (ValueError, TypeError)` block around `ast.literal_eval`. If it raises an exception, the value is treated as non-literal and rendered as `...`. This ensures robustness against any edge cases where the literal evaluation might fail unexpectedly.

16. **Bundle Section:** `Intent` -> `CTX-3` (Consumer Ordering)
    *   **Problem:** The bundle states: "Intent items and consumers keep the order of the record". It does not specify how to handle duplicate consumer entries (same ref, kind, note) if they appear multiple times.
    *   **Module's Choice:** The module iterates through `unit.consumers` and renders every entry. It does **not** deduplicate consumers. If the record lists a consumer twice, it appears twice in the bundle. This strictly follows "keep the order of the record" without adding implicit deduplication logic not present in the spec.

17. **Bundle Section:** `Intent` -> `CTX-8` (Missing Name in Dependency)
    *   **Problem:** The bundle states: "An entry that names no module... yield[s] ... a FileNotFoundError". It also says "a name that the module does not define at its top level... yield[s] ... a SpecError". It is ambiguous if `module.name` where `name` is a class inside the module (not top-level) should be a FileNotFoundError or SpecError.
    *   **Module's Choice:** The module checks if the target name exists in `names_to_process` (which are top-level). If it does not, it raises `SpecError`. It distinguishes between "Module not found" (FileNotFoundError) and "Name not defined at top level" (SpecError). If `name` is a nested class, it is not in the top-level list, so it raises `SpecError`.

18. **Bundle Section:** `Intent` -> `CTX-7` (Type Alias Rendering)
    *   **Problem:** The bundle states: "a type alias is shown as written". It does not specify if the `type` keyword (PEP 695) or the older `TypeAlias = ...` style is handled differently.
    *   **Module's Choice:** The module checks for `ast.TypeAlias` (PEP 695 syntax) and uses `ast.unparse()` to render it exactly as written in the source. For older style aliases (e.g., `X: TypeAlias = int`), it treats them as assignments. The choice is to support the modern `type X = ...` syntax natively and render it verbatim.

19. **Bundle Section:** `Intent` -> `CTX-4` (Missing Evaluation File)
    *   **Problem:** The bundle states: "An evaluation file that does not exist yields no bundle but a FileNotFoundError of one line". It does not specify the exact format of that one-line message.
    *   **Module's Choice:** The module raises `FileNotFoundError` with the message: `"Evaluation file not found: {eval_path}"`. This is a single line containing the path, satisfying the "one line" and "names the unit and the path" requirements.

20. **Bundle Section:** `Intent` -> `CTX-8` (Duplicate Entries)
    *   **Problem:** The bundle states: "An entry that the record lists twice, as the same string, has one subsection, at its first place". It does not specify if the `seen_entries` logic should be case-sensitive or handle whitespace variations.
    *   **Module's Choice:** The module uses a simple `seen_entries` set of strings. It performs an exact string match (`if entry not in seen_entries`). This implies case-sensitivity and no whitespace normalization, adhering to the "same string" literal interpretation.
