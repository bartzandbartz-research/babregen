1. **Bundle Section:** `PACES` definition and `measure_units` sorting logic
   **Problem:** The bundle defines `PACES = ('fast', 'medium', 'slow')`. The docstring for `measure_units` states the order should be "slow, medium, fast, then units without a valid pace". The bundle does not explicitly define the sort key logic or how to handle case sensitivity (e.g., "Slow" vs "slow") or whether the `pace` attribute is guaranteed to be lowercase.
   **Module's Choice:** The module assumes the `pace` string from the unit record is case-sensitive and compares it directly against lowercase strings ("slow", "medium", "fast"). It implements a custom sort key that maps "slow"→0, "medium"→1, "fast"→2, and any other value (including empty or mixed case) to 3. This strictly enforces the "slow first" order but fails if a unit record declares "Slow" (capitalized) instead of "slow", treating it as invalid.

2. **Bundle Section:** `measures_table` total row coverage calculation
   **Problem:** The bundle states the total row's coverage is "the shares of the sums, not the mean of the shares" and specifies `coverage` is `covered/items`. However, it does not explicitly define what the denominator should be if the total number of intent items is zero (i.e., all units have no intent items). The example in the docstring shows a non-zero case.
   **Module's Choice:** The module explicitly checks if `total_intent_items == 0`. If so, it sets the total coverage string to `"1/1"`. This mirrors the logic for a single unit without items (where coverage is 1.0), effectively treating an empty set of items as fully covered by convention, rather than raising a division-by-zero or outputting "0/0".

3. **Bundle Section:** `measures_table` formatting of the total row pace
   **Problem:** The bundle specifies the table columns and that the last row is `total`. It does not explicitly state what string value should appear in the `pace` column for the total row.
   **Module's Choice:** The module hardcodes the pace value in the total row as `"-"`. This is a reasonable inference from the "sum of counts" requirement, but it is an arbitrary choice not explicitly mandated by the text.

4. **Bundle Section:** `UnitMeasures` attributes and `decisions` count
   **Problem:** The bundle defines `decisions` as "Number of distinct decision records the intent items cite". It does not specify whether this count should include decisions that are cited but whose records do not exist in the `spec.decisions` dictionary (i.e., missing decision files).
   **Module's Choice:** The module counts *every* distinct decision ID cited by intent items in the `decisions` attribute, regardless of whether the corresponding file exists. It only uses the existence check when calculating `decision_lines` (where missing files count as zero lines). Thus, a unit citing a non-existent decision record will have `decisions > 0` but potentially low or zero `decision_lines`.

5. **Bundle Section:** `unit_measures` handling of missing decision records in line counting
   **Problem:** The bundle states "A file that does not exist counts zero lines". It is slightly ambiguous whether this applies to decision records cited by intent items if the `spec.decisions` dictionary is populated but the underlying file is missing, or if it only applies when the record isn't in the dictionary at all.
   **Module's Choice:** The module iterates over `all_decisions_cited` (the set of IDs from intent items). For each ID, it checks `if dec_id in spec.decisions`. If present, it attempts to read the file; if `FileNotFoundError` occurs (file missing despite being in the dict), it catches and adds 0. If the ID is not in `spec.decisions`, it simply skips (effectively adding 0). This ensures robustness: missing files always result in zero lines, and the `decisions` count remains accurate based on intent citations.

6. **Bundle Section:** `measures_table` rounding of the ratio
   **Problem:** The bundle states "the ratio has one decimal". It does not explicitly specify the rounding method (e.g., standard round-half-up, round-half-to-even) or how to handle negative numbers (though lines are non-negative).
   **Module's Choice:** The module uses Python's built-in `round(value, 1)`. This relies on Python's default rounding behavior (rounding to the nearest even number for .5 cases), which is a specific implementation choice not detailed in the bundle.

7. **Bundle Section:** `measures_table` column alignment and header
   **Problem:** The bundle lists the columns: "unit, pace, coverage, decisions, consumers, code, record, decision lines, evaluation lines, spec and ratio". It specifies "right-aligned except unit and pace". It does not explicitly define the header string or the separator string format (e.g., number of dashes).
   **Module's Choice:** The module hardcodes the header and separator strings exactly as: `| unit | pace | ... |` and `|---|---|---:|...`. It assumes the separator uses three dashes (`---`) for the left-aligned columns and `---:` (with a colon) for right-aligned ones, which is standard Markdown but not explicitly detailed in the bundle's text.

8. **Bundle Section:** `UnitMeasures` frozen state
   **Problem:** The bundle states "`UnitMeasures` is a frozen dataclass: setting one of its fields raises `dataclasses.FrozenInstanceError`." It does not explicitly state whether the properties (`intent_coverage`, `specification_lines`, `ratio`) should be included in this frozen behavior or if they are read-only by nature.
   **Module's Choice:** The module defines the class with `@dataclasses.dataclass(frozen=True)`. This automatically makes all fields and properties read-only (since properties are just methods, they can't be "set" as attributes anyway). The choice is implicit in the decorator usage.

9. **Bundle Section:** `resolve_unit` error handling
   **Problem:** The bundle states `unit_measures` raises `SpecError` if the name matches no unit or more than one. It does not specify what happens if `resolve_unit` raises an exception other than `SpecError`.
   **Module's Choice:** The module does not catch exceptions from `resolve_unit` other than letting them propagate. If `resolve_unit` raises something unexpected, it bubbles up to the caller. This assumes `resolve_unit` only raises `SpecError`.

