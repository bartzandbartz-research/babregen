# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of ``gate prepare`` (`babregen.review.gate.prepare`).

The proposer is a small script of the test that writes the sealed proposal files and
prints a verdict word and a reason; the tests check that neither reaches the terminal.
Every datum is a fixture.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import textwrap

import pytest
from gate_project import REPORT, Flow

from babregen._tools import ConfigurationError
from babregen.commands import gate as command
from babregen.review import gate
from babregen.review.vocab import VERDICTS, names

pytestmark = pytest.mark.regen

WORDS = names(VERDICTS)


def build() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="babregen")
    command.register(parser.add_subparsers(dest="command", required=True))
    return parser


@pytest.fixture
def flow(tmp_path):
    return Flow(tmp_path)


FAKE = textwrap.dedent("""
    import json, sys, tomllib
    from pathlib import Path
    from babregen.review import dump

    stage, directory, counter, *extra = sys.argv[1:]
    with open(counter, "a", encoding="utf-8") as out:
        out.write(json.dumps({"stage": stage, "dir": directory, "extra": extra,
                              "cwd": str(Path.cwd())}) + "\\n")
    print("equivalent")
    print("REASONMARK the mutant changes nothing that a caller sees")
    print("ERRMARK", file=sys.stderr)
    if stage in Path(counter).with_suffix(".fail").read_text().split():
        sys.exit(1)
    sealed = Path(directory) / "sealed"
    gate = tomllib.loads((Path(directory) / "gate.toml").read_text())
    rows = [(s["unit"], s["id"]) for s in gate["survivor"]]
    if stage == "first":
        verdicts = {row: "gap" for row in rows}
    else:
        assignment = tomllib.loads((sealed / "assignment.toml").read_text())
        verdicts = {(a["unit"], a["id"]): a["verdict"] for a in assignment["assignment"]}
    proposal = [
        {"unit": u, "id": i, "verdict": verdicts[(u, i)], "reason": f"{stage} reason {i}."}
        for u, i in rows
    ]
    if "--silent" not in extra:
        (sealed / f"{stage}.toml").write_text(
            dump("gate-proposals", {"proposed_by": "fake", "proposal": proposal}),
            encoding="utf-8",
        )
    """)


class Fake:
    """A proposer script of the test, its call counter and the stages that it fails."""

    def __init__(self, flow: Flow) -> None:
        self.script = flow.tmp / "fake_proposer.py"
        self.script.write_text(FAKE, encoding="utf-8")
        self.counter = flow.tmp / "calls.log"
        self.counter.with_suffix(".fail").write_text("", encoding="utf-8")

    def fail(self, *stages: str) -> None:
        self.counter.with_suffix(".fail").write_text(" ".join(stages), encoding="utf-8")

    def words(self, *extra: str) -> list[str]:
        return [
            sys.executable,
            str(self.script),
            "{stage}",
            "{dir}",
            str(self.counter),
            *extra,
        ]

    def calls(self) -> list[dict]:
        if not self.counter.exists():
            return []
        return [json.loads(x) for x in self.counter.read_text().splitlines()]


def prepare(flow: Flow, capsys, *proposer: str) -> tuple[int, str]:
    """``gate prepare`` as ``cli.main`` runs it; everything that reaches the terminal."""
    args = build().parse_args(
        ["gate", "prepare", str(flow.dir), str(flow.root / REPORT), "--", *proposer]
    )
    capsys.readouterr()
    try:
        code = args.handler(args, flow.spec)
    except ConfigurationError as exc:
        print(f"babregen: {exc}")
        code = 2
    seen = capsys.readouterr()
    return code, seen.out + seen.err


def test_prepare_runs_every_step_and_seals_without_a_verdict_on_the_terminal(
    flow, capsys
):
    fake = Fake(flow)
    code, shown = prepare(flow, capsys, *fake.words())
    assert code == 0, shown
    assert (flow.dir / "seal.toml").is_file()
    assert gate_status(flow) == "sealed"
    assert "sealed: 3 survivors, 1 drawn" in shown
    assert "equivalent" not in shown and "REASONMARK" not in shown
    assert "ERRMARK" not in shown
    assert not [w for w in WORDS if re.search(rf"\b{w}\b", shown)]
    for stage in ("first", "second"):
        log = (flow.dir / "sealed" / f"propose-{stage}.log").read_text()
        assert "equivalent" in log and "REASONMARK" in log and "ERRMARK" in log
        assert f"propose-{stage}.log" in shown
    assert [c["stage"] for c in fake.calls()] == ["first", "second"]


def gate_status(flow: Flow) -> str:
    return gate.status(flow.spec, flow.dir).stage


def test_prepare_on_a_sealed_gate_runs_nothing_and_exits_0(flow, capsys):
    fake = Fake(flow)
    assert prepare(flow, capsys, *fake.words())[0] == 0
    seal = (flow.dir / "seal.toml").read_text()
    code, shown = prepare(flow, capsys, *fake.words())
    assert code == 0 and "sealed already" in shown
    assert len(fake.calls()) == 2
    assert (flow.dir / "seal.toml").read_text() == seal


def test_prepare_after_a_failed_proposer_names_the_stage_and_resumes_there(
    flow, capsys
):
    fake = Fake(flow)
    fake.fail("second")
    code, shown = prepare(flow, capsys, *fake.words())
    assert code == 1
    assert "second" in shown and "propose-second.log" in shown
    assert "REASONMARK" not in shown and "equivalent" not in shown
    assert not (flow.dir / "seal.toml").exists()
    assert (flow.sealed("assignment")).is_file() and not flow.sealed("second").exists()
    fake.fail()
    code, shown = prepare(flow, capsys, *fake.words())
    assert code == 0, shown
    assert [c["stage"] for c in fake.calls()] == ["first", "second", "second"]
    assert (flow.dir / "seal.toml").is_file()


def test_prepare_fails_when_the_proposer_exits_0_without_its_file(flow, capsys):
    fake = Fake(flow)
    code, shown = prepare(flow, capsys, *fake.words("--silent"))
    assert code == 1
    assert "first" in shown and "first.toml" in shown and "propose-first.log" in shown
    assert not (flow.dir / "seal.toml").exists()


def test_prepare_substitutes_stage_and_dir_and_runs_in_the_project_root(flow, capsys):
    fake = Fake(flow)
    assert prepare(flow, capsys, *fake.words())[0] == 0
    first, second = fake.calls()
    assert (first["stage"], second["stage"]) == ("first", "second")
    assert first["dir"] == second["dir"] == str(flow.dir)
    assert first["cwd"] == str(flow.root.resolve())


def test_prepare_passes_a_word_with_a_semicolon_or_a_variable_literally(flow, capsys):
    fake = Fake(flow)
    words = fake.words("a;touch injected", "$HOME", "$(echo x)")
    assert prepare(flow, capsys, *words)[0] == 0
    assert fake.calls()[0]["extra"] == ["a;touch injected", "$HOME", "$(echo x)"]
    assert not (flow.root / "injected").exists()


def test_prepare_without_a_proposer_is_an_error_of_the_input(flow, capsys):
    code, shown = prepare(flow, capsys)
    assert code == 2 and "proposer" in shown
    assert not (flow.dir / "gate.toml").exists()
