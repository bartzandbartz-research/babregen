# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""``babregen add KIND ...``: add one entry to the records.

The kinds are ``decision`` (a new decision record), ``intent`` and ``consumer`` (one block
in the record of a unit), ``deviation`` (one entry in ``deviations.toml`` of a study),
``evidence`` (a new evidence record: one observation about an intent item) and
``suggestion`` (a new suggestion record: one suggested intent item).
Each kind has its own options: ``babregen add KIND --help``.
"""

from __future__ import annotations

import argparse

from babregen.commands import (
    add_consumer,
    add_deviation,
    add_evidence,
    add_intent,
    add_suggestion,
    new_decision,
    position,
)

__all__ = ["register"]


@position(13)
def register(sub: argparse._SubParsersAction) -> None:
    """Add the ``add`` command with one sub-command for each kind."""
    command = sub.add_parser(
        "add",
        help="add one entry to the records: a decision, an intent item, a consumer, "
        "a deviation, an observation or a suggestion",
    )
    kinds = command.add_subparsers(dest="kind", required=True, metavar="KIND")
    for module in (
        new_decision,
        add_intent,
        add_consumer,
        add_deviation,
        add_evidence,
        add_suggestion,
    ):
        module.register_kind(kinds)
