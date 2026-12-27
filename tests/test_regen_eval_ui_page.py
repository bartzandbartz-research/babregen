# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of ``babregen page`` (`babregen.ui.page`).

The program runs in the main thread as for a person, a thread of the test is the browser,
and a fake ``lms`` and a fake model server stand for LM Studio.
"""

from __future__ import annotations

import fcntl
import io
import json
import shutil
import signal
import threading
import time
import tomllib
from pathlib import Path

import pytest
from conftest import BAD_CALC, GOOD_CALC, git_available
from page_client import drive
from studio import studio
from walk_project import UNIT, planned, project

from babregen.limits import Limits
from babregen.studyplan import StudyPlan, UiConfig, write_ui
from babregen.talk import Terminal
from babregen.ui import page
from babregen.ui.render import ask_html
from babregen.walk import walk

pytestmark = [
    pytest.mark.regen,
    pytest.mark.skipif(not git_available(), reason="git is not installed"),
    pytest.mark.skipif(shutil.which("lsof") is None, reason="lsof is not installed"),
]


@pytest.fixture
def model(tmp_path, monkeypatch):
    with studio(tmp_path, monkeypatch) as fake:
        fake.modules = [GOOD_CALC, BAD_CALC]
        yield fake


def study(root):
    """A project whose plan the person has not approved yet: one failed run of three."""
    made = project(root)
    plan = StudyPlan(units=(UNIT,), limits=Limits(failures=1, runs=3))
    write_ui(made, UiConfig(protocol="study-protocol", study="study", plan=plan))
    return made


def decisions(root):
    """The file of the answers without what differs from one time to another."""
    text = (root / "regen/runs/study/decisions.toml").read_text()
    times = ("decided_at", "seconds")
    return [x for x in text.splitlines() if not x.startswith(times)]


def test_the_page_and_the_terminal_are_one_walk(tmp_path, model, monkeypatch):
    on_page = study(tmp_path / "page")

    def answers(client):
        client.answer(client.asked("plan"), "1")
        client.answer(client.asked("gate"), "evaluation-gap", "no test adds")
        client.answer(client.asked("coding"), "model-gap", "it subtracts")
        client.answer(client.asked("after"), "3")
        client.asked("end")

    assert drive(on_page, monkeypatch, answers) == 0
    in_terminal = study(tmp_path / "terminal")
    model.modules = [GOOD_CALC, BAD_CALC]
    typed = iter(["1", "1", "no test adds", "2", "it subtracts", "3"])
    view = Terminal(lambda prompt: next(typed), io.StringIO(), True)
    assert walk(in_terminal, view) == "account"
    assert decisions(on_page) == decisions(in_terminal)


def test_a_question_takes_one_answer_and_checks_it(tmp_path, model, monkeypatch):
    root = study(tmp_path / "demo")
    calls = []

    class Due:
        def __init__(self, text, out):
            calls.append(text)

        def cancel(self):
            calls.append("cancelled")

    monkeypatch.setattr(page, "call_later", Due)

    def answers(client):
        client.answer(client.asked("plan"), "1")
        gate = client.asked("gate")
        assert client.answer(gate, "no such choice")[0] == 422
        status, said = client.answer(gate, "evaluation-gap")
        assert status == 422 and "reason" in said["problem"]
        other = gate | {"turn": gate["turn"] + 1}
        assert client.answer(other, "evaluation-gap", "x")[0] == 409
        assert client.asked("gate")["turn"] == gate["turn"]  # still open
        assert client.answer(gate, "evaluation-gap", "first")[0] == 200
        status, said = client.answer(gate, "harmless", "second")
        assert status == 409 and "answered already" in said["problem"]
        client.asked("coding")

    drive(root, monkeypatch, answers)
    (block,) = tomllib.loads((root / "regen/runs/study/decisions.toml").read_text())[
        "decision"
    ]
    assert (block["answer"], block["reason"]) == ("evaluation-gap", "first")
    waiting = "samplepkg: a question waits for you."
    assert calls[:4] == [waiting, "cancelled", waiting, "cancelled"]


def test_a_closed_tab_changes_nothing_and_the_end_is_a_question(
    tmp_path, model, monkeypatch
):
    root = study(tmp_path / "demo")

    def answers(client):
        with client.events() as stream:
            first = next(e for e in stream if e["state"].get("decision"))
        client.answer(first, "1")  # the only tab is closed now
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            made = json.loads(client.request("state")[2])
            if (made.get("decision") or {}).get("id", "").startswith("gate"):
                break
            time.sleep(0.2)
        with client.events() as stream:
            later = next(stream)
        assert set(later["html"]) == {"talk", "panel", "ask"}
        assert "Model loaded" in later["html"]["talk"]
        assert "Your answer: start this study." in later["html"]["talk"]
        assert "Question 1 of" not in later["html"]["ask"]  # one gate question
        client.answer(later, "evaluation-gap", "no test adds")
        client.answer(client.asked("coding"), "model-gap", "it subtracts")
        client.answer(client.asked("after"), "3")
        end = client.asked("end")
        keys = [o["key"] for o in end["state"]["decision"]["options"]]
        assert keys == ["go on", "stop"]
        assert "This is the account of your study" in end["html"]["talk"]
        client.answer(end, "stop")

    assert drive(root, monkeypatch, answers) == 0


@pytest.mark.parametrize("by", ["button", "hangup"])
def test_a_stop_during_a_rebuild_records_it_as_interrupted(
    tmp_path, model, monkeypatch, by
):
    root = project(tmp_path / "demo")
    planned(root, runs=1)
    main = threading.get_ident()
    seen = {}

    def answers(client):
        def stop() -> None:
            if by == "button":
                assert client.post("stop", {})[0] == 200
            else:
                signal.pthread_kill(main, signal.SIGHUP)
            time.sleep(1)

        model.on_build = stop
        seen["url"] = client.url
        time.sleep(5)

    assert drive(root, monkeypatch, answers) == (0 if by == "button" else 130)
    record = next((root / "regen/runs/study").glob("*-try1/run.toml"))
    assert tomllib.loads(record.read_text())["abort_class"] == "interrupted"


def test_a_restart_has_the_same_address_and_asks_the_same_question(
    tmp_path, model, monkeypatch
):
    root = study(tmp_path / "demo")
    seen = []

    def first(client):
        client.answer(client.asked("plan"), "1")
        seen.append((client.url, client.asked("gate")["state"]["decision"]))
        assert page.run(root) == 0  # a second start finds the running program

    drive(root, monkeypatch, first)
    advised = len(model.advised)

    def again(client):
        seen.append((client.url, client.asked("gate")["state"]["decision"]))

    drive(root, monkeypatch, again)
    assert seen[0][0] == seen[1][0] and seen[0][1]["id"] == seen[1][1]["id"]
    assert len(model.advised) == advised
    note = next((tmp_path / "home/.cache/babregen").glob("page-*.json"))
    assert note.stat().st_mode & 0o777 == 0o600


def test_a_busy_project_is_shown_without_buttons(tmp_path, model, monkeypatch):
    root = study(tmp_path / "demo")
    options = [{"key": "1", "label": "start this study"}]
    other = {
        "headline": "Start?",
        "pid": 4711,
        "place": "plan",
        "decision": {"id": "plan", "question": "Start?", "options": options},
    }
    (root / "regen/runs").mkdir(parents=True)
    (root / "regen/runs/state.json").write_text(json.dumps(other))
    held = (root / "regen/runs/walk.lock").open("a")
    fcntl.flock(held, fcntl.LOCK_EX)

    def answers(client):
        with client.events() as stream:
            event = next(e for e in stream if not e["can_answer"])
        assert "terminal of process 4711" in event["html"]["ask"]
        assert "<button" not in event["html"]["ask"]
        assert client.answer(event, "1")[0] == 409
        held.close()
        end = client.asked("end")
        assert [o["key"] for o in end["state"]["decision"]["options"]] == [
            "go on",
            "stop",
        ]

    drive(root, monkeypatch, answers)
    assert model.generated == 0 and not list((root / "regen/runs").glob("study"))


def test_the_terminal_of_the_page_is_a_short_log(tmp_path):
    out = io.StringIO()
    view = page.Page(tmp_path, out=out)
    view.show({"headline": "A long text of the walk.", "status": "Rebuilds run"})
    view.show({"headline": "More of it.", "status": "Rebuilds run"})
    view.show({"headline": "The account.", "status": "The study is complete"})
    lines = out.getvalue().splitlines()
    assert [x[7:] for x in lines] == [
        "Rebuilds run",
        "The study is complete. Press Finish on the page, or Ctrl-C here.",
    ]
    assert view.snapshot()[2] == (
        "A long text of the walk.",
        "More of it.",
        "The account.",
    )
    view.show(
        {"headline": "a", "status": "The study is complete", "account": {"text": "t"}}
    )
    view.show({"headline": "What is left.", "status": "The study is complete"})
    assert view.snapshot()[0]["account"] == {"text": "t"}
    # the account stays beside the conversation while the suggestions are written
    for status in ("The model is made ready", "The model writes suggestions: 1 of 4"):
        view.show({"headline": status, "status": status})
        assert view.snapshot()[0]["account"] == {"text": "t"}
    view.show({"headline": "b", "status": "Rebuilds run"})
    assert view.snapshot()[0]["account"] is None
    view.show(
        {"headline": "a", "status": "The study is complete", "account": {"text": "t"}}
    )
    end = page._end("done")
    assert end["finish"] and [o["label"] for o in end["options"]] == ["Finish"]
    assert (
        "Finish stops babregen; then close this page. To come back" in end["question"]
    )
    html = ask_html({"decision": end}, 1, 0.0)
    assert 'data-choice="stop"' in html and "Finish" in html
    assert not page._end("account")["finish"]
    # the button that stops babregen stays at its place on the last screen too
    script = (Path(page.__file__).parent / "static/app.js").read_text()
    assert 'part("stop").hidden' not in script
