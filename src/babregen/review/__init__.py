# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The engine behind the two human steps: offline pages and the files they produce.

Two things in a regeneration study are done by a person: coding the reason a run was
rejected, and rating a surviving mutant (the gate). Both work the same way. A command
builds one self-contained HTML page from checked inputs, the person answers in a
browser, downloads a file, and the command takes the file in. This package holds what
both share and nothing specific to either:

- `formats`: the file formats of every step, one table, a strict `load` and a
  byte-stable `dump`;
- `vocab`: the closed vocabularies (categories, verdicts, confidence);
- `runs`: reading a run directory;
- `page`: the page engine, `build_page`.

The public names of the package are `build_page`, `load`, `dump` and `KINDS`.
"""

from __future__ import annotations

from babregen.review.formats import KINDS, dump, load
from babregen.review.page import build_page

__all__ = ["KINDS", "build_page", "dump", "load"]
