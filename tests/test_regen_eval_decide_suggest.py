# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of the suggestions (`babregen.decide.suggest`)."""

from __future__ import annotations

import tomllib

import pytest
from conftest import git_available
from walk_project import UNIT, git, project, put

from babregen import load_spec, run_checks
from babregen._tools import ConfigurationError
from babregen.decide import suggest
from babregen.mutation import mutation_score, score_toml

pytestmark = [
    pytest.mark.regen,
    pytest.mark.skipif(not git_available(), reason="git is not installed"),
]

MODULE = '''"""Calculator."""

LIMIT = 100


def add(a: int, b: int) -> int:
    """Add two numbers."""
    if a > LIMIT:
        raise ValueError("too large")
    return a + b
'''

GOOD_TEST = """def test_a_first_summand_above_the_limit_raises_value_error():
    with pytest.raises(ValueError):
        add(LIMIT + 1, 0)
"""


def reply(code: str, intent: str = "C-1") -> str:
    return f"intent: {intent}\nreason: It adds above the limit.\n```python\n{code}```\n"


def sentence(new: str, intent: str = "C-1") -> str:
    return f"intent: {intent}\nreason: The limit was open.\ninvariant: {new}\n"


class Model:
    """A model that answers with the replies it is given and keeps the requests."""

    def __init__(self, *replies: str) -> None:
        self.replies = list(replies)
        self.asked: list[tuple[str, str, list[str], int]] = []

    def __call__(self, system, user, follow, seed):
        self.asked.append((system, user, list(follow), seed))
        return self.replies.pop(0), ""


@pytest.fixture
def made(tmp_path):
    """A project with a survivor, its report and a failed rebuild."""
    root = project(tmp_path / "demo")
    put(root, "src/samplepkg/core/calc.py", MODULE)
    record = root / "regen/units/core.calc.toml"
    text = record.read_text().replace('public = ["add"]', 'public = ["LIMIT", "add"]')
    record.write_text(text)
    git(root, "commit", "-qam", "a limit")
    spec = load_spec(root)
    report = mutation_score(spec, UNIT, python=None, timeout=60)
    study = root / "regen/runs/study"
    put(root, f"regen/runs/study/mutation/{UNIT}.toml", score_toml(report))
    alive = tuple(r.mutant.id for r in report.results if not r.killed)
    assert alive
    run = "regen/runs/study/core.calc-full-seed1-try1"
    put(
        root,
        f"{run}/run.toml",
        'unit = "core.calc"\nprotocol = "regeneration"\nstatus = "completed"\n'
        f'accepted = false\n[base]\ncommit = "{"0" * 40}"\n[final]\nattempt = 1\n'
        "[[attempt]]\nn = 1\nwrote_module = true\nevaluations_passed = 0\n"
        "evaluations_failed = 1\n",
    )
    put(
        root,
        f"{run}/evaluations-1.txt",
        "___________________ test_add ___________________\n\n"
        "    def test_add():\n>       assert add(2, 3) == 5\n"
        "E       assert -1 == 5\n\n"
        "babregen: failing evaluations\n"
        "FAILED tests/test_regen_eval_calc.py::test_add\n",
    )
    return spec, study, alive


def gate(alive):
    """The question of a gap and its answer."""
    item = {
        "id": "gate-x",
        "place": "gate",
        "unit": UNIT,
        "names": list(alive),
        "material": {
            "records": "## Intent\n",
            "module": ("calc.py", MODULE),
            "changes": [{"id": i, "diff": "-a\n+b"} for i in alive],
        },
    }
    return item, decided("gate", "evaluation-gap", alive) | {"reason": "why"}


def coding(answer: str = "record-gap"):
    """The question of a failed rebuild and its answer."""
    item = {
        "id": "coding-x",
        "place": "coding",
        "unit": UNIT,
        "names": ["tests/test_regen_eval_calc.py::test_add"],
        "members": ["core.calc-full-seed1-try1"],
    }
    decision = decided("coding", answer, item["members"]) | {"reason": "add them"}
    return item, decision


def test_a_suggested_evaluation_must_notice_its_gap(made):
    spec, study, alive = made
    item, decision = gate(alive)
    nothing = "def test_two_and_two():\n    assert add(2, 2) == 4\n"
    model = Model(reply(nothing), reply(GOOD_TEST))
    block = suggest.make(spec, item, decision, study=study, ask=model)
    assert block["problem"] == "" and block["seed"] == 2
    assert set(block["notices"]) <= set(alive) and block["notices"]
    assert len(block["how"]) == len(block["notices"])
    # the retry holds the refused reply and why it was refused
    _, _, follow, seed = model.asked[1]
    assert follow[0] == reply(nothing) and seed == 2
    assert "the test notices none of the changes" in follow[1]
    both = suggest.make(
        spec, item, decision, study=study, ask=Model(reply(nothing), reply(nothing))
    )
    assert both["problem"] == "the test notices none of the changes"
    assert both["text"] == "" and both["notices"] == []


