1. **Bundle Section:** `Intent` -> `JSN-1` (Invariant regarding "order")
   **Problem:** The bundle states that the document must have keys `format`, `summary`, and `findings` "in this order" because the output is treated as printed text. However, standard Python `dict` objects (prior to 3.7) do not guarantee insertion order, and even in modern Python, the bundle does not explicitly specify whether to use `collections.OrderedDict` or rely on insertion order (which is a language feature, not an explicit data structure choice). Furthermore, the bundle mentions "order" as a fixed contract constraint, but does not explicitly forbid using standard dicts if the insertion order is preserved.
   **Module's Choice:** The module uses standard Python `dict` literals (`{ ... }`). It relies on the insertion order preservation guaranteed by Python 3.7+ (implied by the "Python >= 3.13" convention in the bundle) to satisfy the ordering requirement, rather than importing or using `collections.OrderedDict`.

2. **Bundle Section:** `Intent` -> `JSN-1` (Invariant regarding "message")
   **Problem:** The bundle states: "The message is the message of the finding without the suggestion." It does not explicitly define the algorithm for *how* to strip the suggestion if it exists in the `Finding.message` attribute. The `Finding` contract says the message "names the unit where path does not" and that a suggestion exists for specific IDs, but it doesn't explicitly state that the `Finding.message` string *contains* the suggestion text appended to it, nor does it specify the delimiter (e.g., "; a similar name exists: 'X'") to be used for stripping.
   **Module's Choice:** The module assumes the `Finding.message` attribute *already* contains only the core message and does not include the suggestion text. It simply maps `f.message` directly to the JSON output without any string manipulation or stripping logic, relying on the upstream `Finding` generation logic to have already separated them.

3. **Bundle Section:** `Intent` -> `JSN-2` (Invariant regarding "path")
   **Problem:** The bundle states the path should be "relative to the root when it lies below it, is given unchanged when it lies outside it." It does not explicitly handle the case where `path.relative_to(root)` raises an exception (e.g., if `root` is not a valid parent of `path`, or if types are mismatched) other than the implicit "given unchanged" rule. The bundle doesn't specify if `path` is always a `Path` object or could be a string, nor does it explicitly handle the `ValueError` that `Path.relative_to()` raises when paths are not relative.
   **Module's Choice:** The module explicitly implements a `try/except ValueError` block around the `relative_to()` call. If a `ValueError` occurs (meaning the path is not relative to root), it falls back to converting the `path` object to a string (`str(path)`), effectively "giving it unchanged" as a string representation.

4. **Bundle Section:** `Intent` -> `JSN-2` (Invariant regarding "message" for non-SpecError)
   **Problem:** The bundle states: "The message is the `detail` of a SpecError ... and the text of any other error." For non-SpecError exceptions, it says "the text," but does not specify which attribute of the exception to use (e.g., `str(exc)`, `exc.args[0]`).
   **Module's Choice:** The module uses `str(exc)` for any exception that is not an instance of `SpecError`.

5. **Bundle Section:** `Intent` -> `JSN-1` (Invariant regarding "summary" counts)
   **Problem:** The bundle states `errors` counts findings of level `error`, and `warnings` counts "the others". It does not explicitly define what happens if a finding has a level that is neither `"error"` nor `"warning"` (e.g., "info", "fatal"). The definition of "the others" is ambiguous if the set of possible levels is not strictly binary.
   **Module's Choice:** The module calculates `warnings` as `len(findings) - errors`. This choice implicitly treats any finding that is not an "error" as a warning, regardless of its actual level string.

6. **Bundle Section:** `Intent` -> `JSN-2` (Invariant regarding "suggestion" for non-SpecError)
   **Problem:** The bundle states that for a failed load, the `error` object has a `suggestion` field. It implies that for non-SpecError exceptions, this should be `None`. However, it doesn't explicitly state that the code must *check* if the exception has a suggestion attribute or just default to None.
   **Module's Choice:** The module explicitly sets `suggestion = None` in the `else` branch for non-SpecError exceptions.

7. **Bundle Section:** `Provenance` -> `jsonout-provenance` (Format number)
   **Problem:** The bundle states the format number is "1" and changes only with stability contracts. It does not explicitly state whether this integer should be a Python `int` or a string in the JSON output (though JSON numbers are standard, some APIs prefer strings for versioning).
   **Module's Choice:** The module defines `FORMAT = 1` (an integer) and includes it directly in the dict. When serialized to JSON, this becomes a number (e.g., `"format": 1`), satisfying the requirement for an integer.

8. **Bundle Section:** `Public contract` (Docstring Example)
   **Problem:** The bundle's public contract includes a `Examples` block in the docstring for `check_document` that imports `babregen`, `load_spec`, etc. The bundle does not explicitly state whether these imports are valid in the context of the `jsonout` module (i.e., does `babregen` expose these directly?). The bundle says "standard library only" for dependencies, but the example implies a dependency on `babregen` itself.
   **Module's Choice:** The module includes the exact example code from the bundle in its docstring, assuming that `babregen` (the package itself) exposes `load_spec`, `make_sample_repo`, and `run_checks` at the top level, which is consistent with the "package" nature of the tool.

9. **Bundle Section:** `Contracts of dependencies` -> `Finding`
   **Problem:** The bundle defines `Finding` with `suggestion: str | None = ...`. It does not explicitly state the type of `path` in the JSON output. The `Finding` contract says "Repository-relative POSIX path". If the `path` attribute in `Finding` is a string, it's fine. But if it were a `Path` object, the JSON serializer would need to handle it.
   **Module's Choice:** The module accesses `f.path` directly. Since the `Finding` contract implies it holds a string (POSIX path), the module assumes `f.path` is already serializable to JSON as a string.

10. **Bundle Section:** `Intent` -> `JSN-2` (Invariant regarding "line" for non-SpecError)
    **Problem:** The bundle states the `error` object has a `line` field. For non-SpecError exceptions, it says "the line and the suggestion are None where there are none". It does not explicitly state that `line` must be an integer or `None`.
    **Module's Choice:** The module sets `line = None` for non-SpecError exceptions, consistent with the "None where there are none" rule.
