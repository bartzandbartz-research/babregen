# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of the chart of the runs (`babregen.chart`)."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET

import pytest

from babregen.chart import figure, short_name

pytestmark = pytest.mark.regen


def arm(model: str, *outcomes: bool | None, unit: str = "pkg.calc") -> dict:
    seeds = [{"seed": k, "outcome": o} for k, o in enumerate(outcomes, 1)]
    failed = sum(o is False for o in outcomes)
    return {
        "unit": unit,
        "bundle": "full",
        "model": model,
        "seeds": seeds,
        "runs": sum(o is not None for o in outcomes),
        "failed": failed,
        "rate": 0.5,
        "low": 0.1,
        "high": 0.9,
    }


def places(svg: str, kind: str) -> list[tuple[float, float]]:
    found = re.findall(rf'<rect class="{kind}" x="([\d.]+)" y="([\d.]+)"', svg)
    return [(float(x), float(y)) for x, y in found]


def test_a_column_is_a_seed_and_a_mark_says_where_two_rows_differ():
    svg = figure([arm("a", True, True), arm("b", True, False)], alone=True)
    ET.fromstring(svg)  # a file that opens
    ok, bad = places(svg, "ok"), places(svg, "bad")
    (failed,) = bad[:1]
    assert failed[0] == ok[1][0] > ok[0][0]  # seed 2 stands below seed 2
    assert svg.count('class="differ"') == 1 and "triangle" in svg
    assert "0 of 2 failed" in svg and "1 of 2 failed" in svg
    assert svg.count(">0 %</text>") == svg.count(">100 %</text>") == 1  # one scale
    same = figure([arm("a", True), arm("b", True)])
    assert 'class="differ"' not in same and "<style>" not in same
    # the two ends of the range stand in numbers beside the line, and the text names them
    assert svg.count(">10 % to 90 %</text>") == 2
    assert "between the two numbers beside it" in svg and "true share" not in svg


def test_a_model_stands_on_a_line_of_its_own_below_its_unit():
    long = "a-model-with-a-very-long-name-2512"
    svg = figure([arm(long, True, True), arm("b", True, False)])
    (unit_y,) = set(re.findall(r'<text x="8" y="(\d+)"[^>]*>calc</text>', svg)[:1])
    (model_y,) = re.findall(rf'<text x="16" y="(\d+)"[^>]*>{long}</text>', svg)
    assert int(model_y) == int(unit_y) + 16 and f"calc ({long})" not in svg
    # so a long name of a model does not make the chart wider
    width = lambda s: int(re.search(r'width="(\d+)"', s).group(1))
    assert width(svg) == width(figure([arm("a", True, True), arm("b", True, False)]))
    assert ">b</text>" not in figure([arm("", True)])  # one model alone is not named


def test_a_legend_stands_only_beside_two_kinds_of_runs():
    assert ">accepted</text>" not in figure([arm("", True, True)])
    two = figure([arm("", True, False, None)])
    for name in ("accepted", "failed", "left out"):
        assert f">{name}</text>" in two


def test_text_has_the_colour_of_text_and_is_escaped():
    svg = figure([arm("<m>", True, False)], alone=True)
    assert "&lt;m&gt;" in svg and "<m>" not in svg
    assert not re.search(r"<text[^>]*(class|fill)=", svg)
    assert (
        short_name("p.core.calc", "contract", "m") == "core.calc (contract bundle, m)"
    )


def test_the_arm_of_the_records_before_is_named_so():
    assert short_name("pkg.core.calc", "before") == "core.calc (records before)"
    # in a study that also rebuilds from the records before, the full bundle is named
    assert short_name("pkg.core.calc", both=True) == "core.calc (records now)"
    assert short_name("pkg.core.calc", "before", both=True).endswith("(records before)")
