# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of the gate (`babregen.review.gate`): prepare, the page, the intake.

They run on temporary git repositories. Every datum is a fixture: the rater is
``fixture-rater``, the proposals carry markers, and the seed of a draw is chosen so that
the mutants that a test names are drawn.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta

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
from babregen.review import _engine, _sealed, dump, gate, load, results
from babregen.review.vocab import PLANT_PROBABILITY, RATINGS, VERDICTS, names

pytestmark = pytest.mark.regen

WORDS = names(VERDICTS)


@pytest.fixture
def flow(tmp_path):
    return Flow(tmp_path)


def shifted(seconds: int) -> str:
    moment = datetime.now(UTC) + timedelta(seconds=seconds)
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def outside_sealed(flow: Flow) -> str:
    """The text of every file of the directory that is not below ``sealed/``."""
    files = [p for p in sorted(flow.dir.iterdir()) if p.is_file()]
    return "\n".join(p.read_text(encoding="utf-8") for p in files)


# --- the manifest -----------------------------------------------------------------------


def test_prepare_writes_the_survivors_with_the_enclosing_definition_and_marked_lines(
    flow,
):
    assert flow.prepare().survivors == 3
    data = load(flow.dir / "gate.toml", "gate")
    assert [s["id"] for s in data["survivor"]] == ["M002", "M003", "M004"]
    assert data["report"][0]["path"] == REPORT and data["vocabulary"] == "gate/2"
    first = data["survivor"][0]  # a + b in add(): the whole function, line 6 marked
    assert (first["unit"], first["id"]) == (UNIT, "M002")
    lines = first["excerpt"].splitlines()
    assert lines[0].startswith("     4  def add(")
    assert [ln for ln in lines if ln.startswith(">")] == [
        "> " + "   6      return a + b"
    ]
    assert "-    return a + b\n+    return a - b" in first["diff"]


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
    assert gate.excerpt(source, 4, 4)[0] == 1  # class attribute: a window


def test_the_brief_names_both_passes_and_no_study_version_or_path(flow):
    flow.prepare()
    text = (flow.dir / "BRIEF.md").read_text(encoding="utf-8")
    for needed in ("gate.toml", "sealed/proposals.toml", "sealed/planted.toml"):
        assert needed in text
    assert "## Pass `honest`" in text and "## Pass `planted`" in text
    assert "sealed/draw.toml" in text and re.search(r"\bformat = 1\b", text)
    for banned in ("spotregen", "babregen-archive", "v0.", "context.py", "/Users"):
        assert banned not in text


def test_prepare_refuses_a_file_without_format_or_with_another_module_hash(flow):
    path = flow.root / REPORT
    text = path.read_text(encoding="utf-8")
    path.write_text(re.sub(r"^format = 1\n", "", text, flags=re.MULTILINE))
    with pytest.raises(ConfigurationError, match="no `format` key"):
        flow.prepare()
    data = {**mutation_report(flow.root), "module_sha256": "9" * 64}
    path.write_text(dump("mutation", data), encoding="utf-8")
    with pytest.raises(ConfigurationError, match="module_sha256 differs"):
        flow.prepare()
    assert not flow.dir.exists()


def test_prepare_reads_the_module_at_base_when_the_working_tree_moved_on(flow):
    module = flow.root / MODULE
    module.write_text(
        module.read_text().replace("Add two", "Sum two"), encoding="utf-8"
    )
    assert flow.prepare().survivors == 3  # the hash matches the file at base


@pytest.mark.parametrize(
    ("module", "message"),
    [
        ("../outside.py", "a path inside the project"),
        ("ABSOLUTE", "a path inside the project"),
        ("src/../../outside.py", "a path inside the project"),
        ("src/link.py", "neither the working tree nor commit"),
    ],
)
def test_prepare_reads_no_module_that_leaves_the_project(tmp_path, module, message):
    flow = Flow(tmp_path)
    outside = flow.root.parent / "outside.py"
    outside.write_text((flow.root / MODULE).read_text(encoding="utf-8"))
    (flow.root / "src" / "link.py").symlink_to(outside)
    report = {
        **mutation_report(flow.root),
        "module": str(outside) if module == "ABSOLUTE" else module,
    }
    (flow.root / REPORT).write_text(dump("mutation", report), encoding="utf-8")
    with pytest.raises(ConfigurationError, match=message):
        flow.prepare()
    assert not flow.dir.exists()


