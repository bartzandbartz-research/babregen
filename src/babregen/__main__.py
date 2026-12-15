# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Entry point of ``python -m babregen``: `babregen.cli.run`, as the installed command.

An exception that no command expected is a crash: its traceback is printed and the exit
code is 70. Exit code 1 stays the answer of a command (findings, survivors, a rejected
candidate), so whoever starts a command this way, as the graphical interface of the
package babregen-slm does, never reads a traceback as a result.
"""

import sys

from babregen.cli import CRASH_CODE, run

__all__ = ["CRASH_CODE"]

if __name__ == "__main__":
    sys.exit(run())
