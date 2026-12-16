# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of the unit babregen.redraft (regen/units/redraft.toml).

They bind to the public names of the module and to the command ``babregen redraft``.
Every repository is the sample repository, committed into a temporary git repository.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from conftest import UNIT_FILE, edit, git, write

from babregen import make_sample_repo
from babregen._tools import ConfigurationError
from babregen.checks import Finding
from babregen.cli import main
from babregen.redraft import (
    FORMAT,
    DraftComparison,
    compare_draft,
    redraft,
    redraft_cells,
    redraft_commit,
    redraft_document,
    redraft_lines,
    redraft_table,
)
from babregen.spec import SpecError

pytestmark = pytest.mark.regen

UNIT = "samplepkg.core.calc"
FIELDS = [
    "unit",
    "pace",
    "commit",
    "keys",
    "public_same",
    "depends_same",
    "roles_same",
    "kinds_same",
    "dependent_files",
    "dependent_found",
    "missed",
    "undeclared",
    "test_files",
    "test_files_found",
    "notes",
    "draft_notes",
    "intent_items",
    "draft_intent_items",
    "summary_same",
    "lines",
    "draft_lines",
    "errors",
    "warnings",
    "draft_summary",
]
RECORD = """\
summary = "Adds   numbers."
pace = "slow"
public = ["add"]
depends_on = []
unit_tests = ["tests/test_calc.py"]
evaluations = ["tests/test_regen_eval_calc.py"]

[[intent]]
id = "C-1"
scope = "add"
invariant = "i"
reason = "r"

[[consumers]]
ref = "src/a.py"
kind = "code"
note = "uses add"

[[consumers]]
ref = "other:b.py"
kind = "external"
note = ""
"""
DRAFT = """\
summary = "Adds numbers."
pace = "slow"
public = ["add"]
depends_on = []
unit_tests = ["tests/test_calc.py"]
evaluations = ["tests/test_regen_eval_calc.py"]

[[consumers]]
ref = "src/a.py"
kind = "code"
note = ""

[[consumers]]
ref = "scripts/c.py"
kind = "code"
note = ""
"""


def committed(root: Path) -> Path:
    """The sample repository as a git repository with one commit."""
    git(root, "init", "-q")
    git(root, "add", ".")
    git(root, "commit", "-q", "-m", "init")
    return root


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    return committed(make_sample_repo(tmp_path / "demo"))


def status(root: Path) -> str:
    return git(root, "status", "--porcelain", "--untracked-files=all")


def test_the_draft_of_the_sample_unit_is_compared_with_its_record(repo):
    (row,) = redraft(repo)
    assert isinstance(row, DraftComparison)
    assert row.commit == git(repo, "rev-parse", "HEAD") and len(row.commit) == 40
    assert (row.unit, row.pace) == (UNIT, "fast")
    assert row.keys == (
        "consumers",
        "depends_on",
        "evaluations",
        "pace",
        "public",
        "summary",
        "unit_tests",
    )
    assert (row.public_same, row.depends_same) == (True, True)
    assert (row.roles_same, row.kinds_same) == (True, True)
    assert (row.dependent_files, row.dependent_found) == (3, 3)
    assert (row.missed, row.undeclared) == ((), ())
    assert (row.test_files, row.test_files_found) == (1, 1)
    assert (row.notes, row.draft_notes) == (2, 0)
    assert (row.intent_items, row.draft_intent_items) == (1, 0)
    assert row.summary_same is False
    assert (row.lines, row.draft_lines) == (23, 35)
    assert row.errors == ("INTENT01",)
    assert row.warnings == {"COMPACT05": 1}


def test_a_summary_that_differs_in_whitespace_only_is_the_same():
    row = compare_draft("p.m", RECORD, DRAFT, [], "0" * 40)
    assert row.summary_same is True


def test_the_row_holds_the_summary_of_the_draft_with_its_whitespace_collapsed():
    draft = DRAFT.replace(
        'summary = "Adds numbers."', 'summary = "Adds  two\\n numbers."'
    )
    row = compare_draft("p.m", RECORD, draft, [], "0" * 40)
    assert row.draft_summary == "Adds two numbers." and row.summary_same is False


def test_a_consumer_note_is_counted_in_the_record_and_not_in_the_draft():
    row = compare_draft("p.m", RECORD, DRAFT, [], "0" * 40)
    assert (row.notes, row.draft_notes) == (1, 0)
    assert (row.intent_items, row.draft_intent_items) == (1, 0)
    assert row.pace == "slow" and row.commit == "0" * 40


