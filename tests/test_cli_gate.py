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
from gate_project import DIR, REPORT, Flow

from babregen._tools import ConfigurationError
from babregen.commands import gate as command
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
def flow(tmp_path):
    return Flow(tmp_path)


def test_the_group_has_eight_steps_and_a_place_after_coding():
    assert command.register.position == 17
    help_text = build().parse_args(["gate", "check", "d"])
    assert (help_text.command, help_text.gate_command, str(help_text.dir)) == (
        "gate",
        "check",
        "d",
    )
    steps = [
        a
        for a in build()
        ._subparsers._group_actions[0]
        .choices["gate"]
        ._subparsers._group_actions[0]
        .choices
    ]
    assert steps == [
        "start",
        "prepare",
        "assign",
        "seal",
        "page",
        "intake",
        "check",
        "report",
    ]


def test_a_missing_directory_or_file_is_a_usage_error_of_the_parser():
    for argv in (
        ["gate"],
        ["gate", "start"],
        ["gate", "start", "d"],
        ["gate", "intake", "d"],
    ):
        with pytest.raises(SystemExit) as caught:
            build().parse_args(argv)
        assert caught.value.code == 2


def test_the_whole_session_by_commands_with_the_exit_codes_and_counts_only(
    flow, capsys
):
    d = str(flow.dir)
    code, out = run(flow, capsys, "start", d, str(flow.root / REPORT))
    assert code == 0 and "3 survivors from 1 mutation files" in out
    flow.commit("gate.toml", "BRIEF-first.md", "BRIEF-second.md", ".gitignore")
    assert run(flow, capsys, "assign", d)[0] == 2  # first.toml is missing
    flow.write_first()
    text = flow.sealed("first").read_text()
    flow.sealed("first").write_text(text.replace('"gap"', '"fine"', 1))
    code, out = run(flow, capsys, "assign", d)
    assert code == 1 and "fine" in out
    flow.write_first()
    code, out = run(flow, capsys, "assign", d)
    assert code == 0 and out.startswith("assigned: 3\n")
    assert not [w for w in WORDS if re.search(rf"\b{w}\b", out)]
    flow.write_second()
    code, out = run(flow, capsys, "seal", d)
    assert code == 0 and out.startswith("sealed: 3 survivors, 1 drawn\n")
    assert not [w for w in WORDS if re.search(rf"\b{w}\b", out)] and "MARK" not in out
    assert run(flow, capsys, "page", d)[0] == 2  # seal.toml is not committed
    flow.commit("seal.toml")
    code, out = run(flow, capsys, "page", d)
    assert (
        code == 0
        and f"wrote {DIR}/gate-blind.html (stage blind," in out
        and "pushed = false" in out
    )
    code, out = run(flow, capsys, "intake", d, str(flow.export("blind")))
    assert code == 0 and "took in rating-blind.toml: 3 ratings (output 3)" in out
    assert (
        run(flow, capsys, "intake", d, str(flow.export("blind")))[0] == 2
    )  # taken in once
    code, out = run(flow, capsys, "check", d)
    assert code == 0 and out.rstrip().endswith("ok (stage reached: blind rated)")
    flow.commit("rating-blind.toml")
    assert run(flow, capsys, "page", d)[0] == 0
    code, _ = run(flow, capsys, "intake", d, str(flow.export("second")))
    assert code == 0
    flow.commit("rating-second.toml")
    assert run(flow, capsys, "page", d)[0] == 0
    code, out = run(flow, capsys, "intake", d, str(flow.export("third")))
    assert (
        code == 0
        and "wrote verdicts.toml (output 3)" in out
        and ".gitignore is removed" in out
    )
    assert run(flow, capsys, "page", d)[0] == 2  # every stage is taken in
    flow.commit_all()
    code, out = run(flow, capsys, "check", d)
    assert (code, out.strip()) == (0, "ok (stage reached: complete)")


def test_page_takes_the_name_of_the_rater_from_the_option(flow, capsys):
    flow.sealed_session()
    d = str(flow.dir)
    code, out = run(flow, capsys, "page", d, "--rater", "<b>&'")
    assert code == 0 and "wrote" in out
    text = (flow.dir / "gate-blind.html").read_text()
    assert 'data-meta="rater" value="' in text and "<b>&'" not in text
    code, out = run(flow, capsys, "check", d)
    assert code == 0 and "problems" not in out


def test_page_without_the_option_leaves_the_field_empty(flow, capsys):
    flow.sealed_session()
    assert run(flow, capsys, "page", str(flow.dir))[0] == 0
    text = (flow.dir / "gate-blind.html").read_text()
    assert 'data-meta="rater">' in text


def test_check_exits_1_and_names_every_problem(flow, capsys):
    flow.sealed_session()
    first = flow.sealed("first")
    first.write_text(first.read_text() + "\n")
    code, out = run(flow, capsys, "check", str(flow.dir))
    assert code == 1
    assert "sealed/first.toml: changed since the seal" in out
    assert out.rstrip().endswith("1 problems (stage reached: sealed)")


def test_check_of_a_directory_that_is_no_gate_is_exit_2(flow, capsys):
    flow.dir.mkdir(parents=True)
    assert run(flow, capsys, "check", str(flow.dir))[0] == 2
