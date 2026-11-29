# Regeneration bundle: babregen.jsonout

Write `src/babregen/jsonout.py` from scratch. You do not get the current implementation. Keep every public name and signature of the contract below, satisfy every intent item, and import nothing outside `depends_on`.

## Purpose

The JSON documents of `babregen check --format json`: the findings with their suggestions and a summary, or the error that stopped the records from loading. Both carry the number of the format.

Pace: slow (durable evaluations (pytest -m regen), golden tests, and a decision record).

## Architecture (compilation target)

- `jsonout` may import from: checks, spec
- this unit may import: from babregen.checks: Finding; from babregen.spec: SpecError, RegenSpec
- convention: Python >= 3.13, uv only, black/isort/ruff blocking and ty reported, SPDX header AGPL-3.0-or-later
- convention: standard library only: [project].dependencies stays empty (make guard, no-runtime-deps)
- convention: the tool never imports the modules it describes; it reads source with ast
- convention: the behaviour-stability contract of ADR 0001 decision 10 (check IDs and levels, line format and summary lines, exit codes, schema, the rule accept/1, the Markdown of deletion-test and measures, the bytes of the context bundle) changes only deliberately, with a breaking-change commit and a CHANGELOG entry
- convention: Google-style docstrings, every public symbol has a live ```{python} Examples block on make_sample_repo (quartodoc)
- convention: the local driver is non-deterministic and never runs in make guard; babregen score and mutate are deterministic but slow
- open choice: internal helper decomposition and private names
- open choice: wording of docstrings and of messages that no test pins

## Intent

### JSN-1

- scope: check_document
- invariant: The document of a check is a dict with the keys `format` (the integer 1), `summary` and `findings`, in this order. `summary` has `units`, `errors` and `warnings` as integers, the numbers of the summary line of the text format: `errors` counts the findings of level `error` and `warnings` the others, so that a repository with four errors and one warning gives 4 and 1. `findings` lists the findings in the order of the text output; each has `path`, `line`, `level`, `id`, `message` and `suggestion`, in this order, with `line` and `suggestion` None where the finding has none. The message is the message of the finding without the suggestion.
- reason: Tools read the document instead of scraping the text. A reader that parses it and reads keys by name does not depend on the order; the printed text does, because it is shown, archived and compared as text. The names, the order, the null values and the meaning are therefore fixed, and a change of any of them needs a new format number (jsonout-provenance).
- checked by: test_the_document_of_a_clean_repository_has_the_three_keys_in_order, test_the_summary_counts_are_those_of_the_summary_line, test_the_findings_keep_the_order_of_the_text_output_and_their_six_keys, test_line_and_suggestion_are_null_when_there_are_none, test_the_message_does_not_repeat_the_suggestion, test_errors_and_warnings_are_counted_apart, test_the_whole_document_of_a_broken_repository_is_pinned

### JSN-2

- scope: error_document
- invariant: The document of a failed load is a dict with the keys `format` (the integer 1) and `error`, which has `path`, `line`, `message` and `suggestion`, in this order. The path is relative to the root when it lies below it, is given unchanged when it lies outside it, and is None for an error that has no file; the line and the suggestion are None where there are none; the message is the `detail` of a SpecError (the text without path, line and suggestion, for a syntax error and a non-UTF-8 file too) and the text of any other error.
- reason: A tool that asked for JSON must get JSON also when the records do not load, and the same error that the text format prints on stderr must be there in parts, in the order that the printed document fixes.
- checked by: test_the_error_document_has_the_path_line_message_and_suggestion, test_an_error_without_a_file_has_a_null_path, test_the_path_is_relative_to_the_root_when_it_lies_below_it, test_the_message_of_a_syntax_error_has_no_path, test_the_whole_error_document_is_pinned

## Provenance

### jsonout-provenance: The JSON documents of check are printed text with fixed keys in a fixed order, under one format number

- status: active, date 2026-11-29, approved by Thomas Bartz-Beielstein, 2026-11-29 18:06
- driver: babregen check --format json was added on 2026-11-28 (ADR 0001, decision 9) so that a tool reads the findings of a check as data, also when the records do not load. The stability contract has fixed the JSON format since 0.0.1: the keys, their order and their meaning (docs/schema.qmd, Stability contract). A reader that parses the document and reads keys by name does not need the order. The order is fixed for another reason: the document is printed text, and the printed text is what the documentation shows, what an archive keeps and what two outputs are compared by. No consumer that needs the order is known today. The order is kept because it is in the released contract and because releasing it would be a breaking change with no gain. Its cost is stated here: a rebuild of the module must produce the keys in this order to be accepted.
- decision: The document of a check has the keys format, summary and findings, in this order. summary has units, errors and warnings as integers that equal those of the summary line of the text format. A finding has path, line, level, id, message and suggestion, in this order; line and suggestion are null where the check has none, and the message does not repeat the suggestion. The document of a failed load has format and error, in this order, and error has path, line, message and suggestion, in this order. The path is relative to the root when the file lies below it, is given unchanged when it lies outside it, and is null for an error that names no file. The message is the detail of a SpecError, without path, line and suggestion, and the text of any other error. A change of the order alone is a change of the format: like a new key, a removed key or a changed meaning it needs a breaking commit, a new minor version and a new value of format; no key is added under the same number. The evaluations therefore compare the order of the keys and the printed document, not only the parsed values. The module builds plain dicts and prints nothing. The command prints them with an indent of 2 and a trailing newline, and every character outside ASCII is escaped.
- rejected: the order of the keys is a convention of presentation, and only names and values are fixed (the contract of 0.0.1 names the order, the documentation and the evaluations show the printed document, and two archived outputs could then differ as text without a change of the format number; it would spare a rebuild one constraint and is the option to take up if the order ever has to change)
- evidence: file:docs/adr/0001-babregen-package.md
- evidence: file:docs/schema.qmd
- evidence: file:src/babregen/jsonout.py
- evidence: file:tests/test_regen_eval_jsonout.py
- assumes: the text format of check stays the default and keeps its own contract
- assumes: no reader depends on anything that this record does not name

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

## Public contract (signatures and docstrings, no bodies)

```python
"""The JSON documents of ``babregen check --format json``.

A check prints one document with the summary and the findings; records that do not load
print one with the error. Both carry the number of the format, which changes only with the
stability contract (``docs/schema.qmd``, "Stability contract").
"""