def test_files_inside_the_repository_are_counted_without_external_consumers():
    row = compare_draft("p.m", RECORD, DRAFT, [], "0" * 40)
    # src/a.py, the unit test and the evaluation file; "other:b.py" is external
    assert (row.dependent_files, row.dependent_found) == (3, 3)
    assert (row.test_files, row.test_files_found) == (2, 2)
    assert row.missed == () and row.undeclared == ("scripts/c.py",)
    assert row.kinds_same is False and row.roles_same is True


def test_a_file_of_the_record_that_the_draft_lacks_is_missed():
    draft = DRAFT.replace('unit_tests = ["tests/test_calc.py"]', "unit_tests = []")
    row = compare_draft("p.m", RECORD, draft, [], "0" * 40)
    assert row.missed == ("tests/test_calc.py",)
    assert (row.dependent_files, row.dependent_found) == (3, 2)
    assert (row.test_files, row.test_files_found) == (2, 1)
    assert row.roles_same is False


def test_errors_are_sorted_ids_and_warnings_count_per_id():
    found = [
        Finding("warning", "COMPACT05", "r.toml", None, "w"),
        Finding("error", "INTENT01", "r.toml", 1, "e"),
        Finding("warning", "COMPACT05", "r.toml", None, "w"),
        Finding("error", "COMPILE01", "r.toml", 2, "e"),
        Finding("warning", "COMPACT01", "r.toml", None, "w"),
    ]
    row = compare_draft("p.m", RECORD, DRAFT, found, "0" * 40)
    assert row.errors == ("COMPILE01", "INTENT01")
    assert row.warnings == {"COMPACT01": 1, "COMPACT05": 2}


def test_a_file_that_imports_the_module_but_is_not_in_the_record_is_undeclared(repo):
    write(repo, "scripts/use_it.py", "from samplepkg.core.calc import add\n")
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "script")
    (row,) = redraft(repo, [UNIT])
    assert row.undeclared == ("scripts/use_it.py",)
    assert row.missed == ()
    assert (row.dependent_files, row.dependent_found) == (3, 3)


def test_a_declared_file_that_the_tree_does_not_show_is_missed(repo):
    write(repo, "docs/other.qmd", "nothing about the module here\n")
    edit(
        repo,
        UNIT_FILE,
        "[[consumers]]",
        '[[consumers]]\nref = "docs/other.qmd"\nkind = "doc"\nnote = "x"\n\n[[consumers]]',
    )
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "other")
    (row,) = redraft(repo, ["calc"])
    assert row.missed == ("docs/other.qmd",)
    assert (row.dependent_files, row.dependent_found) == (4, 3)
    assert row.kinds_same is False


def test_neither_the_tree_nor_the_record_nor_the_repository_changes(repo):
    record = repo / UNIT_FILE
    edit(repo, UNIT_FILE, 'summary = "Adds numbers."', 'summary = "Edited."')
    write(repo, "notes.txt", "untracked\n")
    before = (status(repo), record.read_bytes(), git(repo, "worktree", "list"))
    rows = redraft(repo)
    assert (status(repo), record.read_bytes(), git(repo, "worktree", "list")) == before
    assert status(repo) == "M regen/units/core.calc.toml\n?? notes.txt"
    # the commit is compared, not the edited record of the working tree
    assert rows[0].lines == 23 and rows[0].summary_same is False
    assert main(["--root", str(repo), "redraft"]) == 0
    assert (status(repo), record.read_bytes()) == before[:2]


def test_the_record_of_the_commit_is_compared_and_it_defaults_to_head(repo):
    first = git(repo, "rev-parse", "HEAD")
    edit(repo, UNIT_FILE, 'pace = "fast"', 'pace = "slow"')
    git(repo, "commit", "-qam", "slow")
    second = git(repo, "rev-parse", "HEAD")
    assert [(r.pace, r.commit) for r in redraft(repo)] == [("slow", second)]
    assert [(r.pace, r.commit) for r in redraft(repo, commit=first)] == [
        ("fast", first)
    ]
    assert [(r.pace, r.commit) for r in redraft(repo, commit="HEAD~1")] == [
        ("fast", first)
    ]


