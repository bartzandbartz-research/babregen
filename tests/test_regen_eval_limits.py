# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of the stopping rule (`babregen.limits`)."""

from __future__ import annotations

from fractions import Fraction

import pytest

from babregen.limits import (
    TIME_NOTE,
    Course,
    Limits,
    Paired,
    course,
    estimate,
    next_run,
    paired,
    sentence,
    waiting,
)

pytestmark = pytest.mark.regen


def seeds(text: str, first: int = 1) -> dict[int, bool]:
    """``"a.f"`` as outcomes: ``.`` an accepted run, ``f`` a failed run."""
    return {first + i: mark == "." for i, mark in enumerate(text)}


def test_the_default_limits():
    assert Limits() == Limits(failures=5, runs=30, hours=8.0, first_seed=1)


def test_an_arm_stops_at_its_fifth_failure():
    assert course(seeds("ff.fff"), Limits()) == Course(6, 5, "failures")
    assert course(seeds("ff.ff"), Limits()) == Course(5, 4, "open")


def test_an_arm_stops_at_thirty_runs():
    assert course(seeds("." * 30), Limits()) == Course(30, 0, "runs")
    assert course(seeds("." * 29), Limits()) == Course(29, 0, "open")
    # the last allowed failure in the last allowed run is a stop by failures
    assert course(seeds("." * 25 + "f" * 5), Limits()) == Course(30, 5, "failures")


def test_the_time_limit_stops_an_arm_that_is_still_open():
    assert course(seeds(".f"), Limits(), time_up=True) == Course(2, 1, "time")
    assert course({}, Limits(), time_up=True) == Course(0, 0, "time")
    assert course(seeds("fffff"), Limits(), time_up=True).stop == "failures"
    assert next_run([("a", "full")], {}, Limits(hours=2.0), 2.0) is None
    assert next_run([("a", "full")], {}, Limits(hours=2.0), 1.9) == (("a", "full"), 1)


def test_the_count_starts_at_the_first_seed_and_ends_at_a_gap():
    outcomes = {1: False, 2: True, 4: False, 5: False}
    assert course(outcomes, Limits()) == Course(2, 1, "open")
    assert course(outcomes, Limits(first_seed=4)) == Course(2, 2, "open")
    assert course(outcomes, Limits(first_seed=11)) == Course(0, 0, "open")


def test_runs_after_the_stop_do_not_count():
    assert course(seeds("fffff..f"), Limits()) == Course(5, 5, "failures")
    assert course(seeds("..f"), Limits(runs=2)) == Course(2, 0, "runs")


def test_a_seed_that_was_left_out_is_passed_over():
    outcomes = {1: False, 2: None, 3: True}
    assert course(outcomes, Limits()) == Course(2, 1, "open")
    arm = ("a", "full")
    assert next_run([arm], {arm: outcomes}, Limits(), 0.0) == (arm, 4)


def test_the_arms_advance_together_in_the_order_of_the_plan():
    arms = [("b", "full"), ("a", "full"), ("a", "contract")]
    outcomes: dict[tuple[str, str], dict[int, bool]] = {arm: {} for arm in arms}
    made = []
    for _ in range(7):
        step = next_run(arms, outcomes, Limits(), 0.0)
        assert step is not None
        arm, seed = step
        made.append((arm, seed))
        outcomes[arm][seed] = True
    assert made == [(arm, 1) for arm in arms] + [(arm, 2) for arm in arms] + [
        (arms[0], 3)
    ]


def test_an_arm_that_stopped_gets_no_further_run():
    hard, easy = ("hard", "full"), ("easy", "full")
    outcomes = {hard: seeds("fffff"), easy: seeds(".....")}
    assert next_run([hard, easy], outcomes, Limits(), 0.0) == (easy, 6)
    assert next_run([hard], outcomes, Limits(), 0.0) is None


def ends(limits: Limits) -> dict[Course, int]:
    """Every course in which `course` stops an arm, with the number of ways to reach it."""
    found: dict[Course, int] = {}
    states = {(0, 0): 1}
    while states:
        following: dict[tuple[int, int], int] = {}
        for (runs, failed), ways in states.items():
            for mark in ".f":
                before = "f" * failed + "." * (runs - failed)
                reached = course(seeds(before + mark), limits)
                if reached.stop == "open":
                    state = (reached.runs, reached.failed)
                    following[state] = following.get(state, 0) + ways
                else:
                    found[reached] = found.get(reached, 0) + ways
        states = following
    return found


@pytest.mark.parametrize("failures", [5, 15])
def test_the_estimate_has_no_bias_and_the_interval_covers_95_percent(failures):
    limits = Limits(failures=failures)
    table = []
    for reached, ways in ends(limits).items():
        found = estimate(reached)
        assert found is not None and found.low <= found.rate <= found.high
        rate = Fraction(found.rate).limit_denominator(1000)
        table.append((reached, ways, rate, found.low, found.high))

    def chance(reached: Course, ways: int, p):
        return ways * p**reached.failed * (1 - p) ** (reached.runs - reached.failed)

    # The expected estimate is a polynomial in p of degree 30 at most: exact equality
    # with p at 65 points proves that the estimator has no bias at any p.
    for k in range(65):
        p = Fraction(k, 64)
        assert sum(chance(c, w, p) for c, w, *_ in table) == 1
        assert sum(chance(c, w, p) * rate for c, w, rate, *_ in table) == p
    # The coverage jumps at the ends of the intervals only, so it is smallest next to one.
    points = {k / 1000 for k in range(1001)}
    for *_, low, high in table:
        points |= {low - 1e-9, low + 1e-9, high - 1e-9, high + 1e-9}
    lowest = min(
        sum(chance(c, w, p) for c, w, _, low, high in table if low <= p <= high)
        for p in points
        if 0 <= p <= 1
    )
    assert lowest >= 0.95


