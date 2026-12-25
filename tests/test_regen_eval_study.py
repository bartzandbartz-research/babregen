# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of the unit babregen.study (regen/units/study.toml)."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
from collections.abc import Sequence
from pathlib import Path

import pytest
from conftest import edit, git, write

from babregen import load_spec, studyfacts, studyplan
from babregen._tools import ConfigurationError
from babregen.checks import CHECKS
from babregen.redraft import redraft, redraft_cells, redraft_lines
from babregen.study import (
    DROPPED_CHARTS,
    GRID_STATES,
    REPORT_FORMAT,
    RESEARCH_QUESTIONS,
    model_summary,
    read_study,
    report_document,
    report_html,
    report_markdown,
    study_charts,
)

pytestmark = pytest.mark.regen

UNIT = "samplepkg.core.calc"
STUDY = "regen/runs/study"


def run_toml(
    base: str,
    *,
    protocol: str = "regeneration",
    seed: int = 1,
    status: str = "completed",
    accepted: bool | None = True,
    attempts: int = 1,
    sha: str = "aa",
    record: str = "why-add",
    hour: int = 10,
) -> str:
    lines = ['unit = "calc"', f'protocol = "{protocol}"']
    if protocol != "score":
        lines.append(f'protocol_record = "{record}"')
    lines += [
        'babregen_version = "0.6.0"',
        f'started = "2026-01-01T{hour:02d}:00:00Z"',
        f'finished = "2026-01-01T{hour:02d}:01:00Z"',
        f'status = "{status}"',
    ]
    if accepted is not None and protocol != "canary":
        lines.append(f"accepted = {str(accepted).lower()}")
    lines += ["[base]", f'commit = "{base}"']
    if protocol in ("regeneration", "canary"):
        lines += [
            "[generator]",
            'model = "local/model"',
            'model_sha256 = "f00d"',
            "context_length = 4096",
            f"seed = {seed}",
        ]
    if accepted is not None and protocol != "canary":
        lines += ["[final]", f"attempt = {attempts}", f'sha256 = "{sha}"']
    for n in range(1, attempts + 1):
        lines += ["[[attempt]]", f"n = {n}"]
    return "\n".join(lines) + "\n"


def put_record(root: Path, rel: str, text: str) -> None:
    """Write a ``run.toml``. A regeneration run that records ``final.sha256`` gets the
    kept file of that attempt, and the record gets the real hash of its bytes: two runs
    with the same value in `run_toml` keep the same file."""
    match = re.search(r'\[final\]\nattempt = (\d+)\nsha256 = "([^"]*)"', text)
    if match:
        code = f"x = {match[2]!r}\n"
        if 'protocol = "regeneration"' in text:
            folder = f"{STUDY}/{Path(rel).parent.as_posix()}"
            write(root, f"{folder}/calc-{match[1]}.py", code)
        text = text.replace(f'sha256 = "{match[2]}"', f'sha256 = "{sha(code)}"')
    write(root, f"{STUDY}/{rel}", text)


def make_study(root: Path, base: str = "c0ffee") -> Path:
    """A finished study of the sample unit: 2 controls, 3 mutants, a canary, 4 runs."""
    put = lambda rel, text: put_record(root, rel, text)
    put("controls/calc-positive/run.toml", run_toml(base, protocol="score", hour=8))
    put(
        "controls/calc-negative/run.toml",
        run_toml(base, protocol="score", accepted=False, hour=8),
    )
    put(
        "controls/calc_other/run.toml",
        run_toml(base, protocol="score", accepted=False, hour=8),
    )
    put(
        "mutation/calc.toml",
        f'unit = "{UNIT}"\nbase = "{base}"\ndirty = false\nplanted = 3\nkilled = 1\n'
        'evaluations = ["tests/test_regen_eval_calc.py"]\n'
        '[[mutant]]\nid = "M001"\nkilled = true\n'
        '[[mutant]]\nid = "M002"\nkilled = false\nline = 6\n'
        'original = "a + b"\nmutated = "a - b"\n'
        '[[mutant]]\nid = "M003"\nkilled = false\nline = 9\n'
        'original = "return 1"\nmutated = "return 2"\n',
    )
    put("canary/run.toml", run_toml(base, protocol="canary", hour=9))
    put("calc-seed1-try1/run.toml", run_toml(base, seed=1, attempts=1, sha="a1"))
    put("calc-seed2-try1/run.toml", run_toml(base, seed=2, attempts=2, sha="a2"))
    put(
        "calc-seed3-try1/run.toml",
        run_toml(base, seed=3, attempts=3, accepted=False, sha="a3"),
    )
    put(
        "calc-seed4-try1/run.toml",
        run_toml(base, seed=4, status="aborted", accepted=None, attempts=1),
    )
    for name, sha in (("calc-seed1-try1", "a1"), ("calc-seed2-try1", "a2")):
        put(
            f"rescore/{name}/run.toml",
            run_toml(base, protocol="score", sha=sha, hour=11),
        )
    put(
        "rescore/calc-seed3-try1/run.toml",
        run_toml(base, protocol="score", accepted=False, sha="a3", hour=11),
    )
    put(
        "gate/verdicts.toml",
        f'[[verdict]]\nunit = "{UNIT}"\nid = "M002"\nverdict = "gap"\n'
        'reason = "no evaluation adds"\nproposal = "gap"\nhonest = "gap"\n'
        'item = "I1"\ngroup = "gap"\n'
        f'[[verdict]]\nunit = "{UNIT}"\nid = "M003"\nverdict = "equivalent"\n'
        'reason = "_helper is never called"\nproposal = "output"\nhonest = "output"\n'
        'item = "I2"\ngroup = "equivalent"\n',
    )
    put(
        "coding/categories.toml",
        '[[category]]\nrun = "calc-seed3-try1"\ncategory = "records"\n'
        'item = "I1"\nreason = "no item names the case"\n'
        'cause = "The records name no rule for it."\n'
        'proposal = "records"\nhonest = "records"\n',
    )
    return root / STUDY


def read(root: Path):
    return read_study(load_spec(root), root / STUDY)


EVALUATIONS = "tests/test_regen_eval_calc.py"
FOUR_AND_THREE = "````python\ndef add(a, b):\n    return a + b\n```\n"


def set_attempts(root: Path, run: str, *kinds: str) -> None:
    """Give a run its attempts: ``pass``, a failing test, or a class without a module."""
    path = root / STUDY / run / "run.toml"
    lines = [path.read_text().split("[[attempt]]")[0].rstrip()]
    sessions = []
    for n, kind in enumerate(kinds, start=1):
        lines += ["[[attempt]]", f"n = {n}", f"session = {n}"]
        reply = FOUR_AND_THREE if kind == "no_module" else "```python\nX = 1\n```\n"
        sessions.append({"session": {"n": n}, "reply": {"choices": [{"text": reply}]}})
        if kind in ("no_module", "unchanged"):
            lines += ["wrote_module = false", f'candidate_class = "{kind}"']
            continue
        failed = int(kind != "pass")
        lines += [
            "wrote_module = true",
            f"evaluations_passed = {2 - failed}",
            f"evaluations_failed = {failed}",
            "evaluations_errors = 0",
        ]
        listing = (
            f"1 failed, 1 passed in <time>\nbabregen: failing evaluations\n"
            f"FAILED {EVALUATIONS}::{kind}\n    {EVALUATIONS}:9: assert 0 == 2\n"
            if failed
            else "2 passed in <time>\n"
        )
        (path.parent / f"evaluations-{n}.txt").write_text(listing)
        (path.parent / f"calc-{n}.py").write_text(
            "def add(a, b):\n    # a comment\n"
            + ("    return a - b\n" if failed else "    return a + b\n")
        )
    text = "\n".join(lines) + "\n"
    kept = sorted(path.parent.glob("calc-*.py"), key=lambda f: int(f.stem[5:]))
    if kept and "[final]" in text:
        # the final candidate is the last one that was kept, and its hash is recorded
        digest = hashlib.sha256(kept[-1].read_bytes()).hexdigest()
        text = re.sub(
            r'(\[final\]\nattempt = )\d+(\nsha256 = )"[^"]*"',
            rf'\g<1>{kept[-1].stem[5:]}\g<2>"{digest}"',
            text,
        )
        copy = root / STUDY / "rescore" / run / "run.toml"
        if copy.is_file():
            copy.write_text(
                re.sub(r'(sha256 = )"[^"]*"', rf'\g<1>"{digest}"', copy.read_text())
            )
    path.write_text(text)
    (path.parent / "sessions.jsonl").write_text(
        "".join(json.dumps(entry) + "\n" for entry in sessions)
    )


def make_attempts(root: Path) -> None:
    """Every first candidate of the finished study fails ``test_add``."""
    set_attempts(root, "calc-seed1-try1", "test_add", "pass")
    set_attempts(root, "calc-seed2-try1", "no_module", "test_add", "pass")
    set_attempts(root, "calc-seed3-try1", "no_module", "test_add", "unchanged")


def test_the_numbers_of_a_finished_study_are_those_of_its_files(repo):
    make_study(repo)
    study = read(repo)
    assert study.path == STUDY
    assert study.protocol["record"] == "why-add"
    assert study.protocol["base"] == ("c0ffee",)
    assert study.protocol["models"] == (("local/model", "f00d"),)
    assert study.protocol["versions"] == ("0.6.0",)
    assert [(c["name"], c["accepted"], c["expected"]) for c in study.controls] == [
        ("calc-negative", False, False),
        ("calc-positive", True, True),
        ("calc_other", False, None),
    ]
    (mutation,) = study.mutation
    assert (mutation["unit"], mutation["planted"], mutation["killed"]) == (UNIT, 3, 1)
    assert mutation["survivors"] == ("M002", "M003")
    assert [c["name"] for c in study.canaries] == ["canary"]
    rows = [
        (
            r["name"],
            r["unit"],
            r["seed"],
            r["accepted"],
            r["attempts"],
            r["reproduction"],
        )
        for r in study.runs
    ]
    assert rows == [
        ("calc-seed1-try1", UNIT, 1, True, 1, "reproduced"),
        ("calc-seed2-try1", UNIT, 2, True, 2, "reproduced"),
        ("calc-seed3-try1", UNIT, 3, False, 3, "reproduced"),
        ("calc-seed4-try1", UNIT, 4, None, 1, "-"),
    ]
    assert study.gate == study.coding == "complete"
    assert [(v["id"], v["verdict"]) for v in study.verdicts] == [
        ("M002", "gap"),
        ("M003", "equivalent"),
    ]
    assert [(c["run"], c["unit"], c["category"]) for c in study.categories] == [
        ("calc-seed3-try1", UNIT, "records")
    ]
    assert study.deviations == ()
    mutant, _ = mutation["details"]
    assert (mutant["id"], mutant["line"], mutant["mutated"]) == ("M002", 6, "a - b")
    assert next(v["reason"] for v in study.verdicts) == "no evaluation adds"
    assert [(i["id"], i["evaluations"], i["at"]) for i in study.intent] == [
        ("C-1", ("test_add",), "working tree")
    ]


def test_a_missing_part_is_not_done_and_the_step_that_is_left_is_recommended(repo):
    study_dir = repo / STUDY
    study_dir.mkdir(parents=True)
    empty = read(repo)
    assert (empty.gate, empty.coding) == ("not done", "not done")
    assert empty.runs == empty.controls == empty.mutation == ()
    assert empty.deviations == () and empty.recommendations == ()
    text = report_markdown(empty)
    # drafts, mutation, gate, controls, runs, coding, changes
    assert text.count("Not done:") == 7
    # the summary says the same in its column of the status
    summary = sections_of(text)["Summary"]
    assert summary.count("| not done |") == 9 and summary.count("| clear |") == 1
    assert "The study holds no completed run. 9 parts are not done: " in summary
    assert "![" not in report_markdown(empty, "figures")  # no chart without data

    make_study(repo)
    for rel in ("gate/verdicts.toml", "coding/categories.toml"):
        (study_dir / rel).unlink()
    for name in ("calc-seed1-try1", "calc-seed2-try1", "calc-seed3-try1"):
        (study_dir / "rescore" / name / "run.toml").unlink()
    open_ = read(repo)
    assert (open_.gate, open_.coding) == ("open", "open")
    left = [(r.place, r.where) for r in open_.recommendations]
    assert left == [
        ("study", f"babregen rescore {STUDY} --out {STUDY}/rescore"),
        ("study", f"babregen gate check {STUDY}/gate"),
        ("study", f"babregen coding check {STUDY}/coding"),
    ]
    assert "2 surviving mutants have no verdict" in open_.recommendations[1].finding
    assert "1 rejected runs have no category" in open_.recommendations[2].finding
    (study_dir / "gate").rmdir()
    (study_dir / "coding").rmdir()
    assert [r.where for r in read(repo).recommendations][1:] == [
        f"babregen gate prepare {STUDY}/gate {STUDY}/mutation/*.toml -- ARGV...",
        f"babregen coding prepare {STUDY}/coding RUN... -- ARGV...",
    ]


def test_a_recommendation_names_its_finding_and_the_files_of_the_unit(repo):
    make_study(repo)
    study = read(repo)
    files = "regen/units/core.calc.toml, tests/test_regen_eval_calc.py"
    assert [(r.place, r.priority, r.where) for r in study.recommendations] == [
        ("specification", "high", files),
        ("specification", "high", files),
        ("code", "low", "src/samplepkg/core/calc.py"),
    ]
    gap, missing, code = study.recommendations
    assert gap.finding.startswith(f"verdict gap for 1 mutants of {UNIT} (M002)")
    assert "add a durable evaluation" in gap.action
    assert gap.evidence == (
        "M002, line 6: `a + b` becomes `a - b`. Reason of the rater: no evaluation adds",
    )
    assert gap.check == f"`babregen mutate {UNIT}` again: M002 are killed"
    assert missing.finding.startswith(
        f"category records for 1 rejected runs of {UNIT} (calc-seed3-try1)"
    )
    assert (
        "extend or reword the intent item" in missing.action
        and "PROV08" in missing.check
    )
    # an equivalent mutant asks for nothing and names the line that it changes
    assert code.finding == (
        f"verdict equivalent for 1 surviving mutants of {UNIT} (M003), on 1 lines of "
        "src/samplepkg/core/calc.py (9)"
    )
    assert code.action.startswith("Nothing is required")
    assert "_helper is never called" in code.evidence[0]
    # output asks for nothing; a generator error points at the generator
    edit(repo, f"{STUDY}/gate/verdicts.toml", '"gap"', '"output"')
    edit(repo, f"{STUDY}/coding/categories.toml", '"records"', '"generator"')
    only, _ = read(repo).recommendations
    assert only.place == "generator" and "protocol record" in only.where
    edit(repo, f"{STUDY}/coding/categories.toml", '"generator"', '"tool failure"')
    assert read(repo).recommendations[0].place == "harness"


def test_a_control_or_a_reproduction_that_fails_is_a_deviation_of_the_harness(repo):
    make_study(repo)
    edit(
        repo,
        f"{STUDY}/controls/calc-positive/run.toml",
        "accepted = true",
        "accepted = false",
    )
    edit(
        repo,
        f"{STUDY}/rescore/calc-seed2-try1/run.toml",
        f'sha256 = "{sha("x = 'a2'\n")}"',
        'sha256 = "zz"',
    )
    edit(
        repo,
        f"{STUDY}/rescore/calc-seed1-try1/run.toml",
        "accepted = true",
        "accepted = false",
    )
    study = read(repo)
    assert [r["reproduction"] for r in study.runs] == [
        "differs",
        "differs",
        "reproduced",
        "-",
    ]
    assert study.deviations == (
        "the control calc-positive is rejected, expected was accepted",
        "the run calc-seed1-try1 is not reproduced by its rescored copy",
        "the run calc-seed2-try1 is not reproduced by its rescored copy",
    )
    first, second = study.recommendations[:2]
    assert first.place == second.place == "harness"
    assert "do not use a verdict of this study" in first.action
    assert (
        "2 runs are not reproduced: calc-seed1-try1, calc-seed2-try1" in second.finding
    )
    assert study.recommendations[-1].place == "report"
    assert "3 deviations" in study.recommendations[-1].finding


def test_an_evaluation_that_the_first_candidates_fail_is_named_with_its_evidence(repo):
    make_study(repo)
    assert read(repo).attempts[0]["scored"] is False  # the record does not say
    make_attempts(repo)
    study = read(repo)
    assert [(a["run"][5:10], a["n"], a["scored"]) for a in study.attempts][:3] == [
        ("seed1", 1, True),
        ("seed1", 2, True),
        ("seed2", 1, False),
    ]
    assert study.attempts[0]["failing"] == ((EVALUATIONS, "test_add", "assert 0 == 2"),)
    first = study.recommendations[2]
    assert (first.place, first.priority) == ("specification", "high")
    assert first.finding == (
        "the evaluation `test_add` fails in the first scored candidate of 3 of 3 runs "
        f"of {UNIT}: 2 of these runs were accepted after a repair, 1 were rejected "
        "(calc-seed3-try1)"
    )
    assert first.evidence == (
        f"the failure, in 3 of 3 candidates that fail it: `assert 0 == 2` ({EVALUATIONS})",
        (
            "intent item C-1 names this evaluation (unit record of the working tree): "
            "add(a, b) == a + b"
        ),
        (
            "the repair that passes, in 2 of 2 repaired runs: `return a - b` becomes "
            f"`return a + b` (diff `{STUDY}/calc-seed1-try1/calc-1.py` "
            f"`{STUDY}/calc-seed1-try1/calc-2.py`)"
        ),
        (
            "it is the only evaluation that a scored candidate of the unit fails "
            "(5 candidates)"
        ),
        (
            "the coding gave 1 of the rejected runs the category records: the "
            "records are silent, or open to the reading of the rebuild"
        ),
    )
    assert (
        "the invariants of the intent items" in first.action
        and "Keep the evaluation" in first.action
    )
    assert (first.rule, first.unit, first.subject) == (
        "first-failure",
        UNIT,
        ("test_add",),
    )
    assert "3 of 3 first candidates" in first.check and "PROV08" in first.check
    assert first.where == (
        f"regen/units/core.calc.toml, {EVALUATIONS}, the docstring in "
        "src/samplepkg/core/calc.py"
    )
    # the category of the rejected run shows what each of its attempts gave
    assert study.recommendations[1].evidence == (
        (
            "calc-seed3-try1: attempt 1 gave no candidate (`no_module`), attempt 2 fails "
            "`test_add`, attempt 3 gave no candidate (`unchanged`)"
        ),
        "reason of the coder for calc-seed3-try1: no item names the case",
    )
    # without a rejected run the finding costs attempts only
    edit(
        repo, f"{STUDY}/calc-seed3-try1/run.toml", "accepted = false", "accepted = true"
    )
    assert [
        r.priority for r in read(repo).recommendations if "test_add" in r.finding
    ] == ["medium"]
    # an evaluation that one run of three fails first is no finding
    set_attempts(repo, "calc-seed1-try1", "pass")
    set_attempts(repo, "calc-seed2-try1", "pass")
    assert not [r for r in read(repo).recommendations if "first scored" in r.finding]


