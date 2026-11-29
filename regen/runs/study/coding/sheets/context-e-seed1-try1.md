# Coding sheet: context-e-seed1-try1

Filled by `sheets.py` from `run.toml` and the score files of the run. It holds no
text of a model and no proposed category or cause. The codebook is
`coding/CODEBOOK.md`; the run directory is `context-e-seed1-try1/`.

## Run

- unit: `babregen.context`
- seed: 1
- base commit: `a7c5b0b42e1aecdf108bb39dbd464f2dd1ced02d`
- status: completed; accepted: false; rule: accept/1
- attempts: 3
- final attempt: 3

## Attempt 1

- candidate: `context-e-seed1-try1/context-1.py`; score file: `context-e-seed1-try1/evaluations-1.txt`
- evaluations: 5 passed, 19 failed, 0 errors

Failing evaluations, each with the first line of its failure:

- `FAILED tests/test_regen_eval_context.py::test_no_body_text_of_the_module_reaches_the_bundle`
  - `src/babregen/context.py:225: AttributeError: 'arg' object has no attribute 'args'. Did you mean: 'arg'?`
- `FAILED tests/test_regen_eval_context.py::test_no_expression_outside_the_signature_reaches_the_bundle`
  - `src/babregen/context.py:225: AttributeError: 'arg' object has no attribute 'args'. Did you mean: 'arg'?`
- `FAILED tests/test_regen_eval_context.py::test_the_contract_of_a_rich_module_is_pinned`
  - `src/babregen/context.py:225: AttributeError: 'arg' object has no attribute 'args'. Did you mean: 'arg'?`
- `FAILED tests/test_regen_eval_context.py::test_a_public_name_bound_by_assignment_is_in_the_contract`
  - `tests/test_regen_eval_context.py:496: assert ('SECRET' not in '"""Settings...-LITERAL\'\n'`
- `FAILED tests/test_regen_eval_context.py::test_the_contract_of_public_assigned_names_is_pinned`
  - `tests/test_regen_eval_context.py:523: assert '"""Settings....S-LITERAL\'\n' == '"""Settings....: str = ...\n'`
- `FAILED tests/test_regen_eval_context.py::test_a_public_name_has_exactly_one_stub_or_none`
  - `tests/test_regen_eval_context.py:581: AssertionError: assert 'type Alias =...\n\nf = ...\n' == 'type Alias =...):\n    ...\n'`
- `FAILED tests/test_regen_eval_context.py::test_a_class_assignment_with_a_target_that_is_no_name_is_dropped`
  - `tests/test_regen_eval_context.py:594: AssertionError: assert 'class C:\np ...nz: int = 5\n' == 'class C:\n  ...: int = ...\n'`
- `FAILED tests/test_regen_eval_context.py::test_the_bundle_carries_the_contracts_of_its_dependencies`
  - `src/babregen/context.py:687: NameError: name 'n' is not defined`
- `FAILED tests/test_regen_eval_context.py::test_the_section_of_the_dependencies_is_pinned`
  - `src/babregen/context.py:687: NameError: name 'n' is not defined`
- `FAILED tests/test_regen_eval_context.py::test_dependency_stubs_gives_the_stubs_of_one_entry`
  - `src/babregen/context.py:489: babregen.spec.SpecError: <tmp>/pytest-of-<user>/pytest-<n>/test_dependency_stubs_gives_th0/repo/src/samplepkg/core/__init__.py: no module 'samplepkg.core' exists, or it defines no top-level 'rules'`
- `FAILED tests/test_regen_eval_context.py::test_an_entry_named_twice_is_printed_once_at_its_first_place`
  - `src/babregen/context.py:687: NameError: name 'n' is not defined`
- `FAILED tests/test_regen_eval_context.py::test_the_line_of_imports_names_modules_and_names_apart`
  - `src/babregen/context.py:687: NameError: name 'n' is not defined`
