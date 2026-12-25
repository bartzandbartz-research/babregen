# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Where a study stands: derived from the files, and written as one document.

`position` reads the records, ``regen/ui.toml``, the study directory and git, and names the
place of the walk (`babregen.walk`) with what is left to do there. It reads nothing else, so
a study that was interrupted, moved to another machine or changed by hand is read as it is.
`document` puts the same facts into one JSON object, which `write` stores in
``regen/runs/state.json`` for whoever shows the study. The stored file is never read to
decide what to do, and it is never committed.

The places, in their order, are `PLACES`. ``fault`` is one more: something that a person
has to repair or decide before the walk can go on.
"""

from __future__ import annotations

import ast
import difflib
import json
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import babregen._git as _git  # noqa: PLR0402 - the check reads "from babregen import" as the root package
from babregen import __version__
from babregen._tools import ConfigurationError, read_toml, write_atomic
from babregen.limits import Course, course, estimate, next_run, sentence
from babregen.review import gate, runs, vocab
from babregen.spec import RegenSpec, SpecError, load_spec
from babregen.start import next_step
from babregen.studyfacts import (
    DEVIATIONS,
    StudyFacts,
    find_results,
    outcomes,
    past_stop,
    read_deviations,
    study_changes,
    study_facts,
)
from babregen.studyplan import StudyPlan, UiConfig, load_ui

__all__ = [
    "ANSWERS",
    "ONE_BY_ONE",
    "PLACES",
    "Position",
    "document",
    "position",
    "write",
]

PLACES = (
    "setup",
    "model",
    "plan",
    "controls",
    "mutation",
    "rebuilds",
    "rescore",
    "archive",
    "gate",
    "coding",
    "done",
)
"""The places of the walk in their order. `position` never gives ``model``: whether a model
is loaded is not held by a file, and the walk loads it where it needs it."""

ANSWERS = "decisions.toml"
"""The file of the answers of a person, directly below the study directory."""

_STATE = "regen/runs/state.json"
_TRIES = 3
ONE_BY_ONE = "one by one"
"""The answer at the gate that asks the changes of a place singly."""


@dataclass(frozen=True)
class Position:
    """A place of the walk and what is left to do there.

    Attributes:
        place (str): One of `PLACES`, or ``fault``.
        headline (str): One sentence for the person.
        root (Path): The project root.
        spec (RegenSpec | None): The records, if they load.
        ui (UiConfig | None): ``regen/ui.toml``, if it loads.
        facts (StudyFacts | None): What the study directory holds, once it is frozen.
        names (tuple[str, ...]): The controls, units or files that wait at this place.
        run (tuple[str, str, int] | None): Unit, bundle and seed of the next rebuild.
        items (tuple[dict[str, object], ...]): The open questions of a stop.

    Examples:
        ```{python}
        from pathlib import Path

        from babregen.state import Position

        print(Position("setup", "There is no regen/architecture.toml.", Path(".")).place)
        ```
    """

    place: str
    headline: str
    root: Path
    spec: RegenSpec | None = None
    ui: UiConfig | None = None
    facts: StudyFacts | None = None
    names: tuple[str, ...] = ()
    run: tuple[str, str, int] | None = None
    items: tuple[dict[str, object], ...] = ()


def _answers(study: Path) -> dict[str, dict]:
    """The answers of the person by the id of the question."""
    path = study / ANSWERS
    if not path.is_file():
        return {}
    return {str(b.get("id")): b for b in read_toml(path).get("decision", [])}


def _item(
    ident: str,
    place: str,
    unit: str,
    names: list[str],
    members: list[str],
    question: str,
    evidence: list[dict[str, object]],
    terms: tuple[vocab.Term, ...],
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


def _gate_items(
    spec: RegenSpec, facts: StudyFacts, plan: StudyPlan, answers: Mapping[str, dict]
) -> list[dict[str, object]]:
    """One question for each place of a unit at which mutants survived."""
    items = []
    for unit in plan.units:
        report = read_toml(spec.root / facts.reports[unit])
        alive = [m for m in report.get("mutant", []) if not m.get("killed")]
        if not alive:
            continue
        module = str(report["module"])
        source = runs.file_at(spec.root, str(report["base"]), module)
        places: dict[tuple[int, ...], list[dict]] = {}
        for mutant in alive:
            places.setdefault(gate.place(source, int(mutant["line"])), []).append(
                mutant
            )
        for lines, members in sorted(places.items()):
            ident = f"gate-{unit}-{lines[0]}"
            one = answers.get(ident, {}).get("answer") == ONE_BY_ONE
            for group in [[m] for m in members] if one else [members]:
                marked: set[int] = set()
                for m in group:  # of an ``if``, the condition changed, not the block
                    last = "line" if m.get("operator") == "condition" else "end_line"
                    marked.update(range(m["line"], m.get(last, m["line"]) + 1))
                first, code = gate.excerpt(source, marked)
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
                    vocab.RATINGS,
                )
                if len(group) > 1:
                    item["options"].append(  # type: ignore[union-attr]
                        {
                            "key": ONE_BY_ONE,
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


def _coding_items(
    spec: RegenSpec, study: Path, facts: StudyFacts, plan: StudyPlan
) -> list[dict[str, object]]:
    """One question for each kind of failure of a unit under the full bundle."""
    blocks = read_deviations(study / DEVIATIONS)
    items = []
    for unit, bundle in plan.arms:
        if bundle != "full":  # the records that the model never saw cannot be blamed
            continue
        seeds = facts.arms.get((unit, bundle), {})
        results = outcomes(seeds, blocks, unit, bundle)
        past = past_stop(results, plan.limits)
        failed = [
            (seed, name)
            for seed, tries in sorted(seeds.items())
            if seed not in past and results.get(seed) is False
            for name, record in tries
            if record.get("accepted") is False
        ]
        kinds: dict[tuple[str, ...], list[tuple[int, str]]] = {}
        for seed, name in failed:
            kind = runs.failure_kind(runs.read_run(study / name))
            kinds.setdefault(kind, []).append((seed, name))
        for kind, members in kinds.items():
            case = runs.read_run(study / members[0][1])
            listed = ", ".join(str(seed) for seed, _ in members)
            items.append(
                _item(
                    f"coding-{unit}-{members[0][0]}",
                    "coding",
                    unit,
                    list(kind),
                    [name for _, name in members],
                    f"Why did this rebuild of {unit.split('.', 1)[-1]} fail? This case stands for "
                    f"{len(members)} of {len(failed)} failed "
                    f"run{'s' if len(failed) > 1 else ''} "
                    f"(seed{'s' if len(members) > 1 else ''} {listed}).",
                    _evidence(spec, unit, case),
                    vocab.CODINGS,
                )
            )
    return items


def _rebuild(
    root: Path, ui: UiConfig, spec: RegenSpec, facts: StudyFacts
) -> Position | None:
    """The next rebuild, or the fault of a seed that stayed aborted."""
    plan = ui.plan
    assert plan is not None
    blocks = read_deviations(root / ui.study_dir / DEVIATIONS)
    results = {
        arm: outcomes(facts.arms.get(arm, {}), blocks, *arm) for arm in plan.arms
    }
    found = next_run(plan.arms, results, plan.limits, facts.hours)
    if found is None:
        return None
    (unit, bundle), seed = found
    aborted = [
        record
        for _, record in facts.arms.get((unit, bundle), {}).get(seed, [])
        if record.get("status") == "aborted"
        and record.get("abort_class") != "interrupted"
    ]
    if len(aborted) >= (plan.tries or _TRIES):
        said = str(aborted[-1].get("abort_reason", "no reason is recorded"))
        return Position(
            "fault",
            f"Seed {seed} of {unit} ({bundle}) was aborted {len(aborted)} times. "
            f"The last reason: {said}",
            root,
            spec,
            ui,
            facts,
            run=(unit, bundle, seed),
        )
    return Position(
        "rebuilds",
        f"Next: rebuild {unit} with seed {seed}.",
        root,
        spec,
        ui,
        facts,
        run=(unit, bundle, seed),
    )


def position(root: Path) -> Position:
    """Where the study of the project at `root` stands.

    Args:
        root: The project root.

    Returns:
        Position: The place and what is left to do there.

    Raises:
        ConfigurationError: If a file of the study cannot be read or git fails.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen.state import position

        with TemporaryDirectory() as tmp:
            found = position(Path(tmp))
            print(found.place, "-", found.headline)
        ```
    """
    step = next_step(root)
    if step.command:
        return Position("setup", f"{step.why} Run: {step.command}", root)
    try:
        spec = load_spec(root)
        ui = load_ui(root)
    except (SpecError, ConfigurationError) as exc:
        return Position("fault", f"A file cannot be read: {exc}", root)
    if _git.run(root, "rev-parse", "--verify", "-q", "HEAD").returncode != 0:
        said = (
            "This project has no git commit yet. Commit its files with git, "
            "then type babregen again."
        )
        return Position("fault", said, root, spec, ui)
    files = ("regen/ui.toml", f"regen/decisions/{ui.protocol}.toml")
    planned = ui.plan is not None and ui.plan.units
    if not (planned and all(_git.is_committed_clean(root, f) for f in files)):
        return Position("plan", "Next: the plan of a study.", root, spec, ui)
    plan, study = ui.plan, root / ui.study_dir
    assert plan is not None
    facts = study_facts(find_results(root, ui.study_dir), ui.study_dir, root, plan)

    def at(place: str, headline: str, **more: object) -> Position:
        return Position(place, headline, root, spec, ui, facts, **more)  # type: ignore[arg-type]

    if facts.wrong:
        return at(
            "fault",
            f"A control has the wrong verdict: {'; '.join(facts.wrong)}. Repair the "
            f"evaluations or the module, commit, delete {ui.study_dir}/controls and "
            "type babregen again.",
        )
    if missing := tuple(c.name for c in plan.controls if c.name not in facts.controls):
        return at("controls", f"Next: {len(missing)} controls.", names=missing)
    if missing := tuple(u for u in plan.units if u not in facts.reports):
        return at("mutation", "Next: the planted faults.", names=missing)
    if (found := _rebuild(root, ui, spec, facts)) is not None:
        return found
    if facts.differ:
        return at(
            "fault",
            f"Scored again, {len(facts.differ)} runs have another result: "
            f"{', '.join(facts.differ)}. An evaluation may not give the same answer "
            "twice.",
        )
    if left := tuple(name for name in facts.verdicts if name not in facts.kept):
        return at("rescore", "Next: score every final module again.", names=left)
    if changed := tuple(study_changes(root, ui.study_dir)):
        return at("archive", "Next: commit the results.", names=changed)
    answers = _answers(study)
    for place, items in (
        ("gate", _gate_items(spec, facts, plan, answers)),
        ("coding", _coding_items(spec, study, facts, plan)),
    ):
        if waiting := tuple(i for i in items if i["id"] not in answers):
            return at(place, f"{len(waiting)} questions wait for you.", items=waiting)
    return at("done", "The study is complete.")


def _results(found: Position) -> dict[str, object]:
    """The counts of the study as the document shows them."""
    facts, ui = found.facts, found.ui
    empty: dict[str, object] = {"controls": None, "mutation": [], "units": []}
    if facts is None or ui is None or ui.plan is None:
        return empty
    plan, study = ui.plan, found.root / ui.study_dir
    blocks = read_deviations(study / DEVIATIONS)
    mutation = []
    for unit in plan.units:
        if unit not in facts.reports:
            continue
        report = read_toml(found.root / facts.reports[unit])
        mutation.append(
            {
                "unit": unit,
                "planted": report.get("planted"),
                "killed": report.get("killed"),
                "survivors": facts.mutated[unit],
            }
        )
    units = []
    for unit, bundle in plan.arms:
        results = outcomes(facts.arms.get((unit, bundle), {}), blocks, unit, bundle)
        reached: Course = course(results, plan.limits, facts.hours >= plan.limits.hours)
        rate = estimate(reached) if reached.stop != "open" else None
        units.append(
            {
                "unit": unit,
                "bundle": bundle,
                "runs": reached.runs,
                "failed": reached.failed,
                "stop": reached.stop,
                "rate": rate and rate.rate,
                "low": rate and rate.low,
                "high": rate and rate.high,
                "sentence": sentence(reached),
            }
        )
    right = len(facts.controls) - len(facts.wrong)
    return {
        "controls": {"right": right, "planned": len(plan.controls)},
        "mutation": mutation,
        "units": units,
    }


def document(
    found: Position,
    *,
    headline: str = "",
    place: str = "",
    model: Mapping[str, object] | None = None,
    running: Mapping[str, object] | None = None,
    decision: Mapping[str, object] | None = None,
) -> dict[str, object]:
    """The state of a study as one object, which JSON can hold.

    Args:
        found: Where the study stands.
        headline: The sentence for the person; that of `found` if empty.
        place: The place; that of `found` if empty.
        model: The loaded model.
        running: What runs now.
        decision: The question that waits for the person.

    Returns:
        dict[str, object]: ``format``, ``written_at``, ``babregen``, ``project``,
            ``study``, ``place``, ``headline``, ``pid``, ``steps``, ``model``,
            ``running``, ``decision`` and ``results``.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen.state import document, position

        with TemporaryDirectory() as tmp:
            made = document(position(Path(tmp)))
            print(made["place"], made["steps"][0])
        ```
    """
    place = place or found.place
    reached = PLACES.index(place) if place in PLACES else -1
    if place == "fault" and found.facts is None:
        reached = 0
    return {
        "format": 1,
        "written_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "babregen": __version__,
        "project": found.spec.architecture.package if found.spec else "",
        "study": found.ui.study if found.ui and found.facts else "",
        "place": place,
        "headline": headline or found.headline,
        "pid": os.getpid(),
        "steps": [
            {
                "name": name,
                "status": (
                    "done"
                    if n < reached or place == "done"
                    else "running" if n == reached else "open"
                ),
            }
            for n, name in enumerate(PLACES[:-1])
        ],
        "model": model and dict(model),
        "running": running and dict(running),
        "decision": decision and dict(decision),
        "results": _results(found),
    }


def write(root: Path, made: Mapping[str, object]) -> None:
    """Store the document `made` as ``regen/runs/state.json`` of the project at `root`.

    A project without ``regen/architecture.toml`` gets no file.

    Args:
        root: The project root.
        made: The document, as `document` gives it.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import make_sample_repo
        from babregen.state import write

        with TemporaryDirectory() as tmp:
            root = make_sample_repo(Path(tmp) / "demo")
            write(root, {"place": "plan"})
            print((root / "regen/runs/state.json").read_text().strip())
        ```
    """
    if not (root / "regen" / "architecture.toml").is_file():
        return
    path = root / _STATE
    path.parent.mkdir(parents=True, exist_ok=True)
    write_atomic(path, (json.dumps(made) + "\n").encode("utf-8"))
