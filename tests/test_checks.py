# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Tests of checks.py beyond the durable evaluations: messages, places and the plumbing."""

from __future__ import annotations

from datetime import date

from conftest import (
    ARCH_FILE,
    DECISION_FILE,
    UNIT_FILE,
    UNIT_NAME,
    edit,
    ids,
    write,
)

import babregen.checks as checks_module
from babregen import (
    check_architecture,
    check_decisions,
    check_unit,
    load_spec,
    run_checks,
)
from babregen.checks import CHECKS

TODAY = date(2026, 9, 29)
# The check IDs, their levels and their conditions, as pinned by the stability contract
# (ADR 0001, decision 10); the table of spotregen ADR 0003 at tag v0.15.0 is the same table.
PINNED_CHECKS = [
    ("INTENT01", "error", "a unit record declares no intent item"),
    ("INTENT02", "error", "an intent item names no evaluation"),
    ("COMPILE01", "error", "a Python file of the package does not parse"),
    (
        "COMPILE02",
        "error",
        "a subpackage imports a subpackage that `[allowed]` does not permit",
    ),
    ("COMPILE03", "error", "a subpackage of the package is missing from `[allowed]`"),
    (
        "COMPILE04",
        "error",
        "an import cycle between subpackages is not listed in `known_cycles`",
    ),
    ("COMPILE05", "error", "the module file of a unit does not exist"),
    (
        "COMPILE06",
        "error",
        "a name in `public` is not defined at the top level of the module",
    ),
    (
        "COMPILE07",
        "error",
        "the module imports a package module that is not in `depends_on`",
    ),
    (
        "COMPILE08",
        "error",
        "a `depends_on` entry names no module of the package, or a name its module does not define",
    ),
    ("EVAL01", "error", "an evaluation file named in `evaluations` does not exist"),
    ("EVAL02", "error", "an evaluation file does not parse"),
    (
        "EVAL03",
        "error",
        "an evaluation named by an intent item is not defined in the unit's evaluation files",
    ),
    (
        "EVAL04",
        "error",
        "an evaluation file is not marked `pytest.mark.regen`: no module-level `pytestmark` is, or contains, the marker, and not every test carries it as a decorator (or the file has no test)",
    ),
    (
        "EVAL05",
        "error",
        "an evaluation file imports a name of the unit that is not in `public`",
    ),
    ("PROV01", "error", "an intent item cites a decision that does not exist"),
    ("PROV02", "error", "`architecture.toml` cites a decision that does not exist"),
    ("PROV03", "error", "`file:` evidence does not exist in the repository"),
    (
        "PROV04",
        "error",
        "`commit:` evidence is not a commit of the repository (not reported when `git` is missing)",
    ),
    (
        "PROV05",
        "error",
        "evidence has a prefix other than `file:`, `commit:`, `KB:`, `url:`",
    ),
    ("PROV06", "warning", "an active decision is past `review_after`"),
    (
        "PROV07",
        "warning",
        "an intent item cites a decision whose status is not `active`",
    ),
    (
        "PROV08",
        "warning",
        "the newest archived run of the unit judged a different bundle (`bundle_sha256`)",
    ),
    (
        "PROV09",
        "warning",
        "the newest archived run of the unit replaced a different module (`module_sha256`)",
    ),
    ("PROV10", "warning", "a `run.toml` under `regen/runs/` does not parse"),
    (
        "PROV11",
        "error",
        "an evidence record names a unit or an intent item that does not exist",
    ),
    ("PROV12", "warning", "an observed evidence record is past `review_after`"),
    ("PROV13", "error", "a promoted evidence record does not say what it became"),
    (
        "PROV16",
        "error",
        "the status of an evidence record disagrees with `settled`, `reason` or `became`",
    ),
    ("PACE01", "error", "a unit record declares no `pace`"),
    ("PACE02", "error", "a unit's `pace` is not `fast`, `medium` or `slow`"),
    ("PACE03", "error", "`[pace]` has no policy for a pace that a unit declares"),
    (
        "PACE04",
        "warning",
        "a unit lists in `depends_on` a unit (or a name of it) whose pace is faster than its own",
    ),
    (
        "DELETE01",
        "error",
        "a file depends on the unit but is not declared (consumer, `unit_tests` or `evaluations`)",
    ),
    (
        "DELETE02",
        "error",
        "a declared consumer of kind `code`, `test` or `doc` does not exist",
    ),
    (
        "DELETE03",
        "error",
        "a consumer outside `unit_tests` and `evaluations` uses a name of the unit that is not in `public`",
    ),
    (
        "DELETE04",
        "warning",
        "a document or a package names most public names of the unit, but not a function or class that no other code uses",
    ),
    ("COMPACT01", "warning", "`[allowed]` lists a subpackage that does not exist"),
    (
        "COMPACT02",
        "warning",
        "an allowed edge of `[allowed]` is not used by any import",
    ),
    ("COMPACT03", "warning", "a pair in `known_cycles` is no longer a cycle"),
    ("COMPACT04", "warning", "an entry of `depends_on` is not imported by the module"),
    (
        "COMPACT05",
        "warning",
        "a test function in an evaluation file is named by no intent item",
    ),
    (
        "COMPACT06",
        "warning",
        "an active decision is cited by no intent item and not by `architecture.toml`",
    ),
    (
        "COMPACT07",
        "warning",
        "a declared consumer of kind `code`, `test` or `doc` no longer references the unit",
    ),
]


