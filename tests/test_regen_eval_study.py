# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of the unit babregen.study (regen/units/study.toml)."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

import pytest
from conftest import edit, git, write

from babregen import load_spec
from babregen._tools import ConfigurationError
from babregen.study import (
    model_summary,
    read_study,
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
) -> str:
    lines = ['unit = "calc"', f'protocol = "{protocol}"']
    if protocol != "score":
        lines.append(f'protocol_record = "{record}"')
    lines += [
        'babregen_version = "0.6.0"',
        'started = "2026-01-01T10:00:00Z"',
        'finished = "2026-01-01T10:01:00Z"',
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


def make_study(root: Path, base: str = "c0ffee") -> Path:
    """A finished study of the sample unit: 2 controls, 3 mutants, a canary, 4 runs."""
    put = lambda rel, text: write(root, f"{STUDY}/{rel}", text)
    put("controls/calc-positive/run.toml", run_toml(base, protocol="score"))
    put(
        "controls/calc-negative/run.toml",
        run_toml(base, protocol="score", accepted=False),
    )
    put(
        "controls/calc_other/run.toml", run_toml(base, protocol="score", accepted=False)
    )
    put(
        "mutation/calc.toml",
        f'unit = "{UNIT}"\nbase = "{base}"\ndirty = false\nplanted = 3\nkilled = 1\n'
        'evaluations = ["tests/test_regen_eval_calc.py"]\n'
        '[[mutant]]\nid = "M001"\nkilled = true\n'
        '[[mutant]]\nid = "M002"\nkilled = false\n'
        '[[mutant]]\nid = "M003"\nkilled = false\n',
    )
    put("canary/run.toml", run_toml(base, protocol="canary"))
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
        put(f"rescore/{name}/run.toml", run_toml(base, protocol="score", sha=sha))
    put(
        "rescore/calc-seed3-try1/run.toml",
        run_toml(base, protocol="score", accepted=False, sha="a3"),
    )
    put(
        "gate/verdicts.toml",
        f'[[verdict]]\nunit = "{UNIT}"\nid = "M002"\nverdict = "gap"\n'
        f'[[verdict]]\nunit = "{UNIT}"\nid = "M003"\nverdict = "equivalent"\n',
    )
    put(
        "coding/answers-final.toml",
        '[[run]]\nname = "calc-seed3-try1"\ncategory = "missing knowledge"\n'
        'confidence = "high"\n',
    )
    return root / STUDY


def read(root: Path):
    return read_study(load_spec(root), root / STUDY)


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
        ("calc-seed3-try1", UNIT, "missing knowledge")
    ]
    assert study.deviations == ()


def test_a_missing_part_is_not_done_and_the_step_that_is_left_is_recommended(repo):
    study_dir = repo / STUDY
    study_dir.mkdir(parents=True)
    empty = read(repo)
    assert (empty.gate, empty.coding) == ("not done", "not done")
    assert empty.runs == empty.controls == empty.mutation == ()
    assert empty.deviations == () and empty.recommendations == ()
    text = report_markdown(empty)
    assert text.count("Not done:") == 5  # controls, mutation, runs, gate, coding

    make_study(repo)
    for rel in ("gate/verdicts.toml", "coding/answers-final.toml"):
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
        f"babregen gate start {STUDY}/gate",
        f"babregen coding start {STUDY}/coding RUN...",
    ]


def test_a_recommendation_names_its_finding_and_the_files_of_the_unit(repo):
    make_study(repo)
    study = read(repo)
    assert [(r.place, r.where) for r in study.recommendations] == [
        ("specification", "regen/units/core.calc.toml, tests/test_regen_eval_calc.py"),
        ("specification", "regen/units/core.calc.toml, tests/test_regen_eval_calc.py"),
    ]
    gap, missing = study.recommendations
    assert gap.finding.startswith(f"verdict gap for 1 mutants of {UNIT} (M002)")
    assert "add a durable evaluation" in gap.action
    assert missing.finding.startswith(
        f"category missing knowledge for 1 rejected runs of {UNIT} (calc-seed3-try1)"
    )
    assert "add the intent item" in missing.action
    # equivalent and output ask for nothing; a generator error points at the generator
    edit(repo, f"{STUDY}/gate/verdicts.toml", '"gap"', '"output"')
    edit(
        repo,
        f"{STUDY}/coding/answers-final.toml",
        "missing knowledge",
        "generator error",
    )
    (only,) = read(repo).recommendations
    assert only.place == "generator" and "protocol record" in only.where
    edit(repo, f"{STUDY}/coding/answers-final.toml", "generator error", "harness error")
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
        'sha256 = "a2"',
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
    (repo / STUDY / "coding" / "answers-final.toml").write_text("")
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


