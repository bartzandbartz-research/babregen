# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""What the commands that print or save a text share: the text, byte for byte."""

from __future__ import annotations

import sys
from pathlib import Path

from babregen._tools import ConfigurationError


def print_exact(text: str) -> None:
    """Write `text` to standard output as UTF-8 bytes, without any translation of line ends.

    ``print`` goes through a text layer that turns ``\\n`` into the line ending of the
    platform, so a text that is to be saved (a ``--dry-run`` of a writer) would differ from
    what the real write creates. The bytes go to the binary layer when there is one.
    """
    stdout = sys.stdout
    buffer = getattr(stdout, "buffer", None)
    if buffer is None:
        stdout.write(text)
        return
    stdout.flush()
    buffer.write(text.encode("utf-8"))
    buffer.flush()


def write_file(path: Path, text: str) -> None:
    """Write `text` to `path` as UTF-8, creating the directories above the file.

    ``-o regen/schemas/unit.json`` names a file in a directory that a new repository does
    not have yet. A path that cannot be written (a directory, no permission) is a
    `ConfigurationError`, not a traceback.
    """
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    except OSError as exc:
        raise ConfigurationError(f"{path}: cannot write the file ({exc})") from exc