FORMAT = 1


def check_document(spec: RegenSpec, findings: list[Finding]) -> dict:
    """The document of a check: the format number, the summary and the findings.

    Args:
        spec: The loaded spec (its number of units goes into the summary).
        findings: The findings of `run_checks`, in the order of the text output.

    Returns:
        dict: ``format``, ``summary`` (``units``, ``errors``, ``warnings``) and
            ``findings``, each with ``path``, ``line``, ``level``, ``id``, ``message``
            and ``suggestion``; ``line`` and ``suggestion`` are None where there is none.
            The message does not hold the suggestion.

    Examples:
        ```{python}
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import load_spec, make_sample_repo, run_checks
        from babregen.jsonout import check_document

        with TemporaryDirectory() as tmp:
            spec = load_spec(make_sample_repo(Path(tmp) / "demo"))
            print(json.dumps(check_document(spec, run_checks(spec))))
        ```
    """
    ...


def error_document(exc: Exception, root: Path) -> dict:
    """The document of records that do not load: the format number and the error.

    Args:
        exc: The error that stopped the command (a `SpecError` or another user error).
        root: The repository root; a path below it is given relative to it.

    Returns:
        dict: ``format`` and ``error`` with ``path``, ``line``, ``message`` and
            ``suggestion``. The message is the text of the error without its path, line
            and suggestion; ``path`` is None for an error that names no file.

    Examples:
        ```{python}
        from pathlib import Path

        from babregen.jsonout import error_document
        from babregen.spec import SpecError

        print(error_document(SpecError("unknown unit 'u'"), Path("."))["error"])
        ```
    """
    ...
