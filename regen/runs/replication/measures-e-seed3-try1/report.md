Based on the specification bundle and the generated `measures.py` module, here are the places where the bundle was ambiguous, silent, or contradictory, along with the specific choices made by the module:

1.  **Bundle Section:** `bundle.md` -> `Public contract` (Docstring of `UnitMeasures`)
    **Problem:** The docstring states that the `pace` attribute is "empty if it declares none, **the value as written if that is no pace**." However, the `measure_units` function (and its sort key) implies a strict ordering of "slow", "medium", "fast", then "units without a valid pace". The bundle does not explicitly define how to handle or sort a `pace` value that is "written" but invalid (e.g., "super-fast" or "unknown").
    **Module Choice:** The module treats any `pace` string not in `{"slow", "medium", "fast"}` as a non-valid pace. In `_sort_key`, it assigns these invalid values an order value of `3` (after fast/medium/slow), effectively grouping them with "empty" or invalid paces at the end of the list.

2.  **Bundle Section:** `bundle.md` -> `MSR-4` (Table Formatting)
    **Problem:** The bundle specifies the table columns and alignment ("right-aligned except unit and pace") but does not explicitly state whether Markdown tables require a trailing newline at the very end of the string or if they should be returned as a raw block without it. The phrase "The text has no trailing newline" appears in the *reason* section of MSR-4, but it is ambiguous whether this applies to the final output string or just the description of the table content.
    **Module Choice:** The module explicitly returns a string joined by `\n` without appending an extra newline at the end (`return "\n".join(lines)`), adhering to the strict "no trailing newline" interpretation.

3.  **Bundle Section:** `bundle.md` -> `MSR-2` (Line Counting)
    **Problem:** The bundle states "A file that does not exist counts zero lines". It is silent on how to handle files that exist but are empty, or files that contain only whitespace/newlines. Does an empty file count as 0 lines? Does a file with one newline count as 1 line or 0?
    **Module Choice:** The module uses `len(text.splitlines())`. In Python, `"text".splitlines()` returns a list of lines. An empty string `""` results in `[]` (length 0). A string with just a newline `"\n"` results in `[""]` (length 1). This aligns with the standard interpretation that an empty file has 0 lines.

4.  **Bundle Section:** `bundle.md` -> `Public contract` (Docstring of `UnitMeasures.decisions`)
    **Problem:** The docstring says "Number of distinct decision records the intent items cite." It does not explicitly state what happens if an item cites a decision ID that exists in the `spec.decisions` dictionary but whose corresponding file (path) cannot be read or does not exist. Should it count as a "cited decision" for the *count* of decisions, even if its lines are 0?
    **Module Choice:** The module counts a decision ID as "cited" (incrementing the `decisions` count) if it appears in `item.decisions`, regardless of whether the file exists. The *lines* contributed are only added if the file is successfully resolved and read (`if dec_id in spec.decisions` check ensures the ID exists, but `_count_lines` handles missing files by returning 0). Thus, a cited decision with a missing file contributes to the `decisions` count but adds 0 to `decision_lines`.

5.  **Bundle Section:** `bundle.md` -> `MSR-4` (Total Row Calculation)
    **Problem:** The bundle states the total row holds "the sums of the counts" and that coverage/ratio are "shares of the sums". It does not explicitly define how to handle a `total_code` (implementation lines) of 0 in the total row calculation for the ratio. While `MSR-2` says "0.0 for an implementation of no lines" for a single unit, it is not explicitly restated for the aggregate total row.
    **Module Choice:** The module implements a specific check in `measures_table`: if `total_code == 0`, it sets `total_ratio = 0.0`. This mirrors the single-unit logic and prevents a division-by-zero error or an undefined state for the aggregate ratio.

6.  **Bundle Section:** `bundle.md` -> `Public contract` (Docstring of `UnitMeasures.pace`)
    **Problem:** The docstring says "empty if it declares none, the value as written if that is no pace". The `Unit` class in the bundle says "The loader does not check it: it is empty when the record declares none and holds the value as written when that is not a pace". The bundle does not clarify if "empty" means an empty string `""` or `None`.
    **Module Choice:** The module treats the `pace` attribute as a string. If the record declares none, it is an empty string `""`. The sort key logic converts this to a lowercase string (which remains `""`) and maps it to the default order of 3 (treated as invalid/unknown).

7.  **Bundle Section:** `bundle.md` -> `MSR-2` (Decision Record Counting)
    **Problem:** The bundle states "each counted once". It is silent on the case where an intent item cites a decision ID that appears in `spec.decisions` but the `Decision` object does not have a `source` attribute (or it is None).
    **Module Choice:** The module checks `if hasattr(decision, 'source') and decision.source:`. If the source is missing or None, it adds 0 lines but still counts the ID in `cited_decision_ids` (because the count happens during the iteration of intent items, not during the line counting loop). *Correction*: The module counts decisions in the first loop (`cited_decision_ids.update(item.decisions)`), so it counts the ID regardless of whether a source exists. The line counting loop only adds lines if the source is valid. This ensures the count of "cited" decisions remains accurate even if the record is malformed (missing source).

