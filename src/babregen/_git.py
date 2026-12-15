# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The few git calls of the review commands and of the interface (``git`` on ``PATH``).

A project may be a subfolder of its repository; every path given here is relative to the
project root, and the prefix of the project inside the repository is added.
"""

from __future__ import annotations

import os
import subprocess
from collections.abc import Sequence
from pathlib import Path

from babregen._tools import ConfigurationError, require_executable

__all__ = [
    "added_in",
    "commit_of",
    "commit_time",
    "commits_of",
    "is_ancestor",
    "is_committed_clean",
    "prefix",
    "run",
    "state",
    "states",
    "status_entries",
    "upstream_contains",
    "upstream_named",
]


def run(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """Run ``git`` with `args` in `root`; the output is read as UTF-8.

    Every call of this module only reads, so ``GIT_OPTIONAL_LOCKS=0`` is set: a ``git status``
    or ``git diff`` of a page view then takes no ``index.lock`` and cannot make a commit that
    runs at the same time fail. A caller that commits or pushes needs its own runner, with a time limit, no
    terminal, no date variables and the lock.

    Raises:
        ConfigurationError: If git is missing or prints text that is not UTF-8.
    """
    require_executable("git", "the review reads files at a commit")
    try:
        return subprocess.run(
            ["git", *args],
            cwd=root,
            env={**os.environ, "GIT_OPTIONAL_LOCKS": "0"},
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
    held = run(
        root, "--literal-pathspecs", "ls-tree", "--name-only", "HEAD", "--", path
    )
    if held.returncode != 0 or not held.stdout.strip():
        return "untracked"
    same = (
        run(
            root, "--literal-pathspecs", "diff", "--quiet", "HEAD", "--", path
        ).returncode
        == 0
    )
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


def upstream_named(root: Path) -> str:
    """The upstream that the configuration of the current branch names, as ``remote/branch``;
    ``""`` if it names none or the head is detached.

    The configuration can name an upstream that git cannot read, because the
    remote-tracking ref is gone (a pruned fetch, a renamed branch of the remote).
    `upstream_contains` answers ``None`` then, as for a branch without an upstream, and this
    function tells the two apart.
    """
    branch = run(root, "symbolic-ref", "-q", "--short", "HEAD")
    if branch.returncode != 0:
        return ""
    name = branch.stdout.strip()
    remote = run(root, "config", "--get", f"branch.{name}.remote")
    merge = run(root, "config", "--get", f"branch.{name}.merge")
    if remote.returncode != 0 or merge.returncode != 0:
        return ""
    return f"{remote.stdout.strip()}/{merge.stdout.strip().removeprefix('refs/heads/')}"


def added_in(root: Path, path: str) -> str:
    """The oldest commit in which a project file appears at its path; ``""`` if none.

    Any commit that brought the path counts, whether it added a new file or renamed or
    copied another one to it; the log of one path starts at that commit. The log of the
    path is asked without rename detection and without ``log.follow``, whatever the
    configuration of the user says, so that it does not continue under the old name.

    Raises:
        ConfigurationError: If the repository has no commit.
    """
    seen = commits_of(root, path)
    return seen[-1] if seen else ""


def commits_of(root: Path, path: str) -> list[str]:
    """Every commit that changed a project file at its path, the newest first.

    An evidence file of a gate or a coding is committed once, so more than one commit says
    that it was written again after it was committed. The log is asked as in `added_in`.

    Raises:
        ConfigurationError: If the repository has no commit.
    """
    seen = _out(
        root,
        "--literal-pathspecs",
        "-c",
        "log.follow=false",
        "log",
        "--no-renames",
        "--format=%H",
        "--",
        path,
    )
    return seen.splitlines()


def commit_time(root: Path, commit: str) -> int:
    """The committer time of `commit`, in seconds since the epoch.

    Raises:
        ConfigurationError: If `commit` is not a commit.
    """
    return int(_out(root, "show", "-s", "--format=%ct", commit))


_CHUNK = 500


def status_entries(
    root: Path, pathspecs: Sequence[str], ignored: bool = False
) -> list[tuple[str, str]]:
    """The entries of ``git status`` for literal `pathspecs`: the one reader of its format.

    Every untracked file is listed by itself, a rename is listed as a deletion and an
    addition, and with `ignored` the ignored files are listed too (code ``!!``).

    Args:
        root: The project root, in which git runs.
        pathspecs: Paths relative to `root`, taken as literal paths.
        ignored: Whether ignored files are listed.

    Returns:
        list[tuple[str, str]]: For each entry the two letters of its state and its path
            relative to the top of the repository, in the order of git.

    Raises:
        ConfigurationError: If git fails.
    """
    done = run(
        root,
        "--literal-pathspecs",
        "status",
        "--porcelain=v1",
        "-z",
        "--untracked-files=all",
        *(["--ignored"] if ignored else []),
        "--no-renames",
        "--",
        *pathspecs,
    )
    if done.returncode != 0:
        raise ConfigurationError(
            f"{root}: {done.stderr.strip() or 'git status failed'}"
        )
    return [
        (entry[:2], entry[3:])
        for entry in done.stdout.split("\0")
        if len(entry) > 3 and entry[2] == " "
    ]


def states(
    root: Path, paths: Sequence[str], inside: str | None = None
) -> dict[str, str]:
    """`state` of many project files with one ``git status`` per 500 files.

    The answers are those of `state` for each path: ``clean``, ``modified`` or ``untracked``
    (``HEAD`` holds no such file, also if it is staged, ignored or gone).

    Args:
        root: The project root.
        paths: Project files, relative to `root`, taken as literal paths.
        inside: The path of the project inside its repository, with a trailing slash, if
            the caller knows it (`prefix`); asked of git otherwise.

    Returns:
        dict[str, str]: One entry per path.

    Raises:
        ConfigurationError: If git fails.
    """
    names = list(dict.fromkeys(paths))
    if not names:
        return {}
    where = prefix(root) if inside is None else inside
    code: dict[str, str] = {}
    for start in range(0, len(names), _CHUNK):
        chunk = names[start : start + _CHUNK]
        code.update((path, state) for state, path in status_entries(root, chunk, True))
    result = {}
    for path in names:
        found = code.get(where + path)
        if found is None:
            # not listed: unchanged, or never in HEAD and not on disk either
            result[path] = "clean" if os.path.lexists(root / path) else "untracked"
        elif found in ("??", "!!") or found[0] == "A":
            result[path] = "untracked"
        else:
            result[path] = "modified"
    return result
