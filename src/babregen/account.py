# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The account of a study: every number, the text that a person reads and the chart.

`write_account` writes three files into the study directory once the last question is
answered: ``account.json`` with every number, ``account.md`` with fixed sentences that are
built from these numbers, and ``account.svg`` (`babregen.chart`). No model has a part in
them, and none holds the time of writing, so the same study always gives the same files.
`counts` gives the numbers that the state document shows while a study runs.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from collections.abc import Mapping
from dataclasses import replace
from itertools import combinations
from pathlib import Path

import babregen._git as _git  # noqa: PLR0402 - the check reads "from babregen import" as the root package
from babregen._tools import read_toml, write_atomic
from babregen.chart import figure, short_name
from babregen.decide import words
from babregen.decide.answers import FILE as ANSWERS
from babregen.decide.answers import Answers, count, read, said
from babregen.decide.items import failure_kinds
from babregen.limits import (
    KINDS_ASKED,
    TIME_NOTE,
    Course,
    course,
    estimate,
    machine_of,
    paired,
    sentence,
)
from babregen.spec import RegenSpec
from babregen.studyfacts import (
    ACCOUNT,
    DEVIATIONS,
    MISSING,
    StudyFacts,
    failed_runs,
    hours_by_host,
    hours_used,
    machine_hours,
    outcomes,
    past_stop,
    planned_changes,
    read_deviations,
)
from babregen.studyplan import UiConfig, model_tag

__all__ = [
    "RUN_SAID",
    "closing",
    "comparisons",
    "counts",
    "numbers",
    "text",
    "write_account",
]

RUN_SAID = (
    "A run is one attempt of the model to write a unit anew from its records (a "
    "rebuild). It is accepted if the new module passes the tests."
)
"""What a run is, in the words of the walk, the page and the account."""

_PAIR = ("the records before your changes", "the records after them")
"""The two bundles of a follow-up study, in the order of its arms."""

_BUNDLES = {
    "full": "the full bundle (all records of the unit)",
    "contract": "the contract bundle (only the signatures and docstrings of the unit)",
}