def test_attempts_without_a_candidate_are_counted_with_their_class(repo):
    make_study(repo)
    assert "generator" not in [r.place for r in read(repo).recommendations]
    make_attempts(repo)
    (lost,) = [r for r in read(repo).recommendations if r.place == "generator"]
    assert lost.priority == "high"
    assert lost.finding == (
        "3 of 8 attempts gave no candidate to score (2 `no_module`, 1 `unchanged`); "
        "1 of 1 rejected runs lost an attempt this way"
    )
    assert lost.evidence[:4] == (
        "`no_module` (2): the reply held no complete fenced Python module",
        "`unchanged` (1): a repair returned the module that it was shown, byte for byte",
        (
            "in 2 of 2 `no_module` replies the fences do not match (2 of them open with 4 "
            "backticks and end with 3): the module is in the reply, and the driver of the "
            "run took none from it"
        ),
        "in 2 of 4 runs the first attempt gave no candidate",
    )
    assert "`--attempts`" in lost.action and "3 of 8 attempts here" in lost.check
    assert "A babregen later than 0.6.0 reads a reply that ends with" in lost.action
    edit(
        repo, f"{STUDY}/calc-seed3-try1/run.toml", "accepted = false", "accepted = true"
    )
    (lost,) = [r for r in read(repo).recommendations if r.place == "generator"]
    assert lost.priority == "medium"


def test_an_attempt_read_with_fences_of_two_lengths_is_counted(repo):
    make_study(repo)
    make_attempts(repo)
    assert not [r for r in read(repo).recommendations if "were read" in r.finding]
    for run in ("calc-seed1-try1", "calc-seed2-try1"):
        edit(
            repo,
            f"{STUDY}/{run}/run.toml",
            "wrote_module = true\nevaluations_passed = 1",
            "wrote_module = true\nfence_lengths = [4, 3]\nevaluations_passed = 1",
        )
    study = read(repo)
    assert [a["fence_lengths"] for a in study.attempts if a["fence_lengths"]] == [
        (4, 3),
        (4, 3),
    ]
    (fences,) = [r for r in study.recommendations if "were read" in r.finding]
    assert (fences.place, fences.priority) == ("generator", "low")
    assert fences.finding == (
        "2 of 8 attempts were read from a reply whose closing fence has another "
        "length than its opening fence"
    )
    assert fences.evidence == (
        "2 replies open with 4 backticks and end with 3",
        "2 of 4 runs (calc-seed1-try1, calc-seed2-try1)",
    )
    assert fences.action.startswith("Nothing is required")
    assert "`fence_lengths`" in fences.where and "`sessions.jsonl`" in fences.check
    # the row follows the attempts without a candidate, which have the higher priority
    places = [r.place for r in study.recommendations]
    assert places.count("generator") == 2
    assert study.recommendations[places.index("generator") + 1] is fences


def test_the_gap_reports_are_a_place_to_read_and_the_results_confirm_the_rest(repo):
    make_study(repo)
    make_attempts(repo)
    for name, text in (("seed1", "Intent C-1 is silent."), ("seed2", "C-10 and C-1x")):
        write(repo, f"{STUDY}/calc-{name}-try1/report.md", text)
    study = read(repo)
    assert [(g["run"], g["items"]) for g in study.gap_reports] == [
        ("calc-seed1-try1", ("C-1",)),
        ("calc-seed2-try1", ()),
    ]
    (read_them,) = [r for r in study.recommendations if "gap reports" in r.finding]
    assert (read_them.place, read_them.priority) == ("specification", "low")
    assert read_them.finding == (
        f"the gap reports of 2 runs of {UNIT} name the intent items C-1 (1 reports)"
    )
    assert "the statement of a model" in read_them.evidence[0]
    assert study.confirmed == (
        (
            "The 2 controls with an expectation behave as expected: 1 accepted, 1 rejected. "
            "The evaluations and the judge tell a correct module from a faulty one."
        ),
        (
            "All 3 runs with a verdict are reproduced: a second scoring of the final "
            "candidate gives the same verdict and the same hash."
        ),
        (
            f"{UNIT}: 2 of 3 completed runs were accepted. For these seeds the records and "
            "the evaluations were enough to rebuild the module with this generator."
        ),
        (
            f"{UNIT}: 1 evaluation (`test_add`) fails in one or more of the 5 scored "
            "candidates, and every other evaluation passes in all of them. A passing "
            "evaluation says that the generator meets its promise, not that the evaluation "
            "is strong: the mutation analysis measures that."
        ),
        (
            f"{UNIT}: the evaluations kill 1 of 3 mutants. The verdict gap was given to 1 "
            "of the 2 survivors."
        ),
    )
    # a control against its expectation is not confirmed, and neither is an open gate
    edit(
        repo,
        f"{STUDY}/controls/calc-positive/run.toml",
        "accepted = true",
        "accepted = false",
    )
    (repo / STUDY / "gate" / "verdicts.toml").unlink()
    left = read(repo).confirmed
    assert not [line for line in left if "controls" in line or "mutants" in line]


def test_the_deviations_that_the_run_files_show_are_named(repo):
    make_study(repo)
    put = lambda rel, text: write(repo, f"{STUDY}/{rel}", text)
    put(
        "calc-seed1-try2/run.toml", run_toml("c0ffee", seed=1, sha="b1")
    )  # seed 1 twice
    put("calc-seed5-try1/run.toml", run_toml("decade", seed=5, record="other"))
    edit(repo, f"{STUDY}/calc-seed2-try1/run.toml", '"0.6.0"', '"0.7.0"')
    edit(repo, f"{STUDY}/calc-seed2-try1/run.toml", '"f00d"', '"beef"')
    edit(repo, f"{STUDY}/mutation/calc.toml", "dirty = false", "dirty = true")
    edit(repo, f"{STUDY}/canary/run.toml", '"completed"', '"aborted"')
    (repo / STUDY / "gate" / "verdicts.toml").write_text(
        f'[[verdict]]\nunit = "{UNIT}"\nid = "M002"\nverdict = "output"\n'
    )
    (repo / STUDY / "coding" / "categories.toml").write_text("")
    found = "\n".join(read(repo).deviations)
    for wanted in (
        "the runs name 2 protocol records: other, why-add",
        "the files name 2 base commits: c0ffee, decade",
        "the files name 2 versions of babregen: 0.6.0, 0.7.0",
        "the files name 2 generators (model and hash)",
        f"{UNIT}, seed 1: 2 completed runs (calc-seed1-try1, calc-seed1-try2)",
        "the canary canary is aborted",
        f"survivors of the mutation files have no verdict: {UNIT} M003",
        "rejected runs have no category: calc-seed3-try1",
        "the mutation analysis of calc.toml ran on a working tree with changes",
    ):
        assert wanted in found
    # a seed that an aborted run used once more is no deviation
    assert "seed 4" not in found
    (repo / STUDY / "canary" / "run.toml").unlink()
    assert "the runs have no canary" in read(repo).deviations


def test_the_protocol_record_must_exist_be_approved_and_be_cited_at_the_base(git_repo):
    repo = git_repo
    base = git(repo, "rev-parse", "HEAD")
    git(repo, "tag", "study-v1")
    make_study(repo, base)
    study = read(repo)
    assert study.protocol["tags"] == ("study-v1",)
    assert study.protocol["title"] and study.protocol["approved_by"]
    assert study.deviations == ()  # why-add is cited by an intent item of the unit
    # the intent items are those of the base commit, whatever the working tree says
    edit(repo, "regen/units/core.calc.toml", "add(a, b) == a + b", "changed later")
    assert [(i["id"], i["invariant"], i["at"]) for i in read(repo).intent] == [
        ("C-1", "add(a, b) == a + b", "base commit")
    ]
    edit(repo, "regen/units/core.calc.toml", "changed later", "add(a, b) == a + b")

    record = (repo / "regen/decisions/why-add.toml").read_text()
    approver = re.search(r'approved_by = "(.*)"', record).group(1)
    write(
        repo,
        "regen/decisions/late.toml",
        record.replace(approver, "<your name>"),
    )
    for path in (repo / STUDY).glob("*/run.toml"):
        path.write_text(path.read_text().replace('"why-add"', '"late"'))
    edit(repo, "regen/architecture.toml", "decisions = [", 'decisions = ["late", ')
    late = read(repo)
    assert late.deviations == (
        (
            "the protocol record `late` has no approver: approved_by is `<your name>`, "
            "a placeholder"
        ),
        (
            "no record cited the protocol record `late` at the base commit of the runs; "
            "it is cited now, so the citation was added later"
        ),
    )
    (repo / "regen/decisions/late.toml").unlink()
    edit(repo, "regen/architecture.toml", '"late", ', "")
    assert read(repo).deviations == (
        "the protocol record `late` is not in regen/decisions/ of the project",
    )
    # one deviation is said in the singular
    assert "1 deviation from the protocol" in read(repo).recommendations[-1].finding


def test_the_report_is_deterministic_and_holds_every_section_and_number(repo):
    make_study(repo)
    study = read(repo)
    text = report_markdown(study)
    assert text == report_markdown(read(repo)) and text.endswith("|\n")
    assert [line[3:] for line in text.splitlines() if line.startswith("## ")] == TITLES
    assert str(repo) not in text and not re.search(
        r"20\d\d-\d\d-\d\dT(?!(?:08|09|10|11):0)", text
    )
    for wanted in (
        f"| {UNIT} | 3 | 1 | 2 | 33.3% | M002, M003 |",
        f"| {UNIT} | 4 | 2 | 1 | 1 | 2 of 3 |",
        "| all | 4 | 2 | 1 | 1 | 2 of 3 |",
        "| calc-positive | samplepkg.core.calc | accepted | accepted | yes |",
        "| calc_other | samplepkg.core.calc | no expectation in the name | rejected | - |",
        "3 reproduced, 0 differ, 0 not scored again",
        f"| {UNIT} | 1 | 0 | 1 |",
        "| calc-seed3-try1 | samplepkg.core.calc | I1 | records | records |",
        "The rules of this report found no deviation in the files.",
        "The study has 3 completed runs of 1 unit with 1 generator.",
    ):
        assert wanted in text
    assert "![" not in text
    # the recommendations: a table by priority, then one part for each place
    make_attempts(repo)
    text = report_markdown(read(repo))
    body = sections_of(text)["Recommendations"]
    parts = [line[4:] for line in body.splitlines() if line.startswith("### ")]
    assert parts == [
        "Specification: the records and the durable evaluations",
        "Generator and protocol",
        "Code: the module of a unit",
    ]
    assert (
        text.index("## Summary")
        < text.index("## Recommendations")
        < text.index("## Limits")
        < text.index("## RQ1: ")
    )
    for wanted in (
        f"| R1 | high | specification | regen/units/core.calc.toml, {EVALUATIONS} |",
        "| R5 | low | code | src/samplepkg/core/calc.py |",
        "R2, priority high: category records for 1 rejected runs",
        (
            "- Evidence: M002, line 6: `a + b` becomes `a - b`. Reason of the rater: no "
            "evaluation adds."
        ),
        "- What to do: Nothing is required: the mutation score stays as it is.",
        f"- How to check: `babregen mutate {UNIT}` again: M002 are killed.",
        "- Files or command: src/samplepkg/core/calc.py",
        "No rule of this report names a finding for: harness, study, report.",
    ):
        assert wanted in text, wanted
    body = sections_of(text)["Recommendations"]
    order = re.findall(r"^\| (R\d) ", body, flags=re.MULTILINE)
    assert order == ["R1", "R2", "R3", "R4", "R5"]  # high first: R1 to R4, then low
    with_figures = report_markdown(study, "figures")
    assert with_figures.count("](figures/") == 4
    assert (
        "![Mutants of each unit: killed, and surviving by the verdict of the gate.]"
        "(figures/mutation.svg)" in with_figures
    )


def test_an_accepted_run_that_fails_the_unit_tests_is_a_finding_with_the_name_it_misses(
    repo,
):
    make_study(repo)
    run = repo / STUDY / "calc-seed1-try1"
    record = run / "run.toml"
    record.write_text(
        record.read_text().replace(
            "[final]\n",
            "[final]\nunit_tests_passed = 0\nunit_tests_failed = 0\n"
            "unit_tests_errors = 1\n",
        )
    )
    (run / "unit_tests.txt").write_text(
        "E   ImportError: cannot import name '_helper' from 'samplepkg.core.calc' "
        "(<worktree>/src/samplepkg/core/calc.py)\n"
    )
    study = read(repo)
    (found,) = [r for r in study.recommendations if "unit tests" in r.finding]
    assert (found.place, found.priority) == ("specification", "high")
    assert found.finding == (
        "1 of 2 accepted runs of samplepkg.core.calc fail the unit tests of the "
        "project (calc-seed1-try1)"
    )
    # the name that the tests miss is compared with the public names of the unit record
    assert (
        "Decide whether `_helper` belongs to the contract of the unit" in found.action
    )
    assert "the unit record declares as public: `add`" in found.evidence[1]
    text = report_markdown(study)
    summary = sections_of(text)["Summary"]
    assert "### What needs a decision" in summary
    assert "| no. | priority | finding | where | what to do |" in summary
    assert (
        f"| R3 | high | 1 accepted run of {UNIT} with failing unit tests | " in summary
    )
    assert (
        "| Unit tests of the project | look at this | 0 of 1 accepted run passes"
        in summary
    )
    # the run has its own mark in the grid, and the module is named to be read
    grid = study_charts(study)["grid"]
    assert grid.cells[0][0] == (GRID_STATES[4],)
    assert (
        "| calc | unit tests fail | `regen/runs/study/calc-seed1-try1/calc-1.py`"
        in text
    )
    # a failing unit test without such a line gets the general advice
    (run / "unit_tests.txt").write_text("1 failed\n")
    (general,) = [r for r in read(repo).recommendations if "unit tests" in r.finding]
    assert general.action.startswith("Read `unit_tests.txt` of one of these runs")


def test_the_charts_count_what_the_tables_count(repo):
    make_study(repo)
    charts = study_charts(read(repo))
    # no run of the fixture records its seconds, so the chart of the seconds is left out
    assert list(charts) == ["grid", "mutation", "timeline", "categories"]
    values = lambda name: {s.name: s.values for s in charts[name].series}
    grid = charts["grid"]
    assert (grid.rows, grid.columns, grid.states) == (
        ("calc",),
        ("1", "2", "3", "4"),
        GRID_STATES,
    )
    # the fixture has one run in each of the first four states
    assert grid.cells == (tuple((state,) for state in GRID_STATES[:4]),)
    assert values("mutation") == {
        "killed": (1,),
        "survived: gap": (1,),
        "survived: output": (0,),
        "survived: equivalent": (1,),
        "survived: unknown": (0,),
        "survived: no verdict": (0,),
    }
    timeline = charts["timeline"]
    assert timeline.rows == ("controls", "canary", "runs", "reproduction")
    assert timeline.spans[0] == (0.0, 1.0) and timeline.notes[0] == "60 s"
    assert charts["categories"].categories[0] == "records"
    assert values("categories") == {"calc": (1, 0, 0, 0, 0)}
    assert DROPPED_CHARTS == ("runs", "attempts", "verdicts")


def test_a_second_run_of_a_seed_is_a_second_mark_and_the_seconds_are_ticks(repo):
    study_dir = make_study(repo)
    shutil.copytree(study_dir / "calc-seed1-try1", study_dir / "calc-seed1-again-try1")
    for name, seconds in (("calc-seed1-try1", 12.5), ("calc-seed1-again-try1", 20.0)):
        with (study_dir / name / "run.toml").open("a", encoding="utf-8") as file:
            file.write(f"\n[[session]]\nseconds = {seconds}\n")
    charts = study_charts(read(repo))
    assert charts["grid"].cells[0][0] == (GRID_STATES[0], GRID_STATES[0])
    assert charts["seconds"].rows == ("calc",)
    assert sorted(charts["seconds"].values[0]) == [12.5, 20.0]


