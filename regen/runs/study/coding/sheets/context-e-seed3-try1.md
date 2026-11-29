# Coding sheet: context-e-seed3-try1

Filled by `sheets.py` from `run.toml` and the score files of the run. It holds no
text of a model and no proposed category or cause. The codebook is
`coding/CODEBOOK.md`; the run directory is `context-e-seed3-try1/`.

## Run

- unit: `babregen.context`
- seed: 3
- base commit: `a7c5b0b42e1aecdf108bb39dbd464f2dd1ced02d`
- status: completed; accepted: false; rule: accept/1
- attempts: 3
- final attempt: 3

## Attempt 1

- candidate: `context-e-seed3-try1/context-1.py`; score file: `context-e-seed3-try1/evaluations-1.txt`
- evaluations: 0 passed, 24 failed, 0 errors

Failing evaluations, each with the first line of its failure:

- `FAILED tests/test_regen_eval_context.py::test_no_body_text_of_the_module_reaches_the_bundle`
  - `src/babregen/context.py:262: AttributeError: 'Module' object has no attribute 'docstring'`
- `FAILED tests/test_regen_eval_context.py::test_no_expression_outside_the_signature_reaches_the_bundle`
  - `src/babregen/context.py:262: AttributeError: 'Module' object has no attribute 'docstring'`
- `FAILED tests/test_regen_eval_context.py::test_the_contract_of_a_rich_module_is_pinned`
  - `src/babregen/context.py:262: AttributeError: 'Module' object has no attribute 'docstring'`
- `FAILED tests/test_regen_eval_context.py::test_a_public_name_bound_by_assignment_is_in_the_contract`
  - `src/babregen/context.py:262: AttributeError: 'Module' object has no attribute 'docstring'`
- `FAILED tests/test_regen_eval_context.py::test_the_contract_of_public_assigned_names_is_pinned`
  - `src/babregen/context.py:262: AttributeError: 'Module' object has no attribute 'docstring'`
- `FAILED tests/test_regen_eval_context.py::test_a_public_name_has_exactly_one_stub_or_none`
  - `src/babregen/context.py:262: AttributeError: 'Module' object has no attribute 'docstring'`
- `FAILED tests/test_regen_eval_context.py::test_a_class_assignment_with_a_target_that_is_no_name_is_dropped`
  - `src/babregen/context.py:262: AttributeError: 'Module' object has no attribute 'docstring'`
- `FAILED tests/test_regen_eval_context.py::test_the_bundle_carries_the_contracts_of_its_dependencies`
  - `src/babregen/context.py:262: AttributeError: 'Module' object has no attribute 'docstring'`
- `FAILED tests/test_regen_eval_context.py::test_the_section_of_the_dependencies_is_pinned`
  - `src/babregen/context.py:262: AttributeError: 'Module' object has no attribute 'docstring'`
- `FAILED tests/test_regen_eval_context.py::test_dependency_stubs_gives_the_stubs_of_one_entry`
  - `src/babregen/context.py:481: FileNotFoundError: module 'samplepkg.core.rules.LIMIT' does not exist`
- `FAILED tests/test_regen_eval_context.py::test_an_entry_named_twice_is_printed_once_at_its_first_place`
  - `src/babregen/context.py:262: AttributeError: 'Module' object has no attribute 'docstring'`
- `FAILED tests/test_regen_eval_context.py::test_the_line_of_imports_names_modules_and_names_apart`
  - `src/babregen/context.py:262: AttributeError: 'Module' object has no attribute 'docstring'`
- `FAILED tests/test_regen_eval_context.py::test_a_dependency_without_a_public_name_says_so`
  - `src/babregen/context.py:262: AttributeError: 'Module' object has no attribute 'docstring'`
- `FAILED tests/test_regen_eval_context.py::test_a_dependency_that_cannot_be_read_yields_no_bundle`
  - `src/babregen/context.py:262: AttributeError: 'Module' object has no attribute 'docstring'`
- `FAILED tests/test_regen_eval_context.py::test_a_module_that_does_not_parse_yields_no_bundle`
  - `tests/test_regen_eval_context.py:984: AssertionError: Regex pattern did not match.`
- `FAILED tests/test_regen_eval_context.py::test_a_module_that_is_not_utf8_yields_no_bundle`
  - `src/babregen/context.py:262: AttributeError: 'Module' object has no attribute 'docstring'`
