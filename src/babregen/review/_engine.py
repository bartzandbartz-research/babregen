# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""What the steps `coding` and `gate` and the page engine share: small helpers, once.

Private to `babregen.review`. It holds the escaping of text for a page, the hash of bytes,
the one way a review file is read (a missing file is a usage error, a file that is there
and wrong is `Invalid`) and the one rule for the review directory. The parser of the time
stamps is `babregen.review.formats.parse_time`, because the table of the formats validates
with it.
"""

from __future__ import annotations

import ast
import hashlib
import html
import tomllib
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path, PurePosixPath

from babregen import __version__, _git
from babregen._tools import ConfigurationError, write_atomic
from babregen.review import formats, vocab

__all__ = [
    "Compared",
    "Invalid",
    "ReviewStatus",
    "below_runs",
    "compared",
    "esc",
    "follows",
    "inside_project",
    "load",
    "old_coding",
    "old_gate",
    "other_version",
    "require_version",
    "review_dir",
    "running_version",
    "sha256_bytes",
    "split_lines",
    "strings",
    "table",
    "tables",
    "to_int",
    "unplantable",
    "version_reason",
]


class Invalid(Exception):
    """A review file that is there fails its format: the exit code of the command is 1."""


@dataclass(frozen=True)
class ReviewStatus:
    """Where a gate or a coding directory stands, from files with fixed names and git only.

    Nothing below ``sealed/`` is read to make it.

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
        committed (bool | None): Once the answers are taken in, whether the result files
            are committed and unchanged; ``None`` before.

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
    committed: bool | None = None


OLD_GATE = (
    "this gate directory was written by an earlier babregen; babregen {} is the last "
    "version that reads it"
)
"""The one sentence for a gate directory of an earlier babregen, after its path; the
braces take the version."""
_LAST_GATE = {"gate/2": "2.0.1"}
"""The last version that reads a gate directory, by its vocabulary; else 0.36.0."""


def old_gate(path: Path) -> str:
    """The sentence `OLD_GATE` for a gate directory that an earlier babregen wrote, or
    ``""``.

    The one test of the gate commands, of the gate document and of the study report: the
    directory holds ``rating-blind.toml``, or a ``gate.toml`` with another vocabulary than
    `vocab.GATE_VOCABULARY`. A ``gate.toml`` that is no TOML file is not old: the reader
    of the manifest names what is wrong with it.
    """
    found = _vocabulary(path / "gate.toml")
    if (path / "rating-blind.toml").exists() or found not in (
        None,
        vocab.GATE_VOCABULARY,
    ):
        return OLD_GATE.format(_LAST_GATE.get(str(found), "0.36.0"))
    return ""


OLD_CODING = (
    "this coding directory was written by an earlier babregen; babregen 1.0.1 is the "
    "last version that reads it"
)
"""The one sentence for a coding directory of an earlier babregen, after its path."""


def old_coding(path: Path) -> bool:
    """Whether `path` is a coding directory that an earlier babregen wrote.

    The one test of the coding commands, of the coding document and of the study report:
    the directory holds ``answers-own.toml``, or a ``coding.toml`` with another vocabulary
    than `vocab.CODING_VOCABULARY`. A ``coding.toml`` that is no TOML file is not old.
    """
    return (path / "answers-own.toml").exists() or _vocabulary(
        path / "coding.toml"
    ) not in (None, vocab.CODING_VOCABULARY)


def _vocabulary(manifest: Path) -> object:
    """The vocabulary that a manifest names; ``None`` for a file that is no TOML file."""
    try:
        data = tomllib.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
        return None
    return data.get("vocabulary", "")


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


def rewritten(root: Path, rel: str) -> str | None:
    """The problem of an evidence file that more than one commit changed, or ``None``.

    A seal, a rating and a result file are committed once. A second commit of the same file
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


def test_functions(source: str) -> dict[str, tuple[int, str]]:
    """The functions at the top level of a test file: name -> first line and numbered text.

    The file is parsed and not imported. A file that does not parse gives no function, so
    a page then names the evaluations without their text.
    """
    try:
        body = ast.parse(source).body
    except SyntaxError:
        return {}
    lines = split_lines(source)
    found = {}
    for node in body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            first = min([node.lineno, *(d.lineno for d in node.decorator_list)])
            last = node.end_lineno or node.lineno
            found[node.name] = (
                node.lineno,
                "\n".join(
                    f"{n:4d}  {lines[n - 1].rstrip()}" for n in range(first, last + 1)
                ),
            )
    return found


def follows(row: Mapping[str, object], answer: str, own: str = "") -> bool:
    """Whether a row of a result file follows the proposal that the page showed.

    The one rule of both reviews and of every report. An item is followed if the answer
    to it, the key `answer` of the row, is the answer of its shown proposal. With `own`,
    the key of what the row itself got, the question is about one member: it is followed
    if its item is and it took the answer of its item. A member whose exception equals
    the shown proposal of an item that was not followed is therefore not followed.
    """
    shown = row["proposal"]
    return bool(shown) and row[answer] == shown == row[own or answer]


def unplantable(manifest: Mapping[str, object], key: str, words: Sequence) -> set[str]:
    """The ids of the items of a sealed manifest that no draw can plant.

    The items that share `key` (the place of a gate, the failure pattern of a coding) and
    have a proposal show different answers. If they are as many as there are `words`,
    every answer is shown: a planted answer would repeat one, so `_sealed.draw` draws
    none of them. A reader of the page sees this too, and the reports count such items
    apart. The manifest need not be validated: a report on a study reads it as it is.
    """
    found: dict[str, list[str]] = {}
    items = manifest.get("item")
    for item in items if isinstance(items, list) else ():
        if isinstance(item, Mapping) and item.get("suggested", True):
            found.setdefault(str(item.get(key)), []).append(str(item.get("id")))
    return {i for ids in found.values() if len(ids) >= len(words) for i in ids}


@dataclass(frozen=True)
class Compared:
    """The comparison of the planted and the honest proposals of a review, by item.

    Attributes:
        planted (int): The items that showed a planted proposal.
        planted_followed (int): How many of them were followed (`follows`).
        honest (int): The items that showed an honest proposal and could be planted.
        honest_followed (int): How many of them were followed.
        left_out (int): The items in neither count: no draw could plant them
            (`unplantable`), so they say nothing about a planted proposal.
    """

    planted: int = 0
    planted_followed: int = 0
    honest: int = 0
    honest_followed: int = 0
    left_out: int = 0

    def data(self) -> dict[str, object]:
        """The counts as the keys ``planted``, ``honest`` and ``left_out`` of a document."""
        return {
            "planted": {"shown": self.planted, "followed": self.planted_followed},
            "honest": {"shown": self.honest, "followed": self.honest_followed},
            "left_out": self.left_out,
        }


def compared(rows: Iterable[Mapping[str, object]], answer: str) -> Compared:
    """Count the followed proposals of a finished review, in the one place that does.

    Args:
        rows: One row for each survivor or run, with ``item``, ``proposal``, ``honest``,
            ``plantable`` and the key `answer`. A row without a proposal is not counted.
        answer: The key that holds the answer to the item of a row.
    """
    items = {str(row["item"]): row for row in rows if row["proposal"]}
    count: Counter[str] = Counter()
    for row in items.values():
        if not row["plantable"]:
            count["left_out"] += 1
            continue
        word = "planted" if row["proposal"] != row["honest"] else "honest"
        count[word] += 1
        count[f"{word}_followed"] += follows(row, answer)
    return Compared(**count)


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
