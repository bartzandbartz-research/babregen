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

import json
import os
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import babregen._git as _git  # noqa: PLR0402 - the check reads "from babregen import" as the root package
from babregen import __version__
from babregen._tools import ConfigurationError, read_toml, write_atomic
from babregen.account import counts
from babregen.changes import changes_left
from babregen.decide.answers import Answers, read
from babregen.decide.items import coding_items, gate_items
from babregen.decide.suggest import GO, pending, unscored
from babregen.limits import next_run
from babregen.limits import waiting as runs_waiting
from babregen.spec import RegenSpec, SpecError, load_spec
from babregen.start import next_step
from babregen.studyfacts import (
    DEVIATIONS,
    MISSING,
    StudyFacts,
    failed_runs,
    find_results,
    machine_hours,
    outcomes,
    read_deviations,
    study_changes,
    study_facts,
)
from babregen.studyplan import Arm, StudyPlan, UiConfig, load_ui, this_machine

__all__ = [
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
    "changes",
    "archive",
    "share",
    "advice",
    "gate",
    "coding",
    "account",
    "improve",
    "suggestions",
    "recheck",
    "done",
)
"""The places of the walk in their order. `position` never gives ``model``: whether a model
is loaded is not held by a file, and the walk loads it where it needs it."""

_STATE = "regen/runs/state.json"
_TRIES = 3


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
        run (tuple[Arm, int] | None): The arm and the seed of the next rebuild.
        items (tuple[dict[str, object], ...]): The open questions of a stop.
        queued (int): The open judgements that come after those of `items`.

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
    run: tuple[Arm, int] | None = None
    items: tuple[dict[str, object], ...] = ()
    queued: int = 0


def _items(
    spec: RegenSpec, study: Path, facts: StudyFacts, plan: StudyPlan, answers: Mapping
) -> tuple[tuple[str, list[dict[str, object]]], ...]:
    """The questions of the gate and of the coding, answered or not."""
    reports = {u: read_toml(spec.root / facts.reports[u]) for u in plan.units}
    return (
        ("gate", gate_items(spec, reports, answers)),
        ("coding", coding_items(spec, failed_runs(study, facts, plan))),
    )


def _rebuild(
    root: Path, ui: UiConfig, spec: RegenSpec, facts: StudyFacts, machine: int
) -> Position | None:
    """The next rebuild of this machine, or the fault of a seed that stayed aborted."""
    plan = ui.plan
    assert plan is not None
    blocks = read_deviations(root / ui.study_dir / DEVIATIONS)
    results = {arm: _outcomes(facts, blocks, plan, arm) for arm in plan.arms}
    hours = machine_hours(facts, plan)[machine]
    found = next_run(plan.arms, results, plan.limits, hours, machine, plan.machines)
    if found is None:
        return None
    arm, seed = found
    label = plan.label(arm.model)
    aborted = [
        record
        for _, record in facts.arms.get(arm, {}).get(seed, [])
        if record.get("status") == "aborted"
        and record.get("abort_class") != "interrupted"
    ]
    if len(aborted) >= (plan.tries or _TRIES):
        said = str(aborted[-1].get("abort_reason", "no reason is recorded"))
        return Position(
            "fault",
            f"Seed {seed} of {arm.unit} ({arm.bundle}{label and f', {label}'}) was "
            f"aborted {len(aborted)} times. "
            f"The last reason: {said}",
            root,
            spec,
            ui,
            facts,
            run=(arm, seed),
        )
    return Position(
        "rebuilds",
        f"Next: rebuild {arm.unit} with seed {seed}{label and f' by {label}'}.",
        root,
        spec,
        ui,
        facts,
        run=(arm, seed),
    )


def _waited(study: Path, facts: StudyFacts, plan: StudyPlan) -> int:
    """The runs of the other machines that machine 1 still waits for."""
    blocks = read_deviations(study / DEVIATIONS)
    if plan.machines == 1 or any(block["id"] == MISSING for block in blocks):
        return 0
    results = {arm: _outcomes(facts, blocks, plan, arm) for arm in plan.arms}
    return runs_waiting(plan.arms, results, plan.limits, machine_hours(facts, plan), 1)


def _outcomes(
    facts: StudyFacts, blocks: list[dict], plan: StudyPlan, arm: Arm
) -> dict[int, bool | None]:
    """`babregen.studyfacts.outcomes` of one arm of the plan."""
    seeds = facts.arms.get(arm, {})
    return outcomes(seeds, blocks, arm.unit, arm.bundle, plan.label(arm.model))


