# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of the unit babregen._git (regen/units/_git.toml).

The module is the one place of babregen that starts git. These tests pin what every
caller relies on: how git is started (UTF-8, no optional lock), the one wording for a git
that refuses, the bytes of a file at a commit, and the answers of the questions about a
project file. Each test builds its own small repository in a temporary directory; the
project is the subfolder ``proj`` of it, because a project may be one.
"""

from __future__ import annotations

import ast
import os
import signal
import stat
import subprocess
import threading
import time
from pathlib import Path

import pytest
from conftest import git

from babregen import _git
from babregen._tools import ConfigurationError, ExternalToolError

pytestmark = pytest.mark.regen


@pytest.fixture
def project(tmp_path: Path, monkeypatch) -> Path:
    """A repository with one commit whose project is the subfolder ``proj``."""
    monkeypatch.setenv("LC_ALL", "C")  # git speaks English, whatever the developer set
    top = tmp_path / "top"
    project = top / "proj"
    project.mkdir(parents=True)
    git(top, "init", "-q", "-b", "main")
    (project / "a.txt").write_text("one\n", encoding="utf-8")
    (top / "outside.txt").write_text("not in the project\n", encoding="utf-8")
    git(top, "add", ".")
    git(top, "commit", "-q", "-m", "one")
    return project


def test_the_public_names_are_pinned():
    assert sorted(_git.__all__) == [
        "TIMEOUT",
        "WORKTREE_TIMEOUT",
        "added_in",
        "blob",
        "commit",
        "commit_of",
        "commits_of",
        "is_ancestor",
        "is_committed_clean",
        "out",
        "prefix",
        "run",
        "state",
        "states",
        "status_entries",
    ]


def test_run_returns_the_status_and_the_text_of_git(project: Path):
    done = _git.run(project, "rev-parse", "--show-prefix")
    assert (done.returncode, done.stdout, done.stderr) == (0, "proj/\n", "")
    refused = _git.run(project, "rev-parse", "--verify", "no-such-rev")
    assert refused.returncode != 0
    assert "fatal" in refused.stderr


def test_a_status_takes_no_optional_lock_and_leaves_the_index_alone(project: Path):
    index = project.parent / ".git" / "index"
    path = project / "a.txt"
    os.utime(path, (1_000_000_000, 1_000_000_000))  # same content, another time
    before = index.read_bytes()
    assert _git.run(project, "status", "--porcelain").stdout == ""
    assert _git.states(project, ["a.txt"]) == {"a.txt": "clean"}
    assert index.read_bytes() == before
    # the control: a git that may take the optional lock writes the refreshed index
    git(project, "status", "--porcelain")
    assert index.read_bytes() != before


def test_text_that_is_not_utf_8_is_a_configuration_error(project: Path):
    (project / "latin1.txt").write_bytes("caf\xe9\n".encode("latin-1"))
    (project / "utf8.txt").write_text("café\n", encoding="utf-8")
    git(project, "add", ".")
    git(project, "commit", "-q", "-m", "two")
    assert _git.run(project, "show", "HEAD:./utf8.txt").stdout == "café\n"
    with pytest.raises(
        ConfigurationError, match="git show printed text that is not UTF-8"
    ):
        _git.run(project, "show", "HEAD:./latin1.txt")


def test_a_missing_git_is_an_external_tool_error(project: Path, tmp_path, monkeypatch):
    empty = tmp_path / "empty"
    empty.mkdir()
    monkeypatch.setenv("PATH", str(empty))
    for call in (
        lambda: _git.run(project, "status"),
        lambda: _git.out(project, "status"),
        lambda: _git.blob(project, "HEAD", "a.txt"),
    ):
        with pytest.raises(ExternalToolError, match="'git' was not found on PATH"):
            call()


def test_out_keeps_leading_blanks_and_drops_the_last_newline(project: Path):
    (project / "a.txt").write_text("two\n", encoding="utf-8")
    assert _git.out(project, "status", "--porcelain") == " M proj/a.txt"
    assert _git.out(project, "rev-parse", "--show-prefix") == "proj/"


def test_a_git_that_refuses_names_the_command_and_the_place(project: Path, tmp_path):
    with pytest.raises(ConfigurationError) as no_repository:
        _git.out(tmp_path, "rev-parse", "--show-prefix")
    assert str(no_repository.value).startswith(
        f"git rev-parse failed in {tmp_path}: fatal: not a git repository"
    )
    # options before the command and values of -c are not taken for the command
    with pytest.raises(ConfigurationError, match=r"^git log failed in .*: fatal: "):
        _git.out(project, "-c", "log.follow=false", "log", "no-such-rev")
    with pytest.raises(ConfigurationError, match=r"^git status failed in .*: fatal: "):
        _git.status_entries(tmp_path, ["."])
    with pytest.raises(ConfigurationError, match=r"^git merge-base failed in .*: "):
        _git.is_ancestor(project, "no-such-rev")
    with pytest.raises(ConfigurationError, match=r"^git rev-parse failed in "):
        _git.commit_of(project, "no-such-rev")


def test_blob_gives_the_bytes_of_a_file_as_a_commit_holds_it(project: Path):
    raw = "caf\xe9\r\n".encode("latin-1")
    (project / "latin1.txt").write_bytes(raw)
    git(project, "add", ".")
    git(project, "commit", "-q", "-m", "two")
    (project / "latin1.txt").write_bytes(b"changed after the commit\n")
    assert _git.blob(project, "HEAD", "latin1.txt") == raw
    assert _git.blob(project, "HEAD~1", "a.txt") == b"one\n"
    assert _git.blob(project, "HEAD~1", "latin1.txt") is None
    assert _git.blob(project, "HEAD", "no-such-file.txt") is None
    assert _git.blob(project, "no-such-rev", "a.txt") is None
    # a path is read below the project, not below the top of the repository
    assert _git.blob(project, "HEAD", "outside.txt") is None


def test_the_status_lists_a_rename_as_a_deletion_and_an_addition(project: Path):
    git(project, "mv", "a.txt", "b.txt")
    (project / "new.txt").write_text("x\n", encoding="utf-8")
    assert sorted(_git.status_entries(project, ["."])) == [
        ("??", "proj/new.txt"),
        ("A ", "proj/b.txt"),
        ("D ", "proj/a.txt"),
    ]


def test_the_state_of_a_project_file(project: Path):
    (project / "new.txt").write_text("x\n", encoding="utf-8")
    assert _git.state(project, "a.txt") == "clean"
    assert _git.state(project, "new.txt") == "untracked"
    git(project, "add", "new.txt")
    assert _git.state(project, "new.txt") == "untracked"  # staged, not in HEAD
    assert not _git.is_committed_clean(project, "new.txt")
    (project / "a.txt").write_text("two\n", encoding="utf-8")
    assert _git.state(project, "a.txt") == "modified"
    names = ["a.txt", "new.txt", "gone.txt"]
    assert _git.states(project, names) == {n: _git.state(project, n) for n in names}
    assert _git.states(project, names, "proj/") == _git.states(project, names)
    assert _git.states(project, []) == {}


def test_the_questions_about_commits(project: Path):
    first = _git.commit_of(project)
    assert len(first) == 40
    assert _git.prefix(project) == "proj/"
    assert _git.prefix(project.parent) == ""
    (project / "a.txt").write_text("two\n", encoding="utf-8")
    git(project, "commit", "-q", "-a", "-m", "two")
    second = _git.commit_of(project)
    assert _git.commits_of(project, "a.txt") == [second, first]
    assert _git.added_in(project, "a.txt") == first
    assert _git.added_in(project, "no-such-file.txt") == ""
    assert _git.is_ancestor(project, first) and not _git.is_ancestor(
        project, second, first
    )


def _a_git_that_hangs(directory: Path, monkeypatch) -> None:
    """Put a ``git`` first on ``PATH`` that never answers."""
    directory.mkdir()
    fake = directory / "git"
    fake.write_text("#!/bin/sh\nexec sleep 30\n", encoding="utf-8")
    fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("PATH", f"{directory}{os.pathsep}{os.environ['PATH']}")


def test_the_two_limits_are_sixty_and_six_hundred_seconds():
    assert (_git.TIMEOUT, _git.WORKTREE_TIMEOUT) == (60.0, 600.0)


def test_a_git_that_does_not_end_in_time_is_stopped(
    project: Path, tmp_path, monkeypatch
):
    _a_git_that_hangs(tmp_path / "bin", monkeypatch)
    monkeypatch.setattr(_git, "TIMEOUT", 0.2)
    started = time.monotonic()
    for call, command in (
        (lambda: _git.run(project, "status"), "status"),
        (lambda: _git.out(project, "-c", "a=b", "rev-parse", "HEAD"), "rev-parse"),
        (lambda: _git.blob(project, "HEAD", "a.txt"), "cat-file"),
        (lambda: _git.status_entries(project, ["."]), "status"),
        (lambda: _git.state(project, "a.txt"), "ls-tree"),
        (lambda: _git.is_ancestor(project, "HEAD"), "merge-base"),
    ):
        with pytest.raises(ConfigurationError) as stopped:
            call()
        assert (
            str(stopped.value) == f"git {command} did not end within 0.2 s in {project}"
        )
    # a limit of the caller comes before the limit of the module
    with pytest.raises(
        ConfigurationError, match=r"git status did not end within 0.1 s"
    ):
        _git.run(project, "status", timeout=0.1)
    with pytest.raises(ConfigurationError, match=r"git log did not end within 0.1 s"):
        _git.out(project, "log", timeout=0.1)
    assert time.monotonic() - started < 15


def test_no_other_module_of_the_package_starts_git():
    """A command that begins with ``"git"`` is written in this module only.

    Docstring examples are text and are not read: they build sample repositories.
    """
    package = Path(_git.__file__).parent
    found = []
    for path in sorted(package.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.List | ast.Tuple)
                and node.elts
                and isinstance(node.elts[0], ast.Constant)
                and node.elts[0].value == "git"
            ):
                found.append(f"{path.relative_to(package).as_posix()}:{node.lineno}")
    assert [where.split(":")[0] for where in found] == ["_git.py"], found


def test_commit_takes_the_named_paths_and_nothing_else(tmp_path):
    for args in (
        ["init", "-q"],
        ["config", "user.name", "t"],
        ["config", "user.email", "t@example.org"],
    ):
        subprocess.run(["git", *args], cwd=tmp_path, check=True)
    for name in ("a.txt", "b.txt"):
        (tmp_path / name).write_text(name)
    subprocess.run(["git", "add", "b.txt"], cwd=tmp_path, check=True)
    head = _git.commit(tmp_path, ["a.txt"], "a")
    assert _git.out(tmp_path, "show", "--name-only", "--format=") == "a.txt"
    assert _git.out(tmp_path, "status", "--porcelain") == "A  b.txt"
    assert _git.commit(tmp_path, ["a.txt"], "a again") == head
    (tmp_path / "a.txt").unlink()
    assert _git.commit(tmp_path, ["a.txt"], "gone") != head


def test_a_stop_during_a_commit_waits_for_its_end(tmp_path):
    for args in (
        ["init", "-q"],
        ["config", "user.name", "t"],
        ["config", "user.email", "t@example.org"],
    ):
        subprocess.run(["git", *args], cwd=tmp_path, check=True)
    hook = tmp_path / ".git/hooks/pre-commit"
    hook.write_text("#!/bin/sh\nsleep 2\n")
    hook.chmod(0o755)
    (tmp_path / "a.txt").write_text("a")
    main = threading.get_ident()
    before = signal.signal(signal.SIGINT, signal.default_int_handler)
    stop = threading.Timer(0.8, signal.pthread_kill, (main, signal.SIGINT))
    try:
        stop.start()
        with pytest.raises(KeyboardInterrupt):
            _git.commit(tmp_path, ["a.txt"], "add a")
            time.sleep(5)  # if the commit ended before the signal
    finally:
        stop.join()
        signal.signal(signal.SIGINT, before)
    assert not (tmp_path / ".git/index.lock").exists()
    assert _git.out(tmp_path, "log", "--format=%s") == "add a"
