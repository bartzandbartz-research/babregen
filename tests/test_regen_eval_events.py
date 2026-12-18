# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of the unit `events`: only its public surface is used."""

from __future__ import annotations

import json

import pytest

from babregen.events import (
    EVENTS_FILE,
    EVENTS_FORMAT,
    Event,
    EventLog,
    event,
    read_events,
    recording,
    span,
    step,
    trace_text,
)

pytestmark = pytest.mark.regen


def test_without_a_recording_a_step_only_runs_and_nothing_is_written(tmp_path):
    with span("pytest", tests=2) as attributes:
        attributes["passed"] = 2
    assert attributes == {"tests": 2, "passed": 2}
    assert step("attempt", n=1) == {"n": 1}
    event("evaluation", 0.5, outcome="passed")
    assert list(tmp_path.iterdir()) == []


def test_a_recording_writes_one_line_for_each_step_with_its_parent(tmp_path):
    with (
        recording(tmp_path / EVENTS_FILE) as log,
        span("run", unit="core.calc"),
        span("pytest") as attributes,
    ):
        event("evaluation", 0.25, id="t::a", outcome="passed")
        attributes["passed"] = 1
    assert log.failed == 0
    lines = (tmp_path / EVENTS_FILE).read_text(encoding="utf-8").splitlines()
    assert len(lines) == 3 and all(isinstance(json.loads(line), dict) for line in lines)
    run, pytest_, evaluation = read_events(tmp_path)
    assert (run.id, run.parent, run.name) == (1, 0, "run")
    assert (pytest_.id, pytest_.parent, pytest_.name) == (2, 1, "pytest")
    assert (evaluation.id, evaluation.parent, evaluation.seconds) == (3, 2, 0.25)
    assert dict(pytest_.attributes) == {"passed": 1}
    assert dict(evaluation.attributes) == {"id": "t::a", "outcome": "passed"}
    assert isinstance(run, Event) and run.status == "ok" and run.seconds >= 0


def test_the_first_event_names_the_format_and_a_start_is_utc_with_milliseconds(
    tmp_path,
):
    with recording(tmp_path / EVENTS_FILE), span("run"):
        event("moment")
    first, second = read_events(tmp_path / EVENTS_FILE)
    assert first.attributes["format"] == EVENTS_FORMAT == 1
    assert "format" not in second.attributes
    date, _, clock = first.start.partition("T")
    assert len(date) == 10 and len(clock) == 13 and clock.endswith("Z")


def test_steps_that_follow_each_other_end_with_the_next_or_with_their_parent(tmp_path):
    with recording(tmp_path / EVENTS_FILE), span("run"):
        for n in (1, 2):
            attributes = step("attempt", n=n)
            with span("pytest"):
                pass
            attributes["wrote_module"] = True
        step("report")
    events = read_events(tmp_path)
    shape = [(found.name, found.id, found.parent) for found in events]
    assert shape == [
        ("run", 1, 0),
        ("attempt", 2, 1),
        ("pytest", 3, 2),
        ("attempt", 4, 1),
        ("pytest", 5, 4),
        ("report", 6, 1),
    ]
    assert dict(events[1].attributes) == {"n": 1, "wrote_module": True}


def test_a_step_that_raises_is_recorded_as_error_and_the_exception_goes_on(tmp_path):
    def run() -> None:
        with recording(tmp_path / EVENTS_FILE), span("run"):
            step("attempt", n=1)
            with span("session"):
                raise ValueError("boom")

    with pytest.raises(ValueError, match="boom"):
        run()
    assert [(e.name, e.status) for e in read_events(tmp_path)] == [
        ("run", "error"),
        ("attempt", "error"),
        ("session", "error"),
    ]
    # the recording is closed: a later step writes nothing
    before = (tmp_path / EVENTS_FILE).read_text(encoding="utf-8")
    event("late")
    assert (tmp_path / EVENTS_FILE).read_text(encoding="utf-8") == before


def test_an_event_that_cannot_be_written_is_counted_and_fails_no_step(tmp_path):
    log = EventLog(tmp_path / "no-such-directory" / EVENTS_FILE)
    with log.span("run") as attributes:
        attributes["done"] = True
        log.event("moment")
    assert log.failed == 2 and attributes == {"done": True}


def test_read_events_skips_foreign_lines_and_names_a_missing_file(tmp_path):
    with recording(tmp_path / EVENTS_FILE), span("run"):
        pass
    with (tmp_path / EVENTS_FILE).open("a", encoding="utf-8") as handle:
        handle.write("not json\n[1, 2]\n" + json.dumps({"id": "x"}) + "\n")
    assert [found.name for found in read_events(tmp_path)] == ["run"]
    with pytest.raises(FileNotFoundError, match=r"no event file.*0\.25\.0"):
        read_events(tmp_path / "other")


def test_trace_text_is_a_tree_with_seconds_names_and_attributes(tmp_path):
    with recording(tmp_path / EVENTS_FILE), span("run", unit="core.calc"):
        step("attempt", n=1)
        event("session", 1.5, kind="generate", completion_tokens=12)
        try:
            with span("pytest"):
                raise KeyError
        except KeyError:
            pass
    events = read_events(tmp_path)
    lines = trace_text(events).splitlines()
    assert [line.split("s  ", 1)[1].strip().split("  ")[0] for line in lines] == [
        "run",
        "attempt",
        "session",
        "pytest [error]",
    ]
    assert lines[0].endswith("run  format=1 unit=core.calc")
    assert lines[2].lstrip().startswith("1.500s      session  kind=generate")
    assert lines[2].endswith("completion_tokens=12")
    assert len(trace_text(events, depth=2).splitlines()) == 2
    assert trace_text([]) == ""
    # an event whose parent is filtered away is shown at the top level
    sessions = [found for found in events if found.name == "session"]
    assert trace_text(sessions).lstrip().startswith("1.500s  session")
    long = trace_text([Event(1, 0, "x", "", 0.0, "ok", {"text": "a" * 100})])
    assert "a" * 57 + "..." in long and "a" * 58 not in long
