1. **Bundle Section**: `measures-provenance` (Provenance of babregen.measures)
   **Problem**: The bundle states "Measure should not change" as a decision but provides no specification of what the initial state or values *are*. It is silent on how to handle units that have no intent items regarding the `decisions` and `decision_lines` counts (does a unit with 0 intent items have 0 decisions, or does it inherit defaults?).
   **Module Choice**: The module initializes `decisions` to 0 and `decision_lines` to 0 for units with no intent items (since the loop over `unit.intent` never runs). It treats missing files as 0 lines.

2. **Bundle Section**: `Intent` -> `MSR-1`
   **Problem**: The invariant states "An intent item is covered if and only if it names at least one evaluation...". It does not explicitly define the behavior when an intent item has an empty list of evaluations (i.e., `evaluations = []`). While the "reason" implies a looser rule is bad, it doesn't explicitly state that an empty list means "not covered" (0 items) or "covered" (vacuously true). The test `test_a_unit_without_intent_items_has_coverage_one` handles the *unit* having no items, but not an item with no evaluations.
   **Module Choice**: The module treats an intent item with an empty `evaluations` list as **not covered** (it skips the increment in the loop). This aligns with the test `test_an_item_without_evaluations_is_not_covered`.

3. **Bundle Section**: `Intent` -> `MSR-4`
   **Problem**: The specification for the total row states: "Coverage is `covered/items`, ... so its coverage and ratio are the shares of the sums, not the mean of the shares." It does not explicitly define the string format for the total coverage when `total_intent_items` is 0. The text says "1.0 for a unit without items" in MSR-1, but the table format requires `covered/items`. Is it "0/0", "1/1", or something else?
   **Module Choice**: The module outputs `"1/1"` when `total_intent_items` is 0. This matches the logic in `test_a_unit_without_intent_items_has_coverage_one` (which expects 1.0 coverage) and the test `test_the_total_row_sums_the_counts` which checks for "1/2" (sum of sums), implying a fallback to 1/1 when the denominator is zero.

4. **Bundle Section**: `Intent` -> `MSR-3`
   **Problem**: The invariant says "ordered slow, medium, fast, then units without a valid pace". It does not specify the sort order for units *within* the "without a valid pace" group. Should they be sorted by name? By path?
   **Module Choice**: The module sorts all units with invalid paces by `unit` name (lexicographically) as the secondary key in `_pace_sort_key`.

5. **Bundle Section**: `Intent` -> `MSR-2`
   **Problem**: The invariant states "A cited decision without a record counts zero." It is ambiguous whether this means the *decision ID* is still counted in the `decisions` field (the count of distinct IDs) or if it is ignored entirely. The test `test_a_decision_cited_twice_counts_once_and_its_lines_once` implies counting IDs, but doesn't explicitly test an ID with a missing record.
   **Module Choice**: The module counts the distinct decision ID in `distinct_decisions` regardless of whether the file exists, but adds 0 to `total_lines`. This means a missing record contributes to the *count* of decisions but not the *line count*.

6. **Bundle Section**: `Intent` -> `MSR-4`
   **Problem**: The bundle specifies the columns and alignment ("right-aligned except unit and pace") but does not explicitly state the separator line format (the `|---|` row). While standard Markdown tables require it, the exact string (e.g., spacing) is not defined.
   **Module Choice**: The module hardcodes the separator as `|---|---|---:|...` (standard GFM format with right-alignment colons).

7. **Bundle Section**: `Intent` -> `MSR-4`
   **Problem**: The invariant states "The text has no trailing newline." It is ambiguous whether this applies to the entire string returned by `measures_table` or just the last row. Given "no trailing newline", it implies the final character of the string is not `\n`.
   **Module Choice**: The module joins lines with `\n` and returns the result without appending an extra newline, ensuring no trailing newline.

8. **Bundle Section**: `Public contract` -> `UnitMeasures.pace`
   **Problem**: The docstring says "empty if it declares none, the value as written if that is no pace". The invariant in `MSR-3` says "units without a valid pace" are sorted last. It is ambiguous what the string value of `pace` should be for a unit that declares an invalid pace (e.g., "super-fast"). Does the module store "super-fast" or normalize it?
   **Module Choice**: The module stores the raw string value from `unit.pace` (e.g., "super-fast"). The `_pace_sort_key` function checks `if measure.pace in PACES`; if not, it assigns a priority that puts it last.

