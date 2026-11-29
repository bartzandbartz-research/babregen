Here are the specific places where the specification bundle was ambiguous, silent, or contradictory, and the choices made by the generated `reports.py` module:

1.  **Bundle Section:** RPT-2 (Invariant on blast radius sorting) vs. Public Contract (Docstring of `deletion_test`)
    *   **Problem:** The RPT-2 invariant states: "Rows of the blast radius are sorted by reference." However, the Public Contract docstring for `deletion_test` says: "The report lists the blast radius (declared consumers plus every file that references the unit...)" without specifying an order. Furthermore, the Golden File tests (`test_an_undeclared_consumer_is_a_gap...`) show a specific order: declared consumers first (in their original declaration order), followed by undeclared importers. The bundle is silent on whether "sorted by reference" applies to the *entire* list or just the *undeclared* subset, and contradicts itself if it implies a single global sort (which would mix declared/undeclared).
    *   **Module's Choice:** The module interprets "sorted by reference" as applying only to the *undeclared* importers. It preserves the original order of `declared_consumers` and appends the *undeclared* importers sorted by their path. This matches the structure seen in the golden file tests (e.g., `docs/guide.qmd` appearing before `scripts/use_it.py` in the undeclared list, while declared consumers like `src/samplepkg/app/main.py` remain at the top).

2.  **Bundle Section:** RPT-2 (Kind and Note logic for evaluation files)
    *   **Problem:** The invariant states: "An undeclared importer is listed with kind `test` below `tests/` and `code` elsewhere... unless it is an evaluation or a unit test of the unit. The evaluations of the unit carry the note `evaluation`."
    *   **Ambiguity:** The bundle does not explicitly state what the `kind` should be for an evaluation file that is *not* in `tests/`. It only says "unless it is an evaluation...". The logic for determining if a path *is* an evaluation is also implicit (matching `unit.evaluations` or `unit.unit_tests`).
    *   **Module's Choice:** The module treats any file matching `unit.evaluations` or `unit.unit_tests` (by full path or filename) as an evaluation. It assigns the `kind` based on its location (`test` if it starts with "tests/", else `code`) but overrides the `declared` status to `True` and sets the `note` to `"evaluation"`. This ensures evaluation files are never marked as "NO" (undeclared) gaps, satisfying the "unless" clause.

3.  **Bundle Section:** RPT-1 (Verdict Line Format)
    *   **Problem:** The invariant specifies the verdict line format: `Verdict: regenerable. <n> intent items, all evaluated; <m> dependents, all declared.` The bundle does not explicitly define the pluralization logic (e.g., "1 intent items" vs "1 intent item").
    *   **Module's Choice:** The module uses a fixed string template that always says "intent items" and "dependents", regardless of the count (e.g., `1 intent items`). This matches the exact string found in the golden test expectations (`test_the_verdict_line_of_a_regenerable_unit_counts_intent_and_dependents`), where the expected string is `"Verdict: regenerable. 1 intent items, all evaluated; 3 dependents, all declared."`.

4.  **Bundle Section:** RPT-2 (Handling of "External" Consumers in Blast Radius)
    *   **Problem:** The invariant says the blast radius is the union of declared consumers and files that import. It mentions `external` kind in the `Consumer` definition but is silent on how to handle `external` consumers in the *actual importers* scan (since external references usually don't appear as file imports).
    *   **Module's Choice:** The module relies on `spec_importers` (from `scan`) to find actual file imports. It does not attempt to scan for external references. Consequently, `external` consumers only appear in the report if they are explicitly listed in `unit.consumers`. If an external consumer is declared, it appears as "declared: yes". If it's not declared (and obviously can't be found by `spec_importers`), it simply won't appear in the "actual importer" list, so no false gap is generated for an undeclared external consumer (which would be impossible to verify via file scanning anyway).

5.  **Bundle Section:** `check_unit` (Finding Levels and Gap Definition)
    *   **Problem:** The bundle states `check_unit` returns findings with levels "error" or "warning". RPT-3 says the verdict is regenerable *exactly* when there are no findings of level "error". It does not explicitly state how to handle other levels (e.g., "warning") in the report's "Gaps" section.
    *   **Module's Choice:** The module filters findings strictly by `level == "error"` to populate the `gaps` tuple and the "## Gaps" section. Findings with level "warning" are ignored for the purpose of the verdict and the gaps list, consistent with the "regenerable" definition requiring *no* error findings.

6.  **Bundle Section:** `is_eval_or_unit_test` Logic (Path Comparison)
    *   **Problem:** The bundle defines `unit.evaluations` and `unit.unit_tests` as "Repository-relative POSIX paths". The invariant says an undeclared importer is marked as evaluation *unless* it matches these. It does not specify if the comparison should be exact string match or allow for filename-only matching (e.g., if `spec_importers` returns a path relative to root, and the unit list has a different prefix).
    *   **Module's Choice:** The module implements a dual check: it compares the full path string `path == eval_path` AND checks if the filename matches `Path(path).name == Path(eval_path).name`. This handles cases where the importer path might be normalized differently or if the unit definition uses a relative path that matches by basename.

7.  **Bundle Section:** `DeletionResult.gaps` Type
    *   **Problem:** The Public Contract signature shows `gaps: tuple[Finding, ...] = ...`. The bundle does not explicitly state whether the order of findings in this tuple matters (e.g., should it be sorted by ID, or preserve the order from `check_unit`?).
    *   **Module's Choice:** The module preserves the order of findings as returned by `check_unit`. It does not sort them. This aligns with the "checked by" test `test_the_gaps_section_lists_exactly_the_gaps_of_the_result`, which iterates over the result's gaps in order to build the Markdown section.

8.  **Bundle Section:** Pace Handling (Missing Pace)
    *   **Problem:** The bundle states `pace` can be empty when "none declared" and that `check` reports `PACE01`. It is silent on whether the Markdown report should explicitly list "none declared" in the header line when pace is missing, or if that is implied.
    *   **Module's Choice:** The module explicitly checks `if unit.pace else "none declared"` and inserts this string into the header line: `File <path>, pace none declared.` This ensures the report is self-documenting regarding missing pace information, which triggers a gap.

9.  **Bundle Section:** Intent Item Decision Formatting
    *   **Problem:** RPT-5 states decisions should be "joined by `, `, or `-` when it has none". It does not specify the separator if there is only one decision (e.g., "id" vs "id,").
    *   **Module's Choice:** The module uses `", ".join(item.decisions)`. If there is one item, it results in just the ID (no trailing comma). If none, it uses `-`. This matches the example `test_an_intent_item_without_decisions_shows_a_dash` and general Python join behavior.

10. **Bundle Section:** Trailing Newline
    *   **Problem:** RPT-1 states "The text has no trailing newline". The module code uses `"\n".join(lines)`.
    *   **Ambiguity:** Does the "text" include the final line? Yes. The bundle implies the *entire* output string must not end with `\n`.
    *   **Module's Choice:** The module strictly joins the lines without appending a final `\n`. This satisfies `test_the_report_has_no_trailing_newline_and_is_repeatable`.
