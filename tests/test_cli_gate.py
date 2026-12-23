# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The command line of ``babregen gate``: its parser, its exit codes and what it prints.

The parser is built here from the ``register`` function of the module, so the tests do not
depend on the order of the other commands. Every datum is a fixture (``fixture-rater``).
"""

from __future__ import annotations

import argparse
import re

import pytest
from gate_project import DIR, REPORT, Flow, seed_for

from babregen._tools import ConfigurationError
from babregen.commands import gate as command
from babregen.review import _sealed
from babregen.review.vocab import VERDICTS, names

WORDS = names(VERDICTS)


def build() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="babregen")
    command.register(parser.add_subparsers(dest="command", required=True))
    return parser


def run(flow: Flow, capsys, *argv: str) -> tuple[int, str]:
    """What ``cli.main`` does for a command: handler, and exit code 2 for an input error."""
    args = build().parse_args(["gate", *argv])
    capsys.readouterr()
    try:
        code = args.handler(args, flow.spec)
    except ConfigurationError as exc:
        print(f"babregen: {exc}")
        code = 2
    return code, capsys.readouterr().out


@pytest.fixture
def flow(tmp_path, monkeypatch):
    """A project whose gate, prepared by the command, draws no item."""
    monkeypatch.setattr(_sealed, "new_seed", lambda: seed_for("gap", ()))
    return Flow(tmp_path)


def test_the_group_has_four_steps_and_a_place_after_coding():
    assert command.register.position == 17
    parsed = build().parse_args(["gate", "check", "d"])
    assert (parsed.command, parsed.gate_command, str(parsed.dir)) == (
        "gate",
        "check",
        "d",
    )
    steps = (
        build()
        ._subparsers._group_actions[0]
        .choices["gate"]
        ._subparsers._group_actions[0]
        .choices
    )
    assert list(steps) == ["prepare", "intake", "check", "report"]


def test_a_missing_directory_or_file_or_a_removed_step_is_a_usage_error_of_the_parser():
    for argv in (
        ["gate"],
        ["gate", "prepare"],
        ["gate", "prepare", "d"],
        ["gate", "intake", "d"],
        ["gate", "start", "d", "r"],
        ["gate", "assign", "d"],
        ["gate", "seal", "d"],
        ["gate", "page", "d"],
    ):
        with pytest.raises(SystemExit) as caught:
            build().parse_args(argv)
        assert caught.value.code == 2


def test_the_whole_gate_by_commands_with_the_exit_codes(flow, capsys):
    d = str(flow.dir)
    proposer = flow.proposer()
    report = str(flow.root / REPORT)
    assert run(flow, capsys, "prepare", d, report, "--")[0] == 2  # no proposer
    code, out = run(
        flow, capsys, "prepare", d, report, "--rater", "<b>&'", "--", *proposer
    )
    assert code == 0
    assert out.startswith("sealed: 2 questions for 3 survivors; log in ")
    assert f"page: {DIR}/gate.html (" in out and "babregen gate intake" in out
    assert not [w for w in WORDS if re.search(rf"\b{w}\b", out)] and "MARK" not in out
    text = flow.page()
    assert 'data-meta="rater" value="' in text and "<b>&'" not in text
    code, out = run(flow, capsys, "prepare", d, report, "--", *proposer)
    assert code == 0 and "sealed already" in out
    code, out = run(flow, capsys, "check", d)
    assert code == 0 and out.rstrip().endswith("ok (reached: sealed)")
    download = str(flow.export({"I1": "unknown"}, apart={"M004": "gap"}))
    code, out = run(flow, capsys, "intake", d, download)
    assert code == 0 and (
        "took in rating.toml: 2 answers and 1 exception; the survivors: "
        "gap 1, output 1, unknown 1" in out
    )
    assert "wrote verdicts.toml" in out and ".gitignore is removed" in out
    assert run(flow, capsys, "intake", d, download)[0] == 2  # taken in once
    flow.commit_all()
    code, out = run(flow, capsys, "check", d)
    assert (code, out.strip()) == (0, "ok (reached: complete)")
    code, out = run(flow, capsys, "report", d)
    assert code == 0 and "0 of 2 honest proposals were followed" in out
    assert "2 questions for 3 survivors, 1 exception, rater" in out


def test_intake_prints_the_opened_draw(flow, capsys):
    flow.prepare(drawn=["I2"])
    code, out = run(flow, capsys, "intake", str(flow.dir), str(flow.export()))
    assert code == 0 and "the draw is open: 1 of 2 items was planted" in out
    assert re.search(
        r"  I2 \(M003, M004\): planted (output|equivalent), honest gap, "
        r"rated output: (followed|not followed)\n",
        out,
    )
    other = Flow(flow.tmp / "other")
    other.prepare()
    out = run(other, capsys, "intake", str(other.dir), str(other.export()))[1]
    assert "the draw is open: 0 of 2 items were planted" in out


def test_check_exits_1_and_names_every_problem(flow, capsys):
    flow.complete()
    path = flow.sealed("proposals")
    path.write_text(path.read_text() + "\n")
    code, out = run(flow, capsys, "check", str(flow.dir))
    assert code == 1
    assert "sealed/proposals.toml: changed since the seal" in out
    assert out.rstrip().endswith("1 problems (reached: complete)")


def test_check_of_a_directory_that_is_no_gate_is_exit_2(flow, capsys):
    flow.dir.mkdir(parents=True)
    assert run(flow, capsys, "check", str(flow.dir))[0] == 2
