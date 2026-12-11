# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Entry point of ``python -m babregen``.

An exception that no command expected is a crash: its traceback is printed and the exit
code is 70. Exit code 1 stays the answer of a command (findings, survivors, a rejected
candidate), so whoever starts a command this way, as the graphical interface of the
package babregen-slm does, never reads a traceback as a result.
"""

import sys
import traceback

from babregen.cli import main

CRASH_CODE = 70
"""The exit code after an exception that no command expected (``EX_SOFTWARE``)."""

if __name__ == "__main__":
    try:
        code = main()
    except Exception:  # noqa: BLE001 - a crash gets a code of its own
        traceback.print_exc()
        code = CRASH_CODE
    sys.exit(code)
