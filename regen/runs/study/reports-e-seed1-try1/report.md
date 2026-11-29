1. **Bundle Section**: RPT-2 ("The evaluations of the unit carry the note `evaluation`") vs. Implementation Logic.
   **Problem**: The bundle states that evaluations carry the note "evaluation", but it is silent on what note, if any, should be assigned to *unit tests* (files in `tests/` that are not evaluations) when they appear as undeclared importers. The implementation must decide how to label them in the blast radius table without creating a gap (since they are expected dependents).
   **Module's Choice**: The module distinguishes between `unit.evaluations` and `unit.unit_tests`. If an undeclared importer is a unit test, it sets the kind to `"test"` and the note to `"unit test"`. If it is an evaluation, the note is `"evaluation"`. If it is a generic undeclared test file (not matching either list), the note remains empty (`""`), which aligns with the test expectation `test_an_undeclared_test_file_is_listed_with_kind_test_and_declared_no` where the note is empty in the table row.

2. **Bundle Section**: RPT-3 ("The gaps are those error findings... and the `## Gaps` section lists them as `- <id>: <message>`") vs. Implementation Logic for Undeclared Consumers.
   **Problem**: The bundle defines the `## Gaps` section format as `- <id>: <message>`. However, RPT-2 states that an "undeclared importer" (like a hidden consumer) is listed in the blast radius. It does not explicitly state that *every* undeclared importer automatically generates a `DELETE01` finding in the `check_unit` output. The module assumes that `check_unit(spec, unit)` returns a `DELETE01` finding for any undeclared importer found via `spec_importers`.
   **Module's Choice**: The module relies entirely on `check_unit` to populate the gaps. It does not manually generate findings for undeclared importers found in step 2; it assumes the `check_unit` function has already done this. If `check_unit` did not return a finding for an undeclared importer, the module would list it in the blast radius as "undeclared" but *not* mark the unit as non-regenerable, potentially creating a discrepancy between the blast radius and the verdict. The module trusts `check_unit` to bridge this gap.

3. **Bundle Section**: RPT-2 ("An undeclared importer is listed with kind `test` below `tests/`... and `code` elsewhere") vs. Path Handling for `regen/`.
   **Problem**: The bundle specifies rules for files under `tests/` and "elsewhere" (implying `src/` or similar). It is silent on files under the `regen/` directory (e.g., `regen/runs`, `regen/decisions`). The module must decide how to classify an undeclared importer found in a `regen/` path.
   **Module's Choice**: The module explicitly checks for `imp_path.startswith("regen/")`. It assigns the kind `"code"` to these files. This is a specific interpretation of "elsewhere" for regeneration artifacts, treating them as code dependents rather than tests or documentation.

4. **Bundle Section**: RPT-1 ("Rows of the blast radius are sorted by reference") vs. Implementation Sorting Logic.
   **Problem**: The bundle requires sorting by "reference". It is ambiguous whether this refers to the `ref` field of a `Consumer` object or the string representation of the path for dynamically discovered importers.
   **Module's Choice**: The module constructs a unified list of tuples `(ref, kind, declared, note)` where `ref` is the string path (for importers) or the consumer reference. It then sorts this list using `blast_radius_rows.sort(key=lambda x: x[0])`, effectively sorting by the string representation of the reference.

5. **Bundle Section**: RPT-3 ("The verdict is regenerable exactly when the unit check reports no finding of level error") vs. Intent Evaluation Logic.
   **Problem**: The bundle states the verdict depends on "every intent item has an evaluation". However, RPT-3 says the verdict is strictly based on "unit check reports no finding of level error". It implies that `check_unit` must be responsible for flagging missing evaluations as errors. The bundle does not explicitly describe the logic of *how* `check_unit` determines an intent item lacks an evaluation (e.g., does it check the count in `IntentItem.evaluations` or verify file existence?).
   **Module's Choice**: The module makes no attempt to validate intent evaluations itself. It blindly trusts that `check_unit` returns an error finding (likely `INTENT02` or similar) if any intent item lacks evaluations. It simply filters the findings for `level == "error"` to determine the verdict.

6. **Bundle Section**: RPT-2 ("An undeclared importer is listed with kind `test` below `tests/`... unless it is an evaluation or a unit test of the unit") vs. Logic for "Hidden" Test Files.
   **Problem**: The bundle says an undeclared importer in `tests/` is listed as `kind=test` *unless* it is an evaluation or unit test. It does not explicitly state what happens if a file in `tests/` is *not* an evaluation/unit test (i.e., a generic test file that doesn't match the unit's specific tests). Does it become a gap?
   **Module's Choice**: The module treats *any* file in `tests/` that is not explicitly listed in `unit.evaluations` or `unit.unit_tests` as an undeclared importer with kind `"test"` and note `""`. It does not automatically mark this as a gap in the blast radius table logic itself; it relies on `check_unit` to flag it as a gap (via `DELETE01`). The module's logic ensures it appears in the table with `declared="no"`.

7. **Bundle Section**: RPT-5 ("The table of intent items has one row per item... with the number of its evaluations") vs. Evaluation Counting Logic.
   **Problem**: The bundle says "number of its evaluations". It is ambiguous whether this refers to the *count of names* in `IntentItem.evaluations` or the *number of actual test functions defined* in those files.
   **Module's Choice**: The module uses `len(item.evaluations)`, counting the names listed in the TOML spec. It does not attempt to inspect the actual test files to verify if those functions exist, trusting the spec's declaration.