def test_the_page_is_one_file_that_loads_nothing(repo):
    make_study(repo)
    study = read(repo)
    page = report_html(study)
    assert page.startswith("<!DOCTYPE html>") and page == report_html(study)
    # four charts, and one mark for each of the ten rows of the summary
    assert page.count("<figcaption>") == 4 and page.count("<figure>") == 4
    assert page.count('<svg class="mark"') == 10 and page.count("<svg") == 14
    assert not re.search(r"<script|<link|<img|src=|@import|url\(", page)
    # the only links lead to the sections of the page itself
    assert re.findall(r'href="([^"]*)"', page) == [f"#s{n}" for n in range(1, 11)]
    assert page.count("<h2 ") == 10 and "<code>regen/runs/study</code>" in page
    assert "<td>2 of 3</td>" in page
    # the summary opens the page, and the tables by run are folded
    assert page.index('<h2 id="s1">Summary</h2>') < page.index("<table>")
    assert page.count("<details>") == page.count("</details>") == 2
    assert page.index("<details>") > page.index(">Appendix: tables for each run</h2>")
    # the page holds the recommendations of the Markdown report, part by part
    text = report_markdown(study)
    # the two tables of the appendix are parts in the Markdown and folded in the page
    assert page.count("<h3>") == text.count("\n### ") - 2 == 13
    assert (
        len(re.findall(r"<p>R\d", page))
        == len(re.findall(r"\nR\d", text))
        == len(study.recommendations)
    )
    assert "<li>Evidence: M002, line 6: <code>a + b</code> becomes" in page
    edit(repo, f"{STUDY}/calc-seed1-try1/run.toml", '"local/model"', '"a<b>&c"')
    assert "a&lt;b&gt;&amp;c" in report_html(read(repo))


def test_a_model_summary_is_marked_and_its_unknown_numbers_are_listed(repo):
    make_study(repo)
    study = read(repo)
    report = report_markdown(study)
    written = (
        "\nOf 4 runs 2 were accepted, that is 50%. Mutant M002 is a gap.\n\n"
        "The score is 33.3% and 1,5 times the bound of 77.\n"
    )
    summary = model_summary(report, written, "local/proposer", 3)
    assert summary.report_sha256 == hashlib.sha256(report.encode()).hexdigest()
    assert summary.text == written.strip()
    assert summary.unknown_numbers == (
        "50",
        "1,5",
        "77",
    )  # 4, 2, 33.3 are in the report
    text = report_markdown(study, None, summary)
    assert text.startswith(report)  # the deterministic report is unchanged above
    tail = text[len(report) :]
    assert tail.startswith("\n## Summary written by a model\n")
    assert "`local/proposer` (seed 3)" in tail and summary.report_sha256 in tail
    assert "It is not part of the deterministic report and it may be wrong" in tail
    assert "do not occur in the report: 50, 1,5, 77." in tail
    page = report_html(study, summary)
    assert page.count("<h2") == 11 and '<div class="model">' in page
    assert "do not occur in the report: 50, 1,5, 77." in page
    clean = model_summary(report, "Of 4 runs 2 were accepted.", "m", 1)
    assert clean.unknown_numbers == ()
    assert "Every number of this summary occurs in the report." in report_markdown(
        study, None, clean
    )


def test_a_path_that_is_no_directory_or_no_toml_is_a_configuration_error(repo):
    with pytest.raises(ConfigurationError, match="is not a directory"):
        read(repo)
    make_study(repo)
    (repo / STUDY / "calc-seed1-try1" / "run.toml").write_text("not = [toml")
    with pytest.raises(ConfigurationError, match="run.toml: is not a TOML file"):
        read(repo)


def test_a_repeated_result_a_partial_reproduction_and_other_limits_are_deviations(repo):
    """What the forms of the interface allowed before they knew the plan of a study, and
    what a terminal still allows: the report says it."""
    make_study(repo)
    put = lambda rel, text: write(repo, f"{STUDY}/{rel}", text)
    assert read(repo).deviations == ()
    positive = (repo / STUDY / "controls/calc-positive/run.toml").read_text()
    put("controls/calc-positive-r2/run.toml", positive.replace("true", "false"))
    mutation = (repo / STUDY / "mutation/calc.toml").read_text()
    edit(
        repo,
        f"{STUDY}/mutation/calc.toml",
        "planted = 3",
        "timeout_s = 10.0\nplanted = 3",
    )
    put(
        "mutation/calc-r2.toml",
        mutation.replace("planted = 3", "timeout_s = 120.0\nplanted = 3"),
    )
    put("canary-r2/run.toml", run_toml("c0ffee", protocol="canary"))
    put(
        "calc-seed5-try1/run.toml", run_toml("c0ffee", seed=5, sha="a5")
    )  # not rescored
    for name, limit in (("calc-seed1-try1", 3), ("calc-seed2-try1", 5)):
        edit(
            repo,
            f"{STUDY}/{name}/run.toml",
            "[generator]",
            f"[generator]\nattempts = {limit}",
        )
    (repo / STUDY / "coding" / "categories.toml").write_text(
        '[[category]]\nrun = "calc-seed3-try1"\ncategory = "records"\n'
        '[[category]]\nrun = "calc-negative"\ncategory = "generator"\n'
    )
    study = read(repo)
    found = "\n".join(study.deviations)
    for wanted in (
        # the repeated control has the expectation of the one that it repeats
        "the control calc-positive-r2 is rejected, expected was accepted",
        "the control calc-positive-r2 repeats the control calc-positive",
        f"the unit {UNIT} has 2 mutation reports (calc-r2.toml, calc.toml)",
        "the study has 2 completed canaries (canary, canary-r2)",
        "1 of 4 runs with a verdict are not scored again: calc-seed5-try1",
        "the files name 2 limits of the attempts of a run: 3, 5",
        "the files name 2 time limits of the mutation analysis: 10 s, 120 s",
        "the coding holds 1 entries that are no run of the study (calc-negative)",
    ):
        assert wanted in found, wanted
    # without a rescored copy at all the reproduction is a step that is left, no deviation
    shutil.rmtree(repo / STUDY / "rescore")
    assert "not scored again" not in "\n".join(read(repo).deviations)


def test_the_report_counts_with_the_rules_of_the_pages(repo):
    make_study(repo)
    study = read(repo)
    other = next(c for c in study.controls if c["name"] == "calc_other")
    assert other["expected"] is None and other["accepted"] is False
    found = studyfacts.find_results(repo, STUDY)
    facts = studyfacts.study_facts(found, STUDY, repo)
    # one rule for the reproduction and for the survivors, in the report and in the facts
    with_verdict = [r["name"] for r in study.runs if r["reproduction"] != "-"]
    assert sorted(with_verdict) == sorted(facts.verdicts)
    assert facts.mutated == {UNIT: len(study.mutation[0]["survivors"])} == {UNIT: 2}

    # the plan of regen/ui.toml states the expectation of a control before its name does
    plan = studyplan.StudyPlan(
        controls=(
            studyplan.Control("calc_other", UNIT, "accepted"),
            studyplan.Control("calc-negative", UNIT, "accepted"),
        )
    )
    studyplan.write_ui(repo, studyplan.UiConfig(study="study", plan=plan))
    study = read(repo)
    expected = {c["name"]: c["expected"] for c in study.controls}
    assert expected == {
        "calc-negative": True,
        "calc-positive": True,
        "calc_other": True,
    }
    planned = studyfacts.study_facts(found, STUDY, repo, plan)
    assert planned.wrong == (
        "calc-negative is rejected, expected was accepted",
        "calc_other is rejected, expected was accepted",
    )
    assert study.deviations[:2] == tuple(f"the control {w}" for w in planned.wrong)

    # the plan of another study says nothing about this one
    studyplan.write_ui(repo, studyplan.UiConfig(study="another", plan=plan))
    assert not [d for d in read(repo).deviations if d.startswith("the control")]
    write(repo, "regen/ui.toml", "format = 1\nstudy = [\n")
    with pytest.raises(ConfigurationError, match="ui.toml"):
        read(repo)


def test_a_mutation_file_that_counts_other_survivors_than_it_lists_is_a_deviation(repo):
    make_study(repo)
    assert not [d for d in read(repo).deviations if "counts" in d]
    edit(repo, f"{STUDY}/mutation/calc.toml", "killed = 1", "killed = 2")
    study = read(repo)
    assert study.mutation[0]["survivors"] == ("M002", "M003")
    assert (
        "the mutation file calc.toml counts 1 survivors (planted minus killed) and "
        "lists 2; the gate and this report read the list"
    ) in study.deviations


# --- the research questions and the drafts of the unit records -------------------------

TITLES = [
    "Summary",
    "Recommendations",
    "Limits",
    "RQ1: Drafts of the unit records",
    "RQ2: Mutation analysis and gate",
    "RQ3: Controls, runs and reproduction",
    "RQ4: Coding of the rejected runs",
    "RQ5: Changes and regeneration",
    "The archive",
    "Appendix: tables for each run",
]
"""The sections of the report of a study that has runs, in their order."""

ANSWERS = {title: title[:3] for title in TITLES if title.startswith("RQ")}


def sections_of(text: str) -> dict[str, str]:
    """The Markdown report cut at its headings: title to body.

    A section is found by its title, with and without the question that it answers
    (``RQ1: Drafts of the unit records`` and ``Drafts of the unit records``). A part of
    a section is found by its heading; its body ends at the next part of the section,
    except that the part ``Integrity of the archive`` includes ``Order in time``.
    """
    parts = re.split(r"^## (.*)$", text, flags=re.MULTILINE)
    found = dict(zip(parts[1::2], parts[2::2], strict=True))
    for title, body in list(found.items()):
        found.setdefault(re.sub(r"^RQ\d: ", "", title), body)
        inner = re.split(r"^### (.*)$", body, flags=re.MULTILINE)
        for heading, part in zip(inner[1::2], inner[2::2], strict=True):
            found.setdefault(heading, part)
        if "### Order in time" in body:
            found["Integrity of the archive"] = body.split(
                "### Integrity of the archive\n"
            )[1].split("### Protocol and freeze")[0]
    return found


def committed_study(repo: Path) -> Path:
    """The study of the sample unit with the real base commit of the repository."""
    make_study(repo, git(repo, "rev-parse", "HEAD"))
    return repo


def test_the_five_research_questions_are_terms_of_the_tool():
    assert RESEARCH_QUESTIONS == {
        "RQ1": (
            "Which part of a unit record can the tool draft from the code and which part "
            "is left to the maintainer to author or approve?"
        ),
        "RQ2": (
            "Do the durable evaluations of a unit notice a wrong implementation and what "
            "do the mutants that survive mean?"
        ),
        "RQ3": (
            "Can a local open-weight language model rebuild a deleted module from the "
            "records, with up to two repairs, under a protocol fixed in advance?"
        ),
        "RQ4": "What does a rejected run show about the records and about the generator?",
        "RQ5": (
            "When one record changes, does the tool name exactly the units that must be "
            "regenerated, and are these units rebuilt and accepted again?"
        ),
    }


def test_a_section_that_answers_a_question_names_it_and_no_other_section_does(
    git_repo,
):
    study = read(committed_study(git_repo))
    text = report_markdown(study)
    parts = re.split(r"^## (.*)$", text, flags=re.MULTILINE)
    sections = dict(zip(parts[1::2], parts[2::2], strict=True))
    assert list(sections) == TITLES and len(ANSWERS) == len(RESEARCH_QUESTIONS) == 5
    for title, body in sections.items():
        lines = [x for x in body.splitlines() if x.startswith("Research question ")]
        if title in ANSWERS:
            question = ANSWERS[title]
            first = body.strip().splitlines()[0]
            assert (
                lines
                == [first]
                == [f"Research question {question}: {RESEARCH_QUESTIONS[question]}"]
            ), title
        else:
            assert lines == [], title
    page = report_html(study)
    for question in ANSWERS.values():
        assert (
            f"<p>Research question {question}: {RESEARCH_QUESTIONS[question]}</p>"
            in page
        )
    assert page.count("<p>Research question ") == len(ANSWERS)


def test_the_summary_has_one_row_for_each_question_and_each_check(git_repo):
    study = read(committed_study(git_repo))
    summary = sections_of(report_markdown(study))["Summary"]
    rows = [strip_cells(x) for x in summary.splitlines() if x.startswith("| ")]
    rows = rows[rows.index(["part", "status", "finding", "details in"]) :]
    assert [(r[0], r[3]) for r in rows[1:]] == [
        ("RQ1: drafts of the records", "RQ1"),
        ("RQ2: strength of the evaluations", "RQ2"),
        ("RQ3: regeneration", "RQ3"),
        ("RQ4: rejected runs", "RQ4"),
        ("RQ5: changes of the records", "RQ5"),
        ("Controls", "RQ3"),
        ("Unit tests of the project", "RQ3"),
        ("Reproduction", "RQ3"),
        ("Integrity of the archive", "The archive"),
        ("Deviations from the protocol", "The archive"),
    ]
    assert {r[1] for r in rows[1:]} <= {"clear", "look at this", "not done"}
    by_part = {r[0]: r[1:3] for r in rows[1:]}
    assert by_part["RQ2: strength of the evaluations"] == [
        "look at this",
        "The evaluations kill 1 of 3 mutants. 2 mutants survive: 1 gap, 1 equivalent.",
    ]
    assert by_part["RQ3: regeneration"] == [
        "look at this",
        (
            "2 of 3 completed runs were accepted, 1 at the first attempt and 1 after a "
            "repair. 1 run was rejected. 1 try has no verdict."
        ),
    ]
    assert by_part["RQ4: rejected runs"] == [
        "look at this",
        "1 rejected run was coded: 1 records.",
    ]
    assert by_part["Controls"] == ["clear", "2 of 2 controls behave as expected."]
    assert by_part["Reproduction"][0] == "clear"
    assert by_part["RQ5: changes of the records"][0] == "not done"
    # the headline counts the rows by their status and names the recommendations
    headline = summary.strip().splitlines()[0]
    assert headline.startswith(
        "2 of 3 completed runs were accepted. 3 parts need a look: RQ2: strength of "
        "the evaluations, RQ3: regeneration, and RQ4: rejected runs. 2 parts are not "
        "done: RQ5: changes of the records and Unit tests of the project. The report "
        "gives "
    )
    assert "with the priority high, which is the highest that occurs." in headline
    assert "no model wrote it" in summary
    # in the page each status has its shape before its word
    page = report_html(study)
    assert page.count("</svg> look at this</td>") == 3
    assert page.count("</svg> not done</td>") == 2 and "<path d=" in page


def test_the_drafts_of_the_records_are_compared_at_the_base_commit(git_repo):
    repo = committed_study(git_repo)
    study = read(repo)
    rows = redraft(repo, [UNIT], study.protocol["base"][0])
    assert study.drafts == tuple(rows) and study.drafts_note == ""
    section = sections_of(report_markdown(study))["Drafts of the unit records"]
    table = [x for x in section.splitlines() if x.startswith("|")]
    assert table[0] == "| " + " | ".join(redraft_cells(rows)[0]) + " |"
    # the table of the drafts has one row, and the table of the check IDs follows it
    assert table[2] == "| " + " | ".join(redraft_cells(rows)[1]) + " |"
    assert table[3].startswith("| check ID |")
    assert [x[2:] for x in section.splitlines() if x.startswith("- ")] == redraft_lines(
        rows
    )
    assert f"- {UNIT}: errors INTENT01. Warnings COMPACT05 (1)." in section
    for sentence in (
        "is deleted on a temporary checkout of the base commit",
        "`babregen unit` drafts it anew",
        "compared with the record field by field",
        "No model and no person takes part",
        "the working tree is not changed",
    ):
        assert sentence in section
    # the comparison is of the base commit, not of the working tree
    edit(repo, "regen/units/core.calc.toml", "add(a, b) == a + b", "changed later")
    before = git(repo, "status", "--porcelain", "--untracked-files=all")
    assert read(repo).drafts == study.drafts
    assert git(repo, "status", "--porcelain", "--untracked-files=all") == before
    assert git(repo, "worktree", "list").count("\n") == 0  # no worktree is left


def test_the_drafts_cover_the_units_of_the_runs_and_the_mutation_files_once(git_repo):
    repo = committed_study(git_repo)
    study = read(repo)
    assert [row.unit for row in study.drafts] == [
        UNIT
    ]  # runs say `calc`, mutation the full name


NO_TABLE = "| unit | public names |"


def one_sentence(report: str) -> str:
    body = sections_of(report)["Drafts of the unit records"].strip().splitlines()
    assert body[0].startswith("Research question RQ1: ")
    rest = [line for line in body[1:] if line]
    assert len(rest) == 1 and NO_TABLE not in report, rest
    assert rest[0].startswith("Not done: ") and rest[0].count(". ") == 0
    return rest[0]


def test_a_study_without_a_base_commit_has_one_sentence_and_no_table(repo):
    (repo / STUDY).mkdir(parents=True)
    study = read(repo)
    assert study.drafts == () and study.drafts_note
    assert one_sentence(report_markdown(study)) == (
        "Not done: the runs name no base commit."
    )
    assert "<table>" not in sections_of_html(report_html(study))


def sections_of_html(page: str) -> str:
    return page.split(">RQ1: Drafts of the unit records</h2>")[1].split("<h2")[0]


def test_a_study_with_two_base_commits_has_one_sentence_and_no_table(git_repo):
    repo = committed_study(git_repo)
    edit(
        repo,
        f"{STUDY}/calc-seed1-try1/run.toml",
        git(repo, "rev-parse", "HEAD"),
        "decade",
    )
    sentence = one_sentence(report_markdown(read(repo)))
    assert sentence == (
        "Not done: the runs name 2 base commits, and the comparison needs one."
    )


def test_a_base_commit_that_the_repository_does_not_know_has_one_sentence(git_repo):
    make_study(git_repo)  # the base commit is c0ffee
    sentence = one_sentence(report_markdown(read(git_repo)))
    assert sentence == (
        "Not done: the base commit `c0ffee` is unknown to the repository."
    )


def test_a_project_in_no_git_repository_has_one_sentence_and_the_report_succeeds(repo):
    make_study(repo)
    study = read(repo)
    assert one_sentence(report_markdown(study)) == (
        "Not done: the project is in no git repository."
    )
    assert report_html(study) and report_document(study)


