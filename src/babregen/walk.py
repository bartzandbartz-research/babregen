# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The driver of ``babregen`` without a command: walk a study to the next decision.

`walk` asks `babregen.state.position` where the study stands, does the next thing and asks
again, until a person is needed or nothing is left. It loads the model, proposes a study,
freezes it, scores the controls, plants the faults, rebuilds under the stopping rule, scores
every module again, tries the planned changes on a copy, commits the results, lets the model give one advice for each open
question and asks the questions. Then it shows the account, and if the person asks for it,
lets the model suggest a test or a sentence for each answer that calls for one, and commits
those that the person accepts. What it shows and asks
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
import re
import shutil
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from functools import partial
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
from babregen.account import RUN_SAID, closing, counts, text, write_account
from babregen.changes import apply_change, next_rebuild
from babregen.chart import short_name
from babregen.commands.add_deviation import append
from babregen.context import BEFORE
from babregen.decide import advice as advising
from babregen.decide import suggest
from babregen.decide.answers import FILE as ANSWERS
from babregen.decide.answers import (
    LOG,
    Answers,
    add_advice,
    add_decision,
    add_question,
    add_suggestion,
)
from babregen.decide.answers import read as read_answers
from babregen.decide.answers import remove as remove_answer
from babregen.decide.items import advised
from babregen.decide.runs import candidate_file
from babregen.decide.words import (
    AGAIN_HINT,
    CASE_HINT,
    FOLLOWS,
    LABELS,
    ONE_BY_ONE,
)
from babregen.drivers import lms
from babregen.drivers.chat import Session, SessionAborted
from babregen.drivers.local import rebuild
from babregen.freeze import FollowUp, follow_up, freeze, propose
from babregen.judge import base_commit, rescore, score, utc_now
from babregen.limits import (
    KINDS_ASKED,
    TIME_NOTE,
    Course,
    course,
    next_run,
    sentence,
)
from babregen.mutation import mutation_score, score_toml
from babregen.spec import RegenSpec, SpecError
from babregen.state import (
    Position,
    document,
    position,
    write,
)
from babregen.studyfacts import (
    DEVIATIONS,
    DEVIATIONS_OF,
    MISSING,
    find_results,
    hours_used,
    left_out_id,
    machine_hours,
    outcomes,
    read_deviations,
)
from babregen.studyplan import (
    Control,
    Generator,
    StudyPlan,
    UiConfig,
    load_ui,
    set_machine,
    this_machine,
    write_ui,
)