8.  **Bundle Section:** `bundle.md` -> `Public contract` (Example in `UnitMeasures`)
    **Problem:** The example code in the docstring shows `print(m.pace, m.covered_items, m.intent_items, m.specification_lines, m.ratio)`. The bundle does not specify the order of attributes in the `UnitMeasures` dataclass initialization or the exact string representation.
    **Module Choice:** The module defines the `UnitMeasures` dataclass with fields in a specific order (`unit`, `pace`, `intent_items`, etc.) and relies on the default dataclass `__repr__` (or implicit behavior) which matches the order of definition. The example in the docstring is consistent with this structure.

9.  **Bundle Section:** `bundle.md` -> `Intent-follows-fowler` (Schema)
    **Problem:** The bundle mentions "An intent item has Fowler's three parts: scope, invariant, reason; the field kind is removed". It does not explicitly state how to handle an intent item that *does* have a `kind` field in the raw data (despite it being rejected by schema validation).
    **Module Choice:** The module assumes the input `unit.intent` (from `spec`) is already validated and cleaned by the loader (`babregen.spec`). It does not attempt to filter or handle `kind` fields, assuming they are absent in the `IntentItem` objects it receives.

10. **Bundle Section:** `bundle.md` -> `Public contract` (Error Handling)
    **Problem:** The bundle states "an unknown or ambiguous name raises `SpecError`". It does not specify the exact error message format or whether it should include the name that failed.
    **Module Choice:** The module relies on `resolve_unit(spec, name)` to raise the `SpecError`. It does not catch and re-raise with a custom message; it propagates the exception from `resolve_unit`, assuming that function handles the messaging.

11. **Bundle Section:** `bundle.md` -> `MSR-4` (Table Alignment)
    **Problem:** The bundle says "right-aligned except unit and pace". Markdown tables require specific alignment syntax in the header row (e.g., `|---:|`). The bundle lists the columns but does not explicitly write out the alignment syntax for every column.
    **Module Choice:** The module hardcodes the rule line: `|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|`. This corresponds to: `unit` (left), `pace` (left), and all numeric columns (right).

12. **Bundle Section:** `bundle.md` -> `Public contract` (Docstring of `UnitMeasures.ratio`)
    **Problem:** The docstring says "0.0 without code". It does not explicitly define the rounding behavior (e.g., round half up, round half to even) for the ratio.
    **Module Choice:** The module uses Python's built-in `round(value, 1)`. This uses "round half to even" (banker's rounding). The bundle tests expect specific values (e.g., 6.8333 -> 6.8), which `round` handles correctly for these cases, but the specific rounding strategy (half-to-even vs half-up) is a choice made by using the standard `round` function.

13. **Bundle Section:** `bundle.md` -> `Public contract` (Example in `unit_measures`)
    **Problem:** The example shows `print(unit_measures(spec, "core.calc"))`. It does not specify what happens if the unit name is a `Unit` object but the `spec` passed does not contain that unit (though `resolve_unit` handles this).
    **Module Choice:** The module checks `if isinstance(name, Unit): unit = name`. It does not verify if the passed `Unit` object is actually in the provided `spec`. If a user passes a stale `Unit` object not in the current spec, the module proceeds with that object. This is a choice to trust the caller's `Unit` object rather than re-validating it against the spec.

14. **Bundle Section:** `bundle.md` -> `MSR-2` (Evaluation Files)
    **Problem:** The bundle says "Lines of the evaluation files". It does not explicitly state if it counts lines in *all* files listed in `unit.evaluations` or only those that exist.
    **Module Choice:** The module iterates over `unit.evaluations`, resolves the path, and calls `_count_lines`. The helper function returns 0 if the file is missing. Thus, it sums the lines of existing files and adds 0 for missing ones, effectively counting "lines in evaluation files" where non-existent files contribute 0.

15. **Bundle Section:** `bundle.md` -> `Public contract` (Docstring of `UnitMeasures.consumers`)
    **Problem:** The docstring says "Number of declared consumers". It does not specify if this counts duplicate consumer entries or only unique ones.
    **Module Choice:** The module uses `len(unit.consumers)`. Assuming `unit.consumers` is a tuple/list of declared consumers from the record, it counts every entry. If the record lists the same consumer twice, it is counted twice (unless the loader deduplicates, which is outside this module's scope). The choice here is to trust the `unit.consumers` list as provided by the spec loader.
