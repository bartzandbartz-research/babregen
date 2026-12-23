# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""What a finished gate or coding says, as text: ``babregen gate report`` and ``coding report``.

The two human steps end with result files: ``rating.toml`` with ``verdicts.toml`` of a gate
or ``categories.toml`` of a coding. This module reads these files and prints what a
maintainer does next: the counts per unit, the answer for every survivor or run, how many
planted proposals were followed, and for each answer where a change is due and which
change. It reads the manifest, the seal and the result files only, never a file below
``sealed/``, and it writes nothing.

A report is no check. It trusts the files it reads; ``babregen gate check`` and
``babregen coding check`` verify the files against their hashes and their commits. The
tool acts on no answer: every change that a report names is a decision of the maintainer.
"""

from __future__ import annotations

import hashlib
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from babregen._tools import ConfigurationError
from babregen.review import _engine, vocab

__all__ = [
    "CATEGORY_ACTIONS",
    "CODING_PLANTED_ACTION",
    "CODING_UNKNOWN_ACTION",
    "PLACES",
    "PLANTED_ACTION",
    "SHOWN_AT_PLACE",
    "SHOWN_FOR_PATTERN",
    "UNKNOWN_ACTION",
    "UNKNOWN_SAYS",
    "VERDICT_ACTIONS",
    "Action",
    "coding_document",
    "coding_report",
    "gate_document",
    "gate_report",
]

PLACES = ("specification", "generator", "harness", "nowhere")
"""Where a change is due after an answer: in the specification (the records and the durable
evaluations), in the generator, in the harness (the driver or the judge), or nowhere."""


@dataclass(frozen=True)
class Action:
    """What follows from one answer of a human step.

    Attributes:
        place (str): Where a change is due, a word of `PLACES`.
        says (str): What the answer states about the specification.
        action (str): The change that the maintainer can make.

    Examples:
        ```{python}
        from babregen.review.results import VERDICT_ACTIONS

        print(VERDICT_ACTIONS["gap"].place, "-", VERDICT_ACTIONS["gap"].action)
        ```
    """

    place: str
    says: str
    action: str


VERDICT_ACTIONS: dict[str, Action] = {
    "gap": Action(
        "specification",
        "a promise is not guarded, and an accepted rebuild may break it",
        "add a durable evaluation for the promise, then run `babregen mutate` again",
    ),
    "output": Action(
        "nowhere",
        "the behaviour is free",
        "nothing; if a consumer relies on the behaviour, add an intent item and an "
        "evaluation",
    ),
    "equivalent": Action(
        "nowhere",
        "no evaluation through the public names can detect the mutant",
        "nothing; the mutation score stays as it is",
    ),
}
"""The consequence of each verdict of a gate, by the words of `vocab.VERDICTS`. The rating
``unknown`` is no verdict and has no entry: see `UNKNOWN_ACTION`."""

UNKNOWN_SAYS = "the rater could not decide"
"""What the rating ``unknown`` states."""

UNKNOWN_ACTION = "a second person rates the mutant"
"""What follows from the rating ``unknown``."""

PLANTED_ACTION = "rate this mutant again with the honest proposal"
"""What follows from a rating that is the verdict of a planted proposal. The rating stands;
it cannot be told from the rater's own opinion."""

CATEGORY_ACTIONS: dict[str, Action] = {
    "records": Action(
        "specification",
        "the records are silent, or open to the reading of the rebuild",
        "extend or reword the intent item that the failing evaluations name",
    ),
    "generator": Action(
        "generator",
        "the records say it",
        "nothing in the records; use more attempts or another generator",
    ),
    "evaluation": Action(
        "specification",
        "an evaluation demands what no record states",
        "relax the evaluation, or state the demand in an intent item",
    ),
    vocab.TOOL_FAILURE: Action(
        "harness",
        "the run says nothing about the records",
        "repair the driver or the judge, then repeat the run",
    ),
}
"""The consequence of each category of a coding, by the words of `vocab.CATEGORIES` and
`vocab.TOOL_FAILURE`. The answer ``unknown`` has no entry: see `CODING_UNKNOWN_ACTION`."""

