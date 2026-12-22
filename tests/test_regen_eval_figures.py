# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of the unit babregen.figures (regen/units/figures.toml)."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET

import pytest

from babregen.figures import Chart, Grid, Series, Spans, Strip, chart_pdf, chart_svg

pytestmark = pytest.mark.regen

CHART = Chart(
    "Runs by verdict",
    "unit",
    "runs",
    ("fibonacci", "primes"),
    (Series("accepted", (4, 6)), Series("rejected", (2, 0))),
)
SVG = "{http://www.w3.org/2000/svg}"


def test_the_svg_is_one_element_that_loads_nothing_and_holds_every_number():
    text = chart_svg(CHART)
    root = ET.fromstring(text)
    assert root.tag == SVG + "svg" and root.get("viewBox") == "0 0 480 300"
    assert root.find(SVG + "title").text == "Runs by verdict"
    assert not re.search(r"<script|<style|href=|url\(|<image", text)
    texts = [t.text for t in root.iter(SVG + "text")]
    for wanted in ("Runs by verdict", "unit", "runs", "fibonacci", "primes"):
        assert wanted in texts
    assert {"accepted", "rejected"} <= set(texts)
    # each number is a tick of the axis once; the marks are 4, 2 and 6, the totals 6 and 6
    assert [texts.count(n) for n in ("2", "4", "6")] == [2, 2, 4]


def test_the_bars_are_stacked_to_scale_and_a_zero_has_no_mark():
    root = ET.fromstring(chart_svg(CHART))
    rects = [r for r in root.iter(SVG + "rect") if r.get("stroke")]
    bars = [r for r in rects if float(r.get("width")) > 10.0]
    assert len(bars) == 3  # 4, 2 and 6; the 0 of primes draws nothing
    by_x: dict[str, list[float]] = {}
    for bar in bars:
        by_x.setdefault(bar.get("x"), []).append(float(bar.get("height")))
    heights = sorted(sum(h) for h in by_x.values())
    assert heights[0] == pytest.approx(heights[1])  # both bars count 6
    first = sorted(by_x.values(), key=len)[1]
    assert max(first) == pytest.approx(2 * min(first))  # 4 is twice 2


def test_the_fills_are_greys_with_an_edge_so_the_chart_reads_without_colour():
    root = ET.fromstring(chart_svg(CHART))
    fills = {r.get("fill") for r in root.iter(SVG + "rect")}
    for fill in fills:
        red, green, blue = fill[1:3], fill[3:5], fill[5:7]
        assert red == green == blue
    assert len(fills - {"#ffffff"}) >= 2


def test_the_pdf_is_one_page_with_the_same_text_and_no_date():
    pdf = chart_pdf(CHART)
    assert pdf.startswith(b"%PDF-1.4\n") and pdf.endswith(b"%%EOF\n")
    assert pdf.count(b"/Type /Page ") == 1 and b"/MediaBox [0 0 480 300]" in pdf
    assert b"/BaseFont /Helvetica" in pdf and b"/FontFile" not in pdf
    for wanted in (b"(Runs by verdict) Tj", b"(fibonacci) Tj", b"(accepted) Tj"):
        assert wanted in pdf
    assert pdf.count(b" re B") == 3 + 2  # three marks and two legend keys
    assert b"CreationDate" not in pdf and b"/ID" not in pdf
    # the cross-reference table points at the objects
    start = int(pdf.rsplit(b"startxref\n", 1)[1].split()[0])
    assert pdf[start : start + 4] == b"xref"
    for line in pdf[start:].splitlines()[3:9]:
        offset = int(line.split()[0])
        assert re.match(rb"\d+ 0 obj", pdf[offset : offset + 12])