def test_the_report_is_deterministic_and_holds_every_section_and_number(repo):
    make_study(repo)
    study = read(repo)
    text = report_markdown(study)
    assert text == report_markdown(read(repo)) and text.endswith(".\n")
    assert [line[3:] for line in text.splitlines() if line.startswith("## ")] == [
        "Protocol and freeze",
        "Controls",
        "Mutation analysis",
        "Runs and reproduction",
        "Gate on the surviving mutants",
        "Coding of the rejected runs",
        "Deviations",
        "Recommendations",
        "Limits",
    ]
    assert str(repo) not in text and not re.search(r"20\d\d-\d\d-\d\dT(?!10:0)", text)
    for wanted in (
        f"| {UNIT} | 3 | 1 | 2 | 33.3% | M002, M003 |",
        f"| {UNIT} | 4 | 2 | 1 | 1 | 2 of 3 |",
        "| all | 4 | 2 | 1 | 1 | 2 of 3 |",
        "| calc-positive | samplepkg.core.calc | accepted | accepted | yes |",
        "| calc_other | samplepkg.core.calc | no expectation in the name | rejected | - |",
        "3 reproduced, 0 differ, 0 not scored again",
        f"| {UNIT} | 1 | 0 | 1 |",
        "| calc-seed3-try1 | samplepkg.core.calc | missing knowledge | high |",
        "The rules of this report found no deviation in the files.",
        "The study has 3 completed runs of 1 units with 1 generator.",
    ):
        assert wanted in text
    assert "![" not in text
    with_figures = report_markdown(study, "figures")
    assert with_figures.count("](figures/") == 5
    assert (
        "![Mutants of each unit, killed and surviving.](figures/mutation.svg)"
        in with_figures
    )


def test_the_charts_count_what_the_tables_count(repo):
    make_study(repo)
    charts = study_charts(read(repo))
    assert list(charts) == ["runs", "attempts", "mutation", "verdicts", "categories"]
    values = lambda name: {s.name: s.values for s in charts[name].series}
    assert charts["runs"].categories == ("calc",)
    assert values("runs") == {
        "accepted": (2,),
        "rejected": (1,),
        "aborted or without a module": (1,),
    }
    assert charts["attempts"].categories == ("1", "2", "3")
    assert values("attempts") == {"accepted": (1, 1, 0), "rejected": (0, 0, 1)}
    assert values("mutation") == {"killed": (1,), "survived": (2,)}
    assert charts["verdicts"].categories == ("gap", "output", "equivalent")
    assert values("verdicts") == {"calc": (1, 0, 1)}
    assert charts["categories"].categories[0] == "missing knowledge"
    assert values("categories") == {"calc": (1, 0, 0, 0, 0)}


def test_the_page_is_one_file_that_loads_nothing(repo):
    make_study(repo)
    study = read(repo)
    page = report_html(study)
    assert page.startswith("<!DOCTYPE html>") and page == report_html(study)
    assert page.count("<svg") == 5 and page.count("<figcaption>") == 5
    assert not re.search(r"<script|<link|<img|src=|@import|url\(", page)
    assert 'href="' not in page
    assert page.count("<h2>") == 9 and "<code>regen/runs/study</code>" in page
    assert "<td>2 of 3</td>" in page
    edit(repo, f"{STUDY}/calc-seed1-try1/run.toml", '"local/model"', '"a<b>&c"')
    assert "a&lt;b&gt;&amp;c" in report_html(read(repo))


def test_a_model_summary_is_marked_and_its_unknown_numbers_are_listed(repo):
    make_study(repo)
    study = read(repo)
    report = report_markdown(study)
    written = (
        "\nOf 4 runs 2 were accepted, that is 50%. Mutant M002 is a gap.\n\n"
        "The score is 33.3% and 1,5 times the bound of 7.\n"
    )
    summary = model_summary(report, written, "local/proposer", 3)
    assert summary.report_sha256 == hashlib.sha256(report.encode()).hexdigest()
    assert summary.text == written.strip()
    assert summary.unknown_numbers == ("50", "1,5", "7")  # 4, 2, 33.3 are in the report
    text = report_markdown(study, None, summary)
    assert text.startswith(report)  # the deterministic report is unchanged above
    tail = text[len(report) :]
    assert tail.startswith("\n## Summary written by a model\n")
    assert "`local/proposer` (seed 3)" in tail and summary.report_sha256 in tail
    assert "It is not part of the deterministic report and it may be wrong" in tail
    assert "do not occur in the report: 50, 1,5, 7." in tail
    page = report_html(study, summary)
    assert page.count("<h2>") == 10 and '<div class="model">' in page
    assert "do not occur in the report: 50, 1,5, 7." in page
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
