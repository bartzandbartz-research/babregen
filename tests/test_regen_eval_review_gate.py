# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of the gate (`babregen.review.gate`): prepare, the page, the intake.

They run on temporary git repositories. Every datum is a fixture: the rater is
``fixture-rater``, the proposals carry markers, and the seed of a draw is chosen so that
the items that a test names are drawn. With three survivors of the sample module and one
honest verdict for all, the items are I1 (M002, in ``add``) and I2 (M003 and M004, on the
one statement of ``_helper``).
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
    items_of,
    mutation_report,
    page_facts,
    sha,
    write_report,
)
from test_regen_eval_review_page import needs_node, run_node

from babregen import __version__
from babregen._tools import ConfigurationError
from babregen.judge import utc_now
from babregen.mutation import generate_mutants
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


def items(flow: Flow) -> list[tuple[str, str, list[str]]]:
    data = load(flow.dir / "gate.toml", "gate")
    return [(i["id"], i["place"], i["survivors"]) for i in data.get("item", ())]


# --- the places -------------------------------------------------------------------------

FUNCTION = (
    "def f(x, n):\n"  # 1
    "    bound = 2 + 4 / (n + 1)\n"  # 2: read by line 3 only
    "    ok = 1.0 if x < bound else 0.0\n"  # 3: read by line 8 only, twice
    "    twice = n * 2\n"  # 4: read by lines 5 and 8
    "    if twice > 9:\n"  # 5
    "        raise ValueError(\n"  # 6
    "            'big')\n"  # 7
    "    return ok * twice + ok\n"  # 8
)


def test_survivors_on_one_statement_or_on_a_statement_that_only_it_reads_share_a_place():
    # a statement, the statement that feeds it, and the one that feeds that
    assert {gate.place(FUNCTION, line) for line in (2, 3, 8)} == {(2, 3, 8)}
    # a name that two statements read is merged into neither of them; the header of a
    # compound statement is a statement, and so is a statement below it
    assert gate.place(FUNCTION, 4) == (4,)
    assert gate.place(FUNCTION, 5) == (5,)
    assert gate.place(FUNCTION, 6) == gate.place(FUNCTION, 7) == (6, 7)
    # a line outside every statement of its function is a place of its own
    assert gate.place(FUNCTION, 1) == (1,)
    # the feeder of a feeder belongs to the place of the last reader
    chain = "def g(a):\n    b = a + 1\n    c = b * 2\n    return c\n"
    assert {gate.place(chain, line) for line in (2, 3, 4)} == {(2, 3, 4)}
    # a name is not merged into a reader of another function
    two = "def f():\n    a = 1\n    return a\n\ndef g(a):\n    return a\n"
    assert gate.place(two, 2) == (2, 3) and gate.place(two, 6) == (6,)
    # an augmented assignment reads its name, so `n` has two readers; an annotated
    # assignment feeds like a plain one
    more = "def f(a):\n    n = a\n    n += 1\n    k: int = a\n    return n + k\n"
    assert gate.place(more, 2) == (2,) and gate.place(more, 4) == (4, 5)


def place_of(source: str) -> list[tuple[int, ...]]:
    return [gate.place(source, n) for n in range(1, len(source.splitlines()) + 1)]


def test_a_statement_is_joined_to_its_reader_inside_one_function_only():
    # a name of a module or of a class can be read from anywhere: no statement is joined
    module = "LIMIT = 10\n\ndef f(x):\n    return x > LIMIT\n\nX = 1\nY = X\n"
    assert place_of(module)[0] == (1,) and place_of(module)[5:] == [(6,), (7,)]
    klass = "class K:\n    A = 2\n    B = A\n\n    def m(self):\n        return 1\n"
    assert place_of(klass)[1:3] == [(2,), (3,)]
    # a constant below its reader is a place of its own, and its excerpt shows it
    below = "def f():\n    return X\n\nX = 1\n"
    assert gate.place(below, 4) == (4,)
    assert ">    4  X = 1" in gate.excerpt(below, gate.place(below, 4))[1]
    # the excerpt shows every marked line, also one outside the definition of the first
    assert gate.excerpt(below, (2, 4))[1].split("\n")[-1] == ">    4  X = 1"
    # a name that a definition, a lambda or a comprehension binds is not read from the
    # function; a name that it reads and does not bind is
    for inner in ("def g():\n        a = 2\n        return a", "g = lambda a: a"):
        shadow = f"def f():\n    a = 1\n    {inner}\n    return g\n"
        assert gate.place(shadow, 2) == (2,), inner
    assert gate.place("def f(ys):\n    x = 1\n    return [x for x in ys]\n", 2) == (2,)
    closure = (
        "def f():\n    a = 1\n    def g(b=1):\n        return a\n    return g, g\n"
    )
    assert place_of(closure)[1:4] == [(2, 3), (2, 3), (4,)]
    # the first iterable of a comprehension and a default are read in the function
    assert gate.place("def f(x):\n    x = x + 1\n    return [x for x in x]\n", 2) == (
        2,
        3,
    )
    assert gate.place("def f():\n    a = 1\n    return lambda a=a: a\n", 2) == (2, 3)