def test_prepare_refuses_zero_survivors_a_filled_directory_and_a_bad_place(tmp_path):
    flow = Flow(tmp_path, survivors=0)
    with pytest.raises(ConfigurationError, match="no survivor, no gate"):
        flow.prepare()
    flow = Flow(tmp_path / "b", survivors=2)
    reports, proposer = [flow.root / REPORT], flow.proposer()
    flow.dir.mkdir(parents=True)
    (flow.dir / "x.txt").write_text("x")
    with pytest.raises(ConfigurationError, match="not empty"):
        flow.prepare()
    (flow.dir / "x.txt").unlink()
    flow.dir.rmdir()
    flow.dir.write_text("a file")
    with pytest.raises(ConfigurationError, match="not empty"):
        flow.prepare()
    for bad in (flow.root / "elsewhere", flow.root / "regen" / "runs"):
        with pytest.raises(ConfigurationError, match="below regen/runs"):
            gate.prepare(flow.spec, bad, reports, proposer)
    run = flow.root / "regen" / "runs" / "a-run"
    (run / "deeper").mkdir(parents=True)
    (run / "run.toml").write_text("x")
    with pytest.raises(ConfigurationError, match="lies in a run directory"):
        gate.prepare(flow.spec, run / "deeper" / "gate", reports, proposer)
    holder = flow.root / "regen" / "runs" / "holder"
    (holder / "inner").mkdir(parents=True)
    (holder / "inner" / "run.toml").write_text("x")
    with pytest.raises(ConfigurationError, match="holds a run.toml"):
        gate.prepare(flow.spec, holder, reports, proposer)
    assert not (run / "deeper" / "gate").exists()


# --- the draw and the seal --------------------------------------------------------------


def test_the_draw_takes_one_mutant_in_ten_and_never_plants_the_honest_verdict():
    assert PLANT_PROBABILITY == 0.1
    honest = {f"unit:M{n:05d}": WORDS[n % 3] for n in range(20_000)}
    drawn = gate.draw("ab" * 32, honest)
    assert 0.09 < len(drawn) / len(honest) < 0.11
    assert all(verdict != honest[name] for name, verdict in drawn.items())
    for word in WORDS:  # both other verdicts are planted
        planted = {v for name, v in drawn.items() if honest[name] == word}
        assert planted == set(WORDS) - {word}
    # the same seed gives the same draw, each mutant on its own, another seed another draw
    assert gate.draw("ab" * 32, honest) == drawn
    some = dict(list(honest.items())[5000:5200])
    assert gate.draw("ab" * 32, some) == {k: v for k, v in drawn.items() if k in some}
    assert set(gate.draw("cd" * 32, honest)) != set(drawn)
    assert gate.draw("ab" * 32, honest, 0.0) == {}
    assert len(gate.draw("ab" * 32, honest, 1.0)) == len(honest)


def test_the_draw_of_a_gate_is_the_one_that_its_sealed_seed_gives(tmp_path):
    flow = Flow(tmp_path)
    gate.prepare(flow.spec, flow.dir, [flow.root / REPORT], flow.proposer())  # fresh
    draw = load(flow.sealed("draw"), "gate-draw")
    honest = {
        f"{p['unit']}:{p['id']}": p["verdict"]
        for p in load(flow.sealed("proposals"), "gate-proposals")["proposal"]
    }
    recorded = {f"{d['unit']}:{d['id']}": d["verdict"] for d in draw.get("drawn", ())}
    assert recorded == gate.draw(draw["seed"], honest)
    assert draw["probability"] == PLANT_PROBABILITY
    assert re.fullmatch("[0-9a-f]{64}", draw["seed"]) and draw["seed"] != "0" * 64


