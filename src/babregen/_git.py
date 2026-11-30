# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The few git calls of the review commands and of the interface (``git`` on ``PATH``).

A project may be a subfolder of its repository; every path given here is relative to the
project root, and the prefix of the project inside the repository is added.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

from babregen._tools import ConfigurationError, require_executable

__all__ = [
    "added_in",
    "commit_of",
    "commit_time",
    "is_ancestor",
    "is_committed_clean",
    "prefix",
    "run",
    "state",
    "upstream_contains",
]


def run(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """Run ``git`` with `args` in `root`; the output is read as UTF-8.

    Raises:
        ConfigurationError: If git is missing or prints text that is not UTF-8.
    """
    require_executable("git", "the review reads files at a commit")
    try:
        return subprocess.run(
            ["git", *args],
            cwd=root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
    except UnicodeDecodeError as exc:
        raise ConfigurationError(
            f"{root}: git {args[0]} printed text that is not UTF-8 ({exc.reason})"
        ) from exc


def _out(root: Path, *args: str) -> str:
    done = run(root, *args)
    if done.returncode != 0:
        message = done.stderr.strip() or f"git {args[0]} failed"
        raise ConfigurationError(f"{root}: {message}")
    return done.stdout.rstrip("\n")


def prefix(root: Path) -> str:
    """The path of the project `root` inside its repository, with a trailing slash.

    ``""`` if the project is the top of the repository.

    Raises:
        ConfigurationError: If `root` is not inside a git repository.
    """
    return _out(root, "rev-parse", "--show-prefix")


def commit_of(root: Path, rev: str = "HEAD") -> str:
    """The full SHA of `rev`.

    Raises:
        ConfigurationError: If `rev` is not a commit.
    """
    return _out(root, "rev-parse", "--verify", f"{rev}^{{commit}}")


def state(root: Path, path: str) -> str:
    """Where a project file stands against ``HEAD``: ``clean``, ``modified`` or ``untracked``.

    ``untracked`` means that ``HEAD`` holds no such file: it was never committed (it may be
    staged). ``modified`` means that it is in ``HEAD`` and the working tree or the index
    differs.
    """
    held = run(root, "ls-tree", "--name-only", "HEAD", "--", path)
    if held.returncode != 0 or not held.stdout.strip():
        return "untracked"
    same = run(root, "diff", "--quiet", "HEAD", "--", path).returncode == 0
    return "clean" if same else "modified"


def is_committed_clean(root: Path, path: str) -> bool:
    """Whether a project file is in ``HEAD`` and equals its content there.

    ``False`` if the file is untracked, modified, or staged but not committed.
    """
    return state(root, path) == "clean"


def is_ancestor(root: Path, ancestor: str, descendant: str = "HEAD") -> bool:
    """Whether `ancestor` is `descendant` or lies in its history.

    Raises:
        ConfigurationError: If one of the two is not a commit.
    """
    done = run(root, "merge-base", "--is-ancestor", ancestor, descendant)
    if done.returncode not in (0, 1):
        raise ConfigurationError(f"{root}: {done.stderr.strip()}")
    return done.returncode == 0


def upstream_contains(root: Path, commit: str) -> bool | None:
    """Whether the upstream of the current branch contains `commit`.

    ``None`` if the branch has no upstream; otherwise whether `commit` is on it, as far
    as the last fetch knows.
    """
    upstream = run(root, "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}")
    if upstream.returncode != 0:
        return None
    return is_ancestor(root, commit, upstream.stdout.strip())


def added_in(root: Path, path: str) -> str:
    """The oldest commit in which a project file appears at its path; ``""`` if none.

    Any commit that brought the path counts, whether it added a new file or renamed or
    copied another one to it; the log of one path starts at that commit. The log of the
    path is asked without rename detection and without ``log.follow``, whatever the
    configuration of the user says, so that it does not continue under the old name.

    Raises:
        ConfigurationError: If the repository has no commit.
    """
    seen = _out(
        root, "-c", "log.follow=false", "log", "--no-renames", "--format=%H", "--", path
    )
    return seen.splitlines()[-1] if seen else ""


def commit_time(root: Path, commit: str) -> int:
    """The committer time of `commit`, in seconds since the epoch.

    Raises:
        ConfigurationError: If `commit` is not a commit.
    """
    return int(_out(root, "show", "-s", "--format=%ct", commit))