def test_both_writers_are_deterministic_and_place_the_marks_alike():
    assert chart_svg(CHART) == chart_svg(CHART)
    assert chart_pdf(CHART) == chart_pdf(CHART)
    root = ET.fromstring(chart_svg(CHART))
    bars = [r for r in root.iter(SVG + "rect") if r.get("stroke")]
    pdf = chart_pdf(CHART).decode("latin-1")
    marks = re.findall(r"RG ([\d.]+) ([\d.]+) ([\d.]+) ([\d.]+) re B", pdf)
    assert len(marks) == len(bars)
    for bar, (x, y, width, height) in zip(bars, marks, strict=True):
        assert float(bar.get("x")) == pytest.approx(float(x), abs=0.01)
        assert float(bar.get("width")) == pytest.approx(float(width), abs=0.01)
        assert float(bar.get("height")) == pytest.approx(float(height), abs=0.01)
        # PDF counts from the bottom, SVG from the top
        top = 300 - float(y) - float(height)
        assert float(bar.get("y")) == pytest.approx(top, abs=0.02)


def test_an_empty_chart_says_no_data_and_a_wrong_series_is_refused():
    empty = Chart("Verdicts", "verdict", "survivors", ("gap", "output"), ())
    assert ">no data<" in chart_svg(empty) and b"(no data) Tj" in chart_pdf(empty)
    none = Chart("Verdicts", "verdict", "survivors", (), ())
    assert ">no data<" in chart_svg(none)
    with pytest.raises(ValueError, match="2 values for 1 categories"):
        chart_svg(Chart("t", "x", "y", ("a",), (Series("s", (1, 2)),)))
    with pytest.raises(ValueError, match="negative"):
        chart_pdf(Chart("t", "x", "y", ("a",), (Series("s", (-1,)),)))


def test_text_is_escaped_and_a_long_name_is_broken_at_a_space():
    chart = Chart(
        "a < b & (c)",
        "category",
        "runs",
        ("ambiguous knowledge", "x", "y", "z", "w"),
        (Series("é\\", (1, 1, 1, 1, 1)),),
    )
    text = chart_svg(chart)
    root = ET.fromstring(text)  # well-formed although the title holds < and &
    texts = [t.text for t in root.iter(SVG + "text")]
    assert "a < b & (c)" in texts
    assert "ambiguous" in texts and "knowledge" in texts
    pdf = chart_pdf(chart)
    assert b"(a < b & \\(c\\)) Tj" in pdf and b"(\\351\\\\) Tj" in pdf


# ------------------------------------------------------- grids, strips and spans

GRID = Grid(
    "Runs by unit and seed",
    "seed",
    ("fibonacci", "primes"),
    ("1", "2", "3"),
    ("first", "repair", "rejected", "aborted", "other"),
    (
        (("first", "first"), ("repair",), ()),
        (("rejected",), ("aborted",), ("other",)),
    ),
)
STRIP = Strip("Seconds", "seconds", ("fibonacci", "primes"), ((10.0, 30.0, 20.0), ()))
SPANS = Spans("Stages", "minutes", ("controls", "runs"), ((0.0, 0.5), (2.0, 20.0)), ("30 s", "18.0 min"))  # fmt: skip


def _rects(svg: str) -> list[tuple[float, float, float, float, str]]:
    found = re.findall(
        r'<rect x="([\d.]+)" y="([\d.]+)" width="([\d.]+)" height="([\d.]+)" '
        r'fill="(#[0-9a-f]+)"',
        svg,
    )
    return [
        (float(x), float(y), float(w), float(h), fill) for x, y, w, h, fill in found
    ]