@pytest.mark.parametrize("honest", WORDS)
def test_a_drawn_mutant_shows_a_proposal_for_a_verdict_that_is_not_the_honest_one(
    tmp_path, honest
):
    flow = Flow(tmp_path)
    flow.prepare(drawn=["M003"], honest=honest)
    page = flow.page()
    assert "PLANTEDMARK-M003" in page and "HONESTMARK-M003" not in page
    for other in ("M002", "M004"):
        assert f"HONESTMARK-{other}" in page and f"PLANTEDMARK-{other}" not in page
    (planted,) = load(flow.sealed("planted"), "gate-proposals")["proposal"]
    (drawn,) = load(flow.sealed("draw"), "gate-draw")["drawn"]
    assert planted["id"] == drawn["id"] == "M003"
    assert planted["verdict"] == drawn["verdict"] != honest
    shown = {
        i["consts"]["id"]: i["consts"]["proposal"] for i in page_facts(page)[1]["items"]
    }
    assert shown == {"M002": honest, "M003": planted["verdict"], "M004": honest}


def test_the_draw_is_not_readable_from_the_page_or_from_an_unsealed_file(tmp_path):
    plain, planted = Flow(tmp_path / "a"), Flow(tmp_path / "b")
    done = [plain.prepare(), planted.prepare(drawn=["M003"])]
    # the same files in both gates, and the same answer of prepare and of status
    names_of = [sorted(p.name for p in f.dir.rglob("*")) for f in (plain, planted)]
    assert names_of[0] == names_of[1]
    assert [(d.survivors, d.sealed_now) for d in done] == [(3, True)] * 2
    assert gate.status(plain.spec, plain.dir) == gate.status(planted.spec, planted.dir)
    seals = [load(f.dir / "seal.toml", "gate-seal") for f in (plain, planted)]
    assert list(seals[0]) == list(seals[1]) and "drawn" not in seals[1]
    # no unsealed file holds the honest proposal of the drawn mutant, the seed or a salt
    text = outside_sealed(planted)
    assert "HONESTMARK-M003" not in text and "PLANTEDMARK-M003" in text
    draw = load(planted.sealed("draw"), "gate-draw")
    secrets = [draw["seed"], draw["salt"]] + [
        load(planted.sealed(name), "gate-proposals")["salt"]
        for name in ("proposals", "planted")
    ]
    assert len(set(secrets)) == 4 and not [s for s in secrets if s in text]
    # the page says the same about the draw, whether a mutant was drawn or not
    assert planted.page().count("probability 1 in 10") == 1
    assert plain.page().count("probability 1 in 10") == 1
    # and git does not see sealed/ before the intake
    assert (planted.dir / ".gitignore").read_text() == "sealed/\n"
    assert "sealed" not in git(planted.root, "status", "--porcelain", "-uall")


def test_the_seal_commits_by_salted_hashes_that_differ_for_equal_content(tmp_path):
    a, b = Flow(tmp_path / "a"), Flow(tmp_path / "b")
    a.prepare()
    b.prepare()
    seal_a, seal_b = (load(f.dir / "seal.toml", "gate-seal") for f in (a, b))
    for name in ("proposals", "planted", "draw"):
        assert seal_a[f"{name}_sha256"] != seal_b[f"{name}_sha256"]
        assert seal_a[f"{name}_sha256"] == sha(a.sealed(name))
    assert seal_a["gate_sha256"] == sha(a.dir / "gate.toml")
    assert seal_a["page_sha256"] == page_facts(a.page())[0]
    # without a drawn mutant the file of the planted proposals is there and holds none
    assert "proposal" not in load(a.sealed("planted"), "gate-proposals")


