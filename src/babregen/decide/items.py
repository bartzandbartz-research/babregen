# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The questions that a study asks a person, with their evidence.

A question, an item, is one place of a unit at which mutants survived (`gate_items`) or one
kind of failure of a unit (`coding_items`). Both are built from the reports and the run
directories alone, so that they can be built from an archive without its plan.
"""

from __future__ import annotations

import ast
import difflib
import re
from collections.abc import Mapping, Sequence
from pathlib import Path

from babregen.decide import runs, words
from babregen.decide.place import excerpt, place
from babregen.spec import RegenSpec

__all__ = ["coding_items", "gate_items"]


def _item(
    ident: str,
    place: str,
    unit: str,
    names: list[str],
    members: list[str],
    question: str,
    evidence: list[dict[str, object]],
    terms: tuple[words.Term, ...],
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
            {"key": t.name, "label": t.name, "hint": t.definition} for t in terms
        ],
        "needs_reason": True,
    }


def _shown(
    title: str, kind: str, text: str, file: str = "", line: int = 0, **more: object
) -> dict[str, object]:
    """One piece of evidence: the full `text`; a view prints `short` in its place."""
    return {
        "title": title,
        "kind": kind,
        "text": text,
        "file": file,
        "line": line,
    } | more


def _window(source: str, first: int, code: str, marked: set[int]) -> str:
    """Of the excerpt `code`, which starts at line `first`: the ``def`` line of the
    function and five lines around the marked ones, without an unchanged docstring."""
    low = min(marked)
    keep = set(range(low - 5, max(marked) + 6))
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
        keep.add(node.lineno)
    shown: list[str] = []
    last = 0
    for number, row in enumerate(code.split("\n"), first):
        if number in keep:
            if shown and number > last + 1:
                shown.append("        ...")
            shown.append(row)
            last = number
    return "\n".join(shown)


def _changed(diff: str) -> str:
    """Of a diff, the removed and the added lines alone: the code is shown above it."""
    return "\n".join(
        row
        for row in diff.split("\n")
        if row[:1] in "-+" and row[:3] not in ("---", "+++") and row
    )


def gate_items(
    root: Path,
    reports: Mapping[str, Mapping[str, object]],
    answers: Mapping[str, Mapping[str, object]],
) -> list[dict[str, object]]:
    """One question for each place of a unit at which mutants survived.

    Args:
        root: The project root, in whose history the reports were made.
        reports: The mutation report of each unit, by its name, in the order of the
            questions.
        answers: The answers so far by the id of the question; a place that was answered
            "one by one" gives one question for each change.

    Returns:
        list[dict[str, object]]: The items, each with ``id``, ``place``, ``unit``,
            ``names``, ``members``, ``question``, ``evidence``, ``options`` and
            ``needs_reason``.

    Raises:
        ConfigurationError: If git cannot give the module of a report.

    Examples:
        ```{python}
        from pathlib import Path

        from babregen.decide.items import gate_items

        print(gate_items(Path("."), {}, {}))
        ```
    """
    items = []
    for unit, report in reports.items():
        alive = [m for m in report.get("mutant", []) if not m.get("killed")]
        if not alive:
            continue
        module = str(report["module"])
        source = runs.file_at(root, str(report["base"]), module)
        places: dict[tuple[int, ...], list[dict]] = {}
        for mutant in alive:
            places.setdefault(place(source, int(mutant["line"])), []).append(mutant)
        for lines, members in sorted(places.items()):
            ident = f"gate-{unit}-{lines[0]}"
            one = answers.get(ident, {}).get("answer") == words.ONE_BY_ONE
            for group in [[m] for m in members] if one else [members]:
                marked: set[int] = set()
                for m in group:  # of an ``if``, the condition changed, not the block
                    last = "line" if m.get("operator") == "condition" else "end_line"
                    marked.update(range(m["line"], m.get(last, m["line"]) + 1))
                first, code = excerpt(source, marked)
                names = [str(m["id"]) for m in group]
                here = _shown("The code", "code", code, module, first)
                here["short"] = _window(source, first, code, marked)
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
                    + ". What is it?",
                    [here]
                    + [
                        _shown(
                            f"Change {m['id']}",
                            "diff",
                            str(m.get("diff", "")),
                            short=_changed(str(m.get("diff", ""))),
                        )
                        for m in group
                    ],
                    words.GATE,
                )
                if len(group) > 1:
                    item["options"].append(  # type: ignore[union-attr]
                        {
                            "key": words.ONE_BY_ONE,
                            "label": "answer one by one",
                            "hint": "the changes are not of one kind",
                        }
                    )
                items.append(item)
    return items


def _evidence(spec: RegenSpec, unit: str, run: runs.Run) -> list[dict[str, object]]:
    """The failing evaluations, the intent items that name them and the diff."""
    failures = (*runs.evaluation_failures(run), *runs.evaluation_skips(run))
    said = "\n".join(
        "\n".join([f.nodeid, *(f"    {line}" for line in f.crash)]) for f in failures
    )
    if not said:
        said = "\n".join(runs.failure_kind(run))
    few = [
        row
        for f in failures[:3]
        for row in [f.nodeid, *(f"    {line}" for line in f.crash[:1])]
    ]
    if more := max(len(failures) - 3, 0):
        few.append(f"and {more} more failed evaluation{'s' if more > 1 else ''}")
    shown = [_shown("What failed", "text", said, short="\n".join(few))]
    tests = {re.sub(r"\[.*\]$", "", f.nodeid).rsplit("::", 1)[-1] for f in failures}
    named = [i for i in spec.units[unit].intent if tests & set(i.evaluations)]
    if named:
        shown.append(
            _shown(
                "What the records demand",
                "text",
                "\n".join(f"{i.id}: {i.invariant.strip()}" for i in named),
                short="\n".join(
                    f"{i.id}: {' '.join(i.invariant.split())}" for i in named
                ),
                wrap=2,
            )
        )
    final = run.final
    candidate = runs.candidate_file(run, final.n) if final else None
    if candidate is not None:
        before = runs.file_at(spec.root, run.base, spec.units[unit].path)
        texts = [before.splitlines(), candidate.read_text("utf-8").splitlines()]
        near = [[x.rstrip() for x in text if x.strip()] for text in texts]
        full, few = (
            list(difflib.unified_diff(a, b, "original", "rebuild", lineterm=""))
            for a, b in (texts, near)
        )
        few = ["@@" if x.startswith("@@") else x for x in few]  # no true numbers
        if len(few) > 30:
            few[30:] = [f"... {len(few) - 30} more lines"]
        shown.append(
            _shown(
                "The rebuild against the original",
                "diff",
                "\n".join(full),
                short="\n".join(few)
                or "Only blank lines and spaces at line ends differ.",
            )
        )
    return shown


def coding_items(
    spec: RegenSpec, failed: Mapping[str, Sequence[tuple[int, Path]]]
) -> list[dict[str, object]]:
    """One question for each kind of failure of a unit.

    Args:
        spec: The records of the project.
        failed: The failed runs of each unit, by its name: the seed and the run
            directory, in the order of the seeds. A run under the contract bundle does not
            belong here, since records that the model never saw cannot be blamed.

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
        kinds: dict[tuple[str, ...], list[tuple[int, Path]]] = {}
        for seed, path in mine:
            kind = runs.failure_kind(runs.read_run(path))
            kinds.setdefault(kind, []).append((seed, path))
        for kind, members in kinds.items():
            case = runs.read_run(members[0][1])
            listed = ", ".join(str(seed) for seed, _ in members)
            items.append(
                _item(
                    f"coding-{unit}-{members[0][0]}",
                    "coding",
                    unit,
                    list(kind),
                    [path.name for _, path in members],
                    f"Why did this rebuild of {unit.split('.', 1)[-1]} fail? This case stands for "
                    f"{len(members)} of {len(mine)} failed "
                    f"run{'s' if len(mine) > 1 else ''} "
                    f"(seed{'s' if len(members) > 1 else ''} {listed}).",
                    _evidence(spec, unit, case),
                    words.CODING,
                )
            )
    return items
