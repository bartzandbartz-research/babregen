# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of the unit babregen.ui.jobs, long jobs (regen/units/ui.jobs.toml).

A long job is a subprocess with an argument list, in its own process group, with its output
in log files. These tests run small Python programs, not babregen, so they are fast; the
commands themselves are run by the tests of the step pages.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
import tomllib

import pytest
from ui_client import Client, running

from babregen import load_spec
from babregen.ui import steps
from babregen.ui.jobs import Busy, JobStore, Outcome

pytestmark = pytest.mark.regen


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def gone(pid: int, seconds: float = 5) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if not alive(pid):
            return True
        time.sleep(0.02)
    return False


def program(code: str, *more: str) -> list[str]:
    return [sys.executable, "-c", code, *more]


@pytest.fixture
def store(tmp_path):
    state = JobStore(tmp_path / "state")
    state.runner.grace = 0.5
    return state


def start(store, tmp_path, code, *more, collect=None):
    return store.runner.start(
        "demo",
        "A demo",
        {"unit": "x"},
        program(code, *more),
        tmp_path,
        collect or (lambda code: Outcome(message="read")),
    )


def wait(store, job, seconds=10):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        now = store.get(job.id)
        if not now.running:
            return now
        time.sleep(0.02)
    raise AssertionError("the job did not end")


@pytest.mark.parametrize(
    ("code", "exit_class"), [(0, "ok"), (1, "result"), (2, "failed"), (7, "failed")]
)
def test_the_exit_code_decides_the_class(store, tmp_path, code, exit_class):
    job = start(
        store,
        tmp_path,
        "import sys; print('out'); print('babregen: the reason', file=sys.stderr); sys.exit(int(sys.argv[1]))",
        str(code),
    )
    done = wait(store, job)
    assert done.exit_class == exit_class
    if exit_class == "failed":
        assert (
            done.summary == "out"
            or "reason" in done.summary
            or "exit code" in done.summary
        )
    assert store.result(job.id)["message"] == "read"
    assert store.current() is None


def test_the_record_holds_the_argv_the_pid_and_the_start_and_the_logs_are_private(
    store, tmp_path
):
    job = start(
        store, tmp_path, "import sys; print(sys.stdin.read() == '', flush=True)"
    )
    done = wait(store, job)
    record = tomllib.loads((store.directory / job.id / "job.toml").read_text())
    assert record["argv"][0] == sys.executable and record["pid"] == job.pid > 0
    assert record["started"] and record["ended"] and done.argv == tuple(record["argv"])
    for name in ("stdout.log", "stderr.log"):
        assert (store.directory / job.id / name).stat().st_mode & 0o777 == 0o600
    assert "True" in store.runner.tail(job.id)  # the standard input is closed


def test_the_argument_list_never_goes_through_a_shell(store, tmp_path):
    hostile = "x; echo pwned > hacked.txt $(id) `id`"
    job = start(store, tmp_path, "import sys; print(sys.argv[1])", hostile)
    wait(store, job)
    assert hostile in store.runner.tail(job.id)
    assert not (tmp_path / "hacked.txt").exists()


def test_a_second_long_job_is_refused_with_a_link_to_the_running_one(store, tmp_path):
    first = start(store, tmp_path, "import time; time.sleep(30)")
    with pytest.raises(Busy) as refused:
        start(store, tmp_path, "pass")
    assert refused.value.job_id == first.id and "A demo" in str(refused.value)
    assert len(store.all()) == 1  # the refused job made no record
    store.runner.cancel(first.id)
    wait(store, first)


def test_a_step_that_reads_stays_possible_and_one_that_writes_waits(store, tmp_path):
    first = start(store, tmp_path, "import time; time.sleep(30)")
    assert store.run("read", "reads", {}, Outcome).exit_class == "ok"
    with pytest.raises(Busy, match="a long job is running: A demo.*waits") as refused:
        store.run("write", "writes", {}, Outcome, writes=True)
    assert refused.value.job_id == first.id
    assert store.current().id == first.id  # the bar names the long job
    store.runner.cancel(first.id)
    wait(store, first)
    assert store.run("write", "writes", {}, Outcome, writes=True).exit_class == "ok"


def test_cancel_ends_the_whole_process_group_and_says_cancelled(store, tmp_path):
    code = (
        "import subprocess, sys, time; "
        "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)']); "
        "print(child.pid, flush=True); time.sleep(60)"
    )
    job = start(store, tmp_path, code)
    for _ in range(200):
        if re.search(r"\d+", store.runner.tail(job.id)):
            break
        time.sleep(0.02)
    child = int(re.search(r"\d+", store.runner.tail(job.id)).group())
    assert alive(job.pid) and alive(child)
    assert store.runner.cancel(job.id)
    done = wait(store, job)
    assert (done.exit_class, done.summary) == ("cancelled", "cancelled by the person")
    assert gone(job.pid) and gone(child)
    with pytest.raises(ProcessLookupError):
        os.killpg(job.pid, 0)  # the group is gone
    assert not store.runner.cancel(job.id)  # nothing runs any more