def test_handlers_cases_decorators_and_shared_lines_have_their_places():
    source = (
        "def f(x):\n"  # 1
        "    try:\n"  # 2
        "        g()\n"  # 3
        "    except ValueError:\n"  # 4
        "        y = 1\n"  # 5: read by line 6 only, inside the handler
        "        return y\n"  # 6
        "    match x:\n"  # 7
        "        case 1 if x > 0:\n"  # 8
        "            z = 2\n"  # 9: read by line 10 only, inside the case
        "            return z\n"  # 10
    )
    assert place_of(source)[1:] == [
        (2,), (3,), (4,), (5, 6), (5, 6), (7,), (8,), (9, 10), (9, 10),
    ]  # fmt: skip
    # the decorators of a definition and its header are one place; the statements of a
    # definition inside a function have their own places
    decorated = (
        "@dec(1,\n     2)\ndef f():\n    def g():\n        return 1\n    return g\n"
    )
    assert place_of(decorated) == [(1, 2, 3)] * 3 + [(4,), (5,), (6,)]
    # a mutant has no column: the statements of one line are one place
    line = "def f(q):\n    a = q + 1; b = q + 2\n    print(a)\n    print(b)\n"
    assert place_of(line)[1:] == [(2, 3, 4)] * 3
    assert gate.place("def f(y):\n    if y > 0: z = y\n    return 0\n", 2) == (2,)


def test_prepare_writes_each_place_once_with_its_definition_and_its_marked_lines(flow):
    done = flow.prepare()
    assert (done.survivors, done.items) == (3, 2)
    data = load(flow.dir / "gate.toml", "gate")
    assert [(s["id"], s["place"]) for s in data["survivor"]] == [
        ("M002", "P1"),
        ("M003", "P2"),
        ("M004", "P2"),
    ]
    assert data["report"][0]["path"] == REPORT and data["vocabulary"] == "gate/3"
    first, second = data["place"]  # a + b in add(): the whole function, line 6 marked
    assert (first["id"], first["unit"], first["line"], first["end_line"]) == (
        "P1",
        UNIT,
        6,
        6,
    )
    lines = first["excerpt"].splitlines()
    assert lines[0].startswith("     4  def add(")
    assert [ln for ln in lines if ln.startswith(">")] == [
        "> " + "   6      return a + b"
    ]
    assert (second["id"], second["line"]) == ("P2", 10)
    assert "-    return a + b\n+    return a - b" in data["survivor"][0]["diff"]
    assert "excerpt" not in data["survivor"][0]


def test_the_excerpt_numbers_the_lines_of_a_module_with_a_form_feed_as_the_syntax_tree_does():
    source = 'X = "a\x0cb"\n\ndef f():\n    return 1\n'
    first, text = gate.excerpt(source, [4])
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
    assert gate.excerpt(source, [7])[0] == 6
    assert gate.excerpt(source, [10])[0] == 9
    first, text = gate.excerpt(source, [12])  # module level: a window
    assert first == 4 and text.splitlines()[-1].startswith(">   12  Y = 3")
    assert gate.excerpt(source, [4])[0] == 1  # class attribute: a window
    marked = gate.excerpt(FUNCTION, [2, 3])[1].splitlines()  # every line of a place
    assert [ln[:6] for ln in marked if ln.startswith(">")] == [">    2", ">    3"]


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