def test_a_test_that_fails_on_the_module_is_refused(made):
    spec, study, alive = made
    item, decision = gate(alive)
    wrong = reply("def test_wrong():\n    assert add(1, 1) == 3\n")
    block = suggest.make(spec, item, decision, study=study, ask=Model(wrong, wrong))
    assert block["problem"].startswith("the test fails on the module as it is: ")


@pytest.mark.parametrize(
    ("body", "problem"),
    [
        ("_p, q = 1, add(1, 1)\n    assert q == 2", ""),
        ("assert add(1, 1).__class__", "the test uses the private name __class__"),
        ("assert _helper()", "the test uses the private name _helper"),
        ("import os", "the test has an import statement"),
    ],
)
def test_a_private_name_is_refused_only_if_unbound_or_an_attribute(body, problem):
    assert suggest._form(f"def test_x():\n    {body}\n", set())[1] == problem


def test_the_import_of_a_public_name_is_added(made):
    spec, study, alive = made
    item, decision = gate(alive)
    block = suggest.make(spec, item, decision, study=study, ask=Model(reply(GOOD_TEST)))
    # add is imported by the file of the evaluations, LIMIT is not
    assert "    from samplepkg.core.calc import LIMIT\n" in block["text"]


def test_no_intent_item_promises_is_listed_and_not_asked_again(made):
    spec, study, alive = made
    item, decision = gate(alive)
    model = Model("intent: none\nreason: Nothing promises it.\n")
    block = suggest.make(spec, item, decision, study=study, ask=model)
    assert block["problem"] == "no intent item promises this behaviour"
    assert len(model.asked) == 1


def test_a_record_gap_of_a_change_asks_for_a_sentence(made):
    spec, study, alive = made
    item, decision = gate(alive)
    decision |= {"answer": "record-gap", "reason": "add them"}
    assert suggest.kind(decision) == "sentence"
    model = Model(sentence("The result is the sum of both numbers."))
    block = suggest.make(spec, item, decision, study=study, ask=model)
    assert block["problem"] == ""
    system, user, _, _ = model.asked[0]
    assert "The records do not state what matters here. Reason: add them" in user
    assert "no evaluation noticed" in user and "return a + b" not in system + user


def test_the_role_for_a_sentence_never_sees_the_module(made):
    spec, study, _ = made
    item, decision = coding()
    model = Model(sentence("`add(a, b)` is the sum of `a` and `b`."), "")
    model.replies[0] = sentence("The result is the sum of both numbers.")
    block = suggest.make(spec, item, decision, study=study, ask=model)
    assert block["problem"] == ""
    system, user, _, _ = model.asked[0]
    assert "You do not see the module" in system
    for line in ("return a + b", "if a > LIMIT:", 'raise ValueError("too large")'):
        assert line not in system + user
    assert "def add(a: int, b: int) -> int:" in user  # the signature of the contract
    assert "- test_add\n    assert -1 == 5\n" in user
    assert "The records are at fault, not the rebuild. Reason: add them" in user


@pytest.mark.parametrize(
    ("new", "problem"),
    [
        ('"The result is the sum of both numbers."', ""),
        ("add(a, b) == a + b", "the invariant is the old one, word for word"),
        (
            "The result is `a * b`.",
            "the expression `a * b` stands in neither the records nor the contract",
        ),
        (
            "One. Two. Three. Four. Five. Six.",
            "the invariant has 6 sentences, more than 5",
        ),
        ("- The sum.", "the invariant holds a list, a heading or a table"),
    ],
)
def test_the_rules_of_a_new_sentence(made, new, problem):
    spec, study, _ = made
    item, decision = coding()
    model = Model(sentence(new), sentence(new))
    block = suggest.make(spec, item, decision, study=study, ask=model)
    assert block["problem"] == problem


def test_a_reason_without_a_value_or_name_of_the_code_names_no_fact(made):
    spec, _, _ = made
    assert suggest.names_no_fact(spec, UNIT, "records state the formula, not the idea")
    assert not suggest.names_no_fact(spec, UNIT, "say that add returns the sum")
    assert not suggest.names_no_fact(spec, UNIT, "the sum of 2 and 3")


def decided(place, answer, members):
    return {"place": place, "answer": answer, "unit": UNIT, "members": list(members)}


def suggested(ident, asked, notices, problem=""):
    return {
        "id": ident,
        "for": asked,
        "kind": "evaluation",
        "unit": UNIT,
        "notices": list(notices),
        "problem": problem,
    }