def test_an_arm_without_a_run_has_no_estimate():
    assert estimate(Course(0, 0, "open")) is None
    assert sentence(Course(0, 0, "time")) == (
        "0 of 0 runs failed. It stopped because the time limit of the study is used up."
    )


@pytest.mark.parametrize(
    ("reached", "words"),
    [
        (
            Course(7, 5, "failures"),
            (
                "5 of 7 runs failed. It stopped because a unit stops at 5 failed runs. "
                "About 67% of rebuilds would fail; with 7 runs, the true share can lie "
                "anywhere between 29% and 96%."
            ),
        ),
        (
            Course(30, 2, "runs"),
            (
                "2 of 30 runs failed. It stopped because all 30 runs of the study are "
                "done. About 7% of rebuilds would fail; with 30 runs, the true share can "
                "lie anywhere between 1% and 22%."
            ),
        ),
        (
            Course(30, 0, "runs"),
            (
                "0 of 30 runs failed. It stopped because all 30 runs of the study are "
                "done. About 0% of rebuilds would fail; with 30 runs, the true share can "
                "lie anywhere between 0% and 12%."
            ),
        ),
        (
            Course(9, 1, "time"),
            (
                "1 of 9 runs failed. It stopped because the time limit of the study is "
                "used up. About 11% of rebuilds would fail; with 9 runs, the true share "
                "can lie anywhere between 0% and 48%."
            ),
        ),
        (Course(9, 3, "open"), "3 of 9 runs failed so far."),
    ],
)
def test_the_sentence_of_an_arm(reached, words):
    assert sentence(reached) == words


def test_the_note_below_a_table_with_a_row_stopped_by_time():
    assert TIME_NOTE == (
        "The time limit is not part of the exact calculation, because a failed run takes "
        "longer than an accepted one. Read that rate as a description."
    )


def test_paired_counts_and_p_are_exact():
    """The expected values are computed by hand: with n differing seeds, of which m are on
    the rarer side, p is 2 * (C(n, 0) + ... + C(n, m)) / 2**n, at most 1."""
    first = {1: True, 2: True, 3: True, 4: False, 5: False, 6: True, 7: None, 8: True}
    second = {
        1: True,
        2: False,
        3: False,
        4: False,
        5: True,
        6: False,
        7: True,
        9: False,
    }
    # seed 7 is left out of one arm, 8 and 9 are in one arm only; 2 * (1 + 4) / 16
    assert paired(first, second) == Paired(1, 3, 1, 1, 0.625)
    assert paired(second, first) == Paired(1, 1, 3, 1, 0.625)

    def differing(one: int, other: int) -> float:
        a = {seed: seed < one for seed in range(one + other)}
        return paired(a, {seed: not accepted for seed, accepted in a.items()}).p

    assert differing(5, 0) == 0.0625
    assert differing(6, 0) == 0.03125
    assert differing(8, 2) == 112 / 1024  # 2 * (1 + 10 + 45)
    assert differing(3, 3) == 1.0  # 84 / 64, cut at 1
    assert differing(0, 0) == 1.0
    assert paired({}, {}) == Paired(0, 0, 0, 0, 1.0)
    # units are pooled by keys of unit and seed
    pooled = {("a", 1): True, ("b", 1): True}
    assert paired(pooled, dict.fromkeys(pooled, False)).first_only == 2


def test_a_stop_at_the_first_failure_names_no_share_of_zero():
    said = sentence(Course(5, 1, "failures"))
    assert said.startswith("1 of 5 runs failed.")
    assert "0% of rebuilds" not in said
    assert "gives no single share" in said
    assert "between 1% and 72%" in said


def test_counting_ends_at_the_first_missing_seed_and_a_stop_elsewhere_holds():
    limits = Limits(failures=2, runs=10)
    # two failures of this machine stop the arm whatever the others give
    mine = {1: False, 5: False}
    assert next_run(["a"], {"a": mine}, limits, 0.0, 1, 4) is None
    assert next_run(["a"], {"a": {1: True}}, limits, 0.0, 1, 4) == ("a", 5)
    assert next_run(["a"], {}, limits, 0.0, 3, 4) == ("a", 3)
    # a machine whose time is used up is not waited for
    hours = {1: 0.0, 2: 9.0}
    assert waiting(["a"], {"a": {1: True, 3: True}}, Limits(runs=4), hours, 1) == 0
    hours = {1: 0.0, 2: 0.0}
    assert waiting(["a"], {"a": {1: True, 3: True}}, Limits(runs=4), hours, 1) == 2