- `FAILED tests/test_regen_eval_context.py::test_a_dependency_without_a_public_name_says_so`
  - `src/babregen/context.py:489: babregen.spec.SpecError: <tmp>/pytest-of-<user>/pytest-<n>/test_a_dependency_without_a_pu0/repo/src/samplepkg/core/__init__.py: no module 'samplepkg.core' exists, or it defines no top-level 'bare'`
- `FAILED tests/test_regen_eval_context.py::test_a_dependency_that_cannot_be_read_yields_no_bundle`
  - `src/babregen/context.py:489: babregen.spec.SpecError: <tmp>/pytest-of-<user>/pytest-<n>/test_a_dependency_that_cannot_0/repo/src/samplepkg/core/__init__.py: no module 'samplepkg.core' exists, or it defines no top-level 'names'`
- `FAILED tests/test_regen_eval_context.py::test_a_module_that_does_not_parse_yields_no_bundle`
  - `tests/test_regen_eval_context.py:984: AssertionError: Regex pattern did not match.`
- `FAILED tests/test_regen_eval_context.py::test_a_module_that_is_not_utf8_yields_no_bundle`
  - `tests/test_regen_eval_context.py:997: AssertionError: Regex pattern did not match.`
- `FAILED tests/test_regen_eval_context.py::test_the_sample_bundle_is_pinned_byte_for_byte`
  - `tests/test_regen_eval_context.py:1017: AssertionError: assert '# Regenerati...teaches add\n' == '# Regenerati...teaches add\n'`
- `FAILED tests/test_regen_eval_context.py::test_sections_and_provenance_come_in_a_fixed_order`
  - `tests/test_regen_eval_context.py:1080: AssertionError: assert '### a-rule: A rule\n\n- status: active, date 2026-02-01, approved by tester\n- driver: d\n- decision: x\n- rejected: ...g/core/calc.py\n- evidence: url:https://example.org\n- as`
- `FAILED tests/test_regen_eval_context.py::test_a_unit_without_cited_decisions_has_no_provenance_section`
  - `tests/test_regen_eval_context.py:1091: AssertionError: assert '# Regenerati...teaches add\n' == '# Regenerati...teaches add\n'`

## Attempt 2

- candidate: `context-e-seed1-try1/context-2.py`; score file: `context-e-seed1-try1/evaluations-2.txt`
- evaluations: 5 passed, 19 failed, 0 errors

Failing evaluations, each with the first line of its failure:

- `FAILED tests/test_regen_eval_context.py::test_no_body_text_of_the_module_reaches_the_bundle`
  - `tests/test_regen_eval_context.py:284: AssertionError: def add(a: int, b: int=0, *, scale: float=1.0) -> int:`
- `FAILED tests/test_regen_eval_context.py::test_no_expression_outside_the_signature_reaches_the_bundle`
  - `tests/test_regen_eval_context.py:363: assert 'SECRET' not in '"""Calculat...:\n    ...\n'`
- `FAILED tests/test_regen_eval_context.py::test_the_contract_of_a_rich_module_is_pinned`
  - `tests/test_regen_eval_context.py:396: assert '"""Calculato...lass Empty:\n' == '"""Calculato...y:\n    ...\n'`
- `FAILED tests/test_regen_eval_context.py::test_a_public_name_bound_by_assignment_is_in_the_contract`
  - `tests/test_regen_eval_context.py:496: assert ('SECRET' not in '"""Settings...-LITERAL\'\n'`
- `FAILED tests/test_regen_eval_context.py::test_the_contract_of_public_assigned_names_is_pinned`
  - `tests/test_regen_eval_context.py:523: assert '"""Settings....S-LITERAL\'\n' == '"""Settings....: str = ...\n'`
- `FAILED tests/test_regen_eval_context.py::test_a_public_name_has_exactly_one_stub_or_none`
  - `tests/test_regen_eval_context.py:581: AssertionError: assert 'type Alias =...\n\nf = ...\n' == 'type Alias =...):\n    ...\n'`
