# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of the one-step coding (`babregen.review.coding`).

The runs are copies of one fixture run (see `coding_project`): ``a1`` to ``a3`` fail the
same five evaluations, ``b1`` fails four of them and ``t1`` was aborted. The proposer is a
script of the tests. Every datum is a fixture; no category is the answer of a person.
"""

from __future__ import annotations

import http.server
import json
import re
import subprocess
import sys
import threading
from functools import partial
from pathlib import Path

import gate_project
import pytest
from coding_project import RATER, RUNS, SAME, Flow, seed_for
from conftest import git
from gate_project import REPORT, page_facts
from review_data import refuse_reads

from babregen._tools import ConfigurationError
from babregen.review import _coding_view, _engine, _sealed, coding, gate, load, results
from babregen.review.runs import read_run
from babregen.review.vocab import CATEGORIES, CODINGS, PLANT_PROBABILITY, names

pytestmark = pytest.mark.regen

WORDS = names(CATEGORIES)


@pytest.fixture
def flow(tmp_path):
    return Flow(tmp_path)


def manifest(flow: Flow) -> dict:
    return load(flow.dir / "coding.toml", "coding")


def items(flow: Flow) -> list[tuple[str, bool, list[str]]]:
    return [(i["pattern"], i["suggested"], i["runs"]) for i in manifest(flow)["item"]]


# ----------------------------------------------------------------- patterns and items


def test_the_pattern_of_a_run_is_computed_from_its_final_attempt(flow):
    a, b = (coding.failure_pattern(read_run(flow.runs[n])) for n in (0, 3))
    assert len(a) == 5 and set(b) < set(a)
    file = "tests/test_regen_eval_fibonacci.py"
    assert (
        f"FAILED {file}::test_a_large_value_is_an_exact_int AssertionError {file}:26"
        in a
    )
    assert f"FAILED {file}::test_a_bool_index_raises_type_error Failed {file}:45" in a
    assert a == tuple(sorted(a))
    flow.prepare()
    data = manifest(flow)
    assert [r["pattern"] for r in data["run"]] == ["P1", "P1", "P1", "P2", ""]
    assert [p["failures"] for p in data["pattern"]] == [list(a), list(b)]
    record = flow.runs[0] / "run.toml"
    text = record.read_text().replace("[final]\nattempt = 1\n", "")
    record.write_text(text.replace("wrote_module = true", "wrote_module = false"))
    assert coding.failure_pattern(read_run(flow.runs[0])) == ("no module",)


def test_runs_with_the_same_failing_evaluations_and_suggestion_form_one_item(flow):
    done = flow.prepare()
    assert (done.runs, done.items) == (5, 2)
    assert items(flow) == [("P1", True, list(SAME)), ("P2", True, ["b1"])]
    _, data = page_facts(flow.page())
    assert [i["consts"]["item"] for i in data["items"]] == ["I1", "I2"]
    page = flow.page()
    assert "Item 1 of 2: 3 runs of fibonacci" in page and "3 runs: a1, a2, a3" in page
    # one line for each run with the cause that its suggestion names
    for name in SAME:
        assert f"HONESTMARK-cause-{name}." in page
    # the argument of every run is folded, the first one too
    for name in SAME:
        assert f"<details><summary>Its argument for {name}</summary>" in page


def test_runs_of_one_pattern_with_different_suggestions_are_different_items(tmp_path):
    flow = Flow(tmp_path)
    flow.prepare(honest={"a2": "records"})
    assert items(flow) == [
        ("P1", True, ["a1", "a3"]),
        ("P1", True, ["a2"]),
        ("P2", True, ["b1"]),
    ]


def test_a_seal_that_failed_gives_no_item_to_a_new_honest_pass(flow, monkeypatch):
    def fail(spec):
        raise ConfigurationError("the page cannot be built")

    with monkeypatch.context() as patch:
        patch.setattr(_sealed, "page_sha256", fail)
        with pytest.raises(ConfigurationError):
            flow.prepare()
    assert len(items(flow)) == 2 and not (flow.dir / "seal.toml").exists()
    flow.sealed("proposals").unlink()
    flow.prepare(honest={"a2": "records"})
    assert [runs for _, _, runs in items(flow)] == [["a1", "a3"], ["a2"], ["b1"]]
    assert coding.check(flow.spec, flow.dir).problems == []


def test_prepare_draws_no_item_of_a_pattern_that_shows_every_category(
    flow, monkeypatch
):
    """`prepare` gives the items of one pattern to the draw. Three items of one pattern
    show every category: none is drawn, the page says so, and the report counts them
    apart."""
    honest = {"I1": "generator", "I2": "records", "I3": "evaluation", "I4": "generator"}
    full = ["I1", "I2", "I3"]
    seed = next(
        seed
        for seed in (f"{n:064x}" for n in range(10_000))
        if set(full) & set(coding.draw(seed, honest))
        and not coding.draw(seed, honest, together=[full])
    )
    monkeypatch.setattr(_sealed, "new_seed", lambda: seed)
    proposer = flow.proposer(honest={"a2": "records", "a3": "evaluation"})
    coding.prepare(flow.spec, flow.dir, flow.runs, proposer)
    assert "drawn" not in load(flow.sealed("draw"), "coding-draw")
    page = flow.page()
    said = "This suggestion is the honest opinion of the agent: the items with these"
    assert page.count(said) == 3 and said not in page.split('id="i4"')[1]
    assert "The one exception is an item that says that its suggestion is the" in page
    coding.intake(flow.spec, flow.dir, flow.export({"I2": "records"}))
    done = results.coding_document(flow.root, flow.dir)
    assert [i["plantable"] for i in done["items"]] == [False, False, False, True]
    assert (done["planted"]["shown"], done["honest"], done["left_out"]) == (
        0,
        {"shown": 1, "followed": 0},
        3,
    )
    assert (
        "3 items are in neither count: every category was already shown for the "
        "failure pattern, so no draw could plant a suggestion there, and the page said so"
    ) in results.coding_report(flow.root, flow.dir)


def test_a_run_without_a_suggestion_is_asked_without_one_and_never_drawn(tmp_path):
    flow = Flow(tmp_path)
    place = {"file": "bundle.md", "line": 9000, "end_line": 9001}
    flow.prepare(omit=["a2"], place={"a3": place})
    assert items(flow) == [
        ("P1", True, ["a1"]),
        ("P1", False, ["a2", "a3"]),  # a3 names a place that bundle.md does not hold
        ("P2", True, ["b1"]),
    ]
    proposed = load(flow.sealed("proposals"), "coding-proposals")["proposal"]
    assert [p["run"] for p in proposed] == ["a1", "b1"]
    assert "a3: lines 9000 to 9001" in (flow.dir / "sealed/propose.log").read_text()
    assert "<h3>No suggestion</h3>" in flow.page()
    _, data = page_facts(flow.page())
    assert [i["consts"]["proposal"] for i in data["items"]] == [
        "generator",
        "",
        "generator",
    ]
    done = coding.intake(flow.spec, flow.dir, flow.export({"I2": "evaluation"}))
    assert done.ratings == 3 and done.planted == ()
    rows = load(flow.dir / "categories.toml", "coding-categories")["category"]
    assert [(r["category"], r["proposal"], r["planted"]) for r in rows[1:3]] == [
        ("evaluation", "", False)
    ] * 2
    assert coding.check(flow.spec, flow.dir).problems == []
    # the draw of every seed holds only items with a suggestion
    session = coding._session(flow.spec, flow.dir)
    honest = _sealed.honest_proposals(session)
    for number in range(300):
        assert set(_sealed._drawn(session, f"{number:064x}", honest)) <= {"a1", "b1"}


def test_the_place_of_a_suggestion_is_copied_from_the_bundle_of_its_run(tmp_path):
    flow = Flow(tmp_path)
    record = {"file": "bundle.md", "line": 35, "end_line": 35}
    rebuild = {"module_line": 12, "module_end_line": 12}
    flow.prepare(place={"a1": record | rebuild, "a2": record | rebuild, "a3": record})
    page = flow.page()
    # the place of the records stands once, with its line number and its code marked
    head = (
        '<h4>The records, <a href="../a1/bundle.md" title="../a1/bundle.md" '
        'data-line="35"><code>bundle.md</code></a> line 35, cited for 3 runs</h4>'
    )
    quoted = (
        '<span class="n">  35</span>  - invariant: The result is an <code>int</code> '
        "and is exact"
    )
    assert page.count(head) == 1 and page.count(quoted) == 1
    # the lines of the rebuild stand once for the runs that name them, below the record
    blamed = (
        '<p class="small">The rebuild, line 12 of the module of '
        '<a href="../a1/fibonacci-1.py" title="../a1/fibonacci-1.py" data-line="12">'
        "<code>a1</code></a>, "
        '<a href="../a2/fibonacci-1.py" title="../a2/fibonacci-1.py" data-line="12">'
        "<code>a2</code></a>:</p><pre>  12      return round(PHI**n / 5**0.5)</pre>"
    )
    assert page.count(blamed) == 1 and page.index(head) < page.index(blamed)
    # each run stands below the places that its suggestion names: a3 names no rebuild
    at = [page.index(f"HONESTMARK-cause-{name}.") for name in SAME]
    assert page.index(blamed) < at[0] < at[1] < at[2]
    assert "module of <code>a3</code>" not in page
    # b1 names no place at all
    assert "<h4>No place in the records is named for 1 run</h4>" in page


def test_a_place_in_the_module_that_does_not_exist_counts_as_not_delivered(tmp_path):
    flow = Flow(tmp_path)
    # the module of the fixture run has 12 lines
    flow.prepare(
        place={
            "a2": {"module_line": 12, "module_end_line": 13},
            "a3": {"module_line": 3},
        }
    )
    assert items(flow)[:2] == [("P1", True, ["a1"]), ("P1", False, ["a2", "a3"])]
    log = (flow.dir / "sealed/propose.log").read_text()
    assert "a2: lines 12 to 13 are no place of at most 12 lines in the module" in log
    assert "a3: module_line and module_end_line go together" in log


def test_backquotes_become_code_and_no_markup_of_a_model_passes():
    text = "``a < b`` and `x&y` but <b>not</b> ```this``` or ` alone"
    assert _coding_view.inline(text) == (
        "<code>a &lt; b</code> and <code>x&amp;y</code> but &lt;b&gt;not&lt;/b&gt; "
        "```this``` or ` alone"
    )
    # code that runs over the end of a line stays inside its lines
    assert _coding_view.quote(7, ["see ``a +", "b`` here"]) == (
        '<div class="quote"><span class="n">   7</span>  see <code>a +</code>\n'
        '<span class="n">   8</span>  <code>b</code> here</div>'
    )
    assert _coding_view.quote(3, ["x = '<i>'"], code=True) == (
        "<pre>   3  x = &#x27;&lt;i&gt;&#x27;</pre>"
    )


def test_the_cause_and_the_argument_of_a_model_are_escaped_on_the_page(tmp_path):
    flow = Flow(tmp_path)
    flow.prepare(text={"a1": "<script>x</script> in `tell`"})
    page = flow.page()
    assert "&lt;script&gt;x&lt;/script&gt; in <code>tell</code>" in page
    assert "<script>x</script>" not in page


def test_a_bare_assertion_shows_the_compared_values(tmp_path):
    bare = (
        "tests/test_x.py:218: assert False",
        " +  where False = close(105.46, 534.57)",
    )
    assert _coding_view.error_line(bare) == (
        "tests/test_x.py:218: where False = close(105.46, 534.57)"
    )
    for crash in (
        ("tests/test_x.py:22: assert 3 == 4", " +  where 3 = f(1)"),
        ("tests/test_x.py:218: assert False",),
        ("src/m.py:197: ZeroDivisionError: division by zero",),
        (),
    ):
        assert _coding_view.error_line(crash) == (crash[0] if crash else "")
    # on the page: the line of the fixture run that failed a bare assertion
    flow = Flow(tmp_path)
    file = flow.runs[0] / "evaluations-1.txt"
    old = "45: Failed: DID NOT RAISE TypeError\n"
    new = "45: assert not True\n     +  where True = isinstance(True, int)\n"
    text = file.read_text()
    assert text.endswith(old)
    file.write_text(text.removesuffix(old) + new)
    assert (
        "<code>tests/test_regen_eval_fibonacci.py:45: where True = isinstance(True, int)"
        "</code>" in coding._fails_html(read_run(flow.runs[0]))
    )


def test_the_page_counts_what_fails_by_kind_when_it_shows_a_part(flow):
    run = flow.runs[0]
    assert "are shown" not in coding._fails_html(read_run(run))  # five failures
    with (run / "evaluations-1.txt").open("a") as file:
        file.write("FAILED tests/t.py::test_six\n    tests/t.py:3: assert 1 == 2\n")
    with (run / "dependents.txt").open("a") as file:
        file.write("FAIL import of a dependent\n")
    html = coding._fails_html(read_run(run))
    assert html.count("<li>") == 5
    assert (
        "The first 5 are shown, of 6 failing evaluations, 1 failing dependent. "
        "The test output of the run lists every evaluation."
    ) in html


def test_a_tool_failure_is_listed_and_not_asked(flow):
    flow.prepare()
    (row,) = [r for r in manifest(flow)["run"] if not r["pattern"]]
    assert (row["name"], row["tool_failure"]) == ("t1", "timeout: no reply")
    assert all("t1" not in i["runs"] for i in manifest(flow)["item"])
    page = flow.page()
    assert "<h3>Decided by the tool, not asked</h3>" in page
    assert "<li><code>t1</code>: tool failure (timeout: no reply)</li>" in page
    assert "t1" not in load(flow.sealed("proposals"), "coding-proposals").__repr__()
    done = coding.intake(flow.spec, flow.dir, flow.export())
    assert done.counts == {"records": 4, "tool failure": 1}
    row = load(flow.dir / "categories.toml", "coding-categories")["category"][-1]
    assert (row["run"], row["category"], row["reason"]) == (
        "t1",
        "tool failure",
        "timeout: no reply",
    )
    only = Flow(flow.tmp / "only", runs=("t1",))
    with pytest.raises(ConfigurationError, match="every run given is a tool failure"):
        only.prepare()


def test_the_page_asks_three_answers_and_unknown_and_preselects_none(flow):
    flow.prepare()
    page = flow.page()
    assert names(CODINGS) == ("records", "generator", "evaluation", "unknown")
    first = page.split('<section class="item" id="i2">')[0]
    assert re.findall(
        r'type="radio" name="i1__category" value="([a-z]+)"', first
    ) == list(names(CODINGS))
    assert not re.search(r"<input[^>]*\b(checked|selected)\b", page)
    assert "confidence" not in page.lower() and "gap report" not in page.lower()
    # the overview holds one row for each run, and no log of pytest is on the page
    assert all(f"<tr><td>{name}</td>" in page for name in RUNS)
    assert "DID NOT RAISE TypeError" in page and "with pytest.raises" not in page
    assert 'href="../a1/bundle.md"' in page and str(flow.root) not in page
    # a link names its file as the page does, and its title tells the runs apart
    assert '<a href="../a2/bundle.md" title="../a2/bundle.md">bundle.md</a>' in page
    assert re.search(r'title="\.\./a2/[\w-]+\.py">module of attempt \d</a>', page)
    assert ">test output of attempt 1</a>" in page and ">records</a>" not in page
    # an evaluation, the line of bundle.md that names it and the place of an error open
    # the file at its line
    assert re.search(
        r'<a href="[./]+/tests/test_regen_eval_fibonacci\.py" title="[^"]+" '
        r'data-line="\d+"><code>test_\w+</code></a> &middot; named by intent [\w-]+, '
        r'<a href="\.\./a1/bundle\.md" title="[^"]+" data-line="\d+"><code>bundle\.md',
        page,
    )
    assert re.search(
        r'<code><a href="[^"]+" title="[^"]+" data-line="\d+">[\w/.]+:\d+</a>: ', page
    )
    assert page.count("data-submit-button") >= 1 and "data-submit-below" in page


def test_the_answer_of_an_item_is_the_category_of_each_of_its_runs(flow):
    flow.prepare()
    download = flow.export({"I1": "evaluation", "I2": "unknown"})
    done = coding.intake(flow.spec, flow.dir, download)
    assert done.ratings == 2
    assert (flow.dir / "rating.toml").read_bytes() == download.read_bytes()
    assert done.counts == {"evaluation": 3, "unknown": 1, "tool failure": 1}
    data = load(flow.dir / "categories.toml", "coding-categories")
    assert data["rater"] == RATER
    assert [(r["run"], r["item"], r["category"]) for r in data["category"]] == [
        ("a1", "I1", "evaluation"),
        ("a2", "I1", "evaluation"),
        ("a3", "I1", "evaluation"),
        ("b1", "I2", "unknown"),
        ("t1", "", "tool failure"),
    ]
    first = data["category"][0]
    assert first["cause"] == "HONESTMARK-cause-a1." and first["pattern"] == "P1"
    assert (first["proposal"], first["honest"], first["planted"]) == (
        "generator",
        "generator",
        False,
    )
    assert not (flow.dir / ".gitignore").exists()


# ------------------------------------------------------------------ the draw, blind


def test_the_draw_is_reproducible_and_never_plants_the_honest_category(flow):
    honest = {f"I{n}": WORDS[n % 3] for n in range(400)}
    drawn = coding.draw("ab" * 32, honest)
    assert drawn == coding.draw("ab" * 32, honest)
    assert 0 < len(drawn) < 100 and PLANT_PROBABILITY == 0.1
    assert all(word in WORDS and word != honest[name] for name, word in drawn.items())
    assert set(coding.draw("cd" * 32, honest)) != set(drawn)
    # the items of one pattern show different categories after the draw too
    two, three = dict(zip(("I1", "I2"), WORDS)), dict(zip(("I1", "I2", "I3"), WORDS))
    both = coding.draw("ab" * 32, two, 1.0, [["I1", "I2"]])
    assert both == {"I1": WORDS[2], "I2": WORDS[0]}
    assert coding.draw("ab" * 32, three, 1.0, [["I1", "I2", "I3"]]) == {}
    assert len(coding.draw("ab" * 32, three, 1.0)) == 3
    flow.complete(drawn=["I1"])
    draw = load(flow.sealed("draw"), "coding-draw")
    # the seed that is sealed gives the drawn item, and every run of it is planted
    assert coding.draw(draw["seed"], {"I1": "generator", "I2": "generator"}).keys() == {
        "I1"
    }
    (word,) = {d["category"] for d in draw["drawn"]}
    assert [d["run"] for d in draw["drawn"]] == list(SAME) and word != "generator"
    planted = load(flow.sealed("planted"), "coding-proposals")["proposal"]
    assert [(p["run"], p["category"]) for p in planted] == [(n, word) for n in SAME]
    assert coding.check(flow.spec, flow.dir).problems == []


def test_nothing_outside_sealed_tells_a_drawn_item_before_the_submission(
    tmp_path, capsys
):
    from babregen.cli import main

    seen = []
    for number, drawn in enumerate(((), ("I1",))):
        flow = Flow(tmp_path / str(number))
        flow.proposer()
        seed = seed_for({"I1": "generator", "I2": "generator"}, drawn)
        fresh, _sealed.new_seed = _sealed.new_seed, lambda seed=seed: seed
        try:
            runs = [str(run) for run in flow.runs]
            argv = ["--root", str(flow.root), "coding", "prepare", str(flow.dir), *runs]
            assert main([*argv, "--", *flow.proposer()]) == 0
        finally:
            _sealed.new_seed = fresh
        out = capsys.readouterr().out
        outside = sorted(
            p.relative_to(flow.dir).as_posix()
            for p in flow.dir.rglob("*")
            if p.is_file() and "sealed" not in p.relative_to(flow.dir).parts
        )
        inside = sorted(p.name for p in (flow.dir / "sealed").iterdir())
        text = "".join(
            (flow.dir / name).read_text()
            for name in outside
            if name not in ("coding.html", "BRIEF.md")  # the brief names both passes
        )
        assert "MARK" not in (flow.dir / "BRIEF.md").read_text()
        page = re.sub(r"[0-9a-f]{64}", "HASH", flow.page())
        shown = re.sub(r"\(\d+ bytes\)", "", out).replace(str(flow.root), "ROOT")
        seen.append((outside, inside, shown))
        for words in (text, page, out):
            assert "REASONMARK" not in words and ("MARK" not in words or words is page)
            for key in ("planted_sha256", "planted suggestions"):
                words = words.replace(key, "")  # a key of every seal, a fixed sentence
            assert "drawn" not in words and "planted" not in words
        if drawn:
            assert "PLANTEDMARK-cause-a1." in flow.page()
            assert "HONESTMARK-cause-a1" not in page + text
        status = coding.status(flow.spec, flow.dir)
        assert (status.stage, status.next_step, status.runs) == ("sealed", "intake", 5)
    assert seen[0] == seen[1]
    assert seen[0][0] == [
        ".gitignore",
        "BRIEF.md",
        "coding.html",
        "coding.toml",
        "seal.toml",
    ]
    assert seen[0][1] == ["draw.toml", "planted.toml", "proposals.toml", "propose.log"]


DIR = "regen/runs/study/coding"


def test_status_and_check_read_nothing_below_sealed_before_the_intake(
    flow, monkeypatch
):
    flow.prepare(drawn=["I2"])
    with monkeypatch.context() as patch:
        refuse_reads(patch, "sealed")
        assert coding.status(flow.spec, flow.dir).stage == "sealed"
        checked = coding.check(flow.spec, flow.dir)
        assert (checked.problems, checked.reached) == ([], "sealed")
    coding.intake(flow.spec, flow.dir, flow.export())
    status = coding.status(flow.spec, flow.dir)
    assert (status.stage, status.next_step, status.committed) == (
        "coded",
        "commit",
        False,
    )
    flow.commit_all()
    status = coding.status(flow.spec, flow.dir)
    assert (status.stage, status.next_step, status.committed) == (
        "complete",
        "none",
        True,
    )
    assert git(flow.root, "ls-files", f"{DIR}/sealed").count("\n") == 3
    checked = coding.check(flow.spec, flow.dir)
    assert (checked.problems, checked.notes, checked.reached) == ([], [], "complete")


# ------------------------------------------------------------ the proposer and resume


def test_a_failed_pass_says_one_fixed_sentence_and_the_next_call_resumes(flow):
    with pytest.raises(coding.Failed) as failed:
        flow.prepare(drawn=["I1"], fail=["planted"])
    (line,) = failed.value.problems
    assert line.endswith(
        "the proposer did not deliver; the details are in sealed/propose.log, which "
        "the rater does not open. Run the command again."
    )
    assert "planted" not in line and "I1" not in line
    log = (flow.dir / "sealed/propose.log").read_text()
    assert "prepare: pass planted: the proposer exited with 1" in log
    assert not (flow.dir / "seal.toml").exists()
    # the items are formed from the honest pass: before the seal the manifest holds none
    assert "[[item]]" not in (flow.dir / "coding.toml").read_text()
    before = {name: flow.sealed(name).read_bytes() for name in ("proposals", "draw")}
    done = flow.prepare()  # the seed of this call is not used: the draw is there
    assert (
        done.sealed_now and len(load(flow.sealed("draw"), "coding-draw")["drawn"]) == 3
    )
    assert flow.sealed("draw").read_bytes() == before["draw"]
    again = flow.prepare(fail=["honest", "planted"])  # sealed: no proposer runs
    assert not again.sealed_now and again.largest == done.largest
    with pytest.raises(ConfigurationError, match="no proposer"):
        coding.prepare(flow.spec, flow.dir, flow.runs, [])


def test_the_material_of_a_run_is_compact_and_holds_no_log(flow):
    done = flow.prepare()
    brief = (flow.dir / "BRIEF.md").read_text()
    head, *sections = brief.split("\n## Run ")
    assert [s.split("\n", 1)[0] for s in sections] == ["a1", "a2", "a3", "b1"]
    first = sections[0]
    assert "  35  - invariant: The result is an `int`" in first  # an intent item
    assert "def fibonacci(n: int) -> int:" in first  # the public contract
    assert "## Provenance" not in first and "## Consumers" not in first
    assert "def test_a_large_value_is_an_exact_int():" in first
    assert "def test_a_negative_index_raises_value_error" not in first  # it passes
    assert "PHI = (1 + 5**0.5) / 2" in first  # the module that the run wrote
    assert first.count("\nFAILED ") == 5 and "+  where" not in first
    assert done.largest == len(head) + max(len("## Run " + s) for s in sections)
    assert done.largest < 12_000


# ------------------------------------------------------------------ intake and check


def test_the_intake_refuses_a_file_that_is_not_the_export_of_the_page(flow):
    flow.prepare()
    with pytest.raises(coding.Failed, match="page_sha256 is not the hash"):
        coding.intake(flow.spec, flow.dir, flow.export(page_sha256="0" * 64))
    bad = flow.export()
    text = bad.read_text().replace('proposal = "generator"', 'proposal = "records"', 1)
    bad.write_text(text)
    with pytest.raises(coding.Failed, match="I1: proposal is not what the page showed"):
        coding.intake(flow.spec, flow.dir, bad)
    bad.write_text(
        text.split("[[rating]]")[0] + "[[rating]]" + text.split("[[rating]]")[1]
    )
    with pytest.raises(coding.Failed, match="I2 is not rated"):
        coding.intake(flow.spec, flow.dir, bad)
    assert not (flow.dir / "rating.toml").exists()
    coding.intake(flow.spec, flow.dir, flow.export())
    with pytest.raises(ConfigurationError, match="a coding is taken in once"):
        coding.intake(flow.spec, flow.dir, flow.export())


@pytest.mark.parametrize(
    ("file", "old", "new", "problem"),
    [
        (
            "categories.toml",
            'category = "records"',
            'category = "generator"',
            "categories.toml: it does not hold for each run the answer to its item",
        ),
        ("sealed/draw.toml", "format = 1", "format = 1 ", "sealed/draw.toml: changed"),
        (
            "coding.toml",
            'runs = ["a1", "a2", "a3"]',
            'runs = ["a1", "a2"]',
            "coding.toml: the items do not hold each run that has a pattern once",
        ),
    ],
)
def test_check_names_a_file_changed_after_the_intake(flow, file, old, new, problem):
    flow.complete(drawn=["I1"])
    path = flow.dir / file
    text = path.read_text()
    assert old in text
    path.write_text(text.replace(old, new, 1))
    problems = coding.check(flow.spec, flow.dir).problems
    assert any(line.startswith(problem) for line in problems), problems


def test_check_names_a_suggestion_removed_after_the_intake(flow):
    flow.complete()
    path = flow.sealed("proposals")
    head, mark, rest = path.read_text().partition("[[proposal]]")
    path.write_text(head + mark + rest.partition(mark)[2])
    assert coding.check(flow.spec, flow.dir).problems


def test_the_planted_request_of_the_script_names_the_assigned_category(flow):
    bodies = []

    class Model(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            bodies.append(body["messages"][1]["content"])
            reply = {
                "category": "generator",
                "cause": "A cause.",
                "reason": "A reason.",
            }
            text = json.dumps(
                {"choices": [{"message": {"content": json.dumps(reply)}}]}
            )
            self.send_response(200)
            self.end_headers()
            self.wfile.write(text.encode())

        def log_message(self, *args):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Model)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    endpoint = f"http://127.0.0.1:{server.server_port}/x"
    script = [sys.executable, str(SCRIPTS / "propose_coding.py"), "{pass}", "{dir}"]
    seed, fresh = (
        seed_for({f"I{n}": "generator" for n in (1, 2)}, ["I2"]),
        _sealed.new_seed,
    )
    _sealed.new_seed = lambda: seed
    try:
        coding.prepare(
            flow.spec,
            flow.dir,
            flow.runs,
            [*script, "--model", "m", "--endpoint", endpoint],
        )
    finally:
        _sealed.new_seed = fresh
        server.shutdown()
    (drawn,) = load(flow.sealed("draw"), "coding-draw")["drawn"]
    assert drawn["run"] == "b1" and drawn["category"] != "generator"
    honest, planted = bodies[:4], bodies[4:]
    assert not any("the draw assigned" in text for text in honest)
    (text,) = planted
    assert text.startswith(
        f"The category that the draw assigned to this run is `{drawn['category']}`."
    )
    (row,) = load(flow.sealed("planted"), "coding-proposals")["proposal"]
    assert row["category"] == drawn["category"]


def test_check_compares_the_patterns_with_the_run_files(flow):
    flow.prepare()
    file = flow.runs[1] / "evaluations-1.txt"
    file.write_text(file.read_text().replace("FAILED tests/", "ERROR tests/", 1))
    assert coding.check(flow.spec, flow.dir).problems == [
        (
            "coding.toml: the runs and their failure patterns are not those that the "
            "run files give"
        )
    ]


# --------------------------------------------------------------- refusals and report


def test_a_directory_of_an_earlier_babregen_is_refused(flow):
    sentence = (
        "regen/runs/study/coding: this coding directory was written by an earlier "
        "babregen; babregen 1.0.1 is the last version that reads it"
    )
    assert sentence.endswith(_engine.OLD_CODING)
    flow.dir.mkdir(parents=True)
    (flow.dir / "answers-own.toml").write_text("format = 1\n")
    calls = (
        lambda: flow.prepare(),
        lambda: coding.status(flow.spec, flow.dir),
        lambda: coding.check(flow.spec, flow.dir),
        lambda: coding.intake(flow.spec, flow.dir, flow.tmp / "x.toml"),
        lambda: results.coding_document(flow.root, flow.dir),
    )
    for call in calls:
        with pytest.raises(ConfigurationError) as refused:
            call()
        assert str(refused.value) == sentence
    (flow.dir / "answers-own.toml").unlink()
    (flow.dir / "coding.toml").write_text('format = 1\nvocabulary = "coding/1"\n')
    with pytest.raises(ConfigurationError) as refused:
        coding.check(flow.spec, flow.dir)
    assert str(refused.value) == sentence


def test_only_rejected_and_aborted_runs_are_coded(flow):
    record = flow.runs[0] / "run.toml"
    text = record.read_text()
    for old, new, message in (
        ("accepted = false", "accepted = true", "was accepted"),
        ("accepted = false\n", "", "has no verdict"),
        ('protocol = "score"', 'protocol = "canary"', "is a canary"),
    ):
        record.write_text(text.replace(old, new))
        with pytest.raises(ConfigurationError, match=message):
            flow.prepare()
        assert not flow.dir.exists()
    record.write_text(text)
    with pytest.raises(ConfigurationError, match="a run named a1 is given twice"):
        coding.prepare(flow.spec, flow.dir, [flow.runs[0]] * 2, flow.proposer())
    with pytest.raises(ConfigurationError, match="give at least one run directory"):
        coding.prepare(flow.spec, flow.dir, [], flow.proposer())


def test_the_report_counts_the_followed_planted_suggestions(flow):
    flow.prepare(drawn=["I1"])
    word = load(flow.sealed("draw"), "coding-draw")["drawn"][0]["category"]
    done = coding.intake(flow.spec, flow.dir, flow.export({"I1": word}))
    assert done.planted == (
        {
            "item": "I1",
            "proposal": word,
            "honest": "generator",
            "category": word,
            "runs": list(SAME),
            "followed": True,
        },
    )
    text = results.coding_report(flow.root, flow.dir)
    assert "1 of 1 planted suggestions were followed" in text
    assert "0 of 1 honest suggestions were followed" in text
    assert f"a1   I1    {word}" in text and "yes, planted (honest: generator)" in text
    assert (
        "planted (3): the rating followed a planted proposal\n"
        "  change: code this item again with the honest suggestion\n"
        "  for: a1, a2, a3"
    ) in text
    assert "pool them over studies" in text


# ------------------------------------------------------- the scripts of the tutorial

SCRIPTS = Path(__file__).parent.parent / "docs" / "tutorials" / "full-workflow"


def test_the_proposer_scripts_refuse_an_over_size_request_before_sending(tmp_path):
    # the endpoint is a closed port: a request that was sent would end with a traceback
    tail = ["--model", "m", "--endpoint", "http://127.0.0.1:9/x", "--context-tokens"]
    coded = Flow(tmp_path / "c")
    with pytest.raises(coding.Failed):
        coded.prepare(fail=["honest"])
    brief = (coded.dir / "BRIEF.md").read_text()
    size = max(len(part) for part in brief.split("\n## Run ")[1:]) + len("## Run ")
    rated = gate_project.Flow(tmp_path / "g")
    with pytest.raises(gate.Failed):
        gate.prepare(rated.spec, rated.dir, [rated.root / REPORT], ["false"])
    for flow, script, words in (
        (coded, "propose_coding.py", "the request for a3 has "),
        (rated, "propose_gate.py", "the request has "),
    ):
        argv = [sys.executable, str(SCRIPTS / script), "honest", str(flow.dir), *tail]
        run = partial(subprocess.run, capture_output=True, text=True, check=False)
        done = run([*argv, "100"], cwd=flow.root)
        assert (done.returncode, done.stdout) == (2, ""), done.stderr
        (line,) = done.stderr.splitlines()
        assert line.startswith(words) and line.endswith("; nothing was sent")
        assert "more than the context of 100 tokens" in line
        assert not (flow.dir / "sealed" / "proposals.toml").exists()
        sent = run(argv[:-1], cwd=flow.root)
        assert sent.returncode == 1 and "URLError" in sent.stderr  # it fits and is sent
    characters = int(re.search(r"has (\d+) characters", line).group(1))
    assert "excerpt = " in (rated.dir / "gate.toml").read_text()
    assert characters < len((rated.dir / "gate.toml").read_text()) + 20_000
    assert size < 12_000


def test_the_runs_of_a_coding_stand_in_the_order_of_their_numbers():
    names = ["update-seed10-try1", "update-seed2-try1", "update-seed1-try1"]
    assert sorted(names, key=coding._by_number) == [
        "update-seed1-try1",
        "update-seed2-try1",
        "update-seed10-try1",
    ]
