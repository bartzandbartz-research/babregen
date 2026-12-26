# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of the rendered text of the page (`babregen.ui.markup`)."""

from __future__ import annotations

import re

import pytest

from babregen.ui.markup import finder, inline, number_links, rich

pytestmark = pytest.mark.regen


def test_a_name_is_found_only_inside_the_project(tmp_path):
    (tmp_path / "tests").mkdir()
    test = "tests/test_regen_eval_calc.py"
    (tmp_path / test).write_text(
        "def helper():\n    pass\n\n\ndef test_add():\n    pass\n"
    )
    find = finder(tmp_path)
    assert find("test_add") == find("test_add[2]") == f"{test}:5"
    assert find("test_regen_eval_calc.py:3") == f"{test}:3"
    assert find("test_nothing") == find("../secret.txt") == ""


def test_the_marks_of_a_text_are_rendered_and_names_are_links():
    find = {"test_add": "tests/t.py:5"}.get
    html = inline(
        "`w**2` is *half*, see CAL-1 and test_add.", find, ["CAL-1"], "an item"
    )
    assert "<code>w**2</code>" in html and "<em>half</em>" in html and "`" not in html
    assert '<span class="id" title="an item">CAL-1</span>' in html
    assert 'data-at="tests/t.py:5">test_add</a>' in html
    html = rich("## Head\n- one `a`\n- two\n\n```python\nx = `1`\n```")
    assert html.startswith("<h3>Head</h3><ul><li>one <code>a</code></li>")
    assert "<pre>x = `1`</pre>" in html


def test_the_line_numbers_of_an_answer_are_links_into_the_named_file():
    places = {"": "new.py", "original": "old.py", "records": "bundle.md"}
    cases = {
        "Rebuild lines 4 and 7 differ": ["new.py:4", "new.py:7"],
        "the original raises at lines 9\u201311": ["old.py:9", "old.py:11"],
        "PAR-2 (line 41) says so": ["bundle.md:41"],
        "at line 3": ["new.py:3"],
        "test line 218": [],
    }
    for said, expected in cases.items():
        html = number_links(said, places)
        assert re.findall(r'data-at="([^"]*)"', html) == expected, said
    assert number_links("records line 2", {"": "new.py"}) == "records line 2"