def unit_findings(repo):
    spec = load_spec(repo)
    return check_unit(spec, spec.units[UNIT_NAME])


def test_the_table_of_ids_is_the_pinned_table():
    assert [tuple(row) for row in CHECKS] == PINNED_CHECKS


def test_consistent_repo_is_clean(repo):
    assert run_checks(load_spec(repo), today=TODAY) == []


def test_forbidden_import_message_and_place(repo):
    write(repo, "src/samplepkg/core/bad.py", "from samplepkg.app import main\n")
    findings = check_architecture(load_spec(repo))
    assert ids(findings) == ["COMPILE02", "COMPILE04"]  # the edge also closes a cycle
    found = next(f for f in findings if f.id == "COMPILE02")
    assert (found.path, found.line) == ("src/samplepkg/core/bad.py", 1)
    assert "'core' imports 'samplepkg.app'" in found.message
    assert found.format().startswith("src/samplepkg/core/bad.py:1: error COMPILE02 ")


def test_listed_but_missing_subpackage_and_unused_edge_are_warnings(repo):
    edit(repo, ARCH_FILE, 'core = []\napp = ["core"]', 'core = ["app"]\napp = ["core"]')
    edit(repo, ARCH_FILE, "[allowed]", "[allowed]\nghost = []")
    findings = check_architecture(load_spec(repo))
    assert ids(findings, "error") == []
    assert sorted((f.id, f.message) for f in findings) == [
        ("COMPACT01", "'ghost' is listed but not found"),
        ("COMPACT02", "allowed edge core -> app is unused"),
    ]
    assert {f.path for f in findings} == {ARCH_FILE}


def test_vanished_known_cycle_is_reported(repo):
    edit(repo, ARCH_FILE, "known_cycles = []", 'known_cycles = [["app", "core"]]')
    findings = check_architecture(load_spec(repo))
    assert ids(findings, "warning") == ["COMPACT03"]
    assert "known cycle app <-> core is gone" in findings[0].message


def test_undeclared_consumer_is_a_hidden_dependency(repo):
    write(repo, "scripts/use_it.py", "from samplepkg.core import calc\n")
    findings = unit_findings(repo)
    assert ids(findings) == ["DELETE01"]
    assert "scripts/use_it.py" in findings[0].message


def test_documents_matched_by_doc_globs_are_consumers(repo):
    write(repo, "docs/extra.qmd", "Use `samplepkg.core.calc` for sums.\n")
    findings = unit_findings(repo)
    assert ids(findings) == ["DELETE01"]
    assert "docs/extra.qmd" in findings[0].message


def test_missing_and_stale_consumers(repo):
    with (repo / UNIT_FILE).open("a", encoding="utf-8") as fh:
        fh.write('\n[[consumers]]\nref = "gone.py"\nkind = "code"\n')
    write(repo, "docs/guide.qmd", "nothing here\n")
    findings = unit_findings(repo)
    assert ids(findings) == ["DELETE02"]
    assert ids(findings, "warning") == ["COMPACT07"]
    stale = next(f for f in findings if f.id == "COMPACT07")
    assert "docs/guide.qmd no longer references" in stale.message


def test_a_run_record_is_read_as_written_with_whatever_keys_it_holds(repo):
    """The strict loader is for architecture, units and decisions; run records are read as
    they were written, whatever keys they hold."""
    write(
        repo,
        "regen/runs/2026-11-23-calc-m-seed1/run.toml",
        f"""
        unit = "core.calc"
        status = "completed"
        protocol = "regeneration"
        babregen_version = "0.0.1"
        started = "2026-11-23T14:08:35Z"
        base = "dbb2659"
        risk = "high"
        origin = "human"
        kb_dir = "/somewhere"

        [generator]
        model = "m"
        harness = "babregen 0.0.1 local"

        [inputs]
        bundle_sha256 = "{"0" * 64}"
        """,
    )
    spec = load_spec(repo)  # the unknown keys of a run are no SpecError
    findings = check_unit(spec, spec.units[UNIT_NAME])
    assert [f.id for f in findings] == ["PROV08"]
    assert "different bundle" in findings[0].message


def test_a_stale_run_with_a_missing_evaluation_file_is_no_traceback(repo):
    write(
        repo,
        "regen/runs/2026-11-23-x/run.toml",
        f'unit = "core.calc"\nstatus = "completed"\nstarted = "2026-11-23T14:08:35Z"\n'
        f'[inputs]\nbundle_sha256 = "{"0" * 64}"\n',
    )
    (repo / "tests/test_regen_eval_calc.py").unlink()
    assert "EVAL01" in ids(unit_findings(repo))


