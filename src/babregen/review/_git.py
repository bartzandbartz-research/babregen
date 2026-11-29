# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The few git calls of the review commands (``git`` on ``PATH``, nothing else).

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
    "show",
    "upstream_contains",
]


def _run(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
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
    done = _run(root, *args)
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


def show(root: Path, commit: str, path: str) -> str:
    """The text of a project file at `commit`.

    `path` is relative to `root` and uses ``/`` separators.

    Raises:
        ConfigurationError: If the file does not exist at `commit`.
    """
    where = f"{prefix(root)}{path}"
    done = _run(root, "show", f"{commit}:{where}")
    if done.returncode != 0:
        raise ConfigurationError(f"{path}: not in the repository at {commit}")
    return done.stdout


def commit_of(root: Path, rev: str = "HEAD") -> str:
    """The full SHA of `rev`.

    Raises:
        ConfigurationError: If `rev` is not a commit.
    """
    return _out(root, "rev-parse", "--verify", f"{rev}^{{commit}}")


def is_committed_clean(root: Path, path: str) -> bool:
    """Whether a project file is tracked and equals its content at ``HEAD``.

    ``False`` if the file is untracked, modified, or staged but not committed.
    """
    tracked = _run(root, "ls-files", "--error-unmatch", "--", path)
    if tracked.returncode != 0:
        return False
    return _run(root, "diff", "--quiet", "HEAD", "--", path).returncode == 0


def is_ancestor(root: Path, ancestor: str, descendant: str = "HEAD") -> bool:
    """Whether `ancestor` is `descendant` or lies in its history.

    Raises:
        ConfigurationError: If one of the two is not a commit.
    """
    done = _run(root, "merge-base", "--is-ancestor", ancestor, descendant)
    if done.returncode not in (0, 1):
        raise ConfigurationError(f"{root}: {done.stderr.strip()}")
    return done.returncode == 0


def upstream_contains(root: Path, commit: str) -> bool | None:
    """Whether the upstream of the current branch contains `commit`.

    ``None`` if the branch has no upstream; otherwise whether `commit` is on it, as far
    as the last fetch knows.
    """
    upstream = _run(root, "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}")
    if upstream.returncode != 0:
        return None
    return is_ancestor(root, commit, upstream.stdout.strip())


def added_in(root: Path, path: str) -> str:
    """The oldest commit that added a project file; ``""`` if no commit did.

    Raises:
        ConfigurationError: If the repository has no commit.
    """
    added = _out(root, "log", "--diff-filter=A", "--format=%H", "--", path)
    return added.splitlines()[-1] if added else ""


def commit_time(root: Path, commit: str) -> int:
    """The committer time of `commit`, in seconds since the epoch.

    Raises:
        ConfigurationError: If `commit` is not a commit.
    """
    return int(_out(root, "show", "-s", "--format=%ct", commit))
