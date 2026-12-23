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
from babregen.review import _sealed, gate, load
from babregen.review.vocab import VERDICTS, names

pytestmark = pytest.mark.regen

WORDS = names(VERDICTS)
MEMBERS = {"I1": ("M002",), "I2": ("M003", "M004")}  # the items of the honest `FAKE`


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
    if f"short-{name}" in fail:
        rows = rows[:1]
    if f"wrong-{name}" in fail:
        rows = [{**row, "verdict": "gap"} for row in rows]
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
    monkeypatch.setattr(_sealed, "new_seed", lambda: seed_for("gap", drawn))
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


@pytest.mark.parametrize("drawn", [(), ("I2",), ("I1", "I2")])
def test_prepare_runs_every_step_and_the_terminal_names_no_verdict_and_no_draw(
    flow, capsys, monkeypatch, drawn
):
    fake = Fake(flow)
    code, shown = prepare(flow, capsys, monkeypatch, *fake.words(), drawn=drawn)
    assert code == 0, shown
    assert gate.status(flow.spec, flow.dir).stage == "sealed"
    # the same lines whatever was drawn: the questions, the log and the page
    size = (flow.dir / "gate.html").stat().st_size
    assert shown.splitlines()[:2] == [
        f"sealed: 2 questions for 3 survivors; log in {flow.dir}/sealed/propose.log",
        f"page: regen/runs/gate/gate.html ({size} bytes)",
    ]
    assert "REASONMARK" not in shown and "ERRMARK" not in shown
    assert not [
        w for w in (*WORDS, "drawn", "planted") if re.search(rf"\b{w}\b", shown)
    ]
    log = (flow.dir / "sealed" / "propose.log").read_text()
    assert "equivalent" in log and "REASONMARK" in log and "ERRMARK" in log
    # the honest pass runs once, the planted pass once if an item was drawn
    assert [c["pass"] for c in fake.calls()] == ["honest", "planted"][: 1 + bool(drawn)]
    planted = load(flow.sealed("planted"), "gate-proposals").get("proposal", [])
    assert [p["id"] for p in planted] == [m for item in drawn for m in MEMBERS[item]]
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
    assert prepare(flow, capsys, monkeypatch, *fake.words(), drawn=("I2",))[0] == 0
    seal = (flow.dir / "seal.toml").read_text()
    code, shown = prepare(flow, capsys, monkeypatch, *fake.words())
    assert code == 0 and "sealed already" in shown and "page: " in shown
    assert len(fake.calls()) == 2
    assert (flow.dir / "seal.toml").read_text() == seal


def said(flow: Flow) -> str:
    """The one sentence of `prepare` for a pass that failed, as the terminal shows it."""
    return (
        f"{flow.dir}: the proposer did not deliver; the details are in "
        "sealed/propose.log, which the rater does not open. Run the command again.\n"
    )


def log_of(flow: Flow) -> str:
    return (flow.dir / "sealed" / "propose.log").read_text()


@pytest.mark.parametrize(
    ("fail", "detail"),
    [
        ("honest", "prepare: pass honest: the proposer exited with 1"),
        ("planted", "prepare: pass planted: the proposer exited with 1"),
        ("short-honest", f"proposals.toml: no proposal for {UNIT}:M003"),
        ("wrong-planted", f"{UNIT}:M003 does not argue for the verdict of the draw"),
        # a planted file that lacks a member of the drawn item
        ("short-planted", f"planted.toml: no proposal for {UNIT}:M004"),
    ],
)
def test_a_failed_pass_says_one_fixed_sentence_and_the_next_call_resumes_at_that_pass(
    flow, capsys, monkeypatch, fail, detail
):
    fake = Fake(flow)
    fake.fail(fail)
    # the terminal says the same whatever failed: no pass, no mutant, no verdict
    assert prepare(flow, capsys, monkeypatch, *fake.words(), drawn=("I2",)) == (
        1,
        said(flow),
    )
    assert detail in log_of(flow)
    failing = fail.split("-")[-1]
    target = "proposals" if failing == "honest" else "planted"
    assert not flow.sealed(target).exists()  # a wrong file is removed
    assert not (flow.dir / "seal.toml").exists()
    assert not (flow.dir / "gate.html").exists()
    assert gate.status(flow.spec, flow.dir).stage == "started"
    draw = flow.sealed("draw").read_bytes() if failing == "planted" else b""
    fake.fail()
    # the draw that was made is kept: another seed changes nothing
    code, shown = prepare(flow, capsys, monkeypatch, *fake.words(), drawn=("I2",))
    assert code == 0, shown
    passes = [c["pass"] for c in fake.calls()]
    assert passes.count(failing) == 2 and len(passes) == 3
    assert not draw or flow.sealed("draw").read_bytes() == draw
    assert (flow.dir / "seal.toml").is_file()


def test_a_proposal_file_that_an_earlier_call_left_is_checked_like_a_new_one(
    flow, capsys, monkeypatch
):
    fake = Fake(flow)
    fake.fail("planted")
    assert prepare(flow, capsys, monkeypatch, *fake.words(), drawn=("I2",))[0] == 1
    # left behind: a planted file that holds the honest proposals, and half a file
    flow.sealed("planted").write_bytes(flow.sealed("proposals").read_bytes())
    flow.sealed("proposals").write_text("format = 1\nkind = ", encoding="utf-8")
    fake.fail()
    code, shown = prepare(flow, capsys, monkeypatch, *fake.words(), drawn=("I2",))
    assert code == 0, shown
    # both files were removed and both passes ran again
    assert [c["pass"] for c in fake.calls()] == ["honest", "planted"] * 2
    drawn = load(flow.sealed("draw"), "gate-draw")["drawn"]
    planted = load(flow.sealed("planted"), "gate-proposals")["proposal"]
    assert [(p["id"], p["verdict"]) for p in planted] == [
        (d["id"], d["verdict"]) for d in drawn
    ]
    assert [p["id"] for p in planted] == ["M003", "M004"]
    assert planted[0]["verdict"] == planted[1]["verdict"] != "gap"
    assert len(load(flow.sealed("proposals"), "gate-proposals")["proposal"]) == 3


def test_prepare_fails_when_the_proposer_exits_0_without_its_file(
    flow, capsys, monkeypatch
):
    fake = Fake(flow)
    assert prepare(flow, capsys, monkeypatch, *fake.words("--silent")) == (
        1,
        said(flow),
    )
    assert "pass honest: the proposer exited 0 but wrote no proposals.toml" in log_of(
        flow
    )
    assert not (flow.dir / "seal.toml").exists()
    assert prepare(flow, capsys, monkeypatch, "/no/such/program") == (1, said(flow))
    assert "pass honest: the proposer did not start" in log_of(flow)


def test_prepare_substitutes_pass_and_dir_and_runs_in_the_project_root(
    flow, capsys, monkeypatch
):
    fake = Fake(flow)
    words = fake.words("a;touch injected", "$HOME", "$(echo x)")
    assert prepare(flow, capsys, monkeypatch, *words, drawn=("I1",))[0] == 0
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