def test_the_run_records_are_parsed_once_per_run_checks(repo, monkeypatch):
    """Every run.toml is read once for all units, not once per unit."""
    write(repo, "regen/units/core.other.toml", 'summary = "x"\npace = "fast"\n')
    write(repo, "src/samplepkg/core/other.py", "X = 1\n")
    calls = []
    original = checks_module._read_runs
    monkeypatch.setattr(
        checks_module, "_read_runs", lambda root: calls.append(root) or original(root)
    )
    run_checks(load_spec(repo), today=TODAY)
    assert len(calls) == 1


def test_external_consumers_are_not_checked_against_the_tree(repo):
    with (repo / UNIT_FILE).open("a", encoding="utf-8") as fh:
        fh.write(
            '\n[[consumers]]\nref = "downstream:src/use.py"\nkind = "external"\nnote = "x"\n'
        )
    assert unit_findings(repo) == []


def test_evaluation_importing_private_name_is_eval05(repo):
    write(
        repo,
        "tests/test_regen_eval_calc.py",
        """
        import pytest

        from samplepkg.core.calc import _helper, add

        pytestmark = pytest.mark.regen


        def test_add():
            assert add(2, 3) == 5 + _helper() - 1
        """,
    )
    (found,) = unit_findings(repo)
    assert (found.id, found.path, found.line) == (
        "EVAL05",
        "tests/test_regen_eval_calc.py",
        3,
    )
    assert "'_helper'" in found.message and UNIT_NAME in found.message


def test_undeclared_dependency_and_unused_depends_on(repo):
    write(repo, "src/samplepkg/core/other.py", "X = 1\n")
    path = repo / "src/samplepkg/core/calc.py"
    path.write_text("from samplepkg.core.other import X\n" + path.read_text())
    (found,) = unit_findings(repo)
    assert (found.id, found.path, found.line) == (
        "COMPILE07",
        "src/samplepkg/core/calc.py",
        1,
    )
    edit(repo, UNIT_FILE, "depends_on = []", 'depends_on = ["samplepkg.core.other"]')
    assert unit_findings(repo) == []
    path.write_text('"""Calculator."""\n\n\ndef add(a, b):\n    return a + b\n')
    findings = unit_findings(repo)
    assert [(f.id, f.level) for f in findings] == [("COMPACT04", "warning")]


def test_a_unit_whose_module_is_missing_ends_its_check(repo):
    (repo / "src/samplepkg/core/calc.py").unlink()
    findings = unit_findings(repo)
    assert ids(findings) == ["COMPILE05"]  # returns early: nothing else to check


def test_provenance_unknown_decision_bad_evidence_and_review(repo):
    edit(repo, UNIT_FILE, 'decisions = ["why-add"]', 'decisions = ["nope"]')
    edit(repo, DECISION_FILE, "file:src/samplepkg/core/calc.py", "file:missing.py")
    edit(repo, DECISION_FILE, "2099-01-01", "2026-01-02")
    assert ids(unit_findings(repo)) == ["PROV01"]
    findings = check_decisions(load_spec(repo), today=TODAY)
    assert ids(findings) == ["PROV03"]
    assert ids(findings, "warning") == ["COMPACT06", "PROV06"]


def test_superseded_decision_is_prov07_and_expired_is_not_reviewed(repo):
    edit(repo, DECISION_FILE, 'status = "active"', 'status = "superseded"')
    findings = unit_findings(repo)
    assert [(f.id, f.level) for f in findings] == [("PROV07", "warning")]
    edit(repo, DECISION_FILE, "2099-01-01", "2020-01-01")
    assert "PROV06" not in ids(check_decisions(load_spec(repo), TODAY), "warning")
    # A decision that is not active is not an orphan either.
    write(repo, "regen/decisions/old.toml", (repo / DECISION_FILE).read_text())
    assert "COMPACT06" not in ids(check_decisions(load_spec(repo), TODAY), "warning")


def test_architecture_cites_unknown_decision(repo):
    edit(repo, ARCH_FILE, "decisions = []", 'decisions = ["ghost"]')
    findings = check_decisions(load_spec(repo), today=TODAY)
    assert [(f.id, f.path) for f in findings] == [("PROV02", ARCH_FILE)]


def test_evidence_prefix_message(repo):
    edit(
        repo,
        DECISION_FILE,
        'evidence = ["file:src/samplepkg/core/calc.py"]',
        'evidence = ["url:https://example.org", "weird:thing"]',
    )
    findings = check_decisions(load_spec(repo), today=TODAY)
    assert [(f.id, f.message) for f in findings] == [
        ("PROV05", "evidence 'weird:thing' has an unknown prefix")
    ]
