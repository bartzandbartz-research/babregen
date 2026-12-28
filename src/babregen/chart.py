# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The runs of a study as SVG: one square for each run, and the share of failing rebuilds.

`row` draws the runs of one arm, as the page shows them while a study runs. `figure` draws
all arms of a study in one picture, in which a column is a seed: the chart of the account
(`babregen.account`), as a file and on the page. Text takes the colour of the text around
it and never that of a mark. The module draws and nothing else: it reads no file and
imports nothing of babregen.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from html import escape

__all__ = ["figure", "row", "short_name"]

# The width of a square with its gap, the height of a row, and the line of the share.
_STEP, _LINE, _SCALE = 18, 24, 160

# The styles of a picture that stands alone. The page has its own, of the same classes.
_STYLE = (
    "<style>svg{fill:#1a1a1a;font:13px system-ui,sans-serif}.back{fill:#fff}"
    ".ok{fill:#1f5fbf}.bad,.out{fill:none;stroke:#1a1a1a;stroke-width:1.5}"
    ".out{stroke:#c9c9c4}.cross,.scale{fill:none;stroke:#1a1a1a;stroke-width:1.5}"
    ".scale{stroke:#c9c9c4}.interval{fill:none;stroke:#1f5fbf;stroke-width:4}</style>"
)
_NAMES = {"ok": "accepted", "bad": "failed", "out": "left out"}


def short_name(
    unit: str, bundle: str = "full", model: str = "", both: bool = False
) -> str:
    """The name of an arm as a person reads it.

    Args:
        unit: The unit, with its package.
        bundle: The bundle; it is named if it is not the full one.
        model: The label of the model; empty in a study of one model.
        both: Whether the study also rebuilds from the records before; then the full
            bundle is named too, as the records now.

    Returns:
        str: The unit without the package, with what tells the arm from others.

    Examples:
        ```{python}
        from babregen.chart import short_name

        print(short_name("pkg.core.calc", "contract", "m"))
        ```
    """
    name = unit.split(".", 1)[-1]
    now = "records now" if both else ""
    said = {"full": now, "before": "records before"}.get(bundle, f"{bundle} bundle")
    told = [said] if said else []
    told += [model] if model else []
    return f"{name} ({', '.join(told)})" if told else name


def _state(outcome: bool | None) -> str:
    return "out" if outcome is None else "ok" if outcome else "bad"


def _square(state: str, x: float, y: float) -> str:
    drawn = f'<rect class="{state}" x="{x:g}" y="{y:g}" width="14" height="14" rx="2"/>'
    if state == "bad":
        cross = f"M{x + 3:g} {y + 3:g}l8 8M{x + 11:g} {y + 3:g}l-8 8"
        drawn += f'<path class="cross" d="{cross}"></path>'
    return drawn


def _text(x: float, y: float, said: str, anchor: str = "start") -> str:
    return f'<text x="{x:g}" y="{y:g}" text-anchor="{anchor}">{escape(said)}</text>'


def _share(unit: Mapping, x: float, y: float, width: float) -> str:
    """The line from 0 to 1 with the range of the failure rate and the estimate."""
    low, rate, high = (x + width * unit[k] for k in ("low", "rate", "high"))
    return (
        f'<path class="scale" d="M{x:g} {y:g}h{width:g}M{x:g} {y - 4:g}v8'
        f'M{x + width:g} {y - 4:g}v8"/>'
        f'<path class="interval" d="M{low:.1f} {y:g}H{high:.1f}"/>'
        f'<circle class="rate" cx="{rate:.1f}" cy="{y:g}" r="4"/>'
    )


def _svg(width: float, height: float, said: str, drawn: Sequence[str]) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:g}" height="{height:g}" '
        f'viewBox="0 0 {width:g} {height:g}" role="img" aria-label="{escape(said)}">{"".join(drawn)}</svg>'
    )


def row(unit: Mapping, running: bool = False) -> str:
    """The runs of one arm in one line, with its failure rate once it has stopped.

    Args:
        unit: The entry of ``results.units`` of the state document.
        running: Whether a run of the arm is going on, which gets a dashed square.

    Returns:
        str: The SVG element, whose classes the page styles.

    Examples:
        ```{python}
        from babregen.chart import row

        unit = {"outcomes": [True, False], "stop": "open", "sentence": "1 of 2."}
        print(row(unit).count("<rect"))
        ```
    """
    states = [_state(o) for o in unit["outcomes"]] + ["now"] * running
    drawn = [_square(state, n * _STEP + 1, 1) for n, state in enumerate(states)]
    width = len(states) * _STEP + 2
    if unit["stop"] != "open" and unit["rate"] is not None:
        start = width + 16
        drawn.append(_share(unit, start, 8, 120))
        drawn.append(_text(start - 10, 12, "0") + _text(start + 124, 12, "1"))
        width = start + 134
    return _svg(width, 16, unit["sentence"], drawn)


