# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The git calls of babregen (``git`` on ``PATH``): this module alone starts git.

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
    "TIMEOUT",
    "WORKTREE_TIMEOUT",
    "added_in",
    "blob",
    "commit",
    "commit_of",
    "commit_time",
    "commits_of",
    "is_ancestor",
    "is_committed_clean",
    "out",
    "prefix",
    "run",
    "state",
    "states",
    "status_entries",
    "upstream_contains",
    "upstream_named",
]


TIMEOUT = 60.0
"""Seconds one git call may take: every call of babregen but the checkout of a worktree."""

WORKTREE_TIMEOUT = 600.0
"""Seconds ``git worktree add`` may take: it checks out the whole repository."""


def _start(
    root: Path, args: Sequence[str], timeout: float | None = None
) -> subprocess.CompletedProcess[bytes]:
    """Start ``git`` with `args` in `root` and wait for it: the one start of git.

    A git that does not end within `timeout` seconds (`TIMEOUT` if ``None``) is stopped.
    """
    limit = TIMEOUT if timeout is None else timeout
    require_executable("git", "babregen reads the repository with git")
    try:
        return subprocess.run(
            ["git", *args],
            cwd=root,
            env={**os.environ, "GIT_OPTIONAL_LOCKS": "0"},
            capture_output=True,
            check=False,
            timeout=limit,
        )
    except subprocess.TimeoutExpired as exc:
        raise ConfigurationError(
            f"git {_command(args)} did not end within {limit:g} s in {root}"
        ) from exc


def _command(args: Sequence[str]) -> str:
    """The git command among `args`: the first that is no option and no ``-c`` value."""
    return next((a for a in args if not a.startswith("-") and "=" not in a), "")


def run(
    root: Path, *args: str, timeout: float | None = None
) -> subprocess.CompletedProcess[str]:
    """Run ``git`` with `args` in `root`; the output is read as UTF-8.

    ``GIT_OPTIONAL_LOCKS=0`` is set: a ``git status`` or ``git diff`` then takes no
    ``index.lock`` for a refresh and cannot make a commit that runs at the same time fail.
    A command that changes the repository still takes the locks it needs. A caller that
    commits or pushes needs its own runner, with no terminal and no date variables.

    A git that does not end in time is stopped: a hanging git ends the command of babregen
    with a clear refusal and not with a hang.

    Args:
        root: The directory in which git runs.
        *args: The arguments of git.
        timeout: The seconds git may take; ``None``: `TIMEOUT`.

    Returns:
        subprocess.CompletedProcess[str]: The exit status and the two outputs as text.

    Raises:
        ExternalToolError: If git is not on ``PATH``.
        ConfigurationError: If git prints text that is not UTF-8, or does not end in time
            (``git COMMAND did not end within N s in ROOT``).

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import _git

        with TemporaryDirectory() as tmp:
            print(_git.run(Path(tmp), "rev-parse", "--is-inside-work-tree").returncode)
        ```
    """
    done = _start(root, args, timeout)
    try:
        return subprocess.CompletedProcess(
            done.args,
            done.returncode,
            done.stdout.decode("utf-8"),
            done.stderr.decode("utf-8"),
        )
    except UnicodeDecodeError as exc:
        raise ConfigurationError(
            f"{root}: git {_command(args)} printed text that is not UTF-8 ({exc.reason})"
        ) from exc


