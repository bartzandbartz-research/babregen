# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""A study proposed from the records, and frozen before its first result.

`propose` fills a plan: the units with durable evaluations, the controls that the tool can
make by itself, the limits of the stopping rule and the model. The clauses of the protocol are
written from that plan, so the two cannot differ. `freeze` writes plan and
record, commits them with their paths named and tags the commit. Nothing is pushed.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path

import babregen._git as _git  # noqa: PLR0402 - the check reads "from babregen import" as the root package
from babregen._tools import ConfigurationError
from babregen.checks import run_checks
from babregen.graph import unit_nodes
from babregen.limits import KINDS_ASKED
from babregen.spec import RegenSpec, load_spec
from babregen.studyplan import (
    MACHINE,
    Control,
    Generator,
    Model,
    StudyPlan,
    UiConfig,
    load_ui,
    set_machine,
    write_ui,
)
from babregen.write import new_decision

__all__ = ["freeze", "propose"]

_IGNORE = "regen/runs/.gitignore"
_ATTEMPTS = 3
_MUTATE_TIMEOUT = 60


def _free_name(spec: RegenSpec) -> str:
    """The first of ``study``, ``study-2``, ... that has no directory and no record."""
    k = 1
    while True:
        name = "study" if k == 1 else f"study-{k}"
        if (
            not (spec.root / "regen" / "runs" / name).exists()
            and f"{name}-protocol" not in spec.decisions
        ):
            return name
        k += 1


def propose(
    spec: RegenSpec, generators: Sequence[Generator], *, units: Sequence[str] = ()
) -> UiConfig:
    """The study that the tool proposes, as the content of ``regen/ui.toml``.

    A plan that the file holds already is kept and completed. Otherwise the plan has every
    unit with durable evaluations, the full bundle and the default limits. A unit without a
    control gets two: its module, which must be accepted, and the docstring of the module
    alone, which must be rejected. Nothing is written.

    Args:
        spec: The loaded spec.
        generators: One generator for each model that rebuilds: the model and its
            settings. The settings of the first are those of the study.
        units: The units that the person chose; those of the plan or all if empty.

    Returns:
        UiConfig: The protocol record, the study directory and the plan.

    Raises:
        ConfigurationError: If no unit has durable evaluations.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import load_spec, make_sample_repo
        from babregen.freeze import propose
        from babregen.studyplan import Generator

        with TemporaryDirectory() as tmp:
            spec = load_spec(make_sample_repo(Path(tmp) / "demo"))
            ui = propose(spec, [Generator(model="m")])
            print(ui.study, ui.protocol, ui.plan.units)
            print([c.name for c in ui.plan.controls])
        ```
    """
    ui = load_ui(spec.root)
    old = ui.plan if ui.plan and ui.plan.units else None
    if old is None:
        name = _free_name(spec)
        ui = UiConfig(protocol=f"{name}-protocol", study=name)
    plan = old or StudyPlan()
    chosen = tuple(units) or plan.units
    chosen = chosen or tuple(n for n, u in spec.units.items() if u.evaluations)
    if not chosen:
        raise ConfigurationError(
            "no unit has durable evaluations, so there is nothing to study; "
            "babregen unit MODULE drafts them"
        )
    controls = [c for c in plan.controls if c.unit in chosen]
    for unit in chosen:
        if not any(c.unit == unit for c in controls):
            stem = unit.split(".", 1)[-1]
            controls += [
                Control(f"{stem}-positive", unit, "accepted", "module"),
                Control(f"{stem}-negative", unit, "rejected", "docstring"),
            ]
    return replace(
        ui,
        plan=replace(
            plan,
            units=chosen,
            controls=tuple(controls),
            changes=tuple(c for c in plan.changes if set(c.stale) <= set(chosen)),
            models=tuple(
                Model(g.model, g.model_variant, g.model_sha256) for g in generators
            ),
            generator=replace(
                generators[0].filled(), model="", model_variant="", model_sha256=""
            ),
            attempts=plan.attempts or _ATTEMPTS,
            tries=plan.tries or _ATTEMPTS,
            mutate_timeout=plan.mutate_timeout or _MUTATE_TIMEOUT,
        ),
    )