def figure(units: Sequence[Mapping], *, alone: bool = False) -> str:
    """All arms of a study in one picture.

    One row is one arm and one column one seed, so that the runs that share a seed stand
    below each other. A mark below a column says that the arms of a unit differ there.
    All failure rates stand on one scale from 0 to 100 %.

    Args:
        units: The entries ``results.units`` of the state document, in the order of the
            plan; each with ``seeds``, a list of ``seed`` and ``outcome``.
        alone: Whether the picture is a file of its own, which holds its styles.

    Returns:
        str: The SVG element.

    Examples:
        ```{python}
        from babregen.chart import figure

        unit = {"unit": "p.calc", "bundle": "full", "model": "", "runs": 1, "failed": 0,
                "seeds": [{"seed": 1, "outcome": True}], "rate": None}
        print("0 of 1 failed" in figure([unit]))
        ```
    """
    seeds = sorted({run["seed"] for unit in units for run in unit["seeds"]}) or [1]
    groups: dict[str, list[Mapping]] = {}
    for unit in units:
        groups.setdefault(unit["unit"], []).append(unit)
    both = any(u["bundle"] == "before" for u in units)
    # the model stands on a line of its own below the unit, where no square is in its
    # way, so that the chart stays narrow
    names = [short_name(u["unit"], u["bundle"], "", both) for u in units]
    left = max((len(name) for name in names), default=0) * 7 + 16
    columns = {seed: left + n * _STEP for n, seed in enumerate(seeds)}
    counted = left + len(seeds) * _STEP + 12
    share = counted + 96
    width = max(share + _SCALE + 110, 540)

    drawn = [_text(8, 18, "seed"), _text(share, 18, "share of rebuilds that fail")]
    every = 1 if len(seeds) <= 15 else 5
    drawn += [
        _text(x + 7, 18, str(seed), "middle")
        for n, (seed, x) in enumerate(columns.items())
        if n % every == 0
    ]
    y, differs, states = 28.0, False, set()
    for arms in groups.values():
        for unit in arms:
            name = short_name(unit["unit"], unit["bundle"], "", both)
            drawn.append(_text(8, y + 12, name))
            for run in unit["seeds"]:
                states.add(state := _state(run["outcome"]))
                drawn.append(_square(state, columns[run["seed"]], y))
            said = f"{unit['failed']} of {unit['runs']} failed"
            drawn.append(_text(counted, y + 12, said))
            if unit["rate"] is not None:
                drawn.append(_share(unit, share, y + 7, _SCALE))
                ends = (round(100 * unit[key]) for key in ("low", "high"))
                drawn.append(
                    _text(share + _SCALE + 14, y + 12, "{} % to {} %".format(*ends))
                )
            if unit["model"]:
                drawn.append(_text(16, y + 28, unit["model"]))
                y += 16
            y += _LINE
        by_seed = [{r["seed"]: r["outcome"] for r in u["seeds"]} for u in arms]
        for seed, x in columns.items():
            if len({mine[seed] for mine in by_seed if mine.get(seed) is not None}) > 1:
                differs = True
                drawn.append(
                    f'<path class="differ" d="M{x + 7:g} {y - 6:g}l5 7h-10z"/>'
                )
        y += 8
    for part, label in ((0, "0 %"), (0.5, "50 %"), (1, "100 %")):
        drawn.append(_text(share + part * _SCALE, y + 10, label, "middle"))
    y += 32
    if len(states) > 1:
        x = 8.0
        for state in (s for s in _NAMES if s in states):
            drawn.append(_square(state, x, y - 12) + _text(x + 20, y, _NAMES[state]))
            x += 100
        y += 22
    said = [
        "Each square is one run of the model; a column is one seed.",
        "The dot is the share of these runs that failed. Over many more runs, the",
        "share could lie anywhere on the thick line, between the two numbers beside it.",
    ]
    if differs:
        said.append("A triangle marks a seed at which the rows of a unit differ.")
    for line in said:
        drawn.append(_text(8, y, line))
        y += 18
    if alone:
        drawn.insert(0, f'{_STYLE}<rect class="back" width="100%" height="100%"/>')
    return _svg(width, y, "The runs of the study", drawn)