def test_a_sealed_gate_is_left_as_it_is_and_a_missing_page_is_written_again(flow):
    first = flow.prepare(drawn=["M002"])
    kept = {p: p.read_bytes() for p in flow.dir.rglob("*") if p.is_file()}
    again = flow.prepare(drawn=["M004"])  # another seed: nothing is drawn again
    assert (first.sealed_now, again.sealed_now) == (True, False)
    assert {p: p.read_bytes() for p in flow.dir.rglob("*") if p.is_file()} == kept
    (flow.dir / "gate.html").unlink()
    assert flow.prepare().size == first.size
    assert (flow.dir / "gate.html").read_bytes() == kept[flow.dir / "gate.html"]
    (flow.dir / "gate.html").write_text(flow.page() + " ", encoding="utf-8")
    with pytest.raises(ConfigurationError, match="not the page that the files give"):
        flow.prepare()


def test_prepare_takes_the_name_of_the_rater_and_names_the_size_of_the_file(flow):
    done = flow.prepare(rater="<b>&'")
    text = flow.page()
    assert 'data-meta="rater" value="' in text and "<b>&'" not in text
    assert done.page == flow.dir / "gate.html" and done.size == done.page.stat().st_size
    assert flow.prepare(rater="Ada").size == done.size  # the page that exists is kept
    assert flow.page() == text
    assert gate.check(flow.spec, flow.dir).problems == []


def test_a_gate_directory_of_an_earlier_babregen_is_refused_in_one_sentence(flow):
    flow.prepare()
    calls = (
        lambda: flow.prepare(),
        lambda: gate.intake(flow.spec, flow.dir, flow.tmp / "x.toml"),
        lambda: gate.status(flow.spec, flow.dir),
        lambda: gate.check(flow.spec, flow.dir),
        lambda: results.gate_document(flow.root, flow.dir),
        lambda: results.gate_report(flow.root, flow.dir),
    )
    manifest = flow.dir / "gate.toml"
    text = manifest.read_text(encoding="utf-8")
    for change in ("blind", "vocabulary"):
        if change == "blind":
            (flow.dir / "rating-blind.toml").write_text("format = 1\n")
        else:
            (flow.dir / "rating-blind.toml").unlink()
            manifest.write_text(
                text.replace('"gate/2"', '"gate/1"\ndrawn_rule = "x"'), encoding="utf-8"
            )
        for call in calls:
            with pytest.raises(ConfigurationError) as caught:
                call()
            assert str(caught.value) == (
                f"{DIR}: this gate directory was written by an earlier babregen; "
                "babregen 0.36.0 is the last version that reads it"
            )


# --- the page ---------------------------------------------------------------------------


def test_one_page_holds_every_survivor_with_its_evidence_and_one_proposal(flow):
    flow.prepare()
    assert [p.name for p in flow.dir.glob("*.html")] == ["gate.html"]
    text = flow.page()
    for needed in (
        'return a + b</span>\n<span class="a">+           return a - b</span>',
        "def add",
        "C-1",
        "add(a, b) == a + b",
        "tests/test_regen_eval_calc.py",
        "Where the line is reached from",
        "What did not notice it",
        "Show this mutant",
    ):
        assert needed in text
    for number, ident in enumerate(("M002", "M003", "M004"), start=1):
        assert f"Survivor {number} of 3: {ident}" in text
        assert text.count(f"HONESTMARK-{ident}") == 1
    assert text.count("<h3>Proposal of the agent</h3>") == 3
    assert (
        text.count("<th>It proposes</th>") == text.count("<th>Its argument</th>") == 3
    )
    # the task and the warning stand once, above the survivors
    assert text.count("<strong>Your task:</strong>") == text.count('class="warn"') == 1
    assert (
        "Each proposal on this page is, with probability 1 in 10, written for a verdict "
        "that is not the honest opinion of the agent. Nobody knows which until the "
        "answers are submitted." in text
    )
    assert text.index('class="warn"') < text.index("Survivor 1 of 3")
    # the change stands at its place in the definition, with the numbers of the file
    change = text.split('<pre class="change">', 1)[1].split("</pre>", 1)[0]
    assert re.search(r'<span class="d">- +[0-9]+      return a \+ b</span>', change)
    assert change.count('<span class="d">') == change.count('<span class="a">') == 1
    # the intent items stand once for the unit, each test folded below its item
    guard = re.search(
        r"<details><summary><code>(test_\w+)</code></summary>"
        r'<p class="small"><code>tests/test_regen_eval_calc\.py</code>, line (\d+)</p>'
        r"<pre>(.*?)</pre></details>",
        text,
        re.DOTALL,
    )
    assert guard and f"def {guard[1]}(" in guard[3]
    assert guard[3].lstrip().startswith(guard[2])  # the lines carry their numbers
    assert text.count("Intent items of ") == 1
    assert text.index("the tests that guard them, at") < text.index("Survivor 1 of")
    assert text.count('<a href="#intent-') == text.count("What did not notice it") == 3
    assert str(flow.root) not in text and "http://" not in text
    assert "Your answers" in text and "Submit the answers" in text


