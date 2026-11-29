# Coding sheet: context-e-seed1-again-try1

Filled by `sheets.py` from `run.toml` and the score files of the run. It holds no
text of a model and no proposed category or cause. The codebook is
`coding/CODEBOOK.md`; the run directory is `context-e-seed1-again-try1/`.

## Run

- unit: `babregen.context`
- seed: 1
- base commit: `a7c5b0b42e1aecdf108bb39dbd464f2dd1ced02d`
- status: completed; accepted: false; rule: accept/1
- attempts: 3
- final attempt: 2

## Attempt 1

- candidate: `context-e-seed1-again-try1/context-1.py`; score file: `context-e-seed1-again-try1/evaluations-1.txt`
- evaluations: 3 passed, 21 failed, 0 errors

Failing evaluations, each with the first line of its failure:

- `FAILED tests/test_regen_eval_context.py::test_no_body_text_of_the_module_reaches_the_bundle`
  - `/Users/USER/.local/share/uv/python/cpython-3.14.2-macos-aarch64-none/lib/python3.14/_ast_unparse.py:271: AttributeError: 'AnnAssign' object has no attribute 'simple'`
- `FAILED tests/test_regen_eval_context.py::test_no_expression_outside_the_signature_reaches_the_bundle`
  - `/Users/USER/.local/share/uv/python/cpython-3.14.2-macos-aarch64-none/lib/python3.14/_ast_unparse.py:175: AttributeError: 'Assign' object has no attribute 'lineno'`
- `FAILED tests/test_regen_eval_context.py::test_the_contract_of_a_rich_module_is_pinned`
  - `/Users/USER/.local/share/uv/python/cpython-3.14.2-macos-aarch64-none/lib/python3.14/_ast_unparse.py:271: AttributeError: 'AnnAssign' object has no attribute 'simple'`
- `FAILED tests/test_regen_eval_context.py::test_a_public_name_bound_by_assignment_is_in_the_contract`
  - `/Users/USER/.local/share/uv/python/cpython-3.14.2-macos-aarch64-none/lib/python3.14/_ast_unparse.py:175: AttributeError: 'Assign' object has no attribute 'lineno'`
- `FAILED tests/test_regen_eval_context.py::test_the_contract_of_public_assigned_names_is_pinned`
  - `/Users/USER/.local/share/uv/python/cpython-3.14.2-macos-aarch64-none/lib/python3.14/_ast_unparse.py:175: AttributeError: 'Assign' object has no attribute 'lineno'`
- `FAILED tests/test_regen_eval_context.py::test_a_public_name_has_exactly_one_stub_or_none`
  - `/Users/USER/.local/share/uv/python/cpython-3.14.2-macos-aarch64-none/lib/python3.14/_ast_unparse.py:175: AttributeError: 'Assign' object has no attribute 'lineno'`
- `FAILED tests/test_regen_eval_context.py::test_a_class_assignment_with_a_target_that_is_no_name_is_dropped`
  - `/Users/USER/.local/share/uv/python/cpython-3.14.2-macos-aarch64-none/lib/python3.14/_ast_unparse.py:175: AttributeError: 'Assign' object has no attribute 'lineno'`
- `FAILED tests/test_regen_eval_context.py::test_the_bundle_carries_the_contracts_of_its_dependencies`
  - `src/babregen/context.py:422: KeyError: 'LIMIT'`
- `FAILED tests/test_regen_eval_context.py::test_the_section_of_the_dependencies_is_pinned`
  - `src/babregen/context.py:422: KeyError: 'LIMIT'`
- `FAILED tests/test_regen_eval_context.py::test_dependency_stubs_gives_the_stubs_of_one_entry`
  - `/Users/USER/.local/share/uv/python/cpython-3.14.2-macos-aarch64-none/lib/python3.14/_ast_unparse.py:175: AttributeError: 'Assign' object has no attribute 'lineno'`
- `FAILED tests/test_regen_eval_context.py::test_an_entry_named_twice_is_printed_once_at_its_first_place`
  - `src/babregen/context.py:422: KeyError: 'rules'`
- `FAILED tests/test_regen_eval_context.py::test_the_line_of_imports_names_modules_and_names_apart`
  - `src/babregen/context.py:422: KeyError: 'LIMIT'`
- `FAILED tests/test_regen_eval_context.py::test_a_dependency_without_a_public_name_says_so`
  - `src/babregen/context.py:422: KeyError: 'bare'`
