# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of reading a run directory (`babregen.review.runs`) and git.

The run is a fixture: the real output of ``babregen score`` for a rejected candidate.
"""

from __future__ import annotations

import shutil
import textwrap
from pathlib import Path

import pytest
from conftest import git
from review_data import FIXTURES, with_skips

from babregen import _git, make_sample_repo
from babregen._pytest_runner import SKIPPED as RUNNER_SKIPPED
from babregen._pytest_runner import SUMMARY as RUNNER_SUMMARY
from babregen._tools import ConfigurationError
from babregen.review.runs import (
    SUMMARY,
    candidate_file,
    dependents_failures,
    evaluation_failures,
    evaluation_outcomes,
    failing_evaluations,
    failure_kind,
    file_at,
    read_run,
    runs_document,
    session_replies,
)

pytestmark = pytest.mark.regen

RUN = FIXTURES / "fibonacci-score-binet"


def test_the_summary_line_is_the_one_the_runner_prints():
    assert SUMMARY == RUNNER_SUMMARY


def test_the_parsed_failures_are_the_failed_and_errors_of_the_attempt():
    run = read_run(RUN)
    final = run.final
    assert final is not None and final.n == run.final_attempt == 1
    failures = evaluation_failures(run)
    assert len(failures) == final.evaluations_failed + final.evaluations_errors == 5
    assert {f.kind for f in failures} == {"FAILED"}
    first = failures[0]
    assert first.nodeid.endswith("::test_every_value_is_the_sum_of_the_two_before_it")
    assert first.crash[0].startswith("tests/test_regen_eval_fibonacci.py:22: assert ")
    assert len(first.crash) == 4
    assert failures[2].nodeid.endswith("[1.0]")


def test_the_evaluations_that_did_not_run_are_counted_and_listed(tmp_path):
    from babregen.review import runs

    assert runs._SKIPPED == RUNNER_SKIPPED  # the line is the one the judge prints
    copy = tmp_path / "skips"
    shutil.copytree(RUN, copy)
    with_skips(copy)
    run = read_run(copy)
    assert run.final is not None and run.final.evaluations_skipped == 2
    skips = runs.evaluation_skips(run)
    assert [(s.kind, s.nodeid.rsplit("::", 1)[1], s.crash) for s in skips] == [
        ("SKIPPED", "test_the_export", ("skipped: node is not on PATH",)),
        ("SKIPPED", "test_the_import", ()),
    ]
    # the failing evaluations are read as before: the block of the skips ends before them
    assert len(evaluation_failures(run)) == 5
    # a run record of a release before 0.17.0 has no such count and no such block
    old = read_run(RUN)
    assert old.final is not None and old.final.evaluations_skipped == 0
    assert runs.evaluation_skips(old) == () and runs.evaluation_skips(run, 7) == ()


def test_a_run_directory_is_read_as_written():
    run = read_run(RUN)
    assert (run.name, run.protocol, run.unit, run.status) == (
        "fibonacci-score-binet",
        "score",
        "fibonacci",
        "completed",
    )
    assert run.accepted is False and not run.has_report
    assert run.base == "044b1390883b0d58c385dacd9295c4eaad594b20"
    assert len(run.run_sha256) == 64
    assert "evaluations-1.txt" in run.files and "bundle.md" in run.files
    assert run.attempts[0].candidate_class == ""
    assert candidate_file(run, 1) == RUN / "fibonacci-1.py"
    assert candidate_file(run, 2) is None
    assert dependents_failures(run) == ()
    with pytest.raises(ConfigurationError, match="no attempt 7"):
        run.attempt(7)


def test_errors_and_missing_blocks():
    text = (
        "x\nbabregen: failing evaluations\nERROR tests/t.py\n"
        "    ImportError: boom\n    second line\nFAILED tests/t.py::b\n"
    )
    first, second = failing_evaluations(text)
    assert (first.kind, first.nodeid) == ("ERROR", "tests/t.py")
    assert first.crash == ("ImportError: boom", "second line")
    assert (second.kind, second.crash) == ("FAILED", ())
    assert failing_evaluations("3 passed in <time>\n") == ()


def test_the_dependents_that_failed_are_listed(tmp_path: Path):
    run_dir = tmp_path / "r"
    shutil.copytree(RUN, run_dir)
    (run_dir / "dependents.txt").write_text(
        "PASS import x\nFAIL docs example y #1\nPASS z\n", encoding="utf-8"
    )
    assert dependents_failures(read_run(run_dir)) == ("docs example y #1",)


def test_an_unwritten_attempt_and_a_report_are_read(tmp_path: Path):
    (tmp_path / "run.toml").write_text(
        textwrap.dedent(f"""\
            unit = "calc"
            protocol = "regeneration"
            status = "completed"
            accepted = false
            [base]
            commit = "{'a' * 40}"
            [final]
            attempt = 1
            [[attempt]]
            n = 1
            wrote_module = false
            candidate_class = "truncated"
            """),
        encoding="utf-8",
    )
    (tmp_path / "report.md").write_text("gap\n", encoding="utf-8")
    run = read_run(tmp_path)
    assert run.has_report and run.final.candidate_class == "truncated"
    assert not run.final.wrote_module and evaluation_failures(run) == ()


def test_a_directory_without_a_run_record_is_refused(tmp_path: Path):
    with pytest.raises(ConfigurationError, match="cannot read the run record"):
        read_run(tmp_path)
    (tmp_path / "run.toml").write_text('unit = "x"\n', encoding="utf-8")
    with pytest.raises(ConfigurationError, match="not a run record"):
        read_run(tmp_path)


@pytest.fixture()
def nested(tmp_path: Path) -> Path:
    """A git repository whose project is the subfolder ``proj``."""
    top = tmp_path / "top"
    top.mkdir()
    git(top, "init", "-q")
    project = make_sample_repo(top / "proj")
    (top / "outside.txt").write_text("not in the project\n", encoding="utf-8")
    git(top, "add", ".")
    git(top, "commit", "-q", "-m", "one")
    return project


def test_file_at_reads_a_project_in_a_subfolder_at_a_commit(nested: Path):
    first = _git.commit_of(nested)
    path = nested / "regen/architecture.toml"
    path.write_text(path.read_text(encoding="utf-8") + "# changed\n", encoding="utf-8")
    git(nested, "commit", "-qam", "two")
    assert _git.prefix(nested) == "proj/"
    assert "# changed" not in file_at(nested, first, "regen/architecture.toml")
    assert "# changed" in file_at(nested, "HEAD", "regen/architecture.toml")
    with pytest.raises(ConfigurationError, match="not in the repository"):
        file_at(nested, first, "outside.txt")


def test_git_text_is_read_as_utf_8_and_other_bytes_are_a_configuration_error(
    nested: Path, monkeypatch
):
    monkeypatch.setenv("LC_ALL", "C")
    (nested / "latin1.txt").write_bytes("caf\xe9\n".encode("latin-1"))
    (nested / "utf8.txt").write_text("caf\u00e9\n", encoding="utf-8")
    git(nested, "add", ".")
    git(nested, "commit", "-qm", "two")
    assert file_at(nested, "HEAD", "utf8.txt") == "caf\u00e9\n"
    with pytest.raises(ConfigurationError, match="not UTF-8"):
        file_at(nested, "HEAD", "latin1.txt")


def test_the_git_questions_of_the_gate(nested: Path):
    first = _git.commit_of(nested)
    assert len(first) == 40
    assert _git.is_committed_clean(nested, "regen/architecture.toml")
    (nested / "new.txt").write_text("x\n", encoding="utf-8")
    assert not _git.is_committed_clean(nested, "new.txt")  # untracked
    git(nested, "add", "new.txt")
    assert not _git.is_committed_clean(nested, "new.txt")  # staged only
    git(nested, "commit", "-qm", "two")
    assert _git.is_committed_clean(nested, "new.txt")
    (nested / "new.txt").write_text("y\n", encoding="utf-8")
    assert not _git.is_committed_clean(nested, "new.txt")  # modified
    assert _git.is_ancestor(nested, first, "HEAD")
    assert not _git.is_ancestor(nested, "HEAD", first)
    with pytest.raises(ConfigurationError):
        _git.is_ancestor(nested, "no-such-rev")
    with pytest.raises(ConfigurationError):
        _git.commit_of(nested, "no-such-rev")


def test_upstream_contains_follows_a_bare_remote(nested: Path, tmp_path: Path):
    assert _git.upstream_contains(nested, "HEAD") is None
    bare = tmp_path / "remote.git"
    git(tmp_path, "init", "-q", "--bare", str(bare))
    git(nested, "remote", "add", "origin", str(bare))
    git(nested, "push", "-q", "-u", "origin", "HEAD")
    pushed = _git.commit_of(nested)
    assert _git.upstream_contains(nested, pushed) is True
    (nested / "new.txt").write_text("x\n", encoding="utf-8")
    git(nested, "add", "new.txt")
    git(nested, "commit", "-qm", "local only")
    assert _git.upstream_contains(nested, "HEAD") is False
    assert _git.upstream_contains(nested, pushed) is True


def test_not_a_repository_is_a_configuration_error(tmp_path: Path):
    with pytest.raises(ConfigurationError):
        _git.prefix(tmp_path)


def test_the_outcomes_of_an_attempt_are_the_progress_lines_of_pytest(tmp_path: Path):
    run = read_run(RUN)
    marks = evaluation_outcomes(run)
    assert marks == ".FF.FF...F"
    # one mark for each evaluation, and as many failures as the block lists
    final = run.final
    assert final is not None
    assert len(marks) == final.evaluations_passed + final.evaluations_failed
    assert marks.count("F") == len(evaluation_failures(run))
    assert evaluation_outcomes(run, 2) == ""  # no such attempt
    # a long run prints several progress lines; a line after the summary is no progress
    copy = tmp_path / "long"
    shutil.copytree(RUN, copy)
    (copy / "evaluations-1.txt").write_text(
        "..F.s   [ 50%]\n.E.xX   [100%]\n2 failed in <time>\n"
        "babregen: failing evaluations\nFAILED t.py::a\n    t.py:3: boom\n..   [100%]\n"
    )
    assert evaluation_outcomes(read_run(copy)) == "..F.s.E.xX"
    (copy / "evaluations-1.txt").write_text("ImportError: no module\n")
    assert evaluation_outcomes(read_run(copy)) == ""


def test_the_runs_document_lists_the_runs_of_a_directory(tmp_path: Path):
    import json
    import tomllib

    shutil.copytree(RUN, tmp_path / "study" / "b-run")
    shutil.copytree(RUN, tmp_path / "study" / "a-run")
    (tmp_path / "study" / "notes").mkdir()  # no run.toml: no run
    (tmp_path / "study" / "a-run" / "sessions.jsonl").write_text(
        '{"reply": {"choices": [{"text": "first"}]}}\n'
        "not json\n"
        '{"reply": {"choices": [{"message": {"content": "second"}}]}}\n',
        encoding="utf-8",
    )
    document = runs_document(tmp_path / "study")
    assert list(document) == ["format", "directory", "runs"]
    assert document["format"] == 1
    assert [r["name"] for r in document["runs"]] == ["a-run", "b-run"]
    run = document["runs"][0]
    assert list(run) == ["name", "record", "final_attempt", "attempts"]
    loaded = tomllib.loads((RUN / "run.toml").read_text(encoding="utf-8"))
    assert run["record"] == loaded  # as written
    assert run["final_attempt"] == read_run(RUN).final_attempt == 1
    failures = evaluation_failures(read_run(RUN))
    assert failures and run["attempts"] == [
        {
            "n": 1,
            "evaluations_pass": False,
            "failing": [{"kind": f.kind, "nodeid": f.nodeid} for f in failures],
        }
    ]
    assert json.loads(json.dumps(document)) == document
    with_replies = runs_document(tmp_path / "study", replies=True)["runs"]
    assert with_replies[0]["replies"] == ["first", "second"]
    assert with_replies[1]["replies"] == []
    assert session_replies(tmp_path / "study" / "a-run") == ("first", "second")
    with pytest.raises(ConfigurationError, match="not a directory"):
        runs_document(tmp_path / "missing")


def test_an_attempt_passes_if_it_wrote_a_module_and_no_evaluation_failed(
    tmp_path: Path,
):
    def attempt(n, wrote, passed, failed, errors):
        return (
            f"[[attempt]]\nn = {n}\nwrote_module = {str(wrote).lower()}\n"
            f"evaluations_passed = {passed}\nevaluations_failed = {failed}\n"
            f"evaluations_errors = {errors}\n"
        )

    run = tmp_path / "study" / "run"
    run.mkdir(parents=True)
    (run / "run.toml").write_text(
        'unit = "calc"\nprotocol = "regeneration"\nstatus = "completed"\n'
        '[base]\ncommit = "'
        + "a" * 40
        + '"\n[final]\nattempt = 4\n'
        + attempt(1, False, 0, 0, 0)
        + attempt(2, True, 3, 1, 0)
        + attempt(3, True, 3, 0, 1)
        + attempt(4, True, 3, 0, 0)
        + attempt(5, True, 0, 0, 0),
        encoding="utf-8",
    )
    found = runs_document(tmp_path / "study")["runs"][0]
    assert [a["evaluations_pass"] for a in found["attempts"]] == [
        False,
        False,
        False,
        True,
        False,
    ]
    assert found["final_attempt"] == 4
    assert all(a["failing"] == [] for a in found["attempts"])


def kind_run(tmp_path, evaluations: str = "", dependents: str = "", final: bool = True):
    """A rejected run with the given files of its final attempt, the second one."""
    head = 'unit = "calc"\nprotocol = "regeneration"\nstatus = "completed"\n'
    record = head + f'accepted = false\n[base]\ncommit = "{"a" * 40}"\n'
    if final:
        record += "[final]\nattempt = 2\n"
    record += "[[attempt]]\nn = 1\nwrote_module = true\n"
    record += f"[[attempt]]\nn = 2\nwrote_module = {str(final).lower()}\n"
    (tmp_path / "run.toml").write_text(record)
    (tmp_path / "evaluations-1.txt").write_text(
        "babregen: failing evaluations\nFAILED t.py::of_the_first_attempt\n"
    )
    (tmp_path / "evaluations-2.txt").write_text(evaluations)
    (tmp_path / "dependents.txt").write_text(dependents)
    (tmp_path / "unit_tests.txt").write_text(
        "babregen: failing evaluations\nFAILED t.py::a_unit_test\n"
    )
    return read_run(tmp_path)


def test_a_run_without_a_final_module_is_of_the_kind_no_module(tmp_path):
    assert failure_kind(kind_run(tmp_path, final=False)) == ("no module",)


def test_the_kind_is_the_failing_and_skipped_evaluations_without_their_values(
    tmp_path,
):
    text = (
        "babregen: failing evaluations\n"
        "FAILED t.py::b[2.5]\n    t.py:3: assert 1 == 2\n"
        "FAILED t.py::b[[1]-x]\n    t.py:3: assert 1 == 3\n"
        "ERROR t.py::a\n    ValueError: no\n"
        "babregen: skipped evaluations\nSKIPPED t.py::c\n"
    )
    run = kind_run(tmp_path, text, "FAIL scripts/use.py\n")
    assert failure_kind(run) == ("t.py::a", "t.py::b", "t.py::c")


def test_a_run_that_only_a_dependent_rejects_is_named_by_the_dependent(tmp_path):
    lines = "PASS a\nFAIL docs/b\n    Traceback\nFAIL a/use.py\n"
    run = kind_run(tmp_path, "5 passed\n", lines)
    assert failure_kind(run) == ("dependent: a/use.py", "dependent: docs/b")


def test_a_run_that_lists_no_failure_says_so(tmp_path):
    run = kind_run(tmp_path, "the evaluations did not end within 60 s\n", "PASS a\n")
    assert failure_kind(run) == ("no failure is listed",)