def test_a_unit_that_the_base_commit_does_not_hold_has_one_sentence(git_repo):
    repo = committed_study(git_repo)
    study_dir = repo / STUDY
    (study_dir / "mutation" / "calc.toml").write_text(
        (study_dir / "mutation" / "calc.toml")
        .read_text()
        .replace(f'unit = "{UNIT}"', 'unit = "samplepkg.core.gone"')
    )
    sentence = one_sentence(report_markdown(read(repo)))
    assert sentence.startswith("Not done: the units of the study could not be drafted")
    assert "at the base commit `" in sentence


def test_the_report_is_the_same_bytes_for_the_same_study_and_a_function_of_the_study(
    git_repo, monkeypatch
):
    repo = committed_study(git_repo)
    study = read(repo)
    first = report_markdown(study)
    # the report reads no repository: with git out of reach the same Study gives the same bytes
    monkeypatch.setenv("PATH", "")
    assert report_markdown(study) == first
    assert report_html(study) == report_html(study)
    assert json.dumps(report_document(study)) == json.dumps(report_document(study))
    monkeypatch.undo()
    again = report_markdown(read(repo))
    assert again == first
    assert str(repo) not in first


def strip_cells(line: str) -> list[str]:
    cells = re.split(r"(?<!\\)\|", line.strip())[1:-1]
    return [c.strip().replace("\\|", "|") for c in cells]


def test_the_document_holds_the_sections_of_the_markdown_as_data(git_repo):
    repo = committed_study(git_repo)
    make_attempts(repo)
    study = read(repo)
    document = report_document(study)
    assert list(document) == ["format", "study", "research_questions", "sections"]
    assert document["format"] == REPORT_FORMAT == 2 and document["study"] == STUDY
    assert document["research_questions"] == RESEARCH_QUESTIONS
    sections = document["sections"]
    assert [list(s) for s in sections] == [["title", "question", "blocks"]] * 10
    assert [(s["title"], s["question"]) for s in sections] == [
        (title, ANSWERS.get(title)) for title in TITLES
    ]
    assert json.loads(json.dumps(document)) == document
    kinds = {b["type"] for s in sections for b in s["blocks"]}
    assert kinds == {"text", "list", "table", "heading", "chart", "folded"}
    folded = [b for s in sections for b in s["blocks"] if b["type"] == "folded"]
    assert [list(b) for b in folded] == [["type", "title", "blocks"]] * 2
    assert all(
        s["title"].startswith("Appendix") for s in sections if folded[0] in s["blocks"]
    )
    keys = {
        "folded": ["type", "title", "blocks"],
        "text": ["type", "text"],
        "heading": ["type", "text"],
        "list": ["type", "items"],
        "table": ["type", "header", "rows"],
        "chart": ["type", "name", "caption"],
    }
    assert all(list(b) == keys[b["type"]] for s in sections for b in s["blocks"])
    for s in sections:
        if s["question"]:
            first = s["blocks"][0]
            assert first == {
                "type": "text",
                "text": f"Research question {s['question']}: "
                f"{RESEARCH_QUESTIONS[s['question']]}",
            }
    # the same cells as the tables of the Markdown, in the same order
    marked = sections_of(report_markdown(study, "figures"))

    def flat(blocks):
        return [
            inner
            for b in blocks
            for inner in (flat(b["blocks"]) if b["type"] == "folded" else [b])
        ]

    for s in sections:
        body = marked[s["title"]]
        tables = [b for b in flat(s["blocks"]) if b["type"] == "table"]
        rows = [strip_cells(x) for x in body.splitlines() if x.startswith("| ")]
        expected = [row for b in tables for row in (b["header"], *b["rows"])]
        assert rows == expected, s["title"]
        items = [x[2:] for x in body.splitlines() if x.startswith("- ")]
        assert items == [
            i for b in flat(s["blocks"]) if b["type"] == "list" for i in b["items"]
        ]
        texts = [b["text"] for b in flat(s["blocks"]) if b["type"] == "text"]
        assert all(t in body for t in texts)
        charts = [b for b in flat(s["blocks"]) if b["type"] == "chart"]
        assert re.findall(r"!\[(.*)\]\(figures/(.*)\.svg\)", body) == [
            (c["caption"], c["name"]) for c in charts
        ]


def drop_from_commit(repo: Path, how: str) -> None:
    """Commit a state that `redraft` cannot draft; the files stay on disk where they exist."""
    if how == "architecture":
        git(repo, "rm", "-q", "--cached", "regen/architecture.toml")
    elif how == "module":
        git(repo, "rm", "-q", "--cached", "src/samplepkg/core/calc.py")
    else:  # a record that does not load
        edit(repo, "regen/units/core.calc.toml", 'kind = "code"\n', "")
    git(repo, "commit", "-q", "-am", "broken")
    if (
        how == "record"
    ):  # the working tree keeps the good record, the commit has the bad one
        rel = "regen/units/core.calc.toml"
        (repo / rel).write_text(
            git(repo, "show", f"HEAD~1:{rel}") + "\n", encoding="utf-8"
        )


@pytest.mark.parametrize("how", ["architecture", "module", "record"])
def test_a_base_commit_that_cannot_be_drafted_gives_one_sentence_without_a_path(
    git_repo, how
):
    drop_from_commit(git_repo, how)
    committed_study(git_repo)
    report = report_markdown(read(git_repo))
    sentence = one_sentence(report)
    base = git(git_repo, "rev-parse", "HEAD")
    assert sentence == (
        f"Not done: the units of the study could not be drafted again at the base "
        f"commit `{base}`."
    )
    for private in (str(git_repo), str(Path.home()), "/var/", "/tmp", "Errno", "Error"):
        assert private not in sentence


# ------------------------------------------------- cost, outcome and second opinion


def rich_run(
    base: str,
    *,
    unit: str = "calc",
    seed: int = 1,
    status: str = "completed",
    accepted: bool | None = True,
    attempts: tuple[tuple[int, int], ...] = ((10, 0),),
    sha: str = "aa",
    sessions: tuple[tuple[float, int, int], ...] = ((3.5, 100, 20), (1.5, 50, 10)),
    unit_tests: tuple[int, int, int] = (2, 0, 0),
    dependents: tuple[int, int] = (2, 0),
    control: tuple[int, int, int, int, int] | None = (10, 0, 0, 2, 0),
    abort_class: str | None = None,
) -> str:
    """A run record with sessions, attempts with counts, a final table and a control."""
    lines = [f'unit = "{unit}"', 'protocol = "regeneration"']
    lines += ['protocol_record = "why-add"', 'babregen_version = "0.6.0"']
    lines += [f'status = "{status}"']
    if accepted is not None:
        lines.append(f"accepted = {str(accepted).lower()}")
    if abort_class:
        lines.append(f'abort_class = "{abort_class}"')
    lines += ["[base]", f'commit = "{base}"']
    lines += ["[generator]", 'model = "local/model"', f"seed = {seed}"]
    if control is not None:
        keys = ("evaluations_passed", "evaluations_failed", "evaluations_errors")
        keys += ("dependents_passed", "dependents_failed")
        lines += ["[control]"] + [f"{k} = {v}" for k, v in zip(keys, control)]
    if accepted is not None:
        lines += ["[final]", f"attempt = {len(attempts)}", f'sha256 = "{sha}"']
        keys = ("unit_tests_passed", "unit_tests_failed", "unit_tests_errors")
        lines += [f"{k} = {v}" for k, v in zip(keys, unit_tests)]
        lines += [f"dependents_passed = {dependents[0]}"]
        lines += [f"dependents_failed = {dependents[1]}"]
    for n, (seconds, tokens_in, tokens_out) in enumerate(sessions, start=1):
        lines += ["[[session]]", f"n = {n}", f"seconds = {seconds}"]
        lines += [f"prompt_tokens = {tokens_in}", f"completion_tokens = {tokens_out}"]
    for n, (passed, failed) in enumerate(attempts, start=1):
        lines += ["[[attempt]]", f"n = {n}", "wrote_module = true"]
        lines += [f"evaluations_passed = {passed}", f"evaluations_failed = {failed}"]
        lines += ["evaluations_errors = 0"]
    return "\n".join(lines) + "\n"


def put_run(root: Path, name: str, text: str) -> None:
    put_record(root, f"{name}/run.toml", text)


def table_of(text: str, header: str) -> list[list[str]]:
    """The rows (cells) of the Markdown table whose header line starts with `header`."""
    lines = text.splitlines()
    start = next(i for i, x in enumerate(lines) if x.startswith(f"| {header}"))
    rows = []
    for line in lines[start:]:
        if not line.startswith("|"):
            break
        rows.append(strip_cells(line))
    return [rows[0], *rows[2:]]


def rich_study(root: Path) -> None:
    """Five runs of two units: three of calc (10 seeds apart), one aborted, two of other."""
    base = "c0ffee"
    (root / STUDY).mkdir(parents=True, exist_ok=True)
    put_run(root, "calc-seed10-try1", rich_run(base, seed=10, sha="a1"))
    put_run(
        root,
        "calc-seed2-try1",
        rich_run(
            base,
            seed=2,
            attempts=((8, 2), (10, 0)),
            sha="a2",
            sessions=((2.0, 10, 5), (4.3, 20, 7), (1.0, 5, 1)),
            unit_tests=(1, 1, 0),
            control=(10, 0, 0, 2, 0),
        ),
    )
    put_run(
        root,
        "calc-seed3-try1",
        rich_run(
            base,
            seed=3,
            accepted=False,
            attempts=((8, 2), (7, 3), (9, 1)),
            sha="a2",
            unit_tests=(0, 1, 1),
            dependents=(1, 1),
        ),
    )
    put_run(
        root,
        "calc-seed4-try1",
        rich_run(
            base,
            seed=4,
            status="aborted",
            accepted=None,
            attempts=(),
            sessions=((9.0, 40, 0),),
            abort_class="timeout",
        ),
    )
    put_run(root, "calc-seed5-try1", rich_run(base, seed=5, accepted=None, attempts=()))
    put_run(root, "zeta-seed1-try1", rich_run(base, unit="zeta", seed=1, sha="z1"))
    put_run(
        root,
        "zeta-seed2-try1",
        rich_run(base, unit="zeta", seed=2, status="aborted", accepted=None,
                 attempts=(), abort_class="network"),
    )  # fmt: skip
    put_run(
        root,
        "zeta-seed3-try1",
        rich_run(base, unit="zeta", seed=3, status="aborted", accepted=None,
                 attempts=(), abort_class="network"),
    )  # fmt: skip


def test_the_runs_table_holds_evaluations_by_attempt_seconds_and_tokens(repo):
    rich_study(repo)
    rows = table_of(report_markdown(read(repo)), "run | unit | seed")
    assert rows[0] == [
        "run", "unit", "seed", "status", "verdict", "attempts",
        "evaluations passed of run", "seconds", "input tokens", "output tokens",
        "reproduction",
    ]  # fmt: skip
    by_name = {r[0]: r for r in rows[1:]}
    assert by_name["calc-seed10-try1"][5:10] == ["1", "10/10", "5.0", "150", "30"]
    assert by_name["calc-seed2-try1"][5:10] == ["2", "8/10, 10/10", "7.3", "35", "13"]
    assert by_name["calc-seed3-try1"][6] == "8/10, 7/10, 9/10"
    assert by_name["calc-seed4-try1"][5:10] == ["0", "-", "9.0", "40", "0"]


def test_a_record_without_session_keys_shows_a_dash_and_never_a_zero(repo):
    (repo / STUDY).mkdir(parents=True)
    bare = rich_run("c0ffee", seed=1, sessions=())
    put_run(repo, "calc-seed1-try1", bare)
    put_run(
        repo,
        "calc-seed2-try1",
        'unit = "calc"\nstatus = "completed"\n[generator]\nseed = 2\n'
        '[[session]]\nn = 1\nseconds = "slow"\nprompt_tokens = true\n'
        '[[attempt]]\nn = 1\nwrote_module = true\nevaluations_passed = "x"\n',
    )
    put_run(repo, "calc-seed3-try1", 'unit = "calc"\n')
    text = report_markdown(read(repo))
    rows = {r[0]: r for r in table_of(text, "run | unit | seed")[1:]}
    assert rows["calc-seed1-try1"][6:10] == ["10/10", "-", "-", "-"]
    assert rows["calc-seed2-try1"][6:10] == ["-", "-", "-", "-"]
    assert rows["calc-seed3-try1"][5:10] == ["0", "-", "-", "-", "-"]
    outcome = {r[0]: r for r in table_of(text, "unit | accepted at the first")[1:]}
    assert outcome[UNIT][7:10] == ["-", "-", "-"]
    assert outcome["all"][7:10] == ["-", "-", "-"]
    assert "<table>" in report_html(read(repo))


def test_the_runs_are_sorted_by_unit_then_seed_as_a_number_then_name(repo):
    rich_study(repo)
    put_run(repo, "calc-aaa", rich_run("c0ffee", seed=2))  # same seed, name decides
    study = read(repo)
    order = [(r["unit"], r["seed"], r["name"]) for r in study.runs]
    assert order == [
        (UNIT, 2, "calc-aaa"),
        (UNIT, 2, "calc-seed2-try1"),
        (UNIT, 3, "calc-seed3-try1"),
        (UNIT, 4, "calc-seed4-try1"),
        (UNIT, 5, "calc-seed5-try1"),
        (UNIT, 10, "calc-seed10-try1"),
        ("zeta", 1, "zeta-seed1-try1"),
        ("zeta", 2, "zeta-seed2-try1"),
        ("zeta", 3, "zeta-seed3-try1"),
    ]
    assert [a["run"] for a in study.attempts][-1] == "zeta-seed1-try1"
    text = report_markdown(study)
    names = [n for _, _, n in order]
    assert [r[0] for r in table_of(text, "run | unit | seed")[1:]] == names
    rows = table_of(text, "run | unit | unit tests passed")
    assert [r[0] for r in rows[1:]] == names


def test_the_outcome_by_attempt_is_counted_for_each_unit(repo):
    rich_study(repo)
    rows = table_of(report_markdown(read(repo)), "unit | accepted at the first")
    assert rows[0] == [
        "unit", "accepted at the first attempt", "accepted after a repair", "rejected",
        "no module", "aborted tries", "attempts in total", "seconds in total",
        "input tokens", "output tokens", "distinct final modules",
    ]  # fmt: skip
    by_unit = {r[0]: r for r in rows[1:]}
    assert by_unit[UNIT][1:7] == ["1", "1", "1", "1", "timeout 1", "6"]
    assert by_unit[UNIT][7:10] == ["31.3", "525", "103"]
    assert by_unit["zeta"][1:7] == ["1", "0", "0", "0", "network 2", "1"]
    assert by_unit["zeta"][7:10] == ["15.0", "450", "90"]
    assert by_unit["all"][1:7] == ["2", "1", "1", "1", "network 2, timeout 1", "7"]
    assert by_unit["all"][7:10] == ["46.3", "975", "193"]
    assert list(by_unit) == [UNIT, "zeta", "all"]


def test_the_distinct_final_modules_are_counted_by_hash_among_runs_with_a_final(repo):
    rich_study(repo)
    rows = table_of(report_markdown(read(repo)), "unit | accepted at the first")
    by_unit = {r[0]: r for r in rows[1:]}
    # calc: a1, a2 (accepted), a2 (rejected, same hash): 2 of 3; zeta: z1 only, 1 of 1
    assert by_unit[UNIT][-1] == "2 of 3"
    assert by_unit["zeta"][-1] == "1 of 1"
    assert by_unit["all"][-1] == "3 of 4"


def test_the_second_opinion_is_shown_by_run_and_summed_by_unit(repo):
    rich_study(repo)
    text = report_markdown(read(repo))
    rows = table_of(text, "run | unit | unit tests passed")
    assert rows[0] == [
        "run", "unit", "unit tests passed", "unit tests failed", "unit tests errors",
        "dependents passed", "dependents failed", "control evaluations passed",
        "control dependents passed", "control dependents failed",
    ]  # fmt: skip
    by_name = {r[0]: r for r in rows[1:]}
    assert by_name["calc-seed10-try1"][2:] == [
        "2",
        "0",
        "0",
        "2",
        "0",
        "10/10",
        "2",
        "0",
    ]
    assert by_name["calc-seed2-try1"][2:5] == ["1", "1", "0"]
    assert by_name["calc-seed3-try1"][2:7] == ["0", "1", "1", "1", "1"]
    assert by_name["calc-seed4-try1"][2:] == ["-"] * 5 + ["10/10", "2", "0"]
    header, *units = table_of(text, "unit | accepted runs")
    assert header == [
        "unit", "accepted runs", "accepted runs with failing or erroring unit tests",
        "accepted runs with failing dependents",
    ]  # fmt: skip
    summary = {r[0]: r for r in units}
    assert summary[UNIT][1:] == ["2", "1 of 2", "0 of 2"]
    assert summary["zeta"][1:] == ["1", "0 of 1", "0 of 1"]
    assert summary["all"][1:] == ["3", "1 of 3", "0 of 3"]
    assert "Unit tests never affect acceptance" in text


def test_the_controls_show_the_evaluations_that_passed_of_those_that_ran(repo):
    make_study(repo)
    write(
        repo,
        f"{STUDY}/controls/calc-negative/run.toml",
        run_toml("c0ffee", protocol="score", accepted=False).replace(
            "[[attempt]]\nn = 1\n",
            "[[attempt]]\nn = 1\nwrote_module = true\nevaluations_passed = 5\n"
            "evaluations_failed = 4\nevaluations_errors = 1\n",
        ),
    )
    rows = table_of(report_markdown(read(repo)), "control | unit")
    assert rows[0][-1] == "evaluations passed of run"
    by_name = {r[0]: r for r in rows[1:]}
    assert by_name["calc-negative"][-1] == "5/10"
    assert by_name["calc-positive"][-1] == "-"


