# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of the gate (`babregen.review.gate`).

They run on temporary git repositories (one with a bare remote for the push rule). Every
datum is a fixture: the rater is ``fixture-rater``, the proposals carry markers.
"""

from __future__ import annotations

import re
import tomllib

import pytest
from conftest import git
from gate_project import (
    DIR,
    MODULE,
    REPORT,
    UNIT,
    Flow,
    mutation_report,
    page_facts,
    sha,
)
from test_regen_eval_review_page import needs_node, run_node

from babregen import __version__
from babregen._tools import ConfigurationError
from babregen.judge import utc_now
from babregen.review import _engine, dump, gate, load
from babregen.review.vocab import drawn_count

pytestmark = pytest.mark.regen


@pytest.fixture
def flow(tmp_path):
    return Flow(tmp_path)


def page_text(flow: Flow, stage: str) -> str:
    return (flow.dir / f"gate-{stage}.html").read_text(encoding="utf-8")


# --- start ------------------------------------------------------------------------------


def test_start_writes_the_survivors_with_the_enclosing_definition_and_marked_lines(
    flow,
):
    assert flow.start() == gate.Started(1, 3)
    data = load(flow.dir / "gate.toml", "gate")
    assert [s["id"] for s in data["survivor"]] == ["M002", "M003", "M004"]
    assert data["report"][0]["path"] == REPORT
    first = data["survivor"][0]  # a + b in add(): the whole function, line 6 marked
    assert (
        "key" not in first and "first_line" not in first
    )  # both follow from other keys
    assert (first["unit"], first["id"]) == (UNIT, "M002")
    lines = first["excerpt"].splitlines()
    assert lines[0].startswith("     4  def add(")
    assert [ln for ln in lines if ln.startswith(">")] == [
        "> " + "   6      return a + b"
    ]
    assert "-    return a + b\n+    return a - b" in first["diff"]
    for name in ("BRIEF-first.md", "BRIEF-second.md"):
        assert (flow.dir / name).is_file()
    assert (flow.dir / ".gitignore").read_text() == "sealed/\n"
    assert (flow.dir / "sealed").is_dir()


def test_the_excerpt_numbers_the_lines_of_a_module_with_a_form_feed_as_the_syntax_tree_does():
    source = 'X = "a\x0cb"\n\ndef f():\n    return 1\n'
    first, text = gate.excerpt(source, 4, 4)
    assert first == 3
    assert text.split("\n") == ["     3  def f():", ">    4      return 1"]


def test_a_line_is_reached_from_the_public_names_that_call_its_function_by_name():
    source = (
        "def _inner(k):\n    return k\n\n"
        "def _middle(k):\n    return _inner(k)\n\n"
        "def f(n):\n    return _middle(n)\n\n"
        "def g(n):\n    return n\n\n"
        "X = 1\n"
    )
    assert gate.reached_from(source, 2, ["f", "g"]) == [["f", "_middle", "_inner"]]
    assert gate.reached_from(source, 11, ["f", "g"]) == [["g"]]
    # a line outside every function, and a function that no public name calls
    assert gate.reached_from(source, 13, ["f", "g"]) == []
    assert gate.reached_from(source, 2, ["g"]) == []


def test_the_excerpt_shows_the_method_not_the_class_and_a_window_for_a_module_statement():
    source = (
        "X = 1\n\nclass K:\n    A = 2\n\n    def f(self):\n        return 1\n\n"
        "    def g(self):\n        return 2\n\nY = 3\n"
    )
    assert gate.excerpt(source, 7, 7)[0] == 6
    assert gate.excerpt(source, 10, 10)[0] == 9
    first, text = gate.excerpt(source, 12, 12)  # module level: a window
    assert first == 4 and text.splitlines()[-1].startswith(">   12  Y = 3")
    assert (
        gate.excerpt(source, 4, 4)[0] == 1
    )  # class attribute: a window, not the class


def test_the_briefs_name_no_study_version_or_path(flow):
    flow.start()
    for name in ("BRIEF-first.md", "BRIEF-second.md"):
        text = (flow.dir / name).read_text(encoding="utf-8")
        assert "gate.toml" in text and "sealed/" in text
        for banned in ("spotregen", "babregen-archive", "v0.", "context.py", "/Users"):
            assert banned not in text
        assert re.search(r"\bformat = 1\b", text)


def test_start_refuses_a_file_without_format(flow):
    path = flow.root / REPORT
    path.write_text(
        re.sub(r"^format = 1\n", "", path.read_text(), flags=re.MULTILINE),
        encoding="utf-8",
    )
    with pytest.raises(ConfigurationError, match="no `format` key"):
        flow.start()
    assert not flow.dir.exists()


def test_start_refuses_a_module_whose_hash_differs(flow):
    path = flow.root / REPORT
    data = load(path, "mutation")
    path.write_text(
        dump("mutation", {**data, "module_sha256": "9" * 64}), encoding="utf-8"
    )
    with pytest.raises(ConfigurationError, match="module_sha256 differs"):
        flow.start()
    assert not flow.dir.exists()


def test_start_reads_the_module_at_base_when_the_working_tree_moved_on(flow):
    module = flow.root / MODULE
    module.write_text(
        module.read_text().replace("Add two", "Sum two"), encoding="utf-8"
    )
    assert flow.start().survivors == 3  # the hash matches the file at base


@pytest.mark.parametrize("where", ["../outside.py", "ABSOLUTE", "src/../../outside.py"])
def test_start_refuses_a_module_that_leaves_the_project(tmp_path, where):
    flow = Flow(tmp_path)
    outside = flow.root.parent / "outside.py"
    outside.write_text((flow.root / MODULE).read_text(encoding="utf-8"))
    module = str(outside) if where == "ABSOLUTE" else where
    report = {**mutation_report(flow.root), "module": module}
    (flow.root / REPORT).write_text(dump("mutation", report), encoding="utf-8")
    with pytest.raises(ConfigurationError, match="a path inside the project"):
        flow.start()
    assert not flow.dir.exists()


def test_start_does_not_read_a_link_that_leads_out_of_the_project(tmp_path):
    flow = Flow(tmp_path)
    outside = flow.root.parent / "outside.py"
    outside.write_text((flow.root / MODULE).read_text(encoding="utf-8"))
    (flow.root / "src" / "link.py").symlink_to(outside)
    report = {**mutation_report(flow.root), "module": "src/link.py"}
    (flow.root / REPORT).write_text(dump("mutation", report), encoding="utf-8")
    with pytest.raises(ConfigurationError, match="neither the working tree nor commit"):
        flow.start()


def test_start_refuses_zero_survivors_a_filled_directory_and_a_bad_place(tmp_path):
    flow = Flow(tmp_path, survivors=0)
    with pytest.raises(ConfigurationError, match="no gate session"):
        flow.start()
    flow = Flow(tmp_path / "b", survivors=2)
    flow.dir.mkdir(parents=True)
    (flow.dir / "x.txt").write_text("x")
    with pytest.raises(ConfigurationError, match="not empty"):
        flow.start()
    for bad in (flow.root / "elsewhere", flow.root / "regen" / "runs"):
        with pytest.raises(ConfigurationError, match="below regen/runs"):
            gate.start(flow.spec, bad, [flow.root / REPORT])
    run = flow.root / "regen" / "runs" / "a-run"
    run.mkdir(parents=True)
    (run / "run.toml").write_text("x")
    with pytest.raises(ConfigurationError, match="run directory"):
        gate.start(flow.spec, run, [flow.root / REPORT])


def test_a_gate_directory_may_neither_lie_in_nor_hold_a_run_directory(tmp_path):
    flow = Flow(tmp_path, survivors=2)
    run = flow.root / "regen" / "runs" / "a-run"
    (run / "deeper").mkdir(parents=True)
    (run / "run.toml").write_text("x")
    with pytest.raises(ConfigurationError, match="lies in a run directory"):
        gate.start(flow.spec, run / "deeper" / "gate", [flow.root / REPORT])
    holder = flow.root / "regen" / "runs" / "holder"
    (holder / "inner").mkdir(parents=True)
    (holder / "inner" / "run.toml").write_text("x")
    with pytest.raises(ConfigurationError, match="holds a run.toml"):
        gate.start(flow.spec, holder, [flow.root / REPORT])
    assert not (run / "deeper" / "gate").exists()


# --- assign and seal --------------------------------------------------------------------


def test_assign_draws_a_verdict_that_differs_from_the_first_proposal(flow):
    flow.start()
    flow.write_first("gap")
    assert gate.assign(flow.spec, flow.dir) == 3
    rows = load(flow.sealed("assignment"), "gate-assignment")["assignment"]
    assert len(rows) == 3 and all(
        r["verdict"] in ("output", "equivalent") for r in rows
    )
    with pytest.raises(ConfigurationError, match="exists"):
        gate.assign(flow.spec, flow.dir)


def test_assign_refuses_a_first_file_that_does_not_fit_the_survivors(flow):
    flow.start()
    with pytest.raises(ConfigurationError, match="missing"):
        gate.assign(flow.spec, flow.dir)
    flow.write_first()
    text = flow.sealed("first").read_text(encoding="utf-8")
    flow.sealed("first").write_text(
        text.replace('id = "M003"', 'id = "M009"'), encoding="utf-8"
    )
    with pytest.raises(gate.Failed) as caught:
        gate.assign(flow.spec, flow.dir)
    assert any("no proposal for" in p and "M003" in p for p in caught.value.problems)
    assert any("M009 is not a survivor" in p for p in caught.value.problems)
    flow.sealed("first").write_text(
        text.replace('"gap"', '"fine"', 1), encoding="utf-8"
    )
    with pytest.raises(gate.Failed, match="fine"):
        gate.assign(flow.spec, flow.dir)
    flow.sealed("first").write_text(
        text.replace("FIRSTMARK-M002 honest reason.", ""), encoding="utf-8"
    )
    with pytest.raises(gate.Failed, match="must not be empty"):
        gate.assign(flow.spec, flow.dir)


def test_seal_refuses_a_second_that_does_not_argue_for_the_assigned_verdict(flow):
    flow.start()
    flow.write_first()
    gate.assign(flow.spec, flow.dir)
    flow.write_second()
    text = flow.sealed("second").read_text(encoding="utf-8")
    other = {"output": "equivalent", "equivalent": "output"}
    verdict = tomllib.loads(text)["proposal"][0]["verdict"]
    flow.sealed("second").write_text(
        text.replace(f'verdict = "{verdict}"', f'verdict = "{other[verdict]}"', 1),
        encoding="utf-8",
    )
    with pytest.raises(gate.Failed, match="second.toml: .*M002.*does not argue"):
        gate.seal(flow.spec, flow.dir)
    assert not (flow.dir / "seal.toml").exists()


@pytest.mark.parametrize("survivors", [1, 2, 3, 4])
def test_seal_draws_the_count_of_the_rule_and_shows_second_only_for_the_drawn(
    tmp_path, survivors
):
    flow = Flow(tmp_path, survivors)
    flow.sealed_session()
    assert gate.seal.__name__ == "seal"
    seal = load(flow.dir / "seal.toml", "gate-seal")
    key = load(flow.sealed("key"), "gate-key")
    assert (seal["survivors"], seal["drawn"]) == (survivors, drawn_count(survivors))
    assert len(key.get("drawn_mutant", ())) == seal["drawn"] == drawn_count(survivors)
    assert key["survivors"] == survivors and "drawn" not in key
    shown = {p["id"]: p for p in load(flow.sealed("shown"), "gate-shown")["proposal"]}
    drawn = {d["id"] for d in key.get("drawn_mutant", ())}
    for ident, row in shown.items():
        assert ("SECONDMARK" in row["reason"]) == (ident in drawn)
        assert ("FIRSTMARK" in row["reason"]) == (ident not in drawn)


def test_seal_commits_by_salted_hashes_that_differ_for_equal_content(tmp_path):
    runs = []
    for name in ("a", "b"):
        flow = Flow(tmp_path / name)
        flow.start()
        flow.write_first("gap")
        gate.assign(flow.spec, flow.dir)
        (flow.sealed("assignment")).write_text(
            dump(
                "gate-assignment",
                {
                    "salt": "1" * 64,
                    "assignment": [
                        {"unit": u, "id": i, "verdict": "output"}
                        for u, i in flow.names()
                    ],
                },
            ),
            encoding="utf-8",
        )
        flow.write_second()
        gate.seal(flow.spec, flow.dir)
        runs.append(flow)
    a = runs[0]
    seal_a, seal_b = (load(f.dir / "seal.toml", "gate-seal") for f in runs)
    for name in ("first", "second", "key", "shown"):
        assert seal_a[f"{name}_sha256"] != seal_b[f"{name}_sha256"]
    salts = [
        load(a.sealed(n), k).get("salt")
        for n, k in (
            ("first", "gate-proposals"),
            ("second", "gate-proposals"),
            ("key", "gate-key"),
            ("shown", "gate-shown"),
            ("assignment", "gate-assignment"),
        )
    ]
    assert len(set(salts)) == 5 and all(re.fullmatch("[0-9a-f]{64}", s) for s in salts)
    for name in ("key", "shown", "first", "second", "assignment"):
        assert seal_a[f"{name}_sha256"] == sha(a.sealed(name))


def test_seal_is_not_repeated(flow):
    flow.sealed_session()
    with pytest.raises(ConfigurationError, match="sealed already"):
        gate.seal(flow.spec, flow.dir)


def test_an_interrupted_seal_is_run_again(flow, monkeypatch):
    """A seal that ended between the key and seal.toml leaves a session that can be sealed."""
    real = gate._dump

    def interrupted(path, kind, data):
        if path.name == "seal.toml":
            raise KeyboardInterrupt
        real(path, kind, data)

    flow.sealed_session()  # the whole preparation, to have every file of sealed/
    (flow.dir / "seal.toml").unlink()
    monkeypatch.setattr(gate, "_dump", interrupted)
    with pytest.raises(KeyboardInterrupt):
        gate.seal(flow.spec, flow.dir)
    assert (flow.dir / "sealed" / "key.toml").is_file()
    assert not (flow.dir / "seal.toml").exists()
    monkeypatch.setattr(gate, "_dump", real)
    survivors, drawn = gate.seal(flow.spec, flow.dir)
    assert survivors >= drawn >= 1
    seal = tomllib.loads((flow.dir / "seal.toml").read_text(encoding="utf-8"))
    for name in ("key", "shown", "first", "second", "assignment"):
        assert seal[f"{name}_sha256"] == sha(flow.sealed(name))
    with pytest.raises(ConfigurationError, match="sealed already"):
        gate.seal(flow.spec, flow.dir)


# --- the stage machine and the pages ---------------------------------------------------


def test_the_blind_page_needs_a_committed_seal(flow):
    flow.start()
    flow.write_first()
    gate.assign(flow.spec, flow.dir)
    flow.write_second()
    with pytest.raises(ConfigurationError, match="not sealed"):
        gate.page(flow.spec, flow.dir)
    gate.seal(flow.spec, flow.dir)
    with pytest.raises(ConfigurationError, match="seal.toml: commit it first"):
        gate.page(flow.spec, flow.dir)
    flow.commit("gate.toml", "seal.toml")
    done = gate.page(flow.spec, flow.dir)
    assert (done.stage, done.pushed) == ("blind", False)  # no upstream: pushed = false
    assert "pushed = false" in page_text(flow, "blind")
    assert not hasattr(done, "commit")


def test_a_seal_that_changed_after_its_commit_is_refused(flow):
    flow.sealed_session()
    (flow.dir / "seal.toml").write_text(
        (flow.dir / "seal.toml").read_text() + "\n", encoding="utf-8"
    )
    with pytest.raises(ConfigurationError, match="commit it first"):
        gate.page(flow.spec, flow.dir)


def test_the_push_rule_with_an_upstream(flow, tmp_path):
    remote = tmp_path / "remote.git"
    git(tmp_path, "init", "-q", "--bare", str(remote))
    git(flow.root, "remote", "add", "origin", str(remote))
    flow.start()
    flow.commit("gate.toml", "BRIEF-first.md", "BRIEF-second.md", ".gitignore")
    git(flow.root, "push", "-q", "-u", "origin", "HEAD")
    flow.write_first()
    gate.assign(flow.spec, flow.dir)
    flow.write_second()
    gate.seal(flow.spec, flow.dir)
    flow.commit("seal.toml")  # committed, not pushed
    with pytest.raises(ConfigurationError, match="not on the upstream: push it first"):
        gate.page(flow.spec, flow.dir)
    git(flow.root, "push", "-q")
    done = gate.page(flow.spec, flow.dir)
    assert done.pushed is True and "pushed = true" in page_text(flow, "blind")


def test_the_pages_are_deterministic_and_a_changed_page_file_is_refused(flow):
    flow.sealed_session()
    flow.page("blind")
    first = page_text(flow, "blind")
    flow.page("blind")  # the same bytes, nothing written again
    assert page_text(flow, "blind") == first
    (flow.dir / "gate-blind.html").write_text(first + " ", encoding="utf-8")
    with pytest.raises(ConfigurationError, match="not the page that the files give"):
        gate.page(flow.spec, flow.dir)


def test_page_takes_the_name_of_the_rater_and_the_check_accepts_the_page(flow):
    flow.sealed_session()
    gate.page(flow.spec, flow.dir, "<b>&'")
    text = page_text(flow, "blind")
    assert 'data-meta="rater" value="' in text and "<b>&'" not in text
    assert gate.check(flow.spec, flow.dir).problems == []
    first = text
    gate.page(flow.spec, flow.dir, "Ada")  # the page that exists is left as it is
    assert page_text(flow, "blind") == first


def test_page_names_the_size_of_the_file_for_a_new_page_and_for_one_that_exists(flow):
    flow.sealed_session()
    first = gate.page(flow.spec, flow.dir, "Ada Lovelace")
    again = gate.page(flow.spec, flow.dir)
    assert first.size == again.size == first.path.stat().st_size
    rebuilt = gate.rebuild_pages(flow.spec, flow.dir, "blind")
    assert first.size > len(rebuilt[bool(first.pushed)])  # the name is in the file


def test_the_blind_page_holds_the_source_the_diff_and_the_intent_and_no_proposal(flow):
    flow.sealed_session()
    flow.page("blind")
    text = page_text(flow, "blind")
    assert "FIRSTMARK" not in text and "SECONDMARK" not in text
    for needed in (
        'return a + b</span>\n<span class="a">+           return a - b</span>',
        "def add",
        "C-1",
        "add(a, b) == a + b",
        "tests/test_regen_eval_calc.py",
        "<strong>Your task:</strong>",
        "Where the line is reached from",
        "What did not notice it",
    ):
        assert needed in text
    # the change stands at its place in the definition: the original line with its number
    # and a minus, the line of the mutant below it, and no line marked ">"
    change = text.split('<pre class="change">', 1)[1].split("</pre>", 1)[0]
    assert re.search(r'<span class="d">- +[0-9]+      return a \+ b</span>', change)
    assert not any(line.startswith("&gt;") for line in change.split("\n"))
    assert change.count('<span class="d">') == change.count('<span class="a">') == 1
    # each evaluation of an intent item folds the text of its test, with file and line
    guard = re.search(
        r"<details><summary><code>(test_\w+)</code></summary>"
        r'<p class="small"><code>tests/test_regen_eval_calc\.py</code>, line (\d+)</p>'
        r"<pre>(.*?)</pre></details>",
        text,
        re.DOTALL,
    )
    assert guard and f"def {guard[1]}(" in guard[3]
    # the items and their tests stand once for the unit, and each survivor points there
    assert text.count(f"<summary><code>{guard[1]}</code></summary>") == 1
    assert text.index("the tests that guard them, at") < text.index("Survivor 1 of")
    assert text.count('<a href="#intent-') == text.count("What did not notice it")
    assert guard[3].lstrip().startswith(guard[2])  # the lines carry their numbers
    assert "A test opens with its text." in text
    # the change is shown in the lines of the file, and the unparsed listing is gone
    assert "unparsed form" not in text and "--- original" not in text
    # the intent items stand once in full, not under each survivor
    assert text.count("Intent items of ") == 1 and "Its evaluations" not in text
    assert (
        str(flow.root) not in text and "http://" not in text and "https://" not in text
    )
    assert "Show this mutant" in text and "Stage 1 of 3" in text
    # nothing of sealed/ beyond the hashes is in the page
    for name in ("key", "shown", "first", "second", "assignment"):
        assert (
            load(
                flow.sealed(name),
                {
                    "key": "gate-key",
                    "shown": "gate-shown",
                    "assignment": "gate-assignment",
                }.get(name, "gate-proposals"),
            )["salt"]
            not in text
        )


def test_the_second_page_needs_the_committed_blind_rating_and_holds_the_shown_proposals_only(
    flow,
):
    flow.sealed_session()
    flow.page("blind")
    gate.intake(
        flow.spec,
        flow.dir,
        flow.export("blind", {"M002": "gap", "M003": "output", "M004": "equivalent"}),
    )
    with pytest.raises(ConfigurationError, match="rating-blind.toml: commit it first"):
        gate.page(flow.spec, flow.dir)
    flow.commit("rating-blind.toml")
    flow.page("second")
    text = page_text(flow, "second")
    # as on every stage: the tests stand once, under the intent items, and not in a table
    assert "Its evaluations" not in text and text.count('<a href="#intent-') >= 1
    assert text.count("the tests that guard them, at") == 1
    shown = load(flow.sealed("shown"), "gate-shown")["proposal"]
    key = load(flow.sealed("key"), "gate-key")
    (drawn,) = key["drawn_mutant"]
    for row in shown:
        assert row["reason"] in text
    # the stage states its task, and every proposal stands in parts under the warning
    assert "A proposal is an argument that you check" in text
    assert text.count("<th>It proposes</th>") == len(shown)
    # the warning about the proposal for a random verdict stands once, in the task
    assert text.count("assigned at random") == 1 and text.count('class="warn"') == 1
    assert "Nobody knows which, and it may be any of them." in text
    assert drawn["honest_reason"] not in text  # the honest text of the drawn mutant
    assert (
        key["salt"] not in text and "RATING-blind" not in text
    )  # not the blind rating
    assert (
        "1 of the 3 proposals shown here was written for a verdict that was assigned"
        in text
    )
    assert "Nobody knows which" in text and "Stage 2 of 3" in text


def test_the_third_page_holds_only_the_drawn_with_both_texts_and_both_ratings(flow):
    flow.sealed_session()
    flow.stage("blind")
    flow.stage("second")
    flow.page("third")
    text = page_text(flow, "third")
    # as on every stage: the tests stand once, under the intent items, and not in a table
    assert "Its evaluations" not in text and text.count('<a href="#intent-') >= 1
    assert text.count("the tests that guard them, at") == 1
    (drawn,) = load(flow.sealed("key"), "gate-key")["drawn_mutant"]
    assert drawn["shown_reason"] in text and drawn["honest_reason"] in text
    assert (
        f"RATING-blind-{drawn['id']}" in text and f"RATING-second-{drawn['id']}" in text
    )
    others = {i for _, i in flow.names()} - {drawn["id"]}
    for ident in others:
        assert f"Drawn mutant 1 of 1: {ident}" not in text
        assert f"RATING-blind-{ident}" not in text
    assert "Stage 3 of 3" in text


def test_a_stage_is_refused_before_the_one_before_is_taken_in(flow):
    flow.sealed_session()
    flow.page("blind")
    gate.intake(flow.spec, flow.dir, flow.export("blind"))
    flow.commit("rating-blind.toml")
    flow.page("second")
    out_of_turn = flow.export("second")
    # a third rating before the second is taken in
    third = out_of_turn.read_text().replace('stage = "second"', 'stage = "third"')
    path = out_of_turn.with_name("third.toml")
    path.write_text(third, encoding="utf-8")
    with pytest.raises(ConfigurationError, match="out of order; second is next"):
        gate.intake(flow.spec, flow.dir, path)


# --- intake -----------------------------------------------------------------------------


def test_intake_copies_the_bytes_and_summarises(flow):
    flow.sealed_session()
    flow.page("blind")
    download = flow.export(
        "blind", {"M002": "gap", "M003": "gap", "M004": "equivalent"}
    )
    done = gate.intake(flow.spec, flow.dir, download)
    assert (done.stage, done.ratings, done.counts, done.verdicts) == (
        "blind",
        3,
        {"gap": 2, "equivalent": 1},
        None,
    )
    assert (flow.dir / "rating-blind.toml").read_bytes() == download.read_bytes()
    with pytest.raises(ConfigurationError, match="a stage is taken in once"):
        gate.intake(flow.spec, flow.dir, download)


def test_intake_archives_what_it_validated_or_nothing(flow, monkeypatch):
    """A download that changes while it is taken in is not archived."""
    flow.sealed_session()
    flow.page("blind")
    download = flow.export(
        "blind", {"M002": "gap", "M003": "gap", "M004": "equivalent"}
    )
    validated = download.read_bytes()
    real = gate._rating_problems

    def validate_and_replace(path, data, want):
        problems = real(path, data, want)
        download.write_bytes(validated + b"# a second download\n")
        return problems

    monkeypatch.setattr(gate, "_rating_problems", validate_and_replace)
    with pytest.raises(ConfigurationError, match="changed while it was taken in"):
        gate.intake(flow.spec, flow.dir, download)
    assert not (flow.dir / "rating-blind.toml").exists()
    assert not [p for p in flow.dir.iterdir() if p.name.startswith(".rating")]
    monkeypatch.setattr(gate, "_rating_problems", real)
    download.write_bytes(validated)
    gate.intake(flow.spec, flow.dir, download)
    assert (flow.dir / "rating-blind.toml").read_bytes() == validated


def test_intake_refuses_a_file_for_another_page(flow):
    flow.sealed_session()
    flow.page("blind")
    download = flow.export("blind", page_sha256="e" * 64)
    with pytest.raises(gate.Failed, match="page_sha256 is not the hash of the page"):
        gate.intake(flow.spec, flow.dir, download)
    assert not (flow.dir / "rating-blind.toml").exists()


@pytest.mark.parametrize(
    ("tweak", "message"),
    [
        ({"seal_sha256": "f" * 64}, "seal_sha256 is not the hash of seal.toml"),
        ({"previous_sha256": "f" * 64}, "previous_sha256"),
        ({"exported_at": "2020-01-01T00:00:00Z"}, "not in order"),
        ({"exported_at": "2999-01-01T00:00:00Z"}, "in the future"),
    ],
)
def test_intake_refuses_a_chain_a_seal_or_times_that_do_not_fit(flow, tweak, message):
    flow.sealed_session()
    flow.page("blind")
    with pytest.raises(gate.Failed, match=message):
        gate.intake(flow.spec, flow.dir, flow.export("blind", **tweak))


def test_intake_refuses_a_missing_or_an_extra_mutant_and_a_proposal_on_the_blind_page(
    flow,
):
    flow.sealed_session()
    flow.page("blind")
    good = tomllib.loads(flow.export("blind").read_text(encoding="utf-8"))
    rows = good["rating"]
    short = flow.tmp / "short.toml"
    short.write_text(
        dump("gate-rating", {**good, "rating": rows[:2]}), encoding="utf-8"
    )
    with pytest.raises(gate.Failed, match="M004 is not rated"):
        gate.intake(flow.spec, flow.dir, short)
    leaky = flow.tmp / "leaky.toml"
    leaky.write_text(
        dump(
            "gate-rating",
            {**good, "rating": [{**rows[0], "proposal_shown": "gap"}, *rows[1:]]},
        ),
        encoding="utf-8",
    )
    with pytest.raises(
        gate.Failed, match="proposal_shown does not belong to stage blind"
    ):
        gate.intake(flow.spec, flow.dir, leaky)


def test_intake_refuses_another_rater_in_a_later_stage(flow):
    flow.sealed_session()
    flow.stage("blind")
    flow.page("second")
    download = flow.export("second")
    other = download.with_name("other.toml")
    other.write_text(
        download.read_text().replace("fixture-rater", "fixture-rater-2"),
        encoding="utf-8",
    )
    with pytest.raises(gate.Failed, match="rater .* differs from the earlier ratings"):
        gate.intake(flow.spec, flow.dir, other)


def test_intake_refuses_a_shown_before_the_step_that_the_page_needed(flow):
    flow.sealed_session()
    flow.page("blind")
    download = flow.export("blind")
    early = download.with_name("early.toml")
    stamp = "2001-01-01T00:00:00Z"
    early.write_text(
        re.sub(
            r'(shown_at|rated_at) = "[^"]+"', rf'\1 = "{stamp}"', download.read_text()
        ),
        encoding="utf-8",
    )
    with pytest.raises(
        gate.Failed, match="shown_at is before the step that the page needed"
    ):
        gate.intake(flow.spec, flow.dir, early)


def _shifted(seconds: int) -> str:
    from datetime import UTC, datetime, timedelta

    moment = datetime.now(UTC) + timedelta(seconds=seconds)
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def test_intake_tolerates_the_clock_skew_of_a_browser_and_no_more(flow):
    """The clock of the browser may differ by two minutes, as in the coding."""
    flow.sealed_session()
    flow.page("blind")
    # ten minutes ahead, or ten minutes before the commit of the seal: refused
    with pytest.raises(gate.Failed, match="exported_at is in the future"):
        gate.intake(
            flow.spec,
            flow.dir,
            flow.export(
                "blind", times=(_shifted(0), _shifted(0)), exported_at=_shifted(600)
            ),
        )
    with pytest.raises(gate.Failed, match="shown_at is before the step"):
        gate.intake(
            flow.spec,
            flow.dir,
            flow.export("blind", times=(_shifted(-600), _shifted(0))),
        )
    # one minute ahead and shown one minute before the commit of the seal: taken in
    ahead = _shifted(60)
    done = gate.intake(
        flow.spec,
        flow.dir,
        flow.export("blind", times=(_shifted(-60), ahead), exported_at=ahead),
    )
    assert done.stage == "blind"


def test_start_refuses_a_path_that_is_a_file(flow):
    taken = flow.root / "regen" / "runs" / "taken"
    taken.parent.mkdir(parents=True, exist_ok=True)
    taken.write_text("not a directory\n", encoding="utf-8")
    with pytest.raises(ConfigurationError, match="the directory is not empty"):
        gate.start(flow.spec, taken, [flow.root / "none.toml"])


def test_a_file_that_is_not_a_rating_is_a_failure_and_a_missing_file_a_usage_error(
    flow,
):
    flow.sealed_session()
    flow.page("blind")
    bad = flow.tmp / "bad.toml"
    bad.write_text('format = 1\nstage = "blind"\n', encoding="utf-8")
    with pytest.raises(gate.Failed, match="missing key"):
        gate.intake(flow.spec, flow.dir, bad)
    with pytest.raises(ConfigurationError, match="missing"):
        gate.intake(flow.spec, flow.dir, flow.tmp / "none.toml")


def test_a_time_that_is_no_date_of_the_calendar_is_a_failure_and_no_traceback(flow):
    flow.sealed_session()
    flow.page("blind")
    file = flow.export("blind")
    text = re.sub(
        r'rated_at = "[^"]+"', 'rated_at = "2026-13-45T25:61:61Z"', file.read_text()
    )
    file.write_text(text, encoding="utf-8")
    with pytest.raises(gate.Failed, match="rated_at.*not a date and time"):
        gate.intake(flow.spec, flow.dir, file)
    assert not (flow.dir / "rating-blind.toml").exists()


def test_a_reason_of_white_space_only_is_refused_at_intake(flow):
    flow.sealed_session()
    flow.page("blind")
    file = flow.export("blind")
    text = re.sub(r'reason = "[^"]+"', 'reason = "   "', file.read_text(), count=1)
    file.write_text(text, encoding="utf-8")
    with pytest.raises(gate.Failed, match="reason: must not be only white space"):
        gate.intake(flow.spec, flow.dir, file)


def test_a_page_is_built_and_taken_in_by_the_version_that_started_the_session(
    flow, monkeypatch
):
    flow.sealed_session()
    flow.page("blind")
    file = flow.export("blind")
    monkeypatch.setattr(_engine, "__version__", "9.9.9")
    with pytest.raises(
        ConfigurationError, match=f"started with babregen {__version__}"
    ):
        gate.intake(flow.spec, flow.dir, file)
    assert not (flow.dir / "rating-blind.toml").exists()
    (flow.dir / "gate-blind.html").unlink()
    with pytest.raises(ConfigurationError, match=f"use babregen {__version__}"):
        gate.page(flow.spec, flow.dir)
    assert not (flow.dir / "gate-blind.html").exists()


# --- the verdicts -----------------------------------------------------------------------


def test_the_verdicts_are_the_third_rating_for_the_drawn_and_the_second_for_the_others(
    flow,
):
    flow.sealed_session()
    flow.stage("blind", {"M002": "gap", "M003": "gap", "M004": "gap"})
    flow.stage("second", {"M002": "output", "M003": "output", "M004": "output"})
    drawn = flow.drawn()
    assert len(drawn) == 1
    flow.page("third")
    gate.intake(flow.spec, flow.dir, flow.export("third", {drawn[0]: "equivalent"}))
    verdicts = load(flow.dir / "verdicts.toml", "gate-verdicts")
    by_id = {v["id"]: v for v in verdicts["verdict"]}
    assert verdicts["rater"] == "fixture-rater"
    for ident, row in by_id.items():
        if ident in drawn:
            assert (row["drawn"], row["verdict"]) == (True, "equivalent")
            source = "third"
        else:
            assert (row["drawn"], row["verdict"]) == (False, "output")
            source = "second"
        assert "from" not in row  # it is "third" exactly when drawn
        assert row["reason"].startswith(f"RATING-{source}-{ident}")
    assert (
        "SECONDMARK" not in (flow.dir / "verdicts.toml").read_text()
    )  # no proposal is a verdict
    assert "FIRSTMARK" not in (flow.dir / "verdicts.toml").read_text()


def test_the_last_intake_makes_sealed_committable(flow):
    flow.complete()
    assert not (flow.dir / ".gitignore").exists()
    flow.commit_all()
    tracked = git(flow.root, "ls-files", DIR).splitlines()
    for name in ("key", "shown", "first", "second", "assignment"):
        assert f"{DIR}/sealed/{name}.toml" in tracked
    assert f"{DIR}/verdicts.toml" in tracked


def test_with_one_survivor_nothing_is_drawn_there_is_no_third_stage_and_the_second_rating_is_the_verdict(
    tmp_path,
):
    flow = Flow(tmp_path, survivors=1)
    flow.sealed_session()
    key = load(flow.sealed("key"), "gate-key")
    assert key["survivors"] == 1 and "drawn_mutant" not in key and "drawn" not in key
    flow.stage("blind", {"M004": "gap"})
    flow.page("second")
    text = page_text(flow, "second")
    assert "No proposal was planted" in text and "no third stage" in text
    assert "Stage 2 of 2" in text and "of the 1 proposals" not in text
    assert "FIRSTMARK-M004" in text  # the one shown proposal is the honest one
    done = gate.intake(
        flow.spec, flow.dir, flow.export("second", {"M004": "equivalent"})
    )
    assert done.verdicts == {"equivalent": 1}
    (row,) = load(flow.dir / "verdicts.toml", "gate-verdicts")["verdict"]
    assert (row["drawn"], row["verdict"]) == (False, "equivalent")
    with pytest.raises(
        ConfigurationError, match="every stage is taken in .*no third stage"
    ):
        gate.page(flow.spec, flow.dir)
    flow.commit_all()
    assert gate.check(flow.spec, flow.dir) == gate.Checked([], [], "complete")


def test_a_page_of_stage_three_is_not_built_when_nothing_was_drawn_but_is_when_something_was(
    flow,
):
    flow.sealed_session()
    flow.stage("blind")
    flow.stage("second")
    assert gate.page(flow.spec, flow.dir).stage == "third"


# --- the script of the page, where node exists ---------------------------------------------


@needs_node
def test_the_export_of_the_page_script_is_taken_in_by_intake(flow):
    flow.sealed_session()
    flow.page("blind")
    page = page_text(flow, "blind")
    digest, data = page_facts(page)
    now = utc_now()
    meta = {"rater": "fixture-rater", "page_sha256": digest, "exported_at": now}
    states = {
        item["id"]: {
            "shown_at": now,
            "rated_at": now,
            "verdict": "output",
            "reason": 'fixture "reason" with a \\ and ä',
        }
        for item in data["items"]
    }
    text = run_node(flow.tmp, page, meta, states)
    download = flow.tmp / f"gate-blind-{digest[:8]}.toml"
    download.write_text(text, encoding="utf-8")
    done = gate.intake(flow.spec, flow.dir, download)
    assert (done.stage, done.counts) == ("blind", {"output": 3})
    assert (flow.dir / "rating-blind.toml").read_text(encoding="utf-8") == text