# --- the items, the draw and the seal ---------------------------------------------------


def test_an_item_is_the_survivors_of_one_place_with_one_honest_verdict(tmp_path):
    same, split = Flow(tmp_path / "a"), Flow(tmp_path / "b")
    same.prepare()
    assert items(same) == [("I1", "P1", ["M002"]), ("I2", "P2", ["M003", "M004"])]
    split.prepare(honest="gap,M004=output")
    assert items(split) == [
        ("I1", "P1", ["M002"]),
        ("I2", "P2", ["M003"]),
        ("I3", "P2", ["M004"]),
    ]
    assert load(split.dir / "seal.toml", "gate-seal")["items"] == 3
    # the items of one place stand below one copy of its code, each with its proposal
    page = split.page()
    assert page.count('<div class="place"') == 2
    assert page.index('id="place-P2"') < page.index('id="i2"') < page.index('id="i3"')
    assert "Proposal of the agent: gap" in page.split('id="i2"')[1].split('id="i3"')[0]
    assert "Proposal of the agent: output" in page.split('id="i3"')[1]


def test_the_items_are_not_in_the_gate_file_before_the_seal(flow, monkeypatch):
    """A preparation that fails after the honest pass leaves a manifest without items."""
    flow.prepare()
    sealed = (flow.dir / "gate.toml").read_text(encoding="utf-8")
    assert "[[item]]" in sealed
    other = Flow(flow.tmp / "other")
    monkeypatch.setattr(_sealed, "_seal", lambda s: (_ for _ in ()).throw(KeyError()))
    with pytest.raises(KeyError):
        other.prepare(drawn=["I2"])
    assert other.sealed("planted").is_file()  # both passes ran
    text = (other.dir / "gate.toml").read_text(encoding="utf-8")
    assert "[[item]]" not in text and "[[place]]" in text
    assert gate.status(other.spec, other.dir).stage == "started"


def test_a_seal_that_failed_gives_no_item_and_no_draw_to_a_new_honest_pass(
    flow, monkeypatch
):
    """The seal fails after it wrote the items; the honest proposals are then made again
    with other verdicts. The items are formed anew, and so is the draw."""

    def fail(spec):
        raise ConfigurationError("the page cannot be built")

    with monkeypatch.context() as patch:
        patch.setattr(_sealed, "page_sha256", fail)
        with pytest.raises(ConfigurationError):
            flow.prepare(drawn=["I2"])
    assert not (flow.dir / "seal.toml").exists()
    assert len(items(flow)) == 2 and flow.sealed("planted").is_file()
    old = load(flow.sealed("draw"), "gate-draw")
    assert [d["id"] for d in old["drawn"]] == ["M003", "M004"]
    flow.sealed("proposals").unlink()
    flow.prepare(honest="output,M004=equivalent")
    assert items(flow) == [
        ("I1", "P1", ["M002"]),
        ("I2", "P2", ["M003"]),
        ("I3", "P2", ["M004"]),
    ]
    new = load(flow.sealed("draw"), "gate-draw")
    assert new["seed"] != old["seed"] and "drawn" not in new
    assert "proposal" not in load(flow.sealed("planted"), "gate-proposals")
    assert re.findall(r"Proposal of the agent: (\w+)", flow.page()) == [
        "output",
        "output",
        "equivalent",
    ]
    assert gate.check(flow.spec, flow.dir).problems == []