def test_cancel_also_ends_a_child_that_the_job_started_in_its_own_session(
    store, tmp_path
):
    """The evaluations of a mutant run in a session of their own; without their parent
    nothing would stop one that loops for ever."""
    code = (
        "import subprocess, sys, time; "
        "child = subprocess.Popen([sys.executable, '-c', 'while True: pass'], "
        "start_new_session=True); "
        "print(child.pid, flush=True); time.sleep(60)"
    )
    job = start(store, tmp_path, code)
    for _ in range(200):
        if re.search(r"\d+", store.runner.tail(job.id)):
            break
        time.sleep(0.02)
    child = int(re.search(r"\d+", store.runner.tail(job.id)).group())
    assert alive(child) and os.getpgid(child) != os.getpgid(job.pid)
    assert store.runner.cancel(job.id)
    assert wait(store, job).exit_class == "cancelled"
    assert gone(job.pid) and gone(child)


def test_a_process_that_ignores_the_terminate_signal_is_killed_after_the_grace(
    store, tmp_path
):
    code = "import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); print('ready', flush=True); time.sleep(60)"
    job = start(store, tmp_path, code)
    while "ready" not in store.runner.tail(job.id):
        time.sleep(0.02)
    began = time.monotonic()
    store.runner.cancel(job.id)
    assert wait(store, job).exit_class == "cancelled" and gone(job.pid)
    assert 0.3 < time.monotonic() - began < 5


def test_a_job_killed_by_a_signal_is_interrupted(store, tmp_path):
    job = start(
        store, tmp_path, "import os, signal; os.kill(os.getpid(), signal.SIGKILL)"
    )
    done = wait(store, job)
    assert (done.exit_class, done.summary) == (
        "interrupted",
        "interrupted: killed by signal 9",
    )


def test_a_result_that_cannot_be_read_fails_the_job(store, tmp_path):
    def broken(code):
        raise KeyError("planted")

    done = wait(store, start(store, tmp_path, "pass", collect=broken))
    assert done.exit_class == "failed" and "cannot read the result" in done.summary


def test_stopping_the_server_stops_the_long_job_and_records_it(store, tmp_path):
    job = start(store, tmp_path, "import time; time.sleep(60)")
    store.runner.stop()
    done = store.get(job.id)
    assert (done.exit_class, done.summary) == (
        "interrupted",
        "interrupted: the server stopped",
    )
    assert gone(job.pid)
    store.runner.stop()  # nothing runs: a second stop is harmless


def record_as_running(store, argv, pid):
    """A job record as a server that was killed would have left it."""
    job = store.create("demo", "Left running", {})
    path = store.directory / job.id / "job.toml"
    text = path.read_text().replace("argv = []", "argv = " + json.dumps(list(argv)))
    path.write_text(text.replace("pid = 0", f"pid = {pid}"))
    return job


def test_a_restart_stops_the_group_of_a_job_whose_pid_is_still_that_job(tmp_path):
    state = tmp_path / "state"
    first = JobStore(state)
    argv = program("import time; time.sleep(60)")
    orphan = subprocess.Popen(argv, start_new_session=True)
    job = record_as_running(first, argv, orphan.pid)
    second = JobStore(state)
    second.runner.grace = 0.5
    assert orphan.wait(10) is not None  # the same process was stopped
    done = second.get(job.id)
    assert (done.exit_class, done.summary) == (
        "interrupted",
        "interrupted: the server stopped",
    )


def test_a_restart_leaves_a_foreign_process_that_reused_the_pid_alone(tmp_path):
    state = tmp_path / "state"
    first = JobStore(state)
    foreign = subprocess.Popen(
        program("import time; time.sleep(60)"), start_new_session=True
    )
    try:
        job = record_as_running(
            first, program("print('the job that was')"), foreign.pid
        )
        second = JobStore(state)
        assert second.get(job.id).exit_class == "interrupted"
        assert alive(foreign.pid) and foreign.poll() is None  # not killed
    finally:
        foreign.kill()
        foreign.wait()


def test_a_restart_with_a_dead_pid_only_marks_the_job(tmp_path):
    state = tmp_path / "state"
    quick = subprocess.Popen(program("pass"))
    quick.wait()
    first = JobStore(state)
    job = record_as_running(first, program("pass"), quick.pid)
    assert JobStore(state).get(job.id).exit_class == "interrupted"