- `FAILED tests/test_regen_eval_context.py::test_a_class_assignment_with_a_target_that_is_no_name_is_dropped`
  - `tests/test_regen_eval_context.py:594: AssertionError: assert 'class C:\np ...nz: int = 5\n' == 'class C:\n  ...: int = ...\n'`
- `FAILED tests/test_regen_eval_context.py::test_the_bundle_carries_the_contracts_of_its_dependencies`
  - `src/babregen/context.py:533: babregen.spec.SpecError: <tmp>/pytest-of-<user>/pytest-<n>/test_the_bundle_carries_the_co0/repo/src/samplepkg/core/__init__.py: no module 'samplepkg.core' exists, or it defines no top-level 'rules'`
- `FAILED tests/test_regen_eval_context.py::test_the_section_of_the_dependencies_is_pinned`
  - `src/babregen/context.py:533: babregen.spec.SpecError: <tmp>/pytest-of-<user>/pytest-<n>/test_the_section_of_the_depend0/repo/src/samplepkg/core/__init__.py: no module 'samplepkg.core' exists, or it defines no top-level 'rules'`
- `FAILED tests/test_regen_eval_context.py::test_dependency_stubs_gives_the_stubs_of_one_entry`
  - `src/babregen/context.py:533: babregen.spec.SpecError: <tmp>/pytest-of-<user>/pytest-<n>/test_dependency_stubs_gives_th0/repo/src/samplepkg/core/__init__.py: no module 'samplepkg.core' exists, or it defines no top-level 'rules'`
- `FAILED tests/test_regen_eval_context.py::test_an_entry_named_twice_is_printed_once_at_its_first_place`
  - `src/babregen/context.py:533: babregen.spec.SpecError: <tmp>/pytest-of-<user>/pytest-<n>/test_an_entry_named_twice_is_p0/repo/src/samplepkg/core/__init__.py: no module 'samplepkg.core' exists, or it defines no top-level 'rules'`
- `FAILED tests/test_regen_eval_context.py::test_the_line_of_imports_names_modules_and_names_apart`
  - `src/babregen/context.py:533: babregen.spec.SpecError: <tmp>/pytest-of-<user>/pytest-<n>/test_the_line_of_imports_names0/repo/src/samplepkg/core/__init__.py: no module 'samplepkg.core' exists, or it defines no top-level 'rules'`
- `FAILED tests/test_regen_eval_context.py::test_a_dependency_without_a_public_name_says_so`
  - `src/babregen/context.py:533: babregen.spec.SpecError: <tmp>/pytest-of-<user>/pytest-<n>/test_a_dependency_without_a_pu0/repo/src/samplepkg/core/__init__.py: no module 'samplepkg.core' exists, or it defines no top-level 'bare'`
- `FAILED tests/test_regen_eval_context.py::test_a_dependency_that_cannot_be_read_yields_no_bundle`
  - `src/babregen/context.py:533: babregen.spec.SpecError: <tmp>/pytest-of-<user>/pytest-<n>/test_a_dependency_that_cannot_0/repo/src/samplepkg/core/__init__.py: no module 'samplepkg.core' exists, or it defines no top-level 'names'`
- `FAILED tests/test_regen_eval_context.py::test_a_module_that_does_not_parse_yields_no_bundle`
  - `tests/test_regen_eval_context.py:984: AssertionError: Regex pattern did not match.`
- `FAILED tests/test_regen_eval_context.py::test_a_module_that_is_not_utf8_yields_no_bundle`
  - `tests/test_regen_eval_context.py:997: AssertionError: Regex pattern did not match.`
- `FAILED tests/test_regen_eval_context.py::test_the_sample_bundle_is_pinned_byte_for_byte`
  - `tests/test_regen_eval_context.py:1017: AssertionError: assert '# Regenerati...teaches add\n' == '# Regenerati...teaches add\n'`