10. **Bundle Section:** `measures_table` total row calculation for `spec` and `ratio`
    **Problem:** The bundle states the total row holds "the sums of the counts". It implies `spec` is the sum of the last three columns (`record`, `decision lines`, `evaluation lines`). However, it does not explicitly state that the total `spec` is calculated by summing these totals, rather than summing individual unit specs (which would be the same mathematically).
    **Module's Choice:** The module calculates `total_spec` by summing the accumulated totals: `total_unit_record_lines + total_decision_lines + total_evaluation_lines`. This is consistent with the "sum of counts" requirement and avoids floating-point drift that might occur if summing rounded ratios, though the impact is negligible for integers.

11. **Bundle Section:** `measures_table` trailing newline
    **Problem:** The bundle states "The text has no trailing newline." It does not specify whether the function should return a string with or without a final `\n` after the last row.
    **Module's Choice:** The module joins the lines with `\n` and returns the result directly. Since `lines.append(total_row)` adds the last row without a trailing newline, and `"\n".join(lines)` does not add one at the end, the output correctly has no trailing newline.

12. **Bundle Section:** `defined_evaluations` behavior with duplicate names
    **Problem:** The bundle states for `defined_evaluations`: "a name that two files defines belongs to the first of them in the order of `unit.evaluations`." It does not explicitly state how this affects coverage: if an item names an evaluation that is defined in a *later* file but also in an *earlier* one, does it count as defined?
    **Module's Choice:** The module uses the dictionary returned by `defined_evaluations`. Since this function returns a dict where duplicate names are resolved to the first occurrence, checking `e in defined_evals` will return `True` if the name exists anywhere (resolved to the first). This aligns with the bundle's intent that "defined" means "exists in at least one file".

13. **Bundle Section:** `UnitMeasures` attribute types
    **Problem:** The bundle lists attributes like `intent_items: int`. It does not explicitly state whether these should be non-negative integers or if negative values are possible (though logically impossible).
    **Module's Choice:** The module uses standard Python `int` types. No validation is performed to ensure non-negativity, relying on the logic that counts (len, sum) will naturally produce non-negative results.

14. **Bundle Section:** `measure_units` ordering of units without a valid pace
    **Problem:** The bundle states "ordered by pace from slow to fast, then units without a valid pace". It does not specify the ordering *within* the "units without a valid pace" group (e.g., alphabetical by name?).
    **Module's Choice:** The module uses a sort key `(idx, m.unit)` where `idx=3` for invalid paces. This means units without a valid pace are sorted alphabetically by their unit name (`m.unit`) within that group.

15. **Bundle Section:** `measures_table` header alignment
    **Problem:** The bundle specifies "right-aligned except unit and pace". It does not explicitly define the header string format (e.g., whether "decision lines" should be centered or right-aligned in the header).
    **Module's Choice:** The module hardcodes the header as `| unit | pace | coverage | ...`. In Markdown, alignment is determined by the separator row (`---`, `---:`, etc.). The module sets all columns except `unit` and `pace` to right-aligned (`---:`), which applies to the header text as well (visually, headers are usually left-aligned in Markdown renderers regardless of separator, but the data rows follow the separator).

16. **Bundle Section:** `unit_measures` handling of `Unit` object input
    **Problem:** The bundle states `name` can be a "dotted module name, its unique suffix ... or a `babregen.Unit`". It does not specify if passing a `Unit` object requires any specific validation (e.g., checking if it belongs to the provided `spec`).
    **Module's Choice:** The module checks `isinstance(name, Unit)` and uses it directly without verifying if the unit belongs to the provided `spec`. This assumes the caller passes a valid unit from that spec.

17. **Bundle Section:** `measures_table` total row for `decisions` and `consumers`
    **Problem:** The bundle states the total row holds "the sums of the counts". It does not explicitly state whether `decisions` and `consumers` are summed across units (which could double-count shared decisions/consumers) or deduplicated.
    **Module's Choice:** The module sums the `decisions` and `consumers` counts from each unit's measure. This means if two units cite the same decision, it is counted twice in the total. Similarly for consumers. This follows the "sum of counts" instruction literally, rather than attempting a global deduplication which would require re-scanning the spec.

18. **Bundle Section:** `UnitMeasures` `ratio` property for zero implementation lines
    **Problem:** The bundle states the ratio is "0.0 without code". It does not explicitly state whether this applies when `implementation_lines` is 0 and `specification_lines` is also 0 (i.e., total 0/0).
    **Module's Choice:** The module explicitly checks `if self.implementation_lines == 0: return 0.0`. This handles the 0/0 case by returning 0.0, consistent with the "without code" rule.

19. **Bundle Section:** `measures_table` formatting of coverage for total row
    **Problem:** The bundle states the total row's coverage is "covered/items". It does not explicitly state the format string (e.g., `f"{total_covered}/{total_intent}"`).
    **Module's Choice:** The module uses `f"{total_covered_items}/{total_intent_items}"`. This matches the format of individual rows.

20. **Bundle Section:** `measures_table` handling of missing files in total calculation
    **Problem:** The bundle states "Files that do not exist count zero lines". It does not explicitly state whether the total calculation should account for missing files in a way that affects the ratio (e.g., if all implementation files are missing).
    **Module's Choice:** The module sums the lines from each unit. If a file is missing, its contribution to the sum is 0. The total ratio is then calculated based on these sums. If all implementation files are missing, `total_impl_lines` is 0, and the ratio is 0.0.