def test_a_grid_tells_the_state_of_a_cell_by_the_shape_of_its_mark():
    svg = chart_svg(GRID)
    marks = [r for r in _rects(svg) if r[2] == r[3] and r[1] < 100]
    # one square for each state of each cell: 2 + 1 + 0 and 1 + 1 + 1
    assert len(marks) == 6
    fills = [fill for *_, fill in marks]
    assert fills == ["#3a3a3a", "#3a3a3a", "#bdbdbd", "#ffffff", "#ffffff", "#3a3a3a"]
    # the two marks of one cell stand in one column, one below the other
    assert marks[0][0] == marks[1][0] and marks[0][1] < marks[1][1]
    # a rejected mark is crossed by two lines, an aborted one holds a bar
    crossing = re.findall(r'<line [^>]*stroke="#000000"', svg)
    assert len(crossing) == 2 * 2 + 1  # the cell and the legend, and the base line
    # the legend names the states that occur, each once, and the names of the axes
    for word in (
        "first",
        "repair",
        "rejected",
        "aborted",
        "other",
        "fibonacci",
        "seed",
    ):
        assert svg.count(f">{word}</text>") == 1, word
    unused = Grid("G", "x", ("a",), ("1",), ("yes", "no"), ((("yes",),),))
    assert ">no</text>" not in chart_svg(unused)
    assert ">no data</text>" in chart_svg(
        Grid("G", "x", ("a",), ("1",), ("yes",), (((),),))
    )


def test_a_strip_draws_one_tick_for_each_value_and_names_the_median():
    svg = chart_svg(STRIP)
    ticks = re.findall(
        r'<line x1="([\d.]+)" y1="([\d.]+)" x2="([\d.]+)" y2="([\d.]+)" stroke="#000000"',
        svg,
    )
    upright = sorted(float(x1) for x1, y1, x2, y2 in ticks if x1 == x2)
    assert len(upright) == 3
    # the ticks are to scale: 20 lies in the middle of 10 and 30
    assert upright[1] - upright[0] == pytest.approx(upright[2] - upright[1], abs=0.05)
    assert ">n = 3, median 20.0</text>" in svg
    assert svg.count("median") == 1  # a row without a value has no note


def test_spans_draw_one_bar_from_the_start_to_the_end_of_each_row():
    svg = chart_svg(SPANS)
    bars = [r for r in _rects(svg) if r[4] == "#9a9a9a"]
    assert len(bars) == 2
    (x1, _, w1, _, _), (x2, _, w2, _, _) = bars
    # 0 to 0.5 and 2 to 20 on one axis: the second bar starts four widths of the first
    assert (x2 - x1) == pytest.approx(4 * w1, abs=0.1) and w2 == pytest.approx(
        36 * w1, abs=0.5
    )
    assert (
        ">30 s</text>" in svg
        and ">18.0 min</text>" in svg
        and ">controls</text>" in svg
    )


@pytest.mark.parametrize("figure", [GRID, STRIP, SPANS])
def test_the_new_figures_are_as_high_as_their_rows_in_both_files(figure):
    svg, pdf = chart_svg(figure), chart_pdf(figure)
    assert svg == chart_svg(figure) and pdf == chart_pdf(figure)
    height = re.search(r'viewBox="0 0 480 ([\d.]+)"', svg)[1]
    assert f"/MediaBox [0 0 480 {height}]".encode() in pdf
    assert float(height) < 300 and svg.count("<svg") == 1
    assert not re.search(r"<script|<style|href=|<image", svg)
    # every text of the SVG is text of the PDF
    for text in re.findall(r"<text [^>]*>([^<]+)</text>", svg):
        assert f"({text})".encode("latin-1") in pdf, text


@pytest.mark.parametrize(
    ("figure", "said"),
    [
        (Grid("G", "x", ("a",), ("1",), ("s",), ((("t",),),)), "'t' is no state"),
        (Grid("G", "x", ("a",), ("1", "2"), ("s",), ((("s",),),)), "do not match"),
        (Grid("G", "x", (), (), tuple("abcdef"), ()), "at most five states"),
        (Strip("S", "x", ("a",), ()), "do not match its rows"),
        (Strip("S", "x", ("a",), ((-1.0,),)), "negative value"),
        (Spans("T", "x", ("a",), ((2.0, 1.0),)), "ends before its start"),
        (Spans("T", "x", ("a",), ((0.0, 1.0),), ("x", "y")), "do not match the rows"),
    ],
)
def test_a_figure_whose_parts_do_not_fit_is_refused(figure, said):
    with pytest.raises(ValueError, match=said):
        chart_svg(figure)
