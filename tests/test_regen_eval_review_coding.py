# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of the coding steps (`babregen.review.coding`).

They run on a copy of the fixture run ``fibonacci-score-binet`` in a temporary git
repository. Every datum is a fixture; the rater is ``fixture-rater``.
"""

from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path

import pytest
from coding_project import (
    EVAL_FILE,
    RUN_NAME,
    Project,
    answers,
    make_project,
    valid_proposal,
    valid_second,
    write_proposal,
)
from conftest import edit, git, write
from review_data import T0, T2

from babregen import __version__
from babregen._tools import ConfigurationError
from babregen.judge import sha256
from babregen.review import _briefs_coding, _engine, coding, dump, load, vocab

pytestmark = pytest.mark.regen

SECRET = "The records demand a TypeError for a float or a bool index."


@pytest.fixture
def project(tmp_path) -> Project:
    return make_project(tmp_path)


@pytest.fixture
def started(project) -> Project:
    coding.start(project.root, project.coding, [project.run])
    return project


def problems_of(project: Project, run: str | None = None) -> list[str]:
    return [p.format() for p in coding.check(project.root, project.coding, run)]


def line_of_header(path: Path, header: str, index: int = 0) -> int:
    found = [n for n, t in enumerate(path.read_text().splitlines(), 1) if t == header]
    return found[index]


def data_of(page: str) -> dict:
    match = re.search(r'<script type="application/json" id="data">(.*?)</script>', page)
    assert match
    return json.loads(match.group(1))


def visible(page: str) -> str:
    page = re.sub(r"<script\b.*?</script>", "", page, flags=re.DOTALL)
    return re.sub(r"<style>.*?</style>", "", page, flags=re.DOTALL)


def rewrite(project: Project, **changes) -> Path:
    data = valid_proposal(project)
    data.update(changes)
    return write_proposal(project, data)


def edited_quote(project: Project, group: int, number: int, **changes) -> Path:
    data = valid_proposal(project)
    data["group"][group]["quote"][number].update(changes)
    return write_proposal(project, data)


# --- start -----------------------------------------------------------------------


def test_start_writes_the_manifest_the_briefs_and_an_empty_proposals_directory(project):
    written = coding.start(project.root, project.coding, [project.run])
    rel = "regen/runs/study/coding"
    assert written == [f"{rel}/coding.toml", f"{rel}/BRIEF.md", f"{rel}/BRIEF-CHECK.md"]
    manifest = load(project.coding / "coding.toml", "coding")
    assert manifest["vocabulary"] == "coding/1"
    (table,) = manifest["run"]
    assert table["name"] == RUN_NAME
    assert table["path"] == f"regen/runs/study/{RUN_NAME}"
    assert table["protocol"] == "score" and table["unit"] == "fibonacci"
    assert table["base"] == project.base and table["final_attempt"] == 1
    assert table["has_report"] is False
    assert table["run_sha256"] == sha256(project.run / "run.toml")
    assert (project.coding / "proposals").is_dir()
    assert list((project.coding / "proposals").iterdir()) == []


def test_the_briefs_name_the_directory_the_commands_and_the_definitions_only(started):
    brief = (started.coding / "BRIEF.md").read_text()
    second = (started.coding / "BRIEF-CHECK.md").read_text()
    rel = "regen/runs/study/coding"
    assert f"`{rel}/proposals/<run>.toml`" in brief
    assert f"babregen coding check {rel} <run>" in brief and "<DIR>" not in brief
    assert f"`{rel}/proposals/<run>.check.toml`" in second
    assert "<DIR>" not in second and "<CODEBOOK>" not in second
    for text in (brief, second):
        for term in vocab.CATEGORIES:
            assert f"- {term.name}: {term.definition}" in text
        assert text.startswith("# Brief")
    assert "format = 1" in brief and "format = 1" in second
    assert "at least 20 characters" in brief and "`tests/` or\n`src/`" in brief
    assert brief == _briefs_coding.brief_text(rel)


def test_the_briefs_name_no_study_no_version_and_no_path_of_one():
    for text in (
        _briefs_coding.brief_text("regen/runs/x/coding"),
        _briefs_coding.brief_check_text("regen/runs/x/coding"),
        _briefs_coding.codebook_text(),
    ):
        lowered = text.lower()
        for word in (
            "spotregen",
            "mathregen",
            "v0.1",
            "0.1.0",
            "version 2",
            "study",
            "local/",
        ):
            assert word not in lowered, word


@pytest.mark.parametrize(
    ("edits", "message"),
    [
        (('status = "completed"', 'status = "aborted"'), "was aborted"),
        (('protocol = "score"', 'protocol = "canary"'), "is a canary"),
        (("accepted = false", "accepted = true"), "was accepted"),
        (("accepted = false\n", ""), "has no verdict"),
    ],
)
def test_start_refuses_a_run_that_is_not_a_rejected_run(project, edits, message):
    old, new = edits
    edit(project.root, f"regen/runs/study/{RUN_NAME}/run.toml", old, new)
    with pytest.raises(ConfigurationError, match=message):
        coding.start(project.root, project.coding, [project.run])
    assert not project.coding.exists()


def test_start_refuses_a_directory_that_is_not_empty_or_not_below_runs(
    project, tmp_path
):
    project.coding.mkdir(parents=True)
    (project.coding / "x.txt").write_text("x")
    with pytest.raises(ConfigurationError, match="is not empty"):
        coding.start(project.root, project.coding, [project.run])
    with pytest.raises(ConfigurationError, match="below regen/runs"):
        coding.start(project.root, project.root / "elsewhere", [project.run])
    with pytest.raises(ConfigurationError, match="below regen/runs"):
        coding.start(project.root, project.root / "regen" / "runs", [project.run])
    outside = tmp_path / "outside-run"
    outside.mkdir()
    (outside / "run.toml").write_text((project.run / "run.toml").read_text())
    with pytest.raises(ConfigurationError, match="must lie below regen/runs"):
        coding.start(project.root, project.root / "regen/runs/new", [outside])


def test_start_refuses_a_directory_that_holds_or_lies_in_a_run(project):
    with pytest.raises(ConfigurationError, match="lies in a run directory"):
        coding.start(project.root, project.run / "coding", [project.run])
    nested = project.root / "regen/runs/study/holder"
    (nested / "inner").mkdir(parents=True)
    (nested / "inner" / "run.toml").write_text("x")
    with pytest.raises(ConfigurationError, match="holds a run.toml"):
        coding.start(project.root, nested, [project.run])


def test_start_refuses_a_run_twice_and_a_missing_run_and_no_run(project):
    with pytest.raises(ConfigurationError, match="given twice"):
        coding.start(project.root, project.coding, [project.run, project.run])
    with pytest.raises(ConfigurationError, match="no run.toml"):
        coding.start(project.root, project.coding, [project.run.parent / "nope"])
    with pytest.raises(ConfigurationError, match="at least one run"):
        coding.start(project.root, project.coding, [])


def test_start_keeps_the_order_of_the_runs_and_records_a_report(project):
    other = project.copy_run("second-run")
    (other / "report.md").write_text("The cause is the float formula.\n")
    coding.start(project.root, project.coding, [other, project.run])
    runs = load(project.coding / "coding.toml", "coding")["run"]
    assert [r["name"] for r in runs] == ["second-run", RUN_NAME]
    assert [r["has_report"] for r in runs] == [True, False]


def test_a_run_that_wrote_no_module_has_no_final_attempt_in_the_manifest(project):
    record = (project.run / "run.toml").read_text()
    head = record.split("[final]")[0]
    (project.run / "run.toml").write_text(
        head
        + '[[attempt]]\nn = 1\nwrote_module = false\ncandidate_class = "no_module"\n'
    )
    coding.start(project.root, project.coding, [project.run])
    (table,) = load(project.coding / "coding.toml", "coding")["run"]
    assert "final_attempt" not in table


# --- check: a proposal against the files -----------------------------------------


def test_a_valid_proposal_and_its_second_check_pass(started):
    path = write_proposal(started)
    assert problems_of(started) == []
    second = valid_second(started, sha256(path))
    (started.coding / "proposals" / f"{RUN_NAME}.check.toml").write_text(
        dump("proposal-check", second)
    )
    assert problems_of(started) == []
    assert problems_of(started, RUN_NAME) == []


def test_a_started_coding_without_proposals_has_no_problem(started):
    assert problems_of(started) == []


def test_a_quote_that_does_not_match_fails_at_the_line_of_its_table(started):
    path = edited_quote(started, 0, 1, text="- convention: arguments are floats")
    found = problems_of(started)
    assert len(found) == 1
    expected = line_of_header(path, "[[group.quote]]", 1)  # group 1, its second quote
    prefix = f"regen/runs/study/coding/proposals/{RUN_NAME}.toml:{expected}: "
    assert found[0].startswith(prefix + "group 1, quote 2: bundle.md:17 reads")


def test_a_wrong_line_number_fails_and_a_blank_or_zero_line_is_refused(started):
    path = edited_quote(started, 0, 1, line=18)
    assert "bundle.md:18 reads" in problems_of(started)[0]
    edited_quote(started, 0, 1, line=0)
    assert "lines count from 1" in problems_of(started)[0]
    path = edited_quote(started, 0, 1, text="BLANKME")
    path.write_text(path.read_text().replace('"BLANKME"', '"\\n"'))
    assert "quote[1].text: must not be only white space" in problems_of(started)[0]
    assert path.is_file()


def test_the_quote_rules_one_to_six_lines_and_an_excerpt_of_one_long_line(started):
    bundle = (started.run / "bundle.md").read_text().splitlines()
    row = started.line_of("bundle.md", "refuse everything else")
    long_line = bundle[row - 1]
    part = long_line[long_line.index("refuse everything") :][:25]
    assert len(part) >= 20
    edited_quote(started, 1, 0, text=part)
    assert problems_of(started) == []
    edited_quote(started, 1, 0, text=part[:19])
    assert "reads" in problems_of(started)[0]
    two = "\n".join(bundle[16:18])
    edited_quote(started, 0, 1, line=17, text=two)
    assert problems_of(started) == []
    edited_quote(started, 0, 1, line=17, text="\n".join(bundle[16:24]))
    assert "a quote has 1 to 6 lines, this one 8" in problems_of(started)[0]


ODD = "one\x0ctwo\u2028still two\x85and two\nthree has more than twenty characters\r\nfour\n"


def test_lines_are_counted_as_grep_counts_them_in_the_checker_and_on_the_page(started):
    (started.run / "unit_tests.txt").write_text(ODD, encoding="utf-8", newline="")
    (started.run / "extra.md").write_text(ODD, encoding="utf-8", newline="")
    quote = {
        "file": "extra.md",
        "line": 2,
        "text": "three has more than twenty characters",
    }
    edited_quote(started, 0, 1, **quote)
    assert problems_of(started) == []
    edited_quote(started, 0, 1, **{**quote, "line": 3})
    assert "extra.md:3 reads ['four']" in problems_of(started)[0]
    edited_quote(started, 0, 1, **quote)
    page = coding.page(started.root, started.coding)[0].read_text()
    assert "unit_tests.txt (3 lines)" in page
    assert "<pre>1  one\x0ctwo\u2028still two\x85and two\n2  three has" in page


def test_a_quote_names_a_file_of_the_run_and_nothing_outside_it(started):
    for name in ("nope.md", "../coding.toml", "/etc/hosts", "sub\\x.md"):
        edited_quote(started, 0, 1, file=name)
        assert f"no file {name}" in problems_of(started)[0]


def test_a_test_file_is_read_at_the_base_commit_not_from_the_working_tree(started):
    assert (
        problems_of(started) == []
    )  # group 1, quote 4 is line 22 of the evaluation file
    write(started.root, EVAL_FILE, "# the working tree has other text\n" * 30)
    assert problems_of(started) == []
    edited_quote(started, 0, 3, text="# the working tree has other text")
    found = problems_of(started)
    assert len(found) == 1 and "group 1, quote 4" in found[0] and EVAL_FILE in found[0]
    git(started.root, "checkout", "-q", "--", EVAL_FILE)


def test_a_file_that_is_not_at_the_base_commit_is_a_problem(started):
    write(started.root, "tests/new_after_base.py", "def test_x():\n    assert True\n")
    edited_quote(
        started, 0, 3, file="tests/new_after_base.py", line=1, text="def test_x():"
    )
    found = problems_of(started)
    assert (
        f"no file tests/new_after_base.py at the base commit {started.base[:12]}"
        in found[0]
    )


def test_a_source_file_is_pinned_too(started):
    write(started.root, "src/samplepkg/extra.py", "VALUE = 1\n")
    git(started.root, "add", ".")
    git(started.root, "commit", "-q", "-m", "later")
    edited_quote(started, 0, 3, file="src/samplepkg/extra.py", line=1, text="VALUE = 1")
    assert "at the base commit" in problems_of(started)[0]


def test_the_numbers_of_a_proposal_must_hold(started):
    rewrite(started, evaluations_failed=4)
    assert "run.toml says 5/10" in problems_of(started)[0]
    rewrite(started, evaluations_total=11)
    assert "4/11" not in problems_of(started)[0] and "5/11" in problems_of(started)[0]
    rewrite(started, final_attempt=2)
    assert "final_attempt is 2, run.toml says 1" in problems_of(started)[0]
    rewrite(started, run="another")
    assert "the run is 'fibonacci-score-binet'" in problems_of(started)[0]


def test_the_dominant_group_is_the_largest_and_has_the_category_of_the_run(started):
    rewrite(started, dominant_group=1)
    assert "not the one with the most evaluations" in problems_of(started)[0]
    rewrite(started, dominant_group=3)
    assert "not the number of a group" in problems_of(started)[0]
    rewrite(started, category="missing knowledge")
    assert "not that of its dominant group" in problems_of(started)[0]


def test_groups_need_their_roles_counts_and_distinct_evaluations(started):
    data = valid_proposal(started)
    data["group"][1]["quote"] = [
        q for q in data["group"][1]["quote"] if q["role"] != "rebuild"
    ]
    write_proposal(started, data)
    assert (
        "needs a quote of role score and one of role rebuild" in problems_of(started)[0]
    )
    data = valid_proposal(started)
    data["group"][1]["quote"] = [
        q for q in data["group"][1]["quote"] if q["role"] != "records"
    ]
    write_proposal(started, data)
    assert "needs a records quote or records_searched" in problems_of(started)[0]
    data["group"][1]["records_searched"] = "type of the index"
    write_proposal(started, data)
    assert problems_of(started) == []
    data = valid_proposal(started)
    data["group"][0]["evaluations"] = 1
    write_proposal(started, data)
    assert "tests and evaluations differ in number" in problems_of(started)[0]
    data = valid_proposal(started)
    data["group"][0]["tests"] = data["group"][1]["tests"][:2]
    write_proposal(started, data)
    assert "distinct evaluations" in " ".join(problems_of(started))


def test_a_run_without_a_report_has_no_gap_report_in_its_proposal(started):
    rewrite(started, gap_report="no", gap_report_comment="It is silent.")
    assert "has no report.md" in problems_of(started)[0]


def test_a_report_added_after_the_start_is_noticed(started):
    (started.run / "report.md").write_text("A report.\n")
    assert "report.md was added or removed" in " ".join(problems_of(started))


def test_a_run_with_a_report_needs_the_answer_and_a_quote_of_the_report(project):
    (project.run / "report.md").write_text(
        "A line of the report that is long enough.\n"
    )
    coding.start(project.root, project.coding, [project.run])
    write_proposal(project)
    assert "missing key `gap_report`" in " ".join(problems_of(project))
    rewrite(project, gap_report="yes", gap_report_comment="It names it.")
    assert "needs a quote of report.md" in problems_of(project)[0]
    rewrite(project, gap_report="no", gap_report_comment="It is silent.")
    assert problems_of(project) == []
    data = valid_proposal(project)
    data.update(gap_report="partly", gap_report_comment="One part.")
    data["quote"] = [
        {
            "role": "gap report",
            "file": "report.md",
            "line": 1,
            "text": "A line of the report that is long enough.",
        }
    ]
    write_proposal(project, data)
    assert problems_of(project) == []
    data["quote"][0]["text"] = "A line of the report"  # exactly 20 characters
    write_proposal(project, data)
    assert problems_of(project) == []
    data["quote"][0]["text"] = "A line of the repor"
    write_proposal(project, data)
    assert "reads" in problems_of(project)[0]
    data["quote"][0].update(
        role="records", text="A line of the report that is long enough."
    )
    write_proposal(project, data)
    assert "has the role `gap report`" in problems_of(project)[0]


def test_a_proposal_that_fails_its_format_is_a_problem_of_the_content(started):
    path = started.coding / "proposals" / f"{RUN_NAME}.toml"
    path.write_text("run = 'x'\n")
    found = problems_of(started)
    assert len(found) == 1 and found[0].startswith(
        f"regen/runs/study/coding/proposals/{RUN_NAME}.toml:1: "
    )
    assert "no `format` key" in found[0]
    path.write_text(
        dump("proposal", valid_proposal(started)).replace("generator error", "bug", 1)
    )
    assert "'bug' is not one of" in problems_of(started)[0]


def test_a_second_check_must_name_the_hash_and_agree_with_its_category(started):
    path = write_proposal(started)
    second = started.coding / "proposals" / f"{RUN_NAME}.check.toml"
    data = valid_second(started, "0" * 64)
    second.write_text(dump("proposal-check", data))
    assert "not the hash of the proposal file" in problems_of(started)[0]
    data = valid_second(started, sha256(path))
    data["agrees"] = False
    second.write_text(dump("proposal-check", data))
    assert "agrees must be true exactly when" in problems_of(started)[0]
    data = valid_second(started, sha256(path), agrees=False)
    second.write_text(dump("proposal-check", data))
    assert problems_of(started) == []
    path.unlink()
    assert "a check without a proposal" in problems_of(started)[0]


def test_a_stray_file_in_proposals_is_reported_and_a_hidden_file_is_not(started):
    (started.coding / "proposals" / "other.toml").write_text("x = 1\n")
    (started.coding / "proposals" / ".gitkeep").write_text("")
    assert problems_of(started) == [
        "regen/runs/study/coding/proposals/other.toml:1: is not a proposal of a run"
    ]


def test_check_notices_a_run_that_changed_after_the_start(started):
    edit(
        started.root,
        f"regen/runs/study/{RUN_NAME}/run.toml",
        "rule = ",
        "# edited\nrule = ",
    )
    found = problems_of(started)
    assert found == [
        f"regen/runs/study/coding/coding.toml:6: {RUN_NAME}: run.toml changed since the start"
    ]


def test_check_needs_a_started_coding_and_a_known_run(project, started):
    with pytest.raises(ConfigurationError, match="no run named nope"):
        coding.check(started.root, started.coding, "nope")
    with pytest.raises(ConfigurationError, match="no coding.toml"):
        coding.check(project.root, project.root / "regen/runs/study/other")


# --- page ------------------------------------------------------------------------


def test_the_page_is_deterministic_offline_and_selects_nothing(started):
    write_proposal(started)
    first, problems = coding.page(started.root, started.coding)
    assert problems == [] and first == started.coding / "coding.html"
    text = first.read_text()
    first.unlink()
    coding.page(started.root, started.coding)
    assert first.read_text() == text
    assert not re.search(
        r"<(?:input|option)\b[^>]*\b(?:checked|selected)\b", visible(text)
    )
    assert not re.search(r"(?:src|href|action)=|url\(|@import", text)
    assert page.count("<script") == 2 if (page := text) else False
    assert str(started.root.resolve()) not in text and "/Users/" not in text
    assert not re.search(r"20\d\d-\d\d-\d\dT", text)


def test_the_proposal_is_in_the_data_block_and_not_in_the_visible_markup(started):
    write_proposal(started)
    path, _ = coding.page(started.root, started.coding)
    text = path.read_text()
    assert SECRET not in visible(text)
    assert "floats are inexact" not in visible(text)
    data = data_of(text)
    (item,) = data["items"]
    assert item["has_after"] and SECRET in item["after_html"]
    assert "No second agent checked" in item["after_html"]
    assert item["consts"]["proposal_sha256"] == sha256(
        started.coding / "proposals" / f"{RUN_NAME}.toml"
    )
    assert re.search(r'content="([0-9a-f]{64})"', text).group(1) == page_sha256_of(text)


def page_sha256_of(text: str) -> str:
    import hashlib

    match = re.search(r'<script type="application/json" id="data">(.*?)</script>', text)
    raw = (
        match.group(1)
        .replace("\\u003c", "<")
        .replace("\\u003e", ">")
        .replace("\\u0026", "&")
    )
    return hashlib.sha256(
        json.dumps(json.loads(raw), sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def test_the_page_shows_the_facts_so_that_no_other_file_needs_opening(started):
    path, _ = coding.page(started.root, started.coding)
    text = path.read_text()
    shown = visible(text)
    assert "5 of 10</strong> evaluations pass" in shown
    assert (
        "FAILED tests/test_regen_eval_fibonacci.py::test_a_large_value_is_an_exact_int"
        in shown
    )
    assert (
        "tests/test_regen_eval_fibonacci.py:26: assert 354224848179263111168" in shown
    )
    assert "Dependents: 2 passed, 0 failed" in shown
    assert (
        "bundle.md (all the generator saw) (" in shown
        and "fibonacci-1.py (the final rebuild)" in shown
    )
    assert (
        "evaluations-1.txt (" in shown and f"{EVAL_FILE} @ {started.base[:7]}" in shown
    )
    assert "<details>" in shown
    assert "354224848179261915075" in shown
    assert (
        " 22      assert fibonacci(100) == 354224848179261915075"
        in shown.replace("&#x27;", "'")
        or "22  " in shown
    )
    assert "float and bool" not in shown
    assert (
        "<code>bundle.md</code>" in shown
        and "`" not in shown.split("<h2>")[1].split("</div>")[0]
    )


def test_the_page_asks_the_gap_report_only_where_there_is_a_report(project):
    other = project.copy_run("with-report")
    (other / "report.md").write_text("A report that names the float formula.\n")
    coding.start(project.root, project.coding, [project.run, other])
    path, _ = coding.page(project.root, project.coding)
    text = path.read_text()
    sections = re.findall(
        r'<section class="item" id="(run-\d)">(.*?)</section>', text, re.DOTALL
    )
    assert len(sections) == 2
    assert "own_gap_report" not in sections[0][1] and "own_gap_report" in sections[1][1]
    assert "report.md (the gap report) (1 lines)" in sections[1][1]
    assert data_of(text)["items"][0]["consts"]["name"] == RUN_NAME


def test_a_run_without_a_proposal_has_no_reveal_step(project):
    other = project.copy_run("second-run")
    coding.start(project.root, project.coding, [project.run, other])
    write_proposal(project)
    path, problems = coding.page(project.root, project.coding)
    assert problems == []
    data = data_of(path.read_text())
    assert [i["has_after"] for i in data["items"]] == [True, False]
    assert data["items"][1]["consts"]["proposal_sha256"] == ""
    sections = re.findall(
        r'<section class="item" id="(run-\d)">(.*?)</section>',
        path.read_text(),
        re.DOTALL,
    )
    assert (
        'data-set="second"' in sections[0][1]
        and 'data-set="second"' not in sections[1][1]
    )


def test_the_page_is_not_written_if_a_proposal_fails(started):
    edited_quote(started, 0, 1, text="not in the file at all")
    target, problems = coding.page(started.root, started.coding)
    assert target is None and len(problems) == 1
    assert not (started.coding / "coding.html").exists()


def test_the_page_refuses_to_hold_the_absolute_path_of_the_project(started):
    (started.run / "bundle.md").write_text(f"see {started.root.resolve()}/x\n")
    # the hash of run.toml is unchanged; only a file that the page shows changed
    with pytest.raises(ConfigurationError, match="absolute path"):
        coding.page(started.root, started.coding)


def test_questions_follow_the_vocabularies_and_the_export_table_is_that_of_the_format(
    started,
):
    data = data_of(coding.page(started.root, started.coding)[0].read_text())
    from babregen.review.formats import FIELDS

    table = next(f for f in FIELDS["coding-answers"] if f.type == "table")
    assert [c["key"] for c in data["export"]["rows"]] == [f.key for f in table.items]
    first = [q["key"] for q in data["questions"]["first"]]
    assert first == [
        "own_category",
        "own_confidence",
        "own_gap_report",
        "own_reason",
        "note",
    ]
    second = data["questions"]["second"]
    assert [q["key"] for q in second] == [
        "final_category",
        "final_confidence",
        "final_reason",
    ]
    assert second[2]["required"] is False and second[2]["differs"] == [
        "final_category",
        "own_category",
    ]
    assert (
        data["steps"]["final"] is False
        and data["steps"]["revisions_key"] == "revisions"
    )


# --- intake ----------------------------------------------------------------------


def columns(line: str) -> list[str]:
    """The cells of a line of the summary table (columns are two or more spaces apart)."""
    return re.split(r"\s{2,}", line.strip())


def downloaded(project: Project, tmp_path: Path, data: dict) -> Path:
    path = tmp_path / "coding-download.toml"
    path.write_text(dump("coding-answers", data))
    return path


def page_hash(project: Project) -> str:
    path, problems = coding.page(project.root, project.coding)
    assert problems == [] and path is not None
    return re.search(
        r'name="page-sha256" content="([0-9a-f]{64})"', path.read_text()
    ).group(1)


def intake(project: Project, path: Path):
    return coding.intake(project.root, project.coding, path)


def test_another_version_checks_all_but_the_page_and_refuses_page_and_intake(
    started, tmp_path, monkeypatch
):
    proposal = write_proposal(started)
    file = downloaded(
        started, tmp_path, answers(started, page_hash(started), sha256(proposal))
    )
    assert intake(started, file)[0] == []
    # the wording of the page changed after the session was started: its hash is another
    monkeypatch.setattr(coding, "page_sha256", lambda spec: "0" * 64)
    assert any("page_sha256 is not that of the page" in p for p in problems_of(started))
    monkeypatch.setattr(_engine, "__version__", "9.9.9")
    notes: list[str] = []
    assert coding.check(started.root, started.coding, notes=notes) == []
    assert len(notes) == 1
    assert f"started with babregen {__version__}" in notes[0]
    assert "this is babregen 9.9.9" in notes[0]
    assert f"check with babregen {__version__} for that" in notes[0]
    # what does not depend on the rendering is still checked
    (started.coding / "proposals" / f"{RUN_NAME}.toml").write_text(
        proposal.read_text().replace("evaluations_total = ", "evaluations_total = 1")
    )
    assert problems_of(started)
    with pytest.raises(ConfigurationError, match=f"use babregen {__version__}"):
        coding.page(started.root, started.coding)
    (started.coding / "answers.toml").unlink()
    with pytest.raises(ConfigurationError, match=f"use babregen {__version__}"):
        intake(started, file)
    assert not (started.coding / "answers.toml").exists()


def test_a_check_without_answers_has_no_note_for_another_version(started, monkeypatch):
    write_proposal(started)
    monkeypatch.setattr(_engine, "__version__", "9.9.9")
    notes: list[str] = []
    assert coding.check(started.root, started.coding, notes=notes) == []
    assert notes == []


def test_intake_copies_the_bytes_and_prints_the_derived_values(started, tmp_path):
    proposal = write_proposal(started)
    digest = sha256(proposal)
    data = answers(started, page_hash(started), digest, revisions=2)
    file = downloaded(started, tmp_path, data)
    problems, summary = intake(started, file)
    assert problems == []
    target = started.coding / "answers.toml"
    assert target.read_bytes() == file.read_bytes()
    header, line = summary.splitlines()
    assert columns(header) == [
        "run",
        "own",
        "final",
        "proposal",
        "revised",
        "followed",
        "matched",
        "s own",
        "s final",
    ]
    # own: ambiguous knowledge, final = proposal = generator error; seconds 60 and 60
    assert columns(line) == [
        RUN_NAME,
        "ambiguous knowledge",
        "generator error",
        "generator error",
        "yes",
        "yes",
        "no",
        "60",
        "60",
    ]
    assert problems_of(started) == []
    with pytest.raises(ConfigurationError, match="an intake is taken once"):
        intake(started, file)
    assert target.read_bytes() == file.read_bytes()


def test_the_derived_values_are_computed_and_never_stored(started, tmp_path):
    proposal = write_proposal(started)
    data = answers(started, page_hash(started), sha256(proposal))
    file = downloaded(started, tmp_path, data)
    text = file.read_text()
    for word in ("revised", "followed", "matched", "seconds"):
        assert word not in text
    table = coding.summary_table(
        tomllib.loads(text),
        {RUN_NAME: coding.Evidence(valid_proposal(started), sha256(proposal))},
    )
    assert columns(table.splitlines()[1]) == [
        RUN_NAME,
        "ambiguous knowledge",
        "generator error",
        "generator error",
        "yes",
        "yes",
        "no",
        "60",
        "60",
    ]


def test_a_changed_final_answer_is_revised_and_a_kept_one_follows_the_proposal(
    started, tmp_path
):
    proposal = write_proposal(started)
    digest = sha256(proposal)
    same = answers(
        started,
        page_hash(started),
        digest,
        own_category="generator error",
        final_reason="",
    )
    problems, summary = intake(started, downloaded(started, tmp_path, same))
    assert problems == []
    cells = columns(summary.splitlines()[1])
    assert cells[1:3] == ["generator error", "generator error"]
    assert cells[4:7] == ["no", "yes", "yes"]  # revised, followed, own matched


def test_intake_checks_the_page_hash_against_a_rebuild(started, tmp_path):
    proposal = write_proposal(started)
    digest = sha256(proposal)
    good = page_hash(started)
    file = downloaded(started, tmp_path, answers(started, "0" * 64, digest))
    problems, _ = intake(started, file)
    assert (
        len(problems) == 1
        and "page_sha256 is not that of the page rebuilt" in problems[0].message
    )
    assert not (started.coding / "answers.toml").exists()
    # a proposal that changed after the page was built: the file is from another page
    data = valid_proposal(started)
    data["reason"] = "A different reason, written later."
    write_proposal(started, data)
    problems, _ = intake(
        started, downloaded(started, tmp_path, answers(started, good, sha256(proposal)))
    )
    assert any(
        "page_sha256" in p.message or "proposal_sha256" in p.message for p in problems
    )


@pytest.mark.parametrize(
    ("row", "message"),
    [
        ({"started_at": T2}, "own_saved_at is before started_at"),
        (
            {"final_saved_at": T0},
            "final_saved_at must be a time not before own_saved_at",
        ),
        ({"final_reason": ""}, "final_reason is required"),
        ({"final_category": ""}, "final_category is missing"),
        ({"own_gap_report": "yes"}, "own_gap_report is asked exactly when"),
        ({"proposal_sha256": "1" * 64}, "proposal_sha256 is not the hash"),
        ({"run_sha256": "1" * 64}, "run_sha256 is not the hash of run.toml"),
        ({"final_saved_at": "2999-01-01T00:00:00Z"}, "saved after exported_at"),
    ],
)
def test_intake_refuses_answers_that_break_a_rule(started, tmp_path, row, message):
    proposal = write_proposal(started)
    digest = sha256(proposal)
    data = answers(started, page_hash(started), digest, **row)
    problems, _ = intake(started, downloaded(started, tmp_path, data))
    assert any(message in p.message for p in problems), [p.format() for p in problems]
    assert not (started.coding / "answers.toml").exists()


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        (
            'own_category = "ambiguous knowledge"',
            'own_category = "bug"',
            "'bug' is not one of",
        ),
        (
            'own_reason = "fixture reason"',
            'own_reason = "two\\nlines"',
            "must be one line",
        ),
        (
            'own_reason = "fixture reason"',
            'own_reason = "   "',
            "own_reason: must not be only white space",
        ),
        ('own_confidence = "high"', 'own_confidence = "sure"', "'sure' is not one of"),
        ("revisions = 0", "revisions = 1.5", "must be an integer"),
    ],
)
def test_intake_refuses_a_file_outside_the_vocabularies_and_types(
    started, tmp_path, old, new, message
):
    digest = sha256(write_proposal(started))
    file = downloaded(started, tmp_path, answers(started, page_hash(started), digest))
    assert old in file.read_text()
    file.write_text(file.read_text().replace(old, new))
    problems, _ = intake(started, file)
    assert len(problems) == 1 and message in problems[0].message


def test_a_second_check_is_shown_after_the_own_answer(started):
    path = write_proposal(started)
    check = started.coding / "proposals" / f"{RUN_NAME}.check.toml"
    check.write_text(dump("proposal-check", valid_second(started, sha256(path), False)))
    after = data_of(coding.page(started.root, started.coding)[0].read_text())["items"][
        0
    ]["after_html"]
    assert (
        "Second agent (fixture-checker) disagrees" in after
        and "missing knowledge" in after
    )
    check.write_text(dump("proposal-check", valid_second(started, sha256(path))))
    after = data_of(coding.page(started.root, started.coding)[0].read_text())["items"][
        0
    ]["after_html"]
    assert "Second agent (fixture-checker):</strong> agrees" in after


def test_the_reason_is_not_needed_if_the_final_category_equals_the_own_one(
    started, tmp_path
):
    digest = sha256(write_proposal(started))
    data = answers(
        started,
        page_hash(started),
        digest,
        own_category="generator error",
        final_reason="",
    )
    assert intake(started, downloaded(started, tmp_path, data))[0] == []


def test_a_time_in_the_future_and_a_wrong_run_list_are_refused(started, tmp_path):
    digest = sha256(write_proposal(started))
    data = answers(started, page_hash(started), digest)
    data["exported_at"] = "2999-01-01T00:00:00Z"
    problems, _ = intake(started, downloaded(started, tmp_path, data))
    assert any("exported_at is not a time in the past" in p.message for p in problems)
    data = answers(started, page_hash(started), digest)
    data["run"][0]["name"] = "another"
    problems, _ = intake(started, downloaded(started, tmp_path, data))
    assert any("the file holds the runs ['another']" in p.message for p in problems)


def test_a_run_without_a_proposal_has_no_final_answer(project, tmp_path):
    coding.start(project.root, project.coding, [project.run])
    good = page_hash(project)
    row = {
        "final_saved_at": T2,
        "final_category": "generator error",
        "final_confidence": "low",
    }
    problems, _ = intake(
        project, downloaded(project, tmp_path, answers(project, good, **row))
    )
    assert any("has no final answer" in p.message for p in problems)
    problems, summary = intake(
        project, downloaded(project, tmp_path, answers(project, good))
    )
    assert problems == []
    cells = columns(summary.splitlines()[1])
    assert cells[2:] == ["-", "-", "-", "-", "-", "60", "-"]


def test_a_file_that_is_not_an_answers_file_is_a_problem_and_a_missing_file_an_error(
    started, tmp_path
):
    bad = tmp_path / "bad.toml"
    bad.write_text("coder = 'x'\n")
    problems, _ = intake(started, bad)
    assert len(problems) == 1 and "no `format` key" in problems[0].message
    with pytest.raises(ConfigurationError, match="cannot read the file"):
        intake(started, tmp_path / "missing.toml")


def test_intake_does_not_take_the_file_in_while_a_proposal_fails(started, tmp_path):
    edited_quote(started, 0, 1, text="not in the file at all")
    problems, summary = (
        intake(started, tmp_path / "unused.toml") if False else (None, None)
    )
    path = tmp_path / "x.toml"
    path.write_text(dump("coding-answers", answers(started, "a" * 64)))
    problems, summary = intake(started, path)
    assert (
        len(problems) == 1
        and "group 1, quote 2" in problems[0].message
        and summary == ""
    )


def test_check_validates_answers_toml_once_it_is_there(started, tmp_path):
    digest = sha256(write_proposal(started))
    file = downloaded(started, tmp_path, answers(started, page_hash(started), digest))
    assert intake(started, file)[0] == []
    assert problems_of(started) == []
    (started.coding / "answers.toml").write_text(
        (started.coding / "answers.toml")
        .read_text()
        .replace("fixture reason", "edited")
    )
    assert problems_of(started) == []  # an edit of free text does not change the page
    data = valid_proposal(started)
    data["reason"] = "Written after the intake."
    write_proposal(started, data)
    assert any(
        "page_sha256 is not that of the page rebuilt" in p for p in problems_of(started)
    )