- `FAILED tests/test_regen_eval_context.py::test_sections_and_provenance_come_in_a_fixed_order`
  - `tests/test_regen_eval_context.py:1080: AssertionError: assert '### a-rule: A rule\n\n- status: active, date 2026-02-01, approved by tester\n- driver: d\n- decision: x\n- rejected: ...g/core/calc.py\n- evidence: url:https://example.org\n- as`
- `FAILED tests/test_regen_eval_context.py::test_a_unit_without_cited_decisions_has_no_provenance_section`
  - `tests/test_regen_eval_context.py:1091: AssertionError: assert '# Regenerati...teaches add\n' == '# Regenerati...teaches add\n'`

## Attempt 3 (final)

- candidate: `context-e-seed1-try1/context-3.py`; score file: `context-e-seed1-try1/evaluations-3.txt`
- evaluations: 5 passed, 19 failed, 0 errors

Failing evaluations, each with the first line of its failure:

- `FAILED tests/test_regen_eval_context.py::test_no_body_text_of_the_module_reaches_the_bundle`
  - `tests/test_regen_eval_context.py:284: AssertionError: def add(a: int, b: int=0, *, scale: float=1.0) -> int:`
- `FAILED tests/test_regen_eval_context.py::test_no_expression_outside_the_signature_reaches_the_bundle`
  - `tests/test_regen_eval_context.py:379: AssertionError: @tag('DECORATOR-KEPT')`
- `FAILED tests/test_regen_eval_context.py::test_the_contract_of_a_rich_module_is_pinned`
  - `tests/test_regen_eval_context.py:396: assert '"""Calculato...lass Empty:\n' == '"""Calculato...y:\n    ...\n'`
