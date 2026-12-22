# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""What a finished gate or coding says, as text: ``babregen gate report`` and ``coding report``.

The two human steps end with result files: ``rating.toml`` and ``verdicts.toml`` of a gate, and
``answers-own.toml`` and ``answers-final.toml`` of a coding. This module reads these files
and prints what a maintainer does next: the counts per unit, the answers of every survivor
or run in their order, and for each answer where a change is due and which change. It
reads the manifest and the result files only, never a file below ``sealed/`` or
``proposals/``, and it writes nothing.

A report is no check. It trusts the files it reads; ``babregen gate check`` and
``babregen coding check`` verify the files against their hashes and their commits. The
tool acts on no answer: every change that a report names is a decision of the maintainer.
"""

from __future__ import annotations

import datetime
import hashlib
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from babregen._tools import ConfigurationError
from babregen.review import _engine, vocab

__all__ = [
    "CATEGORY_ACTIONS",
    "PLACES",
    "PLANTED_ACTION",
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
    "missing knowledge": Action(
        "specification",
        "the records are silent",
        "add the intent item, or remove the demand from the evaluation",
    ),
    "ambiguous knowledge": Action(
        "specification",
        "the records allow two readings",
        "reword the intent item so that one reading remains",
    ),
    "byte-level pinning": Action(
        "specification",
        "an evaluation demands more than the records",
        "loosen the evaluation, or state the text in an intent item",
    ),
    "generator error": Action(
        "generator",
        "the records say it",
        "nothing in the records; use more attempts or another generator",
    ),
    "harness error": Action(
        "harness",
        "the run says nothing about the records",
        "repair the driver or the judge, then repeat the run",
    ),
}
"""The consequence of each category of a coding, by the words of `vocab.CATEGORIES`."""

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
    "the counts of one gate support no estimate of how often a rater follows a planted "
    "proposal: pool them over studies. A rating that equals a planted verdict may also be "
    "the rater's own opinion"
)


def _followed(rows: Sequence[dict[str, object]], drawn: bool) -> str:
    """The line "k of m planted proposals were followed", or the one of the honest ones."""
    mine = [r for r in rows if r["drawn"] == drawn]
    k = sum(1 for r in mine if r["followed"])
    word = "planted" if drawn else "honest"
    return f"{k} of {len(mine)} {word} proposals were followed"


def gate_report(root: Path, directory: Path | str) -> str:
    """The results of a finished gate as text.

    The report has four blocks. "verdicts per unit" counts the survivors of every unit
    by rating next to the mutants that were made and killed. "ratings" holds one row per
    survivor: the verdict of the shown proposal, the rating, whether the rating followed
    the proposal, and for a drawn survivor the word ``planted`` with the honest verdict.
    "planted proposals" counts how many planted and how many honest proposals were
    followed. "what follows" names for each verdict the change that is due
    (`VERDICT_ACTIONS`) and the survivors it concerns, then the survivors rated
    ``unknown`` and those whose rating followed a planted proposal.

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
    order = vocab.names(vocab.RATINGS)
    lines = [
        f"gate {rel}: {len(rows)} survivors, rater {document['rater']}",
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
    table: list[tuple[object, ...]] = [("survivor", "proposal", "rating", "followed")]
    members: dict[str, list[str]] = {}
    for row in rows:
        name = f"{row['unit']} {row['id']}"
        note = f", planted (honest: {row['honest']})" if row["drawn"] else ""
        followed = "yes" if row["followed"] else "no"
        table.append((name, row["proposal"], row["verdict"], followed + note))
        members.setdefault(str(row["verdict"]), []).append(name)
        if row["drawn"] and row["followed"]:
            members.setdefault("planted", []).append(name)
    lines += _table(table)
    lines += ["", "planted proposals", _followed(rows, True), _followed(rows, False)]
    lines += [_NO_ESTIMATE, "", *_follows(VERDICT_ACTIONS, members, order[:-1])]
    for word, says, change in (
        ("unknown", UNKNOWN_SAYS, UNKNOWN_ACTION),
        ("planted", "the rating followed a planted proposal", PLANTED_ACTION),
    ):
        if members.get(word):
            lines += [
                "",
                f"{word} ({len(members[word])}): {says}",
                f"  change: {change}",
                f"  for: {', '.join(members[word])}",
            ]
    return "\n".join(lines)


def coding_report(root: Path, directory: Path | str) -> str:
    """The results of a coding as text, from the first taken answers on.

    The report has three blocks. "categories per unit" counts the coded runs of every
    unit by the category that stands: the final one, or the own one of a run without a
    final answer. "answers in their order" holds one row per run: the own category and
    its confidence, the final category and its confidence, and whether the coder revised
    the category. "what follows" names for each category the change that is due
    (`CATEGORY_ACTIONS`) and the runs it concerns.

    Args:
        root: The project root.
        directory: The review directory of the coding, below ``regen/runs/``.

    Returns:
        str: The report, without a final newline.

    Raises:
        ConfigurationError: If the directory is no coding directory, if no answer is
            taken in (``answers-own.toml`` is missing), or if a result file fails its
            format or does not fit the manifest.

    Examples:
        ```{python}
        from babregen.review.results import coding_report

        print(coding_report.__name__)
        ```
    """
    path, rel = _engine.review_dir(root, directory)
    if not (path / "coding.toml").is_file():
        raise ConfigurationError(
            f"{rel}: no coding.toml; start it with `babregen coding start`"
        )
    if not (path / "answers-own.toml").is_file():
        raise ConfigurationError(
            f"{rel}: no answers-own.toml: no answer is taken in; "
            "`babregen coding page` writes the first page"
        )
    manifest = _load(path / "coding.toml", "coding", "coding")
    own_file = _load(path / "answers-own.toml", "coding-answers", "coding")
    has_final = (path / "answers-final.toml").is_file()
    final_file = (
        _load(path / "answers-final.toml", "coding-answers", "coding")
        if has_final
        else {"run": []}
    )
    unit_of = {str(r["name"]): str(r["unit"]) for r in _engine.tables(manifest, "run")}
    own = {str(r["name"]): r for r in _engine.tables(own_file, "run")}
    final = {str(r["name"]): r for r in _engine.tables(final_file, "run")}
    if list(own) != list(unit_of) or not set(final) <= set(own):
        raise ConfigurationError(
            f"{rel}: the answers do not name the runs of coding.toml; "
            "`babregen coding check` names every problem"
        )

    order = vocab.names(vocab.CATEGORIES)
    stands = {n: str((final.get(n) or own[n])["category"]) for n in own}
    lines = [
        f"coding {rel}: {len(own)} runs, coder {own_file['coder']}, "
        + (
            "final answers taken in"
            if has_final
            else "own answers only (the final answers are not taken in)"
        ),
        f"a report is no check: `babregen coding check {rel}` verifies the files",
        "",
        "categories per unit",
    ]
    units: list[tuple[object, ...]] = [("unit", "runs", *order)]
    for unit in dict.fromkeys(unit_of.values()):
        count = Counter(c for n, c in stands.items() if unit_of[n] == unit)
        units.append((unit, sum(count.values()), *(count[w] for w in order)))
    lines += _table(units)

    lines += ["", "answers in their order"]
    rows: list[tuple[object, ...]] = [
        ("run", "unit", "own", "confidence", "final", "confidence", "revised")
    ]
    members: dict[str, list[str]] = {}
    for name, first in own.items():
        last = final.get(name)
        rows.append(
            (
                name,
                unit_of[name],
                first["category"],
                first["confidence"],
                last["category"] if last else "-",
                last["confidence"] if last else "-",
                (
                    ("yes" if last["category"] != first["category"] else "no")
                    if last
                    else "-"
                ),
            )
        )
        members.setdefault(stands[name], []).append(name)
    lines += _table(rows)
    lines += ["", *_follows(CATEGORY_ACTIONS, members, order)]
    return "\n".join(lines)


GATE_RESULTS = ("rating.toml", "verdicts.toml")
"""The result files of a gate: the rating and the verdicts."""

CODING_RESULTS = tuple(f"answers-{s}.toml" for s in vocab.CODING_STAGES)
"""The result files of a coding: the own and the final answers."""


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _seconds(start: object, end: object) -> int:
    """The seconds between two time stamps of a review file (``YYYY-MM-DDTHH:MM:SSZ``)."""

    def stamp(text: object) -> datetime.datetime:
        return datetime.datetime.strptime(str(text), "%Y-%m-%dT%H:%M:%SZ")

    return int((stamp(end) - stamp(start)).total_seconds())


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
    ``seal``. A finished gate adds ``rater``, ``rows``, ``verdicts`` (the count of each
    rating), ``planted`` and ``honest`` (each with ``shown``, the number of proposals of
    that sort, and ``followed``, how many of them the rating equals).

    A row holds, for one survivor in the order of the manifest, ``unit``, ``id``,
    ``proposal`` (the verdict that the page showed), ``honest`` (the verdict of the
    honest proposal), ``drawn`` (whether the two differ: the proposal was planted),
    ``verdict`` (the rating), ``followed`` (whether the rating is the shown verdict) and
    the ``reason``.

    The function reads no file below ``sealed/`` or ``proposals/``. It checks what the
    result files say about each other: the seal names ``gate.toml``, the rating names
    the page of the seal, one rater wrote both result files, they name the survivors of
    the manifest, and a verdict is the rating. The rest is left to ``babregen gate
    check``.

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
    if _engine.old_gate(path):
        raise ConfigurationError(f"{rel}: {_engine.OLD_GATE}")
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
    _fits(
        seal["gate_sha256"] == _sha256(path / "gate.toml")
        and seal["survivors"] == len(keys),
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
    _fits(
        [(str(r["unit"]), str(r["id"])) for r in rated]
        == [(str(v["unit"]), str(v["id"])) for v in verdicts]
        == keys,
        rel,
        "the result files do not name the survivors of gate.toml",
        "gate",
    )
    rows: list[dict[str, object]] = []
    for mine, verdict in zip(rated, verdicts, strict=True):
        _fits(
            all(verdict[c] == mine[c] for c in ("verdict", "reason", "proposal")),
            rel,
            f"{verdict['id']}: the verdict is not the rating",
            "gate",
        )
        rows.append(
            {
                **verdict,
                "drawn": verdict["proposal"] != verdict["honest"],
                "followed": verdict["verdict"] == verdict["proposal"],
            }
        )
    count = Counter(str(r["verdict"]) for r in rows)
    for word, drawn in (("planted", True), ("honest", False)):
        mine = [r for r in rows if r["drawn"] == drawn]
        out[word] = {
            "shown": len(mine),
            "followed": sum(1 for r in mine if r["followed"]),
        }
    out.update(
        rater=final["rater"],
        rows=rows,
        verdicts={w: count[w] for w in vocab.names(vocab.RATINGS) if count[w]},
    )
    return out


def coding_document(root: Path, directory: Path | str) -> dict[str, object]:
    """A coding as data, from its manifest and its two answer files.

    The document exists for every stage of a coding: ``exists`` says whether
    ``coding.toml`` is there, and ``missing`` lists the answer files that are not. A
    started coding adds ``manifest`` and ``runs``, the names of the coded runs. With both
    answer files it adds ``coder``, ``rows``, and the counts ``own`` and ``final`` by
    category.

    A row holds the ``name`` of a run with its ``own`` and its ``final`` answer. An
    answer holds ``category``, ``confidence``, ``gap_report``, ``reason`` and the
    ``seconds`` between the start and the save. A run without a proposal has no second
    stage: its ``final`` is ``None``, and its own category counts as the final one.

    The function reads no file below ``proposals/``. It checks that the two files are
    the two stages of one coder, that the final answers name the file of the own ones,
    and that both name the runs of the manifest by their hashes.

    Args:
        root: The project root.
        directory: The review directory of the coding, below ``regen/runs/``.

    Returns:
        dict[str, object]: The document. Its values are plain data for ``json.dumps``.

    Raises:
        ConfigurationError: If the directory is no review directory, if a file fails its
            format, or if the files do not fit each other.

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
    out: dict[str, object] = {
        "directory": rel,
        "exists": (path / "coding.toml").is_file(),
        "missing": [f for f in CODING_RESULTS if not (path / f).is_file()],
    }
    if not out["exists"]:
        return out
    manifest = _load(path / "coding.toml", "coding", "coding")
    runs = _engine.tables(manifest, "run")
    names = [str(r["name"]) for r in runs]
    out.update(manifest=manifest, runs=names)
    if out["missing"]:
        return out

    own = _load(path / "answers-own.toml", "coding-answers", "coding")
    final = _load(path / "answers-final.toml", "coding-answers", "coding")
    _fits(
        (own["stage"], final["stage"]) == vocab.CODING_STAGES
        and own["coder"] == final["coder"],
        rel,
        "the answer files are not the two stages of one coder",
        "coding",
    )
    _fits(
        own["previous_sha256"] == ""
        and final["previous_sha256"] == _sha256(path / "answers-own.toml")
        and str(own["exported_at"]) <= str(final["exported_at"]),
        rel,
        "the final answers do not follow the own answers",
        "coding",
    )
    hashes = {str(r["name"]): r["run_sha256"] for r in runs}
    first = {str(r["name"]): r for r in _engine.tables(own, "run")}
    second = {str(r["name"]): r for r in _engine.tables(final, "run")}
    _fits(
        list(first) == names
        and set(second) <= set(names)
        and all(
            r["run_sha256"] == hashes[n]
            for answers in (first, second)
            for n, r in answers.items()
        ),
        rel,
        "the answers do not name the runs of coding.toml",
        "coding",
    )

    def answer(row: dict[str, object]) -> dict[str, object]:
        keys = ("category", "confidence", "gap_report", "reason")
        return {
            **{k: row.get(k, "") for k in keys},
            "seconds": _seconds(row["started_at"], row["saved_at"]),
        }

    order = vocab.names(vocab.CATEGORIES)
    by_own = Counter(str(r["category"]) for r in first.values())
    by_final = Counter(str((second.get(n) or first[n])["category"]) for n in names)
    out.update(
        coder=own["coder"],
        rows=[
            {
                "name": n,
                "own": answer(first[n]),
                "final": answer(second[n]) if n in second else None,
            }
            for n in names
        ],
        own={w: by_own[w] for w in order if by_own[w]},
        final={w: by_final[w] for w in order if by_final[w]},
    )
    return out
