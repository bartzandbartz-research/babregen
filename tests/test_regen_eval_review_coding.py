# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of the coding steps (`babregen.review.coding`).

They run on a copy of the fixture run ``fibonacci-score-binet`` in a temporary git
repository. Every datum is a fixture; the rater is ``fixture-rater``.
"""

from __future__ import annotations

import builtins
import hashlib
import json
import re
import tomllib
from pathlib import Path

import pytest
from coding_project import (
    EVAL_FILE,
    RUN_NAME,
    Project,
    download,
    final_answers,
    make_project,
    own_answers,
    page_hash,
    take_in_final,
    take_in_own,
    valid_proposal,
    valid_second,
    write_proposal,
)
from conftest import edit, git, write
from review_data import T0, T1, T2, with_second_attempt, with_skips

from babregen import __version__
from babregen._tools import ConfigurationError
from babregen.judge import sha256
from babregen.review import _briefs_coding, _engine, coding, dump, formats, load, vocab
from babregen.spec import load_spec

pytestmark = pytest.mark.regen

SECRET = "The records demand a TypeError for a float or a bool index."
MARKER = "MARKER-7f3a9c: the one unique sentence of this proposal."


@pytest.fixture
def project(tmp_path) -> Project:
    return make_project(tmp_path)


@pytest.fixture
def started(project) -> Project:
    coding.start(project.root, project.coding, [project.run])
    return project


def problems_of(project: Project, run: str | None = RUN_NAME) -> list[str]:
    """What `check` finds. By default it checks the proposal of the fixture run, as the agent
    that writes it does; ``run=None`` is the check of the whole directory."""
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
    for text in (brief, second):
        flat = " ".join(text.split())
        assert "may be asked before or after the person" in flat
        assert "Never show" in flat and "who codes the run" in flat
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
    with pytest.raises(ConfigurationError, match="is not empty") as stray:
        coding.start(project.root, project.coding, [project.run])
    assert "already started" not in str(stray.value)
    (project.coding / "x.txt").unlink()
    coding.start(project.root, project.coding, [project.run])
    before = (project.coding / "coding.toml").read_bytes()
    with pytest.raises(ConfigurationError, match="is not empty") as second:
        coding.start(project.root, project.coding, [project.run])
    assert "already started here and is unchanged" in str(second.value)
    assert "babregen coding page regen/runs/study/coding" in str(second.value)
    assert (project.coding / "coding.toml").read_bytes() == before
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
    with pytest.raises(ConfigurationError, match="no run directory was given"):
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
    assert problems_of(started, None) == []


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
    page = coding.page(started.root, started.coding)[0].path.read_text()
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


def test_a_stray_file_in_proposals_is_reported_and_a_hidden_file_is_not(
    started, tmp_path
):
    take_in_own(started, tmp_path)
    (started.coding / "proposals" / "other.toml").write_text("x = 1\n")
    (started.coding / "proposals" / ".gitkeep").write_text("")
    assert problems_of(started, None) == [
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


# --- the first page --------------------------------------------------------------


def page_sha256_of(text: str) -> str:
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


def own_page(project: Project) -> str:
    done, problems = coding.page(project.root, project.coding)
    assert problems == [] and done is not None and done.stage == "own"
    return done.path.read_text(encoding="utf-8")


def final_page(project: Project) -> str:
    done, problems = coding.page(project.root, project.coding)
    assert problems == [] and done is not None and done.stage == "final"
    return done.path.read_text(encoding="utf-8")


def marked(project: Project) -> Path:
    """A valid proposal that carries one unique sentence."""
    data = valid_proposal(project)
    data["reason"] = MARKER
    return write_proposal(project, data)


def test_the_first_page_is_deterministic_offline_and_selects_nothing(started):
    text = own_page(started)
    path = started.coding / "coding-own.html"
    path.unlink()
    assert own_page(started) == text
    assert not re.search(
        r"<(?:input|option)\b[^>]*\b(?:checked|selected)\b", visible(text)
    )
    # the one form posts to the page's own address: its empty action is no resource
    assert not re.search(
        r"(?:src|href|action)=|url\(|@import", text.replace(' action=""', "")
    )
    assert text.count('action=""') == 1
    assert text.count("<script") == 2
    assert str(started.root.resolve()) not in text and "/Users/" not in text
    assert not re.search(r"20\d\d-\d\d-\d\dT", text)
    assert re.search(r'content="([0-9a-f]{64})"', text).group(1) == page_sha256_of(text)


def test_acceptance_a_proposal_marker_is_absent_from_the_first_page_and_present_on_the_second(
    started, tmp_path
):
    """The maintainer's test: the page on which the own answer was given did not contain
    the proposal."""
    marked(started)
    first = own_page(started)
    assert MARKER not in first  # not in the markup, and not in its JSON block either
    assert SECRET not in first and "floats are inexact" not in first
    assert "after_html" not in first and "proposal_sha256" not in first
    take_in_own(started, tmp_path)
    second = final_page(started)
    assert MARKER in visible(second)


def test_building_checking_and_taking_in_the_first_stage_read_nothing_below_proposals(
    started, tmp_path, monkeypatch
):
    marked(started)
    (started.coding / "proposals" / f"{RUN_NAME}.check.toml").write_text("broken")
    (started.coding / "proposals" / "stray.toml").write_text("x = 1\n")
    seen: list[str] = []

    def watch(owner, name):
        real = getattr(owner, name)

        def spy(first, *args, **kwargs):
            seen.append(str(first))
            return real(first, *args, **kwargs)

        monkeypatch.setattr(owner, name, spy)

    for name in ("read_text", "read_bytes", "open", "iterdir", "is_file", "exists"):
        watch(Path, name)
    watch(builtins, "open")
    watch(coding, "sha256")
    watch(formats, "load")
    own_page(started)
    assert problems_of(started, None) == []
    data = own_answers(started, page_hash(started, "own"))
    problems, taken = coding.intake(
        started.root, started.coding, download(tmp_path, data)
    )
    assert problems == [] and taken is not None
    assert [name for name in seen if "proposals" in name] == []
    assert seen  # the spies work: the run files and the answers were read
    # the check of a named proposal does read it, which the spies see
    problems_of(started)
    assert any("proposals" in name for name in seen)


def test_the_first_page_works_with_an_empty_proposals_directory(started, tmp_path):
    assert list((started.coding / "proposals").iterdir()) == []
    take_in_own(started, tmp_path)
    assert problems_of(started, None) == []
    with pytest.raises(ConfigurationError, match="no run has a proposal"):
        coding.page(started.root, started.coding)


def test_a_proposal_written_or_changed_later_does_not_change_the_first_page_or_its_answers(
    started, tmp_path
):
    first = own_page(started)
    digest = page_hash(started, "own")
    file = download(tmp_path, own_answers(started, digest))
    marked(started)
    assert problems_of(started, None) == []
    data = valid_proposal(started)
    data["reason"] = "A different reason, written later."
    write_proposal(started, data)
    (started.coding / "coding-own.html").unlink()
    assert own_page(started) == first
    assert page_hash(started, "own") == digest
    problems, taken = coding.intake(started.root, started.coding, file)
    assert problems == [] and taken is not None
    started.commit("answers-own.toml")
    assert problems_of(started, None) == []
    # nor does a proposal that is broken or removed
    (started.coding / "proposals" / f"{RUN_NAME}.toml").write_text("broken")
    assert any("proposals" in p for p in problems_of(started, None))
    assert (started.coding / "coding-own.html").read_text() == first


def test_the_page_shows_the_evaluations_that_did_not_run(project):
    """accept/2 rejects a run for an evaluation that did not run, and the page says so."""
    with_skips(project.run)
    coding.start(project.root, project.coding, [project.run])
    shown = own_page(project)
    assert "5 of 10</strong> evaluations pass, 2 did not run" in shown
    assert "attempt 1: 5 of 10 passed, 2 did not run." in shown
    assert "Evaluations of attempt 1 that did not run to a verdict" in shown
    assert (
        "<code>SKIPPED tests/test_regen_eval_page.py::test_the_export</code>" in shown
    )
    assert "<pre>skipped: node is not on PATH</pre>" in shown
    assert "The file lists" not in shown  # two listed, two counted
    assert problems_of(project, None) == []


def test_a_page_of_a_run_without_such_a_count_says_nothing_about_it(started):
    shown = own_page(started)
    assert "did not run" not in shown and "SKIPPED" not in shown


def test_the_first_page_shows_the_facts_so_that_no_other_file_needs_opening(started):
    shown = visible(own_page(started))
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
    assert "stage 1 of 2" in shown and "shows no proposal" in shown
    # the hand-in is told for both ways a page is opened, served or as a file
    assert "hand in the answers with the bar at the top" in shown
    assert "then download the file" not in shown


def test_the_first_page_shows_each_attempt_as_marks_and_what_a_repair_changed(project):
    with_second_attempt(project.run)
    coding.start(project.root, project.coding, [project.run])
    shown = visible(own_page(project))
    # the attempts in words are the label of the picture, and the picture has a mark each
    label = 'aria-label="attempt 1: 5 of 10 passed; attempt 2: 5 of 10 passed."'
    assert shown.count(label) == 2  # in the table of the runs and in the run
    assert shown.count('aria-label="failed"') >= 10
    row = re.compile(r'<(?:div class="r"|summary)>(.*?)</(?:div|summary)>', re.DOTALL)
    rows = {
        re.search(r"<code>(.*?)</code>", r).group(1): r
        for r in row.findall(shown)
        if "<code>" in r
    }
    states = {name: re.findall(r'aria-label="([^"]+)"', r) for name, r in rows.items()}
    assert states["test_a_large_value_is_an_exact_int"] == ["failed", "passed"]
    assert "passes from attempt 2" in rows["test_a_large_value_is_an_exact_int"]
    assert states["test_a_negative_index_raises_value_error"] == ["passed", "failed"]
    assert "fails from attempt 2" in rows["test_a_negative_index_raises_value_error"]
    every = "test_every_value_is_the_sum_of_the_two_before_it"
    assert states[every] == ["failed", "failed"]
    assert "fails in every evaluated attempt" in rows[every]
    # six evaluations failed in an attempt; the files do not name the other four
    assert len(rows) == 6
    assert "4 more evaluations, which the files do not name" in shown
    # only an evaluation that fails in the final attempt opens
    assert shown.count("<details><summary><span") == 5
    # the legend names the marks that occur and no other
    assert "did not run" not in shown and "attempt not evaluated" not in shown


def test_a_row_opens_to_the_failing_test_with_its_line_marked_and_names_the_intent(
    started,
):
    shown = visible(own_page(started))
    # the crash names line 22 of the evaluation file at the base commit
    assert (
        "<b>22      assert fibonacci(100) == 354224848179261915075   "
        "&lt;-- fails here</b>" in shown
    )
    assert "21  def test_a_large_value_is_an_exact_int():" in shown
    assert "20  # line 20" not in shown.split("Files, with line numbers")[0]
    # the intent of the bundle that lists the evaluation, with the line of its invariant
    line = started.line_of("bundle.md", "- invariant: `fibonacci(0) == 0`")
    assert (
        "test_every_value_is_the_sum_of_the_two_before_it</code> &middot; named by "
        f"intent FIB-1, <code>bundle.md</code> line {line}" in shown
    )
    # a crash line beyond the end of the file gives no excerpt, and the text of pytest stays
    assert shown.count("&lt;-- fails here") == 1
    assert "tests/test_regen_eval_fibonacci.py:39: Failed: DID NOT RAISE" in shown


def test_a_run_whose_failures_cannot_be_matched_lists_them_without_marks(project):
    file = project.run / "evaluations-1.txt"
    text = file.read_text(encoding="utf-8")
    file.write_text(text.replace(".FF.FF...F", ".FF.F....F", 1), encoding="utf-8")
    coding.start(project.root, project.coding, [project.run])
    shown = visible(own_page(project))
    facts = shown.split("Failing evaluations of attempt 1")[1]
    assert facts.count("<details><summary><span") == 5  # every failure is listed
    assert 'aria-label="failed"' not in facts and "across the attempts" not in facts
    assert "which the files do not name" not in facts
    assert (
        "FAILED tests/test_regen_eval_fibonacci.py::test_a_bool_index_raises_type_error"
        in facts
    )


def test_the_first_page_shows_the_diff_of_the_last_repair(project):
    with_second_attempt(project.run)
    coding.start(project.root, project.coding, [project.run])
    shown = visible(own_page(project))
    assert (
        "<details open><summary>fibonacci-2.py against fibonacci-1.py: 1 lines added, "
        "1 removed</summary>" in shown
    )
    assert '<span class="d">-PHI = ' in shown and '<span class="a">+GOLDEN = ' in shown
    assert '<span class="h">--- fibonacci-1.py</span>' in shown


def test_a_run_with_one_attempt_says_that_no_module_came_before(started):
    shown = visible(own_page(started))
    assert "The final attempt has no kept module before it." in shown
    assert 'class="diff"' not in shown


def test_the_introduction_shows_one_paragraph_the_runs_and_the_print_note(started):
    shown = visible(own_page(started))
    top = shown.split('<div class="top">')[1].split("<section")[0]
    # the procedure and the rules are on the page, closed; the words stand at the answers
    closed = top.split("<details><summary>The procedure and the rules")[1].split(
        "</details>"
    )[0]
    assert "Procedure per run" in closed and "<h3>Categories</h3>" not in top
    assert "<strong>byte-level pinning</strong>: an evaluation pins text" in shown
    assert "<details open" not in top
    # the table of the runs holds the name, the unit and the count of the final attempt
    table = top.split("<h3>The runs</h3>")[1]
    assert f"1. {RUN_NAME}" in table and "<code>fibonacci</code>" in table
    assert "5 of 10 fail" in table and 'role="img"' in table
    # the print follows the screen, and the page says so on paper only
    assert 'class="printnote"' in top and "open it before printing" in top
    style = re.search(r"<style>(.*?)</style>", own_page(started), re.DOTALL).group(1)
    assert ".printnote{display:none" in style
    assert "@media print{.bar{position:static}.printnote{display:block}}" in style
    assert "details-content" not in style  # no rule opens what is closed


def test_the_first_page_asks_the_gap_report_only_where_there_is_a_report(project):
    other = project.copy_run("with-report")
    (other / "report.md").write_text("A report that names the float formula.\n")
    coding.start(project.root, project.coding, [project.run, other])
    text = own_page(project)
    sections = re.findall(
        r'<section class="item" id="(run-\d)">(.*?)</section>', text, re.DOTALL
    )
    assert len(sections) == 2
    assert "gap_report" not in sections[0][1] and "gap_report" in sections[1][1]
    assert "report.md (the gap report) (1 line)" in sections[1][1]
    assert data_of(text)["items"][0]["consts"]["name"] == RUN_NAME


def test_the_first_page_has_the_own_questions_and_the_export_table_of_the_format(
    started,
):
    text = own_page(started)
    data = data_of(text)
    table = next(f for f in formats.FIELDS["coding-answers"] if f.type == "table")
    keys = [c["key"] for c in data["export"]["rows"]]
    assert keys == [f.key for f in table.items if f.key != "proposal_sha256"]
    assert [q["key"] for q in data["questions"]] == [
        "category",
        "confidence",
        "gap_report",
        "reason",
        "note",
    ]
    assert data["steps"] == {"start_key": "started_at", "save_key": "saved_at"}
    top = {c["key"]: c for c in data["export"]["top"]}
    assert top["stage"]["value"] == "own" and top["previous_sha256"]["value"] == ""
    assert data["export"]["file_prefix"] == "coding-own"
    (item,) = data["items"]
    assert sorted(item["consts"]) == ["name", "run_sha256"]
    # the reason is required of the rater, and a saved answer opens again until the hand-in
    assert next(q for q in data["questions"] if q["key"] == "reason")["required"]
    assert "(can be changed until the answers are submitted)" in text


def test_the_page_is_not_built_while_a_run_changed_and_refuses_the_project_path(
    started,
):
    (started.run / "bundle.md").write_text(f"see {started.root.resolve()}/x\n")
    # the hash of run.toml is unchanged; only a file that the page shows changed
    with pytest.raises(ConfigurationError, match="absolute path"):
        coding.page(started.root, started.coding)
    edit(
        started.root, f"regen/runs/study/{RUN_NAME}/run.toml", "rule = ", "# x\nrule = "
    )
    done, problems = coding.page(started.root, started.coding)
    assert done is None and "run.toml changed since the start" in problems[0].message
    assert not (started.coding / "coding-own.html").exists()


def test_a_page_that_exists_must_be_the_page_the_files_give(started, tmp_path):
    own_page(started)
    (started.run / "unit_tests.txt").write_text("changed\n")
    with pytest.raises(ConfigurationError, match="exists and is not the page"):
        coding.page(started.root, started.coding)
    (started.coding / "coding-own.html").unlink()
    assert "changed" in own_page(started)
    # the same holds for the second page: a proposal that changed after it was built
    take_in_own(started, tmp_path)
    marked(started)
    final_page(started)
    data = valid_proposal(started)
    data["reason"] = "A different reason, written later."
    write_proposal(started, data)
    with pytest.raises(ConfigurationError, match="exists and is not the page"):
        coding.page(started.root, started.coding)


# --- the second page -------------------------------------------------------------


@pytest.fixture
def proposed(started, tmp_path) -> Project:
    """A coding whose own answers are taken in and committed, with a proposal."""
    marked(started)
    take_in_own(started, tmp_path)
    return started


def test_the_second_page_is_built_only_after_the_own_answers_are_taken_in_and_committed(
    started, tmp_path
):
    marked(started)
    first = own_page(started)
    assert (
        coding.page(started.root, started.coding)[0].stage == "own"
    )  # again, the same
    assert (started.coding / "coding-own.html").read_text() == first
    data = own_answers(started, page_hash(started, "own"))
    coding.intake(started.root, started.coding, download(tmp_path, data))
    with pytest.raises(ConfigurationError, match="answers-own.toml: commit it first"):
        coding.page(started.root, started.coding)
    git(started.root, "add", "regen/runs/study/coding/answers-own.toml")
    with pytest.raises(ConfigurationError, match="commit it first"):  # staged only
        coding.page(started.root, started.coding)
    started.commit("answers-own.toml")
    assert MARKER in visible(final_page(started))


def test_the_second_page_holds_the_facts_the_own_answer_and_the_checked_proposal(
    proposed,
):
    check = proposed.coding / "proposals" / f"{RUN_NAME}.check.toml"
    check.write_text(
        dump(
            "proposal-check",
            valid_second(
                proposed,
                sha256(proposed.coding / "proposals" / f"{RUN_NAME}.toml"),
                False,
            ),
        )
    )
    text = final_page(proposed)
    shown = visible(text)
    assert "stage 2 of 2" in shown
    assert (
        "FAILED tests/test_regen_eval_fibonacci.py::test_a_large_value_is_an_exact_int"
        in shown
    )
    assert "Your own answer" in shown and "ambiguous knowledge" in shown
    assert "fixture reason" in shown
    assert MARKER in shown and "floats are inexact" in shown
    assert (
        "Second agent (fixture-checker) disagrees" in shown
        and "missing knowledge" in shown
    )
    # the two answers stand side by side, and one plain sentence compares the categories
    two = shown.split('<div class="two">')[1].split("</div></div>")[0]
    assert two.index("Your own answer") < two.index("Proposal of fixture-agent")
    assert "<dt>Category</dt><dd>ambiguous knowledge</dd>" in two
    assert "<dt>Proposed category</dt><dd>generator error</dd>" in two
    assert "Your answer and the proposal name different categories." in shown
    # the causes, their quotes and the comment are in the markup, closed
    assert "<details><summary>Cause 1: floats are inexact (fails 2 of 10" in shown
    assert "<details><summary>Comment of the second agent</summary>" in shown
    data = data_of(text)
    (item,) = data["items"]
    assert sorted(item) == [
        "consts",
        "id",
    ]  # no hidden block: all of it is in the markup
    assert item["consts"] == {
        "name": RUN_NAME,
        "run_sha256": read_run_sha(proposed),
        "proposal_sha256": sha256(proposed.coding / "proposals" / f"{RUN_NAME}.toml"),
        "own_category": "ambiguous knowledge",
    }
    questions = data["questions"]
    assert [q["key"] for q in questions] == ["category", "confidence", "reason", "note"]
    assert questions[2]["required"] is False
    assert questions[2]["differs"] == ["category", "own_category"]
    table = next(f for f in formats.FIELDS["coding-answers"] if f.type == "table")
    assert [c["key"] for c in data["export"]["rows"]] == [
        f.key for f in table.items if f.key != "gap_report"
    ]
    top = {c["key"]: c for c in data["export"]["top"]}
    assert top["stage"]["value"] == "final"
    assert top["previous_sha256"]["value"] == sha256(
        proposed.coding / "answers-own.toml"
    )
    # the agreeing check reads differently
    check.write_text(
        dump(
            "proposal-check",
            valid_second(
                proposed, sha256(proposed.coding / "proposals" / f"{RUN_NAME}.toml")
            ),
        )
    )
    (proposed.coding / "coding-final.html").unlink()
    assert "Second agent (fixture-checker):</strong> agrees" in visible(
        final_page(proposed)
    )


def read_run_sha(project: Project) -> str:
    return sha256(project.run / "run.toml")


def test_a_run_without_a_proposal_is_finished_after_the_first_stage(project, tmp_path):
    other = project.copy_run("second-run")
    coding.start(project.root, project.coding, [project.run, other])
    write_proposal(
        project,
        name="second-run",
        data={**valid_proposal(project), "run": "second-run"},
    )
    data = own_answers(project, page_hash(project, "own"))
    data["run"] = [
        data["run"][0],
        {
            **data["run"][0],
            "name": "second-run",
            "run_sha256": sha256(other / "run.toml"),
        },
    ]
    problems, taken = coding.intake(
        project.root, project.coding, download(tmp_path, data)
    )
    assert problems == [] and taken is not None
    project.commit("answers-own.toml")
    text = final_page(project)
    assert [i["consts"]["name"] for i in data_of(text)["items"]] == ["second-run"]
    assert RUN_NAME not in visible(text).split("<section", 1)[1]
    assert "Run 1 of 1: second-run" in text


def test_without_a_proposal_there_is_no_second_stage_and_page_says_so(
    started, tmp_path
):
    take_in_own(started, tmp_path)
    with pytest.raises(
        ConfigurationError, match="no run has a proposal, so there is no second stage"
    ):
        coding.page(started.root, started.coding)
    assert not (started.coding / "coding-final.html").exists()


def test_the_second_page_is_refused_while_a_proposal_fails(proposed):
    edited_quote(proposed, 0, 1, text="not in the file at all")
    target, problems = coding.page(proposed.root, proposed.coding)
    assert target is None and len(problems) == 1
    assert "group 1, quote 2" in problems[0].message
    assert not (proposed.coding / "coding-final.html").exists()


def test_the_second_page_is_not_built_from_a_changed_own_answers_file(proposed):
    edit(
        proposed.root,
        "regen/runs/study/coding/answers-own.toml",
        "fixture reason",
        "edited",
    )
    with pytest.raises(ConfigurationError, match="commit it first"):
        coding.page(proposed.root, proposed.coding)


def test_nothing_is_left_to_build_when_both_stages_are_taken_in(proposed, tmp_path):
    proposal = proposed.coding / "proposals" / f"{RUN_NAME}.toml"
    problems, taken = take_in_final(proposed, tmp_path, proposal)
    assert problems == [] and taken is not None
    with pytest.raises(ConfigurationError, match="both stages are taken in"):
        coding.page(proposed.root, proposed.coding)


# --- intake ----------------------------------------------------------------------


def columns(line: str) -> list[str]:
    """The cells of a line of the summary table (columns are two or more spaces apart)."""
    return re.split(r"\s{2,}", line.strip())


def test_the_own_answers_are_copied_byte_for_byte_and_nothing_else_is_printed(
    started, tmp_path
):
    file = download(tmp_path, own_answers(started, page_hash(started, "own")))
    problems, taken = coding.intake(started.root, started.coding, file)
    assert problems == [] and taken is not None
    assert (taken.stage, taken.runs, taken.summary) == ("own", 1, "")
    assert taken.path == started.coding / "answers-own.toml"
    assert taken.path.read_bytes() == file.read_bytes()
    assert problems_of(started, None) == []


def test_intake_of_the_final_answers_copies_the_bytes_and_prints_the_derived_values(
    proposed, tmp_path
):
    proposal = proposed.coding / "proposals" / f"{RUN_NAME}.toml"
    data = final_answers(
        proposed,
        page_hash(proposed, "final"),
        sha256(proposed.coding / "answers-own.toml"),
        sha256(proposal),
    )
    file = download(tmp_path, data)
    problems, taken = coding.intake(proposed.root, proposed.coding, file)
    assert problems == [] and taken is not None and taken.stage == "final"
    assert taken.path == proposed.coding / "answers-final.toml"
    assert taken.path.read_bytes() == file.read_bytes()
    header, line = taken.summary.splitlines()
    assert columns(header) == [
        "run",
        "own",
        "final",
        "proposal",
        "revised",
        "followed",
        "matched",
        "seconds own",
        "seconds final",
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
    with pytest.raises(ConfigurationError, match="a stage is taken in once"):
        coding.intake(proposed.root, proposed.coding, file)
    assert taken.path.read_bytes() == file.read_bytes()


def test_the_derived_values_are_computed_and_never_stored(proposed, tmp_path):
    proposal = proposed.coding / "proposals" / f"{RUN_NAME}.toml"
    problems, taken = take_in_final(proposed, tmp_path, proposal)
    assert problems == [] and taken is not None
    for name in ("answers-own.toml", "answers-final.toml"):
        text = (proposed.coding / name).read_text()
        for word in ("revised", "followed", "matched", "seconds"):
            assert word not in text
    own = tomllib.loads((proposed.coding / "answers-own.toml").read_text())
    final = tomllib.loads((proposed.coding / "answers-final.toml").read_text())
    table = coding.summary_table(
        own,
        final,
        {RUN_NAME: coding.Evidence(valid_proposal(proposed), sha256(proposal))},
    )
    assert columns(table.splitlines()[1])[4:7] == ["yes", "yes", "no"]


def test_a_changed_final_answer_is_revised_and_a_kept_one_follows_the_proposal(
    started, tmp_path
):
    marked(started)
    take_in_own(started, tmp_path, category="generator error")
    proposal = started.coding / "proposals" / f"{RUN_NAME}.toml"
    problems, taken = take_in_final(started, tmp_path, proposal, reason="")
    assert problems == [] and taken is not None
    cells = columns(taken.summary.splitlines()[1])
    assert cells[1:3] == ["generator error", "generator error"]
    assert cells[4:7] == ["no", "yes", "yes"]  # revised, followed, own matched


def test_intake_checks_the_page_hash_against_a_rebuild(started, tmp_path):
    file = download(tmp_path, own_answers(started, "0" * 64))
    problems, taken = coding.intake(started.root, started.coding, file)
    assert taken is None and len(problems) == 1
    assert "page_sha256 is not that of the page rebuilt" in problems[0].message
    assert not (started.coding / "answers-own.toml").exists()
    # a run that changed after the page was built: the file is from another page
    good = download(tmp_path, own_answers(started, page_hash(started, "own")))
    (started.run / "unit_tests.txt").write_text("changed\n")
    problems, _ = coding.intake(started.root, started.coding, good)
    assert any("page_sha256" in p.message for p in problems)


@pytest.mark.parametrize(
    ("row", "message"),
    [
        ({"started_at": T2}, "saved_at is before started_at"),
        ({"reason": ""}, "reason is required"),
        ({"gap_report": "yes"}, "gap_report is asked exactly when"),
        ({"proposal_sha256": "1" * 64}, "proposal_sha256 belongs to stage final"),
        ({"run_sha256": "1" * 64}, "run_sha256 is not the hash of run.toml"),
        ({"saved_at": "2999-01-01T00:00:00Z"}, "saved after exported_at"),
    ],
)
def test_intake_refuses_own_answers_that_break_a_rule(started, tmp_path, row, message):
    data = own_answers(started, page_hash(started, "own"), **row)
    problems, taken = coding.intake(
        started.root, started.coding, download(tmp_path, data)
    )
    assert any(message in p.message for p in problems), [p.format() for p in problems]
    assert taken is None and not (started.coding / "answers-own.toml").exists()


def test_intake_refuses_own_answers_with_a_chain_and_a_stage_out_of_order(
    started, tmp_path
):
    data = own_answers(started, page_hash(started, "own"))
    data["previous_sha256"] = "1" * 64
    problems, _ = coding.intake(started.root, started.coding, download(tmp_path, data))
    assert any("previous_sha256 must be empty" in p.message for p in problems)
    data = own_answers(started, page_hash(started, "own"))
    data["stage"] = "final"
    with pytest.raises(
        ConfigurationError, match="stage final is out of order; own is next"
    ):
        coding.intake(started.root, started.coding, download(tmp_path, data))


@pytest.mark.parametrize(
    ("row", "message"),
    [
        (
            {"started_at": T0, "saved_at": T1},
            "started_at is before the own answers were taken in",
        ),
        ({"reason": ""}, "reason is required: the final category differs"),
        (
            {"proposal_sha256": "1" * 64},
            "proposal_sha256 is not the hash of the proposal",
        ),
        (
            {"started_at": "2999-01-01T00:00:00Z", "saved_at": "2999-01-01T00:00:01Z"},
            "saved after exported_at",
        ),
    ],
)
def test_intake_refuses_final_answers_that_break_a_rule(
    proposed, tmp_path, row, message
):
    proposal = proposed.coding / "proposals" / f"{RUN_NAME}.toml"
    problems, taken = take_in_final(proposed, tmp_path, proposal, **row)
    assert any(message in p.message for p in problems), [p.format() for p in problems]
    assert taken is None and not (proposed.coding / "answers-final.toml").exists()


def test_the_final_answers_carry_the_hash_of_the_own_answers_and_the_same_coder(
    proposed, tmp_path
):
    proposal = proposed.coding / "proposals" / f"{RUN_NAME}.toml"
    page = page_hash(proposed, "final")
    own = sha256(proposed.coding / "answers-own.toml")
    data = final_answers(proposed, page, "2" * 64, sha256(proposal))
    problems, _ = coding.intake(
        proposed.root, proposed.coding, download(tmp_path, data)
    )
    assert any(
        "previous_sha256 is not the hash of the own answers" in p.message
        for p in problems
    )
    data = final_answers(proposed, page, own, sha256(proposal))
    data["coder"] = "someone-else"
    problems, _ = coding.intake(
        proposed.root, proposed.coding, download(tmp_path, data)
    )
    assert any("differs from the own answers" in p.message for p in problems)
    data = final_answers(proposed, page, own, sha256(proposal))
    data["run"][0]["gap_report"] = "yes"
    problems, _ = coding.intake(
        proposed.root, proposed.coding, download(tmp_path, data)
    )
    assert any("gap_report belongs to stage own" in p.message for p in problems)


def test_the_final_stage_is_taken_in_only_after_the_own_answers_are_committed(
    started, tmp_path
):
    marked(started)
    data = own_answers(started, page_hash(started, "own"))
    coding.intake(started.root, started.coding, download(tmp_path, data))
    with pytest.raises(ConfigurationError, match="commit it first"):
        coding.intake(
            started.root,
            started.coding,
            download(tmp_path, final_answers(started, "1" * 64, "2" * 64, "3" * 64)),
        )


def test_a_time_in_the_future_and_a_wrong_run_list_are_refused(started, tmp_path):
    data = own_answers(started, page_hash(started, "own"))
    data["exported_at"] = "2999-01-01T00:00:00Z"
    problems, _ = coding.intake(started.root, started.coding, download(tmp_path, data))
    assert any("exported_at is not a time in the past" in p.message for p in problems)
    data = own_answers(started, page_hash(started, "own"))
    data["run"][0]["name"] = "another"
    problems, _ = coding.intake(started.root, started.coding, download(tmp_path, data))
    assert any("the file holds the runs ['another']" in p.message for p in problems)


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ('category = "ambiguous knowledge"', 'category = "bug"', "'bug' is not one of"),
        ('reason = "fixture reason"', 'reason = "two\\nlines"', "must be one line"),
        (
            'reason = "fixture reason"',
            'reason = "   "',
            "reason: must not be only white space",
        ),
        ('confidence = "high"', 'confidence = "sure"', "'sure' is not one of"),
        ('stage = "own"', 'stage = "third"', "'third' is not one of"),
    ],
)
def test_intake_refuses_a_file_outside_the_vocabularies_and_types(
    started, tmp_path, old, new, message
):
    file = download(tmp_path, own_answers(started, page_hash(started, "own")))
    assert old in file.read_text()
    file.write_text(file.read_text().replace(old, new))
    problems, _ = coding.intake(started.root, started.coding, file)
    assert len(problems) == 1 and message in problems[0].message


def test_the_reason_is_not_needed_if_the_final_category_equals_the_own_one(
    started, tmp_path
):
    marked(started)
    take_in_own(started, tmp_path, category="generator error")
    proposal = started.coding / "proposals" / f"{RUN_NAME}.toml"
    assert take_in_final(started, tmp_path, proposal, reason="")[0] == []


def test_a_file_that_is_not_an_answers_file_is_a_problem_and_a_missing_file_an_error(
    started, tmp_path
):
    bad = tmp_path / "bad.toml"
    bad.write_text("coder = 'x'\n")
    problems, taken = coding.intake(started.root, started.coding, bad)
    assert taken is None
    assert len(problems) == 1 and "no `format` key" in problems[0].message
    with pytest.raises(ConfigurationError, match="cannot read the file"):
        coding.intake(started.root, started.coding, tmp_path / "missing.toml")


def test_intake_does_not_take_the_final_answers_in_while_a_proposal_fails(
    proposed, tmp_path
):
    edited_quote(proposed, 0, 1, text="not in the file at all")
    data = final_answers(proposed, "a" * 64, "b" * 64, "c" * 64)
    problems, taken = coding.intake(
        proposed.root, proposed.coding, download(tmp_path, data)
    )
    assert (
        taken is None
        and len(problems) == 1
        and "group 1, quote 2" in problems[0].message
    )


def test_intake_of_the_final_answers_needs_a_proposal_for_some_run(started, tmp_path):
    take_in_own(started, tmp_path)
    data = final_answers(
        started, "a" * 64, sha256(started.coding / "answers-own.toml"), "c" * 64
    )
    with pytest.raises(ConfigurationError, match="no run has a proposal"):
        coding.intake(started.root, started.coding, download(tmp_path, data))


def test_page_rebuild_and_intake_refuse_a_second_stage_with_the_same_words(
    started, tmp_path
):
    """One function builds the page of a stage, so the three commands cannot differ."""
    take_in_own(started, tmp_path)
    data = final_answers(
        started, "a" * 64, sha256(started.coding / "answers-own.toml"), "c" * 64
    )
    said = []
    for call in (
        lambda: coding.page(started.root, started.coding),
        lambda: coding.rebuild_page(load_spec(started.root), started.coding, "final"),
        lambda: coding.intake(started.root, started.coding, download(tmp_path, data)),
    ):
        with pytest.raises(ConfigurationError) as refused:
            call()
        said.append(str(refused.value))
    assert len(set(said)) == 1
    assert said[0].endswith(
        "no run has a proposal, so there is no second stage; a run without a proposal "
        "is finished after the first stage"
    )


# --- check -----------------------------------------------------------------------


def notes_of(project: Project) -> tuple[list[str], list[str]]:
    notes: list[str] = []
    found = coding.check(project.root, project.coding, notes=notes)
    return [p.format() for p in found], notes


@pytest.fixture
def complete(proposed, tmp_path) -> Project:
    """Both stages taken in and committed, one commit each."""
    proposal = proposed.coding / "proposals" / f"{RUN_NAME}.toml"
    problems, taken = take_in_final(proposed, tmp_path, proposal)
    assert problems == [] and taken is not None
    proposed.commit("answers-final.toml")
    return proposed


def test_check_follows_the_session_stage_by_stage(started, tmp_path):
    assert notes_of(started) == ([], [])
    marked(started)
    own_page(started)
    assert notes_of(started) == ([], [])
    data = own_answers(started, page_hash(started, "own"))
    coding.intake(started.root, started.coding, download(tmp_path, data))
    # the newest file may wait for its commit: a note, not a problem
    assert notes_of(started) == (
        [],
        ["regen/runs/study/coding/answers-own.toml: not yet committed"],
    )
    started.commit("answers-own.toml")
    assert notes_of(started) == ([], [])
    final_page(started)
    assert notes_of(started) == ([], [])
    proposal = started.coding / "proposals" / f"{RUN_NAME}.toml"
    assert take_in_final(started, tmp_path, proposal)[0] == []
    assert notes_of(started) == (
        [],
        ["regen/runs/study/coding/answers-final.toml: not yet committed"],
    )
    started.commit("answers-final.toml")
    assert notes_of(started) == ([], [])


def test_check_before_the_own_answers_reads_no_proposal_but_a_named_run_does(started):
    edited_quote(started, 0, 1, text="not in the file at all")
    assert problems_of(started, None) == []
    assert "group 1, quote 2" in problems_of(started)[0]


def test_check_with_the_own_answers_in_checks_the_proposals_too(proposed):
    assert problems_of(proposed, None) == []
    edited_quote(proposed, 0, 1, text="not in the file at all")
    found = problems_of(proposed, None)
    assert len(found) == 1 and "group 1, quote 2" in found[0]


def test_a_complete_session_passes_and_check_notices_a_changed_page_or_answers(
    complete,
):
    assert notes_of(complete) == ([], [])
    for name, rel in (
        ("coding-own.html", "coding-own.html"),
        ("coding-final.html", "coding-final.html"),
    ):
        path = complete.coding / name
        text = path.read_text()
        path.write_text(text + " ")
        assert problems_of(complete, None) == [
            f"regen/runs/study/coding/{rel}:1: is not the page that the files give"
        ]
        path.write_text(text)
    for name in ("answers-own.toml", "answers-final.toml"):
        path = complete.coding / name
        text = path.read_text()
        path.write_text(text.replace("fixture", "edited"))
        assert any("changed since its commit" in p for p in problems_of(complete, None))
        path.write_text(text)
    assert problems_of(complete, None) == []


def test_check_compares_the_final_page_and_answers_with_the_proposal_of_today(complete):
    data = valid_proposal(complete)
    data["reason"] = "Changed after the final page was built."
    write_proposal(complete, data)
    found = problems_of(complete, None)
    assert any(
        "coding-final.html:1: is not the page that the files give" in p for p in found
    )
    assert any(
        "answers-final.toml" in p and "page_sha256 is not that of the page" in p
        for p in found
    )
    assert not any("answers-own.toml" in p or "coding-own.html" in p for p in found)


def test_the_own_answers_must_be_committed_before_and_not_together_with_the_final_ones(
    proposed, tmp_path
):
    proposal = proposed.coding / "proposals" / f"{RUN_NAME}.toml"
    take_in_final(proposed, tmp_path, proposal)
    # the final answers exist and are not committed: a note
    assert notes_of(proposed)[1] == [
        "regen/runs/study/coding/answers-final.toml: not yet committed"
    ]
    # a history in which both came in one commit
    git(proposed.root, "reset", "-q", "--soft", "HEAD~1")
    proposed.commit("answers-own.toml", "answers-final.toml")
    found = problems_of(proposed, None)
    expected = (
        "regen/runs/study/coding/answers-final.toml:1: committed together with "
        "answers-own.toml; it must come in a later commit"
    )
    assert found == [expected]
    # a file that was changed after its commit is still put in the order of the commits
    final = proposed.coding / "answers-final.toml"
    final.write_text(final.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    found = problems_of(proposed, None)
    assert expected in found
    assert (
        "regen/runs/study/coding/answers-final.toml:1: changed since its commit"
        in found
    )


def test_the_order_of_two_commits_is_one_rule_for_both_steps(proposed):
    root = proposed.root
    first = git(root, "rev-parse", "HEAD~1")
    second = git(root, "rev-parse", "HEAD")
    assert _engine.order_problem(root, "a.toml", first, "b.toml", second) is None
    assert _engine.order_problem(root, "a.toml", first, "b.toml", first) == (
        "committed together with a.toml; it must come in a later commit"
    )
    assert _engine.order_problem(root, "a.toml", second, "b.toml", first) == (
        "its commit does not descend from the commit of a.toml"
    )
    # both steps call the rule and hold no copy of its words (the files are read, not
    # imported: this file tests the coding)
    for step in ("gate.py", "coding.py"):
        source = Path(coding.__file__).with_name(step).read_text(encoding="utf-8")
        assert "_engine.order_problem(" in source, step
        assert "_engine.NO_ADDING_COMMIT" in source, step
        assert "must come in a later commit" not in source, step


def test_final_answers_while_the_own_answers_are_not_committed_are_a_problem(
    proposed, tmp_path
):
    proposal = proposed.coding / "proposals" / f"{RUN_NAME}.toml"
    take_in_final(proposed, tmp_path, proposal)
    git(
        proposed.root, "reset", "-q", "--mixed", "HEAD~1"
    )  # the own file is not in the history
    found = problems_of(proposed, None)
    assert any(
        "answers-own.toml:1: not committed, but answers-final.toml exists" in p
        for p in found
    )


def test_final_files_without_the_own_answers_are_a_problem(started, tmp_path):
    (started.coding / "answers-final.toml").write_text("x")
    (started.coding / "coding-final.html").write_text("x")
    assert problems_of(started, None) == [
        "regen/runs/study/coding/answers-final.toml:1: exists, but the own answers are not taken in",
        "regen/runs/study/coding/coding-final.html:1: exists, but the own answers are not taken in",
    ]


def test_check_follows_the_time_order_across_the_stages(complete):
    path = complete.coding / "answers-final.toml"
    early = path.read_text().replace(
        re.search(r'started_at = "([^"]+)"', path.read_text()).group(1), T0
    )
    path.write_text(early)
    complete.commit("answers-final.toml")
    found = problems_of(complete, None)
    assert any(
        "started_at is before the own answers were taken in and committed" in p
        for p in found
    )


def test_check_notices_a_final_page_or_answers_where_no_run_has_a_proposal(proposed):
    (proposed.coding / "proposals" / f"{RUN_NAME}.toml").unlink()
    (proposed.coding / "coding-final.html").write_text("x")
    assert problems_of(proposed, None) == [
        "regen/runs/study/coding/coding-final.html:1: exists, but no run has a proposal"
    ]


def test_another_version_checks_all_but_the_pages_and_refuses_page_and_intake(
    complete, tmp_path, monkeypatch
):
    proposal = complete.coding / "proposals" / f"{RUN_NAME}.toml"
    # the wording of the page changed after the session was started: its hash is another
    monkeypatch.setattr(coding, "page_sha256", lambda spec: "0" * 64)
    found = problems_of(complete, None)
    assert sum("page_sha256 is not that of the page" in p for p in found) == 2
    monkeypatch.setattr(_engine, "__version__", "9.9.9")
    found, notes = notes_of(complete)
    assert found == [] and len(notes) == 1
    assert f"started with babregen {__version__}" in notes[0]
    assert "this is babregen 9.9.9" in notes[0]
    assert f"check with babregen {__version__} for that" in notes[0]
    # what does not depend on the rendering is still checked
    proposal.write_text(
        proposal.read_text().replace("evaluations_total = ", "evaluations_total = 1")
    )
    assert problems_of(complete, None)
    with pytest.raises(ConfigurationError, match=f"use babregen {__version__}"):
        coding.page(complete.root, complete.coding)
    with pytest.raises(ConfigurationError, match=f"use babregen {__version__}"):
        coding.intake(complete.root, complete.coding, tmp_path / "x.toml")


def test_a_check_without_pages_or_answers_has_no_note_for_another_version(
    started, monkeypatch
):
    write_proposal(started)
    monkeypatch.setattr(_engine, "__version__", "9.9.9")
    assert notes_of(started) == ([], [])


def test_answers_that_a_second_commit_changed_are_named_whatever_they_hold_now(
    complete,
):
    """An answers file is committed once. One that was changed and committed again equals
    its committed version, so "changed since its commit" does not see it."""
    path = complete.coding / "answers-own.toml"
    before = path.read_text(encoding="utf-8")
    rel = path.relative_to(complete.root).as_posix()
    path.write_text(before.replace("fixture", "edited"), encoding="utf-8")
    git(complete.root, "commit", "-q", "-m", "the own answers, again", "--", rel)
    said = problems_of(complete, None)
    assert any(rel in p and "2 commits changed it" in p for p in said), said
    assert not any("changed since its commit" in p for p in said)
    path.write_text(before, encoding="utf-8")
    git(complete.root, "commit", "-q", "-m", "the own answers, as they were", "--", rel)
    said = problems_of(complete, None)
    assert [p for p in said if "answers-own.toml" in p] == [
        (
            f"{rel}:1: 3 commits changed it; an evidence file is committed once and "
            "never written again"
        )
    ]


def test_intake_archives_what_it_validated_or_nothing(started, tmp_path, monkeypatch):
    """A download that changes while it is taken in is not archived."""
    own_page(started)
    file = download(tmp_path, own_answers(started, page_hash(started, "own")))
    validated = file.read_bytes()
    real = coding._answer_problems

    def validate_and_replace(ctx, path, rel, want):
        problems = real(ctx, path, rel, want)
        file.write_bytes(validated + b"# a second download\n")
        return problems

    monkeypatch.setattr(coding, "_answer_problems", validate_and_replace)
    with pytest.raises(ConfigurationError, match="changed while it was taken in"):
        coding.intake(started.root, started.coding, file)
    assert not (started.coding / "answers-own.toml").exists()
    assert not [p for p in started.coding.iterdir() if p.name.startswith(".answers")]
    monkeypatch.setattr(coding, "_answer_problems", real)
    file.write_bytes(validated)
    problems, taken = coding.intake(started.root, started.coding, file)
    assert problems == [] and taken is not None
    assert (started.coding / "answers-own.toml").read_bytes() == validated


def test_the_comparison_with_the_proposal_is_given_again_after_the_final_answers(
    proposed, tmp_path
):
    # before the final answers nothing of a proposal is given
    assert coding.proposal_comparison(proposed.root, proposed.coding) == ""
    proposal = proposed.coding / "proposals" / f"{RUN_NAME}.toml"
    problems, taken = take_in_final(proposed, tmp_path, proposal)
    assert problems == [] and taken is not None
    again = coding.proposal_comparison(proposed.root, proposed.coding)
    assert again == taken.summary and MARKER not in again
    assert columns(again.splitlines()[1])[3:7] == [
        "generator error",
        "yes",
        "yes",
        "no",
    ]
    # a proposal that changed since the final answer is not the one that was shown
    proposal.write_text(
        proposal.read_text().replace(MARKER, MARKER + " changed"), encoding="utf-8"
    )
    cells = columns(
        coding.proposal_comparison(proposed.root, proposed.coding).splitlines()[1]
    )
    assert cells[1:4] == ["ambiguous knowledge", "generator error", "-"]
    assert cells[4:7] == ["yes", "no", "-"]
