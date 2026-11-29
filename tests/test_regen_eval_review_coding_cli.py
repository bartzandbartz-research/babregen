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
    answers,
    make_project,
    valid_proposal,
    write_proposal,
)

from babregen import __version__
from babregen._tools import ConfigurationError
from babregen.commands import coding as command
from babregen.judge import sha256
from babregen.review import _engine, dump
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


def test_the_command_has_four_subcommands_and_a_place_in_the_help():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command")
    command.register(sub)
    assert command.register.position == 16
    coding = sub.choices["coding"]
    steps = next(
        a for a in coding._actions if isinstance(a, argparse._SubParsersAction)
    )
    assert list(steps.choices) == ["start", "check", "page", "intake"]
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


def test_check_prints_ok_or_the_problems_with_exit_0_or_1(project, capsys):
    started(project, capsys)
    assert run(project, capsys, "check", str(project.coding))[:2] == (0, "ok\n")
    data = valid_proposal(project)
    data["group"][0]["quote"][1]["text"] = "not in the file at all"
    write_proposal(project, data)
    code, out, err = run(project, capsys, "check", str(project.coding))
    assert code == 1 and err == ""
    (line,) = out.splitlines()
    assert re.fullmatch(
        rf"regen/runs/study/coding/proposals/{RUN_NAME}\.toml:\d+: group 1, quote 2: .*",
        line,
    )
    # one run only
    assert run(project, capsys, "check", str(project.coding), RUN_NAME)[0] == 1
    code, _, err = run(project, capsys, "check", str(project.coding), "nope")
    assert code == 2 and "no run named nope" in err


def test_check_exits_2_when_nothing_was_started(project, capsys):
    code, out, err = run(project, capsys, "check", str(project.coding))
    assert (code, out) == (2, "") and "no coding.toml" in err


def test_page_writes_the_page_exits_1_for_a_failing_proposal_and_never_overwrites_with_it(
    project, capsys
):
    started(project, capsys)
    write_proposal(project)
    code, out, _ = run(project, capsys, "page", str(project.coding))
    assert (code, out) == (0, "wrote regen/runs/study/coding/coding.html\n")
    page = (project.coding / "coding.html").read_text()
    data = valid_proposal(project)
    data["group"][0]["quote"][1]["text"] = "not in the file at all"
    write_proposal(project, data)
    code, out, _ = run(project, capsys, "page", str(project.coding))
    assert code == 1 and "group 1, quote 2" in out and "wrote" not in out
    assert (project.coding / "coding.html").read_text() == page


def test_intake_copies_prints_the_summary_and_refuses_a_second_time(
    project, capsys, tmp_path
):
    started(project, capsys)
    digest = sha256(write_proposal(project))
    run(project, capsys, "page", str(project.coding))
    page = (project.coding / "coding.html").read_text()
    page_hash = re.search(r'name="page-sha256" content="([0-9a-f]{64})"', page).group(1)
    file = tmp_path / "coding-download.toml"
    file.write_text(dump("coding-answers", answers(project, page_hash, digest)))
    code, out, _ = run(project, capsys, "intake", str(project.coding), str(file))
    assert code == 0
    assert out.splitlines()[0].startswith("run ") and RUN_NAME in out
    assert out.splitlines()[-1] == f"wrote {project.coding}/answers.toml"
    assert (project.coding / "answers.toml").read_bytes() == file.read_bytes()
    code, out, err = run(project, capsys, "intake", str(project.coding), str(file))
    assert (code, out) == (2, "") and "an intake is taken once" in err
    assert run(project, capsys, "check", str(project.coding))[:2] == (0, "ok\n")


def test_check_prints_the_note_of_another_version_and_the_commands_refuse_it(
    project, capsys, tmp_path, monkeypatch
):
    started(project, capsys)
    digest = sha256(write_proposal(project))
    run(project, capsys, "page", str(project.coding))
    page = (project.coding / "coding.html").read_text()
    page_hash = re.search(r'name="page-sha256" content="([0-9a-f]{64})"', page).group(1)
    file = tmp_path / "coding-download.toml"
    file.write_text(dump("coding-answers", answers(project, page_hash, digest)))
    assert run(project, capsys, "intake", str(project.coding), str(file))[0] == 0
    monkeypatch.setattr(_engine, "__version__", "9.9.9")
    code, out, _ = run(project, capsys, "check", str(project.coding))
    assert code == 0
    first, last = out.splitlines()
    assert first.startswith(
        f"note: the session was started with babregen {__version__}"
    )
    assert last == "ok"
    assert run(project, capsys, "page", str(project.coding))[0] == 2
    assert run(project, capsys, "intake", str(project.coding), str(file))[0] == 2


def test_intake_exits_1_for_invalid_answers_and_2_for_a_missing_file(
    project, capsys, tmp_path
):
    started(project, capsys)
    write_proposal(project)
    file = tmp_path / "x.toml"
    file.write_text(dump("coding-answers", answers(project, "0" * 64, "f" * 64)))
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