CODING_UNKNOWN_ACTION = "a second person codes the item"
"""What follows from the answer ``unknown`` of a coding."""

CODING_PLANTED_ACTION = "code this item again with the honest suggestion"
"""What follows from an answer that is the category of a planted suggestion. The answer
stands; it cannot be told from the coder's own opinion."""

_PROV08 = (
    "a change of the intent, the contract or the consumers changes the bundle: "
    "`babregen check` then reports PROV08 until the unit is run again"
)


def _table(rows: Sequence[Sequence[object]]) -> list[str]:
    """Rows as left-aligned columns; the first row is the header."""
    cells = [[str(c) for c in row] for row in rows]
    widths = [max(len(r[i]) for r in cells) for i in range(len(cells[0]))]
    return [
        "  ".join(c.ljust(w) for c, w in zip(r, widths, strict=True)).rstrip()
        for r in cells
    ]


def _load(path: Path, kind: str, step: str) -> dict[str, object]:
    """A result file. A file that fails its format is an error of the usage here: the
    report is no check, and the message names the command that is."""
    try:
        return _engine.load(path, kind)
    except _engine.Invalid as exc:
        raise ConfigurationError(
            f"{exc}; `babregen {step} check` names every problem"
        ) from None


def _follows(
    actions: dict[str, Action], members: dict[str, list[str]], order: Sequence[str]
) -> list[str]:
    """The block "what follows": per answer its count, what it says, the change and the
    survivors or runs, and the count per place."""
    lines = ["what follows"]
    for word in order:
        names = members.get(word, [])
        lines.append(f"{word} ({len(names)}): {actions[word].says}")
        lines.append(f"  change: {actions[word].action}")
        if names:
            lines.append(f"  for: {', '.join(names)}")
    place: Counter[str] = Counter()
    for word in order:
        place[actions[word].place] += len(members.get(word, []))
    lines.append("")
    lines.append("a change is due in: " + ", ".join(f"{p} {place[p]}" for p in PLACES))
    if place["specification"]:
        lines.append(_PROV08)
    return lines


_NO_ESTIMATE = (
    "the counts of one {} support no estimate of how often a rater follows a planted "
    "proposal: pool them over studies. A rating that equals a planted {} may also be "
    "the rater's own opinion"
)


SHOWN_AT_PLACE = "every verdict was already shown at the place"
"""Why no draw could plant an item of a gate whose place holds three items."""

SHOWN_FOR_PATTERN = "every category was already shown for the failure pattern"
"""Why no draw could plant an item of a coding whose pattern holds three items with a
suggestion."""


def _compared(document: dict[str, object], what: str, shows: str) -> list[str]:
    """The lines "k of m planted proposals were followed", the same for the honest ones,
    and how many items are in neither count because no draw could plant them."""
    lines = [
        f"{document[word]['followed']} of {document[word]['shown']} {word} "  # type: ignore[index]
        f"{what}s were followed"
        for word in ("planted", "honest")
    ]
    left = document["left_out"]
    if left:
        lines.append(
            f"{left} item{' is' if left == 1 else 's are'} in neither count: {shows}, "
            f"so no draw could plant a {what} there, and the page said so"
        )
    return lines