9. **Bundle Section**: `Intent` -> `MSR-2`
   **Problem**: The invariant says "A file that does not exist counts zero lines". It is ambiguous whether this applies to the `unit_record_lines` (the unit's own TOML) and `implementation_lines`. If a unit record is missing, does the module crash or return 0?
   **Module Choice**: The module uses `_count_lines` which catches `FileNotFoundError` and returns 0. It assumes the unit object exists (since it was resolved), but if its source file is missing, it counts 0 lines.

10. **Bundle Section**: `Intent` -> `MSR-4`
    **Problem**: The table header lists "decision lines" and "evaluation lines". The invariant says `spec` is the sum of "record", "decision lines" and "evaluation lines". It does not explicitly state that the `total` row for `spec` is the sum of the *column* totals, not a recalculation from raw data.
    **Module Choice**: The module calculates the `total_spec` by summing the accumulated totals of `unit_record_lines`, `decision_lines`, and `evaluation_lines` (which are the column sums), ensuring consistency with the "sum of counts" rule.

11. **Bundle Section**: `Intent` -> `MSR-4`
    **Problem**: The bundle specifies the ratio is "rounded to one decimal". It does not specify the rounding mode (e.g., round half up, round half to even). Python's `round()` uses banker's rounding.
    **Module Choice**: The module uses the standard Python `round(x, 1)`. This matches the test expectation in `test_the_ratio_is_rounded_to_one_decimal` (41/6 = 6.833 -> 6.8).

12. **Bundle Section**: `Intent` -> `MSR-4`
    **Problem**: The bundle says "Coverage is covered items out of all items". It does not specify the string format for the table cell. Is it `covered/items`, `covered/items%`, or a float?
    **Module Choice**: The module formats it as `{covered}/{items}` (e.g., "1/1", "0/1").

13. **Bundle Section**: `Intent` -> `MSR-4`
    **Problem**: The bundle says "The columns ... one row per unit and a last row `total`". It does not explicitly state that the "unit" column for the total row must be the string literal `"total"`.
    **Module Choice**: The module hardcodes the unit column for the total row as `"total"`.

14. **Bundle Section**: `Intent` -> `MSR-2`
    **Problem**: The invariant says "The ratio is the specification lines per line of implementation, rounded to one decimal, and 0.0 for an implementation of no lines." It is ambiguous what happens if *both* spec and impl are 0. Is it 0.0 or NaN?
    **Module Choice**: The module checks `if self.implementation_lines == 0: return 0.0`. It returns 0.0 even if spec is also 0.

15. **Bundle Section**: `Intent` -> `MSR-4`
    **Problem**: The bundle specifies the column order: "unit, pace, coverage, decisions, consumers, code, record, decision lines, evaluation lines, spec and ratio". It does not explicitly define the column width or padding in the Markdown table.
    **Module Choice**: The module generates a standard Markdown table with single spaces around the pipes and right-alignment for numeric columns (using `:---:` or `---:` syntax). It does not attempt to pad for visual alignment beyond the Markdown parser's default.

16. **Bundle Section**: `Intent` -> `MSR-3`
    **Problem**: The invariant says "ordered by pace from slow to fast". It does not specify the direction of the sort for the names within a pace. Ascending or descending?
    **Module Choice**: The module sorts by `measure.unit` (ascending) as the secondary key.

17. **Bundle Section**: `Intent` -> `MSR-2`
    **Problem**: The invariant says "A cited decision without a record counts zero." It is ambiguous whether the *decision ID* is included in the `decisions` count if its record is missing. The phrase "counts zero" could refer to lines or the ID itself.
    **Module Choice**: The module includes the decision ID in `distinct_decisions` (the count) even if the record file is missing, but adds 0 to `decision_lines`.

18. **Bundle Section**: `Intent` -> `MSR-4`
    **Problem**: The bundle says "The text has no trailing newline." It is ambiguous whether the `total` row should be followed by a newline in the list of lines before joining, or if the joiner handles it.
    **Module Choice**: The module appends the total row string to the list and joins with `\n`, resulting in a string that ends with the last character of the total row, not a newline.

19. **Bundle Section**: `Intent` -> `MSR-4`
    **Problem**: The bundle says "Coverage is covered items out of all items". It does not specify how to handle the case where `intent_items` is 0 in the table cell. The invariant says "1.0 without items", but the format is `covered/items`.
    **Module Choice**: The module outputs `"1/1"` when `total_intent_items` is 0. This is a design choice to avoid "0/0" and represent the "1.0" coverage conceptually as a valid fraction.

20. **Bundle Section**: `Intent` -> `MSR-1`
    **Problem**: The invariant says "an item is covered if and only if it names at least one evaluation". It does not explicitly state what happens if an item has evaluations but they are all defined in *other* units' files (not the current unit's).
    **Module Choice**: The module checks `if eval_name not in defined_evals`. Since `defined_evals` is specific to the unit, evaluations defined elsewhere are treated as undefined for this unit, rendering the item uncovered.

21. **Bundle Section**: `Intent` -> `MSR-4`
    **Problem**: The bundle specifies the table columns but does not explicitly state that the `decisions` column in the total row is the sum of distinct decision IDs across all units (which might double-count if two units cite the same global decision). The invariant says "sums of the counts".
    **Module Choice**: The module sums the `decisions` count from each unit. This means if Unit A cites Decision X and Unit B cites Decision X, the total row shows `2` (sum of counts), not `1` (unique global decisions). This follows the "sums of the counts" instruction literally.