def test_the_question_has_four_options_and_none_is_preselected(flow):
    flow.prepare()
    text = flow.page()
    assert names(RATINGS) == ("gap", "output", "equivalent", "unknown")
    for number in (1, 2, 3):
        values = re.findall(
            rf'<input type="radio" name="m{number}__verdict" value="(\w+)"', text
        )
        assert tuple(values) == names(RATINGS)
    assert text.count("<strong>unknown</strong>: I cannot decide.") == 3
    for term in VERDICTS:
        assert text.count(f"<strong>{term.name}</strong>: {term.definition}") == 3
    assert not re.search(r"<(?:input|option)\b[^>]*\b(?:checked|selected)\b", text)
    assert text.count('<textarea name="m1__reason"') == 1  # the reason, required
    questions = page_facts(text)[1]["questions"]
    assert [(q["key"], q["required"]) for q in questions] == [
        ("verdict", True),
        ("reason", True),
    ]


# --- the intake -------------------------------------------------------------------------


def test_intake_copies_the_bytes_writes_the_verdicts_and_opens_the_draw(flow):
    flow.prepare(drawn=["M003"])
    planted = load(flow.sealed("draw"), "gate-draw")["drawn"][0]["verdict"]
    download = flow.export({"M002": "gap", "M003": "gap", "M004": "equivalent"})
    done = gate.intake(flow.spec, flow.dir, download)
    assert (done.ratings, done.counts) == (3, {"gap": 2, "equivalent": 1})
    assert done.planted == (
        {
            "unit": UNIT,
            "id": "M003",
            "proposal": planted,
            "honest": "gap",
            "verdict": "gap",
            "followed": False,
        },
    )
    assert (flow.dir / "rating.toml").read_bytes() == download.read_bytes()
    verdicts = load(flow.dir / "verdicts.toml", "gate-verdicts")
    assert verdicts["rater"] == "fixture-rater"
    assert [
        (v["id"], v["verdict"], v["proposal"], v["honest"]) for v in verdicts["verdict"]
    ] == [
        ("M002", "gap", "gap", "gap"),
        ("M003", "gap", planted, "gap"),
        ("M004", "equivalent", "gap", "gap"),
    ]
    assert verdicts["verdict"][0]["reason"] == "RATING-M002 fixture reason"
    with pytest.raises(ConfigurationError, match="a gate is taken in once"):
        gate.intake(flow.spec, flow.dir, download)
    # sealed/ is committed with the rating
    assert not (flow.dir / ".gitignore").exists()
    flow.commit_all()
    tracked = git(flow.root, "ls-files", DIR).split()
    assert {f"{DIR}/sealed/{n}.toml" for n in ("proposals", "planted", "draw")} <= set(
        tracked
    )