def position(root: Path, *, advises: bool = True) -> Position:
    """Where the study of the project at `root` stands.

    Args:
        root: The project root.
        advises: Whether a model can give an advice here; without one there is no
            place ``advice``.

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
        said = "This project has no git commit yet. Commit its files with git."
        return Position("fault", said, root, spec, ui)
    files = ("regen/ui.toml", f"regen/decisions/{ui.protocol}.toml")
    planned = ui.plan is not None and ui.plan.units
    if not (planned and all(_git.is_committed_clean(root, f) for f in files)):
        return Position("plan", "Next: the plan of a study.", root, spec, ui)
    plan, study = ui.plan, root / ui.study_dir
    assert plan is not None
    facts = study_facts(find_results(root, ui.study_dir), ui.study_dir, plan)

    def at(place: str, headline: str, **more: object) -> Position:
        return Position(place, headline, root, spec, ui, facts, **more)  # type: ignore[arg-type]

    mine = this_machine(study, plan)
    if mine is None:
        said = f"The plan splits the seeds over {plan.machines} machines."
        return at("share", f"{said} Which one is this?")
    if facts.wrong:
        return at(
            "fault",
            f"A control has the wrong verdict: {'; '.join(facts.wrong)}. Repair the "
            f"evaluations or the module, commit and delete {ui.study_dir}/controls.",
        )
    # the machine that froze the study, number 1, alone tries the evaluations
    controls = plan.controls if mine == 1 else ()
    if missing := tuple(c.name for c in controls if c.name not in facts.controls):
        return at("controls", f"Next: {len(missing)} controls.", names=missing)
    units = plan.units if mine == 1 else ()
    if missing := tuple(u for u in units if u not in facts.reports):
        return at("mutation", "Next: the planted faults.", names=missing)
    if (found := _rebuild(root, ui, spec, facts, mine)) is not None:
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
    if left := changes_left(root, ui.study_dir, plan):
        return at("changes", "Next: try the planned changes.", names=left)
    if changed := tuple(study_changes(root, ui.study_dir)):
        return at("archive", "Next: commit the results.", names=changed)
    if mine > 1:
        said = f"This machine is number {mine} of {plan.machines}."
        return at("share", f"{said} It has run its share and committed it.")
    if count := _waited(study, facts, plan):
        return at(
            "share",
            f"This machine has run its share. Up to {count} run{'s' if count > 1 else ''} "
            "of the other machines are not here yet.",
        )
    stored = read(study)
    answers = stored.decisions
    every = _items(spec, study, facts, plan, answers)
    groups = [
        (place, tuple(i for i in items if i["id"] not in answers))
        for place, items in every
    ]
    # a change that is asked singly has the advice of its place
    if advises and (
        unadvised := tuple(
            i
            for _, waiting in groups
            for i in waiting
            if "group" not in i and i["id"] not in stored.advice
        )
    ):
        return at(
            "advice",
            f"Next: an advice of the model for {len(unadvised)} questions.",
            items=unadvised,
        )
    for place, waiting in groups:
        if waiting:
            queued = sum(len(w) for p, w in groups if p != place)
            said = f"{len(waiting)} questions wait for you."
            return at(place, said, items=waiting, queued=queued)
    listed = {str(i["id"]): i for _, items in every for i in items}
    if found := _suggesting(stored, listed, advises):
        place, headline, items = found
        return at(place, headline, items=items)
    if due := unscored(spec, study, answers, stored.suggestions):
        names = tuple(run.path.name for _, _, run in due)
        return at("recheck", "Next: score the accepted rebuilds again.", names=names)
    return at("done", "The study is complete.")


def _suggesting(
    stored: Answers, items: Mapping[str, dict[str, object]], advises: bool
) -> tuple[str, str, tuple[Mapping[str, object], ...]] | None:
    """What the answers still leave to suggest or to ask about a suggestion: the place,
    its headline and the questions or suggestions that wait there."""
    left = tuple(
        items[ident]
        for ident in pending(stored.decisions, stored.suggestions)
        if ident in items
    )
    if advises and left:
        headline = f"Next: suggestions for {len(left)} of your answers."
        return ("improve" if GO in stored.decisions else "account"), headline, left
    waiting = tuple(
        dict(block) | {"item": items.get(str(block["for"]), {})}
        for block in stored.latest
        if not block["problem"] and block["id"] not in stored.decisions
    )
    if waiting:
        headline = f"{len(waiting)} suggestions wait for you."
        return "suggestions", headline, waiting
    return None


def _results(found: Position) -> dict[str, object]:
    """The counts of the study as the document shows them."""
    facts, ui = found.facts, found.ui
    if facts is None or ui is None or ui.plan is None:
        return {"controls": None, "mutation": [], "units": [], "advice": None}
    return counts(found.root, ui, facts)


def document(
    found: Position,
    *,
    headline: str = "",
    place: str = "",
    model: Mapping[str, object] | None = None,
    running: Mapping[str, object] | None = None,
    decision: Mapping[str, object] | None = None,
    account: Mapping[str, str] | None = None,
    status: str = "",
) -> dict[str, object]:
    """The state of a study as one object, which JSON can hold.

    Args:
        found: Where the study stands.
        headline: The sentence for the person; that of `found` if empty.
        place: The place; that of `found` if empty.
        model: The loaded model.
        running: What runs now.
        decision: The question that waits for the person.
        account: The account of a finished study, with its ``text``.
        status: One sentence that says what is done at this place of the walk.

    Returns:
        dict[str, object]: ``format``, ``written_at``, ``babregen``, ``project``,
            ``study``, ``place``, ``headline``, ``status``, ``pid``, ``steps``, ``model``,
            ``running``, ``decision``, ``account`` and ``results``.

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
        "format": 2,
        "written_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "babregen": __version__,
        "project": found.spec.architecture.package if found.spec else "",
        "study": found.ui.study if found.ui and found.facts else "",
        "place": place,
        "headline": headline or found.headline,
        "status": status,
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
        "account": account and dict(account),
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
