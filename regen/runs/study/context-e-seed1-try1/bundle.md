# Regeneration bundle: babregen.context

Write `src/babregen/context.py` from scratch. You do not get the current implementation. Keep every public name and signature of the contract below, satisfy every intent item, and import nothing outside `depends_on`.

## Purpose

The regeneration bundle of one unit: the Markdown a generator receives instead of the module. It carries the architecture, the unit's purpose, intent and provenance, the public contract without any body, the contracts of the modules it may import, the durable evaluations and the consumers. The bundle is blind (no implementation of the unit or of a dependency reaches it) and byte-stable (archived runs record its SHA-256 and the check compares it), so both are contracts.

Pace: slow (durable evaluations (pytest -m regen), golden tests, and a decision record).

## Architecture (compilation target)

- `context` may import from: scan, spec
- this unit may import: from babregen.scan: is_literal, public_names; babregen.spec
- convention: Python >= 3.13, uv only, black/isort/ruff blocking and ty reported, SPDX header AGPL-3.0-or-later
- convention: standard library only: [project].dependencies stays empty (make guard, no-runtime-deps)
- convention: the tool never imports the modules it describes; it reads source with ast
- convention: the behaviour-stability contract of ADR 0001 decision 10 (check IDs and levels, line format and summary lines, exit codes, schema, the rule accept/1, the Markdown of deletion-test and measures, the bytes of the context bundle) changes only deliberately, with a breaking-change commit and a CHANGELOG entry
- convention: Google-style docstrings, every public symbol has a live ```{python} Examples block on make_sample_repo (quartodoc)
- convention: the local driver is non-deterministic and never runs in make guard; babregen score and mutate are deterministic but slow
- open choice: internal helper decomposition and private names
- open choice: wording of docstrings and of messages that no test pins

## Intent

### CTX-1

- scope: public_contract, build_context
- invariant: Of the unit's module, the bundle carries the module docstring and, for every top-level function and class named in `public`, its decorators, signature and docstring, rendered from the syntax tree; a public class keeps its docstring, its class-level assignments to plain names and its public and dunder methods. Every function and method body is reduced to its docstring and `...`. A class-level assignment keeps its targets and its annotation, and its value is `...`, whatever the value is; an assignment with a target that is not a plain name (`a, b = 1, 2`, `self.x = 1`, `d[k] = 1`, also in a chain with names) is dropped with its value. In the whole stub an expression survives only in the signature: a parameter, an annotation, a default value, a decorator, a base class and a docstring; every other expression is `...`. No statement of a body, no private top-level function or class, no method with a single leading underscore, no nested class and no other module-level statement reaches the bundle (the one exception is an assignment that binds a name of `public`, CTX-7), and the contract is valid Python. A module that does not parse yields no bundle but a SyntaxError whose one-line message names the file and the line (`src/pkg/m.py:3: invalid syntax`); the command line reports it as a user error, exit code 2, without a traceback. A module whose bytes are not valid UTF-8 is the same case: no bundle but a SyntaxError whose one-line message starts with the path of the file and says `not valid UTF-8`. The same holds for a dependency (CTX-8).
- reason: The deletion test is meaningful only if the generator is blind: a single copied body turns a regeneration into a transcription, and the verdict of the run would be evidence of nothing. A study on spotregen 0.12 found that a class-level value was copied verbatim, a place that is not a body: no text of the implementation may reach the bundle through a place that the stub printer copies as it is (inherited from spotregen 0.13, pilot-gaps-0.13). Failing on an unparsable module is the closed side of that rule; a bundle without its contract would let a generator invent the signatures.
- checked by: test_no_body_text_of_the_module_reaches_the_bundle, test_no_expression_outside_the_signature_reaches_the_bundle, test_the_contract_of_a_rich_module_is_pinned, test_a_class_assignment_with_a_target_that_is_no_name_is_dropped, test_a_module_that_does_not_parse_yields_no_bundle, test_a_module_that_is_not_utf8_yields_no_bundle

### CTX-2

- scope: build_context, public_contract
- invariant: For the same records, module, evaluation files and dependency modules, the same Python version and the same babregen release the bundle is the same string, byte for byte: across calls, processes and repository locations, and whatever unrelated files the tree holds; only a release that says so changes the bytes (ADR 0001, decision 10). The bytes of a stub are those of `ast.unparse`, which Python does not promise to keep across versions, so a new Python version can age archived runs as a release can. The bundle of the unmodified sample repository is the pinned text with the pinned SHA-256, and the stubs of the contract are rendered exactly as pinned. A unit may be named by its dotted name or a unique suffix of it, with the same bundle.
- reason: Archived runs record bundle_sha256 and the check reports PROV08 when the hash of the current bundle differs. A bundle that changes without a change of the records would age every archived run in every consumer repository at once and make the provenance lie. The pinned text is the text of spotregen 0.15.0, from which babregen 0.0.1 starts; spotregen had changed it on purpose in its 0.13.0 (a breaking release that aged every run archived before it) to complete the contract for the gaps of pilot-gaps-0.13: the stub of a class-level assignment ends in `...` (CTX-1), a public name that an assignment binds is in the contract (CTX-7), and a unit with `depends_on` entries carries the contracts of what it may import (CTX-8). The unmodified sample repository has no class, no such name and no dependency, so its text and hash stay as they were, and the rich modules and the section of the dependencies pin the stubs.
- checked by: test_the_sample_bundle_is_pinned_byte_for_byte, test_the_bundle_does_not_depend_on_place_or_unrelated_files, test_the_contract_of_a_rich_module_is_pinned, test_the_contract_of_public_assigned_names_is_pinned, test_the_section_of_the_dependencies_is_pinned

### CTX-3

- scope: build_context
- invariant: The sections come in this order: the title, Purpose, Architecture, Intent, Provenance, Public contract, Contracts of dependencies, Durable evaluations, Consumers. Intent items and consumers keep the order of the record; Provenance lists every decision cited by an intent item once, sorted by id, with status, driver, decision, rejected alternatives, evidence and assumptions in that order, and is left out when no item cites a decision; Contracts of dependencies is left out when the unit has no `depends_on` entry (CTX-8).
- reason: The order is part of the bytes (CTX-2), and people and models read the bundle top down: the rules come before the contract, the contract before the evaluations that judge it, and what the unit may import is stated before the evaluations that use it.
- checked by: test_sections_and_provenance_come_in_a_fixed_order, test_a_unit_without_cited_decisions_has_no_provenance_section, test_the_section_of_the_dependencies_is_pinned, test_the_sample_bundle_is_pinned_byte_for_byte

### CTX-4

- scope: build_context
- invariant: Of the files in the tree, only the unit's evaluation files are copied into the bundle, verbatim and in the order of the record; of the modules, only contract stubs (CTX-1, CTX-7, CTX-8) reach it. The unit tests, the sources of consumers and documents never are; consumers appear as reference, kind and note only. An evaluation file that does not exist yields no bundle but a FileNotFoundError of one line that names the unit and the path of the file relative to the repository root.
- reason: The durable evaluations are the oracle the generator must satisfy and may read; the unit tests are bound to the implementation and would leak it. A bundle that silently lacked an evaluation would let a run pass against less than the specification, and FileNotFoundError is a user error with exit code 2.
- checked by: test_only_the_evaluation_files_are_copied_into_the_bundle, test_a_missing_evaluation_file_yields_no_bundle

### CTX-5

- scope: build_context, public_contract
- invariant: A name that matches no unit, or more than one, yields no bundle and no contract but a SpecError.
- reason: The command line maps SpecError to exit code 2 with the list of known units; an empty or guessed bundle would start a regeneration against the wrong specification.
- checked by: test_an_unknown_or_ambiguous_unit_yields_no_bundle

### CTX-6

- scope: build_context
- invariant: The Purpose section ends with one pace line: `Pace: <pace> (<policy>).`, where the policy is the text of `[pace]` in the architecture for that pace, and `Pace: none declared.` for a unit that has no pace, and `Pace: <value> (not a valid pace).` for a value that is not fast, medium or slow.
- reason: The pace policy tells the generator how its work will be verified, and a unit without a pace must say so instead of printing an empty policy.
- checked by: test_the_pace_line_names_the_policy_or_says_none_declared, test_the_sample_bundle_is_pinned_byte_for_byte

### CTX-7

- scope: public_contract, build_context
- invariant: A name of `public` that a top-level assignment binds (`NAME = value`, `NAME: T = value`, and a chain `NAME = OTHER = value`, of which only the public targets are shown) is in the contract, in the place of the module where it is assigned, between the defs and classes; assignments that follow each other form one block, and a def or class is set off by two blank lines. Its stub is `NAME = <value>` when `ast.literal_eval` accepts the value, the value printed as the syntax tree gives it, and `NAME = ...` otherwise (a tuple of exceptions, a call, a comprehension, an f-string); the annotation stays, and an annotation without a value stays as it is. A name has one stub or none. A public name that the top level binds more than once by assignment (several assignments, an assignment and an annotation, an assignment and an augmented assignment, a chain that repeats a name) is shown once, at its first binding, as `NAME = ...`: the value is not one literal, and no annotation is kept; an augmented assignment alone is `NAME = ...` as well. A type alias (`type X = ...`) is shown as written, because an alias is signature. A def or class keeps its stub and a later assignment of its name has none. An import (`from m import x as NAME`) and a binding inside `if`, `try` or any other compound statement have no stub, and the name is not in the contract; `check` reports the name only if it is not defined at all (COMPILE06). A literal value of a public name is contract, not implementation: the maintainer declared the name public, and a caller relies on its value. CTX-1 is the other side of the same rule: where no name is declared (a class body, an assignment of a name that is not public, any other statement) the value is `...` or the statement is not in the bundle at all, even when it is a literal.
- reason: A study on spotregen found that a public name bound by an assignment (the tuple of the exceptions that are user errors) was missing from the contract, so that a generator learned of it from the intent items and the evaluations only, and had to guess its kind and its value. A constant that the record calls public is part of the interface in the same way as a function; a value that cannot be written as a literal is still named, so that the generator knows the name exists, and its value stays implementation (pilot-gaps-0.13).
- checked by: test_a_public_name_bound_by_assignment_is_in_the_contract, test_the_contract_of_public_assigned_names_is_pinned, test_a_public_name_has_exactly_one_stub_or_none

### CTX-8

- scope: build_context, dependency_stubs
- invariant: When the unit has a `depends_on` entry, the bundle has the section `## Contracts of dependencies` after the public contract, with one subsection for every entry, in the order of the record, and a fenced block of stubs in it: `### <module>` for an entry that names a module, `### <name> (from <module>)` for an entry `module.name` that names a definition of a module. The line `- this unit may import:` of the Architecture section names the same entries: a module as its dotted name, the definitions of one module together as `from <module>: <name>, <name>` at the place of the first of them, the names of a group in the order of the record, the items separated by `; `, a repeated entry once, and `nothing inside the package` without an entry. An entry that the record lists twice, as the same string, has one subsection, at its first place; `a` and `a.b` are two entries. The stubs of an entry are, for `module.name` where `module` is a module or package of the source tree, the one top-level def, class or assignment `name`, rendered as CTX-7 renders a public name; for a module that is a unit, the names of its `public`; for any other module or package, the names that `public_names` gives (SCN-8) and it defines (a name that it only imports has no stub): those of its last literal `__all__`, or, when it has none, its top-level functions, classes and UPPER_CASE constants whose names do not begin with an underscore, the rule by which `new-unit` fills `public`; `__all__ += [...]` is not read. A package shows what its `__init__.py` defines, not what it re-exports. Within an entry the stubs follow the order of the module. They are rendered by the rules of CTX-1 and CTX-7, so no body, no class-level value and no other statement of the dependency reaches the bundle, and neither does its module docstring. An entry without a stub says `No public name.` A unit without a `depends_on` entry has no such section. An entry that names no module, a module that does not parse and a name that the module does not define at its top level (also `pkg.missing`, when `pkg` is a module) yield no bundle but a FileNotFoundError, a SyntaxError and a SpecError; the message of the first says that the module does not exist, that of the third that neither the module nor the name exists. The types of these errors are promised and the wording of their messages beyond that is free text: a rebuild need not copy it. `check` reports the first and the third as COMPILE08 (CHK-2), so a `depends_on` that `context` cannot build is never clean.
- reason: A generator that gets the bundle alone must not guess the signatures of what the unit may import, so the contracts of its dependencies are in the bytes of the bundle (CTX-2). When the signature of a dependency changes, the archived runs of its dependants age (PROV08), which is right, because what they judged is no longer what a generator would receive. A dotted name whose last part is a definition must not be read as a module: modules and names are named apart, so that the import a rebuild writes is the one the line shows. A bundle that silently lacked a contract it names would let a run pass against less than the specification, as for an evaluation file (CTX-4).
- checked by: test_the_bundle_carries_the_contracts_of_its_dependencies, test_the_section_of_the_dependencies_is_pinned, test_dependency_stubs_gives_the_stubs_of_one_entry, test_an_entry_named_twice_is_printed_once_at_its_first_place, test_a_dependency_without_a_public_name_says_so, test_a_dependency_that_cannot_be_read_yields_no_bundle, test_the_line_of_imports_names_modules_and_names_apart