- `FAILED tests/test_regen_eval_context.py::test_the_sample_bundle_is_pinned_byte_for_byte`
  - `src/babregen/context.py:262: AttributeError: 'Module' object has no attribute 'docstring'`
- `FAILED tests/test_regen_eval_context.py::test_the_bundle_does_not_depend_on_place_or_unrelated_files`
  - `src/babregen/context.py:262: AttributeError: 'Module' object has no attribute 'docstring'`
- `FAILED tests/test_regen_eval_context.py::test_sections_and_provenance_come_in_a_fixed_order`
  - `src/babregen/context.py:262: AttributeError: 'Module' object has no attribute 'docstring'`
- `FAILED tests/test_regen_eval_context.py::test_a_unit_without_cited_decisions_has_no_provenance_section`
  - `src/babregen/context.py:262: AttributeError: 'Module' object has no attribute 'docstring'`
- `FAILED tests/test_regen_eval_context.py::test_the_pace_line_names_the_policy_or_says_none_declared`
  - `src/babregen/context.py:262: AttributeError: 'Module' object has no attribute 'docstring'`
- `FAILED tests/test_regen_eval_context.py::test_only_the_evaluation_files_are_copied_into_the_bundle`
  - `src/babregen/context.py:262: AttributeError: 'Module' object has no attribute 'docstring'`
- `FAILED tests/test_regen_eval_context.py::test_a_missing_evaluation_file_yields_no_bundle`
  - `src/babregen/context.py:262: AttributeError: 'Module' object has no attribute 'docstring'`
- `FAILED tests/test_regen_eval_context.py::test_an_unknown_or_ambiguous_unit_yields_no_bundle`
  - `src/babregen/context.py:632: AttributeError: 'str' object has no attribute 'name'`

## Attempt 2

- candidate: `context-e-seed3-try1/context-2.py`; score file: `context-e-seed3-try1/evaluations-2.txt`
- evaluations: 3 passed, 21 failed, 0 errors

Failing evaluations, each with the first line of its failure:

- `FAILED tests/test_regen_eval_context.py::test_no_body_text_of_the_module_reaches_the_bundle`
  - `src/babregen/context.py:132: AttributeError: 'FunctionDef' object has no attribute 'docstring'`
- `FAILED tests/test_regen_eval_context.py::test_no_expression_outside_the_signature_reaches_the_bundle`
  - `src/babregen/context.py:132: AttributeError: 'FunctionDef' object has no attribute 'docstring'`
- `FAILED tests/test_regen_eval_context.py::test_the_contract_of_a_rich_module_is_pinned`
  - `src/babregen/context.py:132: AttributeError: 'FunctionDef' object has no attribute 'docstring'`
- `FAILED tests/test_regen_eval_context.py::test_a_public_name_bound_by_assignment_is_in_the_contract`
  - `src/babregen/context.py:176: AttributeError: 'ClassDef' object has no attribute 'docstring'`
- `FAILED tests/test_regen_eval_context.py::test_the_contract_of_public_assigned_names_is_pinned`
  - `src/babregen/context.py:176: AttributeError: 'ClassDef' object has no attribute 'docstring'`
- `FAILED tests/test_regen_eval_context.py::test_a_public_name_has_exactly_one_stub_or_none`
  - `tests/test_regen_eval_context.py:581: AssertionError: assert 'Alias = ...\...(x):\n    ...' == 'type Alias =...):\n    ...\n'`
- `FAILED tests/test_regen_eval_context.py::test_a_class_assignment_with_a_target_that_is_no_name_is_dropped`
  - `src/babregen/context.py:176: AttributeError: 'ClassDef' object has no attribute 'docstring'`
- `FAILED tests/test_regen_eval_context.py::test_the_bundle_carries_the_contracts_of_its_dependencies`
  - `src/babregen/context.py:537: babregen.spec.SpecError: no module 'samplepkg.core.names' exists, or it defines no top-level 'names'`
- `FAILED tests/test_regen_eval_context.py::test_the_section_of_the_dependencies_is_pinned`
  - `src/babregen/context.py:537: babregen.spec.SpecError: no module 'samplepkg.core.names' exists, or it defines no top-level 'names'`
- `FAILED tests/test_regen_eval_context.py::test_dependency_stubs_gives_the_stubs_of_one_entry`
  - `src/babregen/context.py:496: FileNotFoundError: module 'samplepkg.core.rules.LIMIT' does not exist`
