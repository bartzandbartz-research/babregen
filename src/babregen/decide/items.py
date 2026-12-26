# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The questions that a study asks a person, with their evidence.

A question, an item, is one place of a unit at which mutants survived (`gate_items`) or one
kind of failure of a unit (`coding_items`). Both are built from the records, the reports and
the run directories, so that they can be built from an archive without its plan. An item
holds its evidence, and under ``material`` the whole texts that a model reads
(`babregen.decide.advice`). With an advice that names lines, `advised` gives the evidence
that shows these lines with `AROUND` lines before and after them. A piece that shows a part
of a function or of the records holds the whole under ``text``, and says under ``unfold``
what a view calls it.
"""

from __future__ import annotations

import ast
import difflib
import re
from collections.abc import Mapping, Sequence
from pathlib import Path

from babregen._tools import ConfigurationError
from babregen.context import build_context
from babregen.decide import runs, words
from babregen.decide.place import AROUND, excerpt, numbered, place, split_lines
from babregen.limits import KINDS_ASKED
from babregen.spec import IntentItem, RegenSpec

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
        "needs_reason": True,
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


def _changed(diff: str) -> str:
    """Of a diff, the removed and the added lines alone: the code is shown above it."""
    return "\n".join(
        row
        for row in diff.split("\n")
        if row[:1] in "-+" and row[:3] not in ("---", "+++") and row
    )


def _demands(intents: Sequence[IntentItem]) -> dict[str, object]:
    """The intent items `intents` as a piece of evidence."""
    return _shown(
        "What the records demand",
        "text",
        "\n".join(f"{i.id}: {i.invariant.strip()}" for i in intents),
        short="\n".join(f"{i.id}: {' '.join(i.invariant.split())}" for i in intents),
        wrap=3,
        unfold="The whole records",
    )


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
                marked: set[int] = set()
                for m in group:  # of an ``if``, the condition changed, not the block
                    last = "line" if m.get("operator") == "condition" else "end_line"
                    marked.update(range(m["line"], m.get(last, m["line"]) + 1))
                first, code = excerpt(source, marked)
                names = [str(m["id"]) for m in group]
                here = _shown(
                    words.marks("The code", "changed"),
                    "code",
                    code,
                    module,
                    first,
                    unfold="The whole function",
                )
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
                    + ".",
                    [here]
                    + [
                        _shown(
                            f"Change {m['id']}",
                            "diff",
                            str(m.get("diff", "")),
                            short=_changed(str(m.get("diff", ""))),
                        )
                        for m in group
                    ]
                    + (
                        [_demands(intents)]
                        if (intents := spec.units[unit].intent)
                        else []
                    ),
                    words.GATE,
                    {
                        "records": records,
                        "module": (module, source),
                        "changes": [
                            {
                                key: m.get(key, "")
                                for key in (
                                    "id",
                                    "line",
                                    "original",
                                    "mutated",
                                    "diff",
                                )
                            }
                            for m in group
                        ],
                    },
                )
                item["ids"] = [i.id for i in spec.units[unit].intent]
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
        shown.append(_demands(named))
    final = run.final
    candidate = runs.candidate_file(run, final.n) if final else None
    if candidate is not None:
        before = runs.file_at(spec.root, run.base, spec.units[unit].path)
        texts = [before.splitlines(), candidate.read_text("utf-8").splitlines()]
        near = [[x.rstrip() for x in text if x.strip()] for text in texts]
        full, few = (
            list(
                difflib.unified_diff(a, b, "original", "rebuild", lineterm="", n=AROUND)
            )
            for a, b in (texts, near)
        )
        few = ["@@" if x.startswith("@@") else x for x in few]  # no true numbers
        if len(few) > 60:
            few[60:] = [f"... {len(few) - 60} more lines"]
        shown.append(
            _shown(
                "The rebuild against the original",
                "diff",
                "\n".join(full),
                path=str(candidate.relative_to(spec.root)),
                against=spec.units[unit].path,
                short="\n".join(few)
                or "Only blank lines and spaces at line ends differ.",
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


def _section(lines: list[str], at: int) -> tuple[int, int]:
    """The first and the last line of the ``##`` or ``###`` section of a bundle that
    holds the line `at`."""
    heads = [n for n, x in enumerate(lines, 1) if x.startswith(("## ", "### "))]
    start = max((n for n in heads if n <= at), default=1)
    return start, min((n for n in heads if n > at), default=len(lines) + 1) - 1


def _heading(lines: list[str], first: int) -> str:
    """The nearest ``##`` or ``###`` heading above the line `first` of a bundle."""
    for line in reversed(lines[:first]):
        if line.startswith(("## ", "### ")):
            said = line.lstrip("#").strip().split(" (")[0]
            return said[0].lower() + said[1:] if said.startswith("Public") else said
    return "the start of the bundle"