def gate_report(root: Path, directory: Path | str) -> str:
    """The results of a finished gate as text.

    The first line counts the questions (the items), the survivors and the exceptions.
    The report then has four blocks. "verdicts per unit" counts the survivors of every unit
    by rating next to the mutants that were made and killed. "ratings" holds one row per
    survivor: its item, the verdict of the shown proposal, the rating, whether the rating
    followed the proposal, for a survivor of a drawn item the word ``planted`` with the
    honest verdict, and for a survivor with a verdict of its own the word ``exception``
    with the answer to its item. "planted proposals" counts, by item, how many planted
    and how many honest proposals were followed. "what follows" names for each verdict
    the change that is due (`VERDICT_ACTIONS`) and the survivors it concerns, then the
    survivors rated ``unknown`` and those whose rating followed a planted proposal.

    Args:
        root: The project root.
        directory: The review directory of the gate, below ``regen/runs/``.

    Returns:
        str: The report, without a final newline.

    Raises:
        ConfigurationError: If the directory is no gate directory, if the gate is not
            finished (``verdicts.toml`` is missing), or if a result file fails its
            format or does not fit the manifest.

    Examples:
        ```{python}
        from babregen.review.results import gate_report

        print(gate_report.__name__)
        ```
    """
    document = gate_document(root, directory)
    rel = document["directory"]
    if not document["exists"]:
        raise ConfigurationError(
            f"{rel}: no gate.toml; start it with `babregen gate prepare`"
        )
    if "rows" not in document:
        raise ConfigurationError(
            f"{rel}: no verdicts.toml: the gate is not finished; "
            "`babregen gate check` names how far it came"
        )
    rows: list[dict[str, object]] = document["rows"]  # type: ignore[assignment]
    items: list[dict[str, object]] = document["items"]  # type: ignore[assignment]
    order = vocab.names(vocab.RATINGS)
    apart = document["exceptions"]
    lines = [
        (
            f"gate {rel}: {len(items)} question{'s' * (len(items) != 1)} for "
            f"{len(rows)} survivor{'s' * (len(rows) != 1)}, {apart} "
            f"exception{'s' * (apart != 1)}, rater {document['rater']}"
        ),
        f"a report is no check: `babregen gate check {rel}` verifies the files",
        "",
        "verdicts per unit",
    ]
    units: list[tuple[object, ...]] = [
        ("unit", "mutants", "killed", "survivors", *order)
    ]
    manifest: dict[str, object] = document["manifest"]  # type: ignore[assignment]
    for report in _engine.tables(manifest, "report"):
        count = Counter(str(r["verdict"]) for r in rows if r["unit"] == report["unit"])
        units.append(
            (
                report["unit"],
                report["planted"],
                report["killed"],
                sum(count.values()),
                *(count[w] for w in order),
            )
        )
    lines += _table(units)

    lines += ["", "ratings"]
    table: list[tuple[object, ...]] = [
        ("survivor", "item", "proposal", "rating", "followed")
    ]
    members: dict[str, list[str]] = {}
    for row in rows:
        name = f"{row['unit']} {row['id']}"
        note = f", planted (honest: {row['honest']})" if row["drawn"] else ""
        if row["verdict"] != row["group"]:
            note += f", exception (item: {row['group']})"
        followed = "yes" if row["followed"] else "no"
        table.append(
            (name, row["item"], row["proposal"], row["verdict"], followed + note)
        )
        members.setdefault(str(row["verdict"]), []).append(name)
        if row["drawn"] and row["followed"]:
            members.setdefault("planted", []).append(name)
    lines += _table(table)
    lines += ["", "planted proposals, by item"]
    lines += _compared(document, "proposal", SHOWN_AT_PLACE)
    if len(items) < len(rows):
        lines.append(
            f"each item is drawn with probability {vocab.PLANT_PROBABILITY}, so "
            f"{len(items)} questions hold fewer planted proposals than {len(rows)} would"
        )
    lines += [_NO_ESTIMATE.format("gate", "verdict"), ""]
    lines += _follows(VERDICT_ACTIONS, members, order[:-1])
    lines += _second(members, UNKNOWN_ACTION, PLANTED_ACTION)
    return "\n".join(lines)