def test_the_mutation_table_counts_the_baseline_and_the_mutants_killed_by_the_limit(
    repo,
):
    make_study(repo)
    path = repo / STUDY / "mutation" / "calc.toml"
    text = path.read_text().replace("planted = 3", "baseline_passed = 10\nplanted = 3")
    text = text.replace(
        '[[mutant]]\nid = "M001"\nkilled = true\n',
        '[[mutant]]\nid = "M001"\nkilled = true\ndetail = "timeout"\n',
    )
    text = text.replace(
        'id = "M002"\nkilled = false\n',
        'id = "M002"\nkilled = false\ndetail = "survived"\noperator = "arith"\n',
    )
    path.write_text(text)
    out = report_markdown(read(repo))
    rows = table_of(out, "unit | mutants")
    assert rows[0][-2:] == ["baseline evaluations passed", "killed by the time limit"]
    assert rows[1][-2:] == ["10", "1"]
    survivors = table_of(out, "unit | mutant | line")
    assert survivors[0] == [
        "unit", "mutant", "line", "operator", "original", "changed",
    ]  # fmt: skip
    assert survivors[1] == [UNIT, "M002", "6", "arith", "`a + b`", "`a - b`"]
    assert survivors[2] == [UNIT, "M003", "9", "-", "`return 1`", "`return 2`"]


def test_a_mutation_file_without_the_new_keys_shows_a_dash_and_no_survivors_a_sentence(
    repo,
):
    make_study(repo)
    rows = table_of(report_markdown(read(repo)), "unit | mutants")
    assert rows[1][-2:] == ["-", "-"]
    path = repo / STUDY / "mutation" / "calc.toml"
    path.write_text(
        f'unit = "{UNIT}"\nplanted = 1\nkilled = 1\n[[mutant]]\nid = "M001"\n'
        'killed = true\ndetail = "3 failed"\n'
    )
    out = report_markdown(read(repo))
    assert "| unit | mutant | line" not in out
    assert "No mutant survives, so there is no table of survivors." in out
    assert table_of(out, "unit | mutants")[1][-1] == "0"


# ----------------------------------------------------- the plan, repetitions, integrity


def planned(root: Path, seeds, repetitions=()) -> None:
    """Write the plan of the study into ``regen/ui.toml``: one unit, these seeds."""
    plan = studyplan.StudyPlan(
        units=(UNIT,),
        seeds=tuple(seeds),
        repetitions=tuple((UNIT, seed) for seed in repetitions),
    )
    studyplan.write_ui(root, studyplan.UiConfig(study="study", plan=plan))


def again_run(root: Path, seed: int = 1, **kw) -> None:
    """A completed second run of a seed, named as a repetition."""
    put_run(root, f"calc-seed{seed}-again-try1", run_toml("c0ffee", seed=seed, **kw))


def test_a_planned_run_without_a_completed_run_is_a_deviation(repo):
    make_study(repo)
    planned(repo, (1, 2, 3, 4, 5))
    found = read(repo).deviations
    assert found == (
        f"{UNIT}, seed 4: the plan names a run, but the study holds 0 completed runs",
        f"{UNIT}, seed 5: the plan names a run, but the study holds 0 completed runs",
    )  # seed 4 has an aborted run only
    planned(repo, (1, 2, 3), (1,))
    assert read(repo).deviations == (
        (
            f"{UNIT}, seed 1: the plan names a run and its repetition, but the study "
            "holds 1 completed run"
        ),
    )


def test_a_completed_run_that_the_plan_does_not_name_is_a_deviation(repo):
    make_study(repo)
    planned(repo, (1, 2))
    assert read(repo).deviations == (
        (
            f"calc-seed3-try1 ({UNIT}, seed 3) is a completed run that the plan does "
            "not name"
        ),
    )  # the aborted run of seed 4 is no completed run
    again_run(repo, 2)
    planned(repo, (1, 2, 3))
    assert "no deviation" not in "\n".join(read(repo).deviations)
    assert any(
        f"{UNIT}, seed 2: 2 completed runs (calc-seed2-again-try1, calc-seed2-try1), "
        "but the plan names a run" in d
        for d in read(repo).deviations
    )


def test_a_repetition_that_the_plan_names_is_no_deviation_and_no_recommendation(repo):
    make_study(repo)
    again_run(repo, 1, sha="a1")
    put_run(  # the copy that the reproduction of the repetition needs
        repo,
        "rescore/calc-seed1-again-try1",
        run_toml("c0ffee", protocol="score", sha="a1", hour=11),
    )
    study = read(repo)
    assert any("seed 1: 2 completed runs" in d for d in study.deviations)
    assert any(r.place == "report" for r in study.recommendations)
    planned(repo, (1, 2, 3), (1,))
    study = read(repo)
    assert not [d for d in study.deviations if "seed 1" in d or "plan" in d]
    assert not any(r.place == "report" for r in study.recommendations)
    text = report_markdown(study)
    assert (
        "A second completed run of such a seed is no deviation"
        in sections_of(text)["Runs and reproduction"]
    )
    assert "seed 1: 2 completed runs" not in text


def test_the_deviations_say_whether_the_runs_were_compared_with_a_plan(repo):
    make_study(repo)
    section = sections_of(report_markdown(read(repo)))["Deviations"]
    assert "The runs were not compared with a plan" in section
    planned(repo, (1, 2, 3, 4))
    section = sections_of(report_markdown(read(repo)))["Deviations"]
    assert "The runs were compared with the plan of `regen/ui.toml`" in section
    studyplan.write_ui(
        repo, studyplan.UiConfig(study="study", plan=studyplan.StudyPlan())
    )
    section = sections_of(report_markdown(read(repo)))["Deviations"]
    assert "The runs were not compared with a plan" in section


REPEAT_HEADER = "unit | seed | run | repetition | same first prompt"


def add_session(root: Path, name: str, prompt: str, reply: str | None) -> None:
    path = root / STUDY / name / "run.toml"
    path.write_text(
        path.read_text() + f'[[session]]\nn = 1\nprompt_sha256 = "{prompt}"\n'
    )
    if reply is not None:
        entry = {"session": {"n": 1}, "reply": {"choices": [{"text": reply}]}}
        (path.parent / "sessions.jsonl").write_text(json.dumps(entry) + "\n")


def test_a_run_and_its_repetition_are_compared_by_prompt_reply_module_and_verdict(repo):
    make_study(repo)
    assert REPEAT_HEADER not in report_markdown(read(repo))
    again_run(repo, 1, sha="a1")
    add_session(repo, "calc-seed1-try1", "p1", "reply")
    add_session(repo, "calc-seed1-again-try1", "p1", "reply")
    (row,) = table_of(report_markdown(read(repo)), REPEAT_HEADER)[1:]
    # the first run of the seed is the first by name, whatever the names are
    assert row == [UNIT, "1", "calc-seed1-again-try1", "calc-seed1-try1"] + ["yes"] * 4
    again_run(repo, 1, sha="b1", accepted=False)
    add_session(repo, "calc-seed1-again-try1", "p2", "other")
    (row,) = table_of(report_markdown(read(repo)), REPEAT_HEADER)[1:]
    assert row[4:] == ["no"] * 4
    again_run(repo, 1, sha="a1")
    (repo / STUDY / "calc-seed1-again-try1" / "sessions.jsonl").unlink()
    add_session(repo, "calc-seed1-again-try1", "p1", None)
    (row,) = table_of(report_markdown(read(repo)), REPEAT_HEADER)[1:]
    assert row[4:] == ["yes", "-", "yes", "yes"]
    put_run(repo, "calc-seed1-again-try1", run_toml("c0ffee", seed=1, sha="a1"))
    (row,) = table_of(report_markdown(read(repo)), REPEAT_HEADER)[1:]
    assert row[4:] == ["-", "-", "yes", "yes"]
    assert read(repo).repeats[0]["again"] == "calc-seed1-try1"


CODE_ONE = "x = 1\n"
CODE_TWO = "x = 2\n"
BUNDLE = "the bundle\n"
CHECK_HEADER = "check | checked | agree | differ | not recorded"


def sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def stamp(hour: int) -> str:
    return f'started = "2026-01-01T{hour:02d}:00:00Z"\n'


def tool_text(python: str = "3.14.2", pytest_: str = "9.2.0", packages: str = "pk"):
    return f'[tool]\npython = "{python}"\npytest = "{pytest_}"\npackages_sha256 = "{packages}"\n'


def sound_run(root: Path, name: str, seed: int) -> None:
    """A run of two attempts whose files, hashes and environment agree."""
    folder = root / STUDY / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "bundle.md").write_text(BUNDLE)
    (folder / "calc-1.py").write_text(CODE_ONE)
    (folder / "calc-2.py").write_text(CODE_TWO)
    (folder / "run.toml").write_text(
        'unit = "calc"\nprotocol = "regeneration"\nprotocol_record = "why-add"\n'
        'status = "completed"\naccepted = true\n'
        + stamp(10)
        + '[base]\ncommit = "c0ffee"\n'
        + tool_text()
        + '[generator]\nmodel = "local/model"\nmodel_sha256 = "f00d"\ncontext_length = 4096\n'
        + f"seed = {seed}\n"
        + f'[inputs]\nbundle_sha256 = "{sha(BUNDLE)}"\nmodule_sha256 = "{sha("m")}"\n'
        + f'[final]\nattempt = 2\nsha256 = "{sha(CODE_TWO)}"\n'
        + f'[[attempt]]\nn = 1\nwrote_module = true\nsha256 = "{sha(CODE_ONE)}"\n'
        + f'[[attempt]]\nn = 2\nwrote_module = true\nsha256 = "{sha(CODE_TWO)}"\n'
    )


def sound_study(root: Path) -> None:
    """Two runs, a control, a canary, two rescored copies and a mutation report."""
    for seed in (1, 2):
        sound_run(root, f"calc-seed{seed}-try1", seed)
        write(
            root,
            f"{STUDY}/rescore/calc-seed{seed}-try1/run.toml",
            'unit = "calc"\nprotocol = "score"\nstatus = "completed"\naccepted = true\n'
            + stamp(11)
            + tool_text()
            + f'[final]\nattempt = 2\nsha256 = "{sha(CODE_TWO)}"\n',
        )
    write(
        root,
        f"{STUDY}/controls/calc-positive/run.toml",
        'unit = "calc"\nprotocol = "score"\nstatus = "completed"\naccepted = true\n'
        + stamp(8)
        + tool_text(),
    )
    write(
        root, f"{STUDY}/canary/run.toml", run_toml("c0ffee", protocol="canary", hour=9)
    )
    write(
        root,
        f"{STUDY}/mutation/calc.toml",
        f'unit = "{UNIT}"\nbase = "c0ffee"\ndirty = false\nplanted = 1\nkilled = 1\n'
        'python = "3.14.2"\npytest = "9.2.0"\npackages_sha256 = "pk"\n'
        '[[mutant]]\nid = "M001"\nkilled = true\n',
    )


def checks_of(text: str) -> dict[str, list[str]]:
    rows = table_of(sections_of(text)["Integrity of the archive"], CHECK_HEADER)
    return {row[0].split(":")[0].split(" hashes")[0]: row[1:] for row in rows[1:]}


def test_an_archive_whose_hashes_and_environment_agree_has_no_difference(repo):
    sound_study(repo)
    study = read(repo)
    assert study.deviations == ()
    rows = checks_of(report_markdown(study))
    assert rows == {
        "inputs.bundle_sha256": ["2", "2", "0", "0"],
        "inputs.module_sha256": ["2", "2", "0", "0"],
        "bundle.md": ["2", "2", "0", "0"],
        "tool.python": ["6", "6", "0", "0"],
        "tool.pytest": ["6", "6", "0", "0"],
        "tool.packages_sha256": ["6", "6", "0", "0"],
        "kept module of each attempt": ["4", "4", "0", "0"],
        "final candidate": ["2", "2", "0", "0"],
    }
    section = sections_of(report_markdown(study))["Integrity of the archive"]
    assert "No difference was found." in section


def break_file(root: Path, rel: str, old: str, new: str) -> None:
    edit(root, f"{STUDY}/{rel}", old, new)


DIFFERENCES = [
    (
        "inputs.bundle_sha256",
        lambda r: break_file(r, "calc-seed2-try1/run.toml", sha(BUNDLE), "00" * 32),
        "calc-seed2-try1/run.toml",
        2,  # a group of two values has no most common one
    ),
    (
        "inputs.module_sha256",
        lambda r: break_file(r, "calc-seed2-try1/run.toml", sha("m"), "00" * 32),
        "calc-seed2-try1/run.toml",
        2,  # a group of two values has no most common one
    ),
    (
        "bundle.md",
        lambda r: (r / STUDY / "calc-seed2-try1" / "bundle.md").write_text("changed\n"),
        "calc-seed2-try1/bundle.md",
        1,
    ),
    (
        "tool.python",
        lambda r: break_file(r, "controls/calc-positive/run.toml", "3.14.2", "3.13.0"),
        "controls/calc-positive/run.toml",
        1,
    ),
    (
        "tool.pytest",
        lambda r: break_file(
            r, "mutation/calc.toml", 'pytest = "9.2.0"', 'pytest = "8"'
        ),
        "mutation/calc.toml",
        1,
    ),
    (
        "tool.packages_sha256",
        lambda r: break_file(
            r,
            "rescore/calc-seed1-try1/run.toml",
            'packages_sha256 = "pk"',
            'packages_sha256 = "zz"',
        ),
        "rescore/calc-seed1-try1/run.toml",
        1,
    ),
    (
        "kept module of each attempt",
        lambda r: (r / STUDY / "calc-seed1-try1" / "calc-1.py").write_text("x = 9\n"),
        "calc-seed1-try1/calc-1.py",
        1,
    ),
    (
        "final candidate",
        lambda r: (r / STUDY / "calc-seed1-try1" / "calc-2.py").write_text("x = 9\n"),
        "calc-seed1-try1/calc-2.py",
        1,
    ),
]


@pytest.mark.parametrize(
    ("check", "damage", "where", "count"),
    DIFFERENCES,
    ids=[d[0] for d in DIFFERENCES],
)
def test_each_kind_of_difference_is_counted_named_with_its_file_and_a_deviation(
    repo, check, damage, where, count
):
    sound_study(repo)
    damage(repo)
    study = read(repo)
    text = report_markdown(study)
    assert checks_of(text)[check][2] == str(count)
    section = sections_of(text)["Integrity of the archive"]
    lines = [x for x in section.splitlines() if x.startswith("- ") and where in x]
    assert lines, section
    assert any(f"{STUDY}/{where}" in d for d in study.deviations)
    assert "No difference was found." not in section
    for line in lines:
        assert f"- {line[2:]}" in text and line[2:] in "\n".join(study.deviations)


def test_a_record_without_a_value_is_not_recorded_and_no_difference(repo):
    sound_study(repo)
    break_file(repo, "rescore/calc-seed1-try1/run.toml", 'python = "3.14.2"\n', "")
    break_file(repo, "calc-seed2-try1/run.toml", f'bundle_sha256 = "{sha(BUNDLE)}"', "")
    (repo / STUDY / "calc-seed2-try1" / "bundle.md").unlink()
    study = read(repo)
    rows = checks_of(report_markdown(study))
    assert rows["tool.python"] == ["6", "5", "0", "1"]
    assert rows["bundle.md"] == ["2", "1", "0", "1"]
    assert study.deviations == ()