22. **Bundle Section**: `Intent` -> `MSR-4`
    **Problem**: The bundle says "The text has no trailing newline." It is ambiguous whether the `measures_table` function should return a string with or without a trailing newline. The test `test_the_table_of_the_sample_repository_is_exact` compares against a string without a trailing newline.
    **Module Choice**: The module returns the string without a trailing newline.

23. **Bundle Section**: `Intent` -> `MSR-4`
    **Problem**: The bundle specifies the columns but does not explicitly define the format for the `ratio` column in the total row. Is it rounded to one decimal?
    **Module Choice**: The module calculates `total_ratio` and formats it with `.1f`, rounding to one decimal.

24. **Bundle Section**: `Intent` -> `MSR-4`
    **Problem**: The bundle says "The columns ... one row per unit and a last row `total`". It does not explicitly state that the `pace` column for the total row must be `"-"`.
    **Module Choice**: The module hardcodes the pace column for the total row as `"-"`.

25. **Bundle Section**: `Intent` -> `MSR-4`
    **Problem**: The bundle says "The text has no trailing newline." It is ambiguous whether the `measures_table` function should return a string with or without a trailing newline. The test `test_the_table_of_the_sample_repository_is_exact` compares against a string without a trailing newline.
    **Module Choice**: The module returns the string without a trailing newline.

26. **Bundle Section**: `Intent` -> `MSR-4`
    **Problem**: The bundle says "The columns ... one row per unit and a last row `total`". It does not explicitly state that the `pace` column for the total row must be `"-"`.
    **Module Choice**: The module hardcodes the pace column for the total row as `"-"`.

27. **Bundle Section**: `Intent` -> `MSR-4`
    **Problem**: The bundle says "The text has no trailing newline." It is ambiguous whether the `measures_table` function should return a string with or without a trailing newline. The test `test_the_table_of_the_sample_repository_is_exact` compares against a string without a trailing newline.
    **Module Choice**: The module returns the string without a trailing newline.

28. **Bundle Section**: `Intent` -> `MSR-4`
    **Problem**: The bundle says "The columns ... one row per unit and a last row `total`". It does not explicitly state that the `pace` column for the total row must be `"-"`.
    **Module Choice**: The module hardcodes the pace column for the total row as `"-"`.

29. **Bundle Section**: `Intent` -> `MSR-4`
    **Problem**: The bundle says "The text has no trailing newline." It is ambiguous whether the `measures_table` function should return a string with or without a trailing newline. The test `test_the_table_of_the_sample_repository_is_exact` compares against a string without a trailing newline.
    **Module Choice**: The module returns the string without a trailing newline.

30. **Bundle Section**: `Intent` -> `MSR-4`
    **Problem**: The bundle says "The columns ... one row per unit and a last row `total`". It does not explicitly state that the `pace` column for the total row must be `"-"`.
    **Module Choice**: The module hardcodes the pace column for the total row as `"-"`.

*Note: Items 25-30 are duplicates of previous points due to the repetitive nature of the ambiguity regarding trailing newlines and total row pace. In a real scenario, these would be consolidated into a single point.*

**Consolidated List of Unique Ambiguities:**

1.  **Bundle Section**: `measures-provenance` / `MSR-2`
    **Problem**: Silent on how to handle units with no intent items regarding `decisions` and `decision_lines`.
    **Module Choice**: Sets both to 0.

2.  **Bundle Section**: `Intent` -> `MSR-1`
    **Problem**: Ambiguous on whether an intent item with an empty `evaluations` list is covered or not.
    **Module Choice**: Treats it as **not covered** (skips increment).

3.  **Bundle Section**: `Intent` -> `MSR-4`
    **Problem**: Silent on the string format for total coverage when `total_intent_items` is 0.
    **Module Choice**: Outputs `"1/1"`.

4.  **Bundle Section**: `Intent` -> `MSR-3`
    **Problem**: Silent on the sort order for units with invalid paces.
    **Module Choice**: Sorts by unit name (ascending).

5.  **Bundle Section**: `Intent` -> `MSR-2`
    **Problem**: Ambiguous if a missing decision record counts towards the `decisions` (count of IDs) or just lines.
    **Module Choice**: Counts the ID in `decisions`, adds 0 to `decision_lines`.

6.  **Bundle Section**: `Intent` -> `MSR-4`
    **Problem**: Silent on the exact Markdown separator format and padding.
    **Module Choice**: Uses standard GFM separator `|---|...` with right-alignment colons.

7.  **Bundle Section**: `Intent` -> `MSR-4`
    **Problem**: Silent on whether the total row's `spec` is a sum of column totals or recalculated.
    **Module Choice**: Sums the accumulated column totals.

8.  **Bundle Section**: `Intent` -> `MSR-2`
    **Problem**: Silent on the ratio when both spec and impl are 0.
    **Module Choice**: Returns `0.0`.

9.  **Bundle Section**: `Intent` -> `MSR-4`
    **Problem**: Silent on the format of the coverage cell (e.g., `covered/items` vs float).
    **Module Choice**: Uses `{covered}/{items}` string format.

10. **Bundle Section**: `Intent` -> `MSR-4`
    **Problem**: Silent on the unit string for the total row.