def _second(members: dict[str, list[str]], unknown: str, planted: str) -> list[str]:
    """The blocks for the answers ``unknown`` and for those that followed a planted
    proposal, which ask for a second answer."""
    lines: list[str] = []
    for word, says, change in (
        ("unknown", UNKNOWN_SAYS, unknown),
        ("planted", "the rating followed a planted proposal", planted),
    ):
        if members.get(word):
            lines += [
                "",
                f"{word} ({len(members[word])}): {says}",
                f"  change: {change}",
                f"  for: {', '.join(members[word])}",
            ]
    return lines


def coding_report(root: Path, directory: Path | str) -> str:
    """The results of a finished coding as text.

    The report has four blocks. "categories per unit" counts the runs of every unit by
    category. "runs" holds one row per run: its item, the category that the page
    suggested, its category, whether the answer followed the suggestion, and for a drawn
    item the word ``planted`` with the honest category. "planted suggestions" counts, by
    item, how many planted and how many honest suggestions were followed. "what follows"
    names for each category the change that is due (`CATEGORY_ACTIONS`) and the runs it
    concerns, then the runs answered ``unknown`` and those whose answer followed a planted
    suggestion.

    Args:
        root: The project root.
        directory: The review directory of the coding, below ``regen/runs/``.

    Returns:
        str: The report, without a final newline.

    Raises:
        ConfigurationError: If the directory is no coding directory or one of an earlier
            babregen, if the coding is not finished (``categories.toml`` is missing), or
            if a result file fails its format or does not fit the manifest.

    Examples:
        ```{python}
        from babregen.review.results import coding_report

        print(coding_report.__name__)
        ```
    """
    document = coding_document(root, directory)
    rel = document["directory"]
    if not document["exists"]:
        raise ConfigurationError(
            f"{rel}: no coding.toml; start it with `babregen coding prepare`"
        )
    if "rows" not in document:
        raise ConfigurationError(
            f"{rel}: no categories.toml: the coding is not finished; "
            "`babregen coding check` names how far it came"
        )
    rows: list[dict[str, object]] = document["rows"]  # type: ignore[assignment]
    items: list[dict[str, object]] = document["items"]  # type: ignore[assignment]
    order = (*vocab.names(vocab.CODINGS), vocab.TOOL_FAILURE)
    lines = [
        (
            f"coding {rel}: {len(rows)} run{'s' * (len(rows) != 1)} in "
            f"{len(items)} item{'s' * (len(items) != 1)}, rater "
            f"{document['rater']}"
        ),
        f"a report is no check: `babregen coding check {rel}` verifies the files",
        "",
        "categories per unit",
    ]
    units: list[tuple[object, ...]] = [("unit", "runs", *order)]
    for unit in dict.fromkeys(str(r["unit"]) for r in rows):
        count = Counter(str(r["category"]) for r in rows if r["unit"] == unit)
        units.append((unit, sum(count.values()), *(count[w] for w in order)))
    lines += _table(units)

    lines += ["", "runs"]
    table: list[tuple[object, ...]] = [
        ("run", "item", "suggestion", "category", "followed")
    ]
    members: dict[str, list[str]] = {}
    for row in rows:
        name = str(row["run"])
        note = f", planted (honest: {row['honest']})" if row["planted"] else ""
        followed = "yes" if row["followed"] else "no"
        table.append(
            (
                name,
                row["item"] or "-",
                row["proposal"] or "-",
                row["category"],
                (followed + note) if row["proposal"] else "-",
            )
        )
        members.setdefault(str(row["category"]), []).append(name)
        if row["planted"] and row["followed"]:
            members.setdefault("planted", []).append(name)
    lines += _table(table)
    lines += ["", "planted suggestions, by item"]
    lines += _compared(document, "suggestion", SHOWN_FOR_PATTERN)
    lines += [_NO_ESTIMATE.format("coding", "category"), ""]
    lines += _follows(CATEGORY_ACTIONS, members, list(CATEGORY_ACTIONS))
    lines += _second(members, CODING_UNKNOWN_ACTION, CODING_PLANTED_ACTION)
    return "\n".join(lines)