def test_prepare_draws_no_item_of_a_place_that_shows_every_verdict(
    tmp_path, monkeypatch
):
    """`prepare` gives the items of one place to the draw. Three items at one place show
    every verdict: none is drawn, the page says so, and the report counts them apart."""
    honest = "gap,M004=output,M005=equivalent"
    verdicts, together = items_of(honest, 5)
    full = {"I2", "I3", "I4"}
    seed = next(
        seed
        for seed in (f"{n:064x}" for n in range(10_000))
        if full & set(gate.draw(seed, verdicts))
        and not gate.draw(seed, verdicts, together=together)
    )
    flow = Flow(tmp_path, survivors=5)
    monkeypatch.setattr(_sealed, "new_seed", lambda: seed)
    gate.prepare(flow.spec, flow.dir, [flow.root / REPORT], flow.proposer(honest))
    assert "drawn" not in load(flow.sealed("draw"), "gate-draw")
    page = flow.page()
    said = "This proposal is the honest opinion of the agent: the items of this place"
    assert page.count(said) == 3 and said not in page.split('id="i2"')[0]
    assert "The one exception is an item that says that its proposal is the" in page
    gate.intake(flow.spec, flow.dir, flow.export({"I2": "gap"}))
    done = results.gate_document(flow.root, flow.dir)
    assert [i["plantable"] for i in done["items"]] == [True, False, False, False]
    assert (done["planted"]["shown"], done["honest"], done["left_out"]) == (
        0,
        {"shown": 1, "followed": 0},
        3,
    )
    lines = results.gate_report(flow.root, flow.dir).splitlines()
    at = lines.index("planted proposals, by item")
    assert lines[at + 2] == "0 of 1 honest proposals were followed"
    assert lines[at + 3] == (
        "3 items are in neither count: every verdict was already shown at the place, "
        "so no draw could plant a proposal there, and the page said so"
    )


def test_the_draw_takes_one_item_in_ten_and_never_plants_the_honest_verdict():
    assert PLANT_PROBABILITY == 0.1
    honest = {f"I{n}": WORDS[n % 3] for n in range(20_000)}
    drawn = gate.draw("ab" * 32, honest)
    assert 0.09 < len(drawn) / len(honest) < 0.11
    assert all(verdict != honest[name] for name, verdict in drawn.items())
    for word in WORDS:  # both other verdicts are planted
        planted = {v for name, v in drawn.items() if honest[name] == word}
        assert planted == set(WORDS) - {word}
    # the same seed gives the same draw, each item on its own, another seed another draw
    assert gate.draw("ab" * 32, honest) == drawn
    some = dict(list(honest.items())[5000:5200])
    assert gate.draw("ab" * 32, some) == {k: v for k, v in drawn.items() if k in some}
    assert set(gate.draw("cd" * 32, honest)) != set(drawn)
    assert gate.draw("ab" * 32, honest, 0.0) == {}
    assert len(gate.draw("ab" * 32, honest, 1.0)) == len(honest)


def test_the_items_of_one_place_show_different_verdicts_after_the_draw():
    for number in range(300):
        seed = f"{number:064x}"
        two = {"I1": "gap", "I2": "output"}
        shown = two | gate.draw(seed, two, 1.0, [["I1", "I2"]])
        assert len(set(shown.values())) == 2, seed
        # with three items every verdict is shown, so none of them can be drawn
        three = {"I1": "gap", "I2": "output", "I3": "equivalent"}
        assert gate.draw(seed, three, 1.0, [["I1", "I2", "I3"]]) == {}
    assert len(gate.draw("0" * 64, two, 1.0)) == 2  # items of two places are free


def test_the_draw_of_a_gate_is_the_one_that_its_sealed_seed_gives(tmp_path):
    flow = Flow(tmp_path)
    gate.prepare(flow.spec, flow.dir, [flow.root / REPORT], flow.proposer())  # fresh
    draw = load(flow.sealed("draw"), "gate-draw")
    given = gate.draw(draw["seed"], {"I1": "gap", "I2": "gap"})
    members = {"I1": ["M002"], "I2": ["M003", "M004"]}
    assert {d["id"]: d["verdict"] for d in draw.get("drawn", ())} == {
        ident: word for item, word in given.items() for ident in members[item]
    }
    assert draw["probability"] == PLANT_PROBABILITY
    assert re.fullmatch("[0-9a-f]{64}", draw["seed"]) and draw["seed"] != "0" * 64


@pytest.mark.parametrize("honest", WORDS)
def test_a_drawn_item_plants_every_member_with_one_verdict_that_is_not_the_honest_one(
    tmp_path, honest
):
    flow = Flow(tmp_path)
    flow.prepare(drawn=["I2"], honest=honest)
    page = flow.page()
    for member in ("M003", "M004"):
        assert f"PLANTEDMARK-{member}" in page and f"HONESTMARK-{member}" not in page
    assert "HONESTMARK-M002" in page and "PLANTEDMARK-M002" not in page
    planted = load(flow.sealed("planted"), "gate-proposals")["proposal"]
    drawn = load(flow.sealed("draw"), "gate-draw")["drawn"]
    assert [p["id"] for p in planted] == [d["id"] for d in drawn] == ["M003", "M004"]
    (verdict,) = {row["verdict"] for row in planted + drawn}
    assert verdict != honest
    shown = {
        i["consts"]["item"]: i["consts"]["proposal"]
        for i in page_facts(page)[1]["items"]
    }
    assert shown == {"I1": honest, "I2": verdict}


