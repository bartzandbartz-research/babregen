# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of the command ``babregen coding`` (exit codes and output).

The tests build a parser of their own from the module of the command, so they do not
depend on the order of the commands in ``--help``. Every datum is a fixture; the rater is
``fixture-rater``.
"""

from __future__ import annotations

import argparse
import re
import sys

import pytest
from coding_project import (
    RUN_NAME,
    download,
    final_answers,
    make_project,
    own_answers,
    page_hash,
    valid_proposal,
    write_proposal,
)

from babregen import __version__
from babregen._tools import ConfigurationError
from babregen.commands import coding as command
from babregen.judge import sha256
from babregen.review import _engine
from babregen.spec import load_spec

pytestmark = pytest.mark.regen


@pytest.fixture
def project(tmp_path):
    return make_project(tmp_path)


def run(project, capsys, *argv) -> tuple[int, str, str]:
    """Parse with a parser of our own, run the handler as ``cli.main`` does."""
    parser = argparse.ArgumentParser(prog="babregen")
    command.register(parser.add_subparsers(dest="command", required=True))
    args = parser.parse_args(["coding", *argv])
    assert args.needs_spec is True
    try:
        code = args.handler(args, load_spec(project.root))
    except ConfigurationError as exc:  # what cli.main turns into exit code 2
        print(f"babregen: {exc}", file=sys.stderr)
        code = 2
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def started(project, capsys):
    code, out, _ = run(project, capsys, "start", str(project.coding), str(project.run))
    assert code == 0
    return out


def test_the_command_has_five_subcommands_and_a_place_in_the_help():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command")
    command.register(sub)
    assert command.register.position == 16
    coding = sub.choices["coding"]
    steps = next(
        a for a in coding._actions if isinstance(a, argparse._SubParsersAction)
    )
    assert list(steps.choices) == ["start", "check", "page", "intake", "report"]
    assert coding._defaults["needs_spec"] is True and callable(
        coding._defaults["handler"]
    )


def test_start_prints_what_it_wrote_and_exits_0(project, capsys):
    out = started(project, capsys)
    assert out.splitlines() == [
        "wrote regen/runs/study/coding/coding.toml",
        "wrote regen/runs/study/coding/BRIEF.md",
        "wrote regen/runs/study/coding/BRIEF-CHECK.md",
    ]


def test_start_exits_2_for_a_run_it_refuses_and_for_a_second_start(project, capsys):
    started(project, capsys)
    code, out, err = run(
        project, capsys, "start", str(project.coding), str(project.run)
    )
    assert (code, out) == (2, "") and "is not empty" in err
    code, _, err = run(
        project, capsys, "start", str(project.root / "elsewhere"), str(project.run)
    )
    assert code == 2 and "below regen/runs" in err


def test_start_without_a_run_exits_2_and_says_that_nothing_is_to_code(project, capsys):
    code, out, err = run(project, capsys, "start", str(project.coding))
    assert (code, out) == (2, "")
    assert "no run directory was given" in err and "nothing to code" in err
    assert not project.coding.exists()


def test_check_prints_ok_or_the_problems_with_exit_0_or_1(project, capsys):
    started(project, capsys)
    assert run(project, capsys, "check", str(project.coding))[:2] == (0, "ok\n")
    data = valid_proposal(project)
    data["group"][0]["quote"][1]["text"] = "not in the file at all"
    write_proposal(project, data)
    # before the own answers are in, the check of the directory reads no proposal
    assert run(project, capsys, "check", str(project.coding))[:2] == (0, "ok\n")
    # the check of a named run is what the agent that writes the proposal runs
    code, out, err = run(project, capsys, "check", str(project.coding), RUN_NAME)
    assert code == 1 and err == ""
    (line,) = out.splitlines()
    assert re.fullmatch(
        rf"regen/runs/study/coding/proposals/{RUN_NAME}\.toml:\d+: group 1, quote 2: .*",
        line,
    )
    code, _, err = run(project, capsys, "check", str(project.coding), "nope")
    assert code == 2 and "no run named nope" in err


def test_check_exits_2_when_nothing_was_started(project, capsys):
    code, out, err = run(project, capsys, "check", str(project.coding))
    assert (code, out) == (2, "") and "no coding.toml" in err


def test_page_writes_the_first_page_and_needs_no_proposal(project, capsys):
    started(project, capsys)
    code, out, _ = run(project, capsys, "page", str(project.coding))
    assert code == 0
    (line,) = out.splitlines()
    page = project.coding / "coding-own.html"
    assert line == (
        "wrote regen/runs/study/coding/coding-own.html (stage own, "
        f"{len(page.read_bytes())} bytes)"
    )
    # a proposal that fails changes nothing about the first page
    data = valid_proposal(project)
    data["group"][0]["quote"][1]["text"] = "not in the file at all"
    write_proposal(project, data)
    assert run(project, capsys, "page", str(project.coding))[0] == 0
    assert run(project, capsys, "check", str(project.coding))[:2] == (0, "ok\n")


def test_page_takes_the_name_of_the_coder_and_the_check_accepts_the_page(
    project, capsys
):
    started(project, capsys)
    code, _, _ = run(project, capsys, "page", str(project.coding), "--rater", "Ada <b>")
    assert code == 0
    text = (project.coding / "coding-own.html").read_text()
    assert 'data-meta="coder" value="Ada &lt;b&gt;">' in text
    assert run(project, capsys, "check", str(project.coding))[:2] == (0, "ok\n")
    # a second call verifies the page and names the size of the file, with the name in it
    code, out, _ = run(project, capsys, "page", str(project.coding))
    size = len((project.coding / "coding-own.html").read_bytes())
    assert code == 0 and f"(stage own, {size} bytes)" in out


def test_page_without_the_option_leaves_the_field_empty(project, capsys):
    started(project, capsys)
    assert run(project, capsys, "page", str(project.coding))[0] == 0
    text = (project.coding / "coding-own.html").read_text()
    assert 'data-meta="coder">' in text


def test_the_two_stages_from_page_to_intake_and_the_commits_between(
    project, capsys, tmp_path
):
    started(project, capsys)
    digest = sha256(write_proposal(project))
    own = download(tmp_path, own_answers(project, page_hash(project, "own")))
    code, out, _ = run(project, capsys, "intake", str(project.coding), str(own))
    lines = out.splitlines()
    assert code == 0 and lines[0] == "took in answers-own.toml: 1 answers"
    assert lines[1] == "wrote regen/runs/study/coding/answers-own.toml"
    assert lines[2].startswith("next: commit answers-own.toml")
    assert (project.coding / "answers-own.toml").read_bytes() == own.read_bytes()
    # the second page waits for the commit
    code, out, err = run(project, capsys, "page", str(project.coding))
    assert (code, out) == (2, "") and "commit it first" in err
    code, out, _ = run(project, capsys, "check", str(project.coding))
    assert code == 0 and out.splitlines() == [
        "note: regen/runs/study/coding/answers-own.toml: not yet committed",
        "ok",
    ]
    project.commit("answers-own.toml")
    code, out, _ = run(project, capsys, "page", str(project.coding))
    assert code == 0 and "(stage final, " in out
    data = final_answers(
        project,
        page_hash(project, "final"),
        sha256(project.coding / "answers-own.toml"),
        digest,
    )
    final = download(tmp_path, data)
    code, out, _ = run(project, capsys, "intake", str(project.coding), str(final))
    lines = out.splitlines()
    assert code == 0 and lines[0].startswith("run ") and RUN_NAME in lines[1]
    assert lines[2] == "wrote regen/runs/study/coding/answers-final.toml"
    assert lines[3] == "next: commit answers-final.toml"
    code, out, err = run(project, capsys, "intake", str(project.coding), str(final))
    assert (code, out) == (2, "") and "a stage is taken in once" in err
    project.commit("answers-final.toml")
    assert run(project, capsys, "check", str(project.coding))[:2] == (0, "ok\n")
    code, _, err = run(project, capsys, "page", str(project.coding))
    assert code == 2 and "both stages are taken in" in err


def test_report_prints_the_comparison_with_the_proposal_only_after_the_final_answers(
    project, capsys, tmp_path
):
    started(project, capsys)
    digest = sha256(write_proposal(project))
    own = download(tmp_path, own_answers(project, page_hash(project, "own")))
    assert run(project, capsys, "intake", str(project.coding), str(own))[0] == 0
    project.commit("answers-own.toml")
    code, out, _ = run(project, capsys, "report", str(project.coding))
    assert code == 0 and "answers in their order" in out
    assert "answers and proposals" not in out and "followed" not in out
    assert run(project, capsys, "page", str(project.coding))[0] == 0
    data = final_answers(
        project,
        page_hash(project, "final"),
        sha256(project.coding / "answers-own.toml"),
        digest,
    )
    final = download(tmp_path, data)
    code, taken, _ = run(project, capsys, "intake", str(project.coding), str(final))
    assert code == 0
    code, out, _ = run(project, capsys, "report", str(project.coding))
    assert code == 0
    report, _, block = out.partition("\nanswers and proposals\n")
    assert "what follows" in report and "followed" not in report
    header, row, legend = block.splitlines()
    assert [header, row] == taken.splitlines()[:2]
    assert legend.startswith("followed: the final category is that of the proposal")


def test_page_exits_1_for_a_failing_proposal_and_2_without_a_proposal(
    project, capsys, tmp_path
):
    started(project, capsys)
    own = download(tmp_path, own_answers(project, page_hash(project, "own")))
    assert run(project, capsys, "intake", str(project.coding), str(own))[0] == 0
    project.commit("answers-own.toml")
    code, _, err = run(project, capsys, "page", str(project.coding))
    assert code == 2 and "no run has a proposal" in err
    data = valid_proposal(project)
    data["group"][0]["quote"][1]["text"] = "not in the file at all"
    write_proposal(project, data)
    code, out, _ = run(project, capsys, "page", str(project.coding))
    assert code == 1 and "group 1, quote 2" in out and "wrote" not in out
    assert not (project.coding / "coding-final.html").exists()


def test_check_prints_the_note_of_another_version_and_the_commands_refuse_it(
    project, capsys, tmp_path, monkeypatch
):
    started(project, capsys)
    own = download(tmp_path, own_answers(project, page_hash(project, "own")))
    assert run(project, capsys, "intake", str(project.coding), str(own))[0] == 0
    project.commit("answers-own.toml")
    monkeypatch.setattr(_engine, "__version__", "9.9.9")
    code, out, _ = run(project, capsys, "check", str(project.coding))
    assert code == 0
    first, last = out.splitlines()
    assert first.startswith(
        f"note: the session was started with babregen {__version__}"
    )
    assert last == "ok"
    assert run(project, capsys, "page", str(project.coding))[0] == 2
    assert run(project, capsys, "intake", str(project.coding), str(own))[0] == 2


def test_intake_exits_1_for_invalid_answers_and_2_for_a_missing_file(
    project, capsys, tmp_path
):
    started(project, capsys)
    write_proposal(project)
    file = download(tmp_path, own_answers(project, "0" * 64))
    code, out, _ = run(project, capsys, "intake", str(project.coding), str(file))
    assert code == 1 and f"{file}:" in out and "page_sha256" in out
    assert not (project.coding / "answers.toml").exists()
    code, _, err = run(
        project, capsys, "intake", str(project.coding), str(tmp_path / "none.toml")
    )
    assert code == 2 and "cannot read the file" in err


def test_main_finds_the_command_by_itself_and_maps_errors_to_exit_2(
    project, capsys, monkeypatch
):
    from babregen.cli import main

    monkeypatch.chdir(project.root)
    assert (
        main(
            [
                "coding",
                "start",
                "regen/runs/study/coding",
                f"regen/runs/study/{RUN_NAME}",
            ]
        )
        == 0
    )
    assert main(["coding", "check", "regen/runs/study/coding"]) == 0
    assert main(["coding", "check", "regen/runs/study/elsewhere"]) == 2
    out = capsys.readouterr()
    assert "ok" in out.out and "no coding.toml" in out.err
