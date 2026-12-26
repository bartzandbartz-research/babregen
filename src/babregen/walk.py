# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The driver of ``babregen`` without a command: walk a study to the next decision.

`walk` asks `babregen.state.position` where the study stands, does the next thing and asks
again, until a person is needed or nothing is left. It loads the model, proposes a study,
freezes it, scores the controls, plants the faults, rebuilds under the stopping rule, scores
every module again, commits the results, lets the model give one advice for each open
question and asks the questions. What it shows and asks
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
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from itertools import count
from pathlib import Path
from typing import Protocol

import babregen._git as _git  # noqa: PLR0402 - the check reads "from babregen import" as the root package
from babregen._tools import (
    ADVICE_TIMEOUT,
    ADVICE_TOKENS,
    DEFAULT_TIMEOUT,
    ConfigurationError,
    ExternalToolError,
    read_toml,
)
from babregen.commands.add_deviation import append
from babregen.decide import advice as advising
from babregen.decide.answers import FILE as ANSWERS
from babregen.decide.answers import LOG, Answers, add_advice, add_decision
from babregen.decide.answers import count as count_followed
from babregen.decide.answers import read as read_answers
from babregen.decide.answers import said as said_followed
from babregen.decide.items import advised
from babregen.decide.words import AGAIN_HINT, CASE_HINT, NOTED, ONE_BY_ONE
from babregen.drivers import lms
from babregen.drivers.chat import Session, SessionAborted
from babregen.drivers.local import rebuild
from babregen.freeze import freeze, propose
from babregen.judge import base_commit, rescore, score, utc_now
from babregen.limits import TIME_NOTE, course, sentence
from babregen.mutation import mutation_score, score_toml
from babregen.spec import RegenSpec, SpecError
from babregen.state import (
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

__all__ = [
    "COMPARE_LINE",
    "COMPARE_SAID",
    "OPEN_LINE",
    "OPEN_SAID",
    "SHOW_WHOLE",
    "SQUARES_SAID",
    "Answer",
    "View",
    "advice_said",
    "busy",
    "check",
    "progress_said",
    "runs_said",
    "second_said",
    "walk",
]

_LOCK = "regen/runs/walk.lock"

# What ends a request for advice and still means that the server is there: the reply is
# not usable. Every other abort stops the walk.
_BAD_REPLY = ("timeout", "context", "bad_json", "http_400")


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
    """What shows a study, asks its questions and opens its files.

    ``go_on`` says in the middle of a sentence how the person goes on after the walk has
    ended, and ``stay_open`` what has to stay open while it runs.

    Examples:
        ```{python}
        from babregen.walk import Answer, View

        class Silent:
            go_on = "call walk again"
            stay_open = "this program running"

            def show(self, state: dict[str, object]) -> None: ...
            def ask(self, decision: dict[str, object]) -> Answer | None: ...
            def open(self, path: Path, line: int = 0) -> bool: ...

        view: View = Silent()
        print(view.ask({}))
        ```
    """

    go_on: str
    stay_open: str

    def show(self, state: dict[str, object]) -> None:
        """Show the state document (`babregen.state.document`)."""

    def ask(self, decision: dict[str, object]) -> Answer | None:
        """Ask a question; None leaves it open."""

    def open(self, path: Path, line: int = 0) -> bool:
        """Show the file `path` to the person in an editor, and say whether it opened."""


def check(decision: Mapping[str, object], answer: Answer) -> str:
    """What is wrong with `answer` to the question `decision`, or ``""``.

    Args:
        decision: The question, with ``options`` and, if it asks for them, ``multiple``
            and ``needs_reason``.
        answer: What the person answered.

    Returns:
        str: One sentence for the person, or ``""`` for a valid answer.

    Examples:
        ```{python}
        from babregen.walk import Answer, check

        asked = {"options": [{"key": "gap"}], "needs_reason": True}
        print(check(asked, Answer("gap")))
        print(repr(check(asked, Answer("gap", "no test adds"))))
        ```
    """
    options = {str(o["key"]): o for o in decision["options"]}  # type: ignore[index, attr-defined]
    picked = answer.picked or (answer.choice,)
    if not {answer.choice, *picked} <= set(options):
        return "That is not one of the choices."
    if len(picked) > 1 and not decision.get("multiple"):
        return "Choose one of the choices."
    needed = decision.get("needs_reason") and options[answer.choice].get("reason", True)
    if needed and not answer.reason.strip():
        return "Give a reason in one line."
    return ""


def _span(seconds: float) -> str:
    minutes = round(seconds / 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours} h {minutes} min" if hours else f"{minutes} min"


def _named(key: object, options: list[dict]) -> str:
    """The number and the words of the choice whose key is `key`."""
    return next(
        f"{n}, {option['label']}"
        for n, option in enumerate(options, 1)
        if option["key"] == key
    )


def advice_said(advice: Mapping | None, options: list[dict]) -> str:
    """The advice of the model as a person reads it, with the number of its choice.

    Args:
        advice: The advice with ``answer`` and ``reason``, and ``group`` if it is about
            several changes; None if the model gave no usable one.
        options: The choices of the question.

    Returns:
        str: The sentences.

    Examples:
        ```{python}
        from babregen.walk import advice_said

        options = [{"key": "gap", "label": "an evaluation is missing"}]
        print(advice_said({"answer": "gap", "reason": "No call adds."}, options))
        ```
    """
    if not advice:
        return "The model gave no usable advice for this case."
    whom = (
        f"Advice for the {advice['group']} changes of this place together"
        if advice.get("group")
        else "Advice"
    )
    return f"{whom}: {_named(advice['answer'], options)}. {advice['reason']}"


def second_said(second: Mapping, differ: bool | None, options: list[dict]) -> str:
    """What the second answer of the model says beside its first.

    Args:
        second: The second answer with ``answer`` and ``reason``.
        differ: Whether it names another choice; None if it is not usable.
        options: The choices of the question.

    Returns:
        str: The sentences.

    Examples:
        ```{python}
        from babregen.walk import second_said

        print(second_said({}, False, []))
        ```
    """
    if differ is None:
        return "The model gave no usable second answer."
    if differ:
        return (
            f"The second answer differs: {_named(second['answer'], options)}. "
            f"{second['reason']} The model is not sure here, so decide from the lines "
            "below."
        )
    return (
        "The second answer is the same. It comes from the same model, so this is weak "
        "support."
    )


def progress_said(running: Mapping, now: float) -> str:
    """How far what runs now has come.

    Args:
        running: The entry ``running`` of the state document: ``what`` is ``mutation``,
            ``advice`` or ``rebuild``.
        now: The time as seconds since 1970.

    Returns:
        str: The faults tried, or the time that passed and what is expected.

    Examples:
        ```{python}
        from babregen.walk import progress_said

        print(progress_said({"what": "mutation", "done": 3}, 0.0))
        ```
    """
    if running["what"] == "mutation":
        return f"{running['done']} faults tried."
    elapsed = max(now - datetime.fromisoformat(running["started"]).timestamp(), 0)
    if running["what"] == "advice":
        return f"Asking the model: {_span(elapsed)} so far."
    total = running["hours_used"] * 3600 + elapsed
    left = max(running["left_seconds"] - elapsed, 0)
    mean = running.get("expected_seconds")
    expected = f", about {_span(mean)} expected" if mean else ""
    return (
        f"This rebuild: {_span(elapsed)}{expected}. The study: {_span(total)} so far, "
        f"at most {_span(left)} left."
    )


def runs_said(units: list[dict], place: str) -> list[str]:
    """The sentences around the runs of a study: what a run is, and what to do next.

    Args:
        units: The entries ``units`` of the results of the state document.
        place: The place of the walk.

    Returns:
        list[str]: What a run is first, what to do now last, and between them the note
            on the time limit if it stopped a unit.

    Examples:
        ```{python}
        from babregen.walk import runs_said

        print(runs_said([{"stop": "open"}], "rebuilds")[-1])
        ```
    """
    said = [
        (
            "A run is one attempt of the model to write a unit anew from its records "
            "(a rebuild). It is accepted if the new module passes the tests."
        )
    ]
    stops = {u["stop"] for u in units}
    if "time" in stops:
        said.append(TIME_NOTE)
    if "open" in stops:
        now = "nothing. The study goes on and asks you when it needs you."
    elif place != "done":
        now = (
            "answer the questions when they come, about changes of the code that no "
            "test noticed and about failed rebuilds."
        )
    else:
        now = (
            "where a rebuild failed or you said that a test is missing, improve the "
            "records or the tests. A new study then shows whether fewer rebuilds fail."
        )
    return [*said, f"What to do now: {now}"]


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


def _short(unit: str, bundle: str = "full", model: str = "") -> str:
    """The unit without the package, with the bundle if it is not the full one and the
    model if the study has several (`StudyPlan.label`)."""
    name = unit.split(".", 1)[-1]
    told = [] if bundle == "full" else [f"{bundle} bundle"]
    told += [model] if model else []
    return f"{name} ({', '.join(told)})" if told else name


def _known(named: str) -> lms.Known:
    """The model of the tool that `named` means: its name, or the identifier that the
    server gives it. The default model if the plan names none."""
    if not named:
        return lms.KNOWN[lms.DEFAULT_MODEL]
    for known in lms.KNOWN.values():
        if named == known.name or named.startswith(known.prefix):
            return known
    raise ConfigurationError(
        f"the plan names the model {named}, which babregen does not know; it knows "
        f"{', '.join(lms.KNOWN)}"
    )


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


def _minutes(stored: Answers) -> int:
    """The minutes that a request for an advice took in this study, at least 1."""
    took = [
        float(block.get("seconds", 0))  # type: ignore[arg-type]
        for block in (*stored.advice.values(), *stored.second.values())
    ]
    return max(round(sum(took) / len(took) / 60), 1) if took else 1


def _time_hint(root: Path, plan: StudyPlan) -> str:
    """How many seeds the time limit allows, at the minutes that a rebuild took here."""
    models = {m.model for m in plan.models}
    seconds: dict[tuple[str, str], list[float]] = {}
    for _, run in find_results(root).runs:
        model = str(run.get("generator", {}).get("model", ""))
        if run.get("status") == "completed" and model in models:
            took = hours_used([run]) * 3600
            if took:
                seconds.setdefault((str(run.get("unit")), model), []).append(took)
    hours, arms = plan.limits.hours, len(plan.arms)
    if not seconds:
        most = min(int(hours * 60 / (3 * arms)), plan.limits.runs)
        return (
            f"How many seeds fit into {_count(hours, 'hour')} I cannot say yet: no rebuild of "
            "this project has been timed. One rebuild took 3 to 30 minutes with this "
            f"model, so expect between {min(int(hours * 60 / (30 * arms)), most)} and "
            f"{most} seeds for each unit."
        )
    every = [s for listed in seconds.values() for s in listed]
    mean = sum(every) / len(every)
    minutes = 0.0
    for arm in plan.arms:
        mine = seconds.get((arm.unit.split(".", 1)[-1], arm.model))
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


SHOW_WHOLE = "Type w and press return to print the whole functions and records here."

SQUARES_SAID = (
    "Each square is one run. Filled: accepted. Crossed: failed. Dashed: running now. A "
    "pale square: a seed that you left out. On the line beside them, 0 means that no "
    "rebuild fails and 1 that all fail; the dot is the share that these runs give, the "
    "thick part its range."
)

OPEN_SAID = (
    '"Open in VS Code" opens that file at its line in VS Code, which must be installed '
    'with its command "code".'
)
COMPARE_SAID = '"Compare in VS Code" opens the original and the rebuild side by side.'
OPEN_LINE = "Open it in VS Code (command code needed): code --goto {}"
COMPARE_LINE = "Compare both in VS Code (command code needed): code --diff {} {}"

# What a person is told on a machine that cannot hold the model that advises.
NO_ADVICE = (
    f"{lms.DEFAULT_MODEL} needs {lms.KNOWN[lms.DEFAULT_MODEL].needs_gb} GB of memory, "
    "more than this machine has, so I ask you my questions without advice."
)


class _Walk:
    """One call of `walk`: the loaded model, and a handler for each place."""

    def __init__(self, root: Path, view: View) -> None:
        self.root = root
        self.view = view
        self.found = Position("setup", "", root)
        self.loaded: lms.Loaded | None = None  # the model that was made ready last
        self.models: dict[str, lms.Loaded] = {}
        self.agreed: set[str] = set()
        self.stopped = ""
        self.chosen: tuple[str, ...] = ()
        self.awake: subprocess.Popen[bytes] | None = None
        self.said: set[str] = set()
        self.advises = lms.holds(lms.KNOWN[lms.DEFAULT_MODEL])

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

    def _ready(self, known: lms.Known) -> lms.Loaded | None:
        """The model `known`, loaded and checked, or None if a question stays open."""
        if known.name in self.models:
            self.loaded = self.models[known.name]
            return self.loaded
        self.tell(
            f"Getting the model {known.name} ready in LM Studio. The first time, this "
            "takes a few minutes.",
            place="model",
        )

        def say(line: str) -> None:  # only the steps that take time are shown
            if " is ready" not in line:
                said = line.removeprefix("model: ")
                self.tell(said[0].upper() + said[1:], place="model")

        while isinstance(
            found := lms.ready(known, agreed=self.agreed, say=say), lms.Question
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
            self.agreed.add(found.key)
        if "unload" in self.agreed:  # an earlier model may be gone now
            self.models.clear()
        self.loaded = self.models[known.name] = found
        self.tell(f"Model loaded: {found.model.name}.", place="model")
        return found

    def model(self, plan: StudyPlan | None, named: str = "") -> lms.Loaded | None:
        """The model `named` of the plan that rebuilds, the default one if the plan
        names none, or None if a question is open."""
        found = self._ready(_known(named))
        models = plan.models if plan else ()
        made = next((m for m in models if m.model == named), None)
        if found and made and made.model_sha256 and made.model_sha256 != found.sha256:
            raise ConfigurationError(
                f"the study was frozen with the model file {made.model_sha256[:12]}..., "
                f"and LM Studio now gives {found.sha256[:12]}...; load the model of the "
                "protocol, or start a new study"
            )
        return found

    def adviser(self) -> lms.Loaded | None:
        """The model that advises: the default one, whatever model rebuilt. It is made
        ready only on a machine that holds it, see `advises`."""
        return self._ready(lms.KNOWN[lms.DEFAULT_MODEL])

    def give_advice(self, item: dict, loaded: lms.Loaded, n: int, seed: int) -> None:
        """Ask the model about the question `item` and write down what it says. A reply
        that cannot be used is asked once more with the next seed."""
        ui = self.found.ui
        assert ui is not None and ui.plan is not None
        study = self.root / ui.study_dir
        made = ui.plan.generator
        generator = loaded.generator(
            temperature=made and made.temperature,
            top_p=made and made.top_p,
            top_k=made and made.top_k,
            max_tokens=ADVICE_TOKENS,
            session_timeout=ADVICE_TIMEOUT,
        ).filled()
        system, user = advising.request(item)
        session = Session(
            generator,
            study / LOG,
            system=system,
            endpoint=loaded.endpoint,
            say=lambda line: None,
        )
        started = time.monotonic()
        for tried in (seed, seed + 1):
            try:
                found = advising.read(session("advice", user, tried), item)
            except SessionAborted as exc:
                if exc.kind not in _BAD_REPLY:
                    raise ExternalToolError(
                        f"the model server does not answer: {exc}"
                    ) from exc
                found = advising.Advice(problem=str(exc))
            if not found.problem:
                break
        record = session.records[-1] if session.records else {}
        add_advice(
            study,
            str(item["id"]),
            found,
            n=n,
            seed=tried,
            model=loaded.variant,
            prompt_sha256=str(record.get("prompt_sha256", "")),
            tokens=int(record.get("completion_tokens", 0)),  # type: ignore[call-overload]
            reasoning_tokens=int(record.get("reasoning_tokens", 0)),  # type: ignore[call-overload]
            seconds=time.monotonic() - started,
        )

    # -- the places --------------------------------------------------------------

    def setup(self) -> bool:
        self.tell(f"{self.found.headline}\nThen {self.view.go_on}.")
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
                f"Commit them (or set them aside with git stash), then {self.view.go_on}.",
                place="fault",
            )
            self.stopped = "fault"
            return False
        loaded = []
        for named in [m.model for m in ui.plan.models] if ui.plan else []:
            loaded.append(self.model(ui.plan, named))
            if loaded[-1] is None:
                return False
        if not loaded:
            loaded = [self.model(ui.plan)]
            if loaded[0] is None:
                return False
        generators = [one.generator() for one in loaded if one]
        proposed = propose(spec, generators, units=self.chosen)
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
        models = [label for m in plan.models if (label := plan.label(m.model))]
        by = (
            f"Each unit is rebuilt by each of {len(models)} models: "
            f"{', '.join(models)}.\n"
            if models
            else ""
        )
        text = (
            f"I propose a study of {len(plan.units)} "
            f"unit{'s' if len(plan.units) > 1 else ''}: {units}.\n"
            "A rebuild writes a unit anew from its records alone. "
            f"{by}Each unit is "
            f"rebuilt with seeds {limits.first_seed}, {limits.first_seed + 1}, "
            f"{limits.first_seed + 2}, ... until {_count(limits.failures, 'run')} failed or "
            f"{_count(limits.runs, 'run')} {'is' if limits.runs == 1 else 'are'} done. A seed is the number that fixes the random "
            "choices of the model; another seed gives another rebuild.\n"
            f"The study takes at most {_count(limits.hours, 'hour')}. "
            f"{_time_hint(root, plan)}\n"
            "Before the rebuilds I test your evaluations, which takes some minutes. "
            f"Keep this machine on and {self.view.stay_open}.\n"
            "Afterwards I ask you about changes of the code that the evaluations did "
            "not notice, and about failed rebuilds, one case of each kind. "
            + (
                "Before I ask, the model reads each case and gives its advice, which "
                "takes about 1 to 3 minutes a case on top of the hours."
                if self.advises
                else NO_ADVICE
            )
            + "\n"
            f"If you start, I write the plan and the protocol record {proposed.protocol}, "
            f"put your name ({name}) on it as the approver and commit both"
            + (
                f" on a new branch babregen/{proposed.study}"
                if _git.out(root, "branch", "--show-current") in ("main", "master")
                else ""
            )
            + ". Nothing is pushed."
        )
        if not self.advises:
            self.said.add("no-advice")  # the plan says it
        rule = (
            f"{_count(limits.failures, 'failed run')} or "
            f"{_count(limits.runs, 'run')} of a unit"
        )
        table = [
            ["Units", units],
            [
                "Seeds",
                f"{limits.first_seed}, {limits.first_seed + 1}, ... for each unit",
            ],
            ["Stopping rule", rule],
            ["Time limit", _count(limits.hours, "hour")],
        ]
        if models:
            table.insert(1, ["Models", ", ".join(models)])
        asked = _question(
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
        asked["options"][2]["hint"] = (  # type: ignore[index]
            "Nothing is frozen or committed until you start the study."
        )
        answer = self.ask(asked | {"plan": table})
        if answer is None or answer.choice == "4":
            self.tell(
                f"Nothing was changed. When you want to go on, {self.view.go_on}."
            )
            return False
        if answer.choice == "2":
            every = [n for n, u in spec.units.items() if u.evaluations]
            many = _question(
                "units",
                "plan",
                "Which units?",
                _numbered(*(_short(u) for u in every)),
            )
            picked = self.ask(many | {"multiple": True})
            if picked is None:
                return False
            self.chosen = tuple(every[int(k) - 1] for k in picked.picked)
            return True
        if answer.choice == "3":
            path = write_ui(root, proposed)
            self.view.open(path)
            self.tell(
                f"The plan is in {path.relative_to(root)}. Change it and save it, then "
                f"{self.view.go_on}. Nothing is frozen yet."
            )
            return False
        tag = freeze(root, proposed, f"{name}, {datetime.now(UTC):%Y-%m-%d}")
        self.tell(f"The study is frozen and committed (git tag {tag}).")
        return True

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
        arm, seed = self.found.run
        unit, bundle, label = arm.unit, arm.bundle, plan.label(arm.model)
        # Before the model is loaded: what would refuse the run.
        base_commit(root)
        decision = spec.decisions.get(ui.protocol)
        if decision is None or decision.status != "active":
            raise ConfigurationError(
                f"the protocol record {ui.protocol} is not an active decision"
            )
        loaded = self.model(plan, arm.model)
        if loaded is None:
            return False
        if arm.model and loaded.key != arm.model:
            raise ConfigurationError(
                f"the plan names the model {arm.model}, and LM Studio serves it as "
                f"{loaded.key}; a frozen plan names it so"
            )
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
        which = f"-{label}" if label else ""
        while (
            out := root / ui.study_dir / f"{stem}-{bundle}{which}-seed{seed}-try{k}"
        ).exists():
            k += 1
        blocks = read_deviations(root / ui.study_dir / "deviations.toml")
        seeds_of = facts.arms.get(arm, {})
        reached = course(outcomes(seeds_of, blocks, unit, bundle, label), plan.limits)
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
            results = outcomes(
                facts.arms.get(one, {}),
                blocks,
                one.unit,
                one.bundle,
                plan.label(one.model),
            )
            done = course(results, plan.limits)
            runs_left += plan.limits.runs - done.runs if done.stop == "open" else 0
        running = {
            "what": "rebuild",
            "unit": unit,
            "bundle": bundle,
            "model": label,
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
        case = f"{_short(unit, bundle, label)}, seed {seed}"
        self.tell(
            f"{case}: rebuilding. So far {reached.runs} "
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
        self.found = position(root, advises=self.advises)
        if status == 2:
            reason = read_toml(out / "run.toml").get("abort_reason", "")
            self.loaded = None
            self.models.clear()  # the model is checked again before the next try
            self.tell(f"{case}: the run was aborted and is not counted. {reason}")
            return True
        assert self.found.facts is not None
        seeds_of = self.found.facts.arms.get(arm, {})
        reached = course(outcomes(seeds_of, blocks, unit, bundle, label), plan.limits)
        self.tell(
            f"{case}: {'accepted' if status == 0 else 'failed'} after "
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

    def advice(self) -> bool:
        ui = self.found.ui
        assert ui is not None
        item: dict = self.found.items[0]  # type: ignore[assignment]
        done = len(read_answers(self.root / ui.study_dir).advice)
        total = done + len(self.found.items)
        loaded = self.adviser()
        if loaded is None:
            return False
        self.keep_awake()
        self.once(
            "advice",
            "Before I ask you, the model reads each case and gives its advice. This takes "
            "about 1 to 3 minutes a case, and you need not wait at the screen.",
        )
        unit = _short(item["unit"])
        if item["place"] == "gate":
            names = [str(name) for name in item["names"]]
            more = " and more" if len(names) > 2 else ""
            case = f"the changes of {unit} ({', '.join(names[:2])}{more})"
        else:
            which = item["model"] and f" of {item['model']}"
            case = f"the failed rebuild of {unit}, seed {item['seed']}{which}"
        asking = {"what": "advice", "started": utc_now()}
        self.tell(f"Advice {done + 1} of {total}: {case}.", running=asking)
        self.give_advice(item, loaded, n=1, seed=1)
        if len(self.found.items) == 1:
            self.commit_answers(
                "the advice of the model", "The advice is written down and committed."
            )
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
        item: dict = self.found.items[0]  # type: ignore[assignment]
        study = self.root / ui.study_dir
        if not self.advises:
            self.once("no-advice", NO_ADVICE)
        stored = read_answers(study)
        done = sum(
            b.get("place") == item["place"] and b.get("answer") != ONE_BY_ONE
            for b in stored.decisions.values()
        )
        place = {"position": done + 1, "total": done + len(self.found.items)}
        asked = self._asked(item, stored) | place
        while (answer := self.ask(asked)) and answer.choice in ("case", "again"):
            if answer.choice == "case":
                self._case(item, asked)
                continue
            loaded = self.adviser()
            if loaded is None:
                return False
            first = read_answers(study).advice.get(item["id"])
            asking = {"what": "advice", "started": utc_now()}
            self.tell("Asking the model. This takes a few minutes.", running=asking)
            self.give_advice(
                item,
                loaded,
                n=2 if first else 1,
                seed=int(first["seed"]) + 1 if first else 1,
            )
            asked = self._asked(item, read_answers(study)) | place
        if answer is None:
            return False
        add_decision(
            study,
            item,
            answer.choice,
            answer.reason,
            decided_by=_git.run(self.root, "config", "user.name").stdout.strip(),
            decided_at=utc_now(),
        )
        self.tell(
            f"{NOTED[answer.choice]}, in {ui.study_dir}/{ANSWERS}; to change your "
            f'answer, delete the block with id "{item["id"]}" there, and babregen asks '
            "you again."
        )
        if len(self.found.items) == 1 and answer.choice != ONE_BY_ONE:
            self.commit_answers()
        return True

    def _asked(self, item: dict, stored: Answers) -> dict[str, object]:
        """The question `item` as it is asked: with its advice, and with the evidence
        that the advice points at. A change that is asked singly shows the advice of its
        place."""
        group = item.get("group")
        own = given = stored.advice.get(item["id"])
        shown = None
        if given is None and group:
            given = stored.advice.get(group["id"])
            shown = group["changes"]
        usable = given if given and given.get("answer") else None
        question = item["question"]
        if usable and item["place"] == "coding" and len(item["members"]) > 1:
            others = len(item["members"]) - 1
            question += (
                f"\nThe advice is about seed {item['seed']}"
                f"{item['model'] and ' of ' + item['model']}. The other "
                + (f"{others} runs fail" if others > 1 else "run fails")
                + " the same tests, perhaps for another reason."
            )
        first, again = (
            block
            and {
                key: block.get(key, "")
                for key in ("answer", "reason", "model", "seed", "seconds")
            }
            for block in (usable, stored.second.get(item["id"]))
        )
        if first and shown:
            first["group"] = shown
        # a question without an advice of its own can ask for one, and one with a
        # usable advice for a second answer, once
        label = None
        if own is None and group:
            label = "ask the model about this change alone"
        elif own and own.get("answer") and not again:
            label = "ask the model a second time"
        options = list(item["options"])
        if label and self.advises:
            minutes = _minutes(stored)
            options.append(
                {"key": "again", "label": f"{label} (about {minutes} min)"}
                | {"hint": AGAIN_HINT, "reason": False}
            )
        whole = {"key": "case", "label": "show the whole case in the editor"}
        return {k: v for k, v in item.items() if k != "material"} | {
            "question": question,
            "advice": first,
            "second": again,
            "differ": (
                again["answer"] != first["answer"]
                if first and again and again["answer"]
                else None
            ),
            "evidence": advised(item, usable) if usable else item["evidence"],
            "whole": item["evidence"],
            "options": [*options, whole | {"hint": CASE_HINT, "reason": False}],
        }

    def _case(self, item: dict, asked: Mapping) -> None:
        """Write the whole case into ``case.txt``, which git ignores (see freeze), and
        open it."""
        ui = self.found.ui
        assert ui is not None
        case = self.root / ui.study_dir / "case.txt"
        pieces = [f"{p['title']} {p['file']}:\n{p['text']}" for p in item["evidence"]]
        for name, key in (("Advice", "advice"), ("Second answer", "second")):
            if given := asked[key]:
                pieces.append(
                    f"{name} of the model: {given['answer']}. {given['reason']}"
                )
        if paths := item["material"].get("paths"):
            pieces.append("The records and the rebuild:\n" + "\n".join(paths))
        text = "\n\n".join([*pieces, str(asked["question"])])
        case.write_text(text + "\n", encoding="utf-8")
        self.view.open(case)
        self.tell(f"The whole case is in {case.relative_to(self.root)}.")

    def commit_answers(
        self,
        what: str = "the answers of a person",
        said: str = "Your answers are committed.",
    ) -> None:
        """Commit the file of the answers and the log of the requests, if they changed."""
        ui = self.found.ui
        assert ui is not None
        changed = [
            rel
            for rel in (f"{ui.study_dir}/{ANSWERS}", f"{ui.study_dir}/{LOG}")
            if (self.root / rel).is_file()
            and not _git.is_committed_clean(self.root, rel)
        ]
        if changed:
            _git.commit(self.root, changed, f"chore(study): {what}, {ui.study}")
            self.tell(said)

    def done(self) -> bool:
        ui = self.found.ui
        assert ui is not None
        self.commit_answers()
        made = document(self.found)
        units = made["results"]["units"]  # type: ignore[index]
        about, *after = runs_said(units, "done")
        lines = ["The study is complete.", about]
        lines += [
            f"  {_short(u['unit'], u['bundle'], u['model'])}: {u['sentence']}"
            for u in units
        ]
        stored = read_answers(self.root / ui.study_dir)
        if counted := said_followed(count_followed(stored)):
            lines.append(counted)
        lines.append(
            f"The results are in {ui.study_dir}. The written account of a study comes "
            "in a later version of babregen."
        )
        self.tell("\n".join([*lines, *after]))
        return False

    def fault(self) -> bool:
        found = self.found
        if found.run is None:
            self.tell(f"{found.headline}\nThen {self.view.go_on}.")
            return False
        assert found.ui is not None and found.ui.plan is not None
        arm, seed = found.run
        unit, bundle = arm.unit, arm.bundle
        label = found.ui.plan.label(arm.model)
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
            f"Seed {seed} of {unit} with the {bundle} bundle"
            f"{label and f' and the model {label}'} was aborted at every try and is "
            "left out.",
            left_out_id(unit, bundle, seed, label),
        )
        return True

    # -- the walk ----------------------------------------------------------------

    def go(self) -> str:
        greeted = False
        while True:
            try:
                self.found = position(self.root, advises=self.advises)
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
                    f"I cannot go on: {exc}\nWhen this is repaired, {self.view.go_on}.",
                    place="fault",
                )
                return "fault"


def busy(root: Path) -> bool:
    """Whether a walk of another process works on the project at `root`.

    Args:
        root: The project root.

    Returns:
        bool: True while the lock of the walk is held.

    Examples:
        ```{python}
        from pathlib import Path

        from babregen.walk import busy

        print(busy(Path("no-project")))
        ```
    """
    with contextlib.suppress(FileNotFoundError), (root / _LOCK).open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
    return False


def walk(root: Path, view: View) -> str:
    """Walk the study of the project at `root` until a person is needed or it is complete.

    Only one walk works on a project at a time: a second one shows the state and ends at the
    place ``busy``.

    Args:
        root: The project root.
        view: What shows the study and asks the questions.

    Returns:
        str: The place where the walk stopped, of `babregen.state.PLACES`, ``fault`` or
            ``busy``.

    Raises:
        KeyboardInterrupt: If the person stops it; a run that was going is recorded as
            interrupted and repeated by the next walk.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen.walk import walk

        class Printed:
            go_on = "call walk again"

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
            return "busy"
        return _Walk(root, view).go()