8. **Bundle Section**: RPT-1 ("The text has no trailing newline") vs. Implementation Join Logic.
   **Problem**: The bundle requires "no trailing newline".
   **Module's Choice**: The module uses `"\n".join(lines)`. Since the last line added is the verdict string (which does not contain a newline at its end), and `join` does not add one, the resulting string correctly has no trailing newline.

9. **Bundle Section**: RPT-2 ("An undeclared importer is listed with kind `test`... and `code` elsewhere") vs. Handling of External Consumers in Blast Radius.
   **Problem**: The bundle mentions "external" consumers (RPT-2: "declared consumer is listed even when it no longer imports"). It doesn't explicitly state how *undeclared* external dependents (e.g., a downstream repo file not in the spec) would appear, as `spec_importers` likely only finds local files.
   **Module's Choice**: The module assumes `spec_importers` returns only local paths. It does not attempt to scan for external undeclared dependents (which would be impossible without a downstream repo spec). Therefore, the "kind" logic for `imp_path.startswith("tests/")` or `else` only applies to local paths. External consumers are only listed if they were explicitly declared in the spec.

10. **Bundle Section**: RPT-3 ("The gaps are those error findings... in the order of the unit check") vs. Sorting/Ordering.
    **Problem**: The bundle requires gaps to be listed "in the order of the unit check".
    **Module's Choice**: The module uses `findings = check_unit(spec, unit)` and then `error_findings = [f for f in findings if f.level == "error"]`. This list comprehension preserves the original order of `findings`, satisfying the requirement.

11. **Bundle Section**: RPT-2 ("The evaluations of the unit carry the note `evaluation`") vs. Note for Declared Consumers that are Evaluations.
    **Problem**: The bundle says evaluations carry the note "evaluation". If a consumer is *declared* as an evaluation (i.e., listed in `unit.consumers` with a ref matching an evaluation file), what note is used?
    **Module's Choice**: The module checks `is_importer` for declared consumers. If a declared consumer matches an importer (which is true for evaluations), it uses the note from `cons.note`. If `cons.note` was set to "evaluation" in the spec, it shows that. The module does not override `cons.note` with "evaluation" automatically; it trusts the spec's `note` field. However, for *undeclared* importers found in `unit.evaluations`, it explicitly sets the note to `"evaluation"`.

12. **Bundle Section**: RPT-4 ("The unit is resolved with `resolve_unit`: the full dotted name or its unique suffix gives the same result") vs. Error Handling.
    **Problem**: The bundle states `resolve_unit` raises `SpecError`. It is silent on whether the module should catch this or let it propagate.
    **Module's Choice**: The module calls `unit = resolve_unit(spec, name)` without a try/except block. It allows the `SpecError` to propagate up to the caller, matching the contract's "Raises" section.

13. **Bundle Section**: RPT-2 ("An undeclared importer is listed with kind `test` below `tests/`... and `code` elsewhere") vs. Logic for Files Starting with "regen/".
    **Problem**: The bundle says "code" elsewhere. It does not explicitly exclude `regen/` paths from being treated as code, but the context of "operational and human dependents" might imply `regen/` files are internal infrastructure.
    **Module's Choice**: The module explicitly adds a check `elif imp_path.startswith("regen/")` and sets `kind = "code"`. This is a specific implementation choice to treat regeneration artifacts as code dependents in the blast radius.

14. **Bundle Section**: RPT-5 ("with the number of its evaluations and its decision ids joined by `, `, or `-` when it has none") vs. Decision ID Formatting.
    **Problem**: The bundle says "joined by `, `" (comma space). It is silent on whether the IDs are sorted or kept in record order.
    **Module's Choice**: The module uses `", ".join(item.decisions)`. Since `IntentItem.decisions` is a tuple from the spec (likely in record order), it preserves that order. It does not sort them alphabetically.

15. **Bundle Section**: RPT-2 ("An undeclared importer is listed with kind `test`... unless it is an evaluation or a unit test of the unit") vs. Logic for `unit.unit_tests`.
    **Problem**: The bundle says "unless it is ... a unit test of the unit". It implies that files in `unit.unit_tests` are *not* gaps.
    **Module's Choice**: The module iterates through `unit.unit_tests` to check if an importer path matches. If it does, it sets `kind = "test"` and note `"unit test"`. It then adds the row with `declared="no"` (since it wasn't in `unit.consumers`), but because the note is specific, the implication (and test expectation) is that this does not trigger a `DELETE01` gap in the `check_unit` output (or if it does, the module relies on `check_unit` to handle the logic). *Correction*: The module's logic adds the row with `declared="no"`. If `check_unit` flags this as a gap, the module lists it. The "unless" in the bundle refers to the *status* of being a gap, not necessarily the blast radius listing. The module lists it in the table regardless, but relies on `check_unit` to decide if it's a gap. The test `test_an_undeclared_test_file_is_listed_with_kind_test_and_declared_no` confirms it appears in the table. The "gap" status is determined by `check_unit`.