def test_units_are_taken_in_the_order_given_and_each_record_is_restored(repo, capsys):
    main(["--root", str(repo), "new-unit", "app.main", "--pace", "fast"])
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "second unit")
    capsys.readouterr()
    everything = redraft(repo)
    assert [r.unit for r in everything] == ["samplepkg.app.main", UNIT]
    ordered = redraft(repo, ["calc", "samplepkg.app.main"])
    assert [r.unit for r in ordered] == [UNIT, "samplepkg.app.main"]
    assert ordered[0] == everything[1] and ordered[1] == everything[0]
    # the check of one draft sees the other record again
    assert all(r.errors == ("INTENT01",) for r in everything)


def test_an_unknown_unit_and_an_unknown_commit_are_errors_of_the_input(repo):
    with pytest.raises(SpecError, match="unknown unit 'nope'"):
        redraft(repo, ["nope"])
    with pytest.raises(ConfigurationError):
        redraft(repo, commit="no-such-commit")
    with pytest.raises(ConfigurationError, match="begin with"):
        redraft_commit(repo, "--all")
    assert main(["--root", str(repo), "redraft", "nope"]) == 2
    assert main(["--root", str(repo), "redraft", "--at", "no-such-commit"]) == 2


def test_a_project_outside_a_git_repository_is_an_error_of_the_input(tmp_path, capsys):
    root = make_sample_repo(tmp_path / "plain")
    with pytest.raises(ConfigurationError):
        redraft(root)
    assert main(["--root", str(root), "redraft"]) == 2
    assert "babregen:" in capsys.readouterr().err


def test_a_project_in_a_subfolder_of_a_repository_is_compared(tmp_path):
    outer = tmp_path / "outer"
    outer.mkdir()
    root = make_sample_repo(outer / "demo")
    committed(outer)
    (row,) = redraft(root)
    assert row.unit == UNIT and row.dependent_found == 3


def test_the_table_has_the_columns_of_the_report_and_n_of_m_cells(repo):
    rows = redraft(repo)
    table = redraft_table(rows)
    assert table.splitlines()[:3] == [
        (
            "| unit | public names | dependencies | dependent files | test files | notes "
            "| intent items | lines |"
        ),
        "|---|---|---|---:|---:|---:|---:|---:|",
        f"| {UNIT} | same | same | 3 of 3 | 1 of 1 | 0 of 2 | 0 of 1 | 35 of 23 |",
    ]
    assert not table.endswith("\n")


def test_every_unit_has_a_line_of_check_ids_and_of_its_gaps(repo):
    (row,) = redraft(repo)
    assert row.errors == ("INTENT01",) and row.warnings == {"COMPACT05": 1}
    assert redraft_table([row]).splitlines()[3:] == [
        "",
        f"{UNIT}: errors INTENT01. Warnings COMPACT05 (1).",
    ]
    write(repo, "scripts/use_it.py", "from samplepkg.core.calc import add\n")
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "script")
    assert redraft_table(redraft(repo)).splitlines()[-1] == (
        f"{UNIT}: errors INTENT01. Warnings COMPACT05 (1). "
        "Undeclared: scripts/use_it.py."
    )
    clean = compare_draft("p.m", DRAFT, DRAFT, [], "0" * 40)
    assert redraft_table([clean]).splitlines()[3:] == [
        "",
        "p.m: errors none. Warnings none.",
    ]
    many = [
        Finding("error", "INTENT01", "r.toml", 1, "e"),
        Finding("error", "EVAL01", "r.toml", 1, "e"),
        *[Finding("warning", "COMPACT05", "r.toml", 1, "w")] * 3,
        Finding("warning", "COMPACT01", "r.toml", 1, "w"),
    ]
    busy = compare_draft("p.m", RECORD, DRAFT, many, "0" * 40)
    assert redraft_table([busy]).splitlines()[-1] == (
        "p.m: errors EVAL01, INTENT01. Warnings COMPACT01 (1), COMPACT05 (3). "
        "Undeclared: scripts/c.py."
    )
    lacking = compare_draft("p.m", DRAFT, RECORD, [], "0" * 40)
    assert redraft_table([lacking]).splitlines()[-1] == (
        "p.m: errors none. Warnings none. Missed: scripts/c.py. Undeclared: other:b.py."
    )