- `FAILED tests/test_regen_eval_context.py::test_a_public_name_bound_by_assignment_is_in_the_contract`
  - `tests/test_regen_eval_context.py:514: assert ('    size = ...\n' in '"""Settings."""\n\nLIMIT = 3\n\nRULE: str = \'accept/1\'\n\nERRORS = ...\n\nTABLE: dict[str, tuple[int, ...]] = {\'a\... int:\n    """Add.."""\n    ...\n\nLATE = \'late\'\`
- `FAILED tests/test_regen_eval_context.py::test_the_contract_of_public_assigned_names_is_pinned`
  - `tests/test_regen_eval_context.py:523: assert '"""Settings....: str = ...\n' == '"""Settings....: str = ...\n'`
- `FAILED tests/test_regen_eval_context.py::test_a_public_name_has_exactly_one_stub_or_none`
  - `tests/test_regen_eval_context.py:581: AssertionError: assert 'type Alias =...\n\nf = ...\n' == 'type Alias =...):\n    ...\n'`
- `FAILED tests/test_regen_eval_context.py::test_a_class_assignment_with_a_target_that_is_no_name_is_dropped`
  - `tests/test_regen_eval_context.py:594: AssertionError: assert 'class C:\np ...: int = ...\n' == 'class C:\n  ...: int = ...\n'`
- `FAILED tests/test_regen_eval_context.py::test_the_bundle_carries_the_contracts_of_its_dependencies`
  - `src/babregen/context.py:483: babregen.spec.SpecError: <tmp>/pytest-of-<user>/pytest-<n>/test_the_bundle_carries_the_co0/repo/src/samplepkg/core/__init__.py: no module 'samplepkg.core' exists, or it defines no top-level 'rules'`
- `FAILED tests/test_regen_eval_context.py::test_the_section_of_the_dependencies_is_pinned`
  - `src/babregen/context.py:483: babregen.spec.SpecError: <tmp>/pytest-of-<user>/pytest-<n>/test_the_section_of_the_depend0/repo/src/samplepkg/core/__init__.py: no module 'samplepkg.core' exists, or it defines no top-level 'rules'`
- `FAILED tests/test_regen_eval_context.py::test_dependency_stubs_gives_the_stubs_of_one_entry`
  - `src/babregen/context.py:483: babregen.spec.SpecError: <tmp>/pytest-of-<user>/pytest-<n>/test_dependency_stubs_gives_th0/repo/src/samplepkg/core/__init__.py: no module 'samplepkg.core' exists, or it defines no top-level 'rules'`
- `FAILED tests/test_regen_eval_context.py::test_an_entry_named_twice_is_printed_once_at_its_first_place`
  - `src/babregen/context.py:483: babregen.spec.SpecError: <tmp>/pytest-of-<user>/pytest-<n>/test_an_entry_named_twice_is_p0/repo/src/samplepkg/core/__init__.py: no module 'samplepkg.core' exists, or it defines no top-level 'rules'`
- `FAILED tests/test_regen_eval_context.py::test_the_line_of_imports_names_modules_and_names_apart`
  - `src/babregen/context.py:483: babregen.spec.SpecError: <tmp>/pytest-of-<user>/pytest-<n>/test_the_line_of_imports_names0/repo/src/samplepkg/core/__init__.py: no module 'samplepkg.core' exists, or it defines no top-level 'rules'`
- `FAILED tests/test_regen_eval_context.py::test_a_dependency_without_a_public_name_says_so`
  - `src/babregen/context.py:483: babregen.spec.SpecError: <tmp>/pytest-of-<user>/pytest-<n>/test_a_dependency_without_a_pu0/repo/src/samplepkg/core/__init__.py: no module 'samplepkg.core' exists, or it defines no top-level 'bare'`
- `FAILED tests/test_regen_eval_context.py::test_a_dependency_that_cannot_be_read_yields_no_bundle`
  - `src/babregen/context.py:483: babregen.spec.SpecError: <tmp>/pytest-of-<user>/pytest-<n>/test_a_dependency_that_cannot_0/repo/src/samplepkg/core/__init__.py: no module 'samplepkg.core' exists, or it defines no top-level 'names'`
- `FAILED tests/test_regen_eval_context.py::test_a_module_that_does_not_parse_yields_no_bundle`
  - `tests/test_regen_eval_context.py:984: AssertionError: Regex pattern did not match.`
- `FAILED tests/test_regen_eval_context.py::test_a_module_that_is_not_utf8_yields_no_bundle`
  - `tests/test_regen_eval_context.py:997: AssertionError: Regex pattern did not match.`
- `FAILED tests/test_regen_eval_context.py::test_the_sample_bundle_is_pinned_byte_for_byte`
  - `tests/test_regen_eval_context.py:1017: AssertionError: assert '# Regenerati...teaches add\n' == '# Regenerati...teaches add\n'`
- `FAILED tests/test_regen_eval_context.py::test_sections_and_provenance_come_in_a_fixed_order`
  - `tests/test_regen_eval_context.py:1080: AssertionError: assert '### a-rule: A rule\n\n- status: active, date 2026-02-01, approved by tester\n- driver: d\n- decision: x\n- rejected: ...g/core/calc.py\n- evidence: url:https://example.org\n- as`
- `FAILED tests/test_regen_eval_context.py::test_a_unit_without_cited_decisions_has_no_provenance_section`
  - `tests/test_regen_eval_context.py:1091: AssertionError: assert '# Regenerati...teaches add\n' == '# Regenerati...teaches add\n'`

## Final candidate: unit tests and dependents

- unit tests: 4 passed, 3 failed, 0 errors (`context-e-seed1-try1/unit_tests.txt`; no criterion of accept/1)
- dependents: 6 passed, 0 failed (`context-e-seed1-try1/dependents.txt`)

- `PASS import babregen`
- `PASS import babregen.checks`
- `PASS import babregen.commands.context`
- `PASS import babregen.judge`
- `PASS docstring example public_contract #1`
- `PASS docstring example build_context #1`