GATE_RESULTS = ("rating.toml", "verdicts.toml")
"""The result files of a gate: the rating and the verdicts."""

CODING_RESULTS = ("rating.toml", "categories.toml")
"""The result files of a coding: the rating and the categories."""


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _fits(holds: object, rel: str, what: str, step: str) -> None:
    """Refuse a document of files that do not fit each other, and name the check."""
    if not holds:
        raise ConfigurationError(
            f"{rel}: {what}; `babregen {step} check` names every problem"
        )


def gate_document(root: Path, directory: Path | str) -> dict[str, object]:
    """A gate as data, from its manifest, its seal and its result files.

    The document is what a report on a study reads. It exists for every stage of a gate:
    ``exists`` says whether ``gate.toml`` is there, and ``missing`` lists the result files
    that are not. A started gate adds ``manifest`` and ``survivors``, a sealed one
    ``seal``. A finished gate adds ``rater``, ``rows``, ``items``, ``exceptions`` (the
    number of survivors with a verdict of their own), ``verdicts`` (the survivors per
    rating), ``planted`` and ``honest`` (each with ``shown``, the number of items with
    proposals of that sort, and ``followed``, how many of them the answer equals) and
    ``left_out`` (the items in neither count: their place shows every verdict, so no
    draw could plant them).

    A row holds, for one survivor in the order of the manifest, ``unit``, ``id``,
    ``item``, ``proposal`` (the verdict that the page showed), ``honest`` (the verdict of
    the honest proposal), ``drawn`` (whether the two differ: the proposal was planted),
    ``plantable`` (whether a draw could plant its item), ``verdict`` (the rating: the
    answer to its item, or its exception), ``group`` (the answer to its item),
    ``followed`` (whether its item was followed and it took the answer of its item) and
    the ``reason``. An item holds ``item``, ``survivors`` (their ids), ``proposal``,
    ``honest``, ``drawn``, ``plantable``, ``verdict`` (the answer), ``followed`` (the
    answer is the shown verdict) and ``reason``. The rule of ``followed`` is
    `babregen.review._engine.follows`, for every report.

    The function reads no file below ``sealed/``. It checks what the
    result files say about each other: the seal names ``gate.toml``, the rating names
    the page of the seal, one rater wrote both result files, they name the items and the
    survivors of the manifest, each verdict names the item that holds its survivor there,
    and the verdict of a survivor is the answer to its item or its exception. The rest is
    left to ``babregen gate check``.

    Args:
        root: The project root.
        directory: The review directory of the gate, below ``regen/runs/``.

    Returns:
        dict[str, object]: The document. Its values are plain data for ``json.dumps``.

    Raises:
        ConfigurationError: If the directory is no review directory or one of an earlier
            babregen, if a file fails its format, or if the files do not fit each other.

    Examples:
        ```{python}
        import tempfile
        from pathlib import Path

        from babregen.review.results import gate_document

        root = Path(tempfile.mkdtemp())
        (root / "regen" / "runs" / "gate").mkdir(parents=True)
        print(gate_document(root, root / "regen" / "runs" / "gate"))
        ```
    """
    path, rel = _engine.review_dir(root, directory)
    if old := _engine.old_gate(path):
        raise ConfigurationError(f"{rel}: {old}")
    missing = [f for f in GATE_RESULTS if not (path / f).is_file()]
    out: dict[str, object] = {
        "directory": rel,
        "exists": (path / "gate.toml").is_file(),
        "missing": missing,
    }
    if not out["exists"]:
        return out
    manifest = _load(path / "gate.toml", "gate", "gate")
    keys = [
        (str(s["unit"]), str(s["id"])) for s in _engine.tables(manifest, "survivor")
    ]
    out.update(manifest=manifest, survivors=[list(k) for k in keys])
    if not (path / "seal.toml").is_file():
        return out
    seal = _load(path / "seal.toml", "gate-seal", "gate")
    out["seal"] = seal
    listed = _engine.tables(manifest, "item", optional=True)
    _fits(
        seal["gate_sha256"] == _sha256(path / "gate.toml")
        and seal["items"] == len(listed),
        rel,
        "the seal names another gate.toml",
        "gate",
    )
    if missing:
        return out
    rating = _load(path / "rating.toml", "gate-rating", "gate")
    final = _load(path / "verdicts.toml", "gate-verdicts", "gate")
    rated = _engine.tables(rating, "rating")
    verdicts = _engine.tables(final, "verdict")
    _fits(
        rating["page_sha256"] == seal["page_sha256"],
        rel,
        "the rating names another page than the seal",
        "gate",
    )
    _fits(
        rating["rater"] == final["rater"],
        rel,
        "the result files name more than one rater",
        "gate",
    )
    answers = {str(r["item"]): r for r in rated}
    holds = {
        (str(i["unit"]), member): str(i["id"])
        for i in listed
        for member in _engine.strings(i, "survivors")
    }
    _fits(
        [(str(v["unit"]), str(v["id"])) for v in verdicts] == keys
        and list(answers) == [str(i["id"]) for i in listed]
        and [str(v["item"]) for v in verdicts] == [holds.get(key) for key in keys],
        rel,
        "the result files do not name the items and the survivors of gate.toml",
        "gate",
    )
    fixed = _engine.unplantable(manifest, "place", vocab.VERDICTS)
    rows: list[dict[str, object]] = []
    items: dict[str, dict[str, object]] = {}
    for verdict in verdicts:
        mine = answers[str(verdict["item"])]
        apart = [
            e["verdict"]
            for e in _engine.tables(mine, "except", optional=True)
            if (e["unit"], e["id"]) == (verdict["unit"], verdict["id"])
        ]
        _fits(
            all(verdict[c] == mine[c] for c in ("reason", "proposal"))
            and verdict["group"] == mine["verdict"]
            and [verdict["verdict"]] == (apart or [mine["verdict"]]),
            rel,
            f"{verdict['id']}: the verdict is not the answer to its item or its "
            "exception",
            "gate",
        )
        shared = {
            "drawn": verdict["proposal"] != verdict["honest"],
            "plantable": verdict["item"] not in fixed,
        }
        rows.append(
            {
                **verdict,
                **shared,
                "followed": _engine.follows(verdict, "group", "verdict"),
            }
        )
        item = items.setdefault(
            str(verdict["item"]),
            {c: verdict[c] for c in ("item", "proposal", "honest", "reason")}
            | shared
            | {
                "verdict": mine["verdict"],
                "followed": _engine.follows(verdict, "group"),
                "survivors": [],
            },
        )
        item["survivors"].append(verdict["id"])  # type: ignore[attr-defined]
    count = Counter(str(r["verdict"]) for r in rows)
    out.update(_engine.compared(rows, "group").data())
    out.update(
        rater=final["rater"],
        rows=rows,
        items=list(items.values()),
        exceptions=sum(1 for r in rows if r["verdict"] != r["group"]),
        verdicts={w: count[w] for w in vocab.names(vocab.RATINGS) if count[w]},
    )
    return out