- `FAILED tests/test_regen_eval_context.py::test_a_dependency_that_cannot_be_read_yields_no_bundle`
  - `src/babregen/context.py:422: KeyError: 'names'`
- `FAILED tests/test_regen_eval_context.py::test_a_module_that_does_not_parse_yields_no_bundle`
  - `tests/test_regen_eval_context.py:984: AssertionError: Regex pattern did not match.`
- `FAILED tests/test_regen_eval_context.py::test_a_module_that_is_not_utf8_yields_no_bundle`
  - `<frozen codecs>:325: UnicodeDecodeError: 'utf-8' codec can't decode byte 0xff in position 0: invalid start byte`
- `FAILED tests/test_regen_eval_context.py::test_the_sample_bundle_is_pinned_byte_for_byte`
  - `tests/test_regen_eval_context.py:1017: AssertionError: assert '# Regenerati...teaches add\n' == '# Regenerati...teaches add\n'`
- `FAILED tests/test_regen_eval_context.py::test_a_unit_without_cited_decisions_has_no_provenance_section`
  - `tests/test_regen_eval_context.py:1091: AssertionError: assert '# Regenerati...teaches add\n' == '# Regenerati...teaches add\n'`
- `FAILED tests/test_regen_eval_context.py::test_only_the_evaluation_files_are_copied_into_the_bundle`
  - `` tests/test_regen_eval_context.py:1146: assert "`tests/test_regen_eval_more.py`\n\n```python\nimport pytest\n\npytestmark = pytest.mark.regen\n\n\ndef test_more():\n    assert 'MORE-EVALUATION'\n```\n" in '# Regeneration bundle: samplepkg.co ``
- `FAILED tests/test_regen_eval_context.py::test_a_missing_evaluation_file_yields_no_bundle`
  - `tests/test_regen_eval_context.py:1159: AssertionError: assert ('samplepkg.core.calc' in 'Evaluation file not found: tests/test_regen_eval_calc.py')`
- `FAILED tests/test_regen_eval_context.py::test_an_unknown_or_ambiguous_unit_yields_no_bundle`
  - `src/babregen/context.py:888: KeyError: 'nope'`

## Attempt 2 (final)

- candidate: `context-e-seed1-again-try1/context-2.py`; score file: `context-e-seed1-again-try1/evaluations-2.txt`
- evaluations: 3 passed, 21 failed, 0 errors

Failing evaluations, each with the first line of its failure:

- `FAILED tests/test_regen_eval_context.py::test_no_body_text_of_the_module_reaches_the_bundle`
  - `/Users/USER/.local/share/uv/python/cpython-3.14.2-macos-aarch64-none/lib/python3.14/_ast_unparse.py:271: AttributeError: 'AnnAssign' object has no attribute 'simple'`
- `FAILED tests/test_regen_eval_context.py::test_no_expression_outside_the_signature_reaches_the_bundle`
  - `/Users/USER/.local/share/uv/python/cpython-3.14.2-macos-aarch64-none/lib/python3.14/_ast_unparse.py:175: AttributeError: 'Assign' object has no attribute 'lineno'`
- `FAILED tests/test_regen_eval_context.py::test_the_contract_of_a_rich_module_is_pinned`
  - `/Users/USER/.local/share/uv/python/cpython-3.14.2-macos-aarch64-none/lib/python3.14/_ast_unparse.py:271: AttributeError: 'AnnAssign' object has no attribute 'simple'`
- `FAILED tests/test_regen_eval_context.py::test_a_public_name_bound_by_assignment_is_in_the_contract`
  - `/Users/USER/.local/share/uv/python/cpython-3.14.2-macos-aarch64-none/lib/python3.14/_ast_unparse.py:175: AttributeError: 'Assign' object has no attribute 'lineno'`
- `FAILED tests/test_regen_eval_context.py::test_the_contract_of_public_assigned_names_is_pinned`
  - `/Users/USER/.local/share/uv/python/cpython-3.14.2-macos-aarch64-none/lib/python3.14/_ast_unparse.py:175: AttributeError: 'Assign' object has no attribute 'lineno'`
- `FAILED tests/test_regen_eval_context.py::test_a_public_name_has_exactly_one_stub_or_none`
  - `/Users/USER/.local/share/uv/python/cpython-3.14.2-macos-aarch64-none/lib/python3.14/_ast_unparse.py:175: AttributeError: 'Assign' object has no attribute 'lineno'`
