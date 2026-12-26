# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The stopping rule of a study: which run comes next, what the runs say, and how two arms
compare.

An arm is one unit that one model rebuilds from one bundle. It runs seed after seed and
stops at the first of three limits: a number of failed runs, a number of runs, or the time limit of the study.
The outcomes of an arm are a mapping of the seed to whether the run was accepted. A seed
that the person left out as a deviation maps to None: it is passed over and not counted.

The rule reads the outcomes in seed order, so it gives the same answer wherever and in
whatever order the runs were made. A study may split its seeds over several machines:
machine k runs every N-th seed, starting with seed k of the range. The module computes and nothing else: it reads no file
and imports nothing of babregen.
"""

from __future__ import annotations

import math
from collections.abc import Hashable, Mapping, Sequence
from dataclasses import dataclass

__all__ = [
    "KINDS_ASKED",
    "TIME_NOTE",
    "Course",
    "Estimate",
    "Limits",
    "Paired",
    "course",
    "estimate",
    "machine_of",
    "needed",
    "next_run",
    "paired",
    "sentence",
    "waiting",
]

TIME_NOTE = (
    "The time limit is not part of the exact calculation, because a failed run takes "
    "longer than an accepted one. Read that rate as a description."
)
"""The note below a table that has a row which the time limit stopped."""

KINDS_ASKED = 3
"""How many kinds of failure of a unit a person judges: those with the most failed runs."""

_TAIL = 0.025  # each side of the 95 % interval


@dataclass(frozen=True)
class Limits:
    """The limits of the stopping rule.

    Attributes:
        failures (int): An arm stops at this number of failed runs.
        runs (int): An arm stops at this number of runs.
        hours (float): No run of the study starts after this number of machine hours.
        first_seed (int): The seed of the first run of each arm.

    Examples:
        ```{python}
        from babregen.limits import Limits

        print(Limits())
        ```
    """

    failures: int = 5
    runs: int = 30
    hours: float = 8.0
    first_seed: int = 1


@dataclass(frozen=True)
class Course:
    """How far one arm has come.

    Attributes:
        runs (int): The runs that count.
        failed (int): The failed runs among them.
        stop (str): ``failures``, ``runs`` or ``time`` for an arm that stopped,
            ``open`` for an arm that needs another run, and ``missing`` for an arm
            whose next run lies on another machine that a person does not wait for.

    Examples:
        ```{python}
        from babregen.limits import Course

        print(Course(7, 5, "failures"))
        ```
    """

    runs: int
    failed: int
    stop: str


@dataclass(frozen=True)
class Estimate:
    """The failure rate of an arm with its 95 % interval.

    Attributes:
        rate (float): The estimate of the failure rate.
        low (float): The lower end of the Clopper-Pearson interval.
        high (float): The upper end of the interval.

    Examples:
        ```{python}
        from babregen.limits import Course, estimate

        print(estimate(Course(30, 2, "runs")))
        ```
    """

    rate: float
    low: float
    high: float


def course(
    outcomes: Mapping[int, bool | None], limits: Limits, time_up: bool = False
) -> Course:
    """Count the runs of one arm, seed after seed, until the rule stops it.

    The seeds are read from ``limits.first_seed`` upwards. The count ends at the first seed
    without an outcome, and at the seed that gives the last allowed failure or the last
    allowed run; later runs do not count.

    Args:
        outcomes: Whether the run of each seed was accepted; None for a seed left out.
        limits: The limits of the rule.
        time_up: Whether the time limit of the study is used up.

    Returns:
        Course: The runs and failures that count, and why the arm stopped.

    Examples:
        ```{python}
        from babregen.limits import Limits, course

        print(course({1: False, 2: True, 3: False, 5: False}, Limits(failures=2)))
        ```
    """
    seed, runs, failed = limits.first_seed, 0, 0
    while seed in outcomes:
        accepted = outcomes[seed]
        seed += 1
        if accepted is None:
            continue
        runs += 1
        failed += not accepted
        if failed == limits.failures:
            return Course(runs, failed, "failures")
        if runs == limits.runs:
            return Course(runs, failed, "runs")
    return Course(runs, failed, "time" if time_up else "open")


def machine_of(seed: int, limits: Limits, machines: int) -> int:
    """The number, from 1, of the machine that runs `seed` of every arm.

    Args:
        seed: A seed of the study.
        limits: The limits of the rule, for the first seed.
        machines: The number of machines of the study.

    Returns:
        int: The number of the machine.

    Examples:
        ```{python}
        from babregen.limits import Limits, machine_of

        print([machine_of(seed, Limits(), 4) for seed in range(1, 7)])
        ```
    """
    return (seed - limits.first_seed) % machines + 1


def needed(results: Mapping[int, bool | None], seed: int, limits: Limits) -> bool:
    """Whether the run of `seed` can still count.

    An earlier seed without an outcome, a run of another machine that is not here, is
    taken as accepted: the arm is certainly not at its stop before `seed` otherwise.

    Args:
        results: The outcomes of the arm that are here, as `course` reads them.
        seed: The seed in question.
        limits: The limits of the rule.

    Returns:
        bool: False if the arm has stopped before `seed` whatever the other runs give.

    Examples:
        ```{python}
        from babregen.limits import Limits, needed

        print(needed({1: False, 5: False}, 9, Limits(failures=2)))
        ```
    """
    before = {n: results.get(n, True) for n in range(limits.first_seed, seed)}
    return course(before, limits).stop == "open"


def next_run[A: Hashable](
    arms: Sequence[A],
    outcomes: Mapping[A, Mapping[int, bool | None]],
    limits: Limits,
    hours_used: float,
    machine: int = 1,
    machines: int = 1,
) -> tuple[A, int] | None:
    """The run that comes next in a study on one of its machines.

    It is the open arm with the smallest next seed, and among equal seeds the arm that
    stands first in the plan. All arms therefore advance together, compared arms get the
    same seeds, and the time limit cuts all of them at about the same seed.

    Args:
        arms: The arms, in the order of the plan (`babregen.studyplan.StudyPlan.arms`).
        outcomes: The outcomes of each arm, as `course` reads them; an arm without a run
            may be left out.
        limits: The limits of the rule.
        hours_used: The machine hours of the runs of this machine so far.
        machine: The number of this machine, from 1.
        machines: The number of machines; this machine runs every `machines`-th seed.

    Returns:
        tuple[A, int] | None: The arm and the seed, or None if every arm has
            stopped or the time limit is used up.

    Examples:
        ```{python}
        from babregen.limits import Limits, next_run

        arms = [("calc", "full"), ("text", "full")]
        print(next_run(arms, {("calc", "full"): {1: True}}, Limits(), 0.5))
        ```
    """
    if hours_used >= limits.hours:
        return None
    found: list[tuple[A, int]] = []
    for arm in arms:
        results = outcomes.get(arm, {})
        seed = limits.first_seed + machine - 1
        while seed in results:
            seed += machines
        if needed(results, seed, limits):
            found.append((arm, seed))
    return min(found, key=lambda pair: pair[1], default=None)


def waiting[A: Hashable](
    arms: Sequence[A],
    outcomes: Mapping[A, Mapping[int, bool | None]],
    limits: Limits,
    hours: Mapping[int, float],
    machine: int,
) -> int:
    """The most runs of the other machines that are not here and can still count.

    Args:
        arms: The arms of the study.
        outcomes: The outcomes of each arm that are here.
        limits: The limits of the rule; the time limit counts for each machine.
        hours: The machine hours of the runs of each machine, for all machines.
        machine: The number of this machine.

    Returns:
        int: The seeds without an outcome whose machine has time left.

    Examples:
        ```{python}
        from babregen.limits import Limits, waiting

        print(waiting(["a"], {"a": {1: True, 3: True}}, Limits(runs=4), {1: 0, 2: 0}, 1))
        ```
    """
    count = 0
    for arm in arms:
        results = outcomes.get(arm, {})
        seed = limits.first_seed
        while needed(results, seed, limits):
            other = machine_of(seed, limits, len(hours))
            if seed not in results and other != machine:
                count += hours[other] < limits.hours
            seed += 1
    return count


def _at_least(x: int, n: int, p: float) -> float:
    """The probability of `x` or more failures in `n` runs with failure rate `p`."""
    return sum(math.comb(n, k) * p**k * (1 - p) ** (n - k) for k in range(x, n + 1))


def _rate_with(x: int, n: int, probability: float) -> float:
    """The failure rate at which `x` or more failures in `n` runs have `probability`."""
    low, high = 0.0, 1.0
    for _ in range(60):
        middle = (low + high) / 2
        if _at_least(x, n, middle) < probability:
            low = middle
        else:
            high = middle
    return (low + high) / 2


def estimate(c: Course) -> Estimate | None:
    """The failure rate that the runs of an arm give, with its 95 % interval.

    An arm that stopped at its F-th failure in run n has the rate (F-1)/(n-1): the usual
    fraction F/n is too high under such a stop. Every other arm has the fraction of failed
    runs. Both together have no bias. The interval is that of Clopper and Pearson for the
    failures in the runs; it covers the true rate in at least 95 % of the cases for the
    limits of 5 and of 15 failures with 30 runs. The time limit is not part of this
    calculation (`TIME_NOTE`).

    Args:
        c: The course of the arm.

    Returns:
        Estimate | None: The estimate, or None for an arm without a run.

    Examples:
        ```{python}
        from babregen.limits import Course, estimate

        print(estimate(Course(7, 5, "failures")))
        ```
    """
    x, n = c.failed, c.runs
    if n == 0:
        return None
    if c.stop == "failures":
        rate = (x - 1) / (n - 1) if n > 1 else 1.0
    else:
        rate = x / n
    low = 0.0 if x == 0 else _rate_with(x, n, _TAIL)
    high = 1.0 if x == n else _rate_with(x + 1, n, 1 - _TAIL)
    return Estimate(rate, low, high)


@dataclass(frozen=True)
class Paired:
    """Two arms compared seed by seed.

    Attributes:
        both (int): The seeds that both arms accepted.
        first_only (int): The seeds that only the first arm accepted.
        second_only (int): The seeds that only the second arm accepted.
        neither (int): The seeds that both arms rejected.
        p (float): The p value of the exact two-sided sign test of the seeds that only
            one arm accepted (McNemar); 1 if there is no such seed.

    Examples:
        ```{python}
        from babregen.limits import Paired

        print(Paired(both=4, first_only=6, second_only=0, neither=5, p=0.03125))
        ```
    """

    both: int
    first_only: int
    second_only: int
    neither: int
    p: float


def paired[K: Hashable](
    first: Mapping[K, bool | None], second: Mapping[K, bool | None]
) -> Paired:
    """Compare the outcomes of two arms on the seeds that both have.

    A seed that one arm lacks or left out is not compared. The keys are seeds, or for a
    comparison that pools several units pairs of unit and seed. Give only the outcomes
    that count, without the runs past the stop of an arm.

    Args:
        first: The outcomes of the first arm, as `course` reads them.
        second: The outcomes of the second arm.

    Returns:
        Paired: The four counts and the p value.

    Examples:
        ```{python}
        from babregen.limits import paired

        print(paired({1: True, 2: True, 3: False}, {1: False, 2: True, 4: True}))
        ```
    """
    seen = [
        (first[key], second[key])
        for key in first
        if first[key] is not None and second.get(key) is not None
    ]
    one, other = seen.count((True, False)), seen.count((False, True))
    differ = one + other
    tail = sum(math.comb(differ, k) for k in range(min(one, other) + 1))
    return Paired(
        seen.count((True, True)),
        one,
        other,
        seen.count((False, False)),
        min(1.0, 2 * tail / 2**differ),
    )


def sentence(c: Course) -> str:
    """What the runs of an arm show, in words that need no other text.

    Args:
        c: The course of the arm.

    Returns:
        str: The counts, why the arm stopped, and the failure rate with its interval. An
            open arm has the counts only.

    Examples:
        ```{python}
        from babregen.limits import Course, sentence

        print(sentence(Course(7, 5, "failures")))
        print(sentence(Course(9, 3, "open")))
        ```
    """
    counts = f"{c.failed} of {c.runs} runs failed"
    if c.stop == "open":
        return f"{counts} so far."
    why = {
        "failures": f"a unit stops at {c.failed} failed run{'s' if c.failed != 1 else ''}",
        "runs": f"all {c.runs} runs of the study are done",
        "time": "the time limit of the study is used up",
        "missing": "the runs of another machine are not here",
    }[c.stop]
    stopped = f"{counts}. It stopped because {why}."
    found = estimate(c)
    if found is None:
        return stopped
    runs = f"with {c.runs} run{'s' if c.runs != 1 else ''}"
    span = f"anywhere between {found.low:.0%} and {found.high:.0%}"
    # a stop at the first failure gives the rate 0, which no "0%" may say beside it
    if c.failed and not found.rate:
        return (
            f"{stopped} A stop at the first failed run gives no single share; {runs}, "
            f"the true share of failing rebuilds can lie {span}."
        )
    return (
        f"{stopped} About {found.rate:.0%} of rebuilds would fail; {runs}, the true "
        f"share can lie {span}."
    )