## Provenance

### intent-follows-fowler: An intent item has Fowler's three parts: scope, invariant, reason; the field kind is removed

- status: active, date 2026-10-01, approved by Thomas Bartz-Beielstein, 2026-10-01
- driver: Fowler, Regenerative Software, ch. 3, gives intent three parts: scope, invariant and reason. spotregen called the second part `statement` and added a field `kind` whose values included `invariant`, so the report on spotforecast2-safe used "invariant" in two meanings. Fowler has no classification of intent items, no check read `kind`, and the records of spotregen's pilot study classified the same property (inputs are not mutated) as invariant in one unit and nonfunctional in two others. Inherited from spotregen 0.2.0 (2026-10-01); babregen starts from records that already follow it.
- decision: An intent item has the fields `scope`, `invariant` and `reason`; there is no `statement` and no `kind`. Both are rejected with exit code 2 as unknown keys, and no key gets a migration hint (spotregen renamed `statement` to `invariant` and removed `kind` in 0.2.0). The context bundle prints `- invariant:` for intent items; a decision record has no invariant key and prints `- decision:`. The deletion report heads its table `consumer`. The decision protects this: the record schema uses Fowler's term for each part of an intent item and has no field without a check or a reader.
- rejected: keep `statement` and explain the difference to Fowler in the report (the records would keep a term the source does not use)
- rejected: keep `kind` without the value `invariant` (Fowler has no such classification, no check reads it, and spotregen's pilot study applied it inconsistently)
- rejected: read `statement` as an alias for one more version (babregen has no deprecated alias (ADR 0001); an alias would be code to remove later)
- evidence: file:src/babregen/spec.py
- evidence: file:docs/schema.qmd
- evidence: file:tests/test_spec.py
- assumes: babregen starts from records in the schema of spotregen 0.15.0, which has no `statement` and no `kind`
- assumes: archived runs keep their bundles, which are valid at their recorded base

### pilot-gaps-0.13: Four gaps of the units context and scan, found in spotregen 0.12 and closed in spotregen 0.13, stay closed in babregen

- status: active, date 2026-11-24, approved by Thomas Bartz-Beielstein, 2026-11-24 (for spotregen 0.13), kept for babregen 0.0.1
- driver: Inherited from spotregen. A study on spotregen 0.12 inspected the bundle that a model receives, and the scan that finds the consumers, without running a model, and found four gaps that no intent item stated. (1) The stub printer copied the values of class-level assignments verbatim, so text of the implementation could reach the bundle through a place that is not a body. (2) A name in `public` that is bound by an assignment (a constant, a tuple of exceptions) was missing from the contract. (3) The bundle named the modules that a unit may import and carried none of their contracts, so a model had to guess the signatures, and the study's protocol had to hand the source of those modules over with --allow. (4) The scan followed a re-export through one package only, so a consumer behind two packages was invisible to the deletion test. spotregen 0.13 closed all four; babregen 0.0.1 starts from spotregen 0.15.0 and keeps the four rules. The first gap is the failure mode that the record of context names; the fourth is the one that the record of scan names.
- decision: Four rules, each an intent item with an evaluation. (1) In a contract stub every expression other than the parameters, annotations, default values, decorators and docstrings is replaced by `...`; a class-level assignment keeps its target and annotation and its value becomes `...`. (2) A name in `public` that a top-level assignment binds is rendered as `NAME = <value>` if ast.literal_eval accepts the value, else as `NAME = ...`, with its annotation. A literal value of a public name is contract, not implementation: the maintainer declared the name public, and the value of a constant is what a caller relies on. The rule of (1) concerns the places that are not named: class bodies, and every other statement. (3) A bundle section, Contracts of dependencies, follows the public contract and shows, for every `depends_on` entry in the order of the record, the contract stubs of the one name of a `module.name` entry, of `public` for a module that is a unit, else of `__all__`, else of the public top-level functions and classes, under the rules of (1) and (2). (4) Re-exports are followed to a fixpoint, with a guard against cycles. A change of any of these rules changes the bytes of the bundle of the units it touches, so it is a breaking change, and archived verdicts of those units are reported stale by PROV08. The decision protects this: no implementation text reaches a generator through a place that a stub copies, every public name is in the contract, a generator never has to guess the signature of a dependency, and the deletion test never reports a smaller blast radius than the one that re-exports make.
- rejected: keep the values of class-level assignments when they are literals, as for public names (a class body is not named in `public`, so the maintainer has declared none of its values a contract; one rule without an exception (no value outside a default or a decorator) is the one that a test can state and a reader can check. The cost is that the default of a dataclass field, the value of an Enum member and the default of a NamedTuple field show as `...`; the remedy is a public module-level constant or to accept it)
- rejected: replace default values and decorators by `...` as well (a default value and a decorator are part of the signature that a caller sees, and a generator that does not know the default would change the behaviour of every call that omits the argument)
- rejected: render every top-level assignment of the module, or only the name of a public one without its value (the first leaks the private constants and tables of the implementation; the second hides a value (RULE = "accept/1") that a caller relies on and that no generator can guess)
- rejected: hand the source files of the dependencies over with --allow, as the protocol of spotregen's study did (the source is the implementation of the dependency, not its contract, it is a per-run option outside the bundle, and the bundle would no longer be the whole of what a model receives)
- rejected: follow a re-export through a fixed number of packages (a number is arbitrary, and a fixpoint of a monotone set of names is no more code and always ends, also for a cycle of re-exports)
- evidence: url:https://git-ce.rwth-aachen.de/thomas.bartz-beielstein/spotregen/-/blob/v0.15.0/docs/adr/0003-simplification.md
- evidence: url:https://git-ce.rwth-aachen.de/thomas.bartz-beielstein/spotregen/-/blob/v0.15.0/CHANGELOG.md
- evidence: file:regen/units/context.toml
- evidence: file:regen/units/scan.toml
- assumes: a model that regenerates a unit has a context window that fits the bundle with the contracts of the dependencies; where it does not, the maintainer narrows `depends_on` or `public`, which is a record change, not a tool option

### regen-tool-babregen: The Regenerative Software tooling is a released package, babregen

- status: active, date 2026-10-01, approved by maintainer (2026-10-01, spotregen ADR 0001, section 13)
- driver: Inherited from spotregen. The tooling began as three scripts in spotforecast2-safe/scripts/ and a drifting copy in macl2l; there were three consumers, every fix landed in up to three copies, and the report described a tool with no version, docs or release. spotregen made it one package; babregen is its successor from 0.15.0 (ADR 0001) and keeps the decision.
- decision: One versioned, documented, stdlib-only package with one command line, released to PyPI and consumed as a dev dependency that is pinned in uv.lock. The core commands are deterministic; the driver local is a subcommand that is imported lazily and never runs in make guard; score and mutate are deterministic but slow. The release flow is the make-only flow, with no CI release job. The decision protects the behaviour-stability contract of ADR 0001, decision 10: the check IDs and levels, the line format and the summary lines, the exit codes, the TOML schema, the acceptance rule accept/1, the Markdown of deletion-test and measures, and the bytes of the context bundle for given records, module, evaluation files and dependency modules.
- rejected: Keep the tool as an out-of-wheel script in spotforecast2-safe (the state before spotregen) (three copies drift, and the report describes a tool nobody can install or cite)
- rejected: Ship the tool inside the spotforecast2-safe wheel or as a runtime dependency (the safety-critical package must ship no developer tooling and keep its SBOM and MODEL_CARD scope unchanged)
- rejected: Release with semantic-release and a CI release job (the make-only flow of 2026-07-29-local-make-workflow is the standing decision; releases are cut on the maintainer's machine)
- evidence: file:docs/adr/0001-babregen-package.md
- evidence: url:https://git-ce.rwth-aachen.de/thomas.bartz-beielstein/spotregen/-/blob/v0.15.0/docs/adr/0001-spotregen-package.md
- assumes: the consumers pin babregen in uv.lock and upgrade on their own schedule
- assumes: babregen stays a development dependency of every consumer and is never imported by their src/ trees
- assumes: the tool needs the standard library only

### runs-bind-to-hashes: An archived run is bound to the hashes of the bundle and the module it judged, and the check reports a run that has aged

- status: active, date 2026-10-15, approved by Thomas Bartz-Beielstein, 2026-10-15
- driver: The report on spotforecast2-safe found that every archived rebuild which passed on its day fails an evaluation added afterwards, so a verdict holds for the specification of its day only. Fowler's ACM TechTalk of 2026-10-15 (slide 26, "evidence has a shelf life") and the Phoenix prototype, which binds every evidence record to the artifact hash of the code it was run against, make the same point. spotregen recorded the bundle hash of a run since 0.7.0 but nothing read it: a run could stay green in regen/runs/ for ever while the records and the module moved on.
- decision: The drivers record module_sha256, the SHA-256 of the module they replace, next to bundle_sha256 in the [inputs] table of run.toml. check_unit reads the newest run.toml under regen/runs/ for the unit (by its started field) and reports PROV08, a warning, when the recorded bundle hash differs from the current one, and PROV09 when the recorded module hash does. Runs without a hash, aborted runs, canaries and units without runs stay silent, so a repository without archived runs sees no change. A run.toml that does not parse is PROV10, reported once, never skipped. The warnings are provenance findings of check, not compaction candidates: an aged run is evidence that has expired, not sediment of the record. checks gains the architecture edge to context, which builds the bundle whose hash is compared. The decision protects this: an archived verdict that no longer matches the current bundle or module is reported before a release and never cited silently.
- rejected: report the aged run as an error (the evaluations and the records may be correct while the run is merely old; a warning asks for a new run or a review, an error would stop every release after any edit of a record)
- rejected: a new family RUN of IDs instead of PROV08 to PROV10 (a run's verdict is provenance in Fowler's sense (what evaluations validated the component, on what evidence); three more PROV IDs need no new family and no new table in the consumers' documentation)
- rejected: compare the hash of the evaluation files only, without building the bundle (a changed intent item or decision changes what a rebuild must satisfy as much as a changed evaluation does; the bundle hash covers all of them and is what the runs already record)
- evidence: file:src/babregen/checks.py
- evidence: file:src/babregen/judge.py
- evidence: file:docs/schema.qmd
- evidence: file:tests/test_regen_eval_checks.py
- assumes: runs are archived under regen/runs/ with a run.toml that names the unit and its start, as the drivers write them
- assumes: the bundle of a unit changes its bytes only with a release that says so (intent item CTX-2; the rule is inherited from spotregen, decision pilot-gaps-0.13); an old bundle_sha256 then differs from the current one and PROV08 reports it

## Public contract (signatures and docstrings, no bodies)

```python
"""The regeneration bundle of one unit: everything a generator needs, no bodies.

The bundle is deterministic Markdown. Archived runs record its SHA-256 as
``bundle_sha256``, so its bytes are a stability contract.
"""


def dependency_stubs(spec: RegenSpec, entry: str) -> list[tuple[str, bool]]:
    """The contract stubs of one ``depends_on`` entry.

    A ``module.name`` entry gives the one name; a module that is a unit gives its
    ``public``; any other module or package gives its ``__all__`` or else its public
    top-level functions and classes. The module docstring is not part of it.

    Raises:
        FileNotFoundError: If the entry names no module of the package; the message says
            that the module does not exist.
        SyntaxError: If the module does not parse.
        SpecError: If a ``module.name`` entry names something the module does not define;
            ``check`` reports both errors as ``COMPILE08``.
    """
    ...


def public_contract(spec: RegenSpec, name: str) -> str:
    """The public contract of a unit: module docstring, signatures and docstrings, no bodies.

    Every expression other than a parameter, an annotation, a default value, a decorator,
    a base class or a docstring is replaced by ``...``; a class-level assignment keeps its
    targets and annotation and has ``...`` for its value. A name of ``public`` that a
    top-level assignment binds is shown as ``NAME = <value>`` when the value is a literal
    (``ast.literal_eval`` accepts it) and as ``NAME = ...`` otherwise, with its annotation;
    that value is contract because the name is declared public. A name has one stub or
    none: a name that is bound more than once is ``NAME = ...`` at its first binding, a
    type alias is shown as written, and a name that only an import or a statement inside
    ``if`` or ``try`` binds has no stub.

    Args:
        spec: The loaded spec.
        name: Dotted module name, or its unique suffix.

    Returns:
        str: Python source of the contract stubs.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import load_spec, make_sample_repo, public_contract

        with TemporaryDirectory() as tmp:
            spec = load_spec(make_sample_repo(Path(tmp) / "demo"))
            print(public_contract(spec, "core.calc"))
        ```
    """
    ...


def build_context(spec: RegenSpec, name: str) -> str:
    """The regeneration bundle of one unit, as Markdown.

    The bundle is everything a generator needs and nothing it must not copy: the
    architecture (allowed dependencies, conventions, open choices), the unit's purpose
    with its pace and the policy of that pace, its intent, the decisions behind it, the
    public contract without implementation bodies, the contracts of the modules it may
    import (``depends_on``), the source of its durable evaluations and the list of its
    consumers. Whether a regenerated file is accepted is decided by the rule ``accept/1``,
    `babregen.judge.accept`, and by nothing else.

    Args:
        spec: The loaded spec.
        name: Dotted module name, or its unique suffix.

    Returns:
        str: The Markdown bundle.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import build_context, load_spec, make_sample_repo

        with TemporaryDirectory() as tmp:
            spec = load_spec(make_sample_repo(Path(tmp) / "demo"))
            bundle = build_context(spec, "core.calc")
            print(bundle.splitlines()[0])
            print("def add(a: int, b: int) -> int:" in bundle, "return a + b" in bundle)
        ```
    """
    ...
```

## Contracts of dependencies

### is_literal (from babregen.scan)

```python
def is_literal(value: ast.expr) -> bool:
    """Whether ``ast.literal_eval`` accepts the expression."""
    ...
```

### public_names (from babregen.scan)

```python
def public_names(tree: ast.Module) -> list[str]:
    """The names a module offers: its literal ``__all__``, else its public definitions.

    ``__all__`` counts when its last top-level assignment is a list or tuple of strings.
    Without it the names are the top-level functions, classes and UPPER_CASE constants
    that do not begin with an underscore, in module order and once each.
    """
    ...
```

### babregen.spec

```python
PACES = ('fast', 'medium', 'slow')
CONSUMER_KINDS = ('code', 'test', 'doc', 'external')
DECISION_STATUSES = ('active', 'superseded', 'expired')
EVIDENCE_PREFIXES = ('file', 'commit', 'KB', 'url')


def similar(word: str, candidates: Iterable[str]) -> str | None:
    """The one candidate that is close to `word`, or None.

    The match is `difflib.get_close_matches` with a cutoff of 0.75; `word` itself is never
    its own suggestion, and the candidates are sorted first so that the result does not
    depend on their order.

    Args:
        word: The name that matched nothing.
        candidates: The valid names.

    Returns:
        str | None: The best match, or None when nothing is close enough.

    Examples:
        ```{python}
        from babregen.spec import similar

        print(similar("pase", ["pace", "public", "summary"]))
        print(similar("risk", ["pace", "public", "summary"]))
        ```
    """
    ...


def hint(suggestion: str | None) -> str:
    """The text that a message ends with when a similar name exists, else the empty string.

    Examples:
        ```{python}
        from babregen.spec import hint

        print(repr(hint("pace")), repr(hint(None)))
        ```
    """
    ...


class SpecError(ValueError):
    """A file under ``regen/`` is missing a field or holds a value outside its vocabulary.

    The message is the text the command line prints. `path` and `line` are the
    location of the error: the file, and the line when the error has one.

    Attributes:
        detail: The message without its location: what is wrong, without the file, the
            line and the suggestion. `str` of the error is the location, the detail and
            the suggestion put together.
        path: The file the error is about, or None.
        line: The 1-based line of the error, or None. An unknown key carries the line
            of the key, a TOML syntax error its line (from the error, or from its text
            on Python versions whose error has no ``lineno``).
        suggestion: A similar valid name (an unknown key, an unknown unit), or None.
            When there is one the message ends with ``; a similar name exists: 'X'``.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import SpecError, load_spec, make_sample_repo

        with TemporaryDirectory() as tmp:
            root = make_sample_repo(Path(tmp) / "demo")
            unit = root / "regen" / "units" / "core.calc.toml"
            unit.write_text(unit.read_text().replace('"fast"', '"warp"'))
            try:
                load_spec(root)
            except SpecError as exc:
                print(str(exc).replace(tmp, "<tmp>"))
                print(exc.path.name, exc.line)
        ```
    """

    def __init__(self, detail: str, *, path: Path | None=None, line: int | None=None, suggestion: str | None=None, located: bool=True) -> None:
        ...


@dataclass(frozen=True)
class IntentItem:
    """One intent item of a unit, in the three parts of Fowler, *Regenerative Software*, ch. 3.

    Attributes:
        id: Stable identifier, for example ``"LVL-1"``.
        scope: Where the requirement applies.
        invariant: What must remain true, independent of any implementation.
        reason: Why the invariant matters. Mandatory, because intent without a reason
            cannot be revisited honestly.
        evaluations: Names of test functions in the unit's evaluation files that check
            the invariant.
        decisions: Ids of decision records in ``regen/decisions/`` behind the invariant.

    Examples:
        ```{python}
        from babregen import IntentItem

        item = IntentItem(
            id="C-1",
            scope="add",
            invariant="add(a, b) == a + b",
            reason="Callers rely on plain arithmetic.",
            evaluations=("test_add",),
        )
        print(item.id, item.invariant, item.evaluations)
        ```
    """
    id: str
    scope: str
    invariant: str
    reason: str
    evaluations: tuple[str, ...] = ...
    decisions: tuple[str, ...] = ...


@dataclass(frozen=True)
class Consumer:
    """Something that depends on a unit and would notice its deletion.

    Attributes:
        ref: A repository-relative path, or for ``external`` a free text (written
            ``<repo>:<path>`` for a file of a downstream repository).
        kind: ``code``, ``test`` or ``doc`` (a file of this repository) or
            ``external`` (anything else: a downstream file, a scheduled run, a person).
            Only the first three are checked against the tree.
        note: What the consumer relies on.

    Examples:
        ```{python}
        from babregen import Consumer

        consumer = Consumer(ref="src/samplepkg/app/main.py", kind="code", note="sums values")
        print(consumer.ref, consumer.kind)
        ```
    """
    ref: str
    kind: str
    note: str = ...


@dataclass(frozen=True)
class Unit:
    """A regenerable unit: one module plus the knowledge needed to rebuild it.

    Attributes:
        name: Dotted module name, ``<package>.<stem of the record>`` (the stem
            ``__init__`` names the package itself; a dotted stem is a nested module),
            for example ``"samplepkg.core.calc"``.
        path: Repository-relative POSIX path of the implementation, derived from `name`
            and normalised: ``<source_dir>/<package>/<a>/<b>/__init__.py`` if that file
            exists (a package directory wins over a module of the same name), else
            ``<source_dir>/<package>/<a>/<b>.py``.
        summary: One-paragraph purpose of the unit.
        pace: ``fast``, ``medium`` or ``slow``, see ``[pace]`` in ``architecture.toml``.
            The loader does not check it: it is empty when the record declares none and
            holds the value as written when that is not a pace, and ``check`` reports both
            (``PACE01``, ``PACE02``).
        public: Public names the unit must define (its contract).
        depends_on: Modules of the package the unit may import.
        evaluations: Repository-relative paths of the durable evaluation files.
        unit_tests: Repository-relative paths of the implementation-coupled tests
            (the ephemeral layer, regenerated with the code).
        intent: The intent items.
        consumers: Known dependents.
        source: Path of the TOML file the unit was read from.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import load_spec, make_sample_repo

        with TemporaryDirectory() as tmp:
            spec = load_spec(make_sample_repo(Path(tmp) / "demo"))
            unit = spec.units["samplepkg.core.calc"]
            print(unit.name, unit.path, unit.pace, unit.public)
        ```
    """
    name: str
    path: str
    summary: str
    pace: str
    public: tuple[str, ...]
    depends_on: tuple[str, ...]
    evaluations: tuple[str, ...]
    unit_tests: tuple[str, ...]
    intent: tuple[IntentItem, ...]
    consumers: tuple[Consumer, ...]
    source: Path


@dataclass(frozen=True)
class Alternative:
    """A rejected option of a decision, kept because negative knowledge is the most fragile.

    Attributes:
        option: What was considered.
        rejected_because: Why it lost.

    Examples:
        ```{python}
        from babregen import Alternative

        alternative = Alternative(option="use floats", rejected_because="rounding surprises")
        print(alternative.option)
        ```
    """
    option: str
    rejected_because: str


@dataclass(frozen=True)
class Decision:
    """A provenance record: why the system has a particular shape.

    Attributes:
        id: File stem in ``regen/decisions/``.
        title: One line.
        date: When the decision was taken.
        status: ``active``, ``superseded`` or ``expired``.
        driver: What forced the decision (incident, requirement, measurement).
        decision: What was decided, and what it protects.
        approved_by: Who stands behind it.
        alternatives: Rejected options.
        evidence: References, each ``KB:<entry>``, ``commit:<sha>``, ``file:<path>`` or ``url:<url>``.
        assumes: Conditions the decision rests on. When one of them changes the record
            is suspect.
        review_after: Date after which `check` reports the record as due for review.
        source: Path of the TOML file.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import load_spec, make_sample_repo

        with TemporaryDirectory() as tmp:
            spec = load_spec(make_sample_repo(Path(tmp) / "demo"))
            decision = spec.decisions["why-add"]
            print(decision.id, decision.status, decision.date)
        ```
    """
    id: str
    title: str
    date: date
    status: str
    driver: str
    decision: str
    approved_by: str
    alternatives: tuple[Alternative, ...]
    evidence: tuple[str, ...]
    assumes: tuple[str, ...]
    review_after: date | None
    source: Path


@dataclass(frozen=True)
class Architecture:
    """The compilation target every regenerated module must fit into.

    Attributes:
        package: Top-level package name (``"samplepkg"``).
        source_dir: Repository-relative directory that holds the package, normalised
            (``"src/"`` is ``"src"``); never empty, absolute or outside the repository.
        allowed: For every subpackage (or top-level module) of the package, the
            subpackages it may import.
        pace_policy: For every pace, the verification a change at that pace needs.
        conventions: Rules every implementation follows (formatting, docstrings, ...).
        open_choices: Implementation choices deliberately left to the generator.
        decisions: Ids of provenance records behind the architecture itself.
        known_cycles: Accepted import cycles between subpackages, each a sorted pair.
            A cycle that is not listed fails the check (``COMPILE04``).
        scan_dirs: Directories whose Python files count as consumers.
        doc_globs: Glob patterns (relative to the root) of documents whose text counts
            as a consumer, for example ``"docs/**/*.qmd"``.
        source: Path of ``architecture.toml``.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import load_spec, make_sample_repo

        with TemporaryDirectory() as tmp:
            spec = load_spec(make_sample_repo(Path(tmp) / "demo"))
            arch = spec.architecture
            print(arch.package, arch.source_dir, arch.allowed["app"])
        ```
    """
    package: str
    source_dir: str
    allowed: dict[str, tuple[str, ...]]
    pace_policy: dict[str, str]
    conventions: tuple[str, ...]
    open_choices: tuple[str, ...]
    decisions: tuple[str, ...]
    known_cycles: tuple[tuple[str, str], ...]
    scan_dirs: tuple[str, ...]
    doc_globs: tuple[str, ...]
    source: Path


@dataclass
class RegenSpec:
    """Everything under ``regen/``: the architecture, the units and the decisions.

    Attributes:
        root: Repository root.
        architecture: The compilation target.
        units: Units by dotted module name.
        decisions: Decisions by id.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import load_spec, make_sample_repo

        with TemporaryDirectory() as tmp:
            spec = load_spec(make_sample_repo(Path(tmp) / "demo"))
            print(sorted(spec.units), sorted(spec.decisions))
        ```
    """
    root: Path
    architecture: Architecture
    units: dict[str, Unit] = ...
    decisions: dict[str, Decision] = ...


@dataclass(frozen=True)
class Field:
    """One field of a record kind: the unit of the schema of ``regen/``.

    `FIELDS` lists the fields of the three record kinds. The loaders, the error messages
    and the documentation all read this one description; no other list of keys, types,
    required keys or vocabularies exists.

    Attributes:
        key: The TOML key.
        kind: What the value is. ``text`` is a string, ``texts`` an array of strings,
            ``pairs`` an array of two-string arrays (loaded sorted), ``date`` a TOML date
            or an ISO date string, ``table`` a table whose keys are the `items`, ``tables``
            an array of tables whose fields are the `items`, and ``map`` a table with
            free keys whose values are arrays of strings.
        required: Whether the key must be present. A required ``text`` must also be
            non-empty unless `empty` is set; a required ``map`` must hold a key.
        prose: Whether a text (or each text of ``texts``) is a prose field: it is folded
            into one line, so it is for sentences and not for code or anything that needs its
            line breaks.
        choices: The vocabulary of a ``text``; empty when any string is allowed.
        default: The value of an absent ``text`` that has a vocabulary.
        empty: Whether the generic check of a required ``text`` (not blank after
            stripping) is skipped for this field. It only exempts the field from that
            check; a rule of the field itself may still refuse the empty string, as the
            normalisation of ``source_dir`` does (``source_dir = ""`` is an error).
        nonblank: Whether a ``text`` that is present, or each entry of ``texts``, must not
            be empty after stripping; the entries of a list of prose and the policies of
            ``[pace]`` are.
        items: The fields of a ``table`` or of each item of ``tables``.
        label: For ``tables``, the key of the item field that names an item in
            messages (``id``, ``ref`` or ``option``).
        unique: Whether the value of this field is unique among the items of its array.
        advised: A vocabulary that the loader does not enforce (the check reports a value
            outside it); the JSON Schema lists it as an ``enum``.
        doc: One sentence that says what the field is; the JSON Schema shows it as the
            ``description``.

    Examples:
        ```{python}
        from babregen.spec import FIELDS

        status = next(f for f in FIELDS["decision"] if f.key == "status")
        print(status.kind, status.choices, status.default)
        ```
    """
    key: str
    kind: str
    required: bool = ...
    prose: bool = ...
    choices: tuple[str, ...] = ...
    default: str | None = ...
    empty: bool = ...
    items: tuple[Field, ...] = ...
    label: str = ...
    unique: bool = ...
    advised: tuple[str, ...] = ...
    doc: str = ...
    nonblank: bool = ...


FIELDS: dict[str, tuple[Field, ...]] = ...


def skip_string(text: str, i: int) -> tuple[int, list[int]]:
    """The end of the TOML string that opens at `text[i]`, and its line-end backslashes.

    A basic string (``"``) honours escapes; a literal string (``'``) does not. Either is
    multi-line when it opens with three quotes, and then up to two more quotes before the
    closing three belong to the value. A single-line string ends at its closing quote or
    before the line break.

    Args:
        text: The TOML text.
        i: The offset of the opening quote.

    Returns:
        tuple[int, list[int]]: The offset after the string, and the offsets of the
            backslashes that end a line inside a multi-line basic string.

    Examples:
        ```{python}
        from babregen.spec import skip_string

        text = "a = ['x]', 1]  # [b]"
        end, backslashes = skip_string(text, 5)
        print(repr(text[5:end]), backslashes)
        ```
    """
    ...


def toml_tokens(text: str) -> Iterator[tuple[str, int, int]]:
    """Split TOML text into strings, comments, line breaks and single characters.

    This is the one scanner of the package that knows where a string or a comment is, so
    that a bracket, a ``#`` or a ``[`` inside a string never counts as TOML syntax.

    Args:
        text: The TOML text.

    Returns:
        Iterator[tuple[str, int, int]]: ``(kind, start, end)`` with `kind` one of ``"string"``,
            ``"comment"``, ``"newline"`` (a line feed outside a string) and ``"char"``
            (any other character but blanks).

    Examples:
        ```{python}
        from babregen.spec import toml_tokens

        text = 'a = ["x]", 1]  # [b]'
        print([text[s:e] for kind, s, e in toml_tokens(text) if kind != "char"])
        ```
    """
    ...


def has_line_break(value: str) -> bool:
    """Whether `value` holds a line break: a line feed or a carriage return.

    Other separators, U+2028 and U+0085 among them, are no line break for the folding rule.

    Examples:
        ```{python}
        from babregen.spec import has_line_break

        print(has_line_break("one line"), has_line_break("two" + chr(10) + "lines"))
        ```
    """
    ...


def fold(value: str) -> str:
    """The folded value of a prose string: stripped, every line break one space.

    Each line break (CRLF, a lone CR or LF) with the blanks and tabs around it becomes one
    space; all other whitespace is kept. U+2028 and U+0085 are no line break for this rule.

    Args:
        value: The prose as loaded from TOML.

    Returns:
        str: The one-line paragraph.

    Raises:
        ValueError: If the stripped value holds a blank line; a prose field is one
            paragraph.

    Examples:
        ```{python}
        from babregen.spec import fold

        print(repr(fold("  Adds  numbers," + chr(10) + "   and sums them. ")))
        ```
    """
    ...


def locate(path: Path | str, key: str, value: str | None=None, top_level: bool=False) -> int | None:
    """Find the line of a TOML key such as ``id = "C-1"``, or of a table header, in a file.

    ``tomllib`` keeps no positions, so this is a line-oriented text search. It looks for
    a line that holds the key, an equals sign and the quoted value, for example
    ``module = "core"``. The key may be bare or quoted. Without `value` any line with
    the key matches, and so does the header ``[key]`` or ``[[key]]`` of a table of that
    name. A key that appears on several lines is ambiguous, so the search
    then returns None rather than a possibly wrong line. With `top_level` only the lines
    before the first table header (``[x]`` or ``[[x]]``) are searched, so a unit-level key
    such as ``evaluations`` is not confused with the same key of an ``[[intent]]`` item.

    Args:
        path: The TOML file.
        key: The key, for example ``"id"`` or ``"summary"``, or a table name.
        value: The string value, without quotes. None matches the key alone.
        top_level: Search only the part of the file before the first table header.

    Returns:
        int | None: The 1-based line number, or None if the file cannot be read, the
            line is missing or it is not unique.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import make_sample_repo
        from babregen.spec import locate

        with TemporaryDirectory() as tmp:
            root = make_sample_repo(Path(tmp) / "demo")
            unit = root / "regen" / "units" / "core.calc.toml"
            print(locate(unit, "summary", "Adds numbers."))
            print(locate(unit, "summary", "No such summary."))
            print(locate(unit, "evaluations"), locate(unit, "evaluations", top_level=True))
            print(locate(unit, "consumers"))
        ```
    """
    ...


def locate_name(path: Path | str, key: str, name: str, item_id: str | None=None) -> int | None:
    """Find the line of a name inside the array that holds it.

    A finding about a name in ``evaluations = [...]`` is more useful at the line of that
    name than at the line of the key, when the array stands on several lines. The search
    is over the array of `key` at the top of the file (no `item_id`) or in the
    ``[[intent]]`` item whose ``id`` is `item_id`. A name that is not found in the array
    (an escaped one, say) gives the line of the key.

    Args:
        path: The TOML file.
        key: The key of the array, for example ``"evaluations"`` or ``"decisions"``.
        name: The string to find, without quotes.
        item_id: The id of the intent item, or None for the top of the file.

    Returns:
        int | None: The 1-based line, or None if the file cannot be read, the item or the
            key does not exist or the key is not unique in its scope.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import make_sample_repo
        from babregen.spec import locate_name

        with TemporaryDirectory() as tmp:
            root = make_sample_repo(Path(tmp) / "demo")
            unit = root / "regen" / "units" / "core.calc.toml"
            print(locate_name(unit, "evaluations", "test_add", item_id="C-1"))
            print(locate_name(unit, "public", "add"))
        ```
    """
    ...


def find_repo_root(start: Path | str | None=None) -> Path:
    """Walk up from `start` to the first directory that holds ``regen/architecture.toml``.

    Args:
        start: Directory to start from. Defaults to the current working directory.

    Returns:
        Path: The repository root.

    Raises:
        FileNotFoundError: If no parent directory holds ``regen/architecture.toml``.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import find_repo_root, make_sample_repo

        with TemporaryDirectory() as tmp:
            root = make_sample_repo(Path(tmp) / "demo")
            print(find_repo_root(root / "src" / "samplepkg").name)
        ```
    """
    ...


def load_architecture(path: Path) -> Architecture:
    """Read ``regen/architecture.toml``.

    Args:
        path: Path of the file.

    Returns:
        Architecture: The parsed compilation target.

    Raises:
        SpecError: If a required field is missing, a key of the schema is unknown or a
            key of ``[pace]`` is not a pace.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import make_sample_repo
        from babregen.spec import load_architecture

        with TemporaryDirectory() as tmp:
            root = make_sample_repo(Path(tmp) / "demo")
            arch = load_architecture(root / "regen" / "architecture.toml")
            print(arch.package, sorted(arch.allowed))
        ```
    """
    ...


def module_path(root: Path, source_dir: str, package: str, name: str) -> str:
    """The repository-relative path of the module of a unit, derived from its name.

    That is ``<source_dir>/<a>/<b>/__init__.py`` if that file exists below `root`, else
    ``<source_dir>/<a>/<b>.py`` for the name ``<a>.<b>``, which starts with `package`; the
    package itself is its ``__init__.py``. A package directory therefore wins over a
    module of the same name. The path is POSIX, normalised (``source_dir`` ``"src/"`` and
    ``"./src"`` are ``src``; ``"."`` adds nothing) and never starts with ``./``. The file
    need not exist: the check reports a unit whose module is missing.

    Args:
        root: The repository root, where a package directory is looked for.
        source_dir: The ``source_dir`` of the architecture.
        package: The top-level package.
        name: The dotted module name, which starts with `package`.

    Returns:
        str: The repository-relative POSIX path.

    Raises:
        SpecError: If `source_dir` is empty, absolute or leaves the repository.

    Examples:
        ```{python}
        from pathlib import Path

        from babregen.spec import module_path

        print(module_path(Path("."), "src/", "pkg", "pkg.core.calc"))
        ```
    """
    ...


def load_unit(path: Path, architecture: Architecture) -> Unit:
    """Read one ``regen/units/<stem>.toml`` file.

    The unit is named ``<package>.<stem>`` after the architecture's package (the stem
    ``__init__`` names the package itself), and its module path is derived from that
    name; the record holds neither. A dotted stem is a nested module (``core.sub.mod.toml``
    is ``<package>.core.sub.mod``), so a module outside ``<source_dir>/<package>/`` cannot
    be a unit.

    Args:
        path: Path of the file.
        architecture: The architecture the unit belongs to.

    Returns:
        Unit: The parsed unit.

    Raises:
        SpecError: If a required field is missing, a value has the wrong type, a key of
            the schema is unknown, a consumer kind is unknown, an intent id repeats or
            the stem is not a dotted module name (a part that is not an identifier, or
            ``__init__`` as a part: the record of a package is ``<package dir>.toml``).
            A missing or unknown ``pace`` is no error here: ``check`` reports it.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import make_sample_repo
        from babregen.spec import load_architecture, load_unit

        with TemporaryDirectory() as tmp:
            root = make_sample_repo(Path(tmp) / "demo")
            arch = load_architecture(root / "regen" / "architecture.toml")
            unit = load_unit(root / "regen" / "units" / "core.calc.toml", arch)
            print(unit.name, unit.path, [item.id for item in unit.intent])
        ```
    """
    ...


def load_decision(path: Path) -> Decision:
    """Read one ``regen/decisions/<id>.toml`` provenance record.

    Args:
        path: Path of the file. Its stem is the decision id.

    Returns:
        Decision: The parsed record.

    Raises:
        SpecError: If a required field is missing, a key of the schema is unknown, a
            date is malformed or a vocabulary value is unknown.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import make_sample_repo
        from babregen.spec import load_decision

        with TemporaryDirectory() as tmp:
            root = make_sample_repo(Path(tmp) / "demo")
            decision = load_decision(root / "regen" / "decisions" / "why-add.toml")
            print(decision.id, decision.title)
        ```
    """
    ...


def load_spec(root: Path | str) -> RegenSpec:
    """Read the whole ``regen/`` tree below `root`.

    Args:
        root: Repository root (the directory that holds ``regen/``).

    Returns:
        RegenSpec: Architecture, units and decisions.

    Raises:
        SpecError: If any file is malformed or holds a key outside the schema.
        FileNotFoundError: If ``regen/architecture.toml`` does not exist.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import load_spec, make_sample_repo

        with TemporaryDirectory() as tmp:
            spec = load_spec(make_sample_repo(Path(tmp) / "demo"))
            print(len(spec.units), "unit,", len(spec.decisions), "decision")
        ```
    """
    ...


def toml_string(value: str) -> str:
    """The TOML basic string for `value`; the one string writer of the package.

    Args:
        value: Any string.

    Returns:
        str: The string in double quotes with every escape that TOML needs.

    Examples:
        ```{python}
        from babregen.spec import toml_string

        print(toml_string('say "hi"' + chr(10)))
        ```
    """
    ...


def resolve_unit(spec: RegenSpec, name: str) -> Unit:
    """Find a unit by its dotted name or by a unique suffix of it.

    Args:
        spec: The loaded spec.
        name: Dotted module name (``"samplepkg.core.calc"``), or a suffix that
            identifies exactly one unit (``"core.calc"``, ``"calc"``).

    Returns:
        Unit: The matching unit.

    Raises:
        SpecError: If `name` matches no unit or more than one.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import SpecError, load_spec, make_sample_repo, resolve_unit

        with TemporaryDirectory() as tmp:
            spec = load_spec(make_sample_repo(Path(tmp) / "demo"))
            print(resolve_unit(spec, "core.calc").name)
            try:
                resolve_unit(spec, "nope")
            except SpecError as exc:
                print("SpecError:", exc)
        ```
    """
    ...
```

## Durable evaluations

`tests/test_regen_eval_context.py`

```python
# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of the unit babregen.context (regen/units/context.toml).

They bind to the public contract of the unit only (`build_context`, `public_contract`)
and build every repository with `babregen.make_sample_repo`: the bundle carries no
body text of the unit's module, its bytes are pinned, its sections come in a fixed
order, it copies the evaluation files and nothing else from the tree, and an unknown
unit yields no bundle.
"""

from __future__ import annotations

import ast
import dataclasses
import hashlib
import re
from pathlib import Path

import pytest

from babregen import load_spec, make_sample_repo
from babregen.context import build_context, dependency_stubs, public_contract
from babregen.spec import SpecError

pytestmark = pytest.mark.regen

UNIT = "samplepkg.core.calc"
RECORD = "regen/units/core.calc.toml"
FENCE = "`" * 3

# The bundle of the unmodified sample repository, byte for byte. Archived runs record
# the SHA-256 of their bundle, so this text and its hash are a stability contract.
SAMPLE_BUNDLE = "\n".join(
    [
        "# Regeneration bundle: samplepkg.core.calc",
        "",
        (
            "Write `src/samplepkg/core/calc.py` from scratch. You do not get the "
            "current implementation. Keep every public name and signature of the "
            "contract below, satisfy every intent item, and import nothing outside "
            "`depends_on`."
        ),
        "",
        "## Purpose",
        "",
        "Adds numbers.",
        "",
        "Pace: fast (evals).",
        "",
        "## Architecture (compilation target)",
        "",
        "- `core` may import from: nothing inside the package",
        "- this unit may import: nothing inside the package",
        "- convention: be nice",
        "- open choice: helper names",
        "",
        "## Intent",
        "",
        "### C-1",
        "",
        "- scope: add",
        "- invariant: add(a, b) == a + b",
        "- reason: arithmetic",
        "- checked by: test_add",
        "",
        "## Provenance",
        "",
        "### why-add: Addition is needed",
        "",
        "- status: active, date 2026-01-01, approved by tester",
        "- driver: a user asked",
        "- decision: provide add",
        "- evidence: file:src/samplepkg/core/calc.py",
        "- assumes: integers only",
        "",
        "## Public contract (signatures and docstrings, no bodies)",
        "",
        f"{FENCE}python",
        '"""Calculator."""',
        "",
        "",
        "def add(a: int, b: int) -> int:",
        '    """Add two numbers."""',
        "    ...",
        FENCE,
        "",
        "## Durable evaluations",
        "",
        "`tests/test_regen_eval_calc.py`",
        "",
        f"{FENCE}python",
        "import pytest",
        "",
        "from samplepkg.core.calc import add",
        "",
        "pytestmark = pytest.mark.regen",
        "",
        "",
        "def test_add():",
        "    assert add(2, 3) == 5",
        FENCE,
        "",
        "## Consumers (must keep working)",
        "",
        "- `src/samplepkg/app/main.py` (code): sums values with add",
        "- `docs/guide.qmd` (doc): teaches add",
    ]
)
SAMPLE_BUNDLE += "\n"
SAMPLE_SHA256 = "321ed6accb41cec1a1d5a5212d76e4238d591498dea4d22d9e00760344747478"

# A module with a body in every place a body can hide. Every string that must stay
# out of the bundle contains SECRET.
RICH_MODULE = '''"""Calculator.

Adds numbers.
"""

import functools

_TABLE = "SECRET-CONSTANT"


@functools.cache
def add(a: int, b: int = 0, *, scale: float = 1.0) -> int:
    """Add two numbers.

    Args:
        a: First.
        b: Second.
    """

    def inner():
        return "SECRET-NESTED"

    return a + b + len("SECRET-BODY")


async def fetch(n: int) -> int:
    """Fetch."""
    return n + len("SECRET-ASYNC")


class Counter:
    """Counts."""

    start: int = 0
    step = 1
    print("SECRET-CLASS-STATEMENT")

    class Meta:
        tag = "SECRET-NESTED-CLASS"

    if True:
        flag = "SECRET-CLASS-IF"

    def __init__(self, n: int = 0) -> None:
        self.n = n or len("SECRET-INIT")

    def __len__(self) -> int:
        return len("SECRET-DUNDER")

    def bump(self) -> int:
        """Bump."""
        self.n += len("SECRET-METHOD")
        return self.n

    def _private(self) -> str:
        """SECRET-PRIVATE-DOC"""
        return "SECRET-PRIVATE"

    "SECRET-LATE-STRING"


class Empty:
    def _only_private(self):
        return "SECRET-EMPTY"


def _helper() -> str:
    """SECRET-HELPER-DOC"""
    return "SECRET-HELPER"


if True:

    def late() -> str:
        return "SECRET-TOP-IF"
'''
RICH_CONTRACT = '''"""Calculator.

Adds numbers.
"""


@functools.cache
def add(a: int, b: int=0, *, scale: float=1.0) -> int:
    """Add two numbers.

    Args:
        a: First.
        b: Second.
    """
    ...


async def fetch(n: int) -> int:
    """Fetch."""
    ...


class Counter:
    """Counts."""
    start: int = ...
    step = ...

    def __init__(self, n: int=0) -> None:
        ...

    def __len__(self) -> int:
        ...

    def bump(self) -> int:
        """Bump."""
        ...


class Empty:
    ...
'''


@pytest.fixture
def root(tmp_path: Path) -> Path:
    return make_sample_repo(tmp_path / "repo")


def put(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def swap(root: Path, rel: str, old: str, new: str) -> None:
    path = root / rel
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new), encoding="utf-8")


def rich(root: Path) -> None:
    put(root, "src/samplepkg/core/calc.py", RICH_MODULE)
    swap(
        root,
        RECORD,
        'public = ["add"]',
        'public = ["add", "fetch", "Counter", "Empty"]',
    )


def test_no_body_text_of_the_module_reaches_the_bundle(root: Path):
    """CTX-1: only the module docstring and the public signatures and docstrings."""
    rich(root)
    spec = load_spec(root)
    contract = public_contract(spec, UNIT)
    bundle = build_context(spec, UNIT)
    assert "SECRET" not in contract
    assert "SECRET" not in bundle
    assert contract in bundle
    for kept in (
        '"""Calculator.',
        "def add(a: int, b: int=0, *, scale: float=1.0) -> int:",
        "Args:",
        "async def fetch(n: int) -> int:",
        "start: int = ...",
        "def __init__(self, n: int=0) -> None:",
        "def __len__(self) -> int:",
        "def bump(self) -> int:",
        '"""Bump."""',
        "class Empty:",
    ):
        assert kept in contract, kept
    ast.parse(contract)  # the contract is valid Python


# A module that holds an expression with recognisable text in every place but the
# signature: a class body, the module level, a nested definition. Whatever reaches the
# bundle through a place that the stub printer copies as it is would show SECRET.
LEAKY_MODULE = '''"""Calculator."""

import functools

REGISTRY = {}
REGISTRY["a"] = len("SECRET-MODULE-STATEMENT")
_TABLE = {"SECRET-MODULE-DICT": 1}
print("SECRET-MODULE-CALL")

if True:
    LATE = "SECRET-MODULE-IF"


def tag(label):
    return lambda f: f


@tag("DECORATOR-KEPT")
@functools.cache
def add(a: int, b: "int" = len("DEFAULT-KEPT"), *, scale: float = 1.0) -> int:
    """Add two numbers."""

    class Local:
        value = "SECRET-LOCAL-CLASS"

    def inner(x=len("SECRET-INNER-DEFAULT")):
        return lambda: "SECRET-LAMBDA"

    return a + b + len("SECRET-BODY")


class Box(dict):
    """A box."""

    limit = len("SECRET-CLASS-CALL")
    table: dict[str, int] = {"SECRET-CLASS-DICT": 1}
    first = second = "SECRET-CLASS-CHAIN"
    bare: int
    registry["SECRET-CLASS-KEY"] = "SECRET-CLASS-SUBSCRIPT"
    self.value = "SECRET-CLASS-ATTRIBUTE"
    x, y = ("SECRET-CLASS-TUPLE", 1)
    total += len("SECRET-CLASS-AUGMENTED")
    print("SECRET-CLASS-STATEMENT")
    42

    class Meta:
        tag = "SECRET-NESTED-CLASS"

    def method(self, n: int = len("DEFAULT-KEPT")) -> int:
        """Method."""

        def deeper():
            return "SECRET-NESTED-FUNCTION"

        return n

    @staticmethod
    @tag("DECORATOR-KEPT")
    def make() -> "Box":
        return Box()
'''


def test_no_expression_outside_the_signature_reaches_the_bundle(root: Path):
    """CTX-1: an expression survives only in the signature (parameters, annotations,
    default values, decorators, base classes) and in a docstring; every other
    expression of the stub, a class-level value included, is `...`."""
    put(root, "src/samplepkg/core/calc.py", LEAKY_MODULE)
    swap(root, RECORD, 'public = ["add"]', 'public = ["add", "Box"]')
    spec = load_spec(root)
    contract = public_contract(spec, UNIT)
    bundle = build_context(spec, UNIT)
    assert "SECRET" not in contract
    assert "SECRET" not in bundle
    assert contract in bundle
    for kept in (
        '"""Calculator."""',
        "@tag('DECORATOR-KEPT')",
        "@functools.cache",
        "def add(a: int, b: 'int'=len('DEFAULT-KEPT'), *, scale: float=1.0) -> int:",
        '"""Add two numbers."""',
        "class Box(dict):",
        '"""A box."""',
        "def method(self, n: int=len('DEFAULT-KEPT')) -> int:",
        '"""Method."""',
        "@staticmethod",
        "def make() -> 'Box':",
    ):
        assert kept in contract, kept
    # A class-level assignment keeps its targets and its annotation, and its value is `...`.
    for stub in (
        "    limit = ...",
        "    table: dict[str, int] = ...",
        "    first = second = ...",
        "    bare: int\n",
    ):
        assert stub in contract, stub
    assert contract.count("DECORATOR-KEPT") == 2
    assert contract.count("DEFAULT-KEPT") == 2
    ast.parse(contract)  # the contract is valid Python


def test_the_contract_of_a_rich_module_is_pinned(root: Path):
    """CTX-1, CTX-2: the stubs are rendered the same way, byte for byte."""
    rich(root)
    assert public_contract(load_spec(root), UNIT) == RICH_CONTRACT


# Public names bound by assignment, among a public class whose class-level values are
# literals too. SECRET marks what must stay out: the values that are not literals, the
# names that are not public and the class-level values.
ASSIGNED_MODULE = '''"""Settings."""

LIMIT = 3
RULE: str = "accept/1"
ERRORS = (ValueError, KeyError)
TABLE: dict[str, tuple[int, ...]] = {"a": (1, 2), "b": ()}
NEGATIVE = -1.5
NOTHING = None
COMPUTED = len("SECRET-COMPUTED")
ANNOTATED: int = len("SECRET-ANNOTATED")
LABEL = f"SECRET-{LIMIT}"
SQUARES = [n * n for n in range(len("SECRET-COMPREHENSION"))]
BARE: int
PAIR = _HIDDEN = "paired"
_PRIVATE = "SECRET-PRIVATE"
UNLISTED = "SECRET-UNLISTED"


def add(a: int, b: int) -> int:
    """Add."""
    return a + b


LATE = "late"


class Box:
    """A box."""

    size = 3
    name: str = "SECRET-CLASS-LITERAL"
'''
ASSIGNED_CONTRACT = '''"""Settings."""


LIMIT = 3
RULE: str = 'accept/1'
ERRORS = ...
TABLE: dict[str, tuple[int, ...]] = {'a': (1, 2), 'b': ()}
NEGATIVE = -1.5
NOTHING = None
COMPUTED = ...
ANNOTATED: int = ...
LABEL = ...
SQUARES = ...
BARE: int
PAIR = 'paired'


def add(a: int, b: int) -> int:
    """Add."""
    ...


LATE = 'late'


class Box:
    """A box."""
    size = ...
    name: str = ...
'''
ASSIGNED_PUBLIC = [
    "LIMIT",
    "RULE",
    "ERRORS",
    "TABLE",
    "NEGATIVE",
    "NOTHING",
    "COMPUTED",
    "ANNOTATED",
    "LABEL",
    "SQUARES",
    "BARE",
    "PAIR",
    "add",
    "LATE",
    "Box",
]


def assigned(root: Path) -> None:
    put(root, "src/samplepkg/core/calc.py", ASSIGNED_MODULE)
    names = ", ".join(f'"{n}"' for n in ASSIGNED_PUBLIC)
    swap(root, RECORD, 'public = ["add"]', f"public = [{names}]")


def test_a_public_name_bound_by_assignment_is_in_the_contract(root: Path):
    """CTX-7: `NAME = <literal>` or `NAME = ...`, annotation kept; CTX-1 stays: no
    other value of the module, and no class-level value, however literal."""
    assigned(root)
    spec = load_spec(root)
    contract = public_contract(spec, UNIT)
    bundle = build_context(spec, UNIT)
    assert "SECRET" not in contract and "SECRET" not in bundle
    assert contract in bundle
    for stub in (
        "\nLIMIT = 3\n",
        "\nRULE: str = 'accept/1'\n",
        "\nERRORS = ...\n",
        "\nTABLE: dict[str, tuple[int, ...]] = {'a': (1, 2), 'b': ()}\n",
        "\nNEGATIVE = -1.5\n",
        "\nNOTHING = None\n",
        "\nCOMPUTED = ...\n",
        "\nANNOTATED: int = ...\n",
        "\nBARE: int\n",
        "\nPAIR = 'paired'\n",
    ):
        assert stub in contract, stub
    for absent in ("_PRIVATE", "_HIDDEN", "UNLISTED"):
        assert absent not in contract, absent
    # The class-level value of a public class is `...` even when it is a literal.
    assert "    size = ...\n" in contract and "size = 3" not in contract
    ast.parse(contract)


def test_the_contract_of_public_assigned_names_is_pinned(root: Path):
    """CTX-7, CTX-2: the order and the bytes of the stubs of assigned names: assignments
    that follow each other are one block, every def and class is set off by two blank
    lines."""
    assigned(root)
    assert public_contract(load_spec(root), UNIT) == ASSIGNED_CONTRACT


# A public name that is bound more than once, by a def, or by an alias, in every spelling:
# each has exactly one stub in the contract. A binding inside `if` or `try` and an import
# have none.
REBOUND_MODULE = """import os
from os import sep as SEP

type Alias = int | str
type Generic[T] = list[T]
Aug = 1
Aug += 2
M = 1
M = os.getcwd()
Pair: int = 1
Pair = 2
A = B = 1
A = 2
Once = 3
if True:
    COND = 5
try:
    TR = 6
except ImportError:
    TR = 7


def f(x):
    return x


f = staticmethod(f)
"""
REBOUND_PUBLIC = ["Alias", "Generic", "SEP", "Aug", "M", "Pair", "A", "B", "Once"]
REBOUND_PUBLIC += ["COND", "TR", "f"]
REBOUND_CONTRACT = """type Alias = int | str
type Generic[T] = list[T]
Aug = ...
M = ...
Pair = ...
A = B = ...
Once = 3


def f(x):
    ...
"""


def test_a_public_name_has_exactly_one_stub_or_none(root: Path):
    """CTX-7: a name bound more than once at the top level is `NAME = ...`, once, at its
    first binding; an alias is shown as written; a def keeps its own stub and a later
    assignment of its name has none; an import and a binding inside `if` or `try` have no
    stub."""
    put(root, "src/samplepkg/core/calc.py", REBOUND_MODULE)
    names = ", ".join(f'"{n}"' for n in REBOUND_PUBLIC)
    swap(root, RECORD, 'public = ["add"]', f"public = [{names}]")
    assert public_contract(load_spec(root), UNIT) == REBOUND_CONTRACT


def test_a_class_assignment_with_a_target_that_is_no_name_is_dropped(root: Path):
    """CTX-1: `a, b = 1, 2`, `self.x = 1`, `d[k] = 1` and a chain that has one such target
    are dropped with their values; a chain of names stays, with `...`."""
    put(
        root,
        "src/samplepkg/core/calc.py",
        "class C:\n    a, b = 1, 2\n    d[1] = 2\n    p = q = 3\n    r = s.t = 4\n"
        "    z: int = 5\n",
    )
    swap(root, RECORD, 'public = ["add"]', 'public = ["C"]')
    assert public_contract(load_spec(root), UNIT) == (
        "class C:\n    p = q = ...\n    z: int = ...\n"
    )


# The dependencies of the unit, one for each way an entry of `depends_on` is resolved. The
# bodies, the class-level value and the names that no rule shows carry SECRET.
DEPENDENCIES = {
    # a module that is a unit: its `public`, not its `__all__`
    "src/samplepkg/core/rules.py": """\"\"\"Rules.\"\"\"

__all__ = ["check", "other"]

LIMIT = 3
SECRET_TABLE = {"SECRET-RULES-TABLE": 1}


def check(value: int, limit: int = LIMIT) -> bool:
    \"\"\"Whether the value is within the limit.\"\"\"
    return value <= len("SECRET-RULES-BODY")


def other() -> None:
    \"\"\"Not public.\"\"\"


def _helper() -> str:
    return "SECRET-RULES-HELPER"
""",
    # a package without a unit: its `__all__`; an imported name has no stub
    "src/samplepkg/core/names/__init__.py": """\"\"\"Names.\"\"\"

from samplepkg.core.rules import check

__all__ = ["Name", "make", "MISSING", "check"]

MISSING = object()


class Name:
    \"\"\"A name.\"\"\"

    label = len("SECRET-NAMES-CLASS")

    def __init__(self, text: str) -> None:
        self.text = text or "SECRET-NAMES-INIT"


def make(text: str = "x") -> Name:
    \"\"\"Make a name.\"\"\"
    return Name(text)


def extra() -> int:
    \"\"\"Not in __all__.\"\"\"
    return 1
""",
    # a module without `__all__`: its public functions and classes, no assignment
    "src/samplepkg/core/plain.py": """\"\"\"Plain.\"\"\"

CONST = 1
lower = 2
_PRIVATE = "SECRET-PLAIN-PRIVATE"


def fn(a, b=2):
    \"\"\"Fn.\"\"\"
    return a + b


class Klass:
    \"\"\"Klass.\"\"\"

    def run(self) -> None:
        \"\"\"Run.\"\"\"


def _hidden():
    return "SECRET-PLAIN-HIDDEN"
""",
    # entries of the form module.name
    "src/samplepkg/core/several.py": """\"\"\"Several.\"\"\"


def pick(items: list[int], index: int = 0) -> int:
    \"\"\"Pick one.\"\"\"
    return items[index] + len("SECRET-SEVERAL-BODY")


def leave() -> None:
    \"\"\"Not asked for.\"\"\"
""",
    "regen/units/core.rules.toml": """summary = "Rules."
pace = "fast"
public = ["check", "LIMIT"]

[[intent]]
id = "R-1"
scope = "check"
invariant = "check(v) is v <= LIMIT"
reason = "limit"
evaluations = ["test_rules"]
""",
}
ENTRIES = [
    "samplepkg.core.rules",
    "samplepkg.core.names",
    "samplepkg.core.plain",
    "samplepkg.core.several.pick",
    "samplepkg.core.rules.LIMIT",
]
DEPENDENCY_SECTION = f"""## Contracts of dependencies

### samplepkg.core.rules

{FENCE}python
LIMIT = 3


def check(value: int, limit: int=LIMIT) -> bool:
    \"\"\"Whether the value is within the limit.\"\"\"
    ...
{FENCE}

### samplepkg.core.names

{FENCE}python
MISSING = ...


class Name:
    \"\"\"A name.\"\"\"
    label = ...

    def __init__(self, text: str) -> None:
        ...


def make(text: str='x') -> Name:
    \"\"\"Make a name.\"\"\"
    ...
{FENCE}

### samplepkg.core.plain

{FENCE}python
CONST = 1


def fn(a, b=2):
    \"\"\"Fn.\"\"\"
    ...


class Klass:
    \"\"\"Klass.\"\"\"

    def run(self) -> None:
        \"\"\"Run.\"\"\"
        ...
{FENCE}

### pick (from samplepkg.core.several)

{FENCE}python
def pick(items: list[int], index: int=0) -> int:
    \"\"\"Pick one.\"\"\"
    ...
{FENCE}

### LIMIT (from samplepkg.core.rules)

{FENCE}python
LIMIT = 3
{FENCE}

"""


def set_entries(root: Path, entries: list[str]) -> None:
    """Write the `depends_on` of the unit."""
    path = root / RECORD
    listed = ", ".join(f'"{e}"' for e in entries)
    path.write_text(
        re.sub(
            r"depends_on = \[[^\]]*\]",
            f"depends_on = [{listed}]",
            path.read_text(encoding="utf-8"),
        ),
        encoding="utf-8",
    )


def depend(root: Path, entries: list[str]) -> None:
    for rel, text in DEPENDENCIES.items():
        put(root, rel, text)
    set_entries(root, entries)


def test_the_bundle_carries_the_contracts_of_its_dependencies(root: Path):
    """CTX-8: the stubs of what the unit may import, by the rules of CTX-1 and CTX-7."""
    depend(root, ENTRIES)
    bundle = build_context(load_spec(root), UNIT)
    assert "SECRET" not in bundle
    section = bundle.split("## Contracts of dependencies\n")[1].split(
        "## Durable evaluations"
    )[0]
    # The unit: its `public`. The package: its `__all__`. The plain module: its public
    # functions and classes. module.name: that one name.
    assert "def check(value: int, limit: int=LIMIT) -> bool:" in section
    assert "LIMIT = 3" in section
    assert "def other" not in section and "_helper" not in section
    assert "class Name:" in section and "def make(text: str='x') -> Name:" in section
    assert "MISSING = ..." in section and "label = ..." in section
    assert "def extra" not in section and "check(" in section  # only the unit's
    assert section.count("def check(") == 1  # the import in names has no stub
    assert "def fn(a, b=2):" in section and "class Klass:" in section
    # A module without `__all__` shows its public constants as `public` does for new-unit.
    assert (
        "CONST = 1" in section and "_PRIVATE" not in section and "lower" not in section
    )
    assert "def pick(items: list[int], index: int=0) -> int:" in section
    assert "def leave" not in section
    assert '"""Rules."""' not in bundle.split("## Contracts")[1]  # no module docstring
    # Where the entries come in the record, they come in the bundle, one subsection each.
    headings = [line for line in section.splitlines() if line.startswith("### ")]
    assert headings == [
        "### samplepkg.core.rules",
        "### samplepkg.core.names",
        "### samplepkg.core.plain",
        "### pick (from samplepkg.core.several)",
        "### LIMIT (from samplepkg.core.rules)",
    ]
    # The public contract of the unit itself is still above.
    assert bundle.index("## Public contract") < bundle.index(
        "## Contracts of dependencies"
    )
    assert bundle.index("## Contracts of dependencies") < bundle.index(
        "## Durable evaluations"
    )


def test_the_section_of_the_dependencies_is_pinned(root: Path):
    """CTX-8, CTX-3, CTX-2: the bytes and the place of the section; none without
    `depends_on`, as the pinned sample bundle shows."""
    depend(root, ENTRIES)
    bundle = build_context(load_spec(root), UNIT)
    assert (
        f"{FENCE}\n\n{DEPENDENCY_SECTION}## Durable evaluations\n\n" in bundle
    ), bundle
    headings = [line for line in bundle.splitlines() if line.startswith(("# ", "## "))]
    assert headings == [
        "# Regeneration bundle: samplepkg.core.calc",
        "## Purpose",
        "## Architecture (compilation target)",
        "## Intent",
        "## Provenance",
        "## Public contract (signatures and docstrings, no bodies)",
        "## Contracts of dependencies",
        "## Durable evaluations",
        "## Consumers (must keep working)",
    ]
    # The same bytes again, from another place; and a unit without entries has no section.
    assert build_context(load_spec(root), UNIT) == bundle
    assert "Contracts of dependencies" not in SAMPLE_BUNDLE
    assert "Contracts of dependencies" not in build_context(
        load_spec(make_sample_repo(root.parent / "plain")), UNIT
    )


def test_dependency_stubs_gives_the_stubs_of_one_entry(root: Path):
    """CTX-8: `dependency_stubs` is the section's source: the stubs of one entry, each
    flagged as an assignment or not."""
    depend(root, ENTRIES)
    spec = load_spec(root)
    assert dependency_stubs(spec, "samplepkg.core.rules.LIMIT") == [("LIMIT = 3", True)]
    stubs = dependency_stubs(spec, "samplepkg.core.rules")
    assert [assigned for _, assigned in stubs] == [True, False]
    assert stubs[1][0].startswith("def check(value: int, limit: int=LIMIT) -> bool:")
    with pytest.raises(SpecError):
        dependency_stubs(spec, "samplepkg.core.rules.missing")


def test_an_entry_named_twice_is_printed_once_at_its_first_place(root: Path):
    """CTX-8: the same string twice in `depends_on` gives one subsection; `rules` and
    `rules.LIMIT` are different entries."""
    depend(
        root, ["samplepkg.core.rules", "samplepkg.core.names", "samplepkg.core.rules"]
    )
    bundle = build_context(load_spec(root), UNIT)
    headings = [
        line for line in bundle.splitlines() if line.startswith("### samplepkg")
    ]
    assert headings == ["### samplepkg.core.rules", "### samplepkg.core.names"]
    depend(root, ["samplepkg.core.rules", "samplepkg.core.rules.LIMIT"])
    bundle = build_context(load_spec(root), UNIT)
    headings = [line for line in bundle.splitlines() if line.startswith("### ")]
    assert headings[-2:] == [
        "### samplepkg.core.rules",
        "### LIMIT (from samplepkg.core.rules)",
    ]


def test_the_line_of_imports_names_modules_and_names_apart(root: Path):
    """CTX-8: a module of the entries is its dotted name, the definitions of one module
    are one item `from <module>: <names>` at the place of the first; the items are
    separated by `;`, so that no dotted name reads as a module that holds a definition.
    """
    prefix = "- this unit may import: "

    def line(entries: list[str]) -> str:
        depend(root, entries)
        bundle = build_context(load_spec(root), UNIT)
        (found,) = [x for x in bundle.splitlines() if x.startswith(prefix)]
        return found[len(prefix) :]

    assert line(ENTRIES) == (
        "samplepkg.core.rules; samplepkg.core.names; samplepkg.core.plain; "
        "from samplepkg.core.several: pick; from samplepkg.core.rules: LIMIT"
    )
    assert (
        line(
            [
                "samplepkg.core.rules.LIMIT",
                "samplepkg.core.names",
                "samplepkg.core.rules.check",
            ]
        )
        == "from samplepkg.core.rules: LIMIT, check; samplepkg.core.names"
    )
    assert (
        line(["samplepkg.core.rules.LIMIT"] * 2) == "from samplepkg.core.rules: LIMIT"
    )
    assert "babregen.scan.defined_evaluations" not in line(ENTRIES)


def test_a_dependency_without_a_public_name_says_so(root: Path):
    """CTX-8: an entry with no stub is named, with a sentence in place of the block."""
    put(root, "src/samplepkg/core/bare.py", "def _only():\n    return 1\n")
    set_entries(root, ["samplepkg.core.bare"])
    bundle = build_context(load_spec(root), UNIT)
    assert (
        "## Contracts of dependencies\n\n### samplepkg.core.bare\n\n"
        "No public name.\n\n## Durable evaluations" in bundle
    )


def test_a_dependency_that_cannot_be_read_yields_no_bundle(root: Path):
    """CTX-8: no bundle that silently lacks a contract it names."""
    depend(root, ["samplepkg.core.names"])
    assert "class Name:" in build_context(load_spec(root), UNIT)
    for entries, error, said in (
        (["nowhere"], FileNotFoundError, "module 'nowhere' does not exist"),
        (
            ["samplepkg.core.missing.name"],
            FileNotFoundError,
            "module 'samplepkg.core.missing.name' does not exist",
        ),
        # `missing` can be a name of the package `samplepkg.core`, which defines none.
        (
            ["samplepkg.core.missing"],
            SpecError,
            (
                "no module 'samplepkg.core.missing' exists, and 'samplepkg.core' "
                "defines no top-level 'missing'"
            ),
        ),
        (
            ["samplepkg.core.several.nothing"],
            SpecError,
            "defines no top-level 'nothing'",
        ),
    ):
        set_entries(root, entries)
        with pytest.raises(error) as caught:
            build_context(load_spec(root), UNIT)
        assert said in str(caught.value), entries
    set_entries(root, ["samplepkg.core.names"])
    put(root, "src/samplepkg/core/names/__init__.py", "def broken(:\n")
    with pytest.raises(
        SyntaxError, match=r"^src/samplepkg/core/names/__init__\.py:1: "
    ):
        build_context(load_spec(root), UNIT)


def test_a_module_that_does_not_parse_yields_no_bundle(root: Path):
    """CTX-1: no bundle without a contract."""
    put(root, "src/samplepkg/core/calc.py", "def add(a, b:\n    return a + b\n")
    spec = load_spec(root)
    for build in (public_contract, build_context):
        with pytest.raises(
            SyntaxError, match=r"^src/samplepkg/core/calc\.py:\d+: \S"
        ) as e:
            build(spec, UNIT)
        assert "\n" not in str(e.value)


def test_a_module_that_is_not_utf8_yields_no_bundle(root: Path):
    """CTX-1: bytes that do not decode are a SyntaxError too, for the module of the unit
    and for a dependency; the message starts with the path and holds one line."""
    (root / "src/samplepkg/core/calc.py").write_bytes(b"\xff")
    spec = load_spec(root)
    for build in (public_contract, build_context):
        with pytest.raises(
            SyntaxError, match=r"^src/samplepkg/core/calc\.py: not valid UTF-8"
        ) as e:
            build(spec, UNIT)
        assert "\n" not in str(e.value)
    put(root, "src/samplepkg/core/calc.py", "def add(a, b):\n    return a + b\n")
    (root / "src/samplepkg/core/names").mkdir(parents=True, exist_ok=True)
    (root / "src/samplepkg/core/names/__init__.py").write_bytes(b"x = '\xff'\n")
    set_entries(root, ["samplepkg.core.names"])
    with pytest.raises(
        SyntaxError, match=r"^src/samplepkg/core/names/__init__\.py: not valid UTF-8"
    ) as e:
        build_context(load_spec(root), UNIT)
    assert "\n" not in str(e.value)


def test_the_sample_bundle_is_pinned_byte_for_byte(root: Path):
    """CTX-2: the bundle and its SHA-256 are a stability contract."""
    spec = load_spec(root)
    bundle = build_context(spec, UNIT)
    assert bundle == SAMPLE_BUNDLE
    assert hashlib.sha256(bundle.encode("utf-8")).hexdigest() == SAMPLE_SHA256
    assert build_context(spec, "core.calc") == bundle
    assert build_context(spec, "calc") == bundle


def test_the_bundle_does_not_depend_on_place_or_unrelated_files(tmp_path: Path):
    """CTX-2: same records, module and evaluations give the same bytes."""
    first = make_sample_repo(tmp_path / "a")
    second = make_sample_repo(tmp_path / "deeper" / "b")
    put(second, "src/samplepkg/core/other.py", "def other():\n    return 1\n")
    put(second, "docs/other.qmd", "samplepkg.core.calc\n")
    put(second, "regen/runs/2026-10-01-core.calc/run.toml", 'unit = "core.calc"\n')
    put(second, "tests/test_calc.py", "def test_x():\n    assert True\n")
    one = build_context(load_spec(first), UNIT)
    assert one == build_context(load_spec(second), UNIT)
    assert one == build_context(load_spec(first), UNIT)
    assert str(first) not in one


def test_sections_and_provenance_come_in_a_fixed_order(root: Path):
    """CTX-3: headings, intent items, decisions and consumers in a fixed order."""
    with (root / RECORD).open("a", encoding="utf-8") as f:
        f.write(
            '\n[[intent]]\nid = "C-0"\nscope = "add"\ninvariant = "add(a, 0) == a"\n'
            'reason = "identity"\nevaluations = ["test_add"]\n'
            'decisions = ["a-rule", "why-add"]\n'
        )
    put(
        root,
        "regen/decisions/a-rule.toml",
        'title = "A rule"\ndate = 2026-02-01\nstatus = "active"\ndriver = "d"\n'
        'decision = "x"\napproved_by = "tester"\n'
        'evidence = ["file:src/samplepkg/core/calc.py", "url:https://example.org"]\n'
        'assumes = ["a1", "a2"]\nreview_after = 2099-01-01\n\n'
        '[[alternatives]]\noption = "opt"\nrejected_because = "because"\n',
    )
    bundle = build_context(load_spec(root), UNIT)
    headings = [line for line in bundle.splitlines() if line.startswith(("# ", "## "))]
    assert headings == [
        "# Regeneration bundle: samplepkg.core.calc",
        "## Purpose",
        "## Architecture (compilation target)",
        "## Intent",
        "## Provenance",
        "## Public contract (signatures and docstrings, no bodies)",
        "## Durable evaluations",
        "## Consumers (must keep working)",
    ]
    assert bundle.index("### C-1") < bundle.index("### C-0")  # record order
    assert bundle.count("### why-add: Addition is needed") == 1  # cited twice
    rule = (
        "### a-rule: A rule\n\n"
        "- status: active, date 2026-02-01, approved by tester\n"
        "- driver: d\n"
        "- decision: x\n"
        "- rejected: opt (because)\n"
        "- evidence: file:src/samplepkg/core/calc.py\n"
        "- evidence: url:https://example.org\n"
        "- assumes: a1\n"
        "- assumes: a2\n\n"
        "### why-add: Addition is needed\n"
    )
    assert rule in bundle  # sorted by id
    assert bundle.index("main.py") < bundle.index("docs/guide.qmd")
    assert bundle.endswith("- `docs/guide.qmd` (doc): teaches add\n")


def test_a_unit_without_cited_decisions_has_no_provenance_section(root: Path):
    """CTX-3: the section appears only when an intent item cites a decision."""
    swap(root, RECORD, 'decisions = ["why-add"]', "decisions = []")
    bundle = build_context(load_spec(root), UNIT)
    assert "## Provenance" not in bundle
    assert "why-add" not in bundle
    assert bundle == SAMPLE_BUNDLE.replace(
        SAMPLE_BUNDLE[
            SAMPLE_BUNDLE.index("## Provenance") : SAMPLE_BUNDLE.index(
                "## Public contract"
            )
        ],
        "",
    )


def test_the_pace_line_names_the_policy_or_says_none_declared(root: Path):
    """CTX-6: `Pace: <pace> (<policy>).`, or `Pace: none declared.`; no risk, no
    decision invariant."""
    spec = load_spec(root)
    bundle = build_context(spec, UNIT)
    assert "\nPace: fast (evals).\n" in bundle
    assert "Risk" not in bundle and "risk" not in bundle
    unit = spec.units[UNIT]
    spec.units[UNIT] = dataclasses.replace(unit, pace="")
    undeclared = build_context(spec, UNIT)
    assert "\nPace: none declared.\n" in undeclared
    assert undeclared == bundle.replace("Pace: fast (evals).", "Pace: none declared.")
    # A pace that is not one of the three has no policy; the line says so.
    spec.units[UNIT] = dataclasses.replace(unit, pace="turbo")
    invalid = build_context(spec, UNIT)
    assert "\nPace: turbo (not a valid pace).\n" in invalid
    assert "()" not in invalid.split("## Architecture")[0]
    assert invalid == bundle.replace(
        "Pace: fast (evals).", "Pace: turbo (not a valid pace)."
    )


def test_only_the_evaluation_files_are_copied_into_the_bundle(root: Path):
    """CTX-4: evaluations verbatim in record order; unit tests and consumers never."""
    put(root, "tests/test_calc.py", "def test_unit_add():\n    assert 'UNIT-TEST'\n")
    put(
        root,
        "tests/test_regen_eval_more.py",
        "import pytest\n\npytestmark = pytest.mark.regen\n\n\n"
        "def test_more():\n    assert 'MORE-EVALUATION'\n\n\n",
    )
    swap(
        root,
        RECORD,
        'evaluations = ["tests/test_regen_eval_calc.py"]',
        'evaluations = ["tests/test_regen_eval_calc.py", '
        '"tests/test_regen_eval_more.py"]\nunit_tests = ["tests/test_calc.py"]',
    )
    bundle = build_context(load_spec(root), UNIT)
    assert "UNIT-TEST" not in bundle and "test_unit_add" not in bundle
    assert "result = add(result, value)" not in bundle  # a consumer's source
    assert "Use `samplepkg.core.calc` to add numbers." not in bundle  # a document
    calc = "`tests/test_regen_eval_calc.py`"
    more = "`tests/test_regen_eval_more.py`"
    assert bundle.index(calc) < bundle.index(more) < bundle.index("## Consumers")
    assert (
        f"{more}\n\n{FENCE}python\nimport pytest\n\npytestmark = pytest.mark.regen\n\n\n"
        f"def test_more():\n    assert 'MORE-EVALUATION'\n{FENCE}\n" in bundle
    )


def test_a_missing_evaluation_file_yields_no_bundle(root: Path):
    """CTX-4: a bundle never silently lacks an evaluation (exit code 2 in the CLI)."""
    (root / "tests/test_regen_eval_calc.py").unlink()
    with pytest.raises(FileNotFoundError) as caught:
        build_context(load_spec(root), UNIT)
    message = str(caught.value)
    assert "\n" not in message and "Errno" not in message
    assert UNIT in message and "tests/test_regen_eval_calc.py" in message
    assert str(root) not in message


def test_an_unknown_or_ambiguous_unit_yields_no_bundle(root: Path):
    """CTX-5: SpecError, which the command line maps to exit code 2."""
    put(
        root,
        "regen/units/app.calc.toml",
        'summary = "x"\npace = "fast"\n\n'
        '[[intent]]\nid = "A-1"\nscope = "x"\ninvariant = "x"\nreason = "x"\n'
        'evaluations = ["test_add"]\n',
    )
    spec = load_spec(root)
    for name in ("nope", "samplepkg.core", "calc"):
        with pytest.raises(SpecError):
            build_context(spec, name)
        with pytest.raises(SpecError):
            public_contract(spec, name)
    assert build_context(spec, "core.calc").startswith(
        "# Regeneration bundle: samplepkg.core.calc\n"
    )
```

## Consumers (must keep working)

- `src/babregen/__init__.py` (code): re-exports build_context and public_contract as the programmatic interface
- `src/babregen/checks.py` (code): hashes the bundle and compares it with bundle_sha256 of the newest archived run (PROV08, CHK-8)
- `src/babregen/commands/context.py` (code): `babregen context` prints the bundle or writes it with -o
- `src/babregen/judge.py` (code): `score` writes bundle.md as built at the base commit and records its SHA-256
- `tests/test_regen_eval_checks.py` (test): CHK-8 binds a run to the hash of the current bundle
- `tests/test_fold.py` (test): asserts that the bundle of the sample repository does not depend on how a prose field is wrapped
- `tests/test_convert.py` (test): asserts that the bundle of the sample repository is the same before and after the conversion of its records
- `spotforecast2-safe:regen/runs/` (external): archived run.toml files record bundle_sha256; PROV08 compares them with the bundle built here
- `tests/test_regen_eval_explain.py` (test): hashes build_context of the sample unit to fill the bundle_sha256 of the run record that the PROV08 explanation shows
- `tests/test_downstream_surface.py` (test): pins the name _stubs, the section headings of the bundle, the pace line, the user errors of an unknown unit, and that a wrapped record gives the same bundle as a folded one
- `tests/test_records_of_the_units.py` (test): builds the bundles of reports, measures and jsonout from the records of this repository and asserts that they show the types the modules read