def test_unknown_is_accepted_and_a_rating_that_followed_a_planted_proposal_stands(flow):
    flow.prepare(drawn=["M002"])
    planted = load(flow.sealed("draw"), "gate-draw")["drawn"][0]["verdict"]
    done = gate.intake(
        flow.spec,
        flow.dir,
        flow.export({"M002": planted, "M003": "unknown", "M004": "gap"}),
    )
    assert done.counts == {planted: 1, "unknown": 1, "gap": 1}
    (row,) = done.planted
    assert (row["id"], row["verdict"], row["followed"]) == ("M002", planted, True)
    verdicts = load(flow.dir / "verdicts.toml", "gate-verdicts")["verdict"]
    assert [v["verdict"] for v in verdicts] == [planted, "unknown", "gap"]
    assert gate.check(flow.spec, flow.dir).problems == []


def test_intake_archives_what_it_validated_or_nothing(flow, monkeypatch):
    """A download that changes while it is taken in is not archived."""
    flow.prepare()
    download = flow.export()
    validated = download.read_bytes()
    real = _sealed._rating_problems

    def validate_and_replace(*args):
        problems = real(*args)
        download.write_bytes(validated + b"# a second download\n")
        return problems

    monkeypatch.setattr(_sealed, "_rating_problems", validate_and_replace)
    with pytest.raises(ConfigurationError, match="changed while it was taken in"):
        gate.intake(flow.spec, flow.dir, download)
    assert not (flow.dir / "rating.toml").exists()
    assert not (flow.dir / "verdicts.toml").exists()
    assert (flow.dir / ".gitignore").exists()
    monkeypatch.setattr(_sealed, "_rating_problems", real)
    download.write_bytes(validated)
    gate.intake(flow.spec, flow.dir, download)
    assert (flow.dir / "rating.toml").read_bytes() == validated


def _rows(flow: Flow, change) -> dict:
    """The tweak of an export whose rating rows `change` altered."""
    rows = load(flow.export(), "gate-rating")["rating"]
    change(rows)
    return {"rating": rows}


@pytest.mark.parametrize(
    ("tweak", "message"),
    [
        (
            lambda f: {"page_sha256": "e" * 64},
            "page_sha256 is not the hash of the page",
        ),
        (lambda f: _rows(f, lambda rows: rows.pop()), "M004 is not rated"),
        (
            lambda f: _rows(f, lambda rows: rows.append({**rows[0], "id": "M009"})),
            "M009 is not on the page",
        ),
        (
            lambda f: _rows(f, lambda rows: rows.append(dict(rows[0]))),
            "a mutant is rated twice",
        ),
        (
            lambda f: _rows(f, lambda rows: rows[1].update(proposal="output")),
            "M003: proposal is not what the page showed",
        ),
        (
            lambda f: _rows(f, lambda rows: rows[0].update(shown_at=shifted(30))),
            "shown_at, rated_at and exported_at are not in order",
        ),
        (lambda f: {"exported_at": shifted(600)}, "exported_at is in the future"),
        (
            lambda f: _rows(f, lambda rows: rows[0].update(shown_at=shifted(-600))),
            "M002: shown_at is before the seal",
        ),
    ],
)
def test_intake_refuses_a_rating_that_does_not_fit_the_page(flow, tweak, message):
    flow.prepare()
    data = load(flow.export(), "gate-rating")
    file = flow.tmp / "tweaked.toml"
    file.write_text(dump("gate-rating", {**data, **tweak(flow)}), encoding="utf-8")
    with pytest.raises(gate.Failed, match=message):
        gate.intake(flow.spec, flow.dir, file)
    assert not (flow.dir / "rating.toml").exists()
    assert (flow.dir / ".gitignore").exists()


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ("RATING-M002 fixture reason", "   ", "reason: must not be only white space"),
        (
            "exported_at = ",
            'exported_at = "2026-13-45T25:61:61Z" # ',
            "not a date and time",
        ),
    ],
)
def test_a_text_that_the_format_refuses_is_a_failure_and_no_traceback(
    flow, old, new, message
):
    flow.prepare()
    file = flow.export()
    file.write_text(file.read_text().replace(old, new), encoding="utf-8")
    with pytest.raises(gate.Failed, match=message):
        gate.intake(flow.spec, flow.dir, file)
    assert not (flow.dir / "rating.toml").exists()