def _changes_clause(plan: StudyPlan) -> str:
    if not plan.changes:
        return ""
    named = ", ".join(
        f"{c.name} ({' and '.join(c.stale) or 'no unit'})" for c in plan.changes
    )
    return (
        " Then each planned change is applied as a patch to a copy of the project, with "
        "the units that it is expected to make stale in brackets: "
        f"{named}. Each of these units is rebuilt once from the changed copy with seed "
        f"{plan.limits.first_seed} and the first model; these runs are in no arm."
    )


def _protocol(plan: StudyPlan) -> str:
    """Ten numbered clauses in one paragraph, from the plan; a deviation names one."""
    made, limits = plan.generator or Generator().filled(), plan.limits
    models = [
        f"{m.model} (build {m.model_variant or 'none'}, "
        f"SHA-256 {m.model_sha256 or 'not recorded'})"
        for m in plan.models
    ]
    several = len(models) > 1
    clauses = [
        (
            f"The units {', '.join(plan.units)} are rebuilt from the "
            f"{' and the '.join(plan.bundles)} bundle of their records."
        ),
        (
            "Controls before any rebuild: "
            + "; ".join(f"{c.name} must be {c.expected}" for c in plan.controls)
            + ". A control with another verdict stops the study."
        ),
        (
            "The evaluations of each unit are tested with planted faults, with "
            f"{plan.mutate_timeout} seconds for one evaluation run."
        ),
        (
            (
                "The generators are the models "
                if several
                else "The generator is the model "
            )
            + " and ".join(models)
            + f", {'each ' if several else ''}loaded with a context of "
            f"{made.context_length} tokens, with at most {made.max_tokens} tokens and "
            f"{made.session_timeout:g} seconds for a session, temperature {made.temperature}, "
            f"top-p {made.top_p}, top-k {made.top_k}. A run has at most {plan.attempts} "
            "attempts."
        ),
        (
            f"Each unit with each bundle{' and each model' if several else ''} runs seed "
            f"after seed from seed {limits.first_seed} "
            f"and stops at the first of: {limits.failures} failed runs, {limits.runs} runs, "
            f"or {limits.hours:g} machine hours of "
            f"{'each machine' if plan.machines > 1 else 'the whole study'}. All arms "
            "advance together, and a run past the stop is not counted."
            + (
                f" The seeds are dealt out in turn over {plan.machines} machines, so "
                f"that machine k runs the seeds k, k + {plan.machines}, ... of the "
                "range; counting ends at the first missing seed, and a machine other "
                "than number 1 writes its deviations into a file of its own."
                if plan.machines > 1
                else ""
            )
        ),
        (
            f"An aborted run is repeated with its seed, at most {plan.tries} tries, not "
            "counting an interrupted one. A seed that stays aborted is left out only by a "
            "written deviation."
        ),
        "Every final module is scored again, and another result stops the study."
        + _changes_clause(plan),
        (
            "Surviving mutants are rated by place and failed runs of the full bundle by kind "
            f"of failure, one case for each of the {KINDS_ASKED} kinds of a unit with the "
            "most failed runs, over all models; the other kinds are counted only. "
            "Failures under the contract bundle are counted only. Before each question the model mistral-5-nano gives one advice; a "
            "machine with too little memory for it asks without advice. A second answer "
            "comes only when the person asks for it, and so do answers to questions that the "
            "person types, which are counted. The study counts how often an answer "
            "was that of the first advice, which does not show that the advice was right. "
            "The time of the advice does not count against the machine hours."
        ),
        (
            "The failure rate of an arm that stopped at its F-th failure in run n is "
            "(F-1)/(n-1), else the fraction of failed runs, with the Clopper-Pearson "
            "interval of 95 %. A study that the time limit cut is described only."
        ),
        (
            "A deviation from these clauses is written into deviations.toml of the study "
            "when it occurs."
        ),
    ]
    return " ".join(f"({n}) {text}" for n, text in enumerate(clauses, 1))