- `FAILED tests/test_regen_eval_context.py::test_an_entry_named_twice_is_printed_once_at_its_first_place`
  - `src/babregen/context.py:537: babregen.spec.SpecError: no module 'samplepkg.core.names' exists, or it defines no top-level 'names'`
- `FAILED tests/test_regen_eval_context.py::test_the_line_of_imports_names_modules_and_names_apart`
  - `src/babregen/context.py:537: babregen.spec.SpecError: no module 'samplepkg.core.names' exists, or it defines no top-level 'names'`
- `FAILED tests/test_regen_eval_context.py::test_a_dependency_without_a_public_name_says_so`
  - `src/babregen/context.py:537: babregen.spec.SpecError: no module 'samplepkg.core.bare' exists, or it defines no top-level 'bare'`
- `FAILED tests/test_regen_eval_context.py::test_a_dependency_that_cannot_be_read_yields_no_bundle`
  - `src/babregen/context.py:537: babregen.spec.SpecError: no module 'samplepkg.core.names' exists, or it defines no top-level 'names'`
- `FAILED tests/test_regen_eval_context.py::test_a_module_that_does_not_parse_yields_no_bundle`
  - `tests/test_regen_eval_context.py:984: AssertionError: Regex pattern did not match.`
- `FAILED tests/test_regen_eval_context.py::test_a_module_that_is_not_utf8_yields_no_bundle`
  - `tests/test_regen_eval_context.py:1006: AssertionError: Regex pattern did not match.`
- `FAILED tests/test_regen_eval_context.py::test_the_sample_bundle_is_pinned_byte_for_byte`
  - `tests/test_regen_eval_context.py:1017: AssertionError: assert '# Regenerati...: teaches add' == '# Regenerati...teaches add\n'`
- `FAILED tests/test_regen_eval_context.py::test_sections_and_provenance_come_in_a_fixed_order`
  - `tests/test_regen_eval_context.py:1082: AssertionError: assert False`
- `FAILED tests/test_regen_eval_context.py::test_a_unit_without_cited_decisions_has_no_provenance_section`
  - `tests/test_regen_eval_context.py:1091: AssertionError: assert '# Regenerati...: teaches add' == '# Regenerati...teaches add\n'`
- `FAILED tests/test_regen_eval_context.py::test_only_the_evaluation_files_are_copied_into_the_bundle`
  - `` tests/test_regen_eval_context.py:1146: assert "`tests/test_regen_eval_more.py`\n\n```python\nimport pytest\n\npytestmark = pytest.mark.regen\n\n\ndef test_more():\n    assert 'MORE-EVALUATION'\n```\n" in '# Regeneration bundle: samplepkg.co ``
- `FAILED tests/test_regen_eval_context.py::test_an_unknown_or_ambiguous_unit_yields_no_bundle`
  - `src/babregen/context.py:655: AttributeError: 'str' object has no attribute 'name'`

## Attempt 3 (final)

- candidate: `context-e-seed3-try1/context-3.py`; score file: `context-e-seed3-try1/evaluations-3.txt`
- evaluations: 4 passed, 20 failed, 0 errors

Failing evaluations, each with the first line of its failure:

- `FAILED tests/test_regen_eval_context.py::test_no_body_text_of_the_module_reaches_the_bundle`
  - `tests/test_regen_eval_context.py:269: assert 'SECRET' not in '"""Calculat..."""\n    ...'`
- `FAILED tests/test_regen_eval_context.py::test_no_expression_outside_the_signature_reaches_the_bundle`
  - `tests/test_regen_eval_context.py:379: AssertionError: def add(a: int, b: 'int'=len('DEFAULT-KEPT'), *, scale: float=1.0) -> int:`
- `FAILED tests/test_regen_eval_context.py::test_the_contract_of_a_rich_module_is_pinned`
  - `tests/test_regen_eval_context.py:396: assert '"""Calculato...C"""\n    ...' == '"""Calculato...y:\n    ...\n'`
- `FAILED tests/test_regen_eval_context.py::test_the_contract_of_public_assigned_names_is_pinned`
  - `tests/test_regen_eval_context.py:523: assert '"""Settings....me: str = ...' == '"""Settings....: str = ...\n'`
- `FAILED tests/test_regen_eval_context.py::test_a_public_name_has_exactly_one_stub_or_none`
  - `tests/test_regen_eval_context.py:581: AssertionError: assert 'Alias = ...\...(x):\n    ...' == 'type Alias =...):\n    ...\n'`