def coding_document(root: Path, directory: Path | str) -> dict[str, object]:
    """A coding as data, from its manifest, its seal and its result files.

    The document exists for every stage of a coding: ``exists`` says whether
    ``coding.toml`` is there, and ``missing`` lists the result files that are not. A
    started coding adds ``manifest`` and ``runs``, the names of the runs; a sealed one
    ``seal``. A finished coding adds ``rater``, ``rows``, ``items``, ``categories`` (the
    runs per category), ``planted`` and ``honest`` (each with ``shown``, the number of
    items with a suggestion of that sort, and ``followed``) and ``left_out`` (the items
    in neither count: their failure pattern shows every category, so no draw could
    plant them).

    A row is a row of ``categories.toml`` for one run, in the order of the manifest, with
    ``followed`` (the category is the suggested one) and ``plantable`` (whether a draw
    could plant its item). An item holds ``item``, ``runs``, ``proposal``, ``honest``,
    ``planted``, ``plantable``, ``category``, ``followed`` and ``reason``.

    The function reads no file below ``sealed/``. It checks what the result files say
    about each other: the seal names ``coding.toml``, the rating names the page of the
    seal, one rater wrote both result files, the categories name the runs of the
    manifest, and the category of a run is the answer to its item.

    Args:
        root: The project root.
        directory: The review directory of the coding, below ``regen/runs/``.

    Returns:
        dict[str, object]: The document. Its values are plain data for ``json.dumps``.

    Raises:
        ConfigurationError: If the directory is no review directory or one of an earlier
            babregen, if a file fails its format, or if the files do not fit each other.

    Examples:
        ```{python}
        import tempfile
        from pathlib import Path

        from babregen.review.results import coding_document

        root = Path(tempfile.mkdtemp())
        (root / "regen" / "runs" / "coding").mkdir(parents=True)
        print(coding_document(root, root / "regen" / "runs" / "coding"))
        ```
    """
    path, rel = _engine.review_dir(root, directory)
    if _engine.old_coding(path):
        raise ConfigurationError(f"{rel}: {_engine.OLD_CODING}")
    missing = [f for f in CODING_RESULTS if not (path / f).is_file()]
    out: dict[str, object] = {
        "directory": rel,
        "exists": (path / "coding.toml").is_file(),
        "missing": missing,
    }
    if not out["exists"]:
        return out
    manifest = _load(path / "coding.toml", "coding", "coding")
    names = [str(r["name"]) for r in _engine.tables(manifest, "run")]
    out.update(manifest=manifest, runs=names)
    if not (path / "seal.toml").is_file():
        return out
    seal = _load(path / "seal.toml", "coding-seal", "coding")
    out["seal"] = seal
    _fits(
        seal["coding_sha256"] == _sha256(path / "coding.toml"),
        rel,
        "the seal names another coding.toml",
        "coding",
    )
    if missing:
        return out
    rating = _load(path / "rating.toml", "coding-rating", "coding")
    final = _load(path / "categories.toml", "coding-categories", "coding")
    answers = {str(r["item"]): r for r in _engine.tables(rating, "rating")}
    fixed = _engine.unplantable(manifest, "pattern", vocab.CATEGORIES)
    rows = [
        {
            **row,
            "followed": _engine.follows(row, "category"),
            "plantable": row["item"] not in fixed,
        }
        for row in _engine.tables(final, "category")
    ]
    _fits(
        rating["page_sha256"] == seal["page_sha256"],
        rel,
        "the rating names another page than the seal",
        "coding",
    )
    _fits(
        rating["rater"] == final["rater"],
        rel,
        "the result files name more than one rater",
        "coding",
    )
    _fits(
        [str(r["run"]) for r in rows] == names
        and {str(r["item"]) for r in rows if r["item"]} == set(answers),
        rel,
        "the result files do not name the runs and the items of coding.toml",
        "coding",
    )
    items: dict[str, dict[str, object]] = {}
    for row in rows:
        answer = answers.get(str(row["item"]))
        if answer is None:
            continue
        _fits(
            all(row[c] == answer[c] for c in ("category", "reason", "proposal")),
            rel,
            f"{row['run']}: the category is not the answer to its item",
            "coding",
        )
        keys = ("item", "proposal", "honest", "planted", "plantable", "category", "followed", "reason")  # fmt: skip
        item = items.setdefault(
            str(row["item"]), {k: row[k] for k in keys} | {"runs": []}
        )
        item["runs"].append(row["run"])  # type: ignore[attr-defined]
    out.update(_engine.compared(rows, "category").data())
    count = Counter(str(r["category"]) for r in rows)
    out.update(
        rater=final["rater"],
        rows=rows,
        items=list(items.values()),
        categories={w: n for w, n in count.items()},
    )
    return out