def counts(root: Path, ui: UiConfig, facts: StudyFacts) -> dict[str, object]:
    """The numbers of a study that need no run directory to be read.

    Args:
        root: The project root.
        ui: ``regen/ui.toml`` with the plan of the study.
        facts: What the study directory holds (`babregen.studyfacts.study_facts`).

    Returns:
        dict[str, object]: ``controls``, ``mutation`` for each unit, ``units`` for each
            arm with its runs seed by seed, and ``advice``.

    Examples:
        ```{python}
        from pathlib import Path

        from babregen.account import counts
        from babregen.studyfacts import Results, study_facts
        from babregen.studyplan import StudyPlan, UiConfig

        ui = UiConfig(protocol="p", study="study", plan=StudyPlan())
        facts = study_facts(Results(), ui.study_dir, ui.plan)
        print(counts(Path("."), ui, facts)["units"])
        ```
    """
    plan, study = ui.plan, root / ui.study_dir
    assert plan is not None
    blocks = read_deviations(study / DEVIATIONS)
    mutation = []
    for unit in plan.units:
        if unit not in facts.reports:
            continue
        report = read_toml(root / facts.reports[unit])
        mutation.append(
            {
                "unit": unit,
                "planted": report.get("planted"),
                "killed": report.get("killed"),
                "survivors": facts.mutated[unit],
            }
        )
    units = []
    hours = machine_hours(facts, plan)
    went_on = any(block["id"] == MISSING for block in blocks)
    for arm in plan.arms:
        tries, label = facts.arms.get(arm, {}), plan.label(arm.model)
        results = outcomes(tries, blocks, arm.unit, arm.bundle, label)
        past = past_stop(results, plan.limits)
        gap = plan.limits.first_seed
        while gap in results:
            gap += 1
        of_gap = hours[machine_of(gap, plan.limits, plan.machines)]
        reached: Course = course(results, plan.limits, of_gap >= plan.limits.hours)
        if reached.stop == "open" and went_on:
            reached = replace(reached, stop="missing")
        rate = estimate(reached) if reached.stop != "open" else None
        seeds, generators = [], set()
        for seed in sorted(set(results) - past):
            done = [r for _, r in tries.get(seed, []) if r.get("status") == "completed"]
            run = done[0] if done else {}
            generators.add(str(run.get("generator", {}).get("model", "")))
            seeds.append(
                {
                    "seed": seed,
                    "outcome": results[seed],
                    "host": run.get("host", ""),
                    "minutes": round(hours_used(done[:1]) * 60, 1),
                }
            )
        units.append(
            {
                "unit": arm.unit,
                "bundle": arm.bundle,
                "model": label,
                "generator": ", ".join(model_tag(g) for g in sorted(generators - {""})),
                "seeds": seeds,
                "outcomes": [s["outcome"] for s in seeds],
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
        "advice": count(read(study)),
    }


def comparisons(units: list[dict]) -> list[dict]:
    """Every two arms that differ in the bundle alone or in the model alone, unit by unit
    and, with two or more units, all units together.

    Args:
        units: The entries ``units`` of `counts`.

    Returns:
        list[dict]: For each pair the seeds that both accepted, that one alone accepted
            and that both rejected, with the p value of `babregen.limits.paired`.

    Examples:
        ```{python}
        from babregen.account import comparisons

        print(comparisons([]))
        ```
    """
    pairs: dict[tuple[str, str, str], list[tuple[dict, dict]]] = {}
    for one, other in combinations(units, 2):
        same = (one["bundle"] == other["bundle"], one["model"] == other["model"])
        if one["unit"] != other["unit"] or same == (False, False):
            continue
        key = "bundle" if not same[0] else "model"
        fixed = one["model" if key == "bundle" else "bundle"]  # what both arms share
        pairs.setdefault((key, one[key], other[key], fixed), []).append((one, other))
    made = []
    for (key, first, second, fixed), listed in pairs.items():
        groups = [(one["unit"], [(one, other)]) for one, other in listed]
        if len(listed) > 1:
            groups.append(("", listed))
        for unit, mine in groups:
            sides: tuple[dict, dict] = ({}, {})
            for pair in mine:
                for side, arm in zip(sides, pair, strict=True):
                    side.update(
                        {(arm["unit"], s["seed"]): s["outcome"] for s in arm["seeds"]}
                    )
            found = paired(*sides)
            made.append(
                {
                    "unit": unit,
                    "differ_in": key,
                    "first": first,
                    "second": second,
                    "same": fixed,
                    "both": found.both,
                    "first_only": found.first_only,
                    "second_only": found.second_only,
                    "neither": found.neither,
                    "p": found.p,
                }
            )
    return made


def _judged(mutation: list, answers: Answers) -> list[dict]:
    """The mutation entries with what the person said about the unnoticed changes."""
    for entry in mutation:
        judged: dict[str, list[str]] = {}
        places = 0
        for block in answers.decisions.values():
            answer = str(block.get("answer"))
            if (block.get("place"), block.get("unit")) != ("gate", entry["unit"]):
                continue
            if answer != words.ONE_BY_ONE:
                places += 1
                judged.setdefault(answer, []).extend(map(str, block["members"]))  # type: ignore[call-overload]
        entry |= {"places": places, "judged": judged}
    return mutation


def _failures(study: Path, facts: StudyFacts, ui: UiConfig, units: list) -> list[dict]:
    """The failed runs of each unit by kind and by what the person said."""
    assert ui.plan is not None
    answers = {
        str(member): str(block.get("answer"))
        for block in read(study).decisions.values()
        if block.get("place") == "coding"
        for member in block["members"]  # type: ignore[attr-defined]
    }
    failed = failed_runs(study, facts, ui.plan)
    made = []
    for unit in ui.plan.units:
        kinds = failure_kinds(failed.get(unit, []))
        by: dict[str, dict[str, int]] = {}
        others = kinds[KINDS_ASKED:]
        for _, members in kinds[:KINDS_ASKED]:
            given = [
                answers[path.name] for _, path, _ in members if path.name in answers
            ]
            if given:
                entry = by.setdefault(given[0], {"kinds": 0, "runs": 0})
                entry["kinds"] += 1
                entry["runs"] += len(members)
        made.append(
            {
                "unit": unit,
                "failed": len(failed.get(unit, [])),
                "kinds": len(kinds),
                "answers": by,
                "not_asked": {
                    "kinds": len(others),
                    "runs": sum(len(members) for _, members in others),
                },
                **{
                    f"{bundle}_failed": sum(
                        u["failed"]
                        for u in units
                        if u["unit"] == unit and u["bundle"] == bundle
                    )
                    for bundle in ("contract", "before")
                },
            }
        )
    return made


def _suggestions(stored: Answers) -> dict[str, object]:
    """What became of the suggestions of a model."""

    def answer(block: Mapping) -> str:
        return str(stored.decisions.get(str(block["id"]), {}).get("answer", ""))

    accepted = [b for b in stored.suggested if answer(b) == "accept"]
    open_ = [
        {
            "unit": str(block["unit"]),
            "kind": str(block["kind"]),
            "problem": str(block["problem"]),
        }
        for block in stored.latest
        if block["problem"] or answer(block) == "not applied"
    ]
    return {
        "made": len(stored.suggested),
        "failed": sum(bool(b["problem"]) for b in stored.suggested)
        + sum(answer(b) == "not applied" for b in stored.suggested),
        "accepted": len(accepted),
        "refused": sum(answer(b) == "leave" for b in stored.suggested),
        "open": open_,
    }


def _rechecked(study: Path, ui: UiConfig) -> list[dict]:
    """How many accepted rebuilds of each unit pass the evaluations that were added."""
    assert ui.plan is not None
    found: dict[str, list[bool]] = {}
    for record in sorted(study.glob("recheck/*/run.toml")):
        data = read_toml(record)
        found.setdefault(str(data.get("unit")), []).append(data.get("accepted") is True)
    return [
        {"unit": unit, "rebuilds": len(listed), "passed": sum(listed)}
        for unit in ui.plan.units
        if (listed := found.get(unit.split(".", 1)[-1]))
    ]


def _judgements(study: Path) -> list[Mapping[str, object]]:
    """The answers of a person at the two places of judgement."""
    blocks = read(study).decisions.values()
    return [b for b in blocks if b.get("place") in ("gate", "coding")]


def _asked(study: Path) -> dict[str, int]:
    """How often a person asked a model, and about how many of the judgements."""
    judged = {str(b.get("id")) for b in _judgements(study)}
    blocks = read(study).questions
    return {
        "asked": len(blocks),
        "judgements": len(judged & {str(b.get("id")) for b in blocks}),
        "of": len(judged),
        "unanswered": sum(bool(b.get("problem")) for b in blocks),
    }


def _questions(q: Mapping[str, int]) -> list[str]:
    if not q.get("asked"):
        return []
    line = (
        f"You asked the model {_many(q['asked'], 'question')} in {q['judgements']} of "
        f"{_many(q['of'], 'judgement')}."
    )
    if q["unanswered"]:
        line += f" Questions without an answer: {q['unanswered']}."
    return [line]


def numbers(
    spec: RegenSpec,
    ui: UiConfig,
    facts: StudyFacts,
    offer: str = "",
    ceiling: str = "",
) -> dict[str, object]:
    """Every number of a finished study, as ``account.json`` holds it.

    Args:
        spec: The records of the project.
        ui: ``regen/ui.toml`` with the plan of the study.
        facts: What the study directory holds.
        offer: What is said of the follow-up study that can be proposed
            (`babregen.freeze.follow_up`).
        ceiling: What is said if a change touched units and none had a failed run.

    Returns:
        dict[str, object]: What `counts` gives, with the answers at each unit, the
            ``comparisons`` of arms, the ``failures`` of each unit, the ``suggestions``,
            the ``recheck`` of accepted rebuilds against new evaluations and the
            ``checks``.

    Raises:
        ConfigurationError: If a run directory or a file of the study cannot be read.

    Examples:
        ```{python}
        from babregen.account import numbers

        print(numbers.__name__)  # it reads a study that a walk has finished
        ```
    """
    plan, study = ui.plan, spec.root / ui.study_dir
    assert plan is not None
    made = counts(spec.root, ui, facts)
    records = [
        record
        for seeds in facts.arms.values()
        for listed in seeds.values()
        for _, record in listed
    ]
    mixed = sum(
        len(
            {
                (
                    r.get("generator", {}).get("model_sha256"),
                    r.get("inputs", {}).get("bundle_sha256"),
                )
                for listed in seeds.values()
                for _, r in listed
                if r.get("status") == "completed"
            }
        )
        > 1
        for seeds in facts.arms.values()
    )
    return {
        "format": 1,
        "project": spec.architecture.package,
        "study": ui.study,
        "protocol": ui.protocol,
        "hosts": [
            {"host": host, "hours": round(spent, 2)}
            for host, spent in hours_by_host(records).items()
        ],
        **made,
        "mutation": _judged(made["mutation"], read(study)),  # type: ignore[arg-type]
        "comparisons": comparisons(made["units"]),  # type: ignore[arg-type]
        "suggestions": _suggestions(read(study)),
        "todo": _todo(spec, study, facts),
        "follow": {"offer": offer, "ceiling": ceiling},
        "judged": dict(Counter(str(b.get("answer")) for b in _judgements(study))),
        "questions": _asked(study),
        "changes": planned_changes(study, plan),
        "recheck": _rechecked(study, ui),
        "failures": _failures(study, facts, ui, made["units"]),  # type: ignore[arg-type]
        "checks": {
            "scored_again": len(facts.kept),
            "same_result": len(facts.kept) - len(facts.differ),
            "mixed_arms": mixed,
            "aborted": sum(r.get("status") == "aborted" for r in records),
            "left_out": sum(
                o is None
                for unit in made["units"]  # type: ignore[attr-defined]
                for o in unit["outcomes"]
            ),
            "deviations": len(read_deviations(study / DEVIATIONS)),
        },
    }


def _many(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def _each(sizes: Mapping[str, int], word: str) -> str:
    """The answers that a person gave for a number of cases, as clauses."""
    total = sum(sizes.values())
    if len(sizes) == 1:
        whom = "it" if total == 1 else f"each of the {total} {word}s"
        return f"for {whom}, {words.LABELS[next(iter(sizes))]}"
    return "; ".join(
        f"for {_many(n, word)}, {words.LABELS[answer]}"
        for answer, n in sorted(sizes.items())
    )


def _rebuilds(n: Mapping) -> list[str]:
    units = n["units"]
    both = any(u["bundle"] == "before" for u in units)
    models = sorted({u["generator"] for u in units if u["generator"]})
    minutes = round(sum(s["minutes"] for u in units for s in u["seeds"]))
    lines = [
        (
            f"A unit is a module of your code together with its records. {RUN_SAID} The "
            "seed is the number that fixes the random choices of the model."
        ),
        (
            f"The model{'s' if len(models) > 1 else ''} "
            f"{' and '.join(models) or 'of the plan'} did the "
            f"{_many(sum(u['runs'] for u in units), 'run')} in "
            f"{_many(minutes, 'minute')}."
        ),
    ]
    if len(n["hosts"]) > 1:
        spent = ", ".join(f"{h['host']} {h['hours']:.1f}" for h in n["hosts"])
        lines.append(f"Machine hours by host: {spent}.")
    lines += [
        f"- {short_name(u['unit'], u['bundle'], u['model'], both)}: {u['sentence']}"
        for u in units
    ]
    if any(u["stop"] == "time" for u in units):
        lines.append(TIME_NOTE)
    lines.append(
        "The smaller the share of failing rebuilds, the better the records of that unit "
        "tell this model what the code must do. Where the share is large, read what "
        'failed under "The failed rebuilds".'
    )
    return lines


def _compared(c: Mapping, now: str = "") -> str:
    if c["first"] == "before":
        named = list(_PAIR)
    else:
        named = [
            _BUNDLES[x] if c["differ_in"] == "bundle" else x
            for x in (c["first"], c["second"])
        ]
    fixed = c["same"]
    if c["differ_in"] == "model":
        fixed = {"full": now, "before": "records before"}.get(fixed, f"{fixed} bundle")
    who = short_name(c["unit"]) if c["unit"] else "All units together"
    who += f", {fixed}" if fixed else ""
    seeds = c["both"] + c["first_only"] + c["second_only"] + c["neither"]
    head = f"- {who}: {named[0]} against {named[1]}, on {_many(seeds, 'seed')}."
    if not c["first_only"] + c["second_only"]:
        return f"{head} Both had the same result at every seed."
    chance = round(100 * c["p"])
    return (
        f"{head} Only the first was accepted at {c['first_only']}, only the second at "
        f"{c['second_only']}. If both did equally well, chance alone would give a "
        f"difference at least this large in "
        f"{f'{chance}' if chance else 'fewer than 1'} of 100 studies."
    )


def _evaluations(n: Mapping) -> list[str]:
    lines = [
        (
            "The evaluations are your tests. To try them, babregen planted small faults "
            "into a copy of each module, one at a time, and ran them."
        )
    ]
    for m in n["mutation"]:
        line = (
            f"- {short_name(m['unit'])}: the tests noticed {m['killed']} of {m['planted']} "
            "planted faults."
        )
        if sizes := {answer: len(ids) for answer, ids in m["judged"].items()}:
            total = sum(sizes.values())
            line += (
                f" You judged the {_many(total, 'change')} that they did not notice, at "
                f"{_many(m['places'], 'place')} of the code: {_each(sizes, 'change')}."
            )
        lines.append(line)
    lines.append(
        "A fault that no test notices could also sit in a rebuild that is accepted."
    )
    return lines


def _not_asked(left: Mapping[str, int]) -> str:
    """The sentence about the kinds that the person was not asked about."""
    if not left["kinds"]:
        return ""
    kinds, runs = _many(left["kinds"], "more kind"), _many(left["runs"], "run")
    was = "was" if left["kinds"] == 1 else "were"
    return (
        f" {kinds} with {runs} {was} not judged: you are asked about the most frequent "
        "kinds only, and what is true of those runs need not be true of the others."
    )


def _failed(n: Mapping) -> list[str]:
    total = sum(
        f["failed"] + f["contract_failed"] + f["before_failed"] for f in n["failures"]
    )
    if not total:
        return ["No rebuild failed."]
    lines = [
        (
            "Failed runs of a unit that fail the same tests are of one kind. You judged "
            f"one case of each of the {KINDS_ASKED} kinds of a unit that have the most "
            "runs."
        )
    ]
    for f in n["failures"]:
        if f["failed"]:
            sizes = {answer: a["runs"] for answer, a in f["answers"].items()}
            lines.append(
                f"- {short_name(f['unit'])}: {_many(f['failed'], 'failed run')} of "
                f"{_many(f['kinds'], 'kind')}. By your answers: {_each(sizes, 'run')}."
                + _not_asked(f["not_asked"])
            )
        if f["contract_failed"]:
            lines.append(
                f"- {short_name(f['unit'])}: "
                f"{_many(f['contract_failed'], 'failed run')} "
                "under the contract bundle, counted and not judged: the model saw only "
                "signatures and docstrings there, so the records cannot be blamed."
            )
        if f["before_failed"]:
            lines.append(
                f"- {short_name(f['unit'])}: {_many(f['before_failed'], 'failed run')} "
                "from the records before your changes, counted and not judged."
            )
    return lines


def _suggested(n: Mapping) -> list[str]:
    """What became of the suggestions, or nothing if the model made none."""
    s = n["suggestions"]
    still = [_still(r) for r in n["recheck"]]
    if not s["made"]:
        return still
    lines = [
        f"A model wrote {_many(s['made'], 'suggestion')} for your answers. You accepted "
        f"{s['accepted']}, each in a commit of its own."
        + (f" You did not accept {s['refused']}." if s["refused"] else "")
        + (
            f" {s['failed']} did not pass the check of the program."
            if s["failed"]
            else ""
        )
    ]
    lines += [
        f"- Still open for {short_name(o['unit'])}, "
        + (
            "a missing test"
            if o["kind"] == "evaluation"
            else "a sentence of the records"
        )
        + f": {o['problem'] or 'babregen check did not allow it'}."
        for o in s["open"]
    ]
    return lines + still


def _still(r: Mapping) -> str:
    """The sentence about the accepted rebuilds of one unit and the new evaluations."""
    total, failed = r["rebuilds"], r["rebuilds"] - r["passed"]
    said = (
        f"Against the new evaluations, {r['passed']} of {total} accepted "
        f"rebuild{'' if total == 1 else 's'} of {short_name(r['unit'])} still "
        f"pass{'es' if total == 1 else ''}."
    )
    if failed:
        said += (
            " The other one shows that a gap was real."
            if failed == 1
            else f" The other {failed} show that gaps were real."
        )
    return said


_ASKING = ("evaluation-gap", "record-gap", "overstrict-evaluation", words.UNDECIDED)
"""The answers that leave something for the person to do, in the order of the list."""


def _state(spec: RegenSpec, study: Path, stored: Answers, ident: str) -> str:
    """What became of the suggestion for the answer `ident`: of its own, or of a test for
    another answer that notices all its changes."""
    decision = stored.decisions[ident]
    block = stored.suggestions.get(ident) or next(
        (
            b
            for b in stored.latest
            if (b["kind"], b["unit"]) == ("evaluation", decision["unit"])
            and not b["problem"]
            and set(decision["members"]) <= set(b["notices"])  # type: ignore[call-overload]
        ),
        None,
    )
    if block is None:
        return "no suggestion yet"
    if block["problem"]:
        return "no suggestion (the model gave none that passes the check)"
    answer = str(stored.decisions.get(str(block["id"]), {}).get("answer", ""))
    if answer == "accept":
        file = (study / ANSWERS).relative_to(spec.root)
        search = f'-Sid = "{block["id"]}"'
        found = _git.run(
            spec.root, "log", "-n1", "--format=%h", search, "--", str(file)
        )
        return f"accepted and committed as {found.stdout.strip()}".rstrip()
    said = {"leave": "not accepted", "not applied": "could not be applied"}
    return said.get(answer, "suggested, not yet answered")


def _line_of(path: Path, text: str) -> str:
    """``:n`` for the line of the file that holds `text`, or nothing."""
    rows = path.read_text(encoding="utf-8").split("\n")
    return next((f":{n}" for n, row in enumerate(rows, 1) if row.strip() == text), "")


def _todo(spec: RegenSpec, study: Path, facts: StudyFacts) -> list[dict]:
    """One entry for each answer that leaves something to do, with its places."""
    stored = read(study)
    made = []
    for ident, block in stored.decisions.items():
        answer, place = str(block.get("answer")), block.get("place")
        if place not in ("gate", "coding") or answer not in _ASKING:
            continue
        unit = spec.units[str(block["unit"])]
        records = unit.source.relative_to(spec.root).as_posix()
        if place == "gate":
            names = list(map(str, block["members"]))  # type: ignore[call-overload]
            report = read_toml(spec.root / facts.reports[str(block["unit"])])
            lines = sorted(
                {m["line"] for m in report.get("mutant", []) if m["id"] in names}
            )
            about = (
                f"change{'s' if len(names) > 1 else ''} {', '.join(names)} at "
                + ", ".join(f"{unit.path}:{line}" for line in lines)
            )
        else:
            about = f"rebuild {block['members'][0]}"  # type: ignore[index]
        intent = str(stored.suggestions.get(ident, {}).get("intent", "")) or next(
            (
                i.id
                for i in unit.intent
                if re.search(
                    rf"(?<![\w-]){re.escape(i.id)}(?![\w-])", str(block["reason"])
                )
            ),
            "",
        )
        at = _line_of(unit.source, f'id = "{intent}"') if intent else ""
        made.append(
            {
                "answer": answer,
                "unit": short_name(str(block["unit"])),
                "about": about,
                "tests": " and ".join(unit.evaluations),
                "records": records + at,
                "suggestion": (
                    ""
                    if answer == words.UNDECIDED
                    else _state(spec, study, stored, ident)
                ),
            }
        )
    return sorted(made, key=lambda e: _ASKING.index(e["answer"]))


def closing(n: Mapping) -> str:
    """The closing statement of a study: the result and what is left to do.

    It is the section "What to do next" of the account, and the walk and the page say it
    at the end of a study.

    Args:
        n: The numbers, as `numbers` gives them or ``account.json`` holds them.

    Returns:
        str: Markdown: one sentence on the result, a list with one entry for each answer
            that asks for a change, and how to go on.

    Examples:
        ```{python}
        from babregen.account import closing

        print(closing({"study": "s", "units": [], "todo": [], "judged": {}}))
        ```
    """
    outcomes_ = [o for u in n["units"] for o in u["outcomes"] if o is not None]
    accepted = sum(map(bool, outcomes_))
    lines = [
        f"The study is complete: {accepted} of {len(outcomes_)} rebuilds were accepted."
    ]
    helped = []  # a follow-up study says first what it found
    for c in n.get("comparisons", []):
        if c["first"] == "before" and not c["unit"]:
            more, fewer = c["second_only"], c["first_only"]
            seeds = c["both"] + more + fewer + c["neither"]
            found = (
                f"{more} more and {fewer} fewer rebuilds were accepted"
                if more + fewer
                else "the same rebuilds were accepted, so this study shows no difference"
            )
            helped.append(
                f"- {c['same']}: with the records after your changes {found} "
                f"({_many(seeds, 'seed')} of all units together)."
            )
    lines += ["", "Did your changes help?", "", *helped] if helped else []
    do = {
        "evaluation-gap": "add a test to {tests}",
        "record-gap": "say in {records} what the code must do",
        "overstrict-evaluation": (
            "loosen the test in {tests}, or write the demand into {records}"
        ),
        words.UNDECIDED: (
            'look again, and press "Change this answer" on the page (in the terminal, '
            "type c at a question) to be asked once more"
        ),
    }
    same: dict[tuple[str, str, str], list[dict]] = {}
    for e in n["todo"]:  # one entry for all that ask for the same thing
        said = do[e["answer"]].format(**e)
        same.setdefault((e["answer"], said, e["suggestion"]), []).append(e)
    done: list[str] = []  # an accepted suggestion is done, all else is still to do
    todo: list[str] = []
    for (answer, said, suggestion), alike in same.items():
        cases = "; ".join(f"{e['unit']}, {e['about']}" for e in alike)
        count = f"{len(alike)} cases: " if len(alike) > 1 else ""
        more = f" Suggestion: {suggestion}." if suggestion else ""
        entry = f"- {words.LABELS[answer]}, {count}{cases}: {said}.{more}"
        (done if str(suggestion).startswith("accepted") else todo).append(entry)
    follow = n.get("follow", {})
    if offer := follow.get("offer"):
        todo.append(
            f"- Follow-up study: {offer} babregen asks at the end of this study whether "
            "to propose it, and again at each start until it exists."
        )
    for head, entries in (("Done:", done), ("To do:", todo)):
        lines += ["", head, "", *entries] if entries else []
    if none := {k: v for k, v in n["judged"].items() if k in ("model-gap", "harmless")}:
        labels = " or ".join(words.LABELS[k] for k in none)
        count_ = sum(none.values())
        lines += [
            "",
            (
                f"For {_many(count_, 'answer')} you chose {labels}: there is nothing "
                "to change for them."
            ),
        ]
    if not offer:
        lines += [
            "",
            follow.get("ceiling")
            or (
                "When the list is done, run babregen again: a follow-up study shows "
                "whether fewer rebuilds fail."
                if done or todo
                else "There is nothing left to do: your answers ask for no change of "
                "your records or tests."
            ),
        ]
    return "\n".join(lines)


def _changed(n: Mapping) -> list[str]:
    """What the planned changes of the study made stale and how their rebuilds ended."""
    made = [c for c in n["changes"] if c["stale"] is not None]
    if not made:
        return []
    lines = [
        (
            "A planned change is a patch of your project, made on a copy after the "
            "rebuilds. It shows two things: whether the records call the units stale that "
            "you expected, and whether these units can still be rebuilt from the changed "
            "records."
        )
    ]
    for c in made:
        expected, stale = (
            ", ".join(short_name(u) for u in c[key]) or "no unit"
            for key in ("expected", "stale")
        )
        same = set(c["stale"]) == set(c["expected"])
        ended = [r["accepted"] for r in c["rebuilds"]]
        judged = len(ended) - ended.count(None)
        lines.append(
            f"- {c['name']}: the records call {stale} stale, "
            + ("as you expected." if same else f"and you expected {expected}.")
            + (
                f" {ended.count(True)} of {_many(judged, 'rebuild')} accepted."
                if judged
                else ""
            )
            + (
                f" Rebuilds aborted on every try: {ended.count(None)}."
                if None in ended
                else ""
            )
        )
    return lines


def _checked(n: Mapping) -> list[str]:
    c, controls = n["checks"], n["controls"]
    lines = [
        (
            f"- Controls, which are files whose result is known before: "
            f"{controls['right']} of {controls['planned']} gave that result."
        ),
        (
            f"- {c['same_result']} of {c['scored_again']} rebuilt modules gave the same "
            "result when the tests ran on them a second time."
        ),
        (
            "- Every row under 1 was rebuilt by one model file"
            + (
                ", from its records before your changes and from its records now."
                if any(u["bundle"] == "before" for u in n["units"])
                else " from one version of its records."
            )
            if not c["mixed_arms"]
            else f"- In {_many(c['mixed_arms'], 'row')} under 1 the model file or the "
            "records were not the same in every run. Do not rely on those counts."
        ),
    ]
    if c["aborted"]:
        lines.append(f"- Aborted runs, which are not counted: {c['aborted']}.")
    if c["left_out"]:
        lines.append(f"- Seeds that you left out: {c['left_out']}.")
    if c["deviations"]:
        lines.append(
            f"- Deviations from the protocol {n['protocol']}, written down in "
            f"deviations.toml: {c['deviations']}."
        )
    lines += [
        (
            "- The study shows what these runs did with these records. Another model, "
            "or a later version of this one, can do otherwise."
        ),
        (
            "- Few runs give a wide range: read the range under 1 and not only the share."
        ),
        (
            "- An accepted rebuild passed your tests. It can still behave differently "
            "where no test looks."
        ),
    ]
    return lines


def text(n: Mapping, todo: bool = True) -> str:
    """The account as a person reads it: fixed headings and sentences with the numbers.

    Args:
        n: The numbers, as `numbers` gives them.
        todo: Whether it holds what to do next. The walk says that once, on its own, at
            the end of a study.

    Returns:
        str: The text of ``account.md``.

    Examples:
        ```{python}
        from babregen.account import text

        print(text.__name__)  # it says the numbers of a finished study
        ```
    """
    parts = [("The rebuilds", _rebuilds(n))]
    if n["comparisons"]:
        now = (
            "records now"
            if any(c["first"] == "before" for c in n["comparisons"])
            else ""
        )
        compared = [_compared(c, now) for c in n["comparisons"]]
        if any(not c["unit"] for c in n["comparisons"]):
            compared.append(
                "The test of all units together is the one that the protocol fixes; a "
                "test of a single unit only describes it."
            )
        parts.append(("The comparison seed by seed", compared))
    parts += [("The evaluations", _evaluations(n)), ("The failed rebuilds", _failed(n))]
    if advice := said(n["advice"]):
        parts.append(
            (
                "The advice",
                [f"Before the questions, a model gave its advice. {advice}"],
            )
        )
    if questions := _questions(n.get("questions", {})):
        parts.append(("The questions to the model", questions))
    if changed := _changed(n):
        parts.append(("The planned changes", changed))
    if suggested := _suggested(n):
        parts.append(("The suggestions", suggested))
    parts += [
        ("What was checked, and what this study cannot show", _checked(n)),
    ]
    if todo:  # last and apart, under a heading of its own
        parts.append(("Part 2: What to do next", closing(n).split("\n")))
    lines = [
        f'# The account of the study "{n["study"]}" of {n["project"]}',
        "",
        "A program computed every number here from the files of the study.",
        "",
        "## Part 1: What the study did and found",
    ]
    for number, (title, body) in enumerate(parts, 1):
        part = title.startswith("Part 2")
        lines += ["", f"## {title}" if part else f"### {number} {title}", ""]
        # an empty line ends a list, and stands between two paragraphs
        body = [line for line in body if line]
        for before, line in zip(["", *body], body, strict=False):
            listed = line.startswith("- ")
            if before and not (listed and before.startswith("- ")):
                lines.append("")
            lines.append(line)
    return "\n".join(lines) + "\n"


def write_account(
    spec: RegenSpec,
    ui: UiConfig,
    facts: StudyFacts,
    offer: str = "",
    ceiling: str = "",
) -> tuple[str, ...]:
    """Write the three files of the account into the study directory.

    A file is rewritten only if its content differs.

    Args:
        spec: The records of the project.
        ui: ``regen/ui.toml`` with the plan of the study.
        facts: What the study directory holds.
        offer: As for `numbers`.
        ceiling: As for `numbers`.

    Returns:
        tuple[str, ...]: The files, as paths below the project root.

    Raises:
        ConfigurationError: If a file of the study cannot be read.

    Examples:
        ```{python}
        from babregen.account import write_account

        print(write_account.__name__)  # it writes into a finished study
        ```
    """
    made = numbers(spec, ui, facts, offer, ceiling)
    contents = (
        json.dumps(made, indent=1) + "\n",
        text(made),
        figure(made["units"], alone=True) + "\n",  # type: ignore[arg-type]
    )
    written = []
    for name, content in zip(ACCOUNT, contents, strict=True):
        rel = f"{ui.study_dir}/{name}"
        path = spec.root / rel
        if not path.is_file() or path.read_bytes() != content.encode():
            write_atomic(path, content.encode())
        written.append(rel)
    return tuple(written)
