# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The job store: every action of the interface is a job with an address.

A job has an id and a directory ``<git-dir>/babregen-ui/<key>/jobs/<id>/`` below the git
directory, so that no job is ever tracked or makes the tree dirty. ``job.toml`` records
what was asked (the kind and the inputs), when it started and ended, how it ended (the exit
class) and the files it wrote; ``result.json`` holds what the result page shows. A tab
keeps the address ``/jobs/<id>``, which survives a restart of the server: a job without an
end is shown as interrupted when the store opens.

`JobStore.run` runs a function in the thread of the request under the project lock. A
second changing action at the same time is refused (`Busy`) with the title of the one that
runs; reading pages take no lock. A job that runs as a subprocess, or a commit that works
from the list of `Job.files`, adds a way to run and finish a job; the record, the lock and
the pages stay as they are.
"""

from __future__ import annotations

import json
import os
import re
import threading
import tomllib
import traceback
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from babregen._tools import ConfigurationError
from babregen.spec import SpecError, toml_string

__all__ = [
    "EXIT_CLASSES",
    "JOB_ID",
    "Busy",
    "Job",
    "JobStore",
    "Outcome",
    "stamp",
]

JOB_ID = re.compile(r"\d{8}T\d{6}Z-[0-9a-f]{6}")
"""The shape of a job id: the start time in UTC and its microseconds as six hexadecimal
digits, so that ids sort by time. A lookup accepts nothing else, which keeps a request from naming a path."""

EXIT_CLASSES = ("running", "ok", "result", "failed", "interrupted")
"""How a job ended. ``result`` is an answer of the tool that is not a success, for example
findings or survivors; only ``failed`` (a refusal, a crash, a time limit) and
``interrupted`` (the server stopped) are failures of the job itself."""

_FORMAT = 1
_KEY = re.compile(r"[A-Za-z0-9_-]+")
_Value = str | int | bool | list[str] | tuple[str, ...]


def stamp(moment: datetime | None = None) -> str:
    """A time as the files of babregen write it, in UTC: ``2026-01-31T09:30:00Z``."""
    return (moment or datetime.now(UTC)).strftime("%Y-%m-%dT%H:%M:%SZ")


class Busy(Exception):
    """Another changing action runs; the text names it."""


@dataclass(frozen=True)
class Job:
    """The record of one action.

    Attributes:
        id (str): The id, see `JOB_ID`.
        kind (str): What was asked, for example ``pilots`` or ``settings``.
        title (str): One line for the lists.
        inputs (Mapping[str, str | int | bool | list[str]]): The values that were asked.
        started (str): The start time.
        ended (str): The end time; ``""`` while the job runs.
        exit_class (str): One of `EXIT_CLASSES`.
        files (tuple[str, ...]): The files the job wrote, as POSIX paths below the
            project root. A commit button works from this list.
        summary (str): One line on how it ended.
    """

    id: str
    kind: str
    title: str
    inputs: Mapping[str, _Value]
    started: str
    ended: str = ""
    exit_class: str = "running"
    files: tuple[str, ...] = ()
    summary: str = ""

    @property
    def running(self) -> bool:
        """Whether the job has no end yet."""
        return not self.ended


@dataclass(frozen=True)
class Outcome:
    """What a job function returns: how it ended and what the result page shows.

    Attributes:
        exit_class (str): ``ok``, ``result`` or ``failed``.
        summary (str): One line, shown in the list of jobs.
        message (str): A short paragraph on the result page.
        tables (tuple[dict, ...]): Tables to show, each ``{"title", "headers", "rows"}``.
        files (tuple[str, ...]): The files written, as POSIX paths below the project root.
        next (tuple[dict, ...]): Links to the next steps, each ``{"text", "href"}``.
    """

    exit_class: str = "ok"
    summary: str = ""
    message: str = ""
    tables: tuple[dict[str, Any], ...] = ()
    files: tuple[str, ...] = ()
    next: tuple[dict[str, str], ...] = ()

    def document(self) -> dict[str, Any]:
        """The content of ``result.json``."""
        return {
            "message": self.message,
            "tables": list(self.tables),
            "next": list(self.next),
        }


def _value(value: _Value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, str):
        return toml_string(value)
    return "[" + ", ".join(toml_string(item) for item in value) + "]"


def _dump(job: Job) -> str:
    lines = [
        f"format = {_FORMAT}",
        f"id = {toml_string(job.id)}",
        f"kind = {toml_string(job.kind)}",
        f"title = {toml_string(job.title)}",
        f"started = {toml_string(job.started)}",
        f"ended = {toml_string(job.ended)}",
        f"exit_class = {toml_string(job.exit_class)}",
        f"summary = {toml_string(job.summary)}",
        f"files = {_value(list(job.files))}",
        "",
        "[inputs]",
    ]
    for key, value in job.inputs.items():
        if not _KEY.fullmatch(key):
            raise ValueError(f"input name {key!r} is not a bare TOML key")
        lines.append(f"{key} = {_value(value)}")
    return "\n".join(lines) + "\n"


def _write(path: Path, text: str) -> None:
    temporary = path.with_name(f".{path.name}.tmp")
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    os.replace(temporary, path)


def _read(path: Path) -> Job:
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
        if data["format"] != _FORMAT or data["exit_class"] not in EXIT_CLASSES:
            raise ValueError("unknown format or exit class")
        if not JOB_ID.fullmatch(data["id"]) or path.parent.name != data["id"]:
            raise ValueError("the id does not match the directory")
        return Job(
            id=data["id"],
            kind=data["kind"],
            title=data["title"],
            inputs=dict(data["inputs"]),
            started=data["started"],
            ended=data["ended"],
            exit_class=data["exit_class"],
            files=tuple(data["files"]),
            summary=data["summary"],
        )
    except (OSError, KeyError, ValueError, TypeError) as exc:
        raise ConfigurationError(f"{path}: cannot read the job ({exc})") from exc


class JobStore:
    """The jobs of one project, below its state directory.

    Opening the store marks every job without an end as interrupted.

    Args:
        state_dir: The state directory of the project; the jobs live in ``jobs/`` there.
    """

    def __init__(self, state_dir: Path) -> None:
        self.directory = state_dir / "jobs"
        self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        self._lock = threading.Lock()
        self._current: Job | None = None
        for job in self.all():
            if job.running:
                self._close(
                    job,
                    Outcome("interrupted", "interrupted: the server stopped"),
                )

    def _dir(self, job_id: str) -> Path | None:
        return self.directory / job_id if JOB_ID.fullmatch(job_id) else None

    def create(self, kind: str, title: str, inputs: Mapping[str, _Value]) -> Job:
        """Start the record of a job: its directory and ``job.toml`` without an end."""
        now = datetime.now(UTC)
        job = Job(
            f"{now:%Y%m%dT%H%M%S}Z-{now.microsecond:06x}",
            kind,
            title,
            dict(inputs),
            stamp(now),
        )
        directory = self.directory / job.id
        directory.mkdir(mode=0o700)
        _write(directory / "job.toml", _dump(job))
        return job

    def _close(self, job: Job, outcome: Outcome) -> Job:
        finished = Job(
            job.id,
            job.kind,
            job.title,
            job.inputs,
            job.started,
            stamp(),
            outcome.exit_class,
            outcome.files,
            outcome.summary,
        )
        directory = self.directory / job.id
        _write(directory / "result.json", json.dumps(outcome.document(), indent=2))
        _write(directory / "job.toml", _dump(finished))
        return finished

    def finish(self, job: Job, outcome: Outcome) -> Job:
        """Write the end of a job and its result; return the finished record."""
        if outcome.exit_class not in EXIT_CLASSES[1:]:
            raise ValueError(f"unknown exit class {outcome.exit_class!r}")
        return self._close(job, outcome)

    def get(self, job_id: str) -> Job | None:
        """The job with this id; ``None`` if the id has no valid shape or no job exists."""
        directory = self._dir(job_id)
        if directory is None or not (directory / "job.toml").is_file():
            return None
        return _read(directory / "job.toml")

    def result(self, job_id: str) -> dict[str, Any] | None:
        """The content of ``result.json`` of a job; ``None`` if there is none or it is
        not readable."""
        directory = self._dir(job_id)
        if directory is None:
            return None
        try:
            document = json.loads((directory / "result.json").read_text("utf-8"))
        except (OSError, ValueError):
            return None
        return document if isinstance(document, dict) else None

    def all(self) -> list[Job]:
        """Every job, newest first. A record that cannot be read shows as a failed job."""
        jobs = []
        for path in sorted(self.directory.iterdir(), reverse=True):
            if not JOB_ID.fullmatch(path.name) or not path.is_dir():
                continue
            try:
                jobs.append(_read(path / "job.toml"))
            except ConfigurationError as exc:
                jobs.append(
                    Job(
                        path.name,
                        "unreadable",
                        "unreadable job record",
                        {},
                        "",
                        "-",
                        "failed",
                        (),
                        str(exc),
                    )
                )
        return jobs

    def current(self) -> Job | None:
        """The job that runs now, if any."""
        return self._current

    def run(
        self,
        kind: str,
        title: str,
        inputs: Mapping[str, _Value],
        work: Callable[[], Outcome],
    ) -> Job:
        """Run `work` as a job in this thread, under the project lock.

        A refusal of the input (`ConfigurationError`, `SpecError`, `ValueError`,
        `OSError`) ends the job as ``failed`` with its text. Any other exception is a
        crash: the job ends as ``failed`` and the traceback goes to ``error.log`` in the
        job directory.

        Raises:
            Busy: If another action runs; no job is made.
        """
        if not self._lock.acquire(blocking=False):
            running = self._current
            raise Busy(
                "another action is running"
                + (f": {running.title}" if running else "")
                + ". Wait until it ends."
            )
        try:
            job = self.create(kind, title, inputs)
            self._current = job
            try:
                outcome = work()
            except (ConfigurationError, SpecError, ValueError, OSError) as exc:
                outcome = Outcome("failed", str(exc), message=str(exc))
            except Exception as exc:  # noqa: BLE001 - a crash is a result of the job
                _write(self.directory / job.id / "error.log", traceback.format_exc())
                text = f"crash: {type(exc).__name__}: {exc}"
                outcome = Outcome("failed", text, message=text)
            return self.finish(job, outcome)
        finally:
            self._current = None
            self._lock.release()