def freeze(root: Path, ui: UiConfig, approved_by: str) -> str:
    """Write plan and protocol record, commit them and tag the commit.

    On ``main`` or ``master`` the branch ``babregen/<study>`` is made first. What exists
    already is kept, so a freeze that was stopped is finished by the next call, and a
    study that is committed only gets its tag.

    Args:
        root: The project root.
        ui: The content of ``regen/ui.toml``, as `propose` gives it.
        approved_by: Who approved the study, for a new protocol record.

    Returns:
        str: The name of the tag.

    Raises:
        ConfigurationError: If git ignores the runs of the study, the branch exists
            already, the records do not pass their check or git fails.

    Examples:
        ```{python}
        import subprocess
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import load_spec, make_sample_repo
        from babregen.freeze import freeze, propose
        from babregen.studyplan import Generator

        with TemporaryDirectory() as tmp:
            root = make_sample_repo(Path(tmp) / "demo")
            git = ["git", "-c", "user.name=t", "-c", "user.email=t@example.org"]
            for args in (["init", "-q"], ["config", "user.name", "t"],
                         ["config", "user.email", "t@example.org"], ["add", "."],
                         ["commit", "-qm", "i"]):
                subprocess.run([*git, *args], cwd=root, check=True)
            ui = propose(load_spec(root), [Generator(model="m")])
            print(freeze(root, ui, "t"))
        ```
    """
    record = f"regen/decisions/{ui.protocol}.toml"
    tag = f"babregen-{ui.study}-protocol"
    assert ui.plan is not None
    if not all(_git.is_committed_clean(root, p) for p in ("regen/ui.toml", record)):
        probe = f"{ui.study_dir}/run.toml"
        if _git.run(root, "check-ignore", "-q", probe).returncode == 0:
            raise ConfigurationError(
                f"git ignores {ui.study_dir}, so the results could not be committed; "
                "remove that line from .gitignore"
            )
        if _git.out(root, "branch", "--show-current") in ("main", "master"):
            done = _git.run(root, "switch", "-c", f"babregen/{ui.study}")
            if done.returncode != 0:
                raise ConfigurationError(f"git switch: {done.stderr.strip()}")
        write_ui(root, ui)
        if ui.plan.machines > 1:
            set_machine(root / ui.study_dir, 1)  # who freezes is number 1
        if not (root / record).is_file():
            new_decision(
                load_spec(root),
                ui.protocol,
                title=f"Protocol of the study {ui.study}",
                driver="What a study does must be fixed before its first result, so "
                "that no number can move the rules that count it.",
                decision=_protocol(ui.plan),
                approved_by=approved_by,
                cite=True,
            )
        (root / _IGNORE).parent.mkdir(parents=True, exist_ok=True)
        (root / _IGNORE).write_text(
            f"state.json\nwalk.lock\ncase.txt\n{MACHINE}\n", encoding="utf-8"
        )
        spec = load_spec(root)
        for unit in ui.plan.units:
            unit_nodes(spec, unit)  # a unit that the records do not know fails here
        errors = [f for f in run_checks(spec) if f.level == "error"]
        if errors:
            raise ConfigurationError(
                f"babregen check has errors, the first: {errors[0].message}"
            )
        paths = ["regen/ui.toml", record, "regen/architecture.toml", _IGNORE]
        _git.commit(root, paths, f"chore(study): freeze the protocol of {ui.study}")
    if _git.run(root, "rev-parse", "-q", "--verify", f"refs/tags/{tag}").returncode:
        done = _git.run(root, "tag", tag, _git.added_in(root, record))
        if done.returncode != 0:
            raise ConfigurationError(f"git tag {tag}: {done.stderr.strip()}")
    return tag