- `FAILED tests/test_regen_eval_context.py::test_a_class_assignment_with_a_target_that_is_no_name_is_dropped`
  - `/Users/USER/.local/share/uv/python/cpython-3.14.2-macos-aarch64-none/lib/python3.14/_ast_unparse.py:175: AttributeError: 'Assign' object has no attribute 'lineno'`
- `FAILED tests/test_regen_eval_context.py::test_the_bundle_carries_the_contracts_of_its_dependencies`
  - `src/babregen/context.py:356: KeyError: 'LIMIT'`
- `FAILED tests/test_regen_eval_context.py::test_the_section_of_the_dependencies_is_pinned`
  - `src/babregen/context.py:356: KeyError: 'LIMIT'`
- `FAILED tests/test_regen_eval_context.py::test_dependency_stubs_gives_the_stubs_of_one_entry`
  - `/Users/USER/.local/share/uv/python/cpython-3.14.2-macos-aarch64-none/lib/python3.14/_ast_unparse.py:175: AttributeError: 'Assign' object has no attribute 'lineno'`
- `FAILED tests/test_regen_eval_context.py::test_an_entry_named_twice_is_printed_once_at_its_first_place`
  - `src/babregen/context.py:356: KeyError: 'rules'`
- `FAILED tests/test_regen_eval_context.py::test_the_line_of_imports_names_modules_and_names_apart`
  - `src/babregen/context.py:356: KeyError: 'LIMIT'`
- `FAILED tests/test_regen_eval_context.py::test_a_dependency_without_a_public_name_says_so`
  - `src/babregen/context.py:356: KeyError: 'bare'`
- `FAILED tests/test_regen_eval_context.py::test_a_dependency_that_cannot_be_read_yields_no_bundle`
  - `src/babregen/context.py:356: KeyError: 'names'`
- `FAILED tests/test_regen_eval_context.py::test_a_module_that_does_not_parse_yields_no_bundle`
  - `tests/test_regen_eval_context.py:984: AssertionError: Regex pattern did not match.`
- `FAILED tests/test_regen_eval_context.py::test_a_module_that_is_not_utf8_yields_no_bundle`
  - `<frozen codecs>:325: UnicodeDecodeError: 'utf-8' codec can't decode byte 0xff in position 0: invalid start byte`
- `FAILED tests/test_regen_eval_context.py::test_the_sample_bundle_is_pinned_byte_for_byte`
  - `tests/test_regen_eval_context.py:1017: AssertionError: assert '# Regenerati...teaches add\n' == '# Regenerati...teaches add\n'`
- `FAILED tests/test_regen_eval_context.py::test_a_unit_without_cited_decisions_has_no_provenance_section`
  - `tests/test_regen_eval_context.py:1091: AssertionError: assert '# Regenerati...teaches add\n' == '# Regenerati...teaches add\n'`
- `FAILED tests/test_regen_eval_context.py::test_only_the_evaluation_files_are_copied_into_the_bundle`
  - `` tests/test_regen_eval_context.py:1146: assert "`tests/test_regen_eval_more.py`\n\n```python\nimport pytest\n\npytestmark = pytest.mark.regen\n\n\ndef test_more():\n    assert 'MORE-EVALUATION'\n```\n" in '# Regeneration bundle: samplepkg.co ``
- `FAILED tests/test_regen_eval_context.py::test_a_missing_evaluation_file_yields_no_bundle`
  - `tests/test_regen_eval_context.py:1159: AssertionError: assert ('samplepkg.core.calc' in 'Evaluation file not found: tests/test_regen_eval_calc.py')`
- `FAILED tests/test_regen_eval_context.py::test_an_unknown_or_ambiguous_unit_yields_no_bundle`
  - `src/babregen/context.py:761: KeyError: 'nope'`

## Attempt 3

- wrote no module; class of the reply: `unchanged`

## Final candidate: unit tests and dependents

- unit tests: 3 passed, 4 failed, 0 errors (`context-e-seed1-again-try1/unit_tests.txt`; no criterion of accept/1)
- dependents: 4 passed, 2 failed (`context-e-seed1-again-try1/dependents.txt`)

- `PASS import babregen`
- `PASS import babregen.checks`
- `PASS import babregen.commands.context`
- `PASS import babregen.judge`
- `FAIL docstring example public_contract #1`
- `FAIL docstring example build_context #1`
