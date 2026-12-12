# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""``babregen add-deviation DIR``: append one block to ``deviations.toml`` of a study.

A deviation from the protocol record is entered when it occurs, as one ``[[deviation]]``
block of ``<study>/deviations.toml`` with an id, the number of the clause and what
happened. The command writes the block from its options, so no line of the file is typed
in an editor or pasted into a here-document. It appends: an earlier block stays byte for
byte as it is. A block that repeats the clause and the text of an earlier block is refused. ``babregen report`` does not read the file. The file holds what only the
person knows, and the report lists what the run records show.
"""

from __future__ import annotations

import argparse
import re
import tomllib
from pathlib import Path

import babregen.studyplan as config
from babregen._tools import ConfigurationError
from babregen.commands import add_command, position
from babregen.commands._output import print_exact
from babregen.spec import RegenSpec, SpecError, toml_string

__all__ = ["NAME", "append", "register"]

NAME = "deviations.toml"
"""The file of the deviations, directly below the study directory."""

_ID = re.compile(r"[A-Za-z][A-Za-z0-9_-]*")
_KEYS: dict[str, type] = {"id": str, "clause": int, "text": str}


def _held(path: Path) -> list[dict]:
    """The blocks that the file holds; a file that the command did not write is refused."""
    if not path.exists():
        return []
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as exc:
        raise ConfigurationError(f"{path}: invalid TOML ({exc})") from exc
    config.strict_keys(path, data, {"deviation": list}, "")
    blocks = data.get("deviation", [])
    for block in blocks:
        if not isinstance(block, dict):
            raise ConfigurationError(f"{path}: deviation must be an array of tables")
        config.strict_keys(path, block, _KEYS, "deviation.")
        missing = [key for key in _KEYS if key not in block]
        if missing:
            raise ConfigurationError(
                f"{path}: a block [[deviation]] lacks {', '.join(missing)}"
            )
    return blocks


def append(
    directory: Path,
    clause: int,
    text: str,
    block_id: str | None = None,
    dry_run: bool = False,
) -> tuple[Path, str, str]:
    """Append one deviation to ``deviations.toml`` of the study directory `directory`.

    Args:
        directory: The study directory, which exists.
        clause: The number of the clause of the protocol record, at least 1.
        text: What the clause says, what happened and when. Runs of white space become
            one space, so the text is one line of the file.
        block_id: The id of the block; by default ``D<k>``, where k counts the blocks.
        dry_run: Check everything and return the block, but write nothing.

    Returns:
        tuple[Path, str, str]: The file, the id of the block and the text of the block.

    Raises:
        SpecError: If a value is odd, the id is taken, or a block of the file has the
            same clause and the same text.
        ConfigurationError: If the directory does not exist or the file is not one that
            this command writes. Nothing is written then.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen.commands.add_deviation import append

        with TemporaryDirectory() as tmp:
            path, block_id, block = append(Path(tmp), 8, "The server was down.")
            print(path.name, block_id)
            print(block, end="")
        ```
    """
    if not directory.is_dir():
        raise ConfigurationError(f"{directory} is not a directory")
    if isinstance(clause, bool) or not isinstance(clause, int) or clause < 1:
        raise SpecError(
            "--clause: the number of a clause of the protocol record, from 1"
        )
    said = " ".join(text.split())
    if not said:
        raise SpecError(
            "--text: say what happened; the text of a deviation is not empty"
        )
    path = directory / NAME
    held = _held(path)
    taken = [block["id"] for block in held]
    new_id = block_id if block_id is not None else f"D{len(held) + 1}"
    if not _ID.fullmatch(new_id):
        raise SpecError(
            f"--id: {new_id!r} is not an id: a letter, then letters, digits, - or _"
        )
    if new_id in taken:
        raise SpecError(f"--id: {path} already holds the id {new_id}")
    for block in held:
        if (block["clause"], " ".join(block["text"].split())) == (clause, said):
            raise SpecError(
                f"--text: {path} already holds this deviation as {block['id']}, with "
                "the same clause and the same text; a deviation is entered once"
            )
    block = (
        "[[deviation]]\n"
        f"id = {toml_string(new_id)}\n"
        f"clause = {clause}\n"
        f"text = {toml_string(said)}\n"
    )
    if dry_run:
        return path, new_id, block
    old = path.read_text(encoding="utf-8") if path.exists() else ""
    if old and not old.endswith("\n"):
        old += "\n"
    new = old + ("\n" if old else "") + block
    tomllib.loads(new)  # the result is read before it is written
    config.write_file(path, new, 0o644)
    return path, new_id, block


def _run(args: argparse.Namespace, spec: RegenSpec) -> int:
    path, new_id, block = append(
        args.dir, args.clause, args.text, args.id, dry_run=args.dry_run
    )
    if args.dry_run:
        print_exact(block)
        return 0
    print(f"appended the deviation {new_id} to {path}")
    print(
        f"next: commit {path} with the archive of the study, or, after the commit of "
        f'the machine part, alone: git add {path} && git commit -m "study: a deviation"'
    )
    return 0


@position(22)
def register(sub: argparse._SubParsersAction) -> None:
    """Add the ``add-deviation`` command."""
    command = add_command(
        sub,
        "add-deviation",
        _run,
        help="append one deviation from the protocol to deviations.toml of a study",
        description="Append one [[deviation]] block to DIR/deviations.toml: an id, the "
        "number of the clause and what happened. An earlier block stays as it is, and a "
        "block that repeats the clause and the text of an earlier one is refused. "
        "babregen report does not read the file.",
    )
    command.add_argument("dir", type=Path, metavar="DIR", help="the study directory")
    command.add_argument(
        "--clause",
        type=int,
        required=True,
        metavar="N",
        help="the number of the clause of the protocol record that the deviation concerns",
    )
    command.add_argument(
        "--text",
        required=True,
        metavar="TEXT",
        help="what the clause says, what happened, and when",
    )
    command.add_argument(
        "--id",
        default=None,
        metavar="ID",
        help="the id of the block (default: D<k>, where k counts the blocks of the file)",
    )
    command.add_argument(
        "--dry-run",
        action="store_true",
        help="print the block that would be appended and write nothing",
    )
