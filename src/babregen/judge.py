# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The judge of a candidate module: one rule, one environment, one record.

A candidate module is copied into a scratch git worktree of a base commit in which the
original was deleted. The unit's evaluations judge it, then its unit tests and its
dependents inside the repository, each phase in a worktree of its own. `accept` decides
by the one acceptance rule ``accept/1`` and `write_run_toml` records the run.
`babregen score` calls `score`, ``babregen run`` and the mutation analysis use the
same helpers. Nothing here calls a model, and nothing here imports a driver.
"""

from __future__ import annotations

import ast
import contextlib
import hashlib
import io
import json
import math
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import textwrap
import time
import tomllib
from collections.abc import Generator, Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath

import babregen._git as _git  # noqa: PLR0402 - the check reads "from babregen import" as the root package
from babregen import __version__
from babregen._pytest_runner import OUTCOMES, SKIPPED, SUMMARY
from babregen._tools import (
    ConfigurationError,
    ExternalToolError,
    read_toml,
    require_executable,
    require_timeout,
    write_atomic,
)
from babregen.context import BEFORE, build_context
from babregen.events import EVENTS_FILE, event, recording, span, step
from babregen.graph import unit_nodes
from babregen.spec import RegenSpec, Unit, load_spec, resolve_unit, toml_string

__all__ = [
    "RULE",
    "RUN_KEYS",
    "BaseInputs",
    "Tally",
    "accept",
    "attempt_counts",
    "base_commit",
    "base_inputs",
    "checkout",
    "collect_evaluations",
    "control_table",
    "evaluate",
    "final_table",
    "head_state",
    "rescore",
    "resolve_python",
    "run_dependents",
    "run_keys",
    "run_pytest",
    "score",
    "scratch_worktree",
    "sha256",
    "tool_table",
    "tool_versions",
    "utc_now",
    "write_run_toml",
]

RULE = "accept/2"
"""Name of the acceptance rule, recorded as ``rule`` in every ``run.toml``."""

_ALL = ("regeneration", "score")
_GEN = ("regeneration",)
_JUDGED = ("regeneration", "score")

RUN_KEYS: tuple[tuple[str, str, tuple[str, ...], str, str], ...] = (
    ("run", "unit", _ALL, "always", "unit stem"),
    ("run", "protocol", _ALL, "always", "`regeneration` or `score`"),
    (
        "run",
        "protocol_record",
        _GEN,
        "always",
        "id of the active decision record that fixes the protocol (`--protocol`)",
    ),
    ("run", "babregen_version", _ALL, "always", "installed version"),
    (
        "run",
        "host",
        _GEN,
        "always",
        "the machine that made the run: the label of `--host`, else the short host name",
    ),
    ("run", "started", _ALL, "always", "UTC `YYYY-MM-DDTHH:MM:SSZ`"),
    ("run", "finished", _ALL, "always", "UTC `YYYY-MM-DDTHH:MM:SSZ`"),
    ("run", "status", _ALL, "always", "`completed` or `aborted`"),
    (
        "run",
        "abort_reason",
        _GEN,
        "aborted",
        "the session and the error that ended the run",
    ),
    (
        "run",
        "abort_class",
        _GEN,
        "aborted",
        (
            "`network`, `timeout`, `http_<code>`, `bad_json`, `context`, "
            "`model_mismatch`, `egress`, `internal` or `interrupted`"
        ),
    ),
    ("run", "accepted", _JUDGED, "completed", "verdict of `rule`"),
    ("run", "rule", _JUDGED, "completed", "`accept/2`"),
    ("base", "commit", _ALL, "always", "full 40-hex SHA of the commit judged against"),
    ("tool", "python", _ALL, "always", "version of the scoring interpreter"),
    ("tool", "pytest", _ALL, "always", "version of pytest in it"),
    (
        "tool",
        "packages_sha256",
        _ALL,
        "always",
        "SHA-256 of the sorted `name==version` lines of the scoring interpreter",
    ),
    ("tool", "scoring_timeout_s", _ALL, "always", "seconds each scoring call may take"),
    (
        "tool",
        "requires",
        _ALL,
        "always",
        "the executables the unit names in `requires`, which scoring put on its `PATH`",
    ),
    (
        "tool",
        "requires_sha256",
        _ALL,
        "always",
        "SHA-256 of each of these executables, in the order of `requires`",
    ),
    (
        "control",
        "evaluations_passed",
        ("regeneration",),
        "always",
        "evaluations that passed on the original module at the base",
    ),
    (
        "control",
        "evaluations_failed",
        ("regeneration",),
        "always",
        "evaluations that failed on the original module at the base",
    ),
    (
        "control",
        "evaluations_errors",
        ("regeneration",),
        "always",
        "evaluation errors on the original module at the base",
    ),
    (
        "control",
        "evaluations_skipped",
        ("regeneration",),
        "always",
        "evaluations that did not run to a verdict on the original module at the base",
    ),
    (
        "control",
        "dependents_passed",
        ("regeneration",),
        "always",
        "dependents that passed on the original module at the base",
    ),
    (
        "control",
        "dependents_failed",
        ("regeneration",),
        "always",
        "dependents that failed on the original module at the base",
    ),
    ("generator", "model", _GEN, "always", "model identifier"),
    (
        "generator",
        "model_variant",
        _GEN,
        "always",
        'the build of the model, such as `publisher/name@bf16`, `""` if none is named',
    ),
    (
        "generator",
        "model_sha256",
        _GEN,
        "always",
        "SHA-256 of the model file or of the manifest of a model folder, as given, not verified",
    ),
    (
        "generator",
        "context_length",
        _GEN,
        "always",
        "context length the server loaded the model with",
    ),
    ("generator", "endpoint", _GEN, "always", "URL of the chat completions"),
    ("generator", "harness", _GEN, "always", "driver and version"),
    ("generator", "reasoning", _GEN, "always", "always `as the server applies it`"),
    ("generator", "max_tokens", _GEN, "always", "token limit of a code session"),
    ("generator", "session_timeout_s", _GEN, "always", "seconds a session may take"),
    ("generator", "temperature", _GEN, "always", "sampling temperature"),
    ("generator", "top_p", _GEN, "always", "sampling top-p"),
    ("generator", "top_k", _GEN, "always", "sampling top-k"),
    ("generator", "seed", _GEN, "always", "seed of the first session"),
    (
        "generator",
        "attempts",
        _GEN,
        "always",
        "the most attempts the run may take: the first one and its repairs",
    ),
    (
        "generator",
        "failure_chars",
        _GEN,
        "always",
        "upper bound, in characters, of the failure summary a repair sees",
    ),
    (
        "inputs",
        "bundle",
        _JUDGED,
        "always",
        "which bundle was sent: `full` or `contract`",
    ),
    (
        "inputs",
        "bundle_sha256",
        _JUDGED,
        "always",
        "SHA-256 of the bundle that was sent",
    ),
    ("inputs", "module_sha256", _JUDGED, "always", "SHA-256 of the module at the base"),
    ("inputs", "allowed", _JUDGED, "always", "the `--allow` files, as given"),
    (
        "inputs",
        "allowed_sha256",
        _JUDGED,
        "always",
        "their SHA-256 at the base, in the same order",
    ),
    (
        "inputs",
        "nodes",
        _JUDGED,
        "always",
        "the nodes of the record graph behind the bundle, with bundle and module",
    ),
    (
        "inputs",
        "nodes_sha256",
        _JUDGED,
        "always",
        "their SHA-256 at the base, in the same order",
    ),
    ("inputs", "candidate_sha256", ("score",), "always", "SHA-256 of the candidate"),
    ("egress", "lsof_period_s", _GEN, "always", "seconds between two samples"),
    ("egress", "lsof_samples", _GEN, "always", "samples taken"),
    ("egress", "remotes", _GEN, "always", "every remote endpoint seen"),
    ("session", "n", _GEN, "always", "position of the session, from 1"),
    ("session", "kind", _GEN, "always", "`generate` or `repair`"),
    ("session", "seed", _GEN, "always", "seed of the session"),
    ("session", "prompt_sha256", _GEN, "always", "SHA-256 of the messages as JSON"),
    ("session", "prompt_tokens", _GEN, "always", "tokens in the prompt"),
    ("session", "completion_tokens", _GEN, "always", "tokens generated"),
    (
        "session",
        "reasoning_tokens",
        _GEN,
        "always",
        "the tokens of the reasoning among them, 0 if the server names none",
    ),
    (
        "session",
        "finish_reason",
        _GEN,
        "always",
        'as the server sends it, `""` for null',
    ),
    ("session", "seconds", _GEN, "always", "wall-clock seconds"),
    ("attempt", "n", _JUDGED, "always", "position of the attempt, from 1"),
    ("attempt", "session", ("regeneration",), "always", "the session that answered"),
    (
        "attempt",
        "wrote_module",
        _JUDGED,
        "always",
        "whether a module was written and evaluated",
    ),
    (
        "attempt",
        "fence_lengths",
        ("regeneration",),
        "mismatch",
        "backticks of the opening and of the closing fence of the reply, which differ",
    ),
    (
        "attempt",
        "candidate_class",
        ("regeneration",),
        "unwritten",
        "`no_module`, `truncated`, `surrogate`, `unchanged` or `syntax_error`",
    ),
    (
        "attempt",
        "candidate_error",
        ("regeneration",),
        "unwritten",
        "why no module was evaluated",
    ),
    ("attempt", "sha256", _JUDGED, "wrote", "SHA-256 of the module"),
    ("attempt", "evaluations_passed", _JUDGED, "wrote", "evaluations that passed"),
    ("attempt", "evaluations_failed", _JUDGED, "wrote", "evaluations that failed"),
    (
        "attempt",
        "evaluations_errors",
        _JUDGED,
        "wrote",
        "evaluation errors; a timeout is one",
    ),
    (
        "attempt",
        "evaluations_skipped",
        _JUDGED,
        "wrote",
        "evaluations that did not run to a verdict: skipped, xfailed, xpassed, deselected",
    ),
    ("final", "attempt", _JUDGED, "final", "the attempt of the final module"),
    ("final", "sha256", _JUDGED, "final", "SHA-256 of the final module"),
    ("final", "unit_tests_passed", _JUDGED, "final", "unit tests that passed"),
    ("final", "unit_tests_failed", _JUDGED, "final", "unit tests that failed"),
    ("final", "unit_tests_errors", _JUDGED, "final", "unit-test errors"),
    (
        "final",
        "unit_tests_skipped",
        _JUDGED,
        "final",
        "unit tests that did not run to a verdict",
    ),
    ("final", "dependents_passed", _JUDGED, "final", "dependents that passed"),
    ("final", "dependents_failed", _JUDGED, "final", "dependents that failed"),
    (
        "judged",
        "commit",
        ("regeneration",),
        "judged",
        "the commit whose evaluations the final module of a `before` run also ran on",
    ),
    (
        "judged",
        "accepted",
        ("regeneration",),
        "judged",
        "the verdict of that second scoring, which counts for the study",
    ),
)
"""The keys of a ``run.toml``: rows ``(table, key, protocols, when, meaning)``. The
table ``run`` is the top level; ``session`` and ``attempt`` are arrays of tables.
``when`` is ``always``, ``aborted`` or ``completed`` (the status of the run), ``final``
(the run is completed and has a final module), ``judged`` (a ``before`` run that was
accepted and scored again), ``wrote`` or ``unwritten`` (an attempt that wrote a module, or none) and ``mismatch`` (an
attempt whose reply closed its code block with a fence of another length). The test of every writer, the
page ``docs/schema.qmd`` read this one table; it is pinned by the test literal and is part of the
stability contract of babregen."""


def run_keys(protocol: str, *conditions: str) -> dict[str, tuple[str, ...]]:
    """The keys that a ``run.toml`` of `protocol` has when the `conditions` hold.

    Args:
        protocol: ``"regeneration"`` or ``"score"``.
        *conditions: Which of ``"aborted"``, ``"completed"``, ``"final"``,
            ``"wrote"``, ``"unwritten"``, ``"mismatch"`` and ``"judged"`` hold.
            The keys that are always written need none.

    Returns:
        dict[str, tuple[str, ...]]: Table name (``"run"`` for the top level) to its
            keys, in the order of `RUN_KEYS`; tables without a key are left out.

    Raises:
        ValueError: If `protocol` is not one of the three.

    Examples:
        ```{python}
        from babregen.judge import run_keys

        keys = run_keys("score", "completed", "final", "wrote")
        print(list(keys))
        print(keys["run"])
        ```
    """
    if protocol not in _ALL:
        raise ValueError(f"protocol {protocol!r} is not one of {_ALL}")
    found: dict[str, list[str]] = {}
    for table, key, protocols, when, _ in RUN_KEYS:
        if protocol in protocols and (when == "always" or when in conditions):
            found.setdefault(table, []).append(key)
    return {table: tuple(keys) for table, keys in found.items()}


@dataclass(frozen=True)
class Tally:
    """Counts of one pytest run, or of the dependents of a unit.

    Attributes:
        passed (int): Tests (or dependents) that passed.
        failed (int): Tests (or dependents) that failed.
        errors (int): Errors outside a test: a collection error, a fixture error, a
            timeout. Always 0 for dependents.
        skipped (int): Tests that did not run to a verdict: skipped, expected to fail
            (xfailed or xpassed), deselected, or in a module that skipped itself.
            Always 0 for dependents.

    Examples:
        ```{python}
        from babregen.judge import Tally

        print(Tally(passed=3, failed=0, errors=0))
        ```
    """

    passed: int
    failed: int
    errors: int
    skipped: int = 0


def _repo_prefix(root: Path) -> str:
    """The path of the project `root` inside its git repository, with a trailing slash.

    It is empty when the project is at the top of the repository. A project may be a
    subfolder of a repository; the judge then works in ``<worktree>/<prefix>``.

    Raises:
        ConfigurationError: If `root` is not inside a git repository, or the
            repository has no commit.
    """
    require_executable("git", "scoring judges a candidate in a git worktree")
    try:
        found = _git.run(root, "rev-parse", "--show-prefix")
    except OSError as exc:
        raise ConfigurationError(_no_repository(root)) from exc
    if found.returncode != 0:
        raise ConfigurationError(_no_repository(root))
    head = _git.run(root, "rev-parse", "--verify", "--quiet", "HEAD^{commit}")
    if head.returncode != 0:
        raise ConfigurationError(
            f"the git repository of {root} has no commit; scoring judges a candidate "
            "in a worktree of a commit, so commit the project first"
        )
    return found.stdout.rstrip("\n")


def _no_repository(root: Path) -> str:
    return (
        f"{root} is not inside a git repository; scoring judges a candidate in a "
        "worktree of a commit, so run `git init` and commit the project first"
    )


def sha256(path: Path) -> str:
    """Hex SHA-256 of a file.

    Args:
        path: The file.

    Returns:
        str: The 64-character digest.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen.judge import sha256

        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "x.txt"
            path.write_text("abc")
            print(sha256(path)[:16])
        ```
    """
    return hashlib.sha256(path.read_bytes()).hexdigest()


def utc_now() -> str:
    """The current UTC time as ``YYYY-MM-DDTHH:MM:SSZ``.

    Returns:
        str: The timestamp.

    Examples:
        ```{python}
        from babregen.judge import utc_now

        print(len(utc_now()), utc_now().endswith("Z"))
        ```
    """
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def resolve_python(root: Path, python: Path | None) -> Path:
    """The interpreter that scores candidates.

    Args:
        root: Repository root.
        python: The ``--python`` option, or None.

    Returns:
        Path: The absolute path of `python` if given, else of
            ``<root>/.venv/bin/python`` if it exists, else of the interpreter running
            babregen. The path is made absolute with `os.path.abspath`, which does not
            follow symbolic links, so that the interpreter of a virtual environment
            keeps its environment. Scoring processes run in the worktree, where a
            relative path would not be found.

    Raises:
        ConfigurationError: If the interpreter does not exist or is not executable.

    Examples:
        ```{python}
        import sys
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen.judge import resolve_python

        with TemporaryDirectory() as tmp:
            print(resolve_python(Path(tmp), None) == Path(sys.executable))
        ```
    """
    if python is None:
        venv = root / ".venv" / "bin" / "python"
        python = venv if venv.exists() else Path(sys.executable)
    found = Path(os.path.abspath(python))
    if not found.is_file() or not os.access(found, os.X_OK):
        raise ConfigurationError(f"--python {found}: not an executable file")
    return found


def _resolve_tools(requires: Sequence[str]) -> list[tuple[str, str]]:
    """Each executable of `requires` with its path on the caller's ``PATH``.

    Raises `ExternalToolError` for the first one that is not installed: a scoring
    without the tool would skip the evaluations that need it.
    """
    return [
        (
            name,
            require_executable(
                name,
                "the unit names it in `requires`: its evaluations cannot run without it",
            ),
        )
        for name in requires
    ]


@contextlib.contextmanager
def _tool_directory(
    requires: Sequence[str],
) -> Generator[str | None]:
    """A directory that holds a link to each executable of `requires` and nothing else.

    It goes first on the scoring ``PATH``: an evaluation finds the tools its unit
    declares, and no other program of the caller's ``PATH``. None without `requires`.
    """
    if not requires:
        yield None
        return
    with tempfile.TemporaryDirectory(prefix="babregen-tools-") as directory:
        for name, found in _resolve_tools(requires):
            os.symlink(found, Path(directory) / name)
        yield directory


def _scoring_env(source_dir: str, tools: str | None = None) -> dict[str, str]:
    # No bytecode: two candidates of equal size written within one second would
    # otherwise share a stale .pyc (the copy keeps the candidate's mtime). A fixed hash
    # seed makes set and dict-of-set order, and so the verdict, repeatable. Plugins of
    # the scoring environment are not loaded: pytest-randomly would reshuffle with a
    # time-based seed. The runner passes its own plugin in process, which needs no
    # autoloading.
    return {
        "PYTHONPATH": source_dir,
        "PATH": f"{tools}:/usr/bin:/bin" if tools else "/usr/bin:/bin",
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONHASHSEED": "0",
        "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",
    }


def _kill_group(proc: subprocess.Popen[str]) -> None:
    """SIGKILL the process group `proc` leads; a group that is already gone is fine."""
    try:  # a live member keeps the group id ours, also after the leader was reaped
        os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass


WORKTREE = "<worktree>"
"""What stands for the path of the worktree in every output that is stored or fed back."""


_DURATION = re.compile(
    r" in \d+(?:\.\d+)?s(?: \(\d+:\d{2}:\d{2}\))?(?= *=*$)", re.MULTILINE
)
_PYTEST_TMP = re.compile(r"""pytest-of-[^/\s'"]+/pytest-\d+""")
_SCRATCH = re.compile(r"babregen-(worktree|pytest|control|tools)-[A-Za-z0-9_-]+")
_MKDTEMP = re.compile(r"(?<=<tmp>/)tmp[a-z0-9_]{8}")
_ADDRESS = re.compile(r" at 0x[0-9a-fA-F]+")


def _normalise(text: str, cwd: Path) -> str:
    """`text` with what changes between two scorings of one file replaced.

    The worktree lies in a random temporary directory, and pytest, the tests and the
    interpreter print names, numbers and addresses that differ from run to run. None
    of them may reach the failure text that `babregen run` puts into the repair
    prompt, nor a file of the run directory: the same candidate would give a different
    text every time. In this order: the path of `cwd` (also as the system spells it)
    becomes `WORKTREE`; a temporary root becomes ``<tmp>``; the numbered directory of
    pytest, the scratch names of babregen and ``mkdtemp`` names lose their random
    part; ``at 0x...`` addresses and the duration of a run become placeholders.
    """
    paths = {os.path.abspath(cwd), str(Path(cwd).resolve())}
    for path in sorted(paths, key=len, reverse=True):
        text = text.replace(path, WORKTREE)
    roots = {tempfile.gettempdir(), os.path.realpath(tempfile.gettempdir())}
    roots |= {"/tmp", "/private/tmp"}
    for root in sorted(roots, key=len, reverse=True):
        # not after a name character: ``src/tmp/f.py`` and ``/var/tmp/x`` stay
        text = re.sub(
            r"(?<![\w.-])" + re.escape(root.rstrip("/")) + "(?=/)", "<tmp>", text
        )
    text = _PYTEST_TMP.sub("pytest-of-<user>/pytest-<n>", text)
    text = _SCRATCH.sub(r"babregen-\1-<id>", text)
    text = _MKDTEMP.sub("tmp<id>", text)
    text = _ADDRESS.sub(" at 0x<addr>", text)
    return _DURATION.sub(" in <time>", text)


def _text(data: str | bytes | None) -> str:
    """What a killed run had printed, as text."""
    if isinstance(data, bytes):
        return data.decode(errors="replace")
    return data or ""


def _reap(proc: subprocess.Popen[str]) -> tuple[str, str]:
    """Wait for a killed run and return what it had printed.

    If a process that left the group still holds the pipes, only the leader is killed
    and waited for, and the output read so far is kept.
    """
    try:
        return proc.communicate(timeout=10)
    except (
        subprocess.TimeoutExpired
    ) as exc:  # pragma: no cover - a process left its group
        proc.kill()
        proc.wait()
        for pipe in (proc.stdout, proc.stderr):
            if pipe is not None:
                pipe.close()
        return _text(exc.stdout), _text(exc.stderr)


_POLL = 0.05
"""Seconds between two looks at whether the first process of a run has ended."""


def _run(
    command: Sequence[str],
    cwd: Path,
    source_dir: str,
    timeout: float,
    requires: Sequence[str] = (),
    pass_fds: tuple[int, ...] = (),
) -> subprocess.CompletedProcess[str]:
    """Run `command` in the scoring environment, with the tools of `requires` on ``PATH``.

    The one place where scoring starts a process; see `_communicate` for how it ends.
    The process inherits the descriptors `pass_fds` and no other.
    """
    with _tool_directory(requires) as tools:
        env = _scoring_env(source_dir, tools)
        return _communicate(command, cwd, env, timeout, pass_fds)


def _communicate(
    command: Sequence[str],
    cwd: Path,
    env: dict[str, str],
    timeout: float,
    pass_fds: tuple[int, ...] = (),
) -> subprocess.CompletedProcess[str]:
    """Run `command` with `env`, in a session of its own.

    The whole process group is killed,
    not only the first process, in three cases: on a timeout, so that a test that
    starts a process and then loops leaves nothing running; on any exception of the
    parent, Ctrl-C included, because the session of its own keeps the terminal's
    interrupt away from the children; and after the first process has ended, so that a
    background child neither survives the run nor holds the output pipe until the
    timeout. Raises `subprocess.TimeoutExpired`, with what the group had printed. The
    output, in the exception too, is passed through `_normalise`.
    """
    proc = subprocess.Popen(
        command,
        cwd=cwd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        errors="replace",
        env=env,
        start_new_session=True,
        pass_fds=pass_fds,
    )
    deadline = time.monotonic() + timeout
    try:
        while True:
            left = deadline - time.monotonic()
            if left <= 0:
                raise subprocess.TimeoutExpired(list(command), timeout)
            try:
                out, err = proc.communicate(timeout=min(left, _POLL))
                break
            except subprocess.TimeoutExpired:
                if proc.poll() is not None:  # ended, but a descendant holds the pipes
                    _kill_group(proc)
    except BaseException as exc:
        _kill_group(proc)
        out, err = _reap(proc)
        if isinstance(exc, subprocess.TimeoutExpired):
            raise subprocess.TimeoutExpired(
                list(command),
                timeout,
                output=_normalise(out, cwd),
                stderr=_normalise(err, cwd),
            ) from None
        raise
    _kill_group(proc)
    return subprocess.CompletedProcess(
        list(command), proc.returncode, _normalise(out, cwd), _normalise(err, cwd)
    )


def collect_evaluations(
    root: Path,
    files: Sequence[str],
    python: Path,
    source_dir: str,
    timeout: float = 120,
) -> dict[str, int]:
    """The number of durable evaluations that pytest collects in each of `files`.

    The call is ``pytest -m regen --collect-only -q`` in `root`, with the source directory
    on ``PYTHONPATH``, without the options of the project and without a cache. A
    parametrised evaluation counts once for each of its cases. Nothing is run.

    Args:
        root: The repository root.
        files: Evaluation files, relative to `root`.
        python: Interpreter to run pytest with.
        source_dir: Directory (relative to `root`) that holds the package.
        timeout: Seconds the collection may take.

    Returns:
        dict[str, int]: The count for every file of `files`, in their order; 0 for a file
            in which pytest collects no evaluation.

    Raises:
        ExternalToolError: If the collection takes longer than `timeout`.

    Examples:
        ```{python}
        import sys
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import load_spec, make_sample_repo
        from babregen.judge import collect_evaluations

        with TemporaryDirectory() as tmp:
            spec = load_spec(make_sample_repo(Path(tmp) / "demo"))
            files = spec.units["samplepkg.core.calc"].evaluations
            print(collect_evaluations(spec.root, files, Path(sys.executable), "src"))
        ```
    """
    counts = dict.fromkeys(files, 0)
    if not counts:
        return counts
    command = [
        str(python), "-m", "pytest", "-m", "regen", "--collect-only", "-q",
        "--color=no", "-p", "no:cacheprovider", "-o", "addopts=", *counts,
    ]  # fmt: skip
    env = dict(
        os.environ,
        PYTHONPATH=str(root / source_dir),
        PYTHONDONTWRITEBYTECODE="1",
        NO_COLOR="1",
    )
    try:
        out = subprocess.run(
            command,
            cwd=root,
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        ).stdout
    except subprocess.TimeoutExpired:
        raise ExternalToolError(
            f"pytest did not collect the evaluations within {timeout:g} seconds"
        ) from None
    for line in out.splitlines():
        file = line.split("::", 1)[0]
        if "::" in line and file in counts:
            counts[file] += 1
    return counts


def run_pytest(
    worktree: Path,
    tests: Sequence[str],
    python: Path,
    source_dir: str,
    timeout: float,
    *,
    requires: Sequence[str] = (),
    options: Sequence[str] = (),
) -> tuple[Tally, str]:
    """Run `tests` in `worktree` against its source directory.

    The environment is fixed: ``PYTHONPATH`` (the architecture's ``source_dir``), a
    fixed ``PATH``, ``PYTHONDONTWRITEBYTECODE``, ``PYTHONHASHSEED`` and
    ``PYTEST_DISABLE_PLUGIN_AUTOLOAD`` (no plugin of the environment is loaded). The
    ``PATH`` is ``/usr/bin:/bin``, after a directory that holds exactly the executables
    of `requires` if there are any.

    Args:
        worktree: Directory to run in.
        tests: Test paths relative to `worktree`.
        python: Interpreter to run pytest with.
        source_dir: Directory (relative to `worktree`) that holds the package.
        timeout: Seconds the run may take. There is no default.
        requires: Names of the executables the tests start (``requires`` of the unit).
        options: Further options of pytest, placed before the tests. The scoring of a
            candidate gives none.

    Returns:
        tuple[Tally, str]: The counts and the combined output, which depends only on the
            run: the path of `worktree` is shown as ``<worktree>`` and the duration in
            pytest's summary as ``<time>``. With no `tests`, returns ``Tally(0, 0, 0)``
            and ``"no tests declared\\n"``.

    Raises:
        subprocess.TimeoutExpired: If the run takes longer than `timeout`.
        ExternalToolError: If an executable of `requires` is not on the caller's
            ``PATH``.

    Examples:
        ```{python}
        import sys
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen.judge import run_pytest

        with TemporaryDirectory() as tmp:
            (Path(tmp) / "test_a.py").write_text("def test_a():\\n    assert True\\n")
            print(run_pytest(Path(tmp), ["test_a.py"], Path(sys.executable), "src", 60)[0])
        ```
    """
    if not tests:
        return Tally(0, 0, 0), "no tests declared\n"
    runner = Path(__file__).with_name("_pytest_runner.py")
    with span("pytest", tests=list(tests)) as step, _record_descriptor() as record:
        proc = _run(
            [
                str(python),
                str(runner),
                str(record),
                "-q",
                "-rN",
                "--color=no",
                "-p",
                "no:cacheprovider",
                "--no-header",
                "-o",
                "addopts=",
                *options,
                *tests,
            ],
            worktree,
            source_dir,
            timeout,
            requires,
            pass_fds=(record,),
        )
        with os.fdopen(os.dup(record), "rb") as written:
            written.seek(0)
            raw = written.read()
        tally, added = _counts(raw, proc.returncode)
        _outcome_events(raw)
        step |= {
            "passed": tally.passed,
            "failed": tally.failed,
            "errors": tally.errors,
            "skipped": tally.skipped,
        }
    out = proc.stdout + proc.stderr
    if added and out and not out.endswith("\n"):
        out += "\n"
    return tally, out + _normalise(added, worktree)


def _outcome_events(raw: bytes) -> None:
    """One event ``evaluation`` for each outcome line of the record of the runner.

    The seconds are those that the runner reported, a process that also ran the
    candidate: they are shown, and nothing is decided by them.
    """
    for line in raw.decode("utf-8", errors="replace").splitlines():
        entry = _entry(line)
        if entry is not None and entry.get("kind") != "end":
            seconds = entry.get("seconds", 0.0)
            event(
                "evaluation",
                float(seconds) if isinstance(seconds, (int, float)) else 0.0,
                id=entry["id"],
                outcome=entry["kind"],
            )


@contextlib.contextmanager
def _record_descriptor() -> Generator[int]:
    """A descriptor of an empty file without a name, for the record of the runner.

    The runner inherits the descriptor and nothing else: there is no path that the
    process of the candidate could find. The file is opened for appending, so no
    write replaces a line that is already there.
    """
    handle, path = tempfile.mkstemp(prefix="babregen-record-")
    try:
        descriptor = os.open(path, os.O_RDWR | os.O_APPEND)
    finally:
        os.close(handle)
        os.unlink(path)
    try:
        yield descriptor
    finally:
        os.close(descriptor)


def _entry(line: str) -> dict[str, object] | None:
    """A line of the record as the runner writes it, or None for any other line."""
    try:
        entry = json.loads(line)
    except ValueError:
        return None
    if not isinstance(entry, dict):
        return None
    if entry.get("kind") == "end":
        status = entry.get("status")
        sound = isinstance(status, int) and not isinstance(status, bool)
        return entry if sound and set(entry) == {"kind", "status"} else None
    detail = entry.get("detail")
    seconds = entry.get("seconds", 0.0)
    if (
        entry.get("kind") in OUTCOMES
        and set(entry) - {"seconds"} == {"kind", "id", "detail"}
        and isinstance(seconds, (int, float))
        and not isinstance(seconds, bool)
        and isinstance(entry["id"], str)
        and isinstance(detail, list)
        and all(isinstance(item, str) for item in detail)
    ):
        return entry
    return None


def _counts(raw: bytes, returncode: int) -> tuple[Tally, str]:
    """The counts that the record `raw` of the runner gives, and the text they add.

    The judge counts; the runner only reports. A record is sound if every line is one
    the runner writes, the last one is the end with the exit status that the process
    really had, no test passed twice, and a process that ended with status 0 reported
    no failure. A record that is not sound is one error, whatever it reports: the
    process that wrote it also ran the candidate. The text is what the output of the
    run gets appended: a line for each defect or for an exit status that the counts do
    not explain, the tests that did not run to a verdict after the line `SKIPPED`, and
    last the failing ones after the line `SUMMARY`, each with its indented lines.
    """
    counts = dict.fromkeys(OUTCOMES, 0)
    skipped: list[str] = []
    failing: list[str] = []
    passed: set[str] = set()
    defects: list[str] = []
    status: int | None = None
    for line in raw.decode("ascii", "replace").splitlines():
        entry = _entry(line)
        if entry is None:
            defects.append("a line is not one that the runner writes")
            break
        if status is not None:
            defects.append("a line follows the last line")
            break
        if entry["kind"] == "end":
            status = _int(entry["status"])  # _entry made sure it is one
            continue
        kind, nodeid = str(entry["kind"]), str(entry["id"])
        counts[kind] += 1
        if kind == "passed":
            if nodeid in passed:
                defects.append(f"{nodeid} passed more than once")
            passed.add(nodeid)
            continue
        word = {"failed": "FAILED", "error": "ERROR", "skipped": "SKIPPED"}[kind]
        detail = entry["detail"]  # _entry made sure it is a list of str
        lines = [f"{word} {nodeid}", *(f"    {item}" for item in _iterable(detail))]
        (skipped if kind == "skipped" else failing).extend(lines)
    if status is None and not defects:
        defects.append("it has no last line: the process ended before pytest did")
    elif status is not None and status != returncode:
        defects.append(
            f"it ends with exit status {status}, the process ended with {returncode}"
        )
    errors = counts["error"]
    if returncode == 0 and (counts["failed"] or errors) and not defects:
        defects.append("it holds a failure, and the process ended with status 0")
    notes = [f"babregen: the record of the runner is not sound: {d}" for d in defects]
    if defects:
        errors += 1
    elif not errors and returncode and (returncode != 1 or not counts["failed"]):
        # Exit 1 with reported failures is pytest's normal test failure status.
        errors = 1
        notes.append(f"babregen: pytest exited with status {returncode}")
    text = "".join(f"\n{note}\n" for note in notes)
    for opening, lines in ((SKIPPED, skipped), (SUMMARY, failing)):
        if lines:
            text += "\n".join([opening, *lines]) + "\n"
    return Tally(counts["passed"], counts["failed"], errors, counts["skipped"]), text


def _timeout_message(timeout: float, exc: subprocess.TimeoutExpired) -> str:
    """``timeout after S s`` and the end of what the killed run had printed."""
    partial = exc.stdout if isinstance(exc.stdout, str) else ""
    if isinstance(exc.stdout, bytes):
        partial = exc.stdout.decode(errors="replace")
    return f"timeout after {timeout:g} s\n" + partial[-2000:]


def evaluate(
    worktree: Path,
    tests: Sequence[str],
    python: Path,
    source_dir: str,
    timeout: float,
    *,
    requires: Sequence[str] = (),
    options: Sequence[str] = (),
) -> tuple[Tally, str]:
    """Run `tests` like `run_pytest`, counting a timeout as one error.

    Args:
        worktree: Directory to run in.
        tests: Test paths relative to `worktree`.
        python: Interpreter to run pytest with.
        source_dir: Directory (relative to `worktree`) that holds the package.
        timeout: Seconds the run may take. There is no default.
        requires: Names of the executables the tests start (``requires`` of the unit).
        options: Further options of pytest, placed before the tests.

    Returns:
        tuple[Tally, str]: As `run_pytest`. A run that exceeds `timeout` is killed and
            gives ``Tally(0, 0, 1)`` and an output that begins ``timeout after S s``.

    Examples:
        ```{python}
        import sys
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen.judge import evaluate

        with TemporaryDirectory() as tmp:
            (Path(tmp) / "test_a.py").write_text("def test_a():\\n    while True:\\n        pass\\n")
            tally, out = evaluate(Path(tmp), ["test_a.py"], Path(sys.executable), "src", 1)
            print(tally, out.splitlines()[0])
        ```
    """
    try:
        return run_pytest(
            worktree,
            tests,
            python,
            source_dir,
            timeout,
            requires=requires,
            options=options,
        )
    except subprocess.TimeoutExpired as exc:
        return Tally(0, 0, 1), _timeout_message(timeout, exc)


_CELL = re.compile(r"^```\{python\}\n(.*?)^```$", re.DOTALL | re.MULTILINE)


def _docstring_examples(source: str, names: Sequence[str]) -> list[tuple[str, str]]:
    """The live ``{python}`` cells in the docstrings of the public `names` of a module.

    Only top-level functions and classes named in `names` are read; the source is
    parsed, never imported. Returns ``(label, code)`` per cell, labelled
    ``"<name> #<k>"``, and nothing if the source does not parse.
    """
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []
    found = []
    for node in tree.body:
        if (
            not isinstance(node, ast.FunctionDef | ast.ClassDef)
            or node.name not in names
        ):
            continue
        lines = (ast.get_docstring(node) or "").splitlines()
        start = next(
            (i for i, ln in enumerate(lines) if ln.strip() == "Examples:"), None
        )
        if start is None:
            continue
        text = textwrap.dedent("\n".join(lines[start + 1 :]))
        for k, cell in enumerate(_CELL.findall(text), start=1):
            found.append((f"{node.name} #{k}", cell))
    return found


def _dependent_modules(unit: Unit, source_dir: str) -> list[str]:
    """Dotted names of the declared ``code`` consumers of `unit` below `source_dir`."""
    names = []
    # Paths, not text: the source directory may be "src", "src/" or "." (a flat layout).
    source = PurePosixPath(source_dir)
    for consumer in unit.consumers:
        ref = PurePosixPath(consumer.ref)
        if consumer.kind != "code" or ref.suffix != ".py":
            continue
        try:
            parts = list(ref.relative_to(source).with_suffix("").parts)
        except ValueError:  # not below the source directory
            continue
        if parts[-1] == "__init__":
            parts = parts[:-1]
        if parts:
            names.append(".".join(parts))
    return names


def run_dependents(
    worktree: Path,
    unit: Unit,
    python: Path,
    original: str,
    source_dir: str,
    timeout: float,
) -> tuple[Tally, str]:
    """Run the unit's dependents against the module in `worktree`.

    Two kinds of dependents run, each in a fresh interpreter with the environment of
    `run_pytest` (the executables of the unit's ``requires`` included): every declared consumer of kind ``code`` below `source_dir` is
    imported, and every live docstring example of the unit's public names in the
    *original* module is executed, so the documentation is checked against the
    replacement.

    Args:
        worktree: Directory to run in; the candidate is already in place.
        unit: The unit.
        python: Interpreter to run with.
        original: Text of the original module at the base commit.
        source_dir: Directory (relative to `worktree`) that holds the package.
        timeout: Seconds each dependent may take; one that exceeds it is killed and
            counts as failed. There is no default.

    Returns:
        tuple[Tally, str]: Passed and failed dependents (``errors`` is always 0) and a
            log with one ``PASS``/``FAIL`` line per dependent, followed by the end of
            the error output of a failure.

    Examples:
        ```{python}
        import sys
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import load_spec, make_sample_repo
        from babregen.judge import run_dependents

        with TemporaryDirectory() as tmp:
            root = make_sample_repo(Path(tmp) / "demo")
            unit = load_spec(root).units["samplepkg.core.calc"]
            original = (root / unit.path).read_text()
            print(run_dependents(root, unit, Path(sys.executable), original, "src", 60)[0])
        ```
    """
    checks = [
        (f"import {name}", f"import importlib\nimportlib.import_module({name!r})\n")
        for name in _dependent_modules(unit, source_dir)
    ]
    checks += [
        (f"docstring example {label}", code)
        for label, code in _docstring_examples(original, unit.public)
    ]
    passed = failed = 0
    log = []
    for label, code in checks:
        began = time.monotonic()
        try:
            proc = _run(
                [str(python), "-c", code], worktree, source_dir, timeout, unit.requires
            )
        except subprocess.TimeoutExpired as exc:
            failed += 1
            log.append(
                f"FAIL {label}\n"
                + textwrap.indent(_timeout_message(timeout, exc), "    ")
            )
            event("dependent", time.monotonic() - began, id=label, outcome="timeout")
            continue
        outcome = "passed" if proc.returncode == 0 else "failed"
        event("dependent", time.monotonic() - began, id=label, outcome=outcome)
        if proc.returncode == 0:
            passed += 1
            log.append(f"PASS {label}")
        else:
            failed += 1
            log.append(f"FAIL {label}\n" + textwrap.indent(proc.stderr[-2000:], "    "))
    if not checks:
        log.append("no dependents inside the repository")
    return Tally(passed, failed, 0), "\n".join(log) + "\n"


def accept(evaluations: Tally, dependents: Tally) -> bool:
    """The acceptance rule ``accept/2``.

    A candidate is accepted if and only if its evaluations have at least one pass, no
    failure, no error and no skip, and no dependent fails. An evaluation that did not
    run to a verdict (skipped, expected to fail, deselected) is a skip: it says nothing
    about the candidate, so it cannot stand for a pass. Unit tests are not an argument:
    they never affect acceptance. That a final module exists is the caller's condition.

    Args:
        evaluations: The counts of the evaluations of the attempt that produced the
            final module.
        dependents: The counts of the dependents of that module.

    Returns:
        bool: Whether the candidate is accepted.

    Examples:
        ```{python}
        from babregen.judge import Tally, accept

        print(accept(Tally(2, 0, 0), Tally(1, 0, 0)))
        print(accept(Tally(2, 0, 0), Tally(0, 1, 0)))
        print(accept(Tally(0, 0, 0), Tally(0, 0, 0)))
        print(accept(Tally(2, 0, 0, skipped=1), Tally(1, 0, 0)))
        ```
    """
    return (
        evaluations.failed == 0
        and evaluations.errors == 0
        and evaluations.skipped == 0
        and evaluations.passed > 0
        and dependents.failed == 0
    )


def final_table(
    attempt: int, digest: str, unit_tests: Tally, dependents: Tally
) -> dict[str, object]:
    """The ``[final]`` table of a ``run.toml``.

    Args:
        attempt: The attempt that produced the final module.
        digest: SHA-256 of the final module.
        unit_tests: The counts of its unit tests.
        dependents: The counts of its dependents.

    Returns:
        dict[str, object]: Exactly the keys of ``run_keys(..., "final")["final"]``.

    Examples:
        ```{python}
        from babregen.judge import Tally, final_table

        print(final_table(1, "0" * 64, Tally(2, 0, 0), Tally(1, 0, 0)))
        ```
    """
    return {
        "attempt": attempt,
        "sha256": digest,
        "unit_tests_passed": unit_tests.passed,
        "unit_tests_failed": unit_tests.failed,
        "unit_tests_errors": unit_tests.errors,
        "unit_tests_skipped": unit_tests.skipped,
        "dependents_passed": dependents.passed,
        "dependents_failed": dependents.failed,
    }


def attempt_counts(evaluations: Tally) -> dict[str, object]:
    """The counts of the evaluations in an ``[[attempt]]`` table of a ``run.toml``.

    Args:
        evaluations: The counts of the evaluations of the attempt.

    Returns:
        dict[str, object]: The keys ``evaluations_*`` of ``run_keys(..., "wrote")``, in
            their order.

    Examples:
        ```{python}
        from babregen.judge import Tally, attempt_counts

        print(attempt_counts(Tally(5, 1, 0)))
        ```
    """
    return {
        "evaluations_passed": evaluations.passed,
        "evaluations_failed": evaluations.failed,
        "evaluations_errors": evaluations.errors,
        "evaluations_skipped": evaluations.skipped,
    }


def control_table(evaluations: Tally, dependents: Tally) -> dict[str, object]:
    """The ``[control]`` table of a ``run.toml``: the original module at the base.

    Args:
        evaluations: The counts of the evaluations on the original module.
        dependents: The counts of its dependents.

    Returns:
        dict[str, object]: Exactly the keys of ``run_keys("regeneration")["control"]``.

    Examples:
        ```{python}
        from babregen.judge import Tally, control_table

        print(control_table(Tally(5, 0, 0), Tally(2, 0, 0)))
        ```
    """
    return {
        **attempt_counts(evaluations),
        "dependents_passed": dependents.passed,
        "dependents_failed": dependents.failed,
    }


def tool_table(
    python: str,
    pytest: str,
    packages_sha256: str,
    timeout: float,
    requires: Sequence[str] = (),
) -> dict[str, object]:
    """The ``[tool]`` table of a ``run.toml``.

    Args:
        python: Version of the scoring interpreter.
        pytest: Version of pytest in it.
        packages_sha256: The hash of its installed distributions, from `tool_versions`.
        timeout: Seconds each scoring call may take.
        requires: Names of the executables the unit requires. Each is looked up on the
            caller's ``PATH`` and hashed, so a caller that builds the table before it
            scores learns of a missing tool before anything runs.

    Returns:
        dict[str, object]: Exactly the keys of ``run_keys(...)["tool"]``.

    Raises:
        ExternalToolError: If an executable of `requires` is not on ``PATH``.

    Examples:
        ```{python}
        from babregen.judge import tool_table

        print(tool_table("3.13.1", "8.3.4", "0" * 64, 60.0))
        ```
    """
    return {
        "python": python,
        "pytest": pytest,
        "packages_sha256": packages_sha256,
        "scoring_timeout_s": timeout,
        "requires": list(requires),
        "requires_sha256": [
            sha256(Path(os.path.realpath(found)))
            for _, found in _resolve_tools(requires)
        ],
    }


def _unlock(path: Path) -> None:
    """Make every directory below `path` readable and writable again.

    A candidate runs in its worktree and may leave a directory read-only (or without any
    permission), which neither ``git worktree remove`` nor ``rmtree`` can delete.
    """
    stack = [path]
    while stack:
        directory = stack.pop()
        try:
            directory.chmod(0o700)
            with os.scandir(directory) as entries:
                stack += [
                    Path(e.path) for e in entries if e.is_dir(follow_symlinks=False)
                ]
        except OSError:
            continue


def _tidy(root: Path, *args: str) -> None:
    """A git call of the cleanup of a worktree: whatever it answers is not an error.

    The verdict is formed before the cleanup. A git that refuses to remove the worktree,
    or that cannot be started any more, must not replace it.
    """
    with contextlib.suppress(ConfigurationError, ExternalToolError, OSError):
        _git.run(root, *args)


@contextmanager
def checkout(root: Path, rev: str) -> Generator[Path]:
    """A detached worktree of `rev` in a temporary directory outside the repository.

    It yields the project inside the worktree: the worktree is of the whole repository,
    and a project in a subfolder of it is ``<worktree>/<prefix>``.

    No hook of the repository runs when it is created. It is removed on exit however the
    candidate left it; a removal that git refuses is not an error, the directory is
    deleted and the registration pruned.

    Args:
        root: Project root (the repository root, or a folder inside the repository).
        rev: The commit to check out.

    Returns:
        AbstractContextManager[Path]: Entering it gives the project inside the worktree.

    Examples:
        ```{python}
        from babregen.judge import checkout

        print(checkout.__name__)  # `scratch_worktree` shows it with a repository
        ```
    """
    prefix = _repo_prefix(root)
    parent = Path(tempfile.mkdtemp(prefix="babregen-worktree-"))
    path = parent / "tree"
    try:
        _git.out(
            root,
            "-c",
            "core.hooksPath=/dev/null",
            "worktree",
            "add",
            "--quiet",
            "--detach",
            str(path),
            rev,
            timeout=_git.WORKTREE_TIMEOUT,
        )
        try:
            yield path / prefix if prefix else path
        finally:
            _unlock(path)
            _tidy(root, "worktree", "remove", "--force", str(path))
    finally:
        _unlock(parent)
        shutil.rmtree(parent, ignore_errors=True)
        _tidy(root, "worktree", "prune")


@contextmanager
def scratch_worktree(
    root: Path, rev: str, module: str | Path, candidate: Path | None = None
) -> Generator[Path]:
    """A detached worktree of `rev` in which the unit's module is deleted or replaced.

    The worktree lies in a temporary directory outside the repository, so scoring
    never writes into the working tree. Every phase of scoring takes a worktree of its
    own: what a candidate writes while it runs (a consumer, a ``conftest.py``, a test
    file) dies with the worktree and cannot reach a later phase.

    Args:
        root: Project root (the repository root, or a folder inside the repository).
        rev: The commit to check out.
        module: Project-relative path of the module to delete.
        candidate: A file to put at `module` instead, or None to leave it deleted.

    Returns:
        AbstractContextManager[Path]: Entering it gives the project inside the worktree
            (the worktree itself for a project at the top of the repository); the
            worktree is removed again on exit, also after an error.

    Examples:
        ```{python}
        import subprocess
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen.judge import scratch_worktree

        def git(root, *args):
            subprocess.run(
                ["git", "-c", "user.name=t", "-c", "user.email=t@example.org", *args],
                cwd=root, check=True, capture_output=True,
            )

        with TemporaryDirectory() as tmp:
            root = Path(tmp) / "repo"
            root.mkdir()
            git(root, "init", "-q")
            (root / "m.py").write_text("X = 1\\n")
            git(root, "add", ".")
            git(root, "commit", "-q", "-m", "init")
            with scratch_worktree(root, "HEAD", "m.py") as tree:
                print((tree / "m.py").exists(), tree.parent != root)
            print(tree.exists())
        ```
    """
    with checkout(root, rev) as tree:
        (tree / module).unlink()
        if candidate is not None:
            (tree / module).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(candidate, tree / module)
        yield tree


def _dirty(root: Path) -> list[str]:
    """The paths of ``git status`` that make the project dirty: not an untracked earlier run.

    Only the project's own folder counts; a change elsewhere in the repository does not
    touch what is judged. The paths are those of the repository, and a staged rename gives
    two of them: the path that went and the path that came (`_git.status_entries`).
    """
    prefix = _repo_prefix(root)
    return [
        path
        for state, path in _git.status_entries(root, ["."])
        if not (state == "??" and path.startswith(f"{prefix}regen/runs/"))
    ]


def _head(root: Path) -> tuple[str, list[str]]:
    """The full SHA of ``HEAD`` and the paths that make the working tree dirty."""
    require_executable("git", "the base commit of a run is recorded from git")
    entries = _dirty(root)  # raises a ConfigurationError without repository or commit
    return _git.out(root, "rev-parse", "HEAD"), entries


def head_state(root: Path) -> tuple[str, bool]:
    """The full SHA of ``HEAD`` and whether the working tree differs from it.

    The tree differs when a tracked file has a change or an untracked file lies outside
    ``regen/runs/``; an untracked earlier run does not count. Nothing is refused for a
    dirty tree: `babregen mutate` copies the working tree and records the fact, where
    `base_commit` refuses.

    Args:
        root: Repository root.

    Returns:
        tuple[str, bool]: The 40-hex SHA of ``HEAD`` and the dirty flag.

    Raises:
        ConfigurationError: If `root` is not a git repository with a commit.
        ExternalToolError: If ``git`` is not installed.

    Examples:
        ```{python}
        import subprocess
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen.judge import head_state

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for args in (["init", "-q"], ["commit", "-q", "--allow-empty", "-m", "i"]):
                subprocess.run(
                    ["git", "-c", "user.name=t", "-c", "user.email=t@example.org", *args],
                    cwd=root, check=True, capture_output=True,
                )
            sha, dirty = head_state(root)
            print(len(sha), dirty)
            (root / "new.txt").write_text("x")
            print(head_state(root)[1])
        ```
    """
    sha, entries = _head(root)
    return sha, bool(entries)


def base_commit(root: Path) -> str:
    """The full SHA of ``HEAD``, if the working tree is clean.

    Untracked files below ``regen/runs/`` (earlier runs) do not make the tree dirty,
    and neither does a change outside the project's folder when the project is a
    subfolder of the repository.

    Args:
        root: Project root (the repository root, or a folder inside it).

    Returns:
        str: The 40-hex SHA of ``HEAD``.

    Raises:
        ConfigurationError: If a tracked file has a change, or an untracked file lies
            outside ``regen/runs/``, or `root` is not a git repository with a commit.

    Examples:
        ```{python}
        import subprocess
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen.judge import base_commit

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for args in (["init", "-q"], ["commit", "-q", "--allow-empty", "-m", "i"]):
                subprocess.run(
                    ["git", "-c", "user.name=t", "-c", "user.email=t@example.org", *args],
                    cwd=root, check=True, capture_output=True,
                )
            print(len(base_commit(root)))
        ```
    """
    sha, entries = _head(root)
    if entries:
        prefix = _repo_prefix(root)
        listed = ", ".join(n.removeprefix(prefix) for n in entries[:5])
        raise ConfigurationError(
            f"the working tree of {root} is not clean ({listed}); commit or stash first"
        )
    return sha


def _toml_value(value: object, where: str) -> str:
    """The TOML text of a scalar or a list of scalars; refuses anything else."""
    if value is None:
        raise ValueError(f"run.toml cannot hold {where}: None has no TOML form")
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if math.isnan(value):
            return "nan"
        if math.isinf(value):
            return "inf" if value > 0 else "-inf"
        return repr(value)
    if isinstance(value, str):
        return toml_string(value)
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(_toml_value(v, where) for v in value) + "]"
    raise ValueError(
        f"run.toml cannot hold {where}: {type(value).__name__} has no TOML form"
    )


_BARE_KEY = re.compile(r"[A-Za-z0-9_-]+")


def _toml_key(key: object) -> str:
    """A TOML key: bare when that is safe, else a quoted string."""
    if not isinstance(key, str):
        raise ValueError(  # noqa: TRY004 - one error type for every refusal
            f"run.toml cannot hold the key {key!r}: it is not a string"
        )
    return key if _BARE_KEY.fullmatch(key) else toml_string(key)


def _same(parsed: object, record: object) -> bool:
    """Whether `parsed` (from tomllib) is the data of `record`, type for type."""
    if isinstance(record, Mapping):
        return (
            isinstance(parsed, dict)
            and set(parsed) == set(record)
            and all(_same(parsed[k], v) for k, v in record.items())
        )
    if isinstance(record, (list, tuple)):
        return (
            isinstance(parsed, list)
            and len(parsed) == len(record)
            and all(_same(p, r) for p, r in zip(parsed, record, strict=True))
        )
    if isinstance(record, float) and isinstance(parsed, float):
        return parsed == record or (math.isnan(parsed) and math.isnan(record))
    return type(parsed) is type(record) and parsed == record


def write_run_toml(out: Path, record: Mapping[str, object]) -> str:
    """Write ``run.toml`` into `out` and return its text.

    Scalars and lists of scalars of `record` are top-level keys and come first; each
    mapping becomes a ``[table]``; each non-empty list of mappings becomes an array of
    tables ``[[name]]``. Every key of `record` is written or the call raises: nothing is
    dropped. Keys that are not bare-key safe are quoted. The text is parsed again with
    `tomllib` and must give back `record`, and the file is replaced atomically, so a
    failure leaves neither a ``run.toml`` nor a temporary file behind (an existing one
    stays as it was). The file has mode 0644.

    Args:
        out: The run directory.
        record: The run record.

    Returns:
        str: The text that was written.

    Raises:
        ValueError: If a key is not a string, a value is ``None`` or has no TOML form,
            the text does not encode as UTF-8, or the parsed text differs from
            `record`.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen.judge import write_run_toml

        with TemporaryDirectory() as tmp:
            text = write_run_toml(
                Path(tmp),
                {
                    "unit": "core.calc",
                    "generator": {"model": "m"},
                    "attempt": [{"n": 1, "evaluations_failed": 0}],
                },
            )
            print(text)
        ```
    """
    scalars, tables, arrays = [], [], []
    for key, value in record.items():
        name = _toml_key(key)
        if isinstance(value, Mapping):
            tables.append((name, value))
        elif (
            isinstance(value, list)
            and value
            and all(isinstance(v, Mapping) for v in value)
        ):
            arrays.append((name, value))
        else:
            scalars.append(f"{name} = {_toml_value(value, name)}")

    def pairs(name: str, items: Mapping[str, object]) -> list[str]:
        return [
            f"{_toml_key(k)} = {_toml_value(v, f'{name}.{k}')}"
            for k, v in items.items()
        ]

    lines = list(scalars)
    for name, table in tables:
        lines += ["", f"[{name}]", *pairs(name, table)]
    for name, items in arrays:
        for item in items:
            lines += ["", f"[[{name}]]", *pairs(name, item)]
    text = "\n".join(lines) + "\n"
    try:
        data = text.encode("utf-8")
        parsed = tomllib.loads(text)
    except (UnicodeEncodeError, tomllib.TOMLDecodeError) as exc:
        raise ValueError(f"run.toml cannot be written: {exc}") from exc
    if not _same(parsed, record):
        raise ValueError(
            "run.toml does not round-trip: the parsed text differs from the record"
        )
    write_atomic(out / "run.toml", data)  # 0644, as the other files of a run
    return text


def _resolve_commit(root: Path, rev: str) -> str:
    """The full SHA of the commit `rev` names; a revision may not begin with a dash."""
    if rev.startswith("-"):
        raise ConfigurationError(f"--base {rev}: a revision begins with '-'")
    _repo_prefix(root)
    found = _git.run(root, "rev-parse", "--verify", f"{rev}^{{commit}}")
    if found.returncode != 0:
        raise ConfigurationError(f"--base {rev}: not a commit of {root}")
    return found.stdout.rstrip("\n")


_PROBE = """\
import hashlib, re, sys
import importlib.metadata as m
lines = {
    re.sub(r"[-_.]+", "-", d.metadata["Name"]).lower() + "==" + d.version
    for d in m.distributions()
    if d.metadata["Name"]
}
print(sys.version.split()[0])
print(m.version("pytest"))
print(hashlib.sha256("\\n".join(sorted(lines)).encode("utf-8")).hexdigest())
"""


def tool_versions(
    python: Path, source_dir: str, timeout: float
) -> tuple[str, str, str]:
    """The Python and pytest versions and the installed distributions of the scorer.

    The probe runs in the scoring environment in a neutral temporary directory, not in
    the caller's (``python -c`` puts the working directory first on ``sys.path``). The
    third value is the SHA-256 of the sorted lines ``name==version`` of every
    distribution the interpreter finds (the name in lower case, each run of ``-``,
    ``_`` and ``.`` as one ``-``), joined by newlines. A virtual environment is mutable;
    this is what shows that two runs scored in the same one.

    Args:
        python: The interpreter that scores.
        source_dir: Directory that holds the package, for ``PYTHONPATH``.
        timeout: Seconds the probe may take.

    Returns:
        tuple[str, str, str]: ``(python version, pytest version, packages hash)``.

    Raises:
        ExternalToolError: If the probe cannot be run, fails (pytest is not installed),
            times out or prints something else. There is no ``"unknown"``: a verdict
            from an environment nobody can name would be a verdict about the machine.

    Examples:
        ```{python}
        import sys
        from pathlib import Path

        from babregen.judge import tool_versions

        python, pytest_version, packages = tool_versions(Path(sys.executable), "src", 60)
        print(python == sys.version.split()[0], len(packages))
        ```
    """
    with tempfile.TemporaryDirectory(prefix="babregen-probe-") as neutral:
        detail = ""
        try:
            done = _run([str(python), "-c", _PROBE], Path(neutral), source_dir, timeout)
            detail = done.stderr.strip()[-300:]
            py, pytest_version, packages = done.stdout.split()
        except (subprocess.TimeoutExpired, ValueError, OSError) as exc:
            raise ExternalToolError(
                f"the scoring interpreter {python} cannot be probed "
                f"({type(exc).__name__}: {exc}{'; ' + detail if detail else ''}); "
                "it needs Python and pytest"
            ) from exc
    return py, pytest_version, packages


@dataclass(frozen=True)
class BaseInputs:
    """What the repository recorded about a unit at a commit.

    Attributes:
        unit (Unit): The unit as loaded at the commit: its evaluations, unit tests and
            consumers.
        bundle (str): The regeneration bundle built from the commit, full or contract.
        original (str): The text of the unit's module at the commit.
        module_sha256 (str): The SHA-256 of that module, as bytes.
        source_dir (str): The ``source_dir`` of the architecture at the commit.
        nodes (tuple[tuple[str, str], ...]): The nodes of the record graph behind the
            bundle at the commit, as pairs of node id and SHA-256
            (`babregen.graph.unit_nodes`).

    Examples:
        ```{python}
        from babregen.judge import BaseInputs

        print([field for field in BaseInputs.__dataclass_fields__])
        ```
    """

    unit: Unit
    bundle: str
    original: str
    module_sha256: str
    source_dir: str
    nodes: tuple[tuple[str, str], ...] = ()


def base_inputs(
    root: Path, commit: str, name: str, variant: str = "full"
) -> BaseInputs:
    """Read a unit, its bundle and its module from `commit`, not from the working tree.

    A scratch worktree of `commit` is loaded with `babregen.load_spec`, so a verdict
    can be reproduced from the commit alone. The worktree is removed again.

    Args:
        root: Repository root.
        commit: A commit of the repository (a full SHA, from `base_commit`).
        name: The unit, as a dotted module name or its unique suffix.
        variant: The bundle, one of `babregen.context.BUNDLES`, or
            `babregen.context.BEFORE`: the full bundle of `commit`. The nodes are those
            of the full records with either bundle.

    Returns:
        BaseInputs: The unit, bundle, module text and hash, and the source directory.

    Raises:
        SpecError: If `name` matches no unit at `commit`, or the records there do not
            load.

    Examples:
        ```{python}
        import subprocess
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import make_sample_repo
        from babregen.judge import base_inputs

        def git(root, *args):
            subprocess.run(
                ["git", "-c", "user.name=t", "-c", "user.email=t@example.org", *args],
                cwd=root, check=True, capture_output=True,
            )

        with TemporaryDirectory() as tmp:
            root = make_sample_repo(Path(tmp) / "demo")
            git(root, "init", "-q")
            git(root, "add", ".")
            git(root, "commit", "-q", "-m", "init")
            found = base_inputs(root, "HEAD", "core.calc")
            print(found.unit.name, found.bundle.splitlines()[0])
        ```
    """
    with checkout(root, commit) as intact:
        spec = load_spec(intact)
        unit = resolve_unit(spec, name)
        raw = (intact / unit.path).read_bytes()
        return BaseInputs(
            unit=unit,
            bundle=build_context(
                spec, unit.name, "full" if variant == BEFORE else variant
            ),
            original=raw.decode("utf-8"),
            module_sha256=hashlib.sha256(raw).hexdigest(),
            source_dir=spec.architecture.source_dir,
            nodes=tuple(unit_nodes(spec, unit.name).items()),
        )


def score(
    spec: RegenSpec,
    unit: Unit,
    candidate: Path,
    *,
    base: str,
    python: Path | None,
    timeout: float,
    out: Path | None,
    bundle: str = "full",
) -> int:
    """Judge a candidate module for `unit` against a base commit (``babregen score``).

    The unit as recorded at `base` (its evaluations, unit tests and consumers) is
    judged: the candidate replaces the module in a scratch worktree of `base`, the
    evaluations run, then the unit tests and the dependents, each in a fresh worktree.
    ``run.toml`` and the outputs of every step go into `out`. The result is the same for
    the same candidate, base commit, Python and pytest.

    Args:
        spec: The loaded spec; its root is the repository.
        unit: The unit.
        candidate: The module to judge.
        base: A revision of the repository, for example ``"HEAD"``.
        python: Interpreter that runs pytest, or None for `resolve_python`.
        timeout: Seconds each pytest run and each dependent may take; positive and
            finite.
        out: Run directory, or None for a new temporary directory.
        bundle: The bundle that the candidate was written from, one of
            `babregen.context.BUNDLES`; the record names it and holds its hash.

    Returns:
        int: 0 if `accept` accepts the candidate, 1 if not.

    Raises:
        ConfigurationError: If `timeout` is not positive and finite, `candidate` is
            not a file or `base` is not a commit.
        ExternalToolError: If ``git`` is not installed, or an executable that the unit
            names in ``requires`` is not on ``PATH``; nothing is written then.
        SpecError: If `unit` does not exist at `base`.

    Examples:
        ```{python}
        import subprocess
        import sys
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import load_spec, make_sample_repo, resolve_unit
        from babregen.judge import score

        def git(root, *args):
            subprocess.run(
                ["git", "-c", "user.name=t", "-c", "user.email=t@example.org", *args],
                cwd=root, check=True, capture_output=True,
            )

        with TemporaryDirectory() as tmp:
            root = make_sample_repo(Path(tmp) / "demo")
            git(root, "init", "-q")
            git(root, "add", ".")
            git(root, "commit", "-q", "-m", "init")
            spec = load_spec(root)
            unit = resolve_unit(spec, "core.calc")
            code = score(
                spec, unit, root / unit.path, base="HEAD", python=Path(sys.executable),
                timeout=60, out=Path(tmp) / "run",
            )
            print(code)
        ```
    """
    require_timeout(timeout, "--timeout")
    require_executable("git", "scoring judges a candidate in a git worktree")
    if not candidate.is_file():
        raise ConfigurationError(f"{candidate}: no such file")
    root = spec.root
    interpreter = resolve_python(root, python)
    commit = _resolve_commit(root, base)
    label = unit.source.stem
    started = utc_now()

    # Everything is validated before anything is created: the unit must exist at base.
    at_base = base_inputs(root, commit, unit.name, bundle)
    base_unit, source_dir = at_base.unit, at_base.source_dir
    module = Path(base_unit.path)
    py_version, pytest_version, packages = tool_versions(
        interpreter, source_dir, timeout
    )
    requires = base_unit.requires
    # A tool the unit requires and the machine lacks ends the call here, with no verdict.
    tool = tool_table(py_version, pytest_version, packages, timeout, requires)

    out = (out or Path(tempfile.mkdtemp(prefix=f"score-{label}-"))).resolve()
    out.mkdir(parents=True, exist_ok=True)
    sent = at_base.bundle.encode("utf-8")
    (out / "bundle.md").write_bytes(sent)

    kept = out / f"{module.stem}-1.py"
    shutil.copy2(candidate, kept)
    with recording(out / EVENTS_FILE), span("run", unit=unit.name, protocol="score"):
        step("evaluations")
        with scratch_worktree(root, commit, module, kept) as worktree:
            e_tally, e_out = evaluate(
                worktree,
                base_unit.evaluations,
                interpreter,
                source_dir,
                timeout,
                requires=requires,
            )
        step("unit_tests")
        with scratch_worktree(root, commit, module, kept) as worktree:
            u_tally, u_out = evaluate(
                worktree,
                base_unit.unit_tests,
                interpreter,
                source_dir,
                timeout,
                requires=requires,
            )
        counted = step("dependents")
        with scratch_worktree(root, commit, module, kept) as worktree:
            d_tally, d_out = run_dependents(
                worktree, base_unit, interpreter, at_base.original, source_dir, timeout
            )
        counted |= {"passed": d_tally.passed, "failed": d_tally.failed}
    (out / "evaluations-1.txt").write_text(e_out, encoding="utf-8")
    (out / "unit_tests.txt").write_text(u_out, encoding="utf-8")
    (out / "dependents.txt").write_text(d_out, encoding="utf-8")

    accepted = accept(e_tally, d_tally)
    candidate_sha256 = sha256(kept)
    record: dict[str, object] = {
        "unit": label,
        "protocol": "score",
        "babregen_version": __version__,
        "started": started,
        "finished": utc_now(),
        "status": "completed",
        "accepted": accepted,
        "rule": RULE,
        "base": {"commit": commit},
        "tool": tool,
        "inputs": {
            "bundle": bundle,
            "bundle_sha256": hashlib.sha256(sent).hexdigest(),
            "module_sha256": at_base.module_sha256,
            "allowed": [],
            "allowed_sha256": [],
            "nodes": [node for node, _ in at_base.nodes],
            "nodes_sha256": [digest for _, digest in at_base.nodes],
            "candidate_sha256": candidate_sha256,
        },
        "attempt": [
            {
                "n": 1,
                "wrote_module": True,
                "sha256": candidate_sha256,
                **attempt_counts(e_tally),
            }
        ],
        "final": final_table(1, candidate_sha256, u_tally, d_tally),
    }
    print(write_run_toml(out, record))
    print(f"run directory: {out}")
    return 0 if accepted else 1


_OWN_NUMBER = {"final": "attempt", "attempt": "n"}
"""In each table the key that numbers the attempt: a file that is scored again is
attempt 1, whatever its number in the run that made it."""


def _no_verdict(run: Mapping[str, object]) -> str:
    """Why an archived run has no verdict to reproduce, or the empty string."""
    if run.get("status") != "completed":
        return "the run was aborted"
    if "final" not in run or "accepted" not in run:
        return "the run wrote no module"
    return ""


def _bundle_of(run: Mapping[str, object]) -> str:
    """The bundle that the run `run` was sent: the full one if it names none."""
    inputs = run.get("inputs")
    return str(inputs.get("bundle", "full")) if isinstance(inputs, Mapping) else "full"


def _run_record(record: Path) -> dict[str, object]:
    """The parsed ``run.toml`` at `record`; a file that cannot be read is a refusal."""
    return read_toml(record, "the run record")


def _iterable(value: object) -> Iterable[object]:
    """`value` if it is iterable, else the TypeError that iterating it raises."""
    if isinstance(value, Iterable):
        return value
    raise TypeError(f"'{type(value).__name__}' object is not iterable")


def _int(value: object) -> int:
    """``int(value)`` for what a record holds; a TypeError for a list or a table."""
    if isinstance(value, (str, int, float)):
        return int(value)
    raise TypeError(f"'{type(value).__name__}' object cannot be an int")


def _float(value: object) -> float:
    """``float(value)`` for what a record holds; a TypeError for a list or a table."""
    if isinstance(value, (str, int, float)):
        return float(value)
    raise TypeError(f"'{type(value).__name__}' object cannot be a float")


def _table(record: Mapping[str, object], key: str) -> Mapping[str, object]:
    """The table `key` of `record`: a KeyError if it is missing, a TypeError if no table."""
    value = record[key]
    if not isinstance(value, Mapping):
        raise TypeError(f"{key} is not a table")
    return value


def _tables(record: Mapping[str, object], key: str) -> Iterator[Mapping[str, object]]:
    """The tables of the array `key` of `record`, one at a time (a TypeError for any other value)."""
    value = record[key]
    if not isinstance(value, list):
        raise TypeError(f"{key} is not an array of tables")
    for item in value:
        if not isinstance(item, Mapping):
            raise TypeError(f"{key} holds an entry that is not a table")
        yield item


def _first_attempt(record: Mapping[str, object]) -> Mapping[str, object]:
    """The first table of ``attempt`` in `record`, or an empty one without the key."""
    if "attempt" not in record:
        return {}
    attempts = list(_tables(record, "attempt"))
    return attempts[0]


def _archived(record: Path) -> dict[str, object]:
    """The run record at `record`, with what a rescoring reads from a judged run.

    A run without a verdict is returned as it is. A judged run must name its unit, its
    base commit, its scoring time limit and the attempt of its final module: a record
    that lacks one of them is a `ConfigurationError` that names it, not a traceback.
    """
    run = _run_record(record)
    if _no_verdict(run):
        return run
    try:
        number = _table(run, "final")["attempt"]
        str(run["unit"]), str(_table(run, "base")["commit"])
        _float(_table(run, "tool")["scoring_timeout_s"])
        if not any(a["n"] == number for a in _tables(run, "attempt")):
            raise KeyError(f"attempt {number}")
    except (KeyError, TypeError, ValueError) as exc:
        raise ConfigurationError(
            f"{record}: not the record of a judged run (missing or wrong: {exc})"
        ) from exc
    return run


def _differences(
    run: Mapping[str, object], again: Mapping[str, object], code: int
) -> list[str]:
    """What the second scoring of the final candidate of `run` gives differently."""
    found = []
    if again.get("accepted") != run["accepted"] or code != (
        0 if run["accepted"] else 1
    ):
        found.append(
            f"accepted is {again.get('accepted')!r}, the run says {run['accepted']!r}"
        )
    final = _table(run, "final")
    attempt = next(a for a in _tables(run, "attempt") if a["n"] == final["attempt"])
    # Only what a scoring writes is compared: the keys of `RUN_KEYS` for the protocol
    # score. A key that belongs to the run that made the candidate (its session, the
    # fence lengths of its reply) has no counterpart, and a key that the run is too old
    # to have is not missed.
    scored = run_keys("score", "completed", "final", "wrote")
    pairs = (
        ("final", final, _table(again, "final") if "final" in again else {}),
        ("attempt", attempt, _first_attempt(again)),
    )
    for table, old, new in pairs:
        for key in scored[table]:
            if key == _OWN_NUMBER[table] or key not in old:
                continue
            if new.get(key) != old[key]:
                found.append(
                    f"{table}.{key} is {new.get(key)!r}, the run says {old[key]!r}"
                )
    if found and again.get("rule") != run.get("rule"):
        # the rule changed between the run and this scoring: say what the new one counts
        note = f"rule is {again.get('rule')!r}, the run says {run.get('rule')!r}"
        skipped = _first_attempt(again).get("evaluations_skipped", 0)
        if skipped and "evaluations_skipped" not in attempt:
            note += (
                f"; {skipped} evaluations were skipped, which the rule of the run "
                "did not count"
            )
        found.append(note)
    return found


def rescore(
    spec: RegenSpec,
    directory: Path,
    *,
    python: Path | None = None,
    out: Path | None = None,
) -> int:
    """Score the final candidate of every archived run again (``babregen rescore``).

    `directory` is one run directory, or a directory whose subdirectories are run
    directories. For every completed run that wrote a module, the final candidate
    ``<unit>-<n>.py`` is judged by `score` at the base commit and with the scoring time
    limit that ``run.toml`` records and with the bundle that it names. The verdict, the counts of the final attempt and the
    table ``[final]`` must be the recorded ones. One line is printed for each run:
    ``reproduced``, ``DIFFERS`` with what differs, or ``skipped`` with the reason (an
    aborted run, a run that wrote no module). A last line gives the counts.

    Args:
        spec: The loaded spec; its root is the repository.
        directory: A run directory, or the directory above run directories.
        python: Interpreter that runs pytest, or None for `resolve_python`.
        out: Directory that keeps one new run directory for each rescored run, or None
            to keep nothing. A run that has its directory with a ``run.toml`` there is
            not scored again: the kept copy is compared, so a rescoring that was stopped
            goes on where it stopped and a rescored run is never overwritten. A directory
            there without a ``run.toml`` is what a stopped rescoring left; it is replaced.

    Returns:
        int: 0 if every verdict is reproduced, 1 if at least one run differs.

    Raises:
        ConfigurationError: If `directory` holds no ``run.toml`` and no subdirectory
            with one, a ``run.toml`` cannot be read or lacks what a judged run records,
            a run has not exactly one file of its final candidate, or a path below
            `out` that a run needs is no directory.
        ExternalToolError: If ``git`` is not installed.
        SpecError: If the unit of a run does not exist at its base commit.

    Examples:
        ```{python}
        import subprocess
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import load_spec, make_sample_repo, resolve_unit
        from babregen.judge import rescore, score

        def git(root, *args):
            subprocess.run(
                ["git", "-c", "user.name=t", "-c", "user.email=t@example.org", *args],
                cwd=root, check=True, capture_output=True,
            )

        with TemporaryDirectory() as tmp:
            root = make_sample_repo(Path(tmp) / "demo")
            git(root, "init", "-q")
            git(root, "add", ".")
            git(root, "commit", "-q", "-m", "init")
            spec = load_spec(root)
            runs = root / "regen" / "runs" / "study"
            score(
                spec, resolve_unit(spec, "core.calc"), root / "src/samplepkg/core/calc.py",
                base="HEAD", python=None, timeout=60.0, out=runs / "first",
            )
            print("exit", rescore(spec, runs))
        ```
    """
    directory = Path(directory)
    records = (
        [directory / "run.toml"]
        if (directory / "run.toml").is_file()
        else sorted(directory.glob("*/run.toml"))
    )
    if not records:
        raise ConfigurationError(
            f"{directory}: no run.toml here and in no directory directly below; "
            "name a run directory or the directory that holds the run directories"
        )
    targets = {r: out / r.parent.name for r in records} if out is not None else {}
    for target in targets.values():
        if target.exists() and not target.is_dir():
            raise ConfigurationError(
                f"{target}: is no directory; remove it or name another --out"
            )
    reproduced = differ = skipped = kept = 0
    for record in records:
        run = _archived(record)
        name = record.parent.name
        if reason := _no_verdict(run):
            print(f"skipped {name}: {reason}")
            skipped += 1
            continue
        number = _table(run, "final")["attempt"]
        candidates = sorted(record.parent.glob(f"*-{number}.py"))
        if len(candidates) != 1:
            raise ConfigurationError(
                f"{record.parent}: {len(candidates)} files *-{number}.py; "
                "a run has one file for its final candidate"
            )
        before = targets.get(record)
        if before is not None and (before / "run.toml").is_file():
            # an earlier rescoring kept this run: it is compared, never scored over
            again = _run_record(before / "run.toml")
            found = _differences(run, again, 0 if again.get("accepted") else 1)
            kept += 1
            if found:
                print(f"DIFFERS {name} (rescored before): {'; '.join(found)}")
                differ += 1
            else:
                print(f"reproduced {name} (rescored before)")
                reproduced += 1
            continue
        if before is not None and before.is_dir() and any(before.iterdir()):
            # a rescoring that was stopped left files and no record: no rescored run
            shutil.rmtree(before)
        with tempfile.TemporaryDirectory(prefix="babregen-rescore-") as scratch:
            target = targets.get(record, Path(scratch) / name)
            # `score` prints its run record; a rescoring prints one line for each run.
            with contextlib.redirect_stdout(io.StringIO()):
                code = score(
                    spec,
                    resolve_unit(spec, str(run["unit"])),
                    candidates[0],
                    base=str(_table(run, "base")["commit"]),
                    python=python,
                    timeout=_float(_table(run, "tool")["scoring_timeout_s"]),
                    out=target,
                    bundle=_bundle_of(run),
                )
            again = _run_record(target / "run.toml")
        found = _differences(run, again, code)
        if found:
            print(f"DIFFERS {name}: {'; '.join(found)}")
            differ += 1
        else:
            print(f"reproduced {name}")
            reproduced += 1
    print(
        f"rescore: {len(records)} runs, {reproduced} reproduced, {differ} differ, "
        f"{skipped} skipped" + (f" ({kept} rescored before)" if kept else "")
    )
    return 1 if differ else 0