__all__ = [
    "COMPARE_LINE",
    "COMPARE_SAID",
    "OPEN_LINE",
    "OPEN_SAID",
    "READ_SAID",
    "SHOW_WHOLE",
    "SQUARES_SAID",
    "TRUST_SAID",
    "WAITS_SAID",
    "Answer",
    "View",
    "advice_said",
    "answered",
    "busy",
    "change",
    "check",
    "ids_said",
    "progress_said",
    "runs_said",
    "second_said",
    "thinks_said",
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
        choice (str): The key of the chosen option, ``change`` to take an earlier answer
            back, or ``ask`` for a question to the model, whose words are `reason`.
        reason (str): The reason in one line, for a question that asks for it.
        picked (tuple[str, ...]): The keys, for a question that takes several.

    Examples:
        ```{python}
        from babregen.walk import Answer

        print(Answer("evaluation-gap", "no test calls it with zero"))
        ```
    """

    choice: str
    reason: str = ""
    picked: tuple[str, ...] = ()


class View(Protocol):
    """What shows a study, asks its questions and opens its files.

    ``go_on`` says in the middle of a sentence how the person goes on after the walk has
    ended, ``stay_open`` what has to stay open while it runs, ``sides`` where a question
    shows what it is judged by, and ``change`` how an answer is changed, with ``{id}`` for
    its id. `heeding` surrounds the wait for an answer of the model to a question of the
    person: the person ends it by setting the event that it gives.

    Examples:
        ```{python}
        import contextlib
        import threading

        from babregen.walk import Answer, View

        class Silent:
            go_on = "call walk again"
            stay_open = "this program running"
            sides = "Each question stands below what it is about."
            change = "you delete the block {id} in that file"

            def show(self, state: dict[str, object]) -> None: ...
            def ask(self, decision: dict[str, object]) -> Answer | None: ...
            def open(self, path: Path, line: int = 0) -> bool: ...
            def heeding(self): return contextlib.nullcontext(threading.Event())

        view: View = Silent()
        print(view.ask({}))
        ```
    """

    go_on: str
    stay_open: str
    sides: str
    change: str

    def show(self, state: dict[str, object]) -> None:
        """Show the state document (`babregen.state.document`)."""

    def ask(self, decision: dict[str, object]) -> Answer | None:
        """Ask a question; None leaves it open."""

    def open(self, path: Path, line: int = 0) -> bool:
        """Show the file `path` to the person in an editor, and say whether it opened."""

    def heeding(self) -> contextlib.AbstractContextManager[threading.Event]:
        """Wait for the model while the person can end the wait by setting the event."""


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

        asked = {"options": [{"key": "evaluation-gap"}], "needs_reason": True}
        print(check(asked, Answer("evaluation-gap")))
        print(repr(check(asked, Answer("evaluation-gap", "no test adds"))))
        ```
    """
    if answer.choice == "ask":
        asking = "window" in decision and answer.reason.strip()
        return "" if asking else "Type a question."
    if answer.choice == "change":
        known = {a["id"] for a in decision.get("answered", [])}  # type: ignore[attr-defined]
        if answer.picked and answer.picked[0] in known:
            return ""
        return "There is no such answer to change."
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


class _Changed(Exception):
    """A person took an earlier answer back, so the walk looks again where it stands."""


def answered(root: Path) -> list[dict[str, str]]:
    """The answers of the study that a person can change, newest last.

    Args:
        root: The project root.

    Returns:
        list[dict[str, str]]: Each with ``id`` and ``said``, what it was about and the
            answer. An answer whose suggestion was accepted and committed is not there.

    Raises:
        ConfigurationError: If a file of the study cannot be read.

    Examples:
        ```{python}
        from pathlib import Path

        from babregen.walk import answered

        print(answered(Path("no-project")))
        ```
    """
    if not (root / "regen/ui.toml").is_file():
        return []
    stored = read_answers(root / load_ui(root).study_dir)
    applied = {
        b["for"]
        for b in stored.suggested
        if stored.decisions.get(str(b["id"]), {}).get("answer") == "accept"
    }
    made = []
    for ident, block in stored.decisions.items():
        if block.get("place") not in ("gate", "coding") or ident in applied:
            continue
        unit = short_name(str(block["unit"]))
        about = (
            f"the change{'s' if len(block['names']) > 1 else ''} "  # type: ignore[arg-type]
            f"{', '.join(block['names'])} of {unit}"  # type: ignore[arg-type]
            if block["place"] == "gate"
            else f"the rebuild {block['members'][0]}"  # type: ignore[index]
        )
        label = LABELS.get(str(block["answer"]), str(block["answer"]))
        made.append({"id": ident, "said": f"{about}: {label}"})
    return made


def change(root: Path, ident: str) -> None:
    """Take back the answer `ident`, so that the walk asks its question again.

    Args:
        root: The project root.
        ident: The id of the question, one of those of `answered`.

    Raises:
        ConfigurationError: If a file of the study cannot be read.

    Examples:
        ```{python}
        from babregen.walk import change

        print(change.__name__)  # it rewrites the answers of a study
        ```
    """
    remove_answer(root / load_ui(root).study_dir, ident)


def _suggest_minutes(stored: Answers) -> int:
    """The minutes that a suggestion took in this study, 5 before the first one: the 18
    suggestions of a walked study took 24 s to 15 min, 5.5 min in the mean."""
    took = [float(b.get("seconds", 0)) for b in stored.suggested]  # type: ignore[arg-type]
    return max(round(sum(took) / len(took) / 60), 1) if took else 5


def _one_sentence(
    stored: Answers,
    decision: Mapping[str, object],
    block: dict[str, object],
    make: Callable[[Mapping[str, object]], dict[str, object]],
) -> dict[str, object]:
    """`block`, or one new sentence that carries the reasons of all answers that point to
    its intent item, if a sentence for that item waits for the person already."""
    if block["kind"] != "sentence" or block["problem"]:
        return block
    others = [
        b
        for b in stored.latest
        if (b["kind"], b["unit"], b.get("intent"))
        == ("sentence", block["unit"], block["intent"])
        and b["for"] != block["for"]
        and not b["problem"]
        and b["id"] not in stored.decisions
    ]
    if not others:
        return block
    also = [str(i) for b in others for i in (b["for"], *b.get("also", []))]  # type: ignore[misc]
    reasons = [str(stored.decisions[i]["reason"]) for i in also]
    joined = " Also: ".join([*reasons, str(decision["reason"])])
    both = make(decision | {"reason": joined})
    return block if both["problem"] else both | {"also": also}


def _span(seconds: float) -> str:
    minutes = round(seconds / 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours} h {minutes} min" if hours else f"{minutes} min"


def advice_said(advice: Mapping | None) -> str:
    """The advice of the model as a person reads it, with the label of its verdict.

    Args:
        advice: The advice with ``answer`` and ``reason``, and ``group`` if it is about
            several changes; None if the model gave no usable one.

    Returns:
        str: The sentences.

    Examples:
        ```{python}
        from babregen.walk import advice_said

        print(advice_said({"answer": "evaluation-gap", "reason": "No call adds."}))
        ```
    """
    if not advice:
        return "The model gave no usable advice for this case."
    whom = (
        f"Advice for the {advice['group']} changes of this place together"
        if advice.get("group")
        else "Advice"
    )
    return (
        f"{whom}: {LABELS.get(advice['answer'], advice['answer'])}. {advice['reason']}"
    )


def thinks_said(decision: Mapping) -> str:
    """The advice on a failed rebuild in one line: the verdict and at most two sentences
    of the reason, and what a second answer adds to it.

    Args:
        decision: The question, with ``advice`` and, if the model was asked twice,
            ``second`` and ``differ``.

    Returns:
        str: The line, ``""`` for a question without an advice.

    Examples:
        ```{python}
        from babregen.walk import thinks_said

        advice = {"answer": "model-gap", "reason": "It is. It was. It will."}
        print(thinks_said({"advice": advice}))
        ```
    """
    if "advice" not in decision:
        return ""
    if not (advice := decision["advice"]):
        return "The model gave no usable advice for this case."
    reason = " ".join(re.split(r"(?<=[.!?]) +", str(advice["reason"]))[:2])
    said = (
        f"The model thinks: {LABELS.get(advice['answer'], advice['answer'])}. {reason}"
    )
    if second := decision.get("second"):
        differ = decision.get("differ")
        other = differ and LABELS.get(second["answer"], second["answer"])
        said += " Asked again, it says " + (f"{other}." if other else "the same.")
    return said


def second_said(second: Mapping, differ: bool | None) -> str:
    """What the second answer of the model says beside its first.

    Args:
        second: The second answer with ``answer`` and ``reason``.
        differ: Whether it names another choice; None if it is not usable.

    Returns:
        str: The sentences.

    Examples:
        ```{python}
        from babregen.walk import second_said

        print(second_said({}, False))
        ```
    """
    if differ is None:
        return "The model gave no usable second answer."
    if differ:
        return (
            f"The second answer differs: {LABELS.get(second['answer'], second['answer'])}. "
            f"{second['reason']} The model is not sure here, so decide from the lines "
            "below."
        )
    return (
        "The second answer is the same. It comes from the same model, so this is weak "
        "support."
    )


def ids_said(decision: Mapping) -> str:
    """What the ids in the texts of a question are, or ``""`` if it has none.

    Args:
        decision: The question, with ``unit`` and the ``ids`` of its intent items.

    Returns:
        str: The sentence.

    Examples:
        ```{python}
        from babregen.walk import ids_said

        print(ids_said({"unit": "pkg.update", "ids": ["UPD-1", "UPD-2"]}))
        ```
    """
    if not (ids := decision.get("ids")):
        return ""
    unit = short_name(str(decision["unit"]))
    what = "one sentence of the records that says what the code must do."
    if named := decision.get("explain"):  # the item that a suggestion is for
        return f"{named} is an intent item of the unit {unit}: {what}"
    family = str(ids[0]).rsplit("-", 1)[0]  # no item is named: none is meant
    return f"{family}-1, {family}-2, ... are the intent items of the unit {unit}: each is {what}"


def progress_said(running: Mapping, now: float) -> str:
    """How far what runs now has come.

    Args:
        running: The entry ``running`` of the state document: ``what`` is ``mutation``,
            ``advice`` (with ``doing`` if it is not the model that works), ``question`` or
            ``rebuild``.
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
        doing = running.get("doing", "The model is working")
        return f"{doing}: {int(elapsed) // 60} min {int(elapsed) % 60} s so far."
    if running["what"] == "question":
        doing = (
            "The model is thinking" if running.get("thinking") else "Asking the model"
        )
        return f"{doing}, {int(elapsed)} s."
    total = running["hours_used"] * 3600 + elapsed
    left = max(running["left_seconds"] - elapsed, 0)
    mean = running.get("expected_seconds")
    expected = f", about {_span(mean)} expected" if mean else ""
    return (
        f"This rebuild: {_span(elapsed)}{expected}. The study: {_span(total)} so far, "
        f"at most {_span(left)} left."
    )


def runs_said(units: list[dict]) -> list[str]:
    """The sentences around the runs of a study: what a run is, and what to do next.

    Args:
        units: The entries ``units`` of the results of the state document.

    Returns:
        list[str]: What a run is first, what to do now last, and between them the note
            on the time limit if it stopped a unit.

    Examples:
        ```{python}
        from babregen.walk import runs_said

        print(runs_said([{"stop": "open"}])[-1])
        ```
    """
    said = [RUN_SAID]
    stops = {u["stop"] for u in units}
    if "time" in stops:
        said.append(TIME_NOTE)
    if "open" in stops:
        now = "nothing. The study goes on and asks you when it needs you."
    else:
        now = (
            "answer the questions when they come, about changes of the code that no "
            "test noticed and about failed rebuilds."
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


def _generator(loaded: lms.Loaded, plan: StudyPlan) -> Generator:
    """The settings of a rebuild: those of the loaded model, changed by the plan."""
    given = vars(plan.generator) if plan.generator else {}
    return replace(
        loaded.generator(),
        **{k: v for k, v in given.items() if v is not None and v != ""},
    )


def _log_to(out: Path) -> Callable[[str], None]:
    """What a rebuild says, appended to ``driver.log`` of its run directory `out`."""

    def say(line: str) -> None:
        with (out / "driver.log").open("a", encoding="utf-8") as log:
            log.write(line + "\n")

    return say


def _count(number: float, word: str) -> str:
    return f"{number:g} {word}{'' if number == 1 else 's'}"


def _here(results: Mapping[int, bool | None], plan: StudyPlan) -> Course:
    """The runs of an arm as they are told after a rebuild: with seeds split over
    machines, all runs that are here, since the count ends at the first missing seed."""
    if plan.machines == 1:
        return course(results, plan.limits)
    known = [accepted for accepted in results.values() if accepted is not None]
    return Course(len(known), known.count(False), "open")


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
    where = f" on each of {plan.machines} machines" if plan.machines > 1 else ""
    fit = f"{_count(hours, 'hour')}{where}"
    hours *= plan.machines
    if not seconds:
        most = min(int(hours * 60 / (3 * arms)), plan.limits.runs)
        return (
            f"How many seeds fit into {fit} I cannot say yet: no rebuild of "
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
        f"{fit}."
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
    "rebuild fails and 1 that all fail; the dot is the share of these runs that failed. "
    "Over many more runs, the share could lie anywhere on the thick part."
)

OPEN_SAID = (
    "A file or test name in blue is a link: it opens at its line in VS Code, which must be "
    'installed with its command "code".'
)
COMPARE_SAID = '"Compare in VS Code" opens the original and the rebuild side by side.'
OPEN_LINE = "Open it in VS Code (command code needed): code --goto {}"
COMPARE_LINE = "Compare both in VS Code (command code needed): code --diff {} {}"

# What a person is told under the window for questions, and under each answer in it.
TRUST_SAID = (
    "The model reads the records and the code that you see here. It runs nothing. In a "
    "test of 60 answers, about 1 in 12 under this setting had one wrong detail, written "
    "as surely as the right ones; quotes and line numbers were right where they were "
    "compared. Open the line that an answer names, and run a call before you rely on what "
    "the answer says it does. The verdict is yours."
)
READ_SAID = "Read, not run. Open the lines it names."

# The question of the page when the walk has stopped: before the end of the study, and
# at its end.
WAITS_SAID = (
    (
        'babregen waits for you, and all that you did is stored. To end now, press "Stop '
        'babregen" at the bottom right and close this page. To come back later, type '
        "babregen page in the project. Or go on now."
    ),
    (
        "The study is complete, and all of it is stored. Finish stops babregen; then "
        "close this page. To come back, for example for a follow-up study, type "
        "babregen page in the project."
    ),
)

# What a person is told on a machine that cannot hold the model that advises.
NO_ADVICE = (
    f"{lms.DEFAULT_MODEL} needs {lms.KNOWN[lms.DEFAULT_MODEL].needs_gb} GB of memory, "
    "more than this machine has, so I ask you my questions without advice. There is no "
    "window for questions to a model either."
)
# And what that person is told where suggestions would be written.
NO_SUGGESTIONS = (
    f"{lms.DEFAULT_MODEL} needs {lms.KNOWN[lms.DEFAULT_MODEL].needs_gb} GB of memory, "
    "more than this machine has, so I suggest no change of your tests or records."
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
        self.follow: UiConfig | None = None  # the follow-up that the person wants
        self.awake: subprocess.Popen[bytes] | None = None
        self.said: set[str] = set()
        self.status = ""  # what is done at this place, said above every view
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
            status=self.status,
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
        decision = decision | {"status": self.status, "answered": answered(self.root)}
        self._document(
            str(decision["question"]), decision=decision, place=decision["place"]
        )
        answer = self.view.ask(decision)
        if answer and answer.choice == "change":
            change(self.root, answer.picked[0])
            raise _Changed
        return answer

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
        before, self.status = self.status, "The model is made ready"
        loading = {"what": "advice", "started": utc_now(), "doing": "Loading the model"}
        self.tell(
            f"Getting the model {known.name} ready in LM Studio. The first time, this "
            "takes a few minutes.",
            place="model",
            running=loading,
        )

        def say(line: str) -> None:  # only the steps that take time are shown
            if " is ready" not in line:
                said = line.removeprefix("model: ")
                self.tell(said[0].upper() + said[1:], place="model", running=loading)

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
        self.status = before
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

    def _session(self, loaded: lms.Loaded, system: str) -> Session:
        """A request to the model that advises and suggests, logged in the study."""
        ui = self.found.ui
        assert ui is not None and ui.plan is not None
        made = ui.plan.generator
        generator = loaded.generator(
            temperature=made and made.temperature,
            top_p=made and made.top_p,
            top_k=made and made.top_k,
            max_tokens=ADVICE_TOKENS,
            session_timeout=ADVICE_TIMEOUT,
        ).filled()
        return Session(
            generator,
            self.root / ui.study_dir / LOG,
            system=system,
            endpoint=loaded.endpoint,
            say=lambda line: None,
        )

    @contextlib.contextmanager
    def listening(self, item: dict) -> Iterator[Session | None]:
        """The model for the questions of a person about `item`, or None where there is no
        window. It reads the case while the person does, so that it holds the case at the
        first question."""
        loaded = None
        if self.advises:
            try:
                loaded = self.adviser()
                self.stopped = ""  # a person who loads no model can still answer
            except (ConfigurationError, ExternalToolError) as exc:
                self.once("no-window", f"There is no window for questions: {exc}")
        if loaded is None:
            yield None
            return
        session = self._session(loaded, advising.question_request(item, [], "")[0])
        over = threading.Event()
        case = advising.request(item)[1]
        threading.Thread(target=session.warm, args=(case, over), daemon=True).start()
        try:
            yield session
        finally:
            over.set()

    def _window(self, item: dict) -> dict[str, object]:
        """What the window of the question `item` shows: the questions so far, and the
        files whose lines an answer can name."""
        ui = self.found.ui
        assert ui is not None
        blocks = read_answers(self.root / ui.study_dir).asked(str(item["id"]))
        said = [
            {k: str(b.get(k, "")) for k in ("question", "answer", "problem")}
            for b in blocks
        ]
        material: dict = item["material"]
        if item["place"] == "gate":
            places = {"": material["module"][0]}
        else:
            records, *rebuild_ = material["paths"]
            places = {"records": records, "original": material["original"][0]}
            places[""] = rebuild_[0] if rebuild_ else ""
        return {"said": said, "places": places}

    def _reply(self, item: dict, asked: dict, question: str, session: Session) -> None:
        """Ask the model the `question` of the person and keep what comes of it."""
        ui = self.found.ui
        assert ui is not None
        study = self.root / ui.study_dir
        blocks = read_answers(study).asked(str(item["id"]))
        before = [
            (str(b["question"]), str(b["answer"])) for b in blocks if not b["problem"]
        ]
        question = " ".join(question.split())
        _, user, follow = advising.question_request(item, before, question)
        running: dict[str, object] = {"what": "question", "started": utc_now()}
        show = partial(
            self.tell,
            "You asked the model.",
            running=running,
            decision=asked,
            place=item["place"],
        )
        show()

        def thinking() -> None:
            running["thinking"] = True
            show()

        answer, problem, count_ = "", "stopped", len(session.records)
        started, n = time.monotonic(), len(blocks) + 1
        with self.view.heeding() as stop:
            try:
                answer = session(
                    "question",
                    user,
                    n,
                    follow,
                    stop=stop,
                    on_thinking=thinking,
                    reasoning_effort="low",
                )
                problem = "" if answer.strip() else "the reply was empty"
            except SessionAborted as exc:
                problem = "stopped" if exc.kind == "stopped" else str(exc)
        record = session.records[-1] if len(session.records) > count_ else {}
        add_question(
            study,
            {
                "id": item["id"],
                "n": n,
                "question": question,
                "answer": answer.strip(),
                "problem": problem,
                "reasoning_effort": "low",
                "seed": n,
                "model": self.loaded.variant if self.loaded else "",
                "prompt_sha256": record.get("prompt_sha256", ""),
                "tokens": record.get("completion_tokens", 0),
                "reasoning_tokens": record.get("reasoning_tokens", 0),
                "seconds": round(time.monotonic() - started, 1),
            },
        )

    def give_advice(self, item: dict, loaded: lms.Loaded, n: int, seed: int) -> None:
        """Ask the model about the question `item` and write down what it says. A reply
        that cannot be used is asked once more with the next seed."""
        ui = self.found.ui
        assert ui is not None
        study = self.root / ui.study_dir
        system, user = advising.request(item)
        session = self._session(loaded, system)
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
        self.status = "The plan of the study is proposed"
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
        proposed = propose(spec, generators, units=self.chosen, ui=self.follow)
        plan = proposed.plan
        assert plan is not None
        limits = plan.limits
        name = _git.run(root, "config", "user.name").stdout.strip()
        if not name:
            raise ConfigurationError(
                "git knows no name for you, and the protocol of a study names who "
                'approved it: git config user.name "Your Name"'
            )
        units = ", ".join(short_name(u) for u in plan.units)
        models = [label for m in plan.models if (label := plan.label(m.model))]
        by = (
            f"Each unit is rebuilt by each of {len(models)} models: "
            f"{', '.join(models)}.\n"
            if models
            else ""
        )
        each = " on each machine" if plan.machines > 1 else ""
        names = ", ".join(c.name for c in plan.changes)
        planned = (
            f"After the rebuilds I try your planned changes ({names}) on a copy: I apply "
            "each patch, look which units the records then call stale, and rebuild each "
            "unit that you named once.\n"
            if names
            else ""
        )
        split = (
            f"The seeds are split over {plan.machines} machines: the seeds of each unit from "
            f"{limits.first_seed} on are dealt out in turn, the first to machine 1, the next "
            "to machine 2, and so on. This "
            "machine is number 1 and asks the questions; each other one gets the study "
            "with git clone and runs babregen there.\n"
            if plan.machines > 1
            else ""
        )
        if plan.follows:
            by += (
                f'This study follows the study "{plan.follows.study}": each unit is rebuilt twice '
                "with each seed, from its records before your changes and from its "
                "records now.\n"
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
            f"{split}The study takes at most {_count(limits.hours, 'hour')}{each}. "
            f"{_time_hint(root, plan)}\n"
            "Before the rebuilds I test your evaluations, which takes some minutes. "
            f"Keep this machine on and {self.view.stay_open}.\n"
            f"{planned}"
            "Afterwards I ask you about changes of the code that the evaluations did "
            "not notice, and about failed rebuilds, one case of each of the "
            f"{KINDS_ASKED} most frequent kinds of a unit. "
            + (
                "At the end the model can suggest a test or a sentence for your answers, "
                "and you accept each or not. "
                if self.advises
                else ""
            )
            + (
                "Before I ask, the model reads each case and gives its advice, which "
                "takes about 5 minutes a case (half a minute to 15) on top of the hours."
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
            ["Time limit", _count(limits.hours, "hour") + each],
        ]
        if plan.follows:
            twice = (
                "each unit is rebuilt twice with each seed: from its records before "
                f'your changes (the study "{plan.follows.study}") and from its records now'
            )
            table.insert(1, ["Compares", twice])
        if split:
            table.append(["Machines", f"{plan.machines}, this one is number 1"])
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
            every = (
                list(plan.units)
                if plan.follows
                else [n for n, u in spec.units.items() if u.evaluations]
            )
            many = _question(
                "units",
                "plan",
                "Which units?",
                _numbered(*(short_name(u) for u in every)),
            )
            picked = self.ask(many | {"multiple": True, "plan": table})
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
        self.follow = None
        self.tell(f"The study is frozen and committed (git tag {tag}).")
        return True

    def controls(self) -> bool:
        ui, spec = self.found.ui, self.found.spec
        assert ui is not None and ui.plan is not None and spec is not None
        self.status = "Controls are run: your evaluations are tried on known modules"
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
            self.status = f"Faults are planted and tried: unit {short_name(unit)}"
            headline = (
                f"Testing the evaluations of {short_name(unit)}: I plant small faults into "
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
                f"{short_name(unit)}: the evaluations noticed {report.killed} of "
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
        generator = _generator(loaded, plan)
        stem = spec.units[unit].source.stem
        k = 1
        which = f"-{label}" if label else ""
        while (
            out := root / ui.study_dir / f"{stem}-{bundle}{which}-seed{seed}-try{k}"
        ).exists():
            k += 1
        blocks = read_deviations(root / ui.study_dir / DEVIATIONS)
        seeds_of = facts.arms.get(arm, {})
        reached = _here(outcomes(seeds_of, blocks, unit, bundle, label), plan)
        took = [
            hours_used([record]) * 3600
            for seeds in facts.arms.values()
            for listed in seeds.values()
            for _, record in listed
            if record.get("status") == "completed"
        ]
        mean = sum(took) / len(took) if took else 0.0
        mine = this_machine(root / ui.study_dir, plan)
        assert mine is not None
        hours = machine_hours(facts, plan)[mine]
        left = max(plan.limits.hours - hours, 0) * 3600
        runs_left = 0
        for one in plan.arms:
            results = outcomes(
                facts.arms.get(one, {}),
                blocks,
                one.unit,
                one.bundle,
                plan.label(one.model),
            )
            limits, first = plan.limits, plan.limits.first_seed
            if next_run([one], {one: results}, limits, 0, mine, plan.machines):
                share = range(first + mine - 1, first + limits.runs, plan.machines)
                runs_left += sum(n not in results for n in share)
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
            "hours_used": hours,
            "hours_limit": plan.limits.hours,
            "left_seconds": min(left, runs_left * mean) if mean else left,
        }
        named = short_name(unit, bundle, label, plan.follows is not None)
        case = f"{named}, seed {seed}"
        self.status = (
            f"Rebuilds run: unit {named}, seed {seed} (at most "
            f"{_count(plan.limits.runs, 'run')})"
        )
        self.tell(
            f"{case}: rebuilding. So far {reached.runs} "
            f"run{'' if reached.runs == 1 else 's'}, {reached.failed} failed.",
            running=running,
        )

        began = time.monotonic()
        status = rebuild(
            spec,
            spec.units[unit],
            generator,
            seed=seed,
            protocol=ui.protocol,
            bundle=bundle,
            base=plan.follows.commit if plan.follows and bundle == BEFORE else "",
            attempts=plan.attempts or 3,
            endpoint=loaded.endpoint,
            out=out,
            say=_log_to(out),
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
        reached = _here(outcomes(seeds_of, blocks, unit, bundle, label), plan)
        self.tell(
            f"{case}: {'accepted' if status == 0 else 'failed'} after "
            f"{f'{minutes:.0f} min' if minutes >= 1 else 'less than a minute'}. "
            f"{sentence(reached)}"
        )
        return True

    def rescore(self) -> bool:
        ui, spec = self.found.ui, self.found.spec
        assert ui is not None and spec is not None
        self.status = "Rebuilt modules are scored again"
        self.tell("Scoring every rebuilt module again, to see that each verdict holds.")
        directory = self.root / ui.study_dir
        with contextlib.redirect_stdout(io.StringIO()):
            rescore(spec, directory, out=directory / "rescore")
        return True

    def changes(self) -> bool:
        """Make the next planned change on a copy and rebuild the next unit it names."""
        ui, spec = self.found.ui, self.found.spec
        assert ui is not None and ui.plan is not None and spec is not None
        plan, name = ui.plan, self.found.names[0]
        self.status = f"The planned changes are tried: {name}"
        self.tell(f"Planned change {name}: it is made on a copy of your project.")
        commit = apply_change(self.root, ui.study_dir, plan, name)
        if (todo := next_rebuild(spec, ui.study_dir, plan, name)) is None:
            return True
        unit, out = todo
        loaded = self.model(plan, plan.models[0].model if plan.models else "")
        if loaded is None:
            return False
        self.keep_awake()
        case = f"Planned change {name}, {short_name(unit)}"
        self.tell(f"{case}: rebuilding it from the changed records.")
        status = rebuild(
            spec,
            spec.units[unit],
            _generator(loaded, plan),
            seed=plan.limits.first_seed,
            protocol=ui.protocol,
            attempts=plan.attempts or 3,
            endpoint=loaded.endpoint,
            out=out,
            say=_log_to(out),
            base=commit,
        )
        if status == 2:
            self.loaded = None
            self.models.clear()  # the model is checked again before the next try
        said = {0: "accepted", 1: "failed"}.get(status, "the run was aborted")
        self.tell(f"{case}: {said}.")
        return True

    def archive(self) -> bool:
        ui = self.found.ui
        assert ui is not None
        self.status = "The results are committed"
        _git.commit(
            self.root,
            list(self.found.names),
            f"chore(study): the results of {ui.study}",
        )
        self.tell(f"The results are committed ({ui.study_dir}). Nothing is pushed.")
        return True

    def share(self) -> bool:
        """The seeds of a study over several machines: which machine this is, and the
        runs of the others."""
        ui = self.found.ui
        assert ui is not None and ui.plan is not None
        root, plan = self.root, ui.plan
        study = root / ui.study_dir
        self.status = "The seeds are split over machines"
        mine = this_machine(study, plan)
        if mine is None:
            numbers = [f"machine {k}" for k in range(1, plan.machines + 1)]
            asked = _question(
                "machine", "share", self.found.headline, _numbered(*numbers)
            )
            asked["options"][0]["hint"] = (  # type: ignore[index]
                "Number 1 is the machine that froze the study."
            )
            if (answer := self.ask(asked)) is None:
                return False
            set_machine(study, int(answer.choice))
            return True
        top = _git.out(root, "rev-parse", "--show-toplevel")
        branch = _git.out(root, "branch", "--show-current")
        pull = f"git pull --no-rebase --no-edit <ssh>:{{}} {branch}"
        if mine > 1:
            self.tell(
                f"{self.found.headline} Fetch it on machine 1 with: {pull.format(top)}\n"
                "Here <ssh> is the ssh name of this machine."
            )
            return False
        asked = _question(
            "share",
            "share",
            f"{self.found.headline} When they are finished, fetch each with: "
            f"{pull.format('<project>')}",
            _numbered(
                "I have fetched them, look again",
                "go on with the runs that are here (it is written down as a deviation)",
            ),
        )
        answer = self.ask(asked)
        if answer is None:
            return False
        if answer.choice == "2":
            append(
                study,
                5,
                f"The study went on without all runs of the other machines. "
                f"{self.found.headline}",
                MISSING,
            )
        return True

    def advice(self) -> bool:
        ui = self.found.ui
        assert ui is not None
        item: dict = self.found.items[0]  # type: ignore[assignment]
        done = len(read_answers(self.root / ui.study_dir).advice)
        total = done + len(self.found.items)
        self.status = f"The model reads the cases: {done} of {total} read"
        loaded = self.adviser()
        if loaded is None:
            return False
        self.keep_awake()
        self.once(
            "advice",
            "Before I ask you, the model reads each case and gives its advice. This takes "
            "about 5 minutes a case (half a minute to 15), and you need not wait at the screen.",
        )
        unit = short_name(item["unit"])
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

    def _opening(self) -> str:
        """What a person reads before the first judgement of a walk: what was done, what
        is asked, what the screen shows and what an answer is used for."""
        ui, facts = self.found.ui, self.found.facts
        assert ui is not None and facts is not None
        made = counts(self.root, ui, facts)
        planted = sum(m["planted"] or 0 for m in made["mutation"])  # type: ignore[attr-defined]
        noticed = sum(m["killed"] or 0 for m in made["mutation"])  # type: ignore[attr-defined]
        outcomes_ = [o for u in made["units"] for o in u["outcomes"] if o is not None]  # type: ignore[attr-defined]
        here, later = len(self.found.items), self.found.queued
        gate = here if self.found.place == "gate" else 0
        lines = [
            "Now I need you: your judgement decides what the results mean.",
            (
                f"Done so far: I planted {_count(planted, 'small fault')} into copies of your "
                f"modules, one at a time, and your evaluations (tests) noticed {noticed} "
                "(mutation testing). "
                "Then the model wrote units anew from their records (regeneration): "
                f"{sum(outcomes_)} of {_count(len(outcomes_), 'rebuild')} passed."
            ),
        ]
        parts = []
        if gate:
            lines.append(
                "A change that no evaluation noticed (a surviving mutant) is a planted "
                "fault with which every test still passed."
            )
            parts.append(f"{gate} about such changes")
        if coding := here + later - gate:
            parts.append(f"{coding} about failed rebuilds")
        lines += [
            (
                f"{_count(here + later, 'question')} come{'s' if here + later == 1 else ''}: "
                f"{', then '.join(parts)}."
            ),
            self.view.sides,
            (
                "Your answers go into the account of the study. After it babregen can let a "
                "model suggest a test for an Evaluation gap and a sentence of the records for "
                "a Record gap. Nothing in your project changes until you accept a suggestion."
            ),
        ]
        return "\n".join(lines)

    def _second_opening(self) -> str:
        """What a person reads before the first failed rebuild."""
        ui, facts = self.found.ui, self.found.facts
        assert ui is not None and facts is not None
        made = counts(self.root, ui, facts)
        failed = sum(o is False for u in made["units"] for o in u["outcomes"])  # type: ignore[attr-defined]
        stored = read_answers(self.root / ui.study_dir).decisions.values()
        total = len(self.found.items) + sum(b.get("place") == "coding" for b in stored)
        rebuilds = (
            f"Part 2: {_count(failed, 'rebuild')} failed your tests; a rebuild is a "
            "module that the model wrote anew from your records alone."
        )
        fault = (
            f"For one case of each kind of failure, {_count(total, 'question')}, you "
            "find out whose fault it is: that of the records, the model or the test."
        )
        return f"{rebuilds}\n{fault}\nRead the facts and answer the question."

    def gate(self) -> bool:
        if "opening" not in self.said:
            self.once("opening", self._opening())
        return self.question()

    def coding(self) -> bool:
        if "opening" not in self.said:
            self.once("opening", self._opening())
        if "coding" not in self.said:
            self.once("coding", self._second_opening())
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
        what = (
            "Part 1, mutation testing (gate): surviving mutants are judged"
            if item["place"] == "gate"
            else "Part 2, regeneration (coding): failed rebuilds are judged"
        )
        self.status = f"{what}: {done} of {place['total']} answered"
        asked = self._asked(item, stored) | place
        with self.listening(item) as listener:
            while True:
                if listener:
                    asked["window"] = self._window(item)
                answer = self.ask(asked)
                if not answer or answer.choice not in ("case", "again", "ask"):
                    break
                if answer.choice == "case":
                    self._case(item, asked)
                    continue
                if answer.choice == "ask" and listener:
                    self._reply(item, asked, answer.reason, listener)
                    continue
                loaded = self.adviser()
                if loaded is None:
                    return False
                first = read_answers(study).advice.get(item["id"])
                asking = {"what": "advice", "started": utc_now()}
                self.tell(
                    "Asking the model. This takes a few minutes.",
                    running=asking,
                    decision=asked,
                    place=item["place"],
                )
                self.give_advice(
                    item,
                    loaded,
                    n=2 if first else 1,
                    seed=int(first["seed"]) + 1 if first else 1,
                )
                asked = self._asked(item, read_answers(study)) | place
        if answer is None:
            return False
        self._decide(item, answer.choice, answer.reason)
        said = LABELS.get(answer.choice, "one by one")
        how = self.view.change.format(id=item["id"])
        if item["place"] == "coding":
            where = f"{FOLLOWS[answer.choice]} To change it, {how}."
        else:
            where = (
                f"in {ui.study_dir}/{ANSWERS}. To change it, {how}; babregen then asks "
                "you again."
            )
        join = ": " if item["place"] == "coding" else " "
        self.tell(f'babregen stored your answer "{said}"{join}{where}')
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
        asked_again = stored.second.get(item["id"])
        if own and not usable and asked_again and asked_again.get("answer"):
            usable, asked_again = (
                asked_again,
                None,
            )  # the first gave nothing: this is it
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
            for block in (usable, asked_again)
        )
        if first and shown:
            first["group"] = shown
        # a question without an advice of its own can ask for one, and one with a
        # usable advice for a second answer, once
        label = None
        if own is None and group:
            label = "ask the model about this change alone"
        elif own and item["id"] not in stored.second:
            label = f"ask the model {'a second time' if usable else 'again'}"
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
            "whole": [] if item["place"] == "gate" else item["evidence"],
            "focus": True,  # the question on top and the evidence beside it
            "options": [*options, whole | {"hint": CASE_HINT, "reason": False}],
        }

    def _write_case(self, asked: Mapping, pieces: Sequence[str]) -> None:
        """Write the pieces and the question into ``case.txt``, which git ignores (see
        freeze), and open it."""
        ui = self.found.ui
        assert ui is not None
        case = self.root / ui.study_dir / "case.txt"
        text = "\n\n".join([*pieces, str(asked["question"])])
        case.write_text(text + "\n", encoding="utf-8")
        self.view.open(case)
        self.tell(f"The whole case is in {case.relative_to(self.root)}.")

    def _case(self, item: dict, asked: Mapping) -> None:
        """The whole case of a question of the study, in the editor."""
        pieces = [f"{p['title']} {p['file']}:\n{p['text']}" for p in item["evidence"]]
        for name, key in (("Advice", "advice"), ("Second answer", "second")):
            if given := asked[key]:
                pieces.append(
                    f"{name} of the model: {given['answer']}. {given['reason']}"
                )
        if paths := item["material"].get("paths"):
            pieces.append("The records and the rebuild:\n" + "\n".join(paths))
        self._write_case(asked, pieces)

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
            if said:
                self.tell(said)

    def _account(
        self, headline: str, complete: bool = False, follow: FollowUp | None = None
    ) -> None:
        """Write the account, commit it and show it."""
        ui, spec, facts = self.found.ui, self.found.spec, self.found.facts
        assert ui is not None and spec is not None and facts is not None
        self.commit_answers()
        follow = follow or FollowUp()
        offer, ceiling = (follow.said, "") if follow.ui else ("", follow.said)
        account = write_account(spec, ui, facts, offer, ceiling)
        if changed := [f for f in account if not _git.is_committed_clean(self.root, f)]:
            _git.commit(self.root, changed, f"chore(study): the account, {ui.study}")
        said = (self.root / ui.study_dir / "account.md").read_text(encoding="utf-8")
        if complete:  # what to do next is said once, on its own, after the account
            numbers_ = (self.root / ui.study_dir / "account.json").read_text("utf-8")
            said = text(json.loads(numbers_), todo=False)
        self.tell(
            f"{headline} It is also in {ui.study_dir}: account.md holds the text, "
            "account.svg the chart and account.json every number.",
            account={"text": said},
        )

    def recheck(self) -> bool:
        """Score the accepted rebuilds against the evaluations as they are now."""
        ui, spec = self.found.ui, self.found.spec
        assert ui is not None and ui.plan is not None and spec is not None
        study = self.root / ui.study_dir
        stored = read_answers(study)
        self.status = "Accepted rebuilds are scored again"
        said = (
            "Scoring every accepted rebuild of the units that got a new test once more, "
            "to see whether it still passes."
        )
        timeout = ui.plan.generator and ui.plan.generator.score_timeout
        written = []
        todo = suggest.unscored(spec, study, stored.decisions, stored.suggestions)
        started = utc_now()
        for n, (unit, bundle, run) in enumerate(todo, 1):
            doing = f"Scoring rebuild {n} of {len(todo)}"
            self.tell(
                said, running={"what": "advice", "started": started, "doing": doing}
            )
            assert run.final is not None
            candidate = candidate_file(run, run.final.n)
            assert candidate is not None
            out = study / "recheck" / run.path.name
            shutil.rmtree(out, ignore_errors=True)
            with contextlib.redirect_stdout(io.StringIO()):
                score(
                    spec,
                    spec.units[unit],
                    candidate,
                    base="HEAD",
                    python=None,
                    timeout=timeout or DEFAULT_TIMEOUT,
                    out=out,
                    bundle=bundle,
                )
            written += [
                str(p.relative_to(self.root)) for p in out.rglob("*") if p.is_file()
            ]
        _git.commit(
            self.root,
            written,
            f"chore(study): the rebuilds against the new tests, {ui.study}",
        )
        return True

    def done(self) -> bool:
        if self.follow:  # the person chose other units in the plan question
            return self.plan()
        ui, spec, facts = self.found.ui, self.found.spec, self.found.facts
        assert ui is not None and spec is not None and facts is not None
        follow = follow_up(spec, ui, facts)
        self.status = "The study is complete"
        self._account(
            "The study is complete, and this is its account.",
            complete=True,
            follow=follow,
        )
        written = self.root / ui.study_dir / "account.json"
        self.tell(closing(json.loads(written.read_text(encoding="utf-8"))))
        stored = read_answers(self.root / ui.study_dir)
        if not self.advises and suggest.pending(stored.decisions, stored.suggestions):
            self.tell(NO_SUGGESTIONS)
        if follow.ui is None:
            return False
        options = _numbered("propose this study", "not now")
        options[0]["hint"] = (
            "It shows whether your accepted changes help: the model rebuilds the units "
            "from the records before and after them. I show you its plan first, with "
            "the units, the seeds and the time. Nothing runs before you agree to it."
        )
        options[1]["hint"] = f"You can {self.view.go_on} later to be asked again."
        # the page offers Finish only where nothing is asked
        self.status = "A follow-up study is offered"
        # what the study is for stands in the closing statement above
        asked = _question(
            "follow", "done", "Shall I propose the follow-up study now?", options
        ) | {"focus": True}
        answer = self.ask(asked)
        if answer is None or answer.choice != "1":
            self.status = "The study is complete"
            self.tell("No follow-up study for now.")
            return False
        self.follow = follow.ui
        return self.plan()

    def account(self) -> bool:
        """Show the account, and ask whether the model shall suggest changes."""
        ui = self.found.ui
        assert ui is not None
        self.status = "The account is written"
        self._account("This is the account of your study.")
        study = self.root / ui.study_dir
        count_ = len(self.found.items)
        of = f"{count_} of your answers" if count_ > 1 else "one of your answers"
        options = _numbered(
            f"go on: let the model suggest a change for {of} (about "
            f"{_count(count_ * _suggest_minutes(read_answers(study)), 'minute')}, "
            "you need not "
            "wait)",
            "open the account in the editor",
            "stop here",
        )
        options[0]["hint"] = (
            "For each answer that asks for a test or for a better sentence of the "
            "records, the model writes one. Where your reason does not say what the "
            "records should say, I ask you first. babregen changes nothing until you "
            "accept it."
        )
        options[2]["hint"] = f"You can {self.view.go_on} later to get here again."
        asked = _question(suggest.GO, "account", "What shall I do now?", options)
        while (answer := self.ask(asked)) and answer.choice == "2":
            self.view.open(study / "account.md")
        if answer is None or answer.choice != "1":
            return False
        self._decide(
            {
                "id": suggest.GO,
                "place": "account",
                "unit": "",
                "names": [],
                "members": [],
            },
            "go",
            "",
        )
        return True

    def _decide(self, item: Mapping[str, object], choice: str, reason: str) -> None:
        ui = self.found.ui
        assert ui is not None
        add_decision(
            self.root / ui.study_dir,
            item,
            choice,
            reason,
            decided_by=_git.run(self.root, "config", "user.name").stdout.strip(),
            decided_at=utc_now(),
        )

    def _say(self, open_: list[tuple[dict, Mapping[str, object]]]) -> bool:
        """Ask what the records should say, where the reason names nothing to write.

        `open_` holds the answers with such a reason; the first of them is asked about.
        """
        item, decision = open_[0]
        ident, unit = str(item["id"]), str(decision["unit"])
        all_ = [f"leave all {len(open_)} answers of this kind to the model"]
        asked = _question(
            f"say-{ident}",
            "improve",
            "Before the model writes a new sentence for the records of "
            f"{short_name(unit)}, one thing is missing. "
            + (
                f'Your reason "{decision["reason"]}" names no value and no name from the '
                "code"
                if decision["reason"]
                else "You gave no reason"
            )
            + ", so the model cannot know what the records should say. What should they "
            "say?",
            _numbered(
                "write what the records should say",
                "leave it to the model, which has your reason",
                *(all_ if len(open_) > 1 else []),
            ),
        )
        asked["options"][0]["hint"] = (  # type: ignore[index]
            "One line, for example a value, a formula or the name of a function."
        )
        for option in asked["options"][1:]:  # type: ignore[index]
            option["reason"] = False
        asked |= {
            "unit": unit,
            "ids": item["ids"],
            "needs_reason": True,
            "prompt": "What should the records say? One line:",
            "evidence": item["evidence"],
        }
        answer = self.ask(asked)
        if answer is None:
            return False
        for other, its in open_ if answer.choice == "3" else open_[:1]:
            self._decide(
                {
                    "id": f"say-{other['id']}",
                    "place": "improve",
                    "unit": str(its["unit"]),
                    "names": [],
                    "members": [str(other["id"])],
                },
                "said" if answer.choice == "1" else "model",
                answer.reason if answer.choice == "1" else "",
            )
        return True

    def improve(self) -> bool:
        """Let the model write the suggestion for one answer."""
        ui, spec = self.found.ui, self.found.spec
        assert ui is not None and spec is not None
        study = self.root / ui.study_dir
        stored = read_answers(study)
        done = len(stored.latest)  # also those that did not pass the check
        self.status = (
            f"The model writes suggestions: {done} of {done + len(self.found.items)}"
        )
        items: tuple[dict, ...] = self.found.items  # type: ignore[assignment]
        open_ = [
            (item, decision)
            for item in items
            for decision in [stored.decisions[item["id"]]]
            if suggest.kind(decision) == "sentence"
            and f"say-{item['id']}" not in stored.decisions
            and suggest.names_no_fact(
                spec, str(decision["unit"]), str(decision.get("reason", ""))
            )
        ]
        if open_:
            return self._say(open_)
        loaded = self.adviser()
        if loaded is None:
            return False
        self.keep_awake()
        self.once(
            "improve",
            "Now the model writes its suggestions and I try each of them. This takes "
            "some minutes each, and you need not wait at the screen.",
        )
        item = items[0]
        decision, earlier = (
            stored.decisions[item["id"]],
            stored.suggestions.get(item["id"]),
        )
        what = (
            "a test"
            if suggest.kind(decision) == "evaluation"
            else "a new sentence of the records"
        )
        self.tell(
            f"Suggestion {done + 1} of {done + len(items)}: {what} for "
            f"{short_name(str(decision['unit']))}.",
            running={"what": "advice", "started": utc_now()}
            | {"doing": f"The model writes suggestion {done + 1}"},
        )
        answered = stored.decisions.get(f"say-{item['id']}", {})
        sessions: list[Session] = []

        def ask(
            system: str, user: str, follow: Sequence[str], seed: int
        ) -> tuple[str, str]:
            if not sessions:
                sessions.append(self._session(loaded, system))
            try:
                reply = sessions[0](
                    "suggest", user, seed, follow, reasoning_effort="low"
                )
            except SessionAborted as exc:
                if exc.kind not in _BAD_REPLY:
                    raise ExternalToolError(
                        f"the model server does not answer: {exc}"
                    ) from exc
                return "", str(exc)
            cut = sessions[0].records[-1]["finish_reason"] == "length"
            return reply, "the reply was cut off before its end" if cut else ""

        started = time.monotonic()
        made = partial(
            suggest.make,
            spec,
            item,
            study=study,
            said=str(answered.get("reason", "")),
            n=int(earlier["n"]) + 1 if earlier else 1,  # type: ignore[call-overload]
            ask=ask,
        )
        block = _one_sentence(stored, decision, made(decision), made)
        add_suggestion(
            study,
            block
            | {
                "model": loaded.variant,
                "seconds": round(time.monotonic() - started, 1),
            },
        )
        if block["problem"]:
            self.tell(
                "No suggestion for this answer passed my check. The reason is: "
                f"{block['problem']}. I do not ask you about one, and the account lists "
                "it as open."
            )
        if len(items) == 1:
            self.commit_answers(
                "the suggestions of the model",
                "The suggestions are written down and committed.",
            )
        return True

    def suggestions(self) -> bool:
        """Ask about one suggestion, and apply and commit it if it is accepted."""
        ui, spec = self.found.ui, self.found.spec
        assert ui is not None and spec is not None
        study = self.root / ui.study_dir
        stored = read_answers(study)
        block = self.found.items[0]
        asked_of = [b for b in stored.latest if not b["problem"]]
        number = len(asked_of) - len(self.found.items) + 1
        self.status = (
            f"Suggestions are judged: {number - 1} of {len(asked_of)} answered"
        )
        asked = self._suggested(block, number, len(asked_of), _suggest_minutes(stored))
        while (answer := self.ask(asked)) and answer.choice == "case":
            pieces = [f"{p['title']}:\n{p['text']}" for p in asked["evidence"]]  # type: ignore[attr-defined]
            self._write_case(asked, pieces)
        if answer is None:
            return False
        item = {
            "id": block["id"],
            "place": "suggestions",
            "unit": block["unit"],
            "names": block["notices"] or [block["intent"]],
            "members": [block["for"]],
        }
        kept = f"{ui.study_dir}/{ANSWERS}"
        if answer.choice == "another":
            self._decide(item, "another", answer.reason)
            self.tell("The model writes another one.")
            return True
        if answer.choice == "leave":
            self._decide(item, "leave", answer.reason)
            self.tell(f"Left out, and nothing was changed. Noted in {kept}.")
        else:
            self.commit_answers(said="")
            paths, problem = suggest.apply(spec, block)
            if problem:
                self._decide(item, "not applied", answer.reason)
                self.tell(
                    f"I could not apply it: {problem}. Your files are as before. Noted "
                    f"in {kept}."
                )
            else:
                self._decide(item, "accept", answer.reason)
                unit = short_name(str(block["unit"]))
                message = (
                    f"test: add {block['name']} ({block['intent']})"
                    if block["kind"] == "evaluation"
                    else f"docs(records): reword {block['intent']} of {unit}"
                )
                sha = _git.commit(self.root, [*paths, kept], message)
                self.tell(
                    f"Applied and committed: {message}. To take it back, type git "
                    f"revert {sha[:8]}, and babregen asks you again."
                )
        if len(self.found.items) == 1:
            self.commit_answers()
        return True

    def _suggested(
        self, block: Mapping, number: int, total: int, minutes: int
    ) -> dict[str, object]:
        """The question about the suggestion `block`."""
        unit, intent = str(block["unit"]), str(block["intent"])
        record = f"regen/units/{self.found.spec.units[unit].source.name}"  # type: ignore[union-attr]
        sentence_ = (
            f"{intent}, a sentence of the records that says what the code must do"
        )
        if block["kind"] == "evaluation":
            head = (
                f"A new test (an evaluation) for {short_name(unit)}, for {sentence_}."
            )
            done = (
                f"babregen adds the test to {block['file']}, names it under {intent} in "
                f"{record} and commits both."
            )
        else:
            head = f"A new wording for {short_name(unit)}, of {sentence_}."
            done = (
                f"babregen writes the new sentence in place of the old one in {record} "
                "and commits it."
            )
        said = [f"Suggestion {number} of {total}. {head}"]
        if block["kind"] == "sentence":
            items = self.found.spec.units[unit].intent  # type: ignore[union-attr]
            now = next((i.invariant for i in items if i.id == intent), "")
            if now.split() != str(block["old"]).split():
                said.append(
                    "This sentence has changed since the model wrote its new one. The "
                    "old sentence below is the one that stands in your records now."
                )
                block = dict(block) | {"old": " ".join(now.split())}
        if block["reason"]:
            said.append(f"The model says: {block['reason']}")
        old, new = str(block["old"]).split(), str(block["text"]).split()
        if block["kind"] == "sentence" and len(new) < len(old):
            said.append(
                f"The new sentence is shorter than the old one ({len(new)} words, "
                f"before {len(old)}). Check that nothing you need is gone."
            )
        options = [
            {
                "key": "accept",
                "label": "accept it: apply it and commit it",
                "hint": done,
            },
            {
                "key": "leave",
                "label": "do not accept it",
                "hint": "Nothing of your tests and records is changed. babregen keeps "
                "your answer.",
            },
        ]
        if block["n"] == 1 and self.advises:
            options.append(
                {
                    "key": "another",
                    "label": f"ask for another suggestion (about {minutes} min)",
                    "hint": "The model writes one more for the same answer of yours, "
                    "and you see that one in place of this.",
                    "reason": False,
                }
            )
        options.append(
            {
                "key": "case",
                "label": "show it in the editor",
                "hint": CASE_HINT,
                "reason": False,
            }
        )
        return _question(str(block["id"]), "suggestions", "\n".join(said), options) | {
            "unit": unit,
            "ids": [i.id for i in self.found.spec.units[unit].intent],  # type: ignore[union-attr]
            "explain": intent,
            "needs_reason": True,
            "focus": True,  # the question on top and the evidence beside it
            "evidence": self._beside(block),
        }

    def _beside(self, block: Mapping) -> list[dict[str, object]]:
        """A suggestion with what it answers: the sentence of the records, the answer of
        the person, the suggestion and, for a test, the changes that no test noticed."""
        ui, unit = self.found.ui, str(block["unit"])
        assert ui is not None
        stored = read_answers(self.root / ui.study_dir).decisions
        given = stored.get(block["for"], {})
        verdict = LABELS.get(str(given.get("answer")), str(given.get("answer")))
        why = str(given.get("reason", "")).strip()
        said = str(stored.get(f"say-{block['for']}", {}).get("reason", "")).strip()
        answer = f"{verdict}." + (f" Your reason: {why}" if why else "")
        answer += f" You wrote for the records: {said}" if said else ""
        items = self.found.spec.units[unit].intent  # type: ignore[union-attr]
        says = next((i.invariant for i in items if i.id == block["intent"]), "")
        shown = [
            {"title": f"What the records say ({block['intent']})", "kind": "text"}
            | {"text": " ".join(says.split())},
            {"title": "Your answer, which this suggestion follows", "kind": "text"}
            | {"text": answer},
            *suggest.shown(block),
        ][
            block["kind"] == "sentence" :
        ]  # a new sentence shows the old one itself
        if block["kind"] == "evaluation":
            code = block.get("item", {}).get("evidence", [])
            shown += [p for p in code if p.get("kind") in ("change", "code", "diff")]
        return shown

    def fault(self) -> bool:
        found = self.found
        self.status = "babregen cannot go on"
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
        study = self.root / found.ui.study_dir
        mine = this_machine(study, found.ui.plan)
        append(
            study,
            6,
            f"Seed {seed} of {unit} with the {bundle} bundle"
            f"{label and f' and the model {label}'} was aborted at every try and is "
            "left out.",
            left_out_id(unit, bundle, seed, label),
            file=DEVIATIONS if mine == 1 else DEVIATIONS_OF.format(mine),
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
            except _Changed:
                continue
            except (SpecError, ConfigurationError, ExternalToolError, OSError) as exc:
                self.status = "babregen cannot go on"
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