- `FAILED tests/test_regen_eval_context.py::test_a_class_assignment_with_a_target_that_is_no_name_is_dropped`
  - `tests/test_regen_eval_context.py:594: AssertionError: assert 'class C:\n  ... z: int = ...' == 'class C:\n  ...: int = ...\n'`
- `FAILED tests/test_regen_eval_context.py::test_the_bundle_carries_the_contracts_of_its_dependencies`
  - `src/babregen/context.py:527: babregen.spec.SpecError: no module 'samplepkg.core.names' exists, or it defines no top-level 'names'`
- `FAILED tests/test_regen_eval_context.py::test_the_section_of_the_dependencies_is_pinned`
  - `src/babregen/context.py:527: babregen.spec.SpecError: no module 'samplepkg.core.names' exists, or it defines no top-level 'names'`
- `FAILED tests/test_regen_eval_context.py::test_dependency_stubs_gives_the_stubs_of_one_entry`
  - `src/babregen/context.py:486: FileNotFoundError: module 'samplepkg.core.rules.LIMIT' does not exist`
- `FAILED tests/test_regen_eval_context.py::test_an_entry_named_twice_is_printed_once_at_its_first_place`
  - `src/babregen/context.py:527: babregen.spec.SpecError: no module 'samplepkg.core.names' exists, or it defines no top-level 'names'`
- `FAILED tests/test_regen_eval_context.py::test_the_line_of_imports_names_modules_and_names_apart`
  - `src/babregen/context.py:527: babregen.spec.SpecError: no module 'samplepkg.core.names' exists, or it defines no top-level 'names'`
- `FAILED tests/test_regen_eval_context.py::test_a_dependency_without_a_public_name_says_so`
  - `src/babregen/context.py:527: babregen.spec.SpecError: no module 'samplepkg.core.bare' exists, or it defines no top-level 'bare'`
- `FAILED tests/test_regen_eval_context.py::test_a_dependency_that_cannot_be_read_yields_no_bundle`
  - `src/babregen/context.py:527: babregen.spec.SpecError: no module 'samplepkg.core.names' exists, or it defines no top-level 'names'`
- `FAILED tests/test_regen_eval_context.py::test_a_module_that_does_not_parse_yields_no_bundle`
  - `tests/test_regen_eval_context.py:984: AssertionError: Regex pattern did not match.`
- `FAILED tests/test_regen_eval_context.py::test_a_module_that_is_not_utf8_yields_no_bundle`
  - `tests/test_regen_eval_context.py:1006: AssertionError: Regex pattern did not match.`
- `FAILED tests/test_regen_eval_context.py::test_the_sample_bundle_is_pinned_byte_for_byte`
  - `tests/test_regen_eval_context.py:1017: AssertionError: assert '# Regenerati...: teaches add' == '# Regenerati...teaches add\n'`
- `FAILED tests/test_regen_eval_context.py::test_sections_and_provenance_come_in_a_fixed_order`
  - `tests/test_regen_eval_context.py:1082: AssertionError: assert False`
- `FAILED tests/test_regen_eval_context.py::test_a_unit_without_cited_decisions_has_no_provenance_section`
  - `tests/test_regen_eval_context.py:1091: AssertionError: assert '# Regenerati...: teaches add' == '# Regenerati...teaches add\n'`
- `FAILED tests/test_regen_eval_context.py::test_only_the_evaluation_files_are_copied_into_the_bundle`
  - `` tests/test_regen_eval_context.py:1146: assert "`tests/test_regen_eval_more.py`\n\n```python\nimport pytest\n\npytestmark = pytest.mark.regen\n\n\ndef test_more():\n    assert 'MORE-EVALUATION'\n```\n" in '# Regeneration bundle: samplepkg.co ``
- `FAILED tests/test_regen_eval_context.py::test_an_unknown_or_ambiguous_unit_yields_no_bundle`
  - `src/babregen/context.py:645: AttributeError: 'str' object has no attribute 'name'`

## Final candidate: unit tests and dependents

- unit tests: 2 passed, 5 failed, 0 errors (`context-e-seed3-try1/unit_tests.txt`; no criterion of accept/1)
- dependents: 4 passed, 2 failed (`context-e-seed3-try1/dependents.txt`)

- `PASS import babregen`
- `PASS import babregen.checks`
- `PASS import babregen.commands.context`
- `PASS import babregen.judge`
- `FAIL docstring example public_contract #1`
- `FAIL docstring example build_context #1`
