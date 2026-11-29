1. **Bundle Section:** `Intent` -> `JSN-1` (Invariant)
   **Problem:** The bundle states that findings should be listed "in the order of the text output," but does not explicitly define how to sort or handle the `findings` list if it is passed in an arbitrary order. The text output implies a specific ordering (likely by path, then line), but the function signature only accepts `list[Finding]`. It is ambiguous whether the module should sort the list or trust the caller to provide it in the correct order.
   **Module's Choice:** The module trusts the input order. It iterates directly over `findings` (`for f in findings`) without sorting, assuming the caller (`run_checks`) has already provided them in the required text-output order.

2. **Bundle Section:** `Intent` -> `JSN-1` (Invariant)
   **Problem:** The bundle specifies that the message "does not hold the suggestion," but does not explicitly state what to do if a `Finding` object has a non-None `suggestion`. Does the module need to strip the suggestion text from the message string (if it was concatenated there), or does it simply assume the `Finding.message` field is already clean? The bundle's `SpecError` description mentions the message *is* the detail without suggestion, but for `Finding`, it only says "The message is the message of the finding without the suggestion," which could imply a transformation or a constraint on the input.
   **Module's Choice:** The module assumes the `Finding.message` attribute is already clean (does not contain the suggestion text). It maps `f.message` directly to the output without any string manipulation or stripping logic.

3. **Bundle Section:** `Intent` -> `JSN-2` (Invariant)
   **Problem:** The bundle states for the error path: "is given unchanged when it lies outside [the root]." It does not define how to handle a path that is *not* relative to the root but also not an absolute path (e.g., a path on a different drive in Windows, or a relative path that points outside the root but isn't an absolute string). The `Path.relative_to` method raises a `ValueError` in these cases. The bundle does not specify the exact string format for "unchanged" (e.g., should it be converted to absolute first?).
   **Module's Choice:** The module catches the `ValueError` from `relative_to`. If the exception occurs, it converts the path to a string using `str(path)` (which preserves the original relative or absolute representation) and uses that as `path_str`.

4. **Bundle Section:** `Intent` -> `JSN-2` (Invariant)
   **Problem:** The bundle states: "The path is ... None for an error that has no file." However, the `SpecError` class allows `path` to be `None`. The bundle does not explicitly state how to handle a non-`SpecError` exception that *might* have path-like attributes but isn't a `SpecError`. Should the module attempt to extract path information from generic exceptions?
   **Module's Choice:** The module strictly follows the type check. If `exc` is not an instance of `SpecError`, it sets `path = None`, `line = None`, and `suggestion = None` immediately, using only `str(exc)` for the message.

5. **Bundle Section:** `Intent` -> `JSN-2` (Invariant)
   **Problem:** The bundle specifies the order of keys in the error document: `format`, then `error`. Inside `error`, the order is `path`, `line`, `message`, `suggestion`. While Python 3.7+ guarantees dictionary insertion order, the bundle's emphasis on "order" as a stability contract implies that the *construction* of the dictionary must follow this sequence. The bundle does not explicitly state whether to use `collections.OrderedDict` or rely on standard dict insertion order.
   **Module's Choice:** The module relies on standard Python `dict` literal construction, which preserves insertion order (Python 3.7+). It constructs the `error_dict` and the top-level return dict with keys in the exact order specified.

6. **Bundle Section:** `Provenance` -> `jsonout-provenance`
   **Problem:** The bundle mentions "The module builds plain dicts and prints nothing." It also states in the `regen-tool-babregen` section that "the command prints them with an indent of 2 and a trailing newline." The bundle is silent on whether the `jsonout` module itself should handle the serialization (e.g., `json.dumps`) or if it strictly returns a dict. The phrase "prints nothing" suggests the module should not import `json` or call serialization functions, but the examples in the public contract show `print(json.dumps(...))`.
   **Module's Choice:** The module strictly adheres to "builds plain dicts." It imports `json` only for the *example* block in the docstring (which is not executed as part of the module logic) and does *not* call `json.dumps` or any serialization function within `check_document` or `error_document`. It returns raw Python dictionaries.

7. **Bundle Section:** `Contracts of dependencies` -> `Finding`
   **Problem:** The `Finding` dataclass definition in the bundle shows `suggestion: str | None = ...`. The public contract for `check_document` states `line` and `suggestion` are "None where there is none." However, the bundle does not explicitly state whether the `Finding` object's `line` attribute is typed as `int | None` or just `int`. If it were just `int`, the module would have to handle a potential type error or assume `None` is never passed.
   **Module's Choice:** The module assumes the `Finding` object conforms to the type hints implied by the usage in examples (where `line` can be `None`). It directly accesses `f.line` and `f.suggestion`, trusting the type system to allow these values to be assigned to the output dictionary where they may be `None`.

8. **Bundle Section:** `Intent` -> `JSN-1` (Invariant)
   **Problem:** The bundle states: "The message is the message of the finding without the suggestion." It does not explicitly define what to do if `Finding.suggestion` is present but `Finding.message` *already* contains the suggestion text (i.e., if the upstream code failed to separate them). The invariant implies a separation of concerns, but doesn't specify if the module must enforce it.
   **Module's Choice:** The module does not perform any validation or correction. It blindly assigns `f.message` to the output. If the upstream `Finding` incorrectly includes the suggestion in the message, the module outputs it as-is.

9. **Bundle Section:** `Intent` -> `JSN-2` (Invariant)
   **Problem:** The bundle states for the error message: "The message is the `detail` of a SpecError (the text without path, line and suggestion...)" but for non-SpecErrors it says "the text of any other error." It does not specify how to handle a non-SpecError that *does* have path/line information (e.g., an `OSError` with a filename). Should the module attempt to extract that?
   **Module's Choice:** The module does not attempt to parse non-SpecError exceptions. It simply uses `str(exc)` as the message and sets path, line, and suggestion to `None`.

10. **Bundle Section:** `Public contract` -> `Examples`
    **Problem:** The public contract includes a live `python` example block for `check_document` that calls `json.dumps`. The bundle states "the module builds plain dicts and prints nothing." This creates a contradiction between the example code (which serializes) and the implementation constraint.
    **Module's Choice:** The module implements only the "builds plain dicts" part. It does not include the `json.dumps` call in the function body. The example in the docstring is treated as documentation of *how a consumer might use* the function, not as part of the function's implementation logic.