def test_a_covered_gap_gets_no_request_and_comes_back_if_refused():
    decisions = {
        "gate-a": decided("gate", "evaluation-gap", ["M001"]),
        "gate-b": decided("gate", "evaluation-gap", ["M002"]),
        "gate-c": decided("gate", "harmless", ["M003"]),
    }
    first = {"gate-a": suggested("suggest-gate-a", "gate-a", ["M001", "M002"])}
    assert suggest.pending(decisions, {}) == ["gate-a", "gate-b"]
    assert suggest.pending(decisions, first) == []
    refused = decisions | {"suggest-gate-a": {"answer": "leave"}}
    assert suggest.pending(refused, first) == ["gate-b"]
    again = decisions | {"suggest-gate-a": {"answer": "another"}}
    assert suggest.pending(again, first) == ["gate-a", "gate-b"]


def test_an_accepted_suggestion_is_written_under_its_intent_item(made):
    spec, study, alive = made
    item, decision = gate(alive)
    block = suggest.make(spec, item, decision, study=study, ask=Model(reply(GOOD_TEST)))
    paths, problem = suggest.apply(spec, block)
    assert problem == ""
    assert sorted(paths) == [
        "regen/units/core.calc.toml",
        "tests/test_regen_eval_calc.py",
    ]
    fresh = load_spec(spec.root)
    listed = fresh.units[UNIT].intent[0].evaluations
    assert listed == (
        "test_add",
        "test_a_first_summand_above_the_limit_raises_value_error",
    )
    assert not [f for f in run_checks(fresh) if f.level == "error"]
    # once more: the files hold changes that are not committed
    with pytest.raises(ConfigurationError, match="not committed"):
        suggest.apply(fresh, block)


def test_a_new_sentence_replaces_the_invariant_alone(made):
    spec, study, _ = made
    item, decision = coding("overstrict-evaluation")
    model = Model(sentence("The result is the sum of both numbers."))
    block = suggest.make(spec, item, decision, study=study, ask=model)
    assert "An evaluation demands what no record states." in model.asked[0][1]
    before = tomllib.loads((spec.root / block["file"]).read_text())
    assert suggest.apply(spec, block)[1] == ""
    after = tomllib.loads((spec.root / block["file"]).read_text())
    assert after["intent"][0]["invariant"].strip() == block["text"]
    after["intent"][0]["invariant"] = before["intent"][0]["invariant"]
    assert after == before


def test_a_change_that_the_check_refuses_is_put_back(made):
    spec, study, alive = made
    item, decision = gate(alive)
    block = suggest.make(spec, item, decision, study=study, ask=Model(reply(GOOD_TEST)))
    block["name"] = "test_that_is_not_there"  # EVAL03: the record names no such test
    before = {p: p.read_bytes() for p in spec.root.rglob("*.py")}
    paths, problem = suggest.apply(spec, block)
    assert paths == [] and problem.startswith("babregen check then reports: EVAL")
    assert {p: p.read_bytes() for p in spec.root.rglob("*.py")} == before
    assert git(spec.root, "status", "--porcelain", "--", "regen/units", "tests") == ""


def test_a_new_sentence_is_shown_with_what_changed_in_it():
    block = {"kind": "sentence", "intent": "CAL-1", "old": "It adds two numbers."}
    old, new = suggest.shown(block | {"text": "It adds two integers."})
    assert old["text"] == "It adds two [-numbers.-]"
    assert new["text"] == "It adds two {+integers.+}"


def test_changes_that_gave_one_error_stand_in_one_line():
    how = [
        "M1: t.py:3: assert False",
        "M2: t.py:3: assert False",
        "M3: t.py:9: ValueError",
    ]
    block = {"kind": "evaluation", "file": "t.py", "text": "def test_a(): ...\n"}
    tried = suggest.shown(block | {"how": how, "rebuilds": 0, "fails": 0})[1]["text"]
    assert "  M1, M2: t.py:3: assert False\n  M3: t.py:9: ValueError" in tried


def test_an_error_is_kept_without_the_line_of_the_changed_copy():
    output = "E   src/pkg/calc.py:153: ZeroDivisionError: division by zero\n"
    assert suggest._error(output) == "ZeroDivisionError: division by zero"
    assert suggest._error("E   assert 1 == 2\n") == "assert 1 == 2"


def test_a_rebuild_from_the_records_before_is_not_scored_again(made):
    spec, study, _ = made
    put(
        spec.root,
        "regen/runs/study/core.calc-before-seed4-try1/run.toml",
        'unit = "core.calc"\nprotocol = "regeneration"\nstatus = "completed"\n'
        'accepted = true\n[inputs]\nbundle = "before"\n',
    )
    suggestions = {"gate-x": {"id": "s1", "unit": UNIT, "kind": "evaluation"}}
    decisions = {"s1": {"answer": "accept"}}
    assert suggest.unscored(spec, study, decisions, suggestions) == []