def test_the_table_is_made_of_the_cells_and_the_lines(repo):
    rows = redraft(repo)
    cells = redraft_cells(rows)
    assert cells[0] == [
        "unit",
        "public names",
        "dependencies",
        "dependent files",
        "test files",
        "notes",
        "intent items",
        "lines",
    ]
    assert cells[1:] == [
        [UNIT, "same", "same", "3 of 3", "1 of 1", "0 of 2", "0 of 1", "35 of 23"]
    ]
    assert redraft_lines(rows) == [f"{UNIT}: errors INTENT01. Warnings COMPACT05 (1)."]
    assert redraft_cells([]) == cells[:1] and redraft_lines([]) == []
    assert redraft_table(rows).splitlines() == [
        "| " + " | ".join(cells[0]) + " |",
        "|---|---|---|---:|---:|---:|---:|---:|",
        "| " + " | ".join(cells[1]) + " |",
        "",
        *redraft_lines(rows),
    ]
    assert redraft_table([]).splitlines() == redraft_table([]).splitlines()[:2]


def test_the_command_prints_the_table(repo, capsys):
    assert main(["--root", str(repo), "redraft"]) == 0
    assert capsys.readouterr().out == redraft_table(redraft(repo)) + "\n"


def test_the_document_has_the_format_the_commit_and_every_field_in_order(repo):
    rows = redraft(repo)
    document = redraft_document(rows[0].commit, rows)
    assert list(document) == ["format", "commit", "units"]
    assert document["format"] == FORMAT == 1
    assert document["commit"] == rows[0].commit
    assert list(document["units"][0]) == FIELDS
    assert json.loads(json.dumps(document)) == document


def test_the_json_output_of_the_command_is_the_document(repo, capsys):
    assert main(["--root", str(repo), "redraft", "--format", "json"]) == 0
    document = json.loads(capsys.readouterr().out)
    assert list(document) == ["format", "commit", "units"]
    (unit,) = document["units"]
    assert list(unit) == FIELDS
    assert unit["keys"][0] == "consumers" and unit["errors"] == ["INTENT01"]
    assert unit["warnings"] == {"COMPACT05": 1} and unit["missed"] == []
    assert document["commit"] == unit["commit"] == git(repo, "rev-parse", "HEAD")


def test_a_failed_json_run_prints_the_error_document(repo, capsys):
    assert main(["--root", str(repo), "redraft", "nope", "--format", "json"]) == 2
    assert "unknown unit" in json.loads(capsys.readouterr().out)["error"]["message"]


def commit_change(root: Path, *paths: str, remove: bool = False, edits=()) -> None:
    """Commit edits, or the removal of files that stay on disk, so the root is still found."""
    for rel, old, new in edits:
        edit(root, rel, old, new)
    for rel in paths:
        git(root, "rm", "-q", "--cached", rel)
    git(root, "commit", "-q", "-am", "change")


BROKEN = {
    "an architecture file": lambda r: commit_change(
        r, "regen/architecture.toml", remove=True
    ),
    "a module file": lambda r: commit_change(
        r, "src/samplepkg/core/calc.py", remove=True
    ),
    "a record that cannot be drafted": lambda r: commit_change(
        r, edits=[("regen/units/core.calc.toml", 'pace = "fast"\n', "")]
    ),
    "a record with a consumer that has no kind": lambda r: commit_change(
        r, edits=[("regen/units/core.calc.toml", 'kind = "code"\n', "")]
    ),
}


@pytest.mark.parametrize("what", list(BROKEN))
def test_a_commit_that_cannot_be_drafted_is_a_configuration_error_without_a_temporary_path(
    repo, capsys, what
):
    BROKEN[what](repo)
    with pytest.raises((ConfigurationError, SpecError)) as raised:
        redraft(repo)
    text = str(raised.value)
    assert text and "/tmp" not in text and "/var/" not in text and str(repo) not in text
    assert "Errno" not in text and "Traceback" not in text
    assert main(["--root", str(repo), "redraft"]) == 2
    err = capsys.readouterr().err
    assert err.startswith("babregen: ") and err.count("\n") == 1
    assert "Errno" not in err and "/var/" not in err


def test_a_record_that_the_comparison_cannot_read_is_a_configuration_error(
    repo, monkeypatch
):
    import babregen.redraft as module

    def broken(*args):
        raise KeyError("pace")

    monkeypatch.setattr(module, "compare_draft", broken)
    with pytest.raises(ConfigurationError) as raised:
        redraft(repo)
    assert str(raised.value).startswith(f"{UNIT}: the record at commit ")
    assert "cannot be compared" in str(raised.value) and str(repo) not in str(
        raised.value
    )