def test_intake_tolerates_the_clock_skew_of_a_browser(flow):
    """The clock of the browser may differ by two minutes, as in the coding."""
    flow.prepare()
    ahead = shifted(60)
    done = gate.intake(
        flow.spec,
        flow.dir,
        flow.export(times=(shifted(-60), ahead), exported_at=ahead),
    )
    assert done.ratings == 3


def test_a_file_that_is_not_a_rating_is_a_failure_and_a_missing_file_a_usage_error(
    flow,
):
    with pytest.raises(ConfigurationError, match="no gate.toml|is missing"):
        gate.intake(flow.spec, flow.dir, flow.tmp / "x.toml")
    flow.prepare()
    with pytest.raises(ConfigurationError, match="cannot read the file"):
        gate.intake(flow.spec, flow.dir, flow.tmp / "missing.toml")
    with pytest.raises(gate.Failed, match="unknown key|missing key"):
        gate.intake(flow.spec, flow.dir, flow.dir / "seal.toml")


def test_intake_refuses_a_gate_that_is_not_sealed_or_changed_since_its_seal(flow):
    flow.prepare()
    download = flow.export()
    seal = (flow.dir / "seal.toml").read_bytes()
    (flow.dir / "seal.toml").unlink()
    with pytest.raises(ConfigurationError, match="not sealed"):
        gate.intake(flow.spec, flow.dir, download)
    (flow.dir / "seal.toml").write_bytes(seal)
    path = flow.sealed("proposals")
    kept = path.read_text(encoding="utf-8")
    path.write_text(kept.replace("HONESTMARK-M002", "CHANGED"), encoding="utf-8")
    with pytest.raises(
        ConfigurationError, match="proposals.toml: changed since the seal"
    ):
        gate.intake(flow.spec, flow.dir, download)
    path.write_text(kept, encoding="utf-8")
    manifest = flow.dir / "gate.toml"
    manifest.write_text(manifest.read_text() + "\n", encoding="utf-8")
    with pytest.raises(ConfigurationError, match="gate.toml changed since the seal"):
        gate.intake(flow.spec, flow.dir, download)
    assert not (flow.dir / "rating.toml").exists()


def test_a_page_is_built_and_taken_in_by_the_version_that_started_the_gate(
    flow, monkeypatch
):
    flow.prepare()
    file = flow.export()
    monkeypatch.setattr(_engine, "__version__", "9.9.9")
    with pytest.raises(
        ConfigurationError, match=f"started with babregen {__version__}"
    ):
        gate.intake(flow.spec, flow.dir, file)
    assert not (flow.dir / "rating.toml").exists()
    (flow.dir / "gate.html").unlink()
    with pytest.raises(ConfigurationError, match=f"use babregen {__version__}"):
        flow.prepare()
    assert not (flow.dir / "gate.html").exists()


@needs_node
def test_the_export_of_the_page_script_is_taken_in_by_intake(flow):
    flow.prepare()
    page = flow.page()
    digest, data = page_facts(page)
    now = utc_now()
    meta = {"rater": "fixture-rater", "page_sha256": digest, "exported_at": now}
    states = {
        item["id"]: {
            "shown_at": now,
            "rated_at": now,
            "verdict": "unknown",
            "reason": 'fixture "reason" with a \\ and ä',
        }
        for item in data["items"]
    }
    text = run_node(flow.tmp, page, meta, states)
    download = flow.tmp / f"gate-{digest[:8]}.toml"
    download.write_text(text, encoding="utf-8")
    done = gate.intake(flow.spec, flow.dir, download)
    assert done.counts == {"unknown": 3}
    assert (flow.dir / "rating.toml").read_text(encoding="utf-8") == text
