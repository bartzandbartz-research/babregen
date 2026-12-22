# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""What the steps `coding` and `gate` and the page engine share: small helpers, once.

Private to `babregen.review`. It holds the escaping of text for a page, the hash of bytes,
the one way a review file is read (a missing file is a usage error, a file that is there
and wrong is `Invalid`), the one rule for the review directory and the one rule between two
stages (the step before is committed). The parser of the time
stamps is `babregen.review.formats.parse_time`, because the table of the formats validates
with it.
"""

from __future__ import annotations

import hashlib
import html
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path, PurePosixPath

from babregen import __version__, _git
from babregen._tools import ConfigurationError, write_atomic
from babregen.review import formats, vocab

__all__ = [
    "Invalid",
    "ReviewStatus",
    "below_runs",
    "committed_reason",
    "esc",
    "inside_project",
    "load",
    "old_gate",
    "other_version",
    "require_committed",
    "require_version",
    "review_dir",
    "running_version",
    "sha256_bytes",
    "split_lines",
    "strings",
    "table",
    "tables",
    "to_int",
    "version_reason",
]


class Invalid(Exception):
    """A review file that is there fails its format: the exit code of the command is 1."""


@dataclass(frozen=True)
class ReviewStatus:
    """Where a gate or a coding directory stands, from files with fixed names and git only.

    Nothing below ``sealed/`` or ``proposals/`` is read to make it, with the one exception
    named at `babregen.review.coding.status`.

    Attributes:
        stage (str): The stage reached, a word of `vocab.GATE_STATUS` or
            `vocab.CODING_STATUS`.
        next_step (str): What moves the directory on, a word of `vocab.GATE_STEPS` or
            `vocab.CODING_STEPS`; ``none`` if the directory is complete.
        blocked (str | None): Why the next step cannot be taken yet, in the words of the
            command that refuses it; ``None`` if nothing blocks it.
        version (str): The babregen version that started the directory.
        survivors (int | None): For a gate the number of survivors; else ``None``.
        runs (int | None): For a coding the number of runs; else ``None``.
        proposals (bool | None): For a coding whether a proposal file is present; else
            ``None``.
        proposals_pass (bool | None): For a coding whether the proposals pass the check,
            known only once ``answers-own.toml`` is committed and before the final answers
            are taken in; else ``None``.
        committed (bool | None): Whether the evidence file that the next step waits for is
            committed and unchanged; ``None`` if there is no such file yet.

    Examples:
        ```{python}
        from babregen.review._engine import ReviewStatus

        print(ReviewStatus("started", "prepare", None, "1.0.0").next_step)
        ```
    """

    stage: str
    next_step: str
    blocked: str | None
    version: str
    survivors: int | None = None
    runs: int | None = None
    proposals: bool | None = None
    proposals_pass: bool | None = None
    committed: bool | None = None


OLD_GATE = (
    "this gate directory was written by an earlier babregen; babregen 0.36.0 is the "
    "last version that reads it"
)
"""The one sentence for a gate directory of an earlier babregen, after its path."""


def old_gate(path: Path) -> bool:
    """Whether `path` is a gate directory that an earlier babregen wrote.

    The one test of the gate commands, of the gate document and of the study report: the
    directory holds ``rating-blind.toml``, or a ``gate.toml`` with another vocabulary than
    `vocab.GATE_VOCABULARY`. A ``gate.toml`` that is no TOML file is not old: the reader
    of the manifest names what is wrong with it.
    """
    if (path / "rating-blind.toml").exists():
        return True
    try:
        manifest = tomllib.loads((path / "gate.toml").read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
        return False
    return manifest.get("vocabulary") != vocab.GATE_VOCABULARY


def running_version() -> str:
    """The version of babregen that runs, as a session records it in its manifest."""
    return __version__


def other_version(recorded: str) -> str:
    """The note for a check that cannot compare pages, or ``""`` if the versions agree.

    A page is verifiable with the babregen that built it: its hash covers the wording and
    the markup of that version. A check with another version verifies everything that does
    not depend on how a page is rendered, and names the version that the rest needs.
    """
    if recorded == running_version():
        return ""
    return (
        f"the session was started with babregen {recorded}, this is babregen "
        f"{running_version()}: the page hashes and the page files are not compared; "
        f"check with babregen {recorded} for that"
    )


def version_reason(recorded: str, where: str) -> str | None:
    """Why a step cannot build or take in a page under the running version, or ``None``.

    This is the one text of the rule; `require_version` raises it and a status returns it.
    """
    if recorded == running_version():
        return None
    return (
        f"{where}: the session was started with babregen {recorded}, this is babregen "
        f"{running_version()}; a page is built and taken in by the version that built "
        f"it: use babregen {recorded}"
    )


def require_version(recorded: str, where: str) -> None:
    """Refuse a step that builds or takes in a page under another version than the session's.

    Raises:
        ConfigurationError: If `recorded` is not the running version.
    """
    reason = version_reason(recorded, where)
    if reason is not None:
        raise ConfigurationError(reason)


def committed_reason(root: Path, rel: str) -> str | None:
    """Why a project file is not committed and unchanged, or ``None`` if it is.

    This is the one text of the rule between two stages; `require_committed` raises it and
    a status returns it.
    """
    if _git.is_committed_clean(root, rel):
        return None
    return f"{rel}: commit it first (it must be committed and unchanged)"


def rewritten(root: Path, rel: str) -> str | None:
    """The problem of an evidence file that more than one commit changed, or ``None``.

    A seal, a rating and an answers file are committed once. A second commit of the same file
    is a rewriting after the fact, whatever it holds now, and the check of the directory says
    so: it asks which commit added the file, and without this rule a rating that was changed
    and committed again after the next page was seen would check clean.
    """
    count = len(_git.commits_of(root, rel))
    if count < 2:
        return None
    return (
        f"{count} commits changed it; an evidence file is committed once and never "
        "written again"
    )


SKEW = timedelta(seconds=120)
"""How far the clock of the browser that exported a file may differ from the clock of the
machine that takes it in. Both steps compare the times of a download with the time of this
machine and with the time of a commit; without a tolerance a rating from a browser whose
clock runs a second ahead is refused, and it is given once."""

NO_ADDING_COMMIT = (
    "no commit that added it was found, so its place in the order of the commits "
    "cannot be checked"
)
"""The problem of an evidence file that is in ``HEAD`` while no commit is found to have
added it: one text for both steps."""


def order_problem(
    root: Path, before: str, added_before: str, after: str, added_after: str
) -> str | None:
    """Why the evidence file `after` is not committed after the file `before`, or ``None``.

    The rule of both steps, in one place: a file of the evidence is added by a commit of
    its own that descends from the commit that added the file before it. `added_before`
    and `added_after` are those two commits; `before` is named in the answer, and the
    caller puts the name of `after` in front. `after` is only part of the signature so
    that a call reads in the order of the files.

    Raises:
        ConfigurationError: If git cannot compare the two commits.
    """
    if added_before == added_after:
        return f"committed together with {before}; it must come in a later commit"
    if not _git.is_ancestor(root, added_before, added_after):
        return f"its commit does not descend from the commit of {before}"
    return None


def require_committed(root: Path, rel: str) -> str:
    """The commit that added a project file, which must be committed and unchanged.

    The rule between two stages of either step: a page is built and an answer is taken in
    only after the file of the step before is in the history and equals its committed
    version.

    Args:
        root: The project root.
        rel: The path of the file relative to the project root.

    Returns:
        str: The oldest commit in which the file appears.

    Raises:
        ConfigurationError: If the file is untracked, modified or only staged.
    """
    reason = committed_reason(root, rel)
    if reason is not None:
        raise ConfigurationError(reason)
    return _git.added_in(root, rel)


def esc(text: object) -> str:
    """`text` as HTML text, quotes included."""
    return html.escape(str(text), quote=True)


def split_lines(text: str) -> list[str]:
    """The lines of `text` as ``grep`` and an editor count them: split at ``\\n`` only.

    ``\\r\\n`` counts as one break, and a final newline ends the last line without starting
    another. ``str.splitlines`` also splits at a form feed, at U+0085 and at U+2028, which
    no editor shows as a line, so it must not number the lines of a quote or of a page.
    """
    lines = text.replace("\r\n", "\n").split("\n")
    if lines[-1] == "":
        lines.pop()
    return lines


def sha256_bytes(data: bytes) -> str:
    """Hex SHA-256 of `data`."""
    return hashlib.sha256(data).hexdigest()


def table(
    record: Mapping[str, object], key: str, *, optional: bool = False
) -> dict[str, object]:
    """The table `key` of a `record` that was read from a TOML file.

    Without `optional` a missing key is a KeyError; with it the table is empty. A value
    that is no table is a TypeError.
    """
    if optional and key not in record:
        return {}
    value = record[key]
    if not isinstance(value, dict):
        raise TypeError(f"{key} is not a table")
    return value


def tables(
    record: Mapping[str, object], key: str, *, optional: bool = False
) -> list[dict[str, object]]:
    """The array of tables `key` of a review `record` that `load` has validated.

    Without `optional` a missing key is a KeyError; with it the array is empty. A value
    that is no array of tables is a TypeError: a validated record has none.
    """
    if optional and key not in record:
        return []
    value = record[key]
    if not isinstance(value, list) or not all(isinstance(t, dict) for t in value):
        raise TypeError(f"{key} is not an array of tables")
    return value


def strings(record: Mapping[str, object], key: str) -> list[str]:
    """The array of strings `key` of a review `record` that `load` has validated."""
    value = record[key]
    if not isinstance(value, list) or not all(isinstance(t, str) for t in value):
        raise TypeError(f"{key} is not an array of strings")
    return value


def to_int(value: object) -> int:
    """``int(value)`` for a number of a review record; a TypeError for a list or a table."""
    if isinstance(value, (str, int, float)):
        return int(value)
    raise TypeError(f"'{type(value).__name__}' object cannot be an int")


def load(path: Path, kind: str) -> dict[str, object]:
    """`formats.load` with one convention for both steps.

    Raises:
        ConfigurationError: If the file is missing (an error of the usage).
        Invalid: If the file is there and does not fit its format (what a check is about).
    """
    if not path.is_file():
        raise ConfigurationError(f"{path}: the file is missing")
    try:
        return formats.load(path, kind)
    except ConfigurationError as exc:
        raise Invalid(str(exc)) from None


def read_download(path: Path, shown: str) -> bytes:
    """The bytes of a file that is about to be taken in, read before it is validated."""
    try:
        return path.read_bytes()
    except OSError as exc:
        raise ConfigurationError(f"{shown}: cannot read the file ({exc})") from exc


def archive(source: Path, raw: bytes, target: Path, shown: str) -> None:
    """Archive `raw`, the bytes of `source` as `read_download` gave them, as `target`.

    An intake validates the file between the two calls, and it reads the file again
    for that. The archive must hold what was validated: if the file is no longer the
    bytes that were read first (a second download under the same name, a tool that
    synchronises the folder), nothing is archived. A stage is taken in once, so a wrong
    archive could not be replaced. The file is written in one step.

    Raises:
        ConfigurationError: If `source` changed or disappeared since it was read.
    """
    try:
        unchanged = source.read_bytes() == raw
    except OSError:
        unchanged = False
    if not unchanged:
        raise ConfigurationError(
            f"{shown}: the file changed while it was taken in; nothing is archived, "
            "take it in again"
        )
    write_atomic(target, raw)


def inside_project(name: str) -> bool:
    """Whether `name` is a relative path of the project with ``/`` separators.

    ``False`` for an empty name, an absolute path, a path with a ``..`` part and a name with
    a backslash: nothing a file of the evidence may use to leave the project.
    """
    pure = PurePosixPath(name)
    return bool(name) and not (pure.is_absolute() or ".." in pure.parts or "\\" in name)


def below_runs(root: Path, given: Path | str, what: str) -> tuple[Path, str]:
    """The resolved path and its project-relative form, which must lie below regen/runs/."""
    base = root.resolve() / "regen" / "runs"
    path = Path(given).resolve()
    try:
        relative = path.relative_to(base)
    except ValueError:
        relative = None
    if relative is None or not relative.parts:
        raise ConfigurationError(
            f"{given}: {what} must lie below regen/runs/ of the project"
        )
    return path, path.relative_to(root.resolve()).as_posix()


def review_dir(root: Path, directory: Path | str) -> tuple[Path, str]:
    """The review directory of either step: below regen/runs/ and no run directory.

    Neither the directory nor one of its ancestors below ``regen/runs/`` nor anything
    inside it may hold a ``run.toml``.

    Returns:
        tuple[Path, str]: The resolved directory and its path relative to the project.

    Raises:
        ConfigurationError: If it lies elsewhere or is, or holds, a run directory.
    """
    path, rel = below_runs(root, directory, "a review directory")
    base = root.resolve() / "regen" / "runs"
    for parent in (path, *path.parents):
        if parent == base:
            break
        if (parent / "run.toml").exists():
            raise ConfigurationError(
                f"{directory}: lies in a run directory (run.toml); a review directory "
                "holds no run.toml"
            )
    if path.is_dir() and any(path.rglob("run.toml")):
        raise ConfigurationError(
            f"{directory}: holds a run.toml; a review directory holds none"
        )
    return path, rel