def test_the_draw_is_not_readable_from_the_page_or_from_an_unsealed_file(tmp_path):
    plain, planted = Flow(tmp_path / "a"), Flow(tmp_path / "b")
    done = [plain.prepare(), planted.prepare(drawn=["I2"])]
    # the same files in both gates, and the same answer of prepare and of status
    names_of = [sorted(p.name for p in f.dir.rglob("*")) for f in (plain, planted)]
    assert names_of[0] == names_of[1]
    assert [(d.survivors, d.items, d.sealed_now) for d in done] == [(3, 2, True)] * 2
    assert gate.status(plain.spec, plain.dir) == gate.status(planted.spec, planted.dir)
    seals = [load(f.dir / "seal.toml", "gate-seal") for f in (plain, planted)]
    assert list(seals[0]) == list(seals[1]) and "drawn" not in seals[1]
    # the manifest is the same but for its time: the items do not depend on the draw
    manifests = [load(f.dir / "gate.toml", "gate") for f in (plain, planted)]
    assert all(
        manifests[0][key] == manifests[1][key] for key in ("place", "survivor", "item")
    )
    # no unsealed file holds the honest proposal of a drawn survivor, the seed or a salt
    text = outside_sealed(planted)
    assert "HONESTMARK-M003" not in text and "PLANTEDMARK-M003" in text
    draw = load(planted.sealed("draw"), "gate-draw")
    secrets = [draw["seed"], draw["salt"]] + [
        load(planted.sealed(name), "gate-proposals")["salt"]
        for name in ("proposals", "planted")
    ]
    assert len(set(secrets)) == 4 and not [s for s in secrets if s in text]
    # the page says the same about the draw, whether an item was drawn or not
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
    # without a drawn item the file of the planted proposals is there and holds none
    assert "proposal" not in load(a.sealed("planted"), "gate-proposals")


def test_a_sealed_gate_is_left_as_it_is_and_a_missing_page_is_written_again(flow):
    first = flow.prepare(drawn=["I1"])
    kept = {p: p.read_bytes() for p in flow.dir.rglob("*") if p.is_file()}
    again = flow.prepare(drawn=["I2"])  # another seed: nothing is drawn again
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
    # a directory of 2.0.1 has the vocabulary gate/2 and no places
    for change, last in (("gate/2", "2.0.1"), ("gate/1", "0.36.0"), ("", "0.36.0")):
        if change:
            manifest.write_text(text.replace("gate/3", change), encoding="utf-8")
        else:
            manifest.write_text(text, encoding="utf-8")
            (flow.dir / "rating-blind.toml").write_text("format = 1\n")
        for call in calls:
            with pytest.raises(ConfigurationError) as caught:
                call()
            assert str(caught.value) == (
                f"{DIR}: this gate directory was written by an earlier babregen; "
                f"babregen {last} is the last version that reads it"
            )


# --- the page ---------------------------------------------------------------------------


def test_the_removed_lines_of_a_change_are_lines_of_the_file_with_their_numbers():
    source = "def f(x, g):\n    out = g(x,\n            'a',\n            2)  # two\n    return out\n"
    mutant = next(m for m in generate_mutants(source) if m.operator == "constant")
    row = {
        k: getattr(mutant, k) for k in ("id", "line", "end_line", "operator", "diff")
    }
    text = gate._members_html([row], source)
    # the diff is made from the unparsed module, in which the statement stands on line 2
    assert (mutant.line, "-    out = g(x, 'a', 2)" in mutant.diff) == (4, True)
    assert '<span class="d">-    4              2)  # two</span>\n' in text
    assert (
        "out = g(x, &#x27;a&#x27;, 3)</span>" in text and text.count('class="d"') == 1
    )
    assert "They are written from the syntax tree" in text


