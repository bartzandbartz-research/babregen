# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The questions that a study asks a person, with their evidence.

A question, an item, is one place of a unit at which mutants survived (`gate_items`) or one
kind of failure of a unit (`coding_items`). Both are built from the records, the reports and
the run directories, so that they can be built from an archive without its plan. An item
holds its evidence, and under ``material`` the whole texts that a model reads
(`babregen.decide.advice`). With an advice that names lines, `advised` gives the evidence
that shows these lines with `AROUND` lines before and after them and marks the records that
it names. A piece that shows a part of a text holds the whole under ``text``, and says under
``unfold`` what a view calls it.
"""

from __future__ import annotations

import ast
import re
import textwrap
from collections.abc import Mapping, Sequence
from itertools import pairwise
from pathlib import Path

from babregen._tools import ConfigurationError
from babregen.context import build_context
from babregen.decide import panels, runs, words
from babregen.decide.place import AROUND, excerpt, numbered, place, split_lines
from babregen.limits import KINDS_ASKED
from babregen.spec import RegenSpec

__all__ = ["advised", "coding_items", "failure_kinds", "gate_items"]


def _item(
    ident: str,
    place: str,
    unit: str,
    names: list[str],
    members: list[str],
    question: str,
    evidence: list[dict[str, object]],
    terms: tuple[words.Term, ...],
    material: dict[str, object],
) -> dict[str, object]:
    return {
        "id": ident,
        "place": place,
        "unit": unit,
        "names": names,
        "members": members,
        "question": question,
        "evidence": evidence,
        "options": [
            {"key": t.name, "label": t.choice, "hint": t.hint, "example": t.example}
            for t in terms
        ],
        "needs_reason": place != "coding",
        "steps": (
            words.STEPS["crash" if evidence[0].get("crash") else "check"]
            if place == "coding"
            else ()
        ),
        "material": material,
    }


def _shown(
    title: str, kind: str, text: str, file: str = "", line: int = 0, **more: object
) -> dict[str, object]:
    """One piece of evidence: the full `text`; a view prints `short` in its place.

    ``path`` is the file that an editor opens for the piece, relative to the root: `file`
    unless it is given, and ``""`` for a piece without one.
    """
    return {
        "title": title,
        "kind": kind,
        "text": text,
        "file": file,
        "line": line,
        "path": file,
    } | more


def _window(source: str, first: int, code: str, marked: set[int]) -> str:
    """Of the excerpt `code`, which starts at line `first`: the ``def`` line of the
    function and `AROUND` lines around the marked ones, without an unchanged docstring.
    """
    low = min(marked)
    keep = set(range(low - AROUND, max(marked) + AROUND + 1))
    inner = [
        node
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
        and node.lineno <= low <= (node.end_lineno or low)
    ]
    if inner:
        node = max(inner, key=lambda n: n.lineno)
        if ast.get_docstring(node) is not None:
            doc = set(range(node.body[0].lineno, (node.body[0].end_lineno or 0) + 1))
            keep -= set() if doc & marked else doc
        keep.update(range(node.lineno, max(node.body[0].lineno, node.lineno + 1)))
    shown: list[str] = []
    last = 0
    for number, row in enumerate(code.split("\n"), first):
        if number in keep:
            if shown and number > last + 1:
                shown.append("        ...")
            shown.append(row)
            last = number
    return "\n".join(shown)


def _replaced(
    source_lines: Sequence[str], mutant: Mapping
) -> tuple[int, int, list[str]] | None:
    """The first and last line of the module that a change replaces and the lines that
    stand there with the change, or None if the change does not fit this form."""
    first = int(mutant["line"])
    condition = mutant.get("operator") == "condition"
    last = first if condition else int(mutant.get("end_line", first))
    diff = str(mutant.get("diff", "")).split("\n")[2:]
    added = [x[1:] for x in diff if x.startswith("+")]
    if not added or sum(x.startswith("@@") for x in diff) != 1:
        return None
    if condition and not source_lines[first - 1].split("#")[0].rstrip().endswith(":"):
        return None
    old = source_lines[first - 1]
    indent = old[: len(old) - len(old.lstrip())]
    return (
        first,
        last,
        [indent + x for x in textwrap.dedent("\n".join(added)).split("\n")],
    )


def _as_diff(rows: str, source: str, mutants: Sequence[Mapping]) -> str | None:
    """The numbered lines `rows` with each changed line as ``-`` and its changes as ``+``,
    or None if the changes do not all fit this form."""
    lines = split_lines(source)
    found: dict[tuple[int, int], list[tuple[str, list[str]]]] = {}
    for mutant in mutants:
        if not (replaced := _replaced(lines, mutant)):
            return None
        found.setdefault(replaced[:2], []).append((str(mutant["id"]), replaced[2]))
    spans = sorted(found)
    if any(a[1] >= b[0] for a, b in pairwise(spans)):
        return None
    made = []
    for row in rows.split("\n"):
        number = int(row[2:6]) if row[2:6].strip().isdigit() else 0
        span = next((s for s in spans if s[0] <= number <= s[1]), None)
        made.append(f"- {row[2:]}" if span else f"  {row[2:]}" if number else row)
        if span and number == span[1]:
            for ident, added in found[span]:
                label = f"   # {ident}" if len(mutants) > 1 else ""
                made += [
                    f"+       {x}{label if n == 0 else ''}" for n, x in enumerate(added)
                ]
    return "\n".join(made)


def _listed(mutants: Sequence[Mapping]) -> dict[str, object]:
    """The changes of which not all stand at their place in the code, one after another."""
    said = [
        f"{m['id']}, line {m['line']}:\n"
        + "\n".join(
            row for row in str(m.get("diff", "")).split("\n")[2:] if row[:1] in "-+"
        )
        for m in mutants
    ]
    return _shown("The changes", "diff", "\n".join(said))


def _code(
    source: str, file: str, mutants: Sequence[Mapping], also: Sequence[int] = ()
) -> list[dict[str, object]]:
    """The function around the changes of a place, with each change at its line."""
    marked: set[int] = set()
    for m in mutants:  # of an ``if``, the condition changed, not the block
        last = "line" if m.get("operator") == "condition" else "end_line"
        marked.update(range(int(m["line"]), int(m.get(last, m["line"])) + 1))
    first, code = excerpt(source, marked, also)
    few = _window(source, first, code, {*marked, *also})
    whole, short = _as_diff(code, source, mutants), _as_diff(few, source, mutants)
    fits = whole is not None and short is not None
    piece = _shown(
        words.marks("The code", "changed" if fits else "listed"),
        "change" if fits else "code",
        whole if fits else code,
        file,
        min(marked),
        short=short if fits else few,
        unfold="The whole function",
    )
    return [piece] if fits else [piece, _listed(mutants)]


def _judged(code: list[dict], panel: dict, function: str) -> list[dict[str, object]]:
    """The evidence of a change in the order in which it is judged: the change, what the
    records demand, what the tests check, and behind them all the records, closed."""
    code[0]["title"] = "1. " + str(code[0]["title"]).replace("The code", "The change")
    steps = panels.guide(panel, function)
    for part in panel["sections"]:
        part["open"] = False
    return [*code, *steps, panel | {"title": "All the records, if you need more"}]


def _records(
    spec: RegenSpec, unit: str, records: str, path: str, coding: bool, failed=()
) -> dict[str, object]:
    """What `babregen.decide.panels.records_panel` needs for the records of a unit: the
    bundle of a run, or the records as a rebuild of the unit would get them."""
    where = (
        path if coding else spec.units[unit].source.relative_to(spec.root).as_posix()
    )
    rows = (records if coding else (spec.root / where).read_text("utf-8")).split("\n")
    mark = "### {}" if coding else 'id = "{}"'
    lines = {
        i.id: n
        for i in spec.units[unit].intent
        for n, row in enumerate(rows, 1)
        if row.strip() == mark.format(i.id)
    }
    said = (
        "These are the records that the model got for this rebuild (the bundle). The "
        "model saw nothing else of this unit."
        if coding
        else "These are the records of the unit, as a rebuild would get them (the bundle)."
    )
    title = "The records"
    return {
        "title": title,
        "said": said,
        "path": where,
        "lines": lines,
        "failed": failed,
    }


def gate_items(
    spec: RegenSpec,
    reports: Mapping[str, Mapping[str, object]],
    answers: Mapping[str, Mapping[str, object]],
) -> list[dict[str, object]]:
    """One question for each place of a unit at which mutants survived.

    Args:
        spec: The records of the project, in whose history the reports were made.
        reports: The mutation report of each unit, by its name, in the order of the
            questions.
        answers: The answers so far by the id of the question; a place that was answered
            "one by one" gives one question for each change.

    Returns:
        list[dict[str, object]]: The items, each with ``id``, ``place``, ``unit``,
            ``names``, ``members``, ``question``, ``evidence``, ``options``,
            ``needs_reason`` and ``material``; a change that is asked singly has
            ``group``, with the ``id`` and the number of ``changes`` of its place.

    Raises:
        ConfigurationError: If git cannot give the module of a report.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import load_spec, make_sample_repo
        from babregen.decide.items import gate_items

        with TemporaryDirectory() as tmp:
            spec = load_spec(make_sample_repo(Path(tmp) / "demo"))
            print(gate_items(spec, {}, {}))
        ```
    """
    items = []
    for unit, report in reports.items():
        alive = [m for m in report.get("mutant", []) if not m.get("killed")]
        if not alive:
            continue
        module = str(report["module"])
        source = runs.file_at(spec.root, str(report["base"]), module)
        records = build_context(spec, unit)
        places: dict[tuple[int, ...], list[dict]] = {}
        for mutant in alive:
            places.setdefault(place(source, int(mutant["line"])), []).append(mutant)
        for lines, members in sorted(places.items()):
            ident = f"gate-{unit}-{lines[0]}"
            one = answers.get(ident, {}).get("answer") == words.ONE_BY_ONE
            for group in [[m] for m in members] if one else [members]:
                names = [str(m["id"]) for m in group]
                about = _records(spec, unit, records, "", False)
                at = excerpt(source, [int(group[0]["line"])])[1]
                found = re.search(r"\b(?:def|class) (\w+)", at.split("\n")[0])
                about["function"] = found.group(1) if found else ""
                item = _item(
                    f"gate-{unit}-{names[0]}" if one else ident,
                    "gate",
                    unit,
                    names,
                    names,
                    f"The evaluations of {unit.split('.', 1)[-1]} did not notice "
                    + (
                        "this change of the code"
                        if len(group) == 1
                        else f"these {len(group)} changes of one place of the code"
                    )
                    + ".",
                    _judged(
                        _code(source, module, group),
                        panels.records_panel(records, **about),
                        about["function"],
                    ),
                    words.GATE,
                    {
                        "records": records,
                        "about": about,
                        "module": (module, source),
                        "changes": [
                            {
                                key: m.get(key, "")
                                for key in ("id", "line", "operator", "diff")
                            }
                            | {"end_line": m.get("end_line", m["line"])}
                            for m in group
                        ],
                    },
                )
                item["ids"] = [i.id for i in spec.units[unit].intent]
                for option in item["options"]:  # type: ignore[attr-defined]
                    option["brief"] = words.BRIEF.get(option["key"], "")
                if one:
                    item["group"] = {"id": ident, "changes": len(members)}
                if len(group) > 1:
                    item["options"].append(  # type: ignore[union-attr]
                        {
                            "key": words.ONE_BY_ONE,
                            "label": "answer the changes one by one",
                            "hint": words.ONE_BY_ONE_HINT,
                            "reason": False,
                        }
                    )
                items.append(item)
    return items


def _evidence(
    spec: RegenSpec, unit: str, run: runs.Run, about: dict, records: str
) -> list[dict[str, object]]:
    """A failed rebuild in a few facts, and behind them, as more evidence, the passages
    of test and rebuild, the messages that pytest printed, the intent items closest to
    the failure, what failed, the records that the model got and the whole rebuild."""
    failed = panels.what_failed(spec, unit, run)
    bundle = panels.records_panel(records, **about)
    shown = panels.facts(spec, unit, run, failed, bundle)
    near: list = shown[0]["items"]  # type: ignore[assignment]
    items = [
        s
        | {
            "entries": [
                e | {"open": True}
                for e in s["entries"]
                if e["name"] in near or not near and e["open"]
            ],
            "open": True,
        }
        for s in bundle["sections"]  # type: ignore[attr-defined]
        if s["name"] == "Intent"
    ]
    title = "The records: the intent items closest to this failure"
    said = "The model got these items, and the rest of the records, for this rebuild."
    close = bundle | {"title": title, "said": said, "sections": items, "unfold": ""}
    final = run.final
    printed = run.path / f"evaluations-{final.n if final else 0}.txt"
    if printed.is_file():
        text = printed.read_text("utf-8")
        shown.append(
            _shown(
                "The error messages of the failed tests",
                "code",
                text,
                printed.relative_to(spec.root).as_posix(),
                brief=f"pytest printed {len(split_lines(text))} lines.",
                more=True,
                unfold="Show the messages",
            )
        )
    behind = {"more": True, "behind": True}
    shown += [close | {"more": True}, failed | behind, bundle | behind]
    candidate = runs.candidate_file(run, final.n) if final else None
    if candidate is not None:
        path = str(candidate.relative_to(spec.root))
        text = candidate.read_text("utf-8")
        shown.append(
            _shown(
                "The whole rebuild",
                "code",
                numbered(split_lines(text), (), 1, len(split_lines(text))),
                path,
                against=spec.units[unit].path,
                more=True,
                behind=True,
                unfold="The whole rebuild",
            )
        )
    return shown


def _material(spec: RegenSpec, unit: str, run: runs.Run) -> dict[str, object]:
    """The texts of a failed run that a model reads: the records that the rebuild was
    given, the original module, the rebuild and the failed evaluations."""
    bundle = run.path / "bundle.md"
    if not bundle.is_file():
        raise ConfigurationError(f"{bundle}: the run has no bundle of its records")
    path = spec.units[unit].path
    final = run.final
    candidate = runs.candidate_file(run, final.n) if final else None
    failures = (*runs.evaluation_failures(run), *runs.evaluation_skips(run))
    return {
        "records": bundle.read_text(encoding="utf-8"),
        "original": (path, runs.file_at(spec.root, run.base, path)),
        "module": candidate and (candidate.name, candidate.read_text(encoding="utf-8")),
        "failed": [(f.nodeid, list(f.crash)) for f in failures]
        or [(name, []) for name in runs.failure_kind(run)],
        "paths": [str(p.relative_to(spec.root)) for p in (bundle, candidate) if p],
    }


def advised(
    item: Mapping[str, object], advice: Mapping[str, object]
) -> list[dict[str, object]]:
    """The evidence of a question with what its advice points at.

    Args:
        item: The question, as `gate_items` or `coding_items` gives it.
        advice: The advice, with the line ranges ``module``, ``original`` and
            ``records`` that passed their check, each a pair of first and last line.

    Returns:
        list[dict[str, object]]: Of a gate the code with the named lines marked and
            `AROUND` lines around them, and the records with the named sections open. Of
            a coding the evidence of the item, and after what is in view the passage of
            the records that the advice names; an advice marks nothing in the facts.

    Examples:
        ```{python}
        from babregen.decide.items import advised

        item = {"evidence": [], "material": {}, "place": "coding"}
        print(advised(item, {"reason": "..."}))
        ```
    """
    kept: list[dict] = list(item["evidence"])  # type: ignore[call-overload]
    material: dict = item["material"]  # type: ignore[assignment]
    about = material.get("about", {})
    if item["place"] != "gate":
        if not (lines := advice.get("records")) or not about:
            return kept
        whole = panels.records_panel(material["records"], named=lines, **about)
        mark = "named by the advice"
        named = []
        seen = {  # the items in view already are not shown a second time
            e["name"]
            for p in kept
            if not p.get("behind")
            for s in p.get("sections", ())
            for e in s.get("entries", ())
            if e.get("open")
        }
        for s in whole["sections"]:  # type: ignore[attr-defined]
            if "entries" in s:  # the intent: only the items that the advice names
                kept_items = [
                    e
                    for e in s["entries"]
                    if mark in e["mark"] and e["name"] not in seen
                ]
                named += (
                    [s | {"entries": kept_items, "open": True}] if kept_items else []
                )
            elif mark in s["mark"]:
                named.append(s)
        title = "The records: the passage that the advice names"
        said = "The advice points at the lines marked with >. The model got them for this rebuild."
        piece = whole | {"title": title, "said": said, "sections": named, "unfold": ""}
        piece["more"] = True
        at = next((n for n, p in enumerate(kept) if p.get("behind")), len(kept))
        return [*kept[:at], *([piece] if named else []), *kept[at:]]
    name, source = material["module"]
    first, last = advice.get("module", (1, 0))  # type: ignore[misc]
    code = _code(source, name, material["changes"], range(int(first), int(last) + 1))
    panel = panels.records_panel(
        material["records"], named=advice.get("records"), **about
    )
    return _judged(code, panel, about.get("function", ""))


def failure_kinds(
    mine: Sequence[tuple[int, Path, str]],
) -> list[tuple[tuple[str, ...], list[tuple[int, Path, str]]]]:
    """The failed runs of a unit by their kind: runs that fail the same evaluations.
    The first `babregen.limits.KINDS_ASKED` of them are asked about.

    Args:
        mine: The failed runs of one unit: seed, run directory and model, in the order
            of the seeds.

    Returns:
        list[tuple[tuple[str, ...], list[tuple[int, Path, str]]]]: Each kind with its
            runs; the kind with the most runs first, and of two with as many the one
            with the smaller first seed.

    Raises:
        ConfigurationError: If a run directory cannot be read.

    Examples:
        ```{python}
        from babregen.decide.items import failure_kinds

        print(failure_kinds([]))
        ```
    """
    kinds: dict[tuple[str, ...], list[tuple[int, Path, str]]] = {}
    for seed, path, model in mine:
        kind = runs.failure_kind(runs.read_run(path))
        kinds.setdefault(kind, []).append((seed, path, model))
    return sorted(kinds.items(), key=lambda entry: -len(entry[1]))


def coding_items(
    spec: RegenSpec, failed: Mapping[str, Sequence[tuple[int, Path, str]]]
) -> list[dict[str, object]]:
    """One question for each of the most frequent kinds of failure of a unit.

    Args:
        spec: The records of the project.
        failed: The failed runs of each unit, by its name: the seed, the run directory
            and the name of the model, ``""`` in a study of one model, in the order of
            the seeds. A run under the contract bundle does not belong here, since
            records that the model never saw cannot be blamed.

    Returns:
        list[dict[str, object]]: The items, as `gate_items` gives them; ``members`` are
            the names of the run directories.

    Raises:
        ConfigurationError: If a run directory cannot be read or git fails.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import load_spec, make_sample_repo
        from babregen.decide.items import coding_items

        with TemporaryDirectory() as tmp:
            spec = load_spec(make_sample_repo(Path(tmp) / "demo"))
            print(coding_items(spec, {"core.calc": []}))
        ```
    """
    items = []
    for unit, mine in failed.items():
        for kind, members in failure_kinds(mine)[:KINDS_ASKED]:
            seed, first, model = members[0]
            case = runs.read_run(first)
            material = _material(spec, unit, case)
            bundle = str((case.path / "bundle.md").relative_to(spec.root))
            failed = panels.failed_ids(spec, unit, case)
            about = _records(spec, unit, str(material["records"]), bundle, True, failed)
            items.append(
                _item(
                    f"coding-{unit}-{seed}" + (f"-{model}" if model else ""),
                    "coding",
                    unit,
                    list(kind),
                    [path.name for _, path, _ in members],
                    f"Why did this rebuild of {unit.split('.', 1)[-1]} fail? (seed {seed}"
                    f"{model and f' of {model}'}; "
                    f"{len(members)} of {len(mine)} failed "
                    f"run{'s' if len(mine) > 1 else ''})",
                    _evidence(spec, unit, case, about, str(material["records"])),
                    words.CODING,
                    material | {"about": about},
                )
                | {"seed": seed, "model": model}
                | {"ids": [i.id for i in spec.units[unit].intent]}
            )
    return items
