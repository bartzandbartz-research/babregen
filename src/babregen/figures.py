# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Charts as SVG and as PDF, written with the standard library.

A `Chart` holds categories on the horizontal axis and one `Series` of counts for each
shade; the counts of a category are stacked. A `Grid` holds one mark for each cell of a
table of rows and columns, a `Strip` one tick for each value of a row on a common axis,
and a `Spans` one bar from a start to an end for each row. `chart_svg` and `chart_pdf`
draw the same marks at the same places: both come from one layout, so a figure of a
paper (PDF) and the figure of a page (SVG) cannot differ. The fills are greys with a
black edge. A bar carries its number, and the state of a mark of a grid is told by its
shape, so a figure reads without colour.

The PDF is one page of the size of the chart with the standard font Helvetica, which
every PDF reader has: no font is embedded and no file is read. The text is limited to
Latin-1; another character is drawn as ``?``. Both functions are deterministic: the same
chart gives the same bytes.
"""

from __future__ import annotations

from dataclasses import dataclass
from xml.sax.saxutils import escape

__all__ = [
    "Chart",
    "Figure",
    "Grid",
    "Series",
    "Spans",
    "Strip",
    "chart_pdf",
    "chart_svg",
]

WIDTH, HEIGHT = 480.0, 300.0
_LEFT, _RIGHT, _TOP, _BOTTOM = 52.0, 14.0, 46.0, 74.0
_FILLS = ("#3a3a3a", "#9a9a9a", "#dcdcdc", "#ffffff", "#6a6a6a", "#bdbdbd")
# Advance widths of Helvetica for the characters 32 to 126, in 1/1000 of the font size.
_WIDTHS = (
    278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278,
    556, 556, 556, 556, 556, 556, 556, 556, 556, 556, 278, 278, 584, 584, 584, 556,
    1015, 667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833, 722, 778,
    667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 278, 278, 278, 469, 556,
    333, 556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556,
    556, 556, 333, 500, 278, 556, 500, 722, 500, 500, 500, 334, 260, 334, 584,
)  # fmt: skip


@dataclass(frozen=True)
class Series:
    """The counts of one shade of a chart, one for each category.

    Attributes:
        name (str): The entry of the legend.
        values (tuple[int, ...]): One count for each category of the chart, not negative.

    Examples:
        ```{python}
        from babregen.figures import Series

        print(Series("accepted", (4, 5)))
        ```
    """

    name: str
    values: tuple[int, ...]


@dataclass(frozen=True)
class Chart:
    """A bar chart of counts: categories, and series that are stacked in each category.

    Attributes:
        title (str): The line above the chart.
        x_label (str): The label of the horizontal axis.
        y_label (str): The label of the vertical axis.
        categories (tuple[str, ...]): The names below the bars. A name with a space that
            is wider than its bar is broken into two lines.
        series (tuple[Series, ...]): The series from the bottom of a bar to its top.

    Examples:
        ```{python}
        from babregen.figures import Chart, Series

        chart = Chart("Runs", "unit", "runs", ("fibonacci", "primes"),
                      (Series("accepted", (4, 5)), Series("rejected", (2, 0))))
        print(chart.categories, [s.name for s in chart.series])
        ```
    """

    title: str
    x_label: str
    y_label: str
    categories: tuple[str, ...]
    series: tuple[Series, ...]


@dataclass(frozen=True)
class Grid:
    """A table of marks: one cell for each row and column, with the states of the cell.

    The shape of a mark tells its state, by the place of the state in `states`: the
    first is a dark square, the second a grey square, the third a white square with a
    cross, the fourth a white square with a bar, and a later one an empty white square.
    A cell with several states shows one mark for each, from the top. A cell without a
    state stays empty. The legend names the states that occur and no other.

    Attributes:
        title (str): The line above the grid.
        x_label (str): The label below the names of the columns.
        rows (tuple[str, ...]): The names of the rows, at the left.
        columns (tuple[str, ...]): The names of the columns, below the grid.
        states (tuple[str, ...]): The names of the states, at most five.
        cells (tuple[tuple[tuple[str, ...], ...], ...]): For each row and each column
            the states of the cell, each a name of `states`.

    Examples:
        ```{python}
        from babregen.figures import Grid

        grid = Grid("Runs", "seed", ("fibonacci",), ("1", "2"),
                    ("accepted", "rejected"), ((("accepted",), ("rejected",)),))
        print(grid.rows, grid.columns, grid.cells[0][1])
        ```
    """

    title: str
    x_label: str
    rows: tuple[str, ...]
    columns: tuple[str, ...]
    states: tuple[str, ...]
    cells: tuple[tuple[tuple[str, ...], ...], ...]


@dataclass(frozen=True)
class Strip:
    """Values on one axis: a row of ticks for each name, one tick for each value.

    The axis starts at zero. Behind the ticks of a row stand the number of its values
    and their median.

    Attributes:
        title (str): The line above the strips.
        x_label (str): The label of the axis.
        rows (tuple[str, ...]): The names of the rows.
        values (tuple[tuple[float, ...], ...]): The values of each row, not negative.

    Examples:
        ```{python}
        from babregen.figures import Strip

        strip = Strip("Seconds of a run", "seconds", ("primes",), ((25.8, 32.7, 22.4),))
        print(strip.rows, len(strip.values[0]))
        ```
    """

    title: str
    x_label: str
    rows: tuple[str, ...]
    values: tuple[tuple[float, ...], ...]


@dataclass(frozen=True)
class Spans:
    """Intervals on one axis: for each name one bar from its start to its end.

    Attributes:
        title (str): The line above the bars.
        x_label (str): The label of the axis.
        rows (tuple[str, ...]): The names of the rows.
        spans (tuple[tuple[float, float], ...]): The start and the end of each row, in
            the unit of the axis, not negative, the end not before the start.
        notes (tuple[str, ...]): The text behind each bar, or ``()`` for none.

    Examples:
        ```{python}
        from babregen.figures import Spans

        spans = Spans("Stages", "minutes", ("controls", "runs"),
                      ((0.0, 0.1), (1.9, 20.3)), ("5 s", "18.4 min"))
        print(spans.rows, spans.spans[1])
        ```
    """

    title: str
    x_label: str
    rows: tuple[str, ...]
    spans: tuple[tuple[float, float], ...]
    notes: tuple[str, ...] = ()


Figure = Chart | Grid | Strip | Spans
"""A figure that `chart_svg` and `chart_pdf` draw."""


@dataclass(frozen=True)
class _Rect:
    x: float
    y: float
    w: float
    h: float
    fill: str


@dataclass(frozen=True)
class _Line:
    x1: float
    y1: float
    x2: float
    y2: float
    grey: str


@dataclass(frozen=True)
class _Text:
    x: float
    y: float
    text: str
    size: float
    anchor: str = "middle"  # start, middle or end
    fill: str = "#000000"
    turned: bool = False  # read from the bottom to the top


def _latin(text: str) -> str:
    return text.encode("latin-1", "replace").decode("latin-1")


def _width(text: str, size: float) -> float:
    """The width of `text` in Helvetica of `size`, as both writers place it."""
    units = sum(_WIDTHS[ord(c) - 32] if 32 <= ord(c) <= 126 else 556 for c in text)
    return units * size / 1000.0


def _step(top: int) -> int:
    """A step of 1, 2 or 5 times a power of ten that gives at most six ticks."""
    step = 1
    while True:
        for factor in (1, 2, 5):
            if top / (step * factor) <= 6:
                return step * factor
        step *= 10


def _lines(name: str, room: float, size: float) -> list[str]:
    """`name` as one line, or as two lines broken at the space nearest to its middle."""
    if _width(name, size) <= room or " " not in name:
        return [name]
    cuts = [i for i, c in enumerate(name) if c == " "]
    cut = min(cuts, key=lambda i: abs(i - len(name) / 2))
    return [name[:cut], name[cut + 1 :]]


_Mark = _Rect | _Line | _Text
_ROW = 22.0  # the height of a row of a grid, of a strip and of spans


def _left(rows: tuple[str, ...]) -> float:
    """The width of the margin that holds the names of the rows."""
    return max([_LEFT, *(_width(_latin(r), 9.0) + 16.0 for r in rows)])


def _axis(
    marks: list[_Mark], x0: float, x1: float, y0: float, y1: float, top: float
) -> float:
    """Draw a horizontal axis from zero to at least `top`; return the points of one unit."""
    whole = max(int(-(-top // 1)), 1)
    step = _step(whole)
    whole = -(-whole // step) * step
    scale = (x1 - x0) / whole
    for tick in range(0, whole + 1, step):
        x = x0 + tick * scale
        if tick:
            marks.append(_Line(x, y0, x, y1, "#d0d0d0"))
        marks.append(_Text(x, y0 + 12.0, str(tick), 9.0))
    marks.append(_Line(x0, y0, x1, y0, "#000000"))
    return scale


def _grid_marks(grid: Grid) -> tuple[list[_Mark], float]:
    if len(grid.states) > 5:
        raise ValueError(f"a grid has at most five states, not {len(grid.states)}")
    if len(grid.cells) != len(grid.rows) or any(
        len(row) != len(grid.columns) for row in grid.cells
    ):
        raise ValueError("the cells of a grid do not match its rows and columns")
    for row in grid.cells:
        for cell in row:
            for state in cell:
                if state not in grid.states:
                    raise ValueError(f"{state!r} is no state of the grid")
    marks: list[_Mark] = [_Text(WIDTH / 2, 18.0, grid.title, 12.0)]
    x0 = _left(grid.rows)
    pitch = min(20.0, (WIDTH - _RIGHT - x0) / max(len(grid.columns), 1))
    side = min(pitch - 4.0, 13.0)
    y = _TOP - 8.0
    used: list[str] = []
    for name, row in zip(grid.rows, grid.cells, strict=True):
        deep = max([len(cell) for cell in row] + [1])
        height = max(_ROW, deep * (side + 3.0) + 6.0)
        marks.append(_Text(x0 - 8.0, y + height / 2 + 3.0, name, 9.0, "end"))
        for j, cell in enumerate(row):
            cx = x0 + pitch * (j + 0.5)
            top = y + (height - len(cell) * (side + 3.0) + 3.0) / 2
            for k, state in enumerate(cell):
                marks += _shape(
                    grid.states.index(state),
                    cx - side / 2,
                    top + k * (side + 3.0),
                    side,
                )
                if state not in used:
                    used.append(state)
        y += height
    marks.append(_Line(x0, y + 2.0, x0 + pitch * len(grid.columns), y + 2.0, "#000000"))
    for j, name in enumerate(grid.columns):
        marks.append(_Text(x0 + pitch * (j + 0.5), y + 14.0, name, 8.0))
    marks.append(
        _Text(x0 + pitch * len(grid.columns) / 2, y + 30.0, grid.x_label, 10.0)
    )
    if not used:
        marks.append(_Text(WIDTH / 2, (_TOP + y) / 2, "no data", 11.0))
    x, y = x0, y + 44.0
    for state in grid.states:
        if state not in used:
            continue
        wide = 14.0 + _width(_latin(state), 9.0) + 16.0
        if x + wide > WIDTH - 4.0 and x > x0:
            x, y = x0, y + 16.0
        marks += _shape(grid.states.index(state), x, y, 10.0)
        marks.append(_Text(x + 14.0, y + 8.5, state, 9.0, "start"))
        x += wide
    return marks, y + 22.0


def _shape(index: int, x: float, y: float, side: float) -> list[_Mark]:
    """The mark of the state number `index` in a square at `(x, y)`."""
    if index == 0:
        return [_Rect(x, y, side, side, "#3a3a3a")]
    if index == 1:
        return [_Rect(x, y, side, side, "#bdbdbd")]
    box: list[_Mark] = [_Rect(x, y, side, side, "#ffffff")]
    if index == 2:
        box += [
            _Line(x, y, x + side, y + side, "#000000"),
            _Line(x, y + side, x + side, y, "#000000"),
        ]
    elif index == 3:
        box.append(_Rect(x + 2.0, y + side / 2 - 1.5, side - 4.0, 3.0, "#000000"))
    elif index == 4:
        return [
            _Rect(x, y, side, side, "#3a3a3a"),
            _Rect(x + 2.0, y + side / 2 - 1.5, side - 4.0, 3.0, "#ffffff"),
        ]
    return box


def _median(values: tuple[float, ...]) -> float:
    ordered = sorted(values)
    half = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[half]
    return (ordered[half - 1] + ordered[half]) / 2


def _strip_marks(strip: Strip) -> tuple[list[_Mark], float]:
    if len(strip.values) != len(strip.rows):
        raise ValueError("the values of a strip do not match its rows")
    if any(v < 0 for row in strip.values for v in row):
        raise ValueError("a strip has a negative value")
    marks: list[_Mark] = [_Text(WIDTH / 2, 18.0, strip.title, 12.0)]
    x0, x1 = _left(strip.rows), WIDTH - 118.0
    y1 = _TOP - 8.0
    y0 = y1 + _ROW * max(len(strip.rows), 1) + 4.0
    top = max([v for row in strip.values for v in row] + [1.0])
    scale = _axis(marks, x0, x1, y0, y1, top)
    marks.append(_Text((x0 + x1) / 2, y0 + 28.0, strip.x_label, 10.0))
    if not any(strip.values):
        marks.append(_Text((x0 + x1) / 2, (y0 + y1) / 2, "no data", 11.0))
    for i, (name, row) in enumerate(zip(strip.rows, strip.values, strict=True)):
        y = y1 + _ROW * (i + 0.5) + 2.0
        marks.append(_Text(x0 - 8.0, y + 3.0, name, 9.0, "end"))
        for value in row:
            x = x0 + value * scale
            marks.append(_Line(x, y - 6.0, x, y + 6.0, "#000000"))
        if row:
            x = x0 + _median(row) * scale
            marks.append(_Rect(x - 2.0, y - 9.0, 4.0, 18.0, "#9a9a9a"))
            note = f"n = {len(row)}, median {_median(row):.1f}"
            marks.append(_Text(x1 + 8.0, y + 3.0, note, 9.0, "start"))
    return marks, y0 + 40.0


def _spans_marks(spans: Spans) -> tuple[list[_Mark], float]:
    if len(spans.spans) != len(spans.rows) or (
        spans.notes and len(spans.notes) != len(spans.rows)
    ):
        raise ValueError("the spans and the notes do not match the rows")
    if any(a < 0 or b < a for a, b in spans.spans):
        raise ValueError("a span starts below zero or ends before its start")
    marks: list[_Mark] = [_Text(WIDTH / 2, 18.0, spans.title, 12.0)]
    wide = max([_width(_latin(n), 9.0) for n in spans.notes] + [0.0])
    x0, x1 = _left(spans.rows), WIDTH - _RIGHT - (wide + 8.0 if wide else 0.0)
    y1 = _TOP - 8.0
    y0 = y1 + _ROW * max(len(spans.rows), 1) + 4.0
    top = max([b for _, b in spans.spans] + [1.0])
    scale = _axis(marks, x0, x1, y0, y1, top)
    marks.append(_Text((x0 + x1) / 2, y0 + 28.0, spans.x_label, 10.0))
    if not spans.rows:
        marks.append(_Text((x0 + x1) / 2, (y0 + y1) / 2, "no data", 11.0))
    for i, (name, (start, end)) in enumerate(zip(spans.rows, spans.spans, strict=True)):
        y = y1 + _ROW * (i + 0.5) + 2.0
        marks.append(_Text(x0 - 8.0, y + 3.0, name, 9.0, "end"))
        width = max((end - start) * scale, 2.0)
        marks.append(_Rect(x0 + start * scale, y - 6.0, width, 12.0, "#9a9a9a"))
        if spans.notes:
            marks.append(
                _Text(
                    x0 + start * scale + width + 5.0,
                    y + 3.0,
                    spans.notes[i],
                    9.0,
                    "start",
                )
            )
    return marks, y0 + 40.0


def _marks(figure: Figure) -> tuple[list[_Mark], float]:
    """Every mark of `figure` and the height of the figure."""
    if isinstance(figure, Grid):
        return _grid_marks(figure)
    if isinstance(figure, Strip):
        return _strip_marks(figure)
    if isinstance(figure, Spans):
        return _spans_marks(figure)
    return _layout(figure), HEIGHT


def _layout(chart: Chart) -> list[_Rect | _Line | _Text]:
    """Every mark of `chart` in the coordinates of SVG: the origin is the top left."""
    for series in chart.series:
        if len(series.values) != len(chart.categories):
            raise ValueError(
                f"series {series.name!r} has {len(series.values)} values for "
                f"{len(chart.categories)} categories"
            )
        if any(v < 0 for v in series.values):
            raise ValueError(f"series {series.name!r} has a negative count")
    marks: list[_Rect | _Line | _Text] = [
        _Text(WIDTH / 2, 18.0, chart.title, 12.0),
    ]
    x0, x1, y0, y1 = _LEFT, WIDTH - _RIGHT, HEIGHT - _BOTTOM, _TOP
    totals = [
        sum(s.values[i] for s in chart.series) for i in range(len(chart.categories))
    ]
    top = max([*totals, 1])
    step = _step(top)
    top = -(-top // step) * step
    scale = (y0 - y1) / top
    for tick in range(0, top + 1, step):
        y = y0 - tick * scale
        if tick:
            marks.append(_Line(x0, y, x1, y, "#d0d0d0"))
        marks.append(_Text(x0 - 6.0, y + 3.0, str(tick), 9.0, "end"))
    marks.append(_Line(x0, y0, x1, y0, "#000000"))
    marks.append(_Line(x0, y0, x0, y1, "#000000"))
    marks.append(_Text(14.0, (y0 + y1) / 2, chart.y_label, 10.0, turned=True))
    marks.append(_Text((x0 + x1) / 2, y0 + 38.0, chart.x_label, 10.0))
    if not chart.categories or not any(totals):
        marks.append(_Text((x0 + x1) / 2, (y0 + y1) / 2, "no data", 11.0))
    slot = (x1 - x0) / max(len(chart.categories), 1)
    bar = min(slot * 0.6, 70.0)
    for i, name in enumerate(chart.categories):
        centre = x0 + slot * (i + 0.5)
        y = y0
        for j, series in enumerate(chart.series):
            value = series.values[i]
            if not value:
                continue
            height = value * scale
            y -= height
            fill = _FILLS[j % len(_FILLS)]
            marks.append(_Rect(centre - bar / 2, y, bar, height, fill))
            if height >= 12.0 and len(chart.series) > 1:
                ink = "#ffffff" if fill in ("#3a3a3a", "#6a6a6a") else "#000000"
                marks.append(
                    _Text(centre, y + height / 2 + 3.0, str(value), 9.0, fill=ink)
                )
        if totals[i]:
            marks.append(_Text(centre, y - 4.0, str(totals[i]), 9.0))
        for k, line in enumerate(_lines(name, slot - 4.0, 9.0)):
            marks.append(_Text(centre, y0 + 13.0 + 10.0 * k, line, 9.0))
    x = x0
    for j, series in enumerate(chart.series):
        marks.append(_Rect(x, HEIGHT - 22.0, 10.0, 10.0, _FILLS[j % len(_FILLS)]))
        marks.append(_Text(x + 14.0, HEIGHT - 13.5, series.name, 9.0, "start"))
        x += 14.0 + _width(series.name, 9.0) + 16.0
    return marks


def _number(value: float) -> str:
    return f"{value:.2f}".rstrip("0").rstrip(".")


def chart_svg(chart: Figure) -> str:
    """Draw `chart` as one SVG element.

    The element has a ``viewBox`` and a fixed size in points, a ``<title>`` with the title
    of the chart, and no script, no style sheet and no reference to another file. It can
    be saved as a file or put into an HTML page as it is.

    Args:
        chart: The chart.

    Returns:
        str: The SVG text, ending with a line break.

    Raises:
        ValueError: If a series has another number of values than the chart has
            categories, or a negative count.

    Examples:
        ```{python}
        from babregen.figures import Chart, Series, chart_svg

        chart = Chart("Runs", "unit", "runs", ("fibonacci", "primes"),
                      (Series("accepted", (4, 5)), Series("rejected", (2, 0))))
        svg = chart_svg(chart)
        print(svg.splitlines()[0][:60])
        print(svg.count("<rect"), "rectangles")
        ```
    """
    n = _number
    marks, height = _marks(chart)
    out = [
        (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{n(WIDTH)}pt" '
            f'height="{n(height)}pt" viewBox="0 0 {n(WIDTH)} {n(height)}" role="img" '
            'font-family="Helvetica, Arial, sans-serif">'
        ),
        f"<title>{escape(chart.title)}</title>",
        f'<rect width="{n(WIDTH)}" height="{n(height)}" fill="#ffffff"/>',
    ]
    for mark in marks:
        if isinstance(mark, _Rect):
            out.append(
                f'<rect x="{n(mark.x)}" y="{n(mark.y)}" width="{n(mark.w)}" '
                f'height="{n(mark.h)}" fill="{mark.fill}" stroke="#000000" '
                'stroke-width="0.6"/>'
            )
        elif isinstance(mark, _Line):
            out.append(
                f'<line x1="{n(mark.x1)}" y1="{n(mark.y1)}" x2="{n(mark.x2)}" '
                f'y2="{n(mark.y2)}" stroke="{mark.grey}" stroke-width="0.6"/>'
            )
        else:
            turn = (
                f' transform="rotate(-90 {n(mark.x)} {n(mark.y)})"'
                if mark.turned
                else ""
            )
            out.append(
                f'<text x="{n(mark.x)}" y="{n(mark.y)}" font-size="{n(mark.size)}" '
                f'text-anchor="{mark.anchor}" fill="{mark.fill}"{turn}>'
                f"{escape(_latin(mark.text))}</text>"
            )
    out.append("</svg>")
    return "\n".join(out) + "\n"


def _rgb(colour: str) -> str:
    return " ".join(_number(int(colour[i : i + 2], 16) / 255) for i in (1, 3, 5))


def _pdf_text(mark: _Text, height: float) -> str:
    text = _latin(mark.text)
    shift = {"start": 0.0, "middle": 0.5, "end": 1.0}[mark.anchor] * _width(
        text, mark.size
    )
    quoted = "".join(
        "\\" + c if c in "\\()" else c if 32 <= ord(c) <= 126 else f"\\{ord(c):03o}"
        for c in text
    )
    n, y = _number, height - mark.y
    if mark.turned:
        matrix = f"0 1 -1 0 {n(mark.x)} {n(y - shift)} Tm"
    else:
        matrix = f"1 0 0 1 {n(mark.x - shift)} {n(y)} Tm"
    return f"BT /F1 {n(mark.size)} Tf {_rgb(mark.fill)} rg {matrix} ({quoted}) Tj ET"


def chart_pdf(chart: Figure) -> bytes:
    """Draw `chart` as a PDF file of one page, for a figure of a paper.

    The page has the size of the chart: 480 points wide, and 300 points high for a bar
    chart. A grid, a strip and spans are as high as their rows need. The marks are vectors and the
    text is text in the standard font Helvetica, so the figure scales without loss. The
    file holds no date and no identifier: the same chart gives the same bytes.

    Args:
        chart: The chart.

    Returns:
        bytes: The PDF file.

    Raises:
        ValueError: If a series has another number of values than the chart has
            categories, or a negative count.

    Examples:
        ```{python}
        from babregen.figures import Chart, Series, chart_pdf

        chart = Chart("Runs", "unit", "runs", ("fibonacci", "primes"),
                      (Series("accepted", (4, 5)), Series("rejected", (2, 0))))
        pdf = chart_pdf(chart)
        print(pdf[:8], pdf.rstrip().endswith(b"%%EOF"), pdf == chart_pdf(chart))
        ```
    """
    n = _number
    ops = ["0.6 w"]
    marks, height = _marks(chart)
    for mark in marks:
        if isinstance(mark, _Rect):
            ops.append(
                f"{_rgb(mark.fill)} rg 0 0 0 RG {n(mark.x)} "
                f"{n(height - mark.y - mark.h)} {n(mark.w)} {n(mark.h)} re B"
            )
        elif isinstance(mark, _Line):
            ops.append(
                f"{_rgb(mark.grey)} RG {n(mark.x1)} {n(height - mark.y1)} m "
                f"{n(mark.x2)} {n(height - mark.y2)} l S"
            )
        else:
            ops.append(_pdf_text(mark, height))
    stream = "\n".join(ops).encode("latin-1")
    title = "".join(
        "\\" + c if c in "\\()" else c if 32 <= ord(c) <= 126 else "?"
        for c in chart.title
    )
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        (
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {n(WIDTH)} {n(height)}] "
            "/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>"
        ).encode(),
        (
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica "
            b"/Encoding /WinAnsiEncoding >>"
        ),
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
        f"<< /Title ({title}) /Producer (babregen) >>".encode(),
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    for offset in offsets:
        out += b"%010d 00000 n \n" % offset
    out += (
        b"trailer\n<< /Size %d /Root 1 0 R /Info 6 0 R >>\nstartxref\n%d\n%%%%EOF\n"
        % (len(objects) + 1, xref)
    )
    return bytes(out)
