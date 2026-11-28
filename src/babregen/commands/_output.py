# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""What the commands that print a text to be saved share: the text, byte for byte."""

from __future__ import annotations

import sys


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