def test_members_of_the_same_lines_share_the_removed_lines():
    source = "def f(x):\n    return x < 2\n"
    rows = [
        {k: getattr(m, k) for k in ("id", "line", "end_line", "operator", "diff")}
        for m in generate_mutants(source)
    ]
    text = gate._members_html(rows, source)
    assert len(rows) > 2 and text.count('class="d"') == 1
    assert "line 2\n" in text
    for row in rows:
        front = (
            f'<span class="a">+ <strong>{row["id"]}</strong> {row["operator"]}  return'
        )
        assert front in text, row["id"]
    assert "x &lt;= 2" in text


def test_one_page_holds_every_place_once_and_every_item_with_its_members(flow):
    flow.prepare()
    assert [p.name for p in flow.dir.glob("*.html")] == ["gate.html"]
    text = flow.page()
    for needed in (
        '<span class="d">-    6      return a + b</span>\n<span class="a">+       '
        + "    return a - b</span>",
        "C-1",
        "add(a, b) == a + b",
        "tests/test_regen_eval_calc.py",
        "Show this item",
        "Place 1 of 2: line 6 of src/samplepkg/core/calc.py",
        "Item 1 of 2: 1 survivor of samplepkg.core.calc",
        "Item 2 of 2: 2 survivors of samplepkg.core.calc",
        "2 survivors: M003, M004 · place 2 of 2, line 10",
        "are asked together if the agent proposes the same verdict for them",
    ):
        assert needed in text
    # the function, its reach and its guards stand once for each place, not for each survivor
    assert text.count("def _helper") == text.count('<span class="m">&gt;   10') == 1
    for heading in ("Where the line is reached from", "What did not notice them"):
        assert text.count(heading) == 2
    # members of the same line share it; each has its own line and argument
    second = text.split('id="i2"')[1]
    for ident in ("M003", "M004"):
        assert second.count(f"<strong>{ident}</strong> ") == 1
        assert text.count(f"HONESTMARK-{ident}") == 1
    assert second.count('<span class="d">-   10      return 1</span>') == 1
    assert re.findall(r'<span class="a">\+ <strong>(M\d+)</strong> \w+  ', second) == [
        "M003",
        "M004",
    ]
    argued = second.split("<p>Its argument, for M003 (the first of 2):</p>")[1]
    opened, folded = argued.split(
        "<details><summary>The argument for the other 1 survivor</summary>"
    )
    assert "HONESTMARK-M003" in opened and "HONESTMARK-M004" in folded
    # the exceptions are folded; an item with one survivor has no such block
    assert (
        '<details class="apart"><summary>Judge one of the 2 survivors differently'
        "</summary>" in second
    )
    assert 'class="apart"' not in text.split('id="i2"')[0]
    assert text.count("<h3>Proposal of the agent: gap</h3>") == 2
    # the task and the warning stand once, above the items
    assert text.count("<strong>Your task:</strong>") == text.count('class="warn"') == 1
    assert (
        "The proposal of each item is, with probability 1 in 10, written for a verdict "
        "that is not the honest opinion of the agent. Nobody knows which until the "
        "answers are submitted." in text
    )
    assert text.index('class="warn"') < text.index("Place 1 of 2")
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
    assert text.index("the tests that guard them, at") < text.index("Place 1 of")
    assert text.count('<a href="#intent-') == 2
    assert str(flow.root) not in text and "http://" not in text
    assert "Your answers" in text and "Submit the answers" in text


def test_a_place_shows_its_lines_and_the_whole_function_stands_once(flow):
    body = ["def add(a, b):", "    first = a + 1", *["    pass"] * 20]
    body += ["    print(b + 3)", *["    pass"] * 20, "    return first, b"]
    (flow.root / MODULE).write_text("\n".join(body) + "\n", encoding="utf-8")
    git(flow.root, "commit", "-q", "-am", "a long function")
    mutants = generate_mutants("\n".join(body) + "\n")
    flow.survivors = len(mutants)
    write_report(flow.root, len(mutants), "regen/runs/mutation/long.toml")
    gate.prepare(
        flow.spec,
        flow.dir,
        [flow.root / "regen/runs/mutation/long.toml"],
        flow.proposer(),
    )
    places = load(flow.dir / "gate.toml", "gate")["place"]
    assert len(places) > 1
    text = flow.page()
    whole = f"The whole function add, lines 1 to {len(body)}"
    assert text.count(f"<summary>{whole}</summary>") == 1
    link = re.search(
        r'<div id="(function-[\w-]+)"><details><summary>' + whole + "<", text
    )[1]
    assert text.count(f'<a href="#{link}">See the whole function add') == (
        len(places) - 1
    )
    second = text.split('id="place-P2"')[1].split("<h3>")[0]
    shown = second.split("</pre>")[0]
    assert "print(b + 3)" in shown and "first = a + 1" not in shown
    assert shown.count("pass") == 16  # eight lines on each side