def test_the_job_page_of_a_running_job_shows_time_log_progress_and_cancel(
    tmp_path, git_repo
):
    with running(git_repo) as srv:
        srv.app.store.runner.grace = 0.5
        browser = Client(srv)
        browser.login()
        code = "import time, sys; print('M001 killed (x)', file=sys.stderr, flush=True); time.sleep(60)"
        job = srv.app.store.runner.start(
            "mutate",
            "Mutation analysis",
            {"unit": "x"},
            program(code),
            git_repo,
            lambda c: Outcome(),
        )
        while "M001" not in srv.app.store.runner.tail(job.id):
            time.sleep(0.02)
        page = browser.get(f"/jobs/{job.id}").body
        assert 'data-refresh="3"' in page and "running: Mutation analysis" in page
        assert "<dt>elapsed</dt>" in page and "1 mutants done." in page
        assert "M001 killed (x)" in page and f'action="/jobs/{job.id}/cancel"' in page
        assert "<h2>Command</h2>" in page
        other = browser.post("/jobs/20260101T000000Z-abcdef/cancel", {})
        assert other.status == 409 and "not running" in other.body
        reply = browser.post(f"/jobs/{job.id}/cancel", {})
        assert reply.status == 303 and reply.headers["location"] == f"/jobs/{job.id}"
        done = wait(srv.app.store, job)
        assert done.exit_class == "cancelled" and gone(job.pid)
        page = browser.get(f"/jobs/{job.id}").body
        assert (
            'data-refresh="0"' in page
            and "cancelled" in page
            and "<form" not in page.split("<h2>Log</h2>")[1].split("</main>")[0]
        )
        assert browser.post(f"/jobs/{job.id}/cancel", {}).status == 409
        assert browser.post(f"/jobs/{job.id}/cancel", {}, token=False).status == 403


def test_a_second_long_start_over_the_socket_answers_409_with_a_link(
    tmp_path, git_repo
):
    with running(git_repo) as srv:
        srv.app.store.runner.grace = 0.5
        browser = Client(srv)
        browser.login()
        first = srv.app.store.runner.start(
            "mutate",
            "Mutation analysis",
            {},
            program("import time; time.sleep(60)"),
            git_repo,
            lambda c: Outcome(),
        )
        plan = steps.STEPS["mutate"].plan(
            steps.Context(git_repo, load_spec(git_repo)),
            {"unit": "samplepkg.core.calc", "max": "", "timeout": ""},
        )
        reply = browser.post(
            "/step/mutate",
            {
                "unit": "samplepkg.core.calc",
                "phase": "start",
                "argv_sha256": plan.digest,
            },
        )
        assert reply.status == 409
        assert (
            f'href="/jobs/{first.id}"' in reply.body
            and "Mutation analysis" in reply.body
        )
        writer = browser.post("/pilots", {"pilot": "samplepkg.core"})
        assert writer.status == 409 and "waits until it ends" in writer.body
        assert (
            browser.post("/step/check", {}).status == 303
        )  # a step that reads goes on
        srv.app.store.runner.cancel(first.id)
        wait(srv.app.store, first)


def test_a_second_server_for_the_same_project_is_refused_and_the_job_of_the_first_lives(
    tmp_path, git_repo
):
    from babregen._tools import ConfigurationError
    from babregen.ui.project import Project
    from babregen.ui.server import create_server

    with running(git_repo) as first:
        job = first.app.store.runner.start(
            "mutate",
            "Long job",
            {},
            program("import time; time.sleep(60)"),
            git_repo,
            lambda c: Outcome(),
        )
        with pytest.raises(ConfigurationError) as refused:
            create_server(Project.open(git_repo), 0)
        assert f"already runs for this project at {first.origin}/" in str(refused.value)
        assert "launch" not in str(refused.value)  # the address carries no token
        assert (
            alive(job.pid) and first.app.store.get(job.id).running
        )  # nothing was recovered
        with pytest.raises(ConfigurationError, match="already runs"):
            create_server(Project.open(git_repo), first.port + 1)
        first.app.store.runner.grace = 0.5
        first.app.store.runner.cancel(job.id)
        wait(first.app.store, job)
    # the first server is gone, its lock with it: a new one takes over
    create_server(Project.open(git_repo), 0).server_close()


def test_the_command_ends_with_code_2_naming_the_running_server(git_repo, capsys):
    from babregen.cli import main

    with running(git_repo) as first:
        assert main(["--root", str(git_repo), "ui", "--no-browser", "--port", "0"]) == 2
    err = capsys.readouterr().err
    assert "already runs for this project at " + first.origin in err