```

## Contracts of dependencies

### Finding (from babregen.checks)

```python
@dataclass(frozen=True)
class Finding:
    """One result of a check.

    Attributes:
        level: ``"error"`` (fails the check) or ``"warning"``.
        id: Stable ID, named after a primitive, for example ``"COMPILE02"``. The levels
            and conditions are in `babregen.checks.CHECKS`.
        path: Repository-relative POSIX path of the file the finding is about: a record,
            a source file, an evaluation file or a run record.
        line: 1-based line in `path`, or None when the check cannot tell.
        message: What is wrong and, where possible, how to fix it. It names the unit
            where `path` does not.
        suggestion: A similar valid name when the finding is about a name that matches
            nothing (``EVAL03``, ``PROV01``, ``PROV02``, ``COMPILE06``, ``COMPILE08``)
            and a close one exists, else None.

    All six fields take part in equality.

    Examples:
        ```{python}
        from babregen import Finding

        finding = Finding(
            "error", "COMPILE02", "src/samplepkg/core/bad.py", 1, "forbidden import"
        )
        print(finding.format())
        ```
    """
    level: str
    id: str
    path: str
    line: int | None
    message: str
    suggestion: str | None = ...

    def format(self) -> str:
        """Render the finding as one line for a terminal.

        Returns:
            str: ``{path}:{line}: {level} {id} {message}``, or
                ``{path}: {level} {id} {message}`` when `line` is None. The level is
                lower case and nothing is padded. A finding with a suggestion ends with
                ``; a similar name exists: 'X'``.

        Examples:
            ```{python}
            from babregen import Finding

            print(Finding("warning", "COMPACT04", "regen/units/u.toml", 3, "unused").format())
            print(Finding("warning", "COMPACT04", "regen/units/u.toml", None, "unused").format())
            ```
        """
        ...
```

### SpecError (from babregen.spec)

```python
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
```

### RegenSpec (from babregen.spec)

```python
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
```

## Durable evaluations

`tests/test_regen_eval_jsonout.py`

```python
# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of the unit babregen.jsonout (regen/units/jsonout.toml)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from babregen import Finding, load_spec, make_sample_repo, run_checks
from babregen.checks import summary_line
from babregen.jsonout import FORMAT, check_document, error_document
from babregen.spec import SpecError

pytestmark = pytest.mark.regen

KEYS = ["path", "line", "level", "id", "message", "suggestion"]


@pytest.fixture()
def root(tmp_path: Path) -> Path:
    return make_sample_repo(tmp_path / "demo")


def broken(root: Path):
    unit = root / "regen/units/core.calc.toml"
    text = unit.read_text(encoding="utf-8")
    unit.write_text(
        text.replace('evaluations = ["test_add"]', 'evaluations = ["test_ad"]'),
        encoding="utf-8",
    )
    spec = load_spec(root)
    return spec, run_checks(spec)


def more_errors_than_warnings(root: Path):
    """`broken` has one error and one warning, so that a swapped count looks right.
    This repository has four errors and one warning."""
    (root / "src/samplepkg/core/bad.py").write_text(
        "from samplepkg.app import main\n", encoding="utf-8"
    )
    (root / "scripts").mkdir()
    (root / "scripts/use_it.py").write_text(
        "from samplepkg.core import calc\n", encoding="utf-8"
    )
    return broken(root)


