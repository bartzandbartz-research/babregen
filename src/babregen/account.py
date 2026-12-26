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
from collections.abc import Mapping
from itertools import combinations
from pathlib import Path

from babregen._tools import read_toml, write_atomic
from babregen.chart import figure, short_name
from babregen.decide import words
from babregen.decide.answers import Answers, count, read, said
from babregen.decide.items import failure_kinds
from babregen.limits import (
    KINDS_ASKED,
    TIME_NOTE,
    Course,
    course,
    estimate,
    paired,
    sentence,
)
from babregen.spec import RegenSpec
from babregen.studyfacts import (
    ACCOUNT,
    DEVIATIONS,
    StudyFacts,
    failed_runs,
    hours_used,
    outcomes,
    past_stop,
    read_deviations,
)
from babregen.studyplan import UiConfig, model_tag

__all__ = ["RUN_SAID", "comparisons", "counts", "numbers", "text", "write_account"]

RUN_SAID = (
    "A run is one attempt of the model to write a unit anew from its records (a "
    "rebuild). It is accepted if the new module passes the tests."
)
"""What a run is, in the words of the walk, the page and the account."""

# What a person answered, as a clause about one or several cases.
_ANSWERED = {t.name: t.choice for t in (*words.GATE, *words.CODING)} | {
    "unknown": "you could not decide"
}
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
    for arm in plan.arms:
        tries, label = facts.arms.get(arm, {}), plan.label(arm.model)
        results = outcomes(tries, blocks, arm.unit, arm.bundle, label)
        past = past_stop(results, plan.limits)
        reached: Course = course(results, plan.limits, facts.hours >= plan.limits.hours)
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
        pairs.setdefault((key, one[key], other[key]), []).append((one, other))
    made = []
    for (key, first, second), listed in pairs.items():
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
            fixed = mine[0][0]["model" if key == "bundle" else "bundle"]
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
                "contract_failed": sum(
                    u["failed"]
                    for u in units
                    if u["unit"] == unit and u["bundle"] != "full"
                ),
            }
        )
    return made