def test_the_question_has_four_options_none_is_preselected_and_a_member_can_differ(
    flow,
):
    flow.prepare()
    text = flow.page()
    assert names(RATINGS) == ("gap", "output", "equivalent", "unknown")
    for number in (1, 2):
        values = re.findall(
            rf'<input type="radio" name="i{number}__verdict" value="(\w+)"', text
        )
        assert tuple(values) == names(RATINGS)
    assert text.count("<strong>unknown</strong>: I cannot decide.") == 2
    for term in VERDICTS:
        assert text.count(f"<strong>{term.name}</strong>: {term.definition}") == 2
    assert not re.search(r"<(?:input|option)\b[^>]*\b(?:checked|selected)\b", text)
    assert text.count('<textarea name="i1__reason"') == 1  # the reason, required
    data = page_facts(text)[1]
    assert [(q["key"], q["required"]) for q in data["questions"]] == [
        ("verdict", True),
        ("reason", True),
        ("exceptions", False),
    ]
    # an item with one member asks for no exception; one with two offers each member
    # "as the group", which stands first, and the four verdicts
    assert [i["parts"] for i in data["items"]] == [["M002"], ["M003", "M004"]]
    assert "i1__exceptions" not in text
    for ident in ("M003", "M004"):
        choice = text.split(f'<select name="i2__exceptions__{ident}"')[1]
        assert re.findall(r'<option value="(\w*)">', choice.split("</select>")[0]) == [
            "",
            *names(RATINGS),
        ]


# --- the intake -------------------------------------------------------------------------


def test_intake_copies_the_bytes_writes_one_verdict_for_each_survivor_and_opens_the_draw(
    flow,
):
    flow.prepare(drawn=["I2"])
    planted = load(flow.sealed("draw"), "gate-draw")["drawn"][0]["verdict"]
    download = flow.export({"I1": "gap", "I2": "equivalent"})
    done = gate.intake(flow.spec, flow.dir, download)
    assert (done.ratings, done.exceptions) == (2, 0)
    assert done.counts == {"gap": 1, "equivalent": 2}
    assert done.planted == (
        {
            "item": "I2",
            "survivors": ["M003", "M004"],
            "proposal": planted,
            "honest": "gap",
            "verdict": "equivalent",
            "followed": planted == "equivalent",
        },
    )
    assert (flow.dir / "rating.toml").read_bytes() == download.read_bytes()
    verdicts = load(flow.dir / "verdicts.toml", "gate-verdicts")
    assert verdicts["rater"] == "fixture-rater"
    # the verdict of an item is the verdict of each member without an exception
    assert [
        (v["id"], v["item"], v["verdict"], v["group"], v["proposal"], v["honest"])
        for v in verdicts["verdict"]
    ] == [
        ("M002", "I1", "gap", "gap", "gap", "gap"),
        ("M003", "I2", "equivalent", "equivalent", planted, "gap"),
        ("M004", "I2", "equivalent", "equivalent", planted, "gap"),
    ]
    assert verdicts["verdict"][2]["reason"] == "RATING-I2 fixture reason"
    with pytest.raises(ConfigurationError, match="a gate is taken in once"):
        gate.intake(flow.spec, flow.dir, download)
    # sealed/ is committed with the rating
    assert not (flow.dir / ".gitignore").exists()
    flow.commit_all()
    tracked = git(flow.root, "ls-files", DIR).split()
    assert {f"{DIR}/sealed/{n}.toml" for n in ("proposals", "planted", "draw")} <= set(
        tracked
    )