DOCUMENT_OF_THE_BROKEN_REPOSITORY = """\
{
  "format": 1,
  "summary": {
    "units": 1,
    "errors": 4,
    "warnings": 1
  },
  "findings": [
    {
      "path": "src/samplepkg/core/bad.py",
      "line": 1,
      "level": "error",
      "id": "COMPILE02",
      "message": "'core' imports 'samplepkg.app', but architecture.toml allows only []",
      "suggestion": null
    },
    {
      "path": "regen/architecture.toml",
      "line": 12,
      "level": "error",
      "id": "COMPILE04",
      "message": "new import cycle between 'app' and 'core' (not in known_cycles)",
      "suggestion": null
    },
    {
      "path": "regen/units/core.calc.toml",
      "line": 12,
      "level": "error",
      "id": "EVAL03",
      "message": "intent C-1: evaluation 'test_ad' not found",
      "suggestion": "test_add"
    },
    {
      "path": "regen/units/core.calc.toml",
      "line": 1,
      "level": "error",
      "id": "DELETE01",
      "message": "scripts/use_it.py depends on the unit but is not a declared consumer",
      "suggestion": null
    },
    {
      "path": "tests/test_regen_eval_calc.py",
      "line": 8,
      "level": "warning",
      "id": "COMPACT05",
      "message": "samplepkg.core.calc: evaluation 'test_add' is not linked to any intent item",
      "suggestion": null
    }
  ]
}"""

DOCUMENT_OF_THE_ERROR = """\
{
  "format": 1,
  "error": {
    "path": "regen/units/core.calc.toml",
    "line": 2,
    "message": "unknown key 'pase' in a unit record",
    "suggestion": "pace"
  }
}"""


def test_errors_and_warnings_are_counted_apart(root: Path):
    spec, findings = more_errors_than_warnings(root)
    assert [f.level for f in findings].count("error") == 4
    assert check_document(spec, findings)["summary"] == {
        "units": 1,
        "errors": 4,
        "warnings": 1,
    }
    by_hand = [
        Finding("error", "EVAL01", "regen/units/u.toml", 3, "gone"),
        *[Finding("warning", "COMPACT04", "regen/units/u.toml", 4, "w")] * 3,
    ]
    assert check_document(spec, by_hand)["summary"] == {
        "units": 1,
        "errors": 1,
        "warnings": 3,
    }


def test_the_whole_document_of_a_broken_repository_is_pinned(root: Path):
    """The expected text holds the messages of `checks`, so a change of one of them
    changes this pin as well; the pin is of the printed document of that repository."""
    spec, findings = more_errors_than_warnings(root)
    document = check_document(spec, findings)
    assert json.dumps(document, indent=2) == DOCUMENT_OF_THE_BROKEN_REPOSITORY
    assert document == json.loads(DOCUMENT_OF_THE_BROKEN_REPOSITORY)


def test_the_whole_error_document_is_pinned(root: Path):
    unit = root / "regen/units/core.calc.toml"
    unit.write_text(
        unit.read_text(encoding="utf-8").replace('pace = "fast"', 'pase = "fast"'),
        encoding="utf-8",
    )
    with pytest.raises(SpecError) as caught:
        load_spec(root)
    document = error_document(caught.value, root)
    assert json.dumps(document, indent=2) == DOCUMENT_OF_THE_ERROR


def test_the_document_of_a_clean_repository_has_the_three_keys_in_order(root: Path):
    spec = load_spec(root)
    document = check_document(spec, run_checks(spec))
    assert FORMAT == 1
    assert list(document) == ["format", "summary", "findings"]
    assert document["format"] == 1 and document["findings"] == []
    assert document["summary"] == {"units": 1, "errors": 0, "warnings": 0}


def test_the_summary_counts_are_those_of_the_summary_line(root: Path):
    spec, findings = broken(root)
    summary = check_document(spec, findings)["summary"]
    assert list(summary) == ["units", "errors", "warnings"]
    assert summary_line(spec, findings) == (
        f"regen check: {summary['units']} units, {summary['errors']} errors, "
        f"{summary['warnings']} warnings"
    )
    assert summary["errors"] >= 1