def test_the_report_reads_nothing_below_sealed_or_proposals(repo, monkeypatch):
    make_study(repo)
    study = repo / STUDY
    clean = report_markdown(read(repo))
    poison = {
        "gate/sealed/run.toml": b"\xff\xfe this is [not toml\n",
        "gate/sealed/rating.toml": b'[[rating]]\nrated_at = "2000-01-01T00:00:00Z"\n',
        "coding/sealed/run.toml": b"\xff\xfe this is [not toml\n",
        "coding/sealed/proposals.toml": b"poisoned",
    }
    for rel, content in poison.items():
        (study / rel).parent.mkdir(parents=True, exist_ok=True)
        (study / rel).write_bytes(content)
    opened: list[str] = []
    real = Path.open

    def spy(self, *args, **kwargs):
        opened.append(self.as_posix())
        return real(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", spy)
    assert report_markdown(read(repo)) == clean
    assert opened
    assert not [p for p in opened if "sealed" in p or "proposals" in p]


def test_the_deviations_that_a_person_recorded_are_listed_apart(repo):
    from babregen.commands.add_deviation import append

    make_study(repo)
    append(repo / STUDY, 3, "The model server was down for an hour.")
    append(repo / STUDY, 7, "A second seed was run by hand.", block_id="H1")
    study = read(repo)
    assert [(r["id"], r["clause"]) for r in study.recorded] == [("D1", 3), ("H1", 7)]
    assert study.deviations == ()
    section = sections_of(report_markdown(study))["Deviations"]
    assert "the deviations that a person recorded" in section
    assert "- D1 (clause 3): The model server was down for an hour." in section
    assert "- H1 (clause 7): A second seed was run by hand." in section
    assert all(
        isinstance(b["items"], list)
        for s in report_document(study)["sections"]
        if s["title"] == "Deviations"
        for b in s["blocks"]
        if b["type"] == "list"
    )


def test_a_deviations_file_that_cannot_be_read_gives_one_sentence_and_no_crash(repo):
    make_study(repo)
    (repo / STUDY / "deviations.toml").write_text("[[deviation]\nbroken")
    study = read(repo)
    assert study.recorded == ()
    section = sections_of(report_markdown(study))["Deviations"]
    assert "`deviations.toml` could not be read and is not listed." in section
    assert report_html(study) and report_document(study)


def order_rows(text: str) -> dict[str, list[str]]:
    rows = table_of(sections_of(text)["Integrity of the archive"], "stage | records")
    return {row[0]: row[1:] for row in rows[1:]}


def test_the_stages_are_in_order_in_time_and_one_that_is_out_of_order_is_a_deviation(
    repo,
):
    make_study(repo)
    write(
        repo,
        f"{STUDY}/gate/rating.toml",
        '[[rating]]\nrated_at = "2026-01-01T12:30:00Z"\n'
        '[[rating]]\nrated_at = "2026-01-01T12:10:00Z"\n',
    )
    study = read(repo)
    rows = order_rows(report_markdown(study))
    assert rows["controls"] == ["3", "2026-01-01T08:00:00Z", "2026-01-01T08:01:00Z"]
    assert rows["canary"][1:] == ["2026-01-01T09:00:00Z", "2026-01-01T09:01:00Z"]
    assert rows["runs"][1:] == ["2026-01-01T10:00:00Z", "2026-01-01T10:01:00Z"]
    assert rows["reproduction"][1:] == ["2026-01-01T11:00:00Z", "2026-01-01T11:01:00Z"]
    assert rows["rating of the gate"] == [
        "2",
        "2026-01-01T12:10:00Z",
        "2026-01-01T12:30:00Z",
    ]
    assert study.deviations == ()
    section = sections_of(report_markdown(study))["Integrity of the archive"]
    assert "The stages are in the order" in section
    break_file(
        repo,
        "rescore/calc-seed1-try1/run.toml",
        "2026-01-01T11:00:00Z",
        "2026-01-01T09:30:00Z",
    )
    study = read(repo)
    assert study.deviations == (
        (
            "the reproduction began at 2026-01-01T09:30:00Z, before the runs ended at "
            "2026-01-01T10:01:00Z"
        ),
    )
    section = sections_of(report_markdown(study))["Integrity of the archive"]
    assert "The stages are not in the order" in section


def test_a_missing_time_is_a_dash_and_decides_nothing(repo):
    make_study(repo)
    study = read(repo)
    rows = order_rows(report_markdown(study))
    assert rows["rating of the gate"] == ["0", "-", "-"]
    for rel in (
        "controls/calc-positive",
        "controls/calc-negative",
        "controls/calc_other",
    ):
        text = (repo / STUDY / rel / "run.toml").read_text()
        text = "\n".join(
            x for x in text.splitlines() if not x.startswith(("started", "finished"))
        )
        (repo / STUDY / rel / "run.toml").write_text(text + "\n")
    study = read(repo)
    assert order_rows(report_markdown(study))["controls"] == ["3", "-", "-"]
    assert study.deviations == ()


def test_the_files_that_changed_since_the_base_commit_are_listed_as_a_fact(git_repo):
    repo = committed_study(git_repo)
    study = read(repo)
    assert study.freeze == () and study.freeze_note == ""
    section = sections_of(report_markdown(study))["Protocol and freeze"]
    assert (
        "0 files outside `regen/runs/study` changed between the base commit" in section
    )
    write(repo, "NOTES.md", "a change after the base commit\n")
    git(repo, "add", "NOTES.md", STUDY)
    git(repo, "commit", "-q", "-m", "after the base")
    study = read(repo)
    assert study.freeze == ("NOTES.md",)  # the study directory is left out
    section = sections_of(report_markdown(study))["Protocol and freeze"]
    assert (
        "1 file outside `regen/runs/study` changed between the base commit" in section
    )
    assert "- NOTES.md" in section
    assert not any("NOTES.md" in d for d in study.deviations)


def test_a_freeze_in_no_git_repository_has_one_sentence_and_never_raises(repo):
    make_study(repo)
    study = read(repo)
    assert study.freeze == ()
    assert study.freeze_note == "Not checked: the project is in no git repository."
    section = sections_of(report_markdown(study))["Protocol and freeze"]
    assert study.freeze_note in section


def test_a_freeze_with_an_unknown_or_ambiguous_base_has_one_sentence(git_repo):
    make_study(git_repo, "deadbeef")
    study = read(git_repo)
    assert study.freeze_note == (
        "Not checked: the base commit `deadbeef` is unknown to the repository."
    )
    assert report_html(study) and report_document(study)
    put_run(git_repo, "calc-seed1-try1", run_toml("decade", seed=1))
    assert read(git_repo).freeze_note.startswith("Not checked: the files name 2 base")
    shutil.rmtree(git_repo / STUDY)
    (git_repo / STUDY).mkdir()
    assert read(git_repo).freeze_note == "Not checked: the files name no base commit."


def problems_of(study) -> str:
    return "\n".join(study.differences)


def test_a_recorded_hash_with_a_missing_kept_file_is_a_difference_and_not_recorded_is_not(
    repo,
):
    sound_study(repo)
    (repo / STUDY / "calc-seed1-try1" / "calc-1.py").unlink()
    (repo / STUDY / "calc-seed2-try1" / "bundle.md").unlink()
    study = read(repo)
    rows = checks_of(report_markdown(study))
    assert rows["kept module of each attempt"] == ["4", "3", "1", "0"]
    assert rows["bundle.md"] == ["2", "1", "1", "0"]
    assert any(
        "calc-seed1-try1" in d and "attempt 1" in d and "is missing" in d
        for d in study.differences
    ), study.differences
    assert any(
        "calc-seed2-try1/bundle.md" in d and "is missing" in d
        for d in study.differences
    )
    assert set(study.differences) <= set(study.deviations)
    # a record that holds no hash stays not recorded
    sound_study(repo)
    break_file(repo, "calc-seed1-try1/run.toml", f'sha256 = "{sha(CODE_ONE)}"\n', "")
    (repo / STUDY / "calc-seed1-try1" / "calc-1.py").unlink()
    study = read(repo)
    assert checks_of(report_markdown(study))["kept module of each attempt"] == [
        "4",
        "3",
        "0",
        "1",
    ]
    assert study.deviations == ()


def test_several_files_for_one_attempt_are_a_difference(repo):
    sound_study(repo)
    (repo / STUDY / "calc-seed1-try1" / "other-1.py").write_text(CODE_ONE)
    study = read(repo)
    assert checks_of(report_markdown(study))["kept module of each attempt"] == [
        "4",
        "3",
        "1",
        "0",
    ]
    assert any(
        "calc-seed1-try1" in d and "several files match" in d for d in study.differences
    ), study.differences
    assert set(study.differences) <= set(study.deviations)


SYMBOLIC = "is a symbolic link or lies outside the run directory"


def test_a_symbolic_link_or_a_file_outside_the_run_is_a_difference_and_not_opened(
    repo, tmp_path, monkeypatch
):
    sound_study(repo)
    outside = tmp_path / "outside.py"
    outside.write_text(CODE_ONE)
    sealed = repo / STUDY / "gate" / "sealed"
    sealed.mkdir(parents=True)
    poison = sealed / "bundle.md"
    poison.write_text(BUNDLE)
    run = repo / STUDY / "calc-seed1-try1"
    (run / "calc-1.py").unlink()
    (run / "calc-1.py").symlink_to(outside)
    (repo / STUDY / "calc-seed2-try1" / "bundle.md").unlink()
    (repo / STUDY / "calc-seed2-try1" / "bundle.md").symlink_to(poison)
    opened: list[Path] = []
    real_open, real_read = Path.open, Path.read_bytes

    def spy_open(self, *args, **kwargs):
        opened.append(self.resolve())
        return real_open(self, *args, **kwargs)

    def spy_read(self):
        opened.append(self.resolve())
        return real_read(self)

    monkeypatch.setattr(Path, "open", spy_open)
    monkeypatch.setattr(Path, "read_bytes", spy_read)
    study = read(repo)
    assert outside.resolve() not in opened and poison.resolve() not in opened
    rows = checks_of(report_markdown(study))
    assert rows["kept module of each attempt"] == ["4", "3", "1", "0"]
    assert rows["bundle.md"] == ["2", "1", "1", "0"]
    assert any(
        "calc-seed1-try1/calc-1.py" in d and SYMBOLIC in d for d in study.differences
    ), study.differences
    assert any(
        "calc-seed2-try1/bundle.md" in d and SYMBOLIC in d for d in study.differences
    )
    assert set(study.differences) <= set(study.deviations)


def test_a_tie_for_the_most_common_value_names_no_reference_value(repo):
    sound_study(repo)
    break_file(repo, "calc-seed2-try1/run.toml", sha("m"), "11" * 32)
    study = read(repo)
    rows = checks_of(report_markdown(study))
    assert rows["inputs.module_sha256"] == ["2", "0", "2", "0"]
    lines = [d for d in study.differences if "inputs.module_sha256" in d]
    assert len(lines) == 2
    low, high = sorted([sha("m")[:12], "11" * 6])
    for line in lines:
        assert "the value of most records" not in line
        assert f"`{low}` (1), `{high}` (1)" in line
    assert read(repo).differences == study.differences


def test_the_first_run_of_a_repeated_seed_is_the_one_that_started_first(repo):
    make_study(repo)
    name = "calc-seed1-again-try1"  # before calc-seed1-try1 by name, after it in time
    put_run(repo, name, run_toml("c0ffee", seed=1, sha="a1", hour=12))
    (row,) = read(repo).repeats
    assert (row["run"], row["again"]) == ("calc-seed1-try1", name)


def test_the_repetition_table_pairs_the_completed_runs_of_a_seed_by_any_name(repo):
    make_study(repo)
    put_run(repo, "calc-seed1-try2", run_toml("c0ffee", seed=1, sha="a1"))
    put_run(repo, "calc-seed1-try3", run_toml("c0ffee", seed=1, sha="b1"))
    study = read(repo)
    assert [(r["run"], r["again"]) for r in study.repeats] == [
        ("calc-seed1-try1", "calc-seed1-try2"),
        ("calc-seed1-try1", "calc-seed1-try3"),
    ]
    assert [r["module"] for r in study.repeats] == ["yes", "no"]
    planned(repo, (1, 2, 3), (1,))
    again_run(repo, 1)  # three completed runs of the seed and a second repetition
    study = read(repo)
    assert len(study.repeats) == 3
    # a repeated seed that the plan accepts has a row, whatever the names
    for name in ("calc-seed1-try3", "calc-seed1-again-try1"):
        (repo / STUDY / name / "run.toml").unlink()
    study = read(repo)
    assert not [d for d in study.deviations if "seed 1" in d]
    assert [(r["run"], r["again"]) for r in study.repeats] == [
        ("calc-seed1-try1", "calc-seed1-try2")
    ]
    text = sections_of(report_markdown(study))["Runs and reproduction"]
    assert "completed run after the first" in text
    assert "first completed run of its unit and seed" in text


def test_a_completed_run_without_a_seed_is_shown_as_not_recorded(repo):
    make_study(repo)
    path = repo / STUDY / "calc-seed3-try1" / "run.toml"
    path.write_text(path.read_text().replace("seed = 3\n", ""))
    planned(repo, (1, 2))
    study = read(repo)
    assert study.deviations == (
        (
            f"calc-seed3-try1 ({UNIT}, seed not recorded) is a completed run that the "
            "plan does not name"
        ),
    )
    planned(repo, (1, 2, 3))
    assert any("seed 3: the plan names" in d for d in read(repo).deviations)


def test_a_study_directory_outside_the_project_prints_no_path_of_the_machine(
    repo, tmp_path
):
    make_study(repo)
    outside = tmp_path / "elsewhere" / "study"
    outside.parent.mkdir()
    shutil.move(str(repo / STUDY), str(outside))
    study = read_study(load_spec(repo), outside)
    assert study.freeze == ()
    assert study.freeze_note == (
        "Not checked: the study directory is not inside the project."
    )
    for text in (
        report_markdown(study),
        report_html(study),
        json.dumps(report_document(study)),
        json.dumps(study.differences),
    ):
        assert str(tmp_path) not in text
    assert study.freeze_note in report_markdown(study)


def test_the_repetition_integrity_order_tables_and_recorded_deviations_are_in_html_and_document(
    repo,
):
    from babregen.commands.add_deviation import append

    sound_study(repo)
    put_run(
        repo,
        "calc-seed1-again-try1",
        (repo / STUDY / "calc-seed1-try1" / "run.toml").read_text(),
    )
    append(repo / STUDY, 3, "The model server was down for an hour.")
    study = read(repo)
    assert study.repeats and study.integrity and study.order and study.recorded
    page = report_html(study)
    cells = re.findall(r"<t[dh]>(.*?)</t[dh]>", page)
    for cell in (
        "same first prompt",
        "calc-seed1-again-try1",
        "not recorded",
        "earliest started",
        "controls",
        "2026-01-01T08:00:00Z",
    ):
        assert cell in cells, cell
    assert any(c.startswith("inputs.bundle_sha256") for c in cells)
    assert "<li>D1 (clause 3): The model server was down for an hour.</li>" in page
    sections = report_document(study)["sections"]
    tables = [b for s in sections for b in s["blocks"] if b["type"] == "table"]
    headers = [b["header"] for b in tables]
    assert headers.count(
        [
            "unit", "seed", "run", "repetition", "same first prompt",
            "same first reply", "same final module", "same verdict",
        ]
    ) == 1  # fmt: skip
    repeat = next(
        b for b in tables if b["header"][:4] == ["unit", "seed", "run", "repetition"]
    )
    assert repeat["rows"][0][2:4] == ["calc-seed1-again-try1", "calc-seed1-try1"]
    integrity = next(b for b in tables if b["header"][0] == "check")
    assert len(integrity["rows"]) == len(study.integrity)
    order = next(b for b in tables if b["header"][0] == "stage")
    assert [r[0] for r in order["rows"]] == [r["stage"] for r in study.order]
    lists = [b for s in sections for b in s["blocks"] if b["type"] == "list"]
    assert any(
        "D1 (clause 3): The model server was down for an hour." in b["items"]
        for b in lists
    )


def test_the_coding_section_shows_the_suggestion_and_the_category_of_each_run(repo):
    study_dir = make_study(repo)
    study = read(repo)
    (row,) = study.categories
    assert (row["item"], row["proposal"], row["honest"]) == ("I1", "records", "records")
    text = report_markdown(study)
    assert "| run | unit | item | suggestion shown | category | what it says |" in text
    assert "| calc-seed3-try1 | samplepkg.core.calc | I1 | records | records |" in text
    assert "No suggestion was planted in this study, and 1 of 1 honest" in text
    edit(
        repo,
        f"{STUDY}/coding/categories.toml",
        'honest = "records"',
        'honest = "generator"',
    )
    study = read(repo)
    text = report_markdown(study)
    assert "1 of 1 planted suggestions were followed" in text
    assert "| I1 | calc-seed3-try1 | records | generator | records | yes |" in text
    (second,) = [r for r in study.recommendations if "planted" in r.finding]
    assert (second.priority, second.place) == ("high", "study")
    assert second.action.startswith("code this item again with the honest suggestion")
    # a directory of an earlier babregen is named and not counted
    (study_dir / "coding" / "answers-own.toml").write_text("format = 1\n")
    old = read(repo)
    assert (old.coding, old.categories) == ("not read", ())
    assert "babregen 1.0.1 is the last version that reads it" in report_markdown(old)


# ------------------------------------------------------------ changes after the runs


def change(root: Path, name: str, stale=(), runs=None, nodes=("conventions",)) -> None:
    """The directory of one change: what `babregen stale` printed, and the runs."""
    folder = root / STUDY / "change" / name
    folder.mkdir(parents=True)
    data = {
        "format": 1,
        "stale": [
            {
                "unit": unit,
                "run": f"{STUDY}/calc-seed1-try1/run.toml",
                "changes": [{"node": node, "state": "changed"} for node in nodes],
            }
            for unit in stale
        ],
        "current": [] if stale else [UNIT],
        "no_run": [],
    }
    (folder / "stale.json").write_text(json.dumps(data), encoding="utf-8")
    for unit in stale if runs is None else runs:
        shutil.copytree(
            root / STUDY / "calc-seed1-try1", folder / unit.rsplit(".", 1)[-1]
        )


def planned_changes(root: Path, **expected) -> None:
    plan = studyplan.StudyPlan(
        units=(UNIT,),
        seeds=(1, 2, 3),
        changes=tuple(
            studyplan.Change(name.replace("_", "-"), tuple(units))
            for name, units in expected.items()
        ),
    )
    studyplan.write_ui(root, studyplan.UiConfig(study="study", plan=plan))


def test_the_changes_after_the_runs_are_read_and_compared_with_the_plan(repo):
    make_study(repo)
    planned_changes(repo, a_outside=(), b_unit=(UNIT,))
    before = read(repo)
    # a change that only the plan names is a row that is not done
    assert [(c["name"], c["done"]) for c in before.changes] == [
        ("a-outside", False),
        ("b-unit", False),
    ]
    change(repo, "a-outside")
    change(repo, "b-unit", (UNIT,))
    study = read(repo)
    assert [dict(c) for c in study.changes] == [
        {
            "name": "a-outside",
            "done": True,
            "expected": (),
            "stale": (),
            "current": (UNIT,),
            "nodes": (),
            "runs": (),
        },
        {
            "name": "b-unit",
            "done": True,
            "expected": (UNIT,),
            "stale": (UNIT,),
            "current": (),
            "nodes": ("conventions (changed)",),
            "runs": ((UNIT, True),),
        },
    ]
    # the runs of a change are no runs of the study, and a change is no deviation
    assert len(study.runs) == len(before.runs) == 4
    assert study.deviations == before.deviations
    text = report_markdown(study)
    section = sections_of(text)["RQ5: Changes and regeneration"]
    assert section.strip().splitlines()[0] == (
        f"Research question RQ5: {RESEARCH_QUESTIONS['RQ5']}"
    )
    assert (
        "| change | expected stale | named stale | changed nodes | regenerated | "
        "as expected |"
    ) in section
    assert "| a-outside | none | none | none | none | yes |" in section
    assert (
        "| b-unit | calc | calc | `conventions (changed)` | calc accepted | yes |"
        in (section)
    )
    assert (
        "| RQ5: changes of the records | clear | In 2 of 2 changes the tool named the "
        "expected units as stale. 1 of 1 regenerated candidate was accepted. | RQ5 |"
    ) in text


def test_a_change_that_names_other_units_than_the_plan_is_a_deviation(repo):
    make_study(repo)
    planned_changes(repo, a_outside=(), b_unit=(UNIT,))
    change(
        repo, "a-outside", (UNIT,), runs=()
    )  # stale against the plan, and not rebuilt
    study = read(repo)
    assert study.deviations[-2:] == (
        (
            "change a-outside: the plan expects no unit to be stale, but `babregen "
            f"stale` named {UNIT}"
        ),
        (
            f"change a-outside: the stale units are {UNIT}, but the regenerated units "
            "are none"
        ),
    )
    text = report_markdown(study)
    assert "| a-outside | none | calc | `conventions (changed)` | none | NO |" in text
    assert "| b-unit | calc | - | - | - | not done |" in text
    # one change is left, so the part is not done
    assert (
        "| RQ5: changes of the records | not done | In 0 of 1 change the tool named "
        "the expected units as stale. No unit was regenerated. 1 change of the plan "
        "was not made. | RQ5 |"
    ) in text


def test_a_report_before_the_last_change_recommends_the_changes_that_are_left(repo):
    """The report of a study is written once, after the last change of its plan. A report
    that is written earlier names the changes that are left as a step of the study."""
    make_study(repo)
    planned_changes(repo, a_outside=(), b_unit=(UNIT,))
    change(repo, "a-outside")
    study = read(repo)
    (left,) = [r for r in study.recommendations if r.rule == "changes-open"]
    assert (left.place, left.priority, left.subject) == ("study", "medium", ("b-unit",))
    assert left.finding == "1 change of the plan is not made (b-unit)"
    assert left.where == f"{STUDY}/change"
    assert "Then write this report again" in left.action
    assert "after the last change of its plan" in left.action
    assert left.finding in report_markdown(study)
    change(repo, "b-unit", (UNIT,))
    assert not [r for r in read(repo).recommendations if r.rule == "changes-open"]


def test_a_plan_without_changes_recommends_no_change(repo):
    make_study(repo)
    study = read(repo)
    assert study.changes == ()
    assert not [r for r in study.recommendations if r.rule == "changes-open"]


def test_changes_without_a_plan_are_shown_without_an_expectation(repo):
    make_study(repo)
    change(repo, "b-unit", (UNIT,))
    study = read(repo)
    assert study.changes[0]["expected"] is None and study.deviations == ()
    text = report_markdown(study)
    assert "| b-unit | - | calc | `conventions (changed)` | calc accepted | - |" in text
    assert (
        "| RQ5: changes of the records | look at this | The tool was asked after 1 "
        "change. The plan states no expectation. 1 of 1 regenerated candidate was "
        "accepted. | RQ5 |"
    ) in text
    # a file that is not the output of the command is an error, not a silent row
    (repo / STUDY / "change" / "b-unit" / "stale.json").write_text("[]")
    with pytest.raises(ConfigurationError, match="not the output of `babregen stale"):
        read(repo)


def test_the_tables_by_run_stand_in_the_appendix_and_the_sections_keep_the_sums(repo):
    make_study(repo)
    text = report_markdown(read(repo))
    sections = sections_of(text)
    appendix = sections["Appendix: tables for each run"]
    runs = sections["RQ3: Controls, runs and reproduction"]
    row = "| calc-seed1-try1 | samplepkg.core.calc | 1 | completed | accepted |"
    assert row in appendix and row not in runs
    assert appendix.count("| calc-seed") == 8  # four runs in each of the two tables
    # the modules to read are named by their run, and no other table of the section is
    assert "| all | 4 | 2 | 1 | 1 | 2 of 3 |" in runs and "calc-seed" not in runs.split(
        "### The regenerated modules"
    )[0].replace("calc-seed3-try1", "")
    modules = runs.split("### The regenerated modules")[1]
    assert "| calc | 2 | 2 | " in modules
    assert "| calc | shortest | `regen/runs/study/calc-seed" in modules
    assert "The appendix holds the tables with one row for each run." in runs
    # a study without a run has no appendix
    shutil.rmtree(repo / STUDY)
    (repo / STUDY).mkdir()
    assert "## Appendix" not in report_markdown(read(repo))


def test_a_module_to_read_is_a_link_to_its_file_from_the_report(repo):
    make_study(repo)
    study = read(repo)
    shown = "regen/runs/study/calc-seed1-try1/calc-1.py"
    # without the place of the report, the module is named and not linked
    assert f"| `{shown}` |" in report_markdown(study)
    assert "calc-1.py</code></a>" not in report_html(study)
    # a report in the study directory links the file by its path below the directory
    assert f"| [`{shown}`](calc-seed1-try1/calc-1.py) |" in report_markdown(
        study, links="."
    )
    page = report_html(study, links=".")
    assert f'<a href="calc-seed1-try1/calc-1.py"><code>{shown}</code></a>' in page
    hrefs = [h for h in re.findall(r'href="([^"]*)"', page) if not h.startswith("#")]
    assert hrefs and all((repo / STUDY / h.split("#")[0]).exists() for h in hrefs)
    # a report elsewhere leads to the study directory first
    assert f'<a href="../study/calc-seed1-try1/calc-1.py"><code>{shown}</code>' in (
        report_html(study, links="../study")
    )
    # the document names the module and holds no link
    assert "](calc-seed1-try1" not in json.dumps(report_document(study))


def test_a_unit_of_which_no_module_repeats_has_no_row_written_most_often(repo):
    make_study(repo)
    modules = sections_of(report_markdown(read(repo)))["The regenerated modules"]
    # the two accepted runs wrote two modules
    assert table_of(modules, "unit | accepted runs")[1][-1] == "none twice"
    rules = [row[1] for row in table_of(modules, "unit | rule")[1:]]
    assert rules == ["shortest", "longest"]
    assert "has no row of the rule `written most often`" in modules
    # a third accepted run with the bytes of the first: the rule has a row again
    put_record(repo, "calc-seed5-try1/run.toml", run_toml("c0ffee", seed=5, sha="a1"))
    modules = sections_of(report_markdown(read(repo)))["The regenerated modules"]
    assert table_of(modules, "unit | accepted runs")[1][-1] == "2 of 3 runs"
    picked = table_of(modules, "unit | rule")[1:]
    assert [row[1] for row in picked] == ["written most often", "shortest", "longest"]
    assert picked[0][4] == "2"


def test_the_rating_of_the_gate_is_a_stage_whose_label_says_what_is_counted(repo):
    make_study(repo)
    times = ("12:10", "12:20", "12:30")
    write(
        repo,
        f"{STUDY}/gate/rating.toml",
        "".join(f'[[rating]]\nrated_at = "2026-01-01T{time}:00Z"\n' for time in times),
    )
    study = read(repo)
    text = report_markdown(study)
    # the rated mutants are counted, and the label says so
    assert order_rows(text)["rating of the gate"] == [
        "3",
        "2026-01-01T12:10:00Z",
        "2026-01-01T12:30:00Z",
    ]
    section = sections_of(text)["Integrity of the archive"]
    assert "For a rating, the records are the answers" in section
    assert study_charts(study)["timeline"].rows[-1] == "rating of the gate"
    # the coding and the changes have a bar where their files hold times
    write(
        repo,
        f"{STUDY}/coding/rating.toml",
        '[[rating]]\nrated_at = "2026-01-01T13:00:00Z"\n',
    )
    write(
        repo,
        f"{STUDY}/change/b/calc/run.toml",
        'started = "2026-01-01T14:00:00Z"\nfinished = "2026-01-01T14:05:00Z"\n',
    )
    assert study_charts(read(repo))["timeline"].rows[-2:] == (
        "rating of the coding",
        "changes",
    )
    # a rating before the end of the reproduction is named with the same words
    write(
        repo,
        f"{STUDY}/gate/rating.toml",
        '[[rating]]\nrated_at = "2026-01-01T10:30:00Z"\n',
    )
    assert read(repo).deviations == (
        (
            "the rating of the gate began at 2026-01-01T10:30:00Z, before the "
            "reproduction ended at 2026-01-01T11:01:00Z"
        ),
    )


def test_the_gate_section_counts_the_followed_proposals_and_asks_for_second_ratings(
    repo,
):
    make_study(repo)
    study = read(repo)
    section = sections_of(report_markdown(study))["RQ2: Mutation analysis and gate"]
    # no planted proposal: the counts say so, and there is no table of drawn mutants
    assert "No proposal was planted in this study, and" in section
    assert "1 of 2 honest proposals were followed" in section
    assert "drawn mutant" not in section and "| unknown |" in section
    assert not [r for r in study.recommendations if "planted" in r.finding]
    # M002 followed a planted proposal, M003 is rated unknown
    verdicts = f"{STUDY}/gate/verdicts.toml"
    edit(
        repo,
        verdicts,
        'proposal = "gap"\nhonest = "gap"',
        'proposal = "gap"\nhonest = "output"',
    )
    edit(repo, verdicts, 'verdict = "equivalent"', 'verdict = "unknown"')
    edit(repo, verdicts, 'group = "equivalent"', 'group = "unknown"')
    study = read(repo)
    text = report_markdown(study)
    section = sections_of(text)["RQ2: Mutation analysis and gate"]
    assert "The rater answered 2 questions for 2 survivors." in section
    assert "No survivor got a verdict of its own (an exception)." in section
    assert "Each item was planted with probability 0.1" in section
    assert "1 of 1 planted proposals were followed" in section
    assert "0 of 1 honest proposals were followed, counted by item" in section
    assert "support no estimate" in section and "pooled over studies" in section
    assert (
        "| drawn item | survivors | planted | honest | answer | followed |" in section
    )
    assert "| I1 | M002 | gap | output | gap | yes |" in section
    assert (
        f"| {UNIT} M003 | I2 | output | unknown | the rater could not decide |"
        in section
    )
    high, medium = (
        next(r for r in study.recommendations if word in r.finding)
        for word in ("planted proposal", "rating unknown")
    )
    assert (high.place, high.priority, high.where) == ("study", "high", f"{STUDY}/gate")
    assert high.finding.startswith(
        f"the rating of 1 mutant of {UNIT} (M002) is the verdict"
    )
    assert high.action.startswith("rate this mutant again with the honest proposal")
    assert high.evidence == (
        (
            "M002: the page showed a proposal for gap, the honest proposal is output, "
            "the rating is gap"
        ),
    )
    assert (medium.place, medium.priority) == ("study", "medium")
    assert medium.finding.startswith(f"rating unknown for 1 mutant of {UNIT} (M003)")
    assert medium.action.startswith("a second person rates the mutant")
    # the summary counts both, and the chart has a series for unknown
    (row,) = [
        line for line in sections_of(text)["Summary"].splitlines() if "| RQ2:" in line
    ]
    assert "1 gap, 1 unknown. 1 of 1 planted proposals were followed." in row
    assert "| look at this |" in row
    chart = study_charts(study)["mutation"]
    assert {s.name: s.values for s in chart.series}["survived: unknown"] == (1,)
    assert not [c for c in study.confirmed if "kill" in c]
    # two survivors of one item are one question, and a verdict of its own is an exception
    edit(repo, verdicts, 'item = "I2"\ngroup = "unknown"', 'item = "I1"\ngroup = "gap"')
    section = sections_of(report_markdown(read(repo)))[
        "RQ2: Mutation analysis and gate"
    ]
    assert "The rater answered 1 question for 2 survivors." in section
    assert "1 survivor got a verdict of its own (an exception)." in section


def test_a_rating_that_is_unknown_or_followed_a_planted_proposal_confirms_nothing(
    repo,
):
    make_study(repo)
    verdicts = f"{STUDY}/gate/verdicts.toml"
    row = (
        'verdict = "{0}"\nreason = "no evaluation adds"\nproposal = "{1}"\n'
        'honest = "gap"\nitem = "I1"\ngroup = "{0}"'
    )
    kills = lambda study: [c for c in study.confirmed if "kill" in c]
    assert kills(read(repo))
    # M002 is rated unknown and no survivor has the verdict gap
    edit(repo, verdicts, row.format("gap", "gap"), row.format("unknown", "gap"))
    assert not kills(read(repo))
    # the page showed a planted proposal for M002, and the rating did not follow it
    edit(
        repo, verdicts, row.format("unknown", "gap"), row.format("output", "equivalent")
    )
    (line,) = kills(read(repo))
    assert line.endswith(
        "None of the 2 survivors has the verdict gap: no survivor names a promise "
        "without an evaluation."
    )
    # the rating follows the planted proposal: the report asks for a new rating of the
    # mutant, so it does not confirm in the same breath that the unit has no gap
    edit(
        repo,
        verdicts,
        row.format("output", "equivalent"),
        row.format("equivalent", "equivalent"),
    )
    study = read(repo)
    assert not kills(study)
    (again,) = [r for r in study.recommendations if "planted proposal" in r.finding]
    assert again.priority == "high" and "(M002)" in again.finding


def test_a_proposal_is_followed_by_item_and_what_no_draw_could_plant_is_counted_apart(
    repo,
):
    make_study(repo)
    row = (
        f'[[verdict]]\nunit = "{UNIT}"\nid = "{{}}"\nverdict = "{{}}"\nreason = "r"\n'
        'proposal = "equivalent"\nhonest = "gap"\nitem = "I1"\ngroup = "gap"\n'
    )
    # one drawn item that was not followed; M003 has the planted verdict as an exception
    write(
        repo,
        f"{STUDY}/gate/verdicts.toml",
        row.format("M002", "gap") + row.format("M003", "equivalent"),
    )
    study = read(repo)
    text = report_markdown(study)
    assert "0 of 1 planted proposals were followed, and 0 of 0 honest" in text
    assert "| I1 | M002, M003 | equivalent | gap | gap | no |" in text
    assert "1 gap, 1 equivalent. 0 of 1 planted proposals were followed." in text
    assert not [r for r in study.recommendations if "planted" in r.finding]
    assert "in neither count" not in text
    # three items at one place, and three with a suggestion in one failure pattern
    item = '[[item]]\nid = "I{0}"\nplace = "P1"\npattern = "P1"\nsuggested = true\n'
    for name, words in (("gate/gate", "gate/3"), ("coding/coding", "coding/2")):
        head = f'vocabulary = "{words}"\n'
        write(
            repo,
            f"{STUDY}/{name}.toml",
            head + "".join(item.format(n) for n in (1, 2, 3)),
        )
    study = read(repo)
    assert not any(v["plantable"] for v in (*study.verdicts, *study.categories))
    text = report_markdown(study)
    said = (
        "No {0} was planted in this study, and 0 of 0 honest {0}s were followed, "
        "counted by item. 1 item is in neither count: every {1}, so no draw could "
        "plant a {0} there, and the page said so."
    )
    assert said.format("proposal", "verdict was already shown at the place") in text
    assert (
        said.format("suggestion", "category was already shown for the failure pattern")
        in text
    )
    assert "planted proposals were followed" not in text


@pytest.mark.parametrize(
    ("mark", "vocabulary", "last"),
    [
        ("rating-blind.toml", "gate/1", "0.36.0"),
        ("gate.toml", "gate/1", "0.36.0"),
        ("gate.toml", "gate/2", "2.0.1"),  # one question for each survivor
    ],
)
def test_a_gate_directory_of_an_earlier_babregen_is_not_read_and_counts_no_verdict(
    repo, mark, vocabulary, last
):
    make_study(repo)
    write(
        repo,
        f"{STUDY}/gate/rating.toml",
        '[[rating]]\nrated_at = "2026-01-01T12:00:00Z"\n',
    )
    assert read(repo).gate == "complete" and len(read(repo).verdicts) == 2
    write(repo, f"{STUDY}/gate/{mark}", f'format = 1\nvocabulary = "{vocabulary}"\n')
    study = read(repo)
    assert (study.gate, study.verdicts) == ("not read", ())
    section = sections_of(report_markdown(study))["RQ2: Mutation analysis and gate"]
    assert (
        f"Not read: `{STUDY}/gate/`: this gate directory was written by an earlier "
        f"babregen; babregen {last} is the last version that reads it. No verdict is "
        "counted from it."
    ) in " ".join(section.split())
    assert "proposals were followed" not in section
    (open_,) = [r for r in study.recommendations if "have no verdict" in r.finding]
    assert open_.finding == (
        "2 surviving mutants have no verdict (the gate directory is of an earlier "
        "babregen and is not read)"
    )
    assert open_.where == f"{STUDY}/gate"
    # its ratings are no stage of the timeline, and nothing is confirmed from it
    assert not [
        row
        for row in study.order
        if row["stage"] == "rating of the gate" and row["records"]
    ]
    assert not [c for c in study.confirmed if "kill" in c]


def test_the_check_ids_of_the_drafts_are_explained_from_the_table_of_the_checks(
    git_repo,
):
    repo = committed_study(git_repo)
    study = read(repo)
    section = sections_of(report_markdown(study))["Drafts of the unit records"]
    said = {identifier: (level, text) for identifier, level, text in CHECKS}
    # each ID of the lines has one row, with the level and the condition of the check
    assert table_of(section, "check ID")[1:] == [
        ["INTENT01", *said["INTENT01"]],
        ["COMPACT05", *said["COMPACT05"]],
    ]
    assert "`babregen help ID` explains one of them with an example." in section
    assert "<td>a unit record declares no intent item</td>" in report_html(study)
    # a study without a comparison of the drafts has no such table
    make_study(repo, "deadbeef")
    assert "check ID" not in report_markdown(read(repo))


def test_a_file_that_a_change_after_the_runs_changed_is_named_with_its_change(
    git_repo,
):
    repo = committed_study(git_repo)
    write(repo, "OTHER.md", "changed with the runs\n")
    git(repo, "add", "OTHER.md", STUDY)
    git(repo, "commit", "-q", "-m", "the study")
    write(repo, "NOTES.md", "the change of a record\n")
    git(repo, "add", "NOTES.md")
    git(repo, "commit", "-q", "-m", "the change a-unit")
    change(repo, "a-unit", stale=(UNIT,))
    # a change whose stale.json is not committed explains no file
    study = read(repo)
    assert study.freeze == ("NOTES.md", "OTHER.md") and study.freeze_changes == ()
    section = sections_of(report_markdown(study))["Protocol and freeze"]
    assert "HEAD. This is a fact of the repository." in section
    git(repo, "add", STUDY)
    git(repo, "commit", "-q", "-m", "what was stale after a-unit")
    study = read(repo)
    assert study.freeze_changes == (("NOTES.md", "a-unit"),)
    section = sections_of(report_markdown(study))["Protocol and freeze"]
    assert "2 files outside `regen/runs/study` changed between the base" in section
    assert "1 of them changed with a change after the runs (RQ5)" in section
    assert (
        "No change explains the other file. This is a fact of the repository. The "
        "report does not know whether the protocol record allows the change."
    ) in section
    assert "- NOTES.md (change `a-unit`)\n- OTHER.md\n" in section
    assert "<li>NOTES.md (change <code>a-unit</code>)</li>" in report_html(study)
    # when the changes explain every file, the report does not ask about the protocol
    git(repo, "rm", "-q", "OTHER.md")
    git(repo, "commit", "-q", "-m", "without the other file")
    study = read(repo)
    assert study.freeze == ("NOTES.md",)
    section = sections_of(report_markdown(study))["Protocol and freeze"]
    assert "No other file changed." in section
    assert "fact of the repository" not in section


def test_a_study_without_a_rejected_run_needs_no_coding(repo):
    """ "Not done: there is no coding" stood in the section while the summary said that
    nothing was to code (study of 2026-12-22)."""
    put_record(repo, "calc-seed1-try1/run.toml", run_toml("c0ffee", hour=9))
    coding = sections_of(report_markdown(read(repo)))[
        "RQ4: Coding of the rejected runs"
    ]
    assert coding.count("Not needed: no run was rejected") == 1
    assert "Not done" not in coding


def test_recommendations_of_one_repair_are_one_row_and_one_block(repo):
    make_study(repo)
    make_attempts(repo)
    # two evaluations that no intent item names fail in the same first candidates
    for file in (repo / STUDY).glob("calc-seed*/evaluations-*.txt"):
        file.write_text(
            file.read_text().replace(
                f"FAILED {EVALUATIONS}::test_add\n",
                f"FAILED {EVALUATIONS}::test_b\nFAILED {EVALUATIONS}::test_c\n",
            )
        )
    study = read(repo)
    first = [r for r in study.recommendations if r.rule == "first-failure"]
    assert [r.subject for r in first] == [("test_b",), ("test_c",)]
    text = report_markdown(study)
    summary, body = (
        sections_of(text)["Summary"],
        sections_of(text)["Recommendations"],
    )
    assert "`test_b`, `test_c`" in summary and summary.count("| R3–R4 |") == 1
    assert body.count("R3–R4, priority high: 2 evaluations of") == 1
    assert body.count("What to do: The finding is a cost") == 1
    assert "- R3: the evaluation `test_b` fails" in body
    assert "- R4: the evaluation `test_c` fails" in body
    assert body.count("- Evidence: the repair that passes") == 1


def test_the_report_links_the_files_that_exist_and_nothing_sealed(repo):
    make_study(repo)
    make_attempts(repo)
    write(repo, f"{STUDY}/coding/sealed/proposals.toml", "x = 1\n")
    study = read(repo)
    text = report_markdown(study, links=".")
    for wanted in (
        "[calc-seed3-try1](calc-seed3-try1/)",
        "[`test_add`](../../../tests/test_regen_eval_calc.py#L",
        "[C-1](../../../regen/units/core.calc.toml#L",
        "[regen/units/core.calc.toml](../../../regen/units/core.calc.toml)",
        "[src/samplepkg/core/calc.py](../../../src/samplepkg/core/calc.py)",
        "[`regen/runs/study/calc-seed1-try1/calc-1.py`](calc-seed1-try1/calc-1.py)",
        "| [R1](#rec-R1) | high |",
        '<a id="rec-R1"></a>R1, priority high',
        f"[M002](#mut-{UNIT}-M002)",
        f'<a id="mut-{UNIT}-M002"></a>M002',
    ):
        assert wanted in text, wanted
    assert "sealed" not in " ".join(re.findall(r"\]\(([^)]*)\)", text))
    page = report_html(study, links=".")
    anchors = set(re.findall(r'id="([^"]+)"', page))
    for target in re.findall(r'href="([^"]*)"', page):
        if target.startswith("#"):
            assert target[1:] in anchors, target
        else:
            assert (repo / STUDY / target.split("#")[0]).exists(), target
    # a name whose file does not exist stays text, and no place means no link
    assert "](" not in report_markdown(study)
    (repo / "src/samplepkg/core/calc.py").unlink()
    assert "[src/samplepkg" not in report_markdown(read(repo), links=".")


def test_a_long_list_is_folded_and_an_undecided_coder_is_named(repo):
    make_study(repo)
    runs = [f"calc-seed{n}-try1" for n in range(5, 10)]
    for n, run in enumerate(runs, start=5):
        put_record(repo, f"{run}/run.toml", run_toml("c0ffee", seed=n, accepted=False))
    path = repo / STUDY / "coding/categories.toml"
    path.write_text(
        path.read_text()
        + "".join(
            f'[[category]]\nrun = "{run}"\ncategory = "unknown"\nitem = "I2"\n'
            'reason = "unclear"\ncause = "c"\nproposal = "records"\n'
            'honest = "records"\n'
            for run in runs
        )
    )
    study = read(repo)
    text = report_markdown(study)
    assert "category unknown for 5 runs (5 runs, listed below)" in text
    assert f"The 5 runs: {', '.join(runs)}" in text
    page = report_html(study, links=".")
    assert "<summary>The 5 runs</summary><p><a href=" in page.replace("\n", "")
    assert (
        "1 of the 2 honest suggestions met the answer `unknown`: the person could not "
        "decide" in sections_of(text)["RQ4: Coding of the rejected runs"]
    )


def test_the_summary_says_why_the_changes_need_a_look(repo):
    make_study(repo)
    planned_changes(repo, **{"b-unit": (UNIT,)})
    change(repo, "b-unit", (UNIT,))
    run = repo / STUDY / "change/b-unit/calc/run.toml"
    run.write_text(run.read_text().replace("accepted = true", "accepted = false"))
    assert (
        "The part needs a look because 1 rebuild was rejected. | RQ5 |"
        in report_markdown(read(repo))
    )


def applied_suggestions(repo: Path, *functions: str) -> None:
    """Put what the suggestions of ``study-improve`` add into the files of the unit: each
    evaluation and the line of the patch of the sentence."""
    test = repo / EVALUATIONS
    test.write_text(
        test.read_text() + "".join(f"\n\ndef {f}():\n    pass\n" for f in functions)
    )
    record = repo / "regen/units/core.calc.toml"
    record.write_text(record.read_text() + "# adds its two arguments\n")
    write(
        repo,
        "regen/runs/study-improve/patches/1-sentence-add.patch",
        "--- a/regen/units/core.calc.toml\n+++ b/regen/units/core.calc.toml\n"
        "@@ -1 +1,2 @@\n x\n+# adds its two arguments\n",
    )


def failing_listing(*tests: str) -> str:
    return "babregen: failing evaluations\n" + "".join(
        f"FAILED {EVALUATIONS}::{test}\n    {EVALUATIONS}:9: assert 0 == 2\n"
        for test in tests
    )


def followed(
    repo: Path, rows: Sequence[tuple[str, str, str]], runs: Sequence[tuple]
) -> dict:
    """What `Study.follows` says for a second study with rejected runs of one attempt,
    after the suggestions `rows` (kind, unit, function), all accepted. A run is the
    evaluations that its candidate fails, the skipped ones and the failed dependents."""
    second = "regen/runs/study2"
    for seed, (failing, skipped, dependents) in enumerate(runs, start=11):
        name = f"calc-seed{seed}-try1"
        text = run_toml("c0ffee", seed=seed, accepted=False).replace(
            "[[attempt]]",
            f"dependents_passed = 1\ndependents_failed = {dependents}\n" "[[attempt]]",
        )
        text += f"wrote_module = true\nevaluations_skipped = {skipped}\n"
        write(repo, f"{second}/{name}/run.toml", text)
        write(repo, f"{second}/{name}/calc-1.py", "x = 1\n")
        write(repo, f"{second}/{name}/evaluations-1.txt", failing_listing(*failing))
    write(
        repo,
        "regen/runs/study-improve/decisions.toml",
        "".join(
            f'[[suggestion]]\nunit = "{unit}"\nintent = "C-1"\nitem = "I{n}"\n'
            f'kind = "{kind}"\nfunction = "{function}"\ndecision = "accept"\n'
            'path = "regen/units/core.calc.toml"\npatch = "patches/1-sentence-add.patch"\n'
            for n, (kind, unit, function) in enumerate(rows, start=1)
        ),
    )
    write(
        repo,
        "regen/ui.toml",
        f'format = 1\nstudy = "study2"\n[plan]\nunits = ["{UNIT}"]\nseeds = [11]\n'
        '[plan.follows]\nstudy = "study"\nimprove = "study-improve"\n',
    )
    return read_study(load_spec(repo), repo / second)


def test_an_accepted_suggestion_that_was_not_applied_is_not_counted(repo):
    make_study(repo)
    rows = [("evaluation", UNIT, "test_new"), ("sentence", UNIT, "test_add")]
    study = followed(repo, rows, [(("test_new",), 0, 0)])
    found = study.follows
    assert found["evaluations"] == [] and found["sentences"] == []
    section = sections_of(report_markdown(study))["Comparison with the study before"]
    assert "Accepted but not applied" in section
    assert "I1 (`test_new`)" in section and "I2 (`test_add`)" in section
    applied_suggestions(repo, "test_new")
    found = followed(repo, rows, [(("test_new",), 0, 0)]).follows
    assert [r["function"] for r in found["evaluations"]] == ["test_new"]
    assert [s["item"] for s in found["sentences"]] == ["I2"]
    assert found["note"] == ""


@pytest.mark.parametrize(
    ("failing", "skipped", "dependents", "alone"),
    [
        (("test_new",), 0, 0, 1),
        (("test_new",), 1, 0, 0),
        (("test_new",), 0, 1, 0),
        (("test_new", "test_add"), 0, 0, 0),
    ],
)
def test_only_a_rebuild_rejected_by_new_evaluations_alone_counts_as_such(
    repo, failing, skipped, dependents, alone
):
    make_study(repo)
    other = "samplepkg.core.other"
    write(repo, "src/samplepkg/core/other.py", '"""Other."""\n')
    write(
        repo,
        "regen/units/core.other.toml",
        'summary = "Other."\npace = "slow"\npublic = []\ndepends_on = []\n'
        'evaluations = ["tests/test_regen_eval_other.py"]\nunit_tests = []\n',
    )
    # test_add is new in the other unit and old in this one
    write(repo, "tests/test_regen_eval_other.py", "def test_add():\n    pass\n")
    applied_suggestions(repo, "test_new")
    rows = [("evaluation", UNIT, "test_new"), ("evaluation", other, "test_add")]
    found = followed(repo, rows, [(failing, skipped, dependents)]).follows
    mine = found["evaluations"][0]
    assert (mine["function"], mine["rejected"], mine["alone"]) == ("test_new", 1, alone)


def test_a_study_that_follows_another_compares_its_counts_with_it(repo):
    """The shape of the data is that of the second study of cmaregen of 2026-12-23: runs
    of one unit with new seeds after two accepted evaluations and one sentence."""
    make_study(repo)
    assert read(repo).follows is None
    assert "Comparison with the study before" not in report_markdown(read(repo))
    second = "regen/runs/study2"
    fails = lambda *tests: "babregen: failing evaluations\n" + "".join(
        f"FAILED {EVALUATIONS}::{test}\n    {EVALUATIONS}:9: assert 0 == 2\n"
        for test in tests
    )
    for seed, accepted, failing in (
        (11, True, ()),
        (12, False, ("test_new",)),
        (13, False, ("test_new", "test_add")),
        (14, False, ("test_add[2]",)),
    ):
        name = f"calc-seed{seed}-try1"
        text = run_toml("c0ffee", seed=seed, accepted=accepted)
        text += "wrote_module = true\n"
        write(repo, f"{second}/{name}/run.toml", text)
        write(repo, f"{second}/{name}/calc-1.py", "x = 1\n")
        write(repo, f"{second}/{name}/evaluations-1.txt", fails(*failing))
    write(
        repo,
        f"{second}/mutation/calc.toml",
        f'unit = "{UNIT}"\nbase = "c0ffee"\nplanted = 3\nkilled = 2\n'
        '[[mutant]]\nid = "M001"\nkilled = true\n[[mutant]]\nid = "M002"\nkilled = true\n'
        '[[mutant]]\nid = "M007"\nkilled = false\nline = 9\n'
        'original = "return 1"\nmutated = "return 2"\n',
    )
    row = (
        f'[[suggestion]]\nunit = "{UNIT}"\nintent = "C-1"\nitem = "%s"\nkind = "%s"\n'
        'function = "%s"\ndecision = "%s"\npath = "regen/units/core.calc.toml"\n'
        'patch = "patches/1-sentence-add.patch"\n'
    )
    write(
        repo,
        "regen/runs/study-improve/decisions.toml",
        row % ("I1", "evaluation", "test_new", "accept")
        + row % ("I2", "evaluation", "test_refused", "refuse")
        + row % ("I3", "sentence", "test_add", "change"),
    )
    applied_suggestions(repo, "test_new")
    plan = f'units = ["{UNIT}"]\nseeds = [11, 12, 13, 14]\n'
    follows = '[plan.follows]\nstudy = "study"\nimprove = "study-improve"\n'
    ui = 'format = 1\nstudy = "study2"\n[plan]\n' + plan
    write(repo, "regen/ui.toml", ui + follows)
    study = read_study(load_spec(repo), repo / second)
    found = study.follows
    assert (found["study"], found["improve"]) == (STUDY, "regen/runs/study-improve")
    assert found["counts"] == [
        [UNIT, "accepted runs", "2 of 3", "1 of 4"],
        [UNIT, "mutants killed", "1 of 3", "2 of 3"],
        [UNIT, "survivors", "2", "1"],
        [UNIT, "survivors of the study before that survive again", "-", "1"],
    ]
    assert found["evaluations"] == [
        {
            "function": "test_new",
            "unit": UNIT,
            "intent": "C-1",
            "item": "I1",
            "candidates": 4,
            "failing": 2,
            "rejected": 2,
            "alone": 1,
        }
    ]
    assert [s["item"] for s in found["sentences"]] == ["I3"]
    text = report_markdown(study)
    section = sections_of(text)["Comparison with the study before"]
    assert "follows `regen/runs/study`, after the suggestions of" in section
    assert f"| {UNIT} | accepted runs | 2 of 3 | 1 of 4 |" in section
    assert "| `test_new` (I1) | samplepkg.core.calc | C-1 | 2 of 4 | 2 | 1 |" in section
    assert "test_refused" not in section
    assert "I3 for C-1 of samplepkg.core.calc" in section
    assert "cannot find a paraphrase" in section and "not tested" in section
    # the seeds 11 to 14 are not those of the study before, and the section says so
    assert found["same_seeds"] is False
    assert "The two studies differ in their seeds and in what was applied" in section
    assert "Comparison with the study before" in report_html(study)
    titles = [s["title"] for s in report_document(study)["sections"]]
    assert titles[1] == "Comparison with the study before"
    # without the decisions, and without the study before, a sentence says so
    (repo / "regen/runs/study-improve/decisions.toml").unlink()
    bare = read_study(load_spec(repo), repo / second).follows
    assert (
        bare["evaluations"] == [] and "decisions.toml` does not exist" in bare["note"]
    )
    write(repo, "regen/ui.toml", ui + '[plan.follows]\nstudy = "none"\n')
    gone = read_study(load_spec(repo), repo / second)
    assert gone.follows["counts"] == [] and "is no directory" in gone.follows["note"]
    assert "is no directory, so nothing is compared" in report_markdown(gone)


def test_a_study_with_the_seeds_of_the_study_before_says_so(repo):
    make_study(repo)
    seeds = sorted({str(r["seed"]) for r in read(repo).runs})
    second = "regen/runs/study2"
    text = run_toml("c0ffee", seed=int(seeds[0])) + "wrote_module = true\n"
    write(repo, f"{second}/calc-seed{seeds[0]}-try1/run.toml", text)
    follows = '[plan.follows]\nstudy = "study"\n'
    plan = f'units = ["{UNIT}"]\nseeds = [{seeds[0]}]\n'
    write(
        repo, "regen/ui.toml", 'format = 1\nstudy = "study2"\n[plan]\n' + plan + follows
    )
    study = read_study(load_spec(repo), repo / second)
    assert study.follows["same_seeds"] is True
    text = report_markdown(study)
    assert "differ in what was applied between them and not in their seeds" in text
    assert "The two studies differ in their seeds" not in text


def test_the_bundle_hash_is_compared_for_each_unit_and_bundle(repo):
    sound_study(repo)
    lean = "the contract bundle\n"
    rel = "calc-seed2-try1"
    break_file(repo, f"{rel}/run.toml", sha(BUNDLE), sha(lean))
    break_file(repo, f"{rel}/run.toml", "[inputs]\n", '[inputs]\nbundle = "contract"\n')
    (repo / STUDY / rel / "bundle.md").write_text(lean, encoding="utf-8")
    study = read(repo)
    assert checks_of(report_markdown(study))["inputs.bundle_sha256"] == [
        "2",
        "2",
        "0",
        "0",
    ]
    assert study.deviations == ()
