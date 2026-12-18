# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The events of a run: one structured line for each step, in ``events.jsonl``.

A run directory holds what a run produced. This module records how the run went: the
steps as a tree, each with its start, its seconds and its attributes. A step is recorded
by `span`, which costs nothing while no recording is open, so the code of a step needs no
option and no argument for it. Writing an event never fails the step: an error of the
file system is counted in `EventLog.failed` and the run goes on.
"""

from __future__ import annotations

import contextlib
import contextvars
import json
import time
from collections.abc import Generator, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

__all__ = [
    "EVENTS_FILE",
    "EVENTS_FORMAT",
    "Event",
    "EventLog",
    "event",
    "read_events",
    "recording",
    "span",
    "step",
    "trace_text",
]

EVENTS_FILE = "events.jsonl"
"""The name of the event file in a run directory."""

EVENTS_FORMAT = 1
"""The number of the form of an event line, written into the first event of a run."""


@dataclass(frozen=True)
class Event:
    """One step of a run.

    Attributes:
        id: The number of the event in its run, from 1 in the order of the starts.
        parent: The id of the step that this step is part of, or 0 for the first.
        name: What kind of step it is, for example ``run``, ``session`` or ``pytest``.
        start: UTC ``YYYY-MM-DDTHH:MM:SS.mmmZ``.
        seconds: How long the step took; 0.0 for an event that marks a moment.
        status: ``ok``, or ``error`` when the step ended with an exception.
        attributes: What the step recorded about itself, by key.
    """

    id: int
    parent: int
    name: str
    start: str
    seconds: float
    status: str
    attributes: Mapping[str, object]


class EventLog:
    """The writer of one event file.

    Attributes:
        path (Path): The file that is appended to.
        failed (int): The events that could not be written.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen.events import EventLog, read_events

        with TemporaryDirectory() as tmp:
            log = EventLog(Path(tmp) / "events.jsonl")
            with log.span("run", unit="core.calc"):
                with log.span("session", kind="generate") as attributes:
                    attributes["completion_tokens"] = 12
            for found in read_events(Path(tmp) / "events.jsonl"):
                print(found.id, found.parent, found.name, dict(found.attributes))
        ```
    """

    def __init__(self, path: Path) -> None:
        """Remember the file; nothing is written before the first event ends.

        Args:
            path: The event file. Its directory must exist.
        """
        self.path = path
        self.failed = 0
        self._next = 1
        # The open steps, innermost last: number, name, start, clock, attributes, and
        # whether `step` opened it (such a step ends when its successor or parent does).
        self._open: list[tuple[int, str, datetime, float, dict[str, object], bool]] = []

    def _write(self, entry: dict[str, object]) -> None:
        try:
            line = json.dumps(entry, ensure_ascii=False, default=str)
            with self.path.open("a", encoding="utf-8") as handle:
                handle.write(line + "\n")
        except (OSError, ValueError, TypeError):
            self.failed += 1

    def _entry(
        self,
        number: int,
        name: str,
        started: datetime,
        seconds: float,
        status: str,
        attributes: Mapping[str, object],
    ) -> dict[str, object]:
        if number == 1:
            attributes = {"format": EVENTS_FORMAT, **attributes}
        stamp = started.strftime("%Y-%m-%dT%H:%M:%S.")
        return {
            "id": number,
            "parent": self._open[-1][0] if self._open else 0,
            "name": name,
            "start": f"{stamp}{started.microsecond // 1000:03d}Z",
            "seconds": round(seconds, 3),
            "status": status,
            "attributes": dict(attributes),
        }

    def _begin(self, name: str, attributes: dict[str, object], stepped: bool) -> int:
        number, self._next = self._next, self._next + 1
        self._open.append(
            (number, name, datetime.now(UTC), time.monotonic(), attributes, stepped)
        )
        return number

    def _end(self, status: str) -> None:
        number, name, started, clock, attributes, _ = self._open.pop()
        seconds = time.monotonic() - clock
        self._write(self._entry(number, name, started, seconds, status, attributes))

    @contextlib.contextmanager
    def span(self, name: str, /, **attributes: object) -> Generator[dict[str, object]]:
        """Record a step that takes time; the event is written when the step ends.

        A step that `step` opened inside this one and that is still open ends with it.

        Args:
            name: What kind of step it is.
            **attributes: What is known at the start.

        Returns:
            Generator[dict[str, object]]: A context manager that gives the attributes; the
                step adds what it learns to them.
        """
        number = self._begin(name, attributes, False)
        status = "ok"
        try:
            yield attributes
        except BaseException:
            status = "error"
            raise
        finally:
            while self._open and self._open[-1][0] != number:
                self._end(status)
            if self._open:
                self._end(status)

    def step(self, name: str, /, **attributes: object) -> dict[str, object]:
        """Start one of several steps that follow each other, such as the attempts of a run.

        The step ends when the next step starts, whatever its name, or when the step
        around it ends. A loop therefore records each of its rounds with one call.

        Args:
            name: What kind of step it is.
            **attributes: What is known at the start.

        Returns:
            dict[str, object]: The attributes; the step adds what it learns to them.
        """
        if self._open and self._open[-1][5]:
            self._end("ok")
        self._begin(name, attributes, True)
        return attributes

    def event(self, name: str, seconds: float = 0.0, /, **attributes: object) -> None:
        """Record a step that is over, or a moment.

        Args:
            name: What kind of step it is.
            seconds: How long it took, when another process measured it.
            **attributes: What is known about it.
        """
        number, self._next = self._next, self._next + 1
        started = datetime.fromtimestamp(time.time() - max(seconds, 0.0), UTC)
        self._write(self._entry(number, name, started, seconds, "ok", attributes))


_CURRENT: contextvars.ContextVar[EventLog | None] = contextvars.ContextVar(
    "babregen_events", default=None
)


@contextlib.contextmanager
def recording(path: Path) -> Generator[EventLog]:
    """Open a recording: until the block ends, `span` and `event` write to `path`.

    Args:
        path: The event file, usually ``<run directory>/events.jsonl``.

    Returns:
        Generator[EventLog]: A context manager that gives the writer, for its count of
            failed writes.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen.events import event, read_events, recording, span

        with TemporaryDirectory() as tmp:
            with recording(Path(tmp) / "events.jsonl") as log:
                with span("run"):
                    event("evaluation", 0.01, outcome="passed")
            print([e.name for e in read_events(Path(tmp) / "events.jsonl")], log.failed)
        ```
    """
    log = EventLog(path)
    token = _CURRENT.set(log)
    try:
        yield log
    finally:
        _CURRENT.reset(token)


@contextlib.contextmanager
def span(name: str, /, **attributes: object) -> Generator[dict[str, object]]:
    """Record a step in the open recording; without one, only run the block.

    Args:
        name: What kind of step it is.
        **attributes: What is known at the start.

    Returns:
        Generator[dict[str, object]]: A context manager that gives the attributes; the
            step adds what it learns to them.

    Examples:
        ```{python}
        from babregen.events import span

        with span("pytest", tests=2) as attributes:
            attributes["passed"] = 2
        print(attributes)
        ```
    """
    log = _CURRENT.get()
    if log is None:
        yield attributes
        return
    with log.span(name, **attributes) as live:
        yield live


def step(name: str, /, **attributes: object) -> dict[str, object]:
    """Start one of several steps that follow each other, in the open recording.

    The step ends when the next step starts or when the step around it ends. Without a
    recording the attributes are returned and nothing else happens.

    Args:
        name: What kind of step it is.
        **attributes: What is known at the start.

    Returns:
        dict[str, object]: The attributes; the step adds what it learns to them.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen.events import read_events, recording, span, step, trace_text

        with TemporaryDirectory() as tmp:
            with recording(Path(tmp) / "events.jsonl"), span("run"):
                for n in (1, 2):
                    step("attempt", n=n)["wrote_module"] = True
            print([(e.name, e.parent) for e in read_events(Path(tmp))])
        ```
    """
    log = _CURRENT.get()
    return attributes if log is None else log.step(name, **attributes)


def event(name: str, seconds: float = 0.0, /, **attributes: object) -> None:
    """Record a finished step or a moment in the open recording, if there is one.

    Args:
        name: What kind of step it is.
        seconds: How long it took.
        **attributes: What is known about it.

    Examples:
        ```{python}
        from babregen.events import event

        event("evaluation", 0.01, outcome="passed")  # no recording is open: nothing happens
        ```
    """
    log = _CURRENT.get()
    if log is not None:
        log.event(name, seconds, **attributes)


def read_events(path: Path) -> list[Event]:
    """The events of an event file, sorted by id.

    Args:
        path: An ``events.jsonl``, or a run directory that holds one.

    Returns:
        list[Event]: The events. A line that is no event of this form is left out.

    Raises:
        FileNotFoundError: If there is no event file; the message names the path and
            says that events are written from babregen 0.25.0 on.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen.events import read_events, recording, span

        with TemporaryDirectory() as tmp:
            with recording(Path(tmp) / "events.jsonl"), span("run", unit="core.calc"):
                pass
            print(read_events(Path(tmp))[0].name)
        ```
    """
    file = path / EVENTS_FILE if path.is_dir() else path
    if not file.is_file():
        raise FileNotFoundError(
            f"{file}: no event file; a run writes {EVENTS_FILE} from babregen 0.25.0 on"
        )
    found: list[Event] = []
    for line in file.read_text(encoding="utf-8").splitlines():
        try:
            raw = json.loads(line)
        except ValueError:
            continue
        if not isinstance(raw, dict):
            continue
        number, parent, name = raw.get("id"), raw.get("parent"), raw.get("name")
        seconds, attributes = raw.get("seconds"), raw.get("attributes")
        if (
            isinstance(number, int)
            and isinstance(parent, int)
            and isinstance(name, str)
            and isinstance(seconds, (int, float))
            and isinstance(attributes, dict)
        ):
            found.append(
                Event(
                    number,
                    parent,
                    name,
                    str(raw.get("start", "")),
                    float(seconds),
                    str(raw.get("status", "ok")),
                    attributes,
                )
            )
    return sorted(found, key=lambda e: e.id)


def _shown(value: object) -> str:
    text = (
        json.dumps(value, ensure_ascii=False) if not isinstance(value, str) else value
    )
    return text if len(text) <= 60 else text[:57] + "..."


def trace_text(events: list[Event], *, depth: int | None = None) -> str:
    """The events as a tree, one line for each step: seconds, name and attributes.

    Args:
        events: The events of one run, as `read_events` gives them.
        depth: How many levels to show; all when None.

    Returns:
        str: The lines, each indented by its level, with a final newline; empty for no
        event. An event whose parent is not among the events is shown at the top level.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen.events import read_events, recording, span, trace_text

        with TemporaryDirectory() as tmp:
            with recording(Path(tmp) / "events.jsonl"), span("run", unit="core.calc"):
                with span("attempt", n=1):
                    pass
            text = trace_text(read_events(Path(tmp)))
            print([line.split()[1] for line in text.splitlines()])
        ```
    """
    known = {e.id for e in events}
    children: dict[int, list[Event]] = {}
    for found in events:
        parent = found.parent if found.parent in known else 0
        children.setdefault(parent, []).append(found)
    lines: list[str] = []

    def walk(parent: int, level: int) -> None:
        if depth is not None and level >= depth:
            return
        for found in children.get(parent, []):
            shown = " ".join(
                f"{key}={_shown(value)}" for key, value in found.attributes.items()
            )
            mark = "" if found.status == "ok" else f" [{found.status}]"
            line = f"{found.seconds:9.3f}s  {'  ' * level}{found.name}{mark}"
            lines.append(f"{line}  {shown}".rstrip())
            walk(found.id, level + 1)

    walk(0, 0)
    return "\n".join(lines) + "\n" if lines else ""
