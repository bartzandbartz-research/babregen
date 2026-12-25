# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The driver of ``babregen`` without a command: walk a study to the next decision.

`walk` asks `babregen.state.position` where the study stands, does the next thing and asks
again, until a person is needed or nothing is left. It loads the model, proposes a study,
freezes it, scores the controls, plants the faults, rebuilds under the stopping rule, scores
every module again, commits the results and asks the open questions. What it shows and asks
goes through a `View`; `babregen.talk` is the view of the terminal. Every step leaves its
result in files, so a walk that was stopped goes on where the files stand.
"""

from __future__ import annotations

import ast
import contextlib
import fcntl
import io
import json
import os
import shutil
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from itertools import count
from pathlib import Path
from typing import Protocol

import babregen._git as _git  # noqa: PLR0402 - the check reads "from babregen import" as the root package
from babregen._tools import (
    DEFAULT_TIMEOUT,
    ConfigurationError,
    ExternalToolError,
    read_toml,
)
from babregen.commands.add_deviation import append
from babregen.decide.words import ONE_BY_ONE
from babregen.drivers import lms
from babregen.drivers.local import rebuild
from babregen.freeze import freeze, propose
from babregen.judge import base_commit, rescore, score, utc_now
from babregen.limits import TIME_NOTE, course, sentence
from babregen.mutation import mutation_score, score_toml
from babregen.spec import RegenSpec, SpecError, toml_string
from babregen.state import (
    ANSWERS,
    Position,
    document,
    position,
    write,
)
from babregen.studyfacts import (
    find_results,
    hours_used,
    left_out_id,
    outcomes,
    read_deviations,
)
from babregen.studyplan import Control, StudyPlan, write_ui

__all__ = ["Answer", "View", "walk"]

_LOCK = "regen/runs/walk.lock"


@dataclass(frozen=True)
class Answer:
    """What a person answered to a question of the walk.

    Attributes:
        choice (str): The key of the chosen option.
        reason (str): The reason in one line, for a question that asks for it.
        picked (tuple[str, ...]): The keys, for a question that takes several.

    Examples:
        ```{python}
        from babregen.walk import Answer

        print(Answer("gap", "no test calls it with zero"))
        ```
    """

    choice: str
    reason: str = ""
    picked: tuple[str, ...] = ()


class View(Protocol):
    """What shows a study and asks its questions.

    Examples:
        ```{python}
        from babregen.walk import Answer, View

        class Silent:
            def show(self, state: dict[str, object]) -> None: ...
            def ask(self, decision: dict[str, object]) -> Answer | None: ...

        view: View = Silent()
        print(view.ask({}))
        ```
    """

    def show(self, state: dict[str, object]) -> None:
        """Show the state document (`babregen.state.document`)."""

    def ask(self, decision: dict[str, object]) -> Answer | None:
        """Ask a question; None leaves it open."""


def _numbered(*labels: str) -> list[dict[str, str]]:
    return [{"key": str(n), "label": x, "hint": ""} for n, x in enumerate(labels, 1)]


def _question(
    ident: str, place: str, text: str, options: list[dict[str, str]]
) -> dict[str, object]:
    return {
        "id": ident,
        "place": place,
        "question": text,
        "position": 1,
        "total": 1,
        "evidence": [],
        "options": options,
        "needs_reason": False,
        "members": [],
    }


def _short(unit: str, bundle: str = "full") -> str:
    """The unit without the package, with the bundle if it is not the full one."""
    name = unit.split(".", 1)[-1]
    return name if bundle == "full" else f"{name} ({bundle} bundle)"


def _candidate(root: Path, spec: RegenSpec, study: str, control: Control) -> Path:
    """The file that a control scores: made from the module at HEAD, or one that a person
    wrote below the study or tracks under this name."""
    own = root / study / "controls" / "candidates" / f"{control.name}.py"
    if not control.source:
        if own.is_file():
            return own
        listed = _git.out(
            root, "ls-files", f"{control.name}.py", f"*/{control.name}.py"
        ).split()
        if len(listed) != 1:
            raise ConfigurationError(
                f"the control {control.name} has no file: write {own.relative_to(root)}"
            )
        return root / listed[0]
    path = spec.units[control.unit].path
    text = _git.out(root, "show", f"HEAD:./{path}") + "\n"
    if control.source == "docstring":
        text = f'"""{ast.get_docstring(ast.parse(text)) or ""}"""\n'
    own.parent.mkdir(parents=True, exist_ok=True)
    own.write_text(text, encoding="utf-8")
    return own


def _count(number: float, word: str) -> str:
    return f"{number:g} {word}{'' if number == 1 else 's'}"


def _time_hint(root: Path, plan: StudyPlan) -> str:
    """How many seeds the time limit allows, at the minutes that a rebuild took here."""
    assert plan.generator is not None
    seconds: dict[str, list[float]] = {}
    for _, run in find_results(root).runs:
        generator = run.get("generator", {})
        if run.get("status") == "completed" and generator.get("model") == (
            plan.generator.model
        ):
            took = hours_used([run]) * 3600
            if took:
                seconds.setdefault(str(run.get("unit")), []).append(took)
    hours, arms = plan.limits.hours, len(plan.arms)
    if not seconds:
        return (
            f"How many seeds fit into {_count(hours, 'hour')} I cannot say yet: no rebuild of "
            "this project has been timed. One rebuild took 3 to 30 minutes with this "
            f"model, so expect between {int(hours * 60 / (30 * arms))} and "
            f"{min(int(hours * 60 / (3 * arms)), plan.limits.runs)} seeds for each unit."
        )
    every = [s for listed in seconds.values() for s in listed]
    mean = sum(every) / len(every)
    minutes = 0.0
    for unit, _ in plan.arms:
        mine = seconds.get(unit.split(".", 1)[-1])
        minutes += (sum(mine) / len(mine) if mine else mean) / 60
    seeds = int(hours * 60 / minutes)
    said = (
        f"At the {_count(round(mean / 60), 'minute')} that a rebuild took here before, "
        f"one seed of all units takes about {_count(round(minutes), 'minute')}, so about "
        f"{_count(min(seeds, plan.limits.runs), 'seed')} for each unit fit into "
        f"{_count(hours, 'hour')}."
    )
    if seeds < plan.limits.runs:
        said += (
            f" The time limit then ends the study before the {plan.limits.runs} runs."
        )
    return said


class _Walk:
    """One call of `walk`: the loaded model, and a handler for each place."""

    def __init__(self, root: Path, view: View) -> None:
        self.root = root
        self.view = view
        self.found = Position("setup", "", root)
        self.loaded: lms.Loaded | None = None
        self.stopped = ""
        self.chosen: tuple[str, ...] = ()
        self.awake: subprocess.Popen[bytes] | None = None
        self.said: set[str] = set()

    # -- what is shown and asked -------------------------------------------------

    def _document(self, headline: str, **more: object) -> dict[str, object]:
        made = document(
            self.found,
            headline=headline,
            model=self.loaded
            and {
                "name": self.loaded.model.name,
                "variant": self.loaded.variant,
                "sha256": self.loaded.sha256,
                "context_length": self.loaded.context_length,
                "reasons": self.loaded.model.reasons,
                "tokens_per_second": self.loaded.tokens_per_second,
            },
            **more,  # type: ignore[arg-type]
        )
        write(self.root, made)
        return made

    def tell(self, headline: str, **more: object) -> None:
        self.view.show(self._document(headline, **more))

    def once(self, key: str, headline: str) -> None:
        if key not in self.said:
            self.said.add(key)
            self.tell(headline)

    def ask(self, decision: dict[str, object]) -> Answer | None:
        self._document(
            str(decision["question"]), decision=decision, place=decision["place"]
        )
        return self.view.ask(decision)

    def keep_awake(self) -> None:
        if self.awake is None and sys.platform == "darwin":
            tool = shutil.which("caffeinate")
            if tool:
                self.awake = subprocess.Popen([tool, "-i", "-w", str(os.getpid())])

    # -- the model ---------------------------------------------------------------

    def model(self, plan: StudyPlan | None) -> lms.Loaded | None:
        """The loaded model that the plan names, or None if a question stays open."""
        if self.loaded is not None:
            return self.loaded
        named = plan.generator.model if plan and plan.generator else ""
        known = next(
            (m for m in lms.KNOWN.values() if named.startswith(m.prefix)),
            lms.KNOWN[lms.DEFAULT_MODEL],
        )
        self.tell(
            f"Getting the model {known.name} ready in LM Studio. The first time, this "
            "takes a few minutes.",
            place="model",
        )
        agreed: set[str] = set()

        def say(line: str) -> None:  # only the steps that take time are shown
            if " is ready" not in line:
                said = line.removeprefix("model: ")
                self.tell(said[0].upper() + said[1:], place="model")

        while isinstance(
            found := lms.ready(known, agreed=agreed, say=say), lms.Question
        ):
            answer = self.ask(
                _question(
                    f"model-{found.key}",
                    "model",
                    found.text,
                    _numbered(*found.choices),
                )
            )
            if answer is None or answer.choice != "1":
                self.stopped = "model"
                return None
            agreed.add(found.key)
        made = plan.generator if plan else None
        if made and made.model_sha256 and made.model_sha256 != found.sha256:
            raise ConfigurationError(
                f"the study was frozen with the model file {made.model_sha256[:12]}..., "
                f"and LM Studio now gives {found.sha256[:12]}...; load the model of the "
                "protocol, or start a new study"
            )
        self.loaded = found
        self.tell(f"Model loaded: {found.model.name}.", place="model")
        return found

    # -- the places --------------------------------------------------------------

    def setup(self) -> bool:
        self.tell(f"{self.found.headline}\nThen type babregen again.")
        return False

    def plan(self) -> bool:
        root, ui, spec = self.root, self.found.ui, self.found.spec
        assert ui is not None and spec is not None
        record = f"regen/decisions/{ui.protocol}.toml"
        mine = {"regen/ui.toml", "regen/runs/.gitignore", record}
        if (root / record).is_file():
            mine.add("regen/architecture.toml")
        prefix = _git.prefix(root)
        dirty = [
            rel
            for code, path in _git.status_entries(root, ["."])
            if (rel := path.removeprefix(prefix)) not in mine
            and not (code == "??" and rel.startswith("regen/runs/"))
        ]
        if dirty:
            self.tell(
                "A study starts from committed files, and these have changes: "
                f"{', '.join(dirty[:5])}{' and more' if len(dirty) > 5 else ''}.\n"
                "Commit them (or set them aside with git stash), then type babregen "
                "again.",
                place="fault",
            )
            self.stopped = "fault"
            return False
        loaded = self.model(ui.plan)
        if loaded is None:
            return False
        proposed = propose(spec, loaded.generator(), units=self.chosen)
        plan = proposed.plan
        assert plan is not None
        limits = plan.limits
        name = _git.run(root, "config", "user.name").stdout.strip()
        if not name:
            raise ConfigurationError(
                "git knows no name for you, and the protocol of a study names who "
                'approved it: git config user.name "Your Name"'
            )
        units = ", ".join(_short(u) for u in plan.units)
        text = (
            f"I propose a study of {len(plan.units)} "
            f"unit{'s' if len(plan.units) > 1 else ''}: {units}.\n"
            "A rebuild writes a unit anew from its records alone. Each unit is "
            f"rebuilt with seeds {limits.first_seed}, {limits.first_seed + 1}, "
            f"{limits.first_seed + 2}, ... until {limits.failures} runs failed or "
            f"{limits.runs} runs are done. A seed is the number that fixes the random "
            "choices of the model; another seed gives another rebuild.\n"
            f"The study takes at most {_count(limits.hours, 'hour')}. "
            f"{_time_hint(root, plan)}\n"
            "Before the rebuilds I test your evaluations, which takes some minutes. "
            "Keep this machine on and this terminal open.\n"
            "Afterwards I ask you about changes of the code that the evaluations did "
            "not notice, and about failed rebuilds, one case of each kind.\n"
            f"If you start, I write the plan and the protocol record {proposed.protocol}, "
            f"put your name ({name}) on it as the approver and commit both"
            + (
                f" on a new branch babregen/{proposed.study}"
                if _git.out(root, "branch", "--show-current") in ("main", "master")
                else ""
            )
            + ". Nothing is pushed."
        )
        answer = self.ask(
            _question(
                "plan",
                "plan",
                text,
                _numbered(
                    "start this study",
                    "choose the units",
                    "open the plan in the editor",
                    "not now",
                ),
            )
        )
        if answer is None or answer.choice == "4":
            self.tell("Nothing was changed. Type babregen when you want to go on.")
            return False
        if answer.choice == "2":
            every = [n for n, u in spec.units.items() if u.evaluations]
            many = _question(
                "units",
                "plan",
                "Which units? Type their numbers with spaces between them.",
                _numbered(*(_short(u) for u in every)),
            )
            picked = self.ask(many | {"multiple": True})
            if picked is None:
                return False
            self.chosen = tuple(every[int(k) - 1] for k in picked.picked)
            return True
        if answer.choice == "3":
            path = write_ui(root, proposed)
            self.open(
                path,
                f"The plan is in {path.relative_to(root)}. Change it and save it, then "
                "type babregen again. Nothing is frozen yet.",
            )
            return False
        tag = freeze(root, proposed, f"{name}, {datetime.now(UTC):%Y-%m-%d}")
        self.tell(f"The study is frozen and committed (git tag {tag}).")
        return True

    def open(self, path: Path, said: str) -> None:
        """Open a file in the editor, if there is one, and say which file it is."""
        editor = shutil.which("code")
        if editor:
            subprocess.run([editor, "--goto", str(path)], check=False)
        self.tell(said)

    def controls(self) -> bool:
        ui, spec = self.found.ui, self.found.spec
        assert ui is not None and ui.plan is not None and spec is not None
        self.once(
            "controls",
            "First a test of your evaluations: each module as it is must pass, and its "
            "docstring alone must fail.",
        )
        timeout = ui.plan.generator and ui.plan.generator.score_timeout
        for name in self.found.names:
            control = ui.plan.control(name)
            assert control is not None
            candidate = _candidate(self.root, spec, ui.study_dir, control)
            out = self.root / ui.study_dir / "controls" / name
            shutil.rmtree(out, ignore_errors=True)  # a stopped scoring left no record
            with contextlib.redirect_stdout(io.StringIO()):
                code = score(
                    spec,
                    spec.units[control.unit],
                    candidate,
                    base="HEAD",
                    python=None,
                    timeout=timeout or DEFAULT_TIMEOUT,
                    out=out,
                )
            verdict = "accepted" if code == 0 else "rejected"
            right = verdict == control.expected
            self.tell(
                f"  {name}: {verdict}, "
                + ("as it must be." if right else f"but it must be {control.expected}.")
            )
            if not right:
                break
        return True

    def mutation(self) -> bool:
        ui, spec = self.found.ui, self.found.spec
        assert ui is not None and ui.plan is not None and spec is not None
        self.keep_awake()
        for unit in self.found.names:
            headline = (
                f"Testing the evaluations of {_short(unit)}: I plant small faults into "
                "a copy of the module, one at a time."
            )
            done = count(1)

            def progress(
                _: object, unit: str = unit, said: str = headline, n: count = done
            ) -> None:
                running = {"what": "mutation", "unit": unit, "done": next(n)}
                self.tell(said, running=running)

            self.tell(headline)
            report = mutation_score(
                spec,
                unit,
                timeout=ui.plan.mutate_timeout or DEFAULT_TIMEOUT,
                progress=progress,
            )
            path = self.root / ui.study_dir / "mutation" / f"{unit}.toml"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(score_toml(report), encoding="utf-8")
            self.tell(
                f"{_short(unit)}: the evaluations noticed {report.killed} of "
                f"{report.planted} planted faults."
            )
        return True

    def rebuilds(self) -> bool:
        ui, spec, facts = self.found.ui, self.found.spec, self.found.facts
        assert ui is not None and ui.plan is not None and spec is not None
        assert facts is not None and self.found.run is not None
        root, plan = self.root, ui.plan
        unit, bundle, seed = self.found.run
        # Before the model is loaded: what would refuse the run.
        base_commit(root)
        decision = spec.decisions.get(ui.protocol)
        if decision is None or decision.status != "active":
            raise ConfigurationError(
                f"the protocol record {ui.protocol} is not an active decision"
            )
        loaded = self.model(plan)
        if loaded is None:
            return False
        self.keep_awake()
        generator = loaded.generator()
        if plan.generator:
            given = {
                k: v
                for k, v in vars(plan.generator).items()
                if v is not None and v != ""
            }
            generator = replace(generator, **given)
        stem = spec.units[unit].source.stem
        k = 1
        while (
            out := root / ui.study_dir / f"{stem}-{bundle}-seed{seed}-try{k}"
        ).exists():
            k += 1
        blocks = read_deviations(root / ui.study_dir / "deviations.toml")
        arm = facts.arms.get((unit, bundle), {})
        reached = course(outcomes(arm, blocks, unit, bundle), plan.limits)
        took = [
            hours_used([record]) * 3600
            for seeds in facts.arms.values()
            for listed in seeds.values()
            for _, record in listed
            if record.get("status") == "completed"
        ]
        mean = sum(took) / len(took) if took else 0.0
        left = max(plan.limits.hours - facts.hours, 0) * 3600
        runs_left = 0
        for one in plan.arms:
            done = course(outcomes(facts.arms.get(one, {}), blocks, *one), plan.limits)
            runs_left += plan.limits.runs - done.runs if done.stop == "open" else 0
        running = {
            "what": "rebuild",
            "unit": unit,
            "bundle": bundle,
            "seed": seed,
            "attempt": k,
            "started": utc_now(),
            "done": reached.runs,
            "at_most": plan.limits.runs,
            "expected_seconds": mean,
            "hours_used": facts.hours,
            "hours_limit": plan.limits.hours,
            "left_seconds": min(left, runs_left * mean) if mean else left,
        }
        label = f"{_short(unit, bundle)}, seed {seed}"
        self.tell(
            f"{label}: rebuilding. So far {reached.runs} "
            f"run{'' if reached.runs == 1 else 's'}, {reached.failed} failed.",
            running=running,
        )

        def say(line: str) -> None:
            with (out / "driver.log").open("a", encoding="utf-8") as log:
                log.write(line + "\n")

        began = time.monotonic()
        status = rebuild(
            spec,
            spec.units[unit],
            generator,
            seed=seed,
            protocol=ui.protocol,
            bundle=bundle,
            attempts=plan.attempts or 3,
            endpoint=loaded.endpoint,
            out=out,
            say=say,
        )
        minutes = (time.monotonic() - began) / 60
        self.found = position(root)
        if status == 2:
            reason = read_toml(out / "run.toml").get("abort_reason", "")
            self.loaded = None  # the model is checked again before the next try
            self.tell(f"{label}: the run was aborted and is not counted. {reason}")
            return True
        assert self.found.facts is not None
        arm = self.found.facts.arms.get((unit, bundle), {})
        reached = course(outcomes(arm, blocks, unit, bundle), plan.limits)
        self.tell(
            f"{label}: {'accepted' if status == 0 else 'failed'} after "
            f"{f'{minutes:.0f} min' if minutes >= 1 else 'less than a minute'}. "
            f"{sentence(reached)}"
        )
        return True

    def rescore(self) -> bool:
        ui, spec = self.found.ui, self.found.spec
        assert ui is not None and spec is not None
        self.tell("Scoring every rebuilt module again, to see that each verdict holds.")
        directory = self.root / ui.study_dir
        with contextlib.redirect_stdout(io.StringIO()):
            rescore(spec, directory, out=directory / "rescore")
        return True

    def archive(self) -> bool:
        ui = self.found.ui
        assert ui is not None
        _git.commit(
            self.root,
            list(self.found.names),
            f"chore(study): the results of {ui.study}",
        )
        self.tell(f"The results are committed ({ui.study_dir}). Nothing is pushed.")
        return True

    def gate(self) -> bool:
        self.once(
            "gate",
            "Now I need you. First the changes of the code that no evaluation noticed.",
        )
        return self.question()

    def coding(self) -> bool:
        self.once("coding", "Now the failed rebuilds, one case of each kind.")
        return self.question()

    def question(self) -> bool:
        ui = self.found.ui
        assert ui is not None
        item = self.found.items[0]
        path = self.root / ui.study_dir / ANSWERS
        blocks = read_toml(path).get("decision", []) if path.is_file() else []
        done = sum(
            b.get("place") == item["place"] and b.get("answer") != ONE_BY_ONE
            for b in blocks
        )
        whole = {"key": "case", "label": "show the whole case in the editor"}
        asked = item | {
            "position": done + 1,
            "total": done + len(self.found.items),
            "options": [*item["options"], whole | {"reason": False}],  # type: ignore[misc]
        }
        while (answer := self.ask(asked)) and answer.choice == "case":
            case = self.root / ui.study_dir / "case.txt"  # git ignores it, see freeze
            pieces = [
                f"{p['title']} {p['file']}:\n{p['text']}"
                for p in item["evidence"]  # type: ignore[attr-defined]
            ]
            text = "\n\n".join([*pieces, str(item["question"])])
            case.write_text(text + "\n", encoding="utf-8")
            self.open(case, f"The whole case is in {case.relative_to(self.root)}.")
        if answer is None:
            return False
        name = _git.run(self.root, "config", "user.name").stdout.strip()
        block = "[[decision]]\n" + "".join(
            f"{key} = "
            + (
                f"[{', '.join(toml_string(str(x)) for x in value)}]"
                if isinstance(value, list)
                else toml_string(str(value))
            )
            + "\n"
            for key, value in (
                ("id", item["id"]),
                ("place", item["place"]),
                ("unit", item["unit"]),
                ("names", item["names"]),
                ("members", item["members"]),
                ("answer", answer.choice),
                ("reason", " ".join(answer.reason.split())),
                ("decided_by", name),
                ("decided_at", utc_now()),
            )
        )
        old = path.read_text(encoding="utf-8") if path.is_file() else "format = 1\n"
        path.write_text(old + block, encoding="utf-8")
        if len(self.found.items) == 1 and answer.choice != ONE_BY_ONE:
            self.commit_answers()
        return True

    def commit_answers(self) -> None:
        ui = self.found.ui
        assert ui is not None
        rel = f"{ui.study_dir}/{ANSWERS}"
        if (self.root / rel).is_file() and not _git.is_committed_clean(self.root, rel):
            _git.commit(
                self.root, [rel], f"chore(study): the answers of a person, {ui.study}"
            )
            self.tell("Your answers are committed.")

    def done(self) -> bool:
        ui = self.found.ui
        assert ui is not None
        self.commit_answers()
        made = document(self.found)
        units = made["results"]["units"]  # type: ignore[index]
        lines = ["The study is complete."]
        lines += [f"  {_short(u['unit'], u['bundle'])}: {u['sentence']}" for u in units]
        if any(u["stop"] == "time" for u in units):
            lines.append(TIME_NOTE)
        lines.append(
            f"The results are in {ui.study_dir}. The written account of a study comes "
            "in a later version of babregen."
        )
        self.tell("\n".join(lines))
        return False

    def fault(self) -> bool:
        found = self.found
        if found.run is None:
            self.tell(found.headline)
            return False
        assert found.ui is not None
        unit, bundle, seed = found.run
        answer = self.ask(
            _question(
                "fault",
                "fault",
                f"{found.headline}\nWhat shall I do?",
                _numbered(
                    "leave this seed out and go on (it is written down as a deviation "
                    "from the protocol)",
                    "stop here, so that I can repair the cause",
                ),
            )
        )
        if answer is None or answer.choice != "1":
            return False
        append(
            self.root / found.ui.study_dir,
            6,
            f"Seed {seed} of {unit} with the {bundle} bundle was aborted at every try "
            "and is left out.",
            left_out_id(unit, bundle, seed),
        )
        return True

    # -- the walk ----------------------------------------------------------------

    def go(self) -> str:
        greeted = False
        while True:
            try:
                self.found = position(self.root)
                spec, ui = self.found.spec, self.found.ui
                if spec is not None and not greeted:
                    greeted = True
                    self.tell(
                        f"{spec.architecture.package}, {len(spec.units)} "
                        f"unit{'s' if len(spec.units) != 1 else ''}."
                    )
                if ui is not None and self.found.facts is not None:
                    freeze(self.root, ui, "")  # a stop before the tag is repaired
                handler: Callable[[], bool] = getattr(self, self.found.place)
                if not handler():
                    return self.stopped or self.found.place
            except (SpecError, ConfigurationError, ExternalToolError, OSError) as exc:
                self.tell(
                    f"I cannot go on: {exc}\nWhen this is repaired, type babregen "
                    "again.",
                    place="fault",
                )
                return "fault"


def walk(root: Path, view: View) -> str:
    """Walk the study of the project at `root` until a person is needed or it is complete.

    Only one walk works on a project at a time: a second one shows the state and ends.

    Args:
        root: The project root.
        view: What shows the study and asks the questions.

    Returns:
        str: The place where the walk stopped, of `babregen.state.PLACES` or ``fault``.

    Raises:
        KeyboardInterrupt: If the person stops it; a run that was going is recorded as
            interrupted and repeated by the next walk.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen.walk import walk

        class Printed:
            def show(self, state):
                print(state["headline"])

            def ask(self, decision):
                return None

        with TemporaryDirectory() as tmp:
            print(walk(Path(tmp), Printed()))
        ```
    """
    root = Path(root).resolve()
    if not (root / "regen" / "architecture.toml").is_file():
        return _Walk(root, view).go()
    (root / _LOCK).parent.mkdir(parents=True, exist_ok=True)
    with (root / _LOCK).open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            made = document(position(root))
            with contextlib.suppress(OSError, ValueError):
                made = json.loads(
                    (root / "regen/runs/state.json").read_text(encoding="utf-8")
                )
            view.show(
                made
                | {
                    "headline": "Another babregen is working on this project already "
                    f"(process {made['pid']}). It says: {made['headline']}",
                    "running": None,
                }
            )
            return str(made["place"])
        return _Walk(root, view).go()