def out(root: Path, *args: str, timeout: float | None = None) -> str:
    """The output of ``git`` with `args` in `root`, without the trailing newline.

    Leading blanks stay. A git that refuses (no repository, no such commit, a locked
    index) is an error of the input with the words of git, in one wording for every
    command of babregen.

    Args:
        root: The directory in which git runs.
        *args: The arguments of git.
        timeout: The seconds git may take; ``None``: `TIMEOUT`.

    Returns:
        str: What git printed.

    Raises:
        ExternalToolError: If git is not on ``PATH``.
        ConfigurationError: If git ends with another status than 0; the message is
            ``git COMMAND failed in ROOT: WORDS``. Also if it does not end in time.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import _git
        from babregen._tools import ConfigurationError

        with TemporaryDirectory() as tmp:
            try:
                _git.out(Path(tmp), "rev-parse", "--show-prefix")
            except ConfigurationError as exc:
                print(str(exc).startswith("git rev-parse failed in "))
        ```
    """
    done = run(root, *args, timeout=timeout)
    if done.returncode != 0:
        said = done.stderr.strip() or f"exit status {done.returncode}"
        raise ConfigurationError(f"git {_command(args)} failed in {root}: {said}")
    return done.stdout.rstrip("\n")


def blob(root: Path, commit: str, path: str) -> bytes | None:
    """The bytes of a project file as `commit` holds it; ``None`` if it holds none.

    The bytes are not decoded, so a file of any encoding can be hashed as it is.

    Args:
        root: The project root.
        commit: A commit of the repository.
        path: The file, relative to `root`.

    Returns:
        bytes | None: The content, or ``None`` if `commit` has no file at `path` (or is
            no commit).

    Raises:
        ExternalToolError: If git is not on ``PATH``.
        ConfigurationError: If git does not end in time.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import _git

        with TemporaryDirectory() as tmp:
            print(_git.blob(Path(tmp), "HEAD", "no-such-file.txt"))
        ```
    """
    done = _start(root, ["cat-file", "blob", f"{commit}:./{path}"])
    return done.stdout if done.returncode == 0 else None


def prefix(root: Path) -> str:
    """The path of the project `root` inside its repository, with a trailing slash.

    ``""`` if the project is the top of the repository.

    Raises:
        ConfigurationError: If `root` is not inside a git repository.
    """
    return out(root, "rev-parse", "--show-prefix")


def commit(root: Path, paths: Sequence[str], message: str) -> str:
    """Commit the files `paths` and nothing else; what is staged besides stays staged.

    Args:
        root: The project root.
        paths: Paths relative to `root`, taken as literal paths; a removed file is
            committed as removed. A file that git ignores is added when it is named.
        message: The message of the commit.

    Returns:
        str: The full SHA of ``HEAD``, which is unchanged if the files have no change.

    Raises:
        ConfigurationError: If git refuses, for example for a hook or a missing name.

    Examples:
        ```{python}
        import subprocess
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import _git

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for args in (["init", "-q"], ["config", "user.name", "t"],
                         ["config", "user.email", "t@example.org"]):
                subprocess.run(["git", *args], cwd=root, check=True)
            (root / "a.txt").write_text("a")
            print(len(_git.commit(root, ["a.txt"], "add a")))
        ```
    """
    named = ["--literal-pathspecs"]
    for args in (
        ["add", "-A", "-f", "--", *paths],
        ["commit", "-q", "-m", message, "--", *paths],
    ):
        if args[0] == "commit" and not out(
            root, *named, "status", "--porcelain", "--", *paths
        ):
            break
        done = run(root, *named, *args)
        if done.returncode != 0:
            said = (done.stderr or done.stdout).strip()
            raise ConfigurationError(f"git {args[0]} failed in {root}: {said}")
    return commit_of(root)


def commit_of(root: Path, rev: str = "HEAD") -> str:
    """The full SHA of `rev`.

    Raises:
        ConfigurationError: If `rev` is not a commit.
    """
    return out(root, "rev-parse", "--verify", f"{rev}^{{commit}}")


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
        said = done.stderr.strip() or f"exit status {done.returncode}"
        raise ConfigurationError(f"git merge-base failed in {root}: {said}")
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
    seen = out(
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
    return int(out(root, "show", "-s", "--format=%ct", commit))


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
    listed = out(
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
    return [
        (entry[:2], entry[3:])
        for entry in listed.split("\0")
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
