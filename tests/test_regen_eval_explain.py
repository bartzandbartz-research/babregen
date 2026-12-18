# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of the unit babregen.explain (regen/units/explain.toml).

The explanations are judged against the tool: the corrected fragment of every ID must load
and leave the check clean of that ID, and the wrong fragment must reproduce the ID in the
sample repository. The examples must load with the strict loader and check clean.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
from pathlib import Path

import pytest

from babregen import SpecError, build_context, load_spec, make_sample_repo, run_checks
from babregen.checks import CHECKS
from babregen.explain import (
    EXAMPLES,
    EXPLANATIONS,
    Explanation,
    example_text,
    explain_text,
)
from babregen.spec import load_architecture, load_decision, load_unit

pytestmark = pytest.mark.regen

IDS = [identifier for identifier, _, _ in CHECKS]
UNIT_NAME = "samplepkg.core.calc"
BUNDLE = "<sha256 of the current bundle>"
MODULE = "<sha256 of the current module>"
# The right fragment of PROV04 is a placeholder hash: no commit of the sample repository
# has it, so only its wrong state can be reproduced.
RIGHT_NEEDS_A_REAL_VALUE = {"PROV04"}
RECORDS = {
    "architecture": "regen/architecture.toml",
    "unit": "regen/units/core.calc.toml",
    "decision": "regen/decisions/why-add.toml",
    "evidence": "regen/evidence/2026-12-18-calc-c-1.toml",
    "suggestion": "regen/suggestions/2026-12-18-calc.toml",
}


def state(repo: Path, entry: Explanation, which: str) -> None:
    """Put the sample repository into the wrong or the right state of `entry`."""
    spec = load_spec(repo)
    bundle = hashlib.sha256(build_context(spec, UNIT_NAME).encode()).hexdigest()
    module = hashlib.sha256((repo / "src/samplepkg/core/calc.py").read_bytes())

    def sub(text: str) -> str:
        return text.replace(BUNDLE, bundle).replace(MODULE, module.hexdigest())

    for path, old, new in entry.setup:
        target = repo / path
        if not old:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(sub(new), encoding="utf-8")
            continue
        text = target.read_text(encoding="utf-8")
        assert old in text, (path, old)
        target.write_text(text.replace(old, sub(new)), encoding="utf-8")
    target = repo / entry.file
    if which == "wrong" and entry.missing:
        target.unlink()
        return
    text = target.read_text(encoding="utf-8")
    assert sub(entry.right) in text, (entry.file, entry.right)
    if which == "wrong":
        target.write_text(
            text.replace(sub(entry.right), sub(entry.wrong)), encoding="utf-8"
        )


def found(repo: Path) -> set[str]:
    return {f.id for f in run_checks(load_spec(repo))}


def test_every_check_id_has_an_explanation_and_no_other_id_has_one():
    assert list(EXPLANATIONS) == IDS
    assert len(IDS) == 44
    for identifier, entry in EXPLANATIONS.items():
        assert entry.wrong.strip() and entry.right.strip() and entry.fix.strip()
        assert entry.wrong != entry.right, identifier
    with pytest.raises(SpecError):
        explain_text("EVAL99")


def test_checks_is_still_a_tuple_of_triples_that_json_can_dump():
    assert isinstance(CHECKS, tuple)
    assert all(isinstance(row, tuple) and len(row) == 3 for row in CHECKS)
    assert json.loads(json.dumps(CHECKS))[0][0] == "INTENT01"


@pytest.mark.parametrize("identifier", IDS)
def test_the_right_fragment_loads_and_leaves_the_id_out(tmp_path, identifier):
    repo = make_sample_repo(tmp_path / "repo")
    state(repo, EXPLANATIONS[identifier], "right")
    findings = found(repo)  # load_spec runs the strict loader on every record
    if identifier not in RIGHT_NEEDS_A_REAL_VALUE:
        assert identifier not in findings


@pytest.mark.parametrize("identifier", IDS)
def test_the_wrong_fragment_reproduces_the_id(tmp_path, identifier):
    if identifier == "PROV04" and shutil.which("git") is None:
        pytest.skip("PROV04 is not reported without git")
    repo = make_sample_repo(tmp_path / "repo")
    state(repo, EXPLANATIONS[identifier], "wrong")
    assert identifier in found(repo)


def test_explain_text_names_level_condition_fragments_and_fix():
    for identifier, level, condition in CHECKS:
        entry = EXPLANATIONS[identifier]
        text = explain_text(identifier)
        assert text.startswith(f"{identifier} ({level}): {condition}\n")
        assert f"Wrong, in {entry.file}:" in text
        assert entry.wrong.splitlines()[0] in text
        assert entry.right.splitlines()[0] in text
        assert f"Fix: {entry.fix}" in text
        assert text.endswith("\n")


def test_a_lower_case_id_is_accepted():
    assert explain_text("eval03") == explain_text("EVAL03")
    assert explain_text(" Prov01 ") == explain_text("PROV01")


def test_an_unknown_id_is_a_spec_error_with_a_suggestion():
    with pytest.raises(SpecError) as raised:
        explain_text("EVAL3")
    assert raised.value.suggestion == "EVAL03"
    assert str(raised.value).endswith("; a similar name exists: 'EVAL03'")
    with pytest.raises(SpecError) as raised:
        explain_text("nothing")
    assert raised.value.suggestion is None


def test_every_example_loads_with_the_strict_loader(tmp_path):
    repo = make_sample_repo(tmp_path / "repo")
    assert set(EXAMPLES) == set(RECORDS)
    for kind, rel in RECORDS.items():
        (repo / rel).parent.mkdir(exist_ok=True)
        (repo / rel).write_text(example_text(kind), encoding="utf-8")
    assert load_spec(repo).evidence["2026-12-18-calc-c-1"].status == "observed"
    assert load_spec(repo).suggestions["2026-12-18-calc"].status == "suggested"
    arch = load_architecture(repo / RECORDS["architecture"])
    unit = load_unit(repo / RECORDS["unit"], arch)
    decision = load_decision(repo / RECORDS["decision"])
    assert (arch.package, unit.name, decision.id) == ("samplepkg", UNIT_NAME, "why-add")
    with pytest.raises(SpecError):
        example_text("nothing")


@pytest.mark.parametrize("kind", sorted(RECORDS))
def test_each_example_checks_clean_in_the_sample_repository(tmp_path, kind):
    repo = make_sample_repo(tmp_path / "repo")
    assert run_checks(load_spec(repo)) == []
    (repo / RECORDS[kind]).parent.mkdir(exist_ok=True)
    (repo / RECORDS[kind]).write_text(example_text(kind), encoding="utf-8")
    assert run_checks(load_spec(repo)) == []


def test_the_three_examples_together_check_clean(tmp_path):
    repo = make_sample_repo(tmp_path / "repo")
    for kind, rel in RECORDS.items():
        (repo / rel).parent.mkdir(exist_ok=True)
        (repo / rel).write_text(example_text(kind), encoding="utf-8")
    assert run_checks(load_spec(repo)) == []


def test_the_examples_are_commented_and_fold_their_prose_without_backslashes():
    for kind, text in EXAMPLES.items():
        assert text.count("\n#") >= 3 or text.startswith("#"), kind
        assert not re.search(r"\\$", text, re.MULTILINE), kind
        assert text.endswith("\n")
        assert example_text(kind) == text