def _suggestions(stored: Answers) -> dict[str, object]:
    """What became of the suggestions of a model, and what they closed."""

    def answer(block: Mapping) -> str:
        return str(stored.decisions.get(str(block["id"]), {}).get("answer", ""))

    accepted = [b for b in stored.suggested if answer(b) == "accept"]
    closed: dict[str, set[str]] = {}
    for block in accepted:
        if block["kind"] == "evaluation":
            closed.setdefault(str(block["unit"]), set()).update(
                map(str, block["notices"])  # type: ignore[call-overload]
            )
    asked: dict[str, list[bool]] = {}
    for ident, block in stored.decisions.items():
        if block.get("place") == "coding" and block.get("answer") in (
            "records",
            "evaluation",
        ):
            latest = stored.suggestions.get(ident)
            done = latest is not None and answer(latest) == "accept"
            asked.setdefault(str(block["unit"]), []).append(done)
    open_ = [
        {
            "unit": str(block["unit"]),
            "kind": str(block["kind"]),
            "problem": str(block["problem"]),
        }
        for block in stored.suggestions.values()
        if block["problem"] or answer(block) == "not applied"
    ]
    return {
        "made": len(stored.suggested),
        "failed": sum(bool(b["problem"]) for b in stored.suggested)
        + sum(answer(b) == "not applied" for b in stored.suggested),
        "accepted": len(accepted),
        "refused": sum(answer(b) == "leave" for b in stored.suggested),
        "closed": {unit: sorted(names) for unit, names in closed.items()},
        "reworded": sorted(unit for unit, done in asked.items() if all(done)),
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


def numbers(spec: RegenSpec, ui: UiConfig, facts: StudyFacts) -> dict[str, object]:
    """Every number of a finished study, as ``account.json`` holds it.

    Args:
        spec: The records of the project.
        ui: ``regen/ui.toml`` with the plan of the study.
        facts: What the study directory holds.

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
        **made,
        "mutation": _judged(made["mutation"], read(study)),  # type: ignore[arg-type]
        "comparisons": comparisons(made["units"]),  # type: ignore[arg-type]
        "suggestions": _suggestions(read(study)),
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
        return f"for {whom}, {_ANSWERED[next(iter(sizes))]}"
    return "; ".join(
        f"for {_many(n, word)}, {_ANSWERED[answer]}"
        for answer, n in sorted(sizes.items())
    )


def _rebuilds(n: Mapping) -> list[str]:
    units = n["units"]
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
    lines += [
        f"- {short_name(u['unit'], u['bundle'], u['model'])}: {u['sentence']}"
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


def _compared(c: Mapping) -> str:
    named = [
        _BUNDLES[x] if c["differ_in"] == "bundle" else x
        for x in (c["first"], c["second"])
    ]
    fixed = c["same"]
    if c["differ_in"] == "model" and fixed != "full":
        fixed = f"{fixed} bundle"
    elif c["differ_in"] == "model":
        fixed = ""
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
    total = sum(f["failed"] + f["contract_failed"] for f in n["failures"])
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
    return lines


def _suggested(n: Mapping) -> list[str]:
    """What became of the suggestions, or nothing if the model made none."""
    s = n["suggestions"]
    still = [_still(r) for r in n["recheck"]]
    if not s["made"]:
        return still
    lines = [
        (
            f"A model wrote {_many(s['made'], 'suggestion')} for your answers. You accepted "
            f"{s['accepted']}, each in a commit of its own, and did not accept "
            f"{s['refused']}. {s['failed']} did not pass the check of the program."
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


def _next(n: Mapping, study: str) -> list[str]:
    """What the answers leave for the person to do."""
    lines = []
    done = n["suggestions"]
    gaps = [
        f"{short_name(m['unit'])} {', '.join(left)}"
        for m in n["mutation"]
        if (
            left := [
                name
                for name in m["judged"].get("gap", [])
                if name not in done["closed"].get(m["unit"], [])
            ]
        )
    ]
    if gaps:
        lines.append(
            "- Write tests for the changes where an evaluation is missing: "
            f"{'; '.join(gaps)}. Each change is shown under its name in the files of "
            f"{study}/mutation/."
        )
    advice = {
        "records": (
            "- Say more clearly in the records what the code must do (the intent items "
            "in regen/units/), for {}."
        ),
        "evaluation": (
            "- Loosen the tests that ask for something that no record states, or write "
            "the demand into the records, for {}."
        ),
        "generator": (
            "- Change nothing for the failures that are a mistake of the model ({}): "
            "your records say what the code must do."
        ),
    }
    for answer, said_so in advice.items():
        if units := [
            short_name(f["unit"])
            for f in n["failures"]
            if answer in f["answers"]
            and (answer == "generator" or f["unit"] not in done["reworded"])
        ]:
            lines.append(said_so.format(" and ".join(units)))
    undecided = sum(
        "unknown" in part
        for part in (
            *(m["judged"] for m in n["mutation"]),
            *(f["answers"] for f in n["failures"]),
        )
    )
    if undecided:
        lines.append(
            "- Look again at what you could not decide: delete those blocks in "
            f"{study}/decisions.toml, and babregen asks you again."
        )
    open_ = gaps or any(line.startswith(("- Say", "- Loosen")) for line in lines)
    if not (open_ or done["accepted"]):
        lines.insert(0, "Your answers ask for no change of your records or tests.")
    else:
        lines.append(
            "After these changes, a new study shows whether fewer rebuilds fail."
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
            "- Every unit was rebuilt by one model file from one version of its records."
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


def text(n: Mapping) -> str:
    """The account as a person reads it: fixed headings and sentences with the numbers.

    Args:
        n: The numbers, as `numbers` gives them.

    Returns:
        str: The text of ``account.md``.

    Examples:
        ```{python}
        from babregen.account import text

        print(text.__name__)  # it says the numbers of a finished study
        ```
    """
    study = f"regen/runs/{n['study']}"
    parts = [("The rebuilds", _rebuilds(n))]
    if n["comparisons"]:
        parts.append(
            ("The comparison seed by seed", [_compared(c) for c in n["comparisons"]])
        )
    parts += [("The evaluations", _evaluations(n)), ("The failed rebuilds", _failed(n))]
    if advice := said(n["advice"]):
        parts.append(
            (
                "The advice",
                [f"Before the questions, a model gave its advice. {advice}"],
            )
        )
    if suggested := _suggested(n):
        parts.append(("The suggestions", suggested))
    parts += [
        ("What to do next", _next(n, study)),
        ("What was checked, and what this study cannot show", _checked(n)),
    ]
    lines = [
        f'# The account of the study "{n["study"]}" of {n["project"]}',
        "",
        "A program computed every number here from the files of the study.",
    ]
    for number, (title, body) in enumerate(parts, 1):
        lines += ["", f"## {number} {title}", ""]
        # an empty line ends a list, and stands between two paragraphs
        for before, line in zip(["", *body], body, strict=False):
            listed = line.startswith("- ")
            if before and not (listed and before.startswith("- ")):
                lines.append("")
            lines.append(line)
    return "\n".join(lines) + "\n"


def write_account(spec: RegenSpec, ui: UiConfig, facts: StudyFacts) -> tuple[str, ...]:
    """Write the three files of the account into the study directory.

    A file is rewritten only if its content differs.

    Args:
        spec: The records of the project.
        ui: ``regen/ui.toml`` with the plan of the study.
        facts: What the study directory holds.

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
    made = numbers(spec, ui, facts)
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