def advised(
    item: Mapping[str, object], advice: Mapping[str, object]
) -> list[dict[str, object]]:
    """The evidence of a question whose advice names lines.

    Args:
        item: The question, as `gate_items` or `coding_items` gives it.
        advice: The advice, with the line ranges ``module``, ``original`` and
            ``records`` that passed their check, each a pair of first and last line.

    Returns:
        list[dict[str, object]]: The code, the changes of a gate or the failed
            evaluations of a coding, and the records, each passage with `AROUND` lines
            around it; the evidence of the item itself if the advice names no line.

    Examples:
        ```{python}
        from babregen.decide.items import advised

        print(advised({"evidence": []}, {"reason": "..."}))
        ```
    """
    ranges = {k: advice[k] for k in ("module", "original", "records") if k in advice}
    if "module" not in ranges:  # an original alone gives nothing to compare with
        ranges.pop("original", None)
    if not ranges:
        return item["evidence"]  # type: ignore[return-value]
    material: dict = item["material"]  # type: ignore[assignment]
    gate = item["place"] == "gate"
    changes = material.get("changes", [])
    changed = {int(c["line"]) for c in changes}

    def named(key: str) -> range:
        first, last = ranges[key]  # type: ignore[misc]
        return range(int(first), int(last) + 1)

    def code(key: str, title: str, what: str, file: str, path: str) -> dict:
        source, lines = material[key][1], named(key)
        marked, also = (changed, lines) if changed else (lines, ())
        try:
            start, whole = excerpt(source, marked, also)
            few = _window(source, start, whole, {*marked, *also})
        except SyntaxError:  # a rebuild that is no Python is shown as text
            rows = split_lines(source)
            low = max(lines[0] - AROUND, 1)
            whole = numbered(rows, marked, 1, len(rows))
            few = numbered(rows, marked, low, min(lines[-1] + AROUND, len(rows)))
        more = {"path": path, "short": few, "unfold": "The whole function"}
        return _shown(words.marks(title, what), "code", whole, file, lines[0], **more)

    shown = []
    if "module" in ranges:
        name = material["module"][0]
        # of a gate the module of the project, of a coding the rebuild of the run
        if gate:
            shown.append(code("module", "The code", "changed", name, name))
        else:
            path = (list(material.get("paths", ()))[1:] or [""])[0]
            title = f"The rebuild ({name})"
            shown.append(code("module", title, "named", "", path))
    if "original" in ranges:
        name = material["original"][0]
        shown.append(code("original", "The original", "named", name, name))
    if changes:
        said = [
            f"{c['id']}, line {c['line']}: "
            + (
                f"{' '.join(str(c['original']).split())} becomes "
                f"{' '.join(str(c['mutated']).split())}"
                if c["original"]
                else " ".join(_changed(str(c["diff"])).split())
            )
            for c in changes
        ]
        if len(said) > 3:
            said[2:] = [f"and {len(said) - 2} more"]
        shown.append(_shown("The changes", "diff", "\n".join(said)))
    if "records" in ranges:
        rows = split_lines(material["records"])
        lines = named("records")
        start, end = _section(rows, lines[0])
        end = max(end, lines[-1])
        title = f"The records, {_heading(rows, lines[0])}"
        bundle = (material.get("paths") or [""])[0]  # a gate has no file of them
        low, high = max(lines[0] - AROUND, start), min(lines[-1] + AROUND, end)
        shown.append(
            _shown(
                words.marks(title, "named"),
                "code",
                numbered(rows, lines, start, end),
                "",
                lines[0],
                path=bundle,
                short=numbered(rows, lines, low, high),
                wrap=8,
                unfold="The whole section of the records",
            )
        )
    else:
        shown += [e for e in item["evidence"] if e["title"] == "What the records demand"]  # type: ignore[attr-defined]
    if failed := material.get("failed"):
        name = re.sub(r"\[.*\]$", "", failed[0][0]).rsplit("::", 1)[-1]
        more = f" and {len(failed) - 1} more" if len(failed) > 1 else ""
        shown.append(_shown("What failed", "text", name + more, inline=True))
    return shown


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
                    _evidence(spec, unit, case),
                    words.CODING,
                    _material(spec, unit, case),
                )
                | {"seed": seed, "model": model}
                | {"ids": [i.id for i in spec.units[unit].intent]}
            )
    return items