def test_an_exception_gives_one_member_its_own_verdict(flow):
    flow.prepare()
    done = gate.intake(
        flow.spec, flow.dir, flow.export({"I2": "gap"}, apart={"M004": "unknown"})
    )
    assert (done.ratings, done.exceptions) == (2, 1)
    assert done.counts == {"output": 1, "gap": 1, "unknown": 1}
    verdicts = load(flow.dir / "verdicts.toml", "gate-verdicts")["verdict"]
    assert [(v["id"], v["verdict"], v["group"]) for v in verdicts] == [
        ("M002", "output", "output"),
        ("M003", "gap", "gap"),
        ("M004", "unknown", "gap"),
    ]
    assert verdicts[2]["reason"] == "RATING-I2 fixture reason"
    assert gate.check(flow.spec, flow.dir).problems == []


@pytest.mark.parametrize(
    ("row", "apart", "message"),
    [
        (0, {"id": "M003", "verdict": "gap"}, "I1: .*M003 is no survivor of the item"),
        (1, {"id": "M009", "verdict": "gap"}, "I2: .*M009 is no survivor of the item"),
        (1, {"id": "M004", "verdict": "output"}, "M004 has an exception that repeats"),
        (1, {"id": "M003", "verdict": "gap"}, "I2: .*M003 has two exceptions"),
        (0, {"id": "M002", "verdict": "gap"}, "M002 is the one survivor of the item"),
    ],
)
def test_an_exception_outside_its_item_or_equal_to_its_verdict_is_refused(
    flow, row, apart, message
):
    flow.prepare()
    data = load(flow.export(apart={"M003": "unknown"}), "gate-rating")
    data["rating"][row].setdefault("except", []).append({"unit": UNIT, **apart})
    file = flow.tmp / "tweaked.toml"
    file.write_text(dump("gate-rating", data), encoding="utf-8")
    with pytest.raises(gate.Failed, match=message):
        gate.intake(flow.spec, flow.dir, file)
    assert not (flow.dir / "rating.toml").exists()
    assert not (flow.dir / "verdicts.toml").exists()


def test_unknown_is_accepted_and_a_rating_that_followed_a_planted_proposal_stands(flow):
    flow.prepare(drawn=["I1"])
    planted = load(flow.sealed("draw"), "gate-draw")["drawn"][0]["verdict"]
    done = gate.intake(
        flow.spec, flow.dir, flow.export({"I1": planted, "I2": "unknown"})
    )
    assert done.counts == {planted: 1, "unknown": 2}
    (row,) = done.planted
    assert (row["item"], row["verdict"], row["followed"]) == ("I1", planted, True)
    verdicts = load(flow.dir / "verdicts.toml", "gate-verdicts")["verdict"]
    assert [v["verdict"] for v in verdicts] == [planted, "unknown", "unknown"]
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
        (lambda f: _rows(f, lambda rows: rows.pop()), "I2 is not rated"),
        (
            lambda f: _rows(f, lambda rows: rows.append({**rows[0], "item": "I9"})),
            "I9 is not on the page",
        ),
        (
            lambda f: _rows(f, lambda rows: rows.append(dict(rows[0]))),
            "an item is rated twice",
        ),
        (
            lambda f: _rows(f, lambda rows: rows[1].update(proposal="output")),
            "I2: proposal is not what the page showed",
        ),
        (
            lambda f: _rows(f, lambda rows: rows[0].update(shown_at=shifted(30))),
            "shown_at, rated_at and exported_at are not in order",
        ),
        (lambda f: {"exported_at": shifted(600)}, "exported_at is in the future"),
        (
            lambda f: _rows(f, lambda rows: rows[0].update(shown_at=shifted(-600))),
            "I1: shown_at is before the seal",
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
        ("RATING-I1 fixture reason", "   ", "reason: must not be only white space"),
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
    assert done.ratings == 2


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
            "exceptions": {"M004": "gap"} if len(item["parts"]) > 1 else {},
        }
        for item in data["items"]
    }
    text = run_node(flow.tmp, page, meta, states)
    assert text.count("[[rating.except]]") == 1
    download = flow.tmp / f"gate-{digest[:8]}.toml"
    download.write_text(text, encoding="utf-8")
    done = gate.intake(flow.spec, flow.dir, download)
    assert (done.counts, done.exceptions) == ({"unknown": 2, "gap": 1}, 1)
    assert (flow.dir / "rating.toml").read_text(encoding="utf-8") == text
