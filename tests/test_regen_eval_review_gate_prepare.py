# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of ``gate prepare`` with its proposer (`babregen.review.gate.prepare`).

The proposer is a small script of the test that writes the sealed proposal files and
prints a verdict word and a reason; the tests check that neither reaches the terminal, and
that the terminal does not say whether a mutant was drawn. Every datum is a fixture.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import textwrap

import pytest
from gate_project import REPORT, UNIT, Flow, seed_for

from babregen._tools import ConfigurationError
from babregen.commands import gate as command
from babregen.review import gate, load
from babregen.review.vocab import VERDICTS, names

pytestmark = pytest.mark.regen

WORDS = names(VERDICTS)
NAMES = {f"{UNIT}:M00{n}": "gap" for n in (2, 3, 4)}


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

    name, directory, counter, *extra = sys.argv[1:]
    with open(counter, "a", encoding="utf-8") as out:
        out.write(json.dumps({"pass": name, "dir": directory, "extra": extra,
                              "cwd": str(Path.cwd())}) + "\\n")
    print("equivalent")
    print("REASONMARK the mutant changes nothing that a caller sees")
    print("ERRMARK", file=sys.stderr)
    fail = Path(counter).with_suffix(".fail").read_text().split()
    if name in fail:
        sys.exit(1)
    sealed = Path(directory) / "sealed"
    if name == "honest":
        gate = tomllib.loads((Path(directory) / "gate.toml").read_text())
        rows = [{"unit": s["unit"], "id": s["id"], "verdict": "gap"} for s in gate["survivor"]]
    else:
        rows = tomllib.loads((sealed / "draw.toml").read_text())["drawn"]
    if f"wrong-{name}" in fail:
        rows = [{**row, "verdict": "gap"} for row in rows[:1]]
    proposal = [{**row, "reason": f"{name} reason {row['id']}."} for row in rows]
    if "--silent" not in extra:
        target = "proposals" if name == "honest" else "planted"
        (sealed / f"{target}.toml").write_text(
            dump("gate-proposals", {"proposed_by": "fake", "proposal": proposal}),
            encoding="utf-8",
        )
    """)


class Fake:
    """A proposer script of the test, its call counter and the passes that it fails."""

    def __init__(self, flow: Flow) -> None:
        self.script = flow.tmp / "fake_proposer.py"
        self.script.write_text(FAKE, encoding="utf-8")
        self.counter = flow.tmp / "calls.log"
        self.fail()

    def fail(self, *passes: str) -> None:
        self.counter.with_suffix(".fail").write_text(" ".join(passes), encoding="utf-8")

    def words(self, *extra: str) -> list[str]:
        return [
            sys.executable,
            str(self.script),
            "{pass}",
            "{dir}",
            str(self.counter),
            *extra,
        ]

    def calls(self) -> list[dict]:
        if not self.counter.exists():
            return []
        return [json.loads(x) for x in self.counter.read_text().splitlines()]


def prepare(
    flow: Flow, capsys, monkeypatch, *proposer: str, drawn: tuple[str, ...] = ()
) -> tuple[int, str]:
    """``gate prepare`` as ``cli.main`` runs it; everything that reaches the terminal."""
    monkeypatch.setattr(gate, "new_seed", lambda: seed_for(NAMES, drawn))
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


@pytest.mark.parametrize("drawn", [(), ("M003",), ("M002", "M004")])
def test_prepare_runs_every_step_and_the_terminal_names_no_verdict_and_no_draw(
    flow, capsys, monkeypatch, drawn
):
    fake = Fake(flow)
    code, shown = prepare(flow, capsys, monkeypatch, *fake.words(), drawn=drawn)
    assert code == 0, shown
    assert gate.status(flow.spec, flow.dir).stage == "sealed"
    # the same lines whatever was drawn: counts of survivors, the log and the page
    size = (flow.dir / "gate.html").stat().st_size
    assert shown.splitlines()[:2] == [
        f"sealed: 3 survivors; log in {flow.dir}/sealed/propose.log",
        f"page: regen/runs/gate/gate.html ({size} bytes)",
    ]
    assert "REASONMARK" not in shown and "ERRMARK" not in shown
    assert not [
        w for w in (*WORDS, "drawn", "planted") if re.search(rf"\b{w}\b", shown)
    ]
    log = (flow.dir / "sealed" / "propose.log").read_text()
    assert "equivalent" in log and "REASONMARK" in log and "ERRMARK" in log
    # the honest pass runs once, the planted pass once if a mutant was drawn
    assert [c["pass"] for c in fake.calls()] == ["honest", "planted"][: 1 + bool(drawn)]
    planted = load(flow.sealed("planted"), "gate-proposals").get("proposal", [])
    assert tuple(p["id"] for p in planted) == drawn
    assert sorted(p.name for p in (flow.dir / "sealed").iterdir()) == [
        "draw.toml",
        "planted.toml",
        "proposals.toml",
        "propose.log",
    ]


def test_prepare_on_a_sealed_gate_runs_no_proposer_and_exits_0(
    flow, capsys, monkeypatch
):
    fake = Fake(flow)
    assert prepare(flow, capsys, monkeypatch, *fake.words(), drawn=("M003",))[0] == 0
    seal = (flow.dir / "seal.toml").read_text()
    code, shown = prepare(flow, capsys, monkeypatch, *fake.words())
    assert code == 0 and "sealed already" in shown and "page: " in shown
    assert len(fake.calls()) == 2
    assert (flow.dir / "seal.toml").read_text() == seal


@pytest.mark.parametrize("failing", ["honest", "planted"])
def test_prepare_after_a_failed_proposer_names_the_log_and_resumes_at_that_pass(
    flow, capsys, monkeypatch, failing
):
    fake = Fake(flow)
    fake.fail(failing)
    code, shown = prepare(flow, capsys, monkeypatch, *fake.words(), drawn=("M003",))
    assert code == 1 and "the proposer exited with 1" in shown
    assert "sealed/propose.log" in shown
    assert "REASONMARK" not in shown and "equivalent" not in shown
    assert not (flow.dir / "seal.toml").exists()
    assert not (flow.dir / "gate.html").exists()
    draw = flow.sealed("draw").read_bytes() if failing == "planted" else b""
    fake.fail()
    # the draw that was made is kept: another seed changes nothing
    code, shown = prepare(flow, capsys, monkeypatch, *fake.words(), drawn=("M003",))
    assert code == 0, shown
    passes = [c["pass"] for c in fake.calls()]
    assert passes.count(failing) == 2 and len(passes) == 3
    assert not draw or flow.sealed("draw").read_bytes() == draw
    assert (flow.dir / "seal.toml").is_file()


@pytest.mark.parametrize(
    ("fail", "message"),
    [
        ("wrong-honest", "proposals.toml: no proposal for"),
        ("wrong-planted", "M003 does not argue for the verdict of the draw"),
    ],
)
def test_a_proposal_file_that_is_wrong_is_removed_so_that_the_pass_runs_again(
    flow, capsys, monkeypatch, fail, message
):
    fake = Fake(flow)
    fake.fail(fail)
    code, shown = prepare(flow, capsys, monkeypatch, *fake.words(), drawn=("M003",))
    assert code == 1 and message in shown
    target = "proposals" if fail == "wrong-honest" else "planted"
    assert not flow.sealed(target).exists() and not (flow.dir / "seal.toml").exists()
    fake.fail()
    assert prepare(flow, capsys, monkeypatch, *fake.words(), drawn=("M003",))[0] == 0


def test_prepare_fails_when_the_proposer_exits_0_without_its_file(
    flow, capsys, monkeypatch
):
    fake = Fake(flow)
    code, shown = prepare(flow, capsys, monkeypatch, *fake.words("--silent"))
    assert code == 1
    assert "exited 0 but wrote no regen/runs/gate/sealed/proposals.toml" in shown
    assert "sealed/propose.log" in shown
    assert not (flow.dir / "seal.toml").exists()
    code, shown = prepare(flow, capsys, monkeypatch, "/no/such/program")
    assert code == 1 and "the proposer did not start" in shown


def test_prepare_substitutes_pass_and_dir_and_runs_in_the_project_root(
    flow, capsys, monkeypatch
):
    fake = Fake(flow)
    words = fake.words("a;touch injected", "$HOME", "$(echo x)")
    assert prepare(flow, capsys, monkeypatch, *words, drawn=("M002",))[0] == 0
    first, second = fake.calls()
    assert (first["pass"], second["pass"]) == ("honest", "planted")
    assert first["dir"] == second["dir"] == str(flow.dir)
    assert first["cwd"] == str(flow.root.resolve())
    # a word with a semicolon or a variable is passed as it is: no shell
    assert first["extra"] == ["a;touch injected", "$HOME", "$(echo x)"]
    assert not (flow.root / "injected").exists()


def test_prepare_without_a_proposer_is_an_error_of_the_input(flow, capsys, monkeypatch):
    code, shown = prepare(flow, capsys, monkeypatch)
    assert code == 2 and "proposer" in shown and "{pass}" in shown
    assert not (flow.dir / "gate.toml").exists()