def test_the_findings_keep_the_order_of_the_text_output_and_their_six_keys(root: Path):
    spec, findings = broken(root)
    listed = check_document(spec, findings)["findings"]
    assert [list(item) for item in listed] == [KEYS] * len(findings)
    assert [(i["path"], i["id"]) for i in listed] == [(f.path, f.id) for f in findings]
    assert [i["level"] for i in listed] == [f.level for f in findings]


def test_line_and_suggestion_are_null_when_there_are_none(root: Path):
    spec = load_spec(root)
    document = check_document(
        spec, [Finding("warning", "COMPACT04", "regen/units/u.toml", None, "unused")]
    )
    (item,) = document["findings"]
    assert item["line"] is None and item["suggestion"] is None
    assert json.loads(json.dumps(document)) == document


def test_the_message_does_not_repeat_the_suggestion(root: Path):
    spec, findings = broken(root)
    (item,) = [
        i for i in check_document(spec, findings)["findings"] if i["id"] == "EVAL03"
    ]
    assert item["suggestion"] == "test_add"
    assert item["message"] == "intent C-1: evaluation 'test_ad' not found"
    assert isinstance(item["line"], int)


def test_the_error_document_has_the_path_line_message_and_suggestion(root: Path):
    unit = root / "regen/units/core.calc.toml"
    unit.write_text(
        unit.read_text(encoding="utf-8").replace('pace = "fast"', 'pase = "fast"'),
        encoding="utf-8",
    )
    with pytest.raises(SpecError) as caught:
        load_spec(root)
    document = error_document(caught.value, root)
    assert list(document) == ["format", "error"]
    assert document["format"] == 1
    error = document["error"]
    assert list(error) == ["path", "line", "message", "suggestion"]
    assert error["path"] == "regen/units/core.calc.toml" and error["line"] == 2
    assert error["suggestion"] == "pace"
    assert error["message"] == "unknown key 'pase' in a unit record"


def test_an_error_without_a_file_has_a_null_path(tmp_path: Path):
    error = error_document(
        FileNotFoundError("no regen/architecture.toml above /x"), tmp_path
    )
    assert error["error"] == {
        "path": None,
        "line": None,
        "message": "no regen/architecture.toml above /x",
        "suggestion": None,
    }
    plain = error_document(SpecError("unknown unit 'u'"), tmp_path)["error"]
    assert plain["path"] is None and plain["message"] == "unknown unit 'u'"


def test_the_path_is_relative_to_the_root_when_it_lies_below_it(tmp_path: Path):
    inside = SpecError("boom", path=tmp_path / "a/b.toml")
    assert error_document(inside, tmp_path)["error"]["path"] == "a/b.toml"
    assert error_document(inside, tmp_path)["error"]["message"] == "boom"
    outside = SpecError("boom", path=Path("/else/c.toml"), line=3)
    error = error_document(outside, tmp_path)["error"]
    assert error["path"] == "/else/c.toml" and error["line"] == 3
    assert error["message"] == "boom"


def test_the_message_of_a_syntax_error_has_no_path(root: Path):
    unit = root / "regen/units/core.calc.toml"
    unit.write_text("summary = 'x'\nber = [\n", encoding="utf-8")
    with pytest.raises(SpecError) as caught:
        load_spec(root)
    error = error_document(caught.value, root)["error"]
    assert error["path"] == "regen/units/core.calc.toml"
    assert (
        error["message"].startswith("invalid TOML (")
        and str(root) not in error["message"]
    )
    unit.write_bytes(b'summary = "\xff"\n')
    with pytest.raises(SpecError) as caught:
        load_spec(root)
    error = error_document(caught.value, root)["error"]
    assert (
        error["message"].startswith("not UTF-8 text (")
        and str(root) not in error["message"]
    )
```

## Consumers (must keep working)

- `src/babregen/cli.py` (code): calls or imports `check_document`, `error_document`
- `src/babregen/commands/check.py` (code): prints check_document of the findings for --format json
