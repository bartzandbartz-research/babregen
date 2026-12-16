# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Tests of redraft.py and of the command ``babregen redraft``: the parser and the glue."""

from __future__ import annotations

import pytest

from babregen.cli import build_parser
from babregen.redraft import compare_draft, redraft_table


def test_the_arguments_of_the_command_have_their_defaults():
    args = build_parser().parse_args(["redraft"])
    assert (args.units, args.at, args.format) == ([], "HEAD", "text")
    assert args.needs_spec is False and callable(args.handler)


def test_units_a_commit_and_a_format_are_parsed():
    args = build_parser().parse_args(
        ["redraft", "core.calc", "main", "--at", "v1", "--format", "json"]
    )
    assert (args.units, args.at, args.format) == (["core.calc", "main"], "v1", "json")


def test_a_format_other_than_text_and_json_is_refused():
    with pytest.raises(SystemExit) as raised:
        build_parser().parse_args(["redraft", "--format", "yaml"])
    assert raised.value.code == 2


def test_a_comparison_of_equal_texts_has_a_table_row_without_a_detail_line():
    text = 'summary = "S."\npace = "fast"\npublic = ["f"]\n'
    row = compare_draft("pkg.m", text, text, [], "0" * 40)
    assert redraft_table([row]).splitlines()[2] == (
        "| pkg.m | same | same | 0 of 0 | 0 of 0 | 0 of 0 | 0 of 0 | 3 of 3 |"
    )
