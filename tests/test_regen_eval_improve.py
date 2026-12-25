# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of `babregen improve`: from the gaps of a study to committed tests.

Everything here is a FIXTURE: the sample repository with a module whose evaluations leave
four mutants alive, a study of it with the verdict gap for each, and a proposer script that
writes the suggestions that a test gives it. The person is always ``fixture-rater``.
"""

from __future__ import annotations

import difflib
import json
import re
import shutil
import sys
import textwrap
import tomllib
from pathlib import Path

import pytest
from conftest import git
from gate_project import page_facts, sha

from babregen import load_spec, make_sample_repo
from babregen.cli import main
from babregen.commands.add_deviation import append
from babregen.judge import utc_now
from babregen.mutation import kills, mutation_score, score_toml
from babregen.review import formats
from babregen.review.improve import patched, sentence_fault
from babregen.studyfacts import left_out_id

pytestmark = pytest.mark.regen

UNIT = "samplepkg.core.calc"
STUDY = "regen/runs/study"
DIR = "regen/runs/study-improve"
MODULE = "src/samplepkg/core/calc.py"
EVALUATIONS = "tests/test_regen_eval_calc.py"
RECORD = "regen/units/core.calc.toml"

SOURCE = '''"""Calculator."""


def add(a: int, b: int) -> int:
    """Add two numbers."""
    return a + b


def scale(a: int) -> int:
    return a * 2


def shift(a: int) -> int:
    return a - 1
'''

WEAK = """

def test_scale_of_nothing():
    assert scale(0) == 0


def test_shift_gives_a_number():
    assert shift(0) is not None
"""

INTENT = """
[[intent]]
id = "C-2"
scope = "scale, shift"
invariant = "scale(a) is 2 * a and shift(a) is a - 1"
reason = "arithmetic"
evaluations = [
    "test_scale_of_nothing",
    "test_shift_gives_a_number",
]
"""

DOUBLES = "def test_scale_doubles():\n    assert scale(3) == 6\n"
LOWERS = "def test_shift_lowers_by_one():\n    assert shift(3) == 2\n"


def suggestion(ident: str, code: str, *others: str, intent: str = "C-2") -> dict:
    return {
        "unit": UNIT,
        "id": ident,
        "kind": "evaluation",
        "intent": intent,
        "kills": [ident, *others],
        "code": code,
        "reason": "it pins the value",
    }


GOOD = [suggestion("M004", DOUBLES, "M005"), suggestion("M007", LOWERS, "M008")]

PROPOSER = textwrap.dedent("""
    import json, sys
    from pathlib import Path

    name, directory, rows = sys.argv[1:]
    lines = ["format = 1", 'proposed_by = "fixture-proposer"']
    for row in json.loads(Path(rows).read_text()):
        lines += ["", "[[proposal]]"]
        lines += [f"{key} = {json.dumps(value)}" for key, value in row.items()]
    Path(directory, "sealed", "proposals.toml").write_text("\\n".join(lines) + "\\n")
    """)


FAILS = """babregen: failing evaluations
FAILED tests/test_regen_eval_calc.py::test_scale_of_nothing
    tests/test_regen_eval_calc.py:14: assert 1 == 0
"""


def make_study(tmp_path: Path, failing: bool = False) -> Path:
    """The repository with its committed study: two accepted rebuilds, four gaps. With
    `failing`, the first candidate of both runs fails ``test_scale_of_nothing``."""
    root = make_sample_repo(tmp_path / "repo")
    (root / MODULE).write_text(SOURCE)
    test = root / EVALUATIONS
    text = test.read_text().replace("import add", "import add, scale, shift")
    test.write_text(text + WEAK)
    record = root / RECORD
    text = record.read_text().replace('["add"]', '["add", "scale", "shift"]')
    record.write_text(text.rstrip("\n") + "\n" + INTENT)
    (root / ".gitignore").write_text("__pycache__/\n.pytest_cache/\n")
    git(root, "init", "-q")
    git(root, "config", "user.name", "fixture")
    git(root, "config", "user.email", "fixture@example.org")
    git(root, "add", ".")
    git(root, "commit", "-q", "-m", "init")
    study = root / STUDY
    (study / "mutation").mkdir(parents=True)
    score = mutation_score(
        load_spec(root), UNIT, python=Path(sys.executable), timeout=60
    )
    (study / "mutation" / "calc.toml").write_text(score_toml(score))
    for name, module in (
        ("calc-seed1-try1", SOURCE),
        # a rebuild that doubles small numbers only
        ("calc-seed2-try1", SOURCE.replace("a * 2", "a * 2 if a < 3 else 0")),
    ):
        (study / name).mkdir()
        (study / name / f"calc-{1 + failing}.py").write_text(module)
        if failing:
            wrong = SOURCE.replace("return a * 2", "return a + a + 1 - 0")
            (study / name / "calc-1.py").write_text(wrong)
            (study / name / "evaluations-1.txt").write_text(FAILS)
        (study / name / "run.toml").write_text(
            f'unit = "{UNIT}"\nprotocol = "regeneration"\nstatus = "completed"\n'
            f"accepted = true\n[generator]\nseed = {name[9]}\n"
            f'[final]\nattempt = {1 + failing}\nsha256 = "aa"\n'
            + "[[attempt]]\nn = 1\nwrote_module = true\nevaluations_failed = 1\n"
            * failing
            + f"[[attempt]]\nn = {1 + failing}\n"
            + "wrote_module = true\nevaluations_failed = 0\n" * failing
        )
    (study / "gate").mkdir()
    (study / "gate" / "gate.toml").write_text('vocabulary = "gate/3"\n')
    (study / "gate" / "verdicts.toml").write_text(
        "".join(
            f'[[verdict]]\nunit = "{UNIT}"\nid = "{ident}"\nverdict = "gap"\n'
            f'reason = "no evaluation sees {ident}"\nitem = "I1"\n'
            for ident in ("M004", "M005", "M007", "M008")
        )
    )
    git(root, "add", ".")
    git(root, "commit", "-q", "-m", "study")
    return root


def improve(root: Path, *args: str) -> int:
    return main(["--root", str(root), "improve", *args])


def prepare(root: Path, tmp_path: Path, rows: list[dict]) -> int:
    (tmp_path / "proposer.py").write_text(PROPOSER)
    (tmp_path / "rows.json").write_text(json.dumps(rows))
    proposer = [sys.executable, str(tmp_path / "proposer.py"), "{pass}", "{dir}"]
    return improve(
        root,
        "prepare",
        str(root / DIR),
        str(root / STUDY),
        "--",
        *proposer,
        str(tmp_path / "rows.json"),
    )


def sentence(root: Path, path: str, old: str, new: str, **keys: str) -> dict:
    """A suggested sentence for ``test_scale_of_nothing``: `old` becomes `new` in a file."""
    text = (root / path).read_text()
    assert old in text
    lines = difflib.unified_diff(
        text.splitlines(keepends=True),
        text.replace(old, new).splitlines(keepends=True),
        f"a/{path}",
        f"b/{path}",
    )
    row = {
        "unit": UNIT,
        "id": "test_scale_of_nothing",
        "kind": "sentence",
        "intent": "C-2",
        "code": "".join(lines),
        "reason": "the record leaves the case of zero open",
    }
    return row | keys


PLAINER = ("scale(a) is 2 * a and", "scale(a) is twice a, also for zero, and")


def answers(root: Path, tmp_path: Path, *given: tuple[str, str]) -> str:
    """The file that the page would download: a decision and a text for each item."""
    manifest = formats.load(root / DIR / "improve.toml", "improve")
    digest, _ = page_facts((root / DIR / "improve.html").read_text())
    now = utc_now()
    rows = [
        {
            "item": f"I{number}",
            "decision": decision,
            "reason": f"reason {number}",
            "code": code,
            "shown_at": now,
            "rated_at": now,
            "proposal": manifest["item"][number - 1]["kind"],
        }
        for number, (decision, code) in enumerate(given, 1)
    ]
    path = tmp_path / "answers.toml"
    path.write_text(
        formats.dump(
            "improve-rating",
            {
                "rater": "fixture-rater",
                "page_sha256": digest,
                "exported_at": now,
                "rating": rows,
            },
        )
    )
    return str(path)


def tracked(root: Path) -> dict[str, str]:
    """The hash of every committed file."""
    return {name: sha(root / name) for name in git(root, "ls-files").split()}


def test_kills_says_where_one_function_fails(tmp_path):
    root = make_study(tmp_path)
    found = kills(
        load_spec(root),
        UNIT,
        ["M004", "M007"],
        f"{EVALUATIONS}::test_scale_doubles",
        code=DOUBLES,
        modules={"rebuild": SOURCE},
        python=Path(sys.executable),
        timeout=60,
    )
    assert {name: bool(output) for name, output in found.items()} == {
        "original": False,
        "M004": True,
        "M007": False,
        "rebuild": False,
    }
    assert "assert scale(3) == 6" in found["M004"]
    assert "test_scale_doubles" not in (root / EVALUATIONS).read_text()


def test_only_a_suggestion_that_passes_every_check_is_shown(tmp_path, capsys):
    root = make_study(tmp_path)
    survivor = "def test_scale_of_one():\n    assert scale(1) == 2\n"
    rows = [
        GOOD[0],
        # claims a mutant that survives this function
        suggestion("M005", survivor, "M007"),
        suggestion("M007", "def test_shift():\n    assert shift(3) == 3\n"),
        suggestion("M008", "import os\n\ndef test_os():\n    assert os\n"),
    ]
    assert prepare(root, tmp_path, rows) == 0
    out = capsys.readouterr().out
    assert "suggestions: 1 shown, 3 failed a check" in out
    manifest = formats.load(root / DIR / "improve.toml", "improve")
    assert [i["function"] for i in manifest["item"]] == ["test_scale_doubles"]
    assert manifest["item"][0]["kills"] == ["M004", "M005"]
    assert [(d["id"], d["why"]) for d in manifest["dropped"]] == [
        ("M005", "does not kill M007"),
        ("M007", "fails with the original module"),
        ("M008", "is not one function"),
    ]
    page = (root / DIR / "improve.html").read_text()
    assert "kills M004, M005; passes on 1 of 2 accepted rebuilds" in page
    assert not re.search(r"<input[^>]*\bchecked", page)
    assert "test_shift():" not in page, "a function that fails is not shown"


def test_the_page_names_the_rebuild_that_a_suggestion_fails_on_and_the_open_gaps(
    tmp_path, capsys
):
    root = make_study(tmp_path)
    assert prepare(root, tmp_path, GOOD[:1]) == 0
    item = formats.load(root / DIR / "improve.toml", "improve")["item"][0]
    assert (item["passes"], item["rebuilds"]) == (1, 2)
    assert item["fails_on"] == ["calc-seed2-try1"]
    assert item["fails_with"][0].startswith("assert scale(3) == 6")
    page = (root / DIR / "improve.html").read_text()
    assert 'href="../study/calc-seed2-try1/calc-1.py"' in page
    assert "<code>assert scale(3) == 6" in page
    assert "If you accept it, such a rebuild is rejected from then on." in page
    assert "2 of 4 gaps are still without an evaluation" in page
    assert "kills M007, M008.</p>" in page
    capsys.readouterr()
    assert improve(root, "report", str(root / DIR)) == 0
    out = capsys.readouterr().out
    assert "1 of 2, fails on calc-seed2-try1 |" in out
    assert "Still without an evaluation:" in out
    assert f"- {UNIT} M007, line 14: `a - 1` becomes `a + 1`" in out
    assert "M004, line" not in out


def test_a_refused_suggestion_leaves_its_gaps_without_an_evaluation(tmp_path, capsys):
    root = make_study(tmp_path)
    assert prepare(root, tmp_path, GOOD) == 0
    assert (
        "still without an evaluation" not in (root / DIR / "improve.html").read_text()
    )
    file = answers(root, tmp_path, ("accept", DOUBLES), ("refuse", LOWERS))
    assert improve(root, "intake", str(root / DIR), file) == 0
    capsys.readouterr()
    assert improve(root, "report", str(root / DIR)) == 0
    out = capsys.readouterr().out
    assert "Still without an evaluation:" in out
    assert "M007, line" in out and "M008, line" in out and "M004, line" not in out


def test_prepare_builds_no_page_again_and_the_intake_says_so_in_plain_words(
    tmp_path, capsys
):
    root = make_study(tmp_path)
    (root / DIR).mkdir()
    (root / DIR / "notes.txt").write_text("mine\n")
    assert prepare(root, tmp_path, GOOD) == 2
    assert "holds files but no improve.toml" in capsys.readouterr().err
    assert (root / DIR / "notes.txt").read_text() == "mine\n"
    (root / DIR / "notes.txt").unlink()
    assert prepare(root, tmp_path, GOOD) == 0
    page = (root / DIR / "improve.html").read_bytes()
    capsys.readouterr()
    assert prepare(root, tmp_path, GOOD[:1]) == 0
    assert "the proposer was not asked again" in capsys.readouterr().out
    assert (root / DIR / "improve.html").read_bytes() == page
    file = Path(answers(root, tmp_path, ("accept", DOUBLES), ("accept", LOWERS)))
    digest, _ = page_facts(page.decode())
    file.write_text(file.read_text().replace(digest, "0" * 64))
    assert improve(root, "intake", str(root / DIR), str(file)) == 1
    out = capsys.readouterr().out
    assert "The page was built again after you opened it" in out
    assert "Reload the page, answer again and download the file again" in out
    assert not (root / DIR / "rating.toml").exists()


def test_a_round_without_a_suggestion_that_passes_is_refused(tmp_path, capsys):
    root = make_study(tmp_path)
    rows = [
        suggestion(
            "M004", "def test_nothing():\n    assert scale(0) == 0\n", intent="C-2"
        )
    ]
    assert prepare(root, tmp_path, rows) == 2
    assert "M004: does not kill M004" in capsys.readouterr().err
    assert not (root / DIR / "seal.toml").exists()
    assert prepare(root, tmp_path, GOOD) == 0, "the proposer is asked again"


@pytest.mark.parametrize(
    ("code", "why"),
    [
        ("def test_a(:\n", "does not parse"),
        ("def test_a():\n    assert scale.__name__\n", "uses the private name"),
        ("def test_add():\n    assert scale(3) == 6\n", "has the name of"),
    ],
)
def test_a_suggestion_must_be_one_new_public_test(tmp_path, capsys, code, why):
    root = make_study(tmp_path)
    assert prepare(root, tmp_path, [suggestion("M004", code)]) == 2
    assert why in capsys.readouterr().err


def test_the_intake_writes_patches_only_and_apply_commits_each_one_alone(
    tmp_path, capfd
):
    root = make_study(tmp_path)
    assert prepare(root, tmp_path, GOOD) == 0
    before = tracked(root)
    edited = "def test_shift_lowers_by_one():\n    assert shift(5) == 4\n"
    file = answers(root, tmp_path, ("accept", DOUBLES), ("change", edited))
    assert improve(root, "intake", str(root / DIR), file) == 0
    assert {name: sha(root / name) for name in before} == before
    decisions = formats.load(root / DIR / "decisions.toml", "improve-decisions")
    assert [r["patch"] for r in decisions["suggestion"]] == [
        "patches/1-scale_doubles.patch",
        "patches/2-shift_lowers_by_one.patch",
    ]
    assert improve(root, "check", str(root / DIR)) == 0
    capfd.readouterr()

    assert improve(root, "apply", str(root / DIR)) == 2
    assert "the tree is not clean" in capfd.readouterr().err
    git(root, "add", ".")
    git(root, "commit", "-q", "-m", "answers")
    start = git(root, "rev-parse", "HEAD").strip()
    assert improve(root, "apply", str(root / DIR)) == 0
    out = capfd.readouterr().out
    assert "$ babregen check" in out and "$ babregen stale" in out
    assert "0 errors" in out
    log = git(root, "log", "--reverse", "--format=%s", f"{start}..").splitlines()
    assert log == [
        f"test: add test_scale_doubles for {UNIT} C-2",
        f"test: add test_shift_lowers_by_one for {UNIT} C-2",
    ]
    assert git(root, "show", "--name-only", "--format=", "HEAD").split() == [
        RECORD,
        EVALUATIONS,
    ]
    assert edited.strip() in (root / EVALUATIONS).read_text()
    assert '"test_scale_doubles",\n' in (root / RECORD).read_text()
    assert git(root, "status", "--porcelain") == ""
    assert not git(root, "diff", "--name-only", start, "--", STUDY)
    assert (
        improve(root, "check", str(root / DIR)) == 0
    ), "applied patches are no finding"
    assert improve(root, "report", str(root / DIR)) == 0
    assert "| I2 |" in capfd.readouterr().out
    head = git(root, "rev-parse", "HEAD")
    assert improve(root, "apply", str(root / DIR)) == 0
    assert "nothing to apply" in capfd.readouterr().out
    assert git(root, "rev-parse", "HEAD") == head


def test_an_edited_text_is_checked_again_and_a_refusal_writes_no_patch(
    tmp_path, capsys
):
    root = make_study(tmp_path)
    assert prepare(root, tmp_path, GOOD) == 0
    weak = "def test_scale_doubles():\n    assert scale(0) == 0\n"
    file = answers(root, tmp_path, ("change", weak), ("refuse", LOWERS))
    assert improve(root, "intake", str(root / DIR), file) == 1
    assert "I1: the edited text kills no mutant" in capsys.readouterr().out
    assert not (root / DIR / "rating.toml").exists()
    file = answers(root, tmp_path, ("accept", weak), ("refuse", LOWERS))
    assert improve(root, "intake", str(root / DIR), file) == 1
    assert "edited but the decision is accept" in capsys.readouterr().out
    file = answers(root, tmp_path, ("refuse", DOUBLES), ("refuse", LOWERS))
    assert improve(root, "intake", str(root / DIR), file) == 0
    assert "wrote 0 patches" in capsys.readouterr().out
    assert not list((root / DIR / "patches").iterdir())


def test_the_intake_refuses_answers_about_files_that_changed(tmp_path, capsys):
    root = make_study(tmp_path)
    assert prepare(root, tmp_path, GOOD) == 0
    file = answers(root, tmp_path, ("accept", DOUBLES), ("accept", LOWERS))
    (root / EVALUATIONS).write_text((root / EVALUATIONS).read_text() + "\n")
    assert improve(root, "intake", str(root / DIR), file) == 2
    assert "changed since the suggestions were prepared" in capsys.readouterr().err


def test_apply_refuses_a_study_with_runs_of_the_plan_missing(tmp_path, capsys):
    root = make_study(tmp_path)
    assert prepare(root, tmp_path, GOOD) == 0
    file = answers(root, tmp_path, ("accept", DOUBLES), ("accept", LOWERS))
    assert improve(root, "intake", str(root / DIR), file) == 0
    (root / "regen" / "ui.toml").write_text(
        f'format = 1\nstudy = "study"\n[plan]\nunits = ["{UNIT}"]\n[plan.limits]\nruns = 3\n'
    )
    git(root, "add", ".")
    git(root, "commit", "-q", "-m", "answers and a plan")
    head = git(root, "rev-parse", "HEAD")
    assert improve(root, "apply", str(root / DIR)) == 2
    assert "1 of the 1 arms of the plan are still open" in capsys.readouterr().err
    assert git(root, "rev-parse", "HEAD") == head


def test_apply_waits_for_a_stuck_seed_until_a_deviation_leaves_it_out(tmp_path, capfd):
    root = make_study(tmp_path)
    taken_in(root, tmp_path, GOOD)
    (root / "regen" / "ui.toml").write_text(
        f'format = 1\nstudy = "study"\n[plan]\nunits = ["{UNIT}"]\n[plan.limits]\nruns = 2\n'
        "first_seed = 3\n"
    )
    run = root / STUDY / "calc-seed3-try1"
    run.mkdir()
    (run / "run.toml").write_text(
        f'unit = "{UNIT}"\nprotocol = "regeneration"\nstatus = "aborted"\n'
        "[generator]\nseed = 3\n"
    )
    for seed in (4, 5):
        other = root / STUDY / f"calc-seed{seed}-try1"
        other.mkdir()
        (other / "run.toml").write_text(
            f'unit = "{UNIT}"\nprotocol = "regeneration"\nstatus = "completed"\n'
            f"accepted = true\n[generator]\nseed = {seed}\n"
        )
    git(root, "add", ".")
    git(root, "commit", "-q", "-m", "a seed that stays aborted")
    capfd.readouterr()
    assert improve(root, "apply", str(root / DIR)) == 2
    assert "1 of the 1 arms of the plan are still open" in capfd.readouterr().err
    append(root / STUDY, 3, "Seed 3 stayed aborted.", left_out_id(UNIT, "full", 3))
    git(root, "add", ".")
    git(root, "commit", "-q", "-m", "seed 3 is left out")
    assert improve(root, "apply", str(root / DIR)) == 0
    assert "I2: committed as" in capfd.readouterr().out


def test_a_sentence_is_shown_with_the_runs_it_rests_on_and_with_its_limit(
    tmp_path, capsys
):
    root = make_study(tmp_path, failing=True)
    rows = [sentence(root, RECORD, *PLAINER), GOOD[0]]
    assert prepare(root, tmp_path, rows) == 0
    manifest = formats.load(root / DIR / "improve.toml", "improve")
    assert [
        (f["evaluation"], f["count"], f["scored"]) for f in manifest["failing"]
    ] == [("test_scale_of_nothing", 2, 2)]
    assert manifest["failing"][0]["runs"] == ["calc-seed1-try1", "calc-seed2-try1"]
    assert len(manifest["candidate"]) == 4
    assert [(i["kind"], i["function"], i["path"]) for i in manifest["item"]] == [
        ("evaluation", "test_scale_doubles", EVALUATIONS),
        ("sentence", "test_scale_of_nothing", RECORD),
    ]
    page = (root / DIR / "improve.html").read_text()
    assert "additional durable evaluations and changed sentences" in page
    assert "+invariant = &quot;scale(a) is twice a, also for zero, and" in page
    assert "fails in the first scored candidate of 2 of 2 runs" in page
    # every link names a file: the candidate, its test output and the record of the run
    for file in ("calc-1.py", "evaluations-1.txt", "run.toml"):
        assert f'href="../study/calc-seed1-try1/{file}"' in page
    assert 'href="../study/calc-seed1-try1"' not in page
    assert 'href="../../units/core.calc.toml"' in page
    assert f'href="../../../{EVALUATIONS}"' in page
    # the change stands in the item, and the failure is the line with its values
    # the change stands in the item as the text now and the text suggested, the new
    # words marked, and the patch is a field for the decision change only
    assert (
        "Now, from line" in page
        and "Suggested. What is new is marked in green:" in page
    )
    # added text is green and removed text is red, as in the interface
    assert "pre.change .a{background:#e6f2e8;color:#1d6b2f}" in page
    assert (
        "pre.change .d{background:#fbe9e9;color:#a01818}" in page
        and "line-through" in page
    )
    assert '<pre class="change words">' in page and '<span class="a">' in page
    assert "<p data-sentence>" in page
    # the failure is the line with its file, and the whole evaluation can be opened
    assert "<code>assert 1 == 0</code>" in page
    assert re.search(
        r'<a href="[^"]*" title="[^"]*" data-line="\d+">' + EVALUATIONS, page
    )
    assert "The evaluation: lines " in page and f"of {EVALUATIONS}</summary>" in page
    # after the download the page names the commands, with the directory and the file
    assert (
        "babregen improve intake regen/runs/" in page and "~/Downloads/improve-" in page
    )
    assert "babregen improve apply regen/runs/" in page
    # what holds for every sentence stands once, above the items
    assert page.count("<strong>A check cannot see a paraphrase</strong>") == 1
    assert page.count("PROV08 (the newest archived run judged other records)") == 1
    assert "only new runs show its effect" in page
    capsys.readouterr()
    assert improve(root, "report", str(root / DIR)) == 0
    out = capsys.readouterr().out
    assert "| I2 | sentence |" in out and "cannot find a paraphrase" in out


@pytest.mark.parametrize(
    ("path", "old", "new", "why"),
    [
        (RECORD, PLAINER[0], "scale(a) gives return a * 2 and", "copies from the line"),
        (
            RECORD,
            PLAINER[0],
            "a try gave return a + a + 1 - 0 and",
            "of the module or a candidate",
        ),
        (RECORD, PLAINER[0], "scale(a) is 2.0000001 * a and", "holds the number"),
        (RECORD, 'pace = "fast"', 'pace = "slow"', "more than a prose field"),
        (MODULE, "return a * 2", "return a + a", "that is no docstring line"),
        (MODULE, 'Add two numbers."""', 'Add."""; a = 0', "that is no docstring line"),
        (EVALUATIONS, "scale(0) == 0", "scale(0) == 1", "which it must not change"),
        (RECORD, "# SPDX", "# also SPDX", "changes nothing that a generator reads"),
    ],
)
def test_a_sentence_that_leaks_or_changes_more_than_prose_is_not_shown(
    tmp_path, capsys, path, old, new, why
):
    root = make_study(tmp_path, failing=True)
    record = root / RECORD
    record.write_text("# SPDX line\n" + record.read_text())
    git(root, "commit", "-q", "-a", "-m", "a comment")
    assert prepare(root, tmp_path, [sentence(root, path, old, new)]) == 2
    assert why in capsys.readouterr().err


def test_a_sentence_must_be_about_a_failing_evaluation_and_a_docstring_line_passes(
    tmp_path, capsys
):
    root = make_study(tmp_path, failing=True)
    doc = (MODULE, "Add two numbers.", "Add two numbers and give their sum.")
    rows = [sentence(root, *doc), sentence(root, *doc, id="M004", kills=["M004"])]
    assert prepare(root, tmp_path, rows) == 0
    manifest = formats.load(root / DIR / "improve.toml", "improve")
    assert [(i["kind"], i["path"]) for i in manifest["item"]] == [("sentence", MODULE)]
    assert [(d["id"], d["why"]) for d in manifest["dropped"]] == [
        ("M004", "is no evaluation, which M004 asks for")
    ]


def test_a_docstring_line_passes_although_an_archived_run_judged_the_module(
    tmp_path, capsys
):
    root = make_study(tmp_path, failing=True)
    run = root / STUDY / "calc-seed1-try1" / "run.toml"
    text = run.read_text().replace(f'"{UNIT}"', f'"{Path(RECORD).stem}"')
    inputs = f'[inputs]\nmodule_sha256 = "{sha(root / MODULE)}"\n[generator]'
    run.write_text(text.replace("[generator]", inputs, 1))
    git(root, "commit", "-q", "-a", "-m", "the hash of the module")
    row = sentence(root, MODULE, "Add two numbers.", "Add two numbers and say so.")
    main(["--root", str(root), "check"])
    assert "PROV09" not in capsys.readouterr().out
    assert prepare(root, tmp_path, [row]) == 0
    module = root / MODULE
    module.write_text(module.read_text().replace("Add two numbers.", "Add them."))
    capsys.readouterr()
    main(["--root", str(root), "check"])
    assert "PROV09" in capsys.readouterr().out, "such an edit always gives PROV09"


def test_an_accepted_sentence_is_one_commit_of_prose_before_the_evaluations(
    tmp_path, capfd
):
    root = make_study(tmp_path, failing=True)
    assert prepare(root, tmp_path, [sentence(root, RECORD, *PLAINER), GOOD[0]]) == 0
    code = formats.load(root / DIR / "improve.toml", "improve")["item"][1]["code"]
    leak = code.replace("twice a, also for zero", "return a * 2")
    file = answers(root, tmp_path, ("accept", DOUBLES), ("change", leak))
    assert improve(root, "intake", str(root / DIR), file) == 1
    assert "I2: the edited text copies from the line" in capfd.readouterr().out
    edited = code.replace("also for zero", "and 0 for 0")
    file = answers(root, tmp_path, ("accept", DOUBLES), ("change", edited))
    assert improve(root, "intake", str(root / DIR), file) == 0
    decisions = formats.load(root / DIR / "decisions.toml", "improve-decisions")
    assert [(r["kind"], r["patch"]) for r in decisions["suggestion"]] == [
        ("evaluation", "patches/2-scale_doubles.patch"),
        ("sentence", "patches/1-sentence-scale_of_nothing.patch"),
    ]
    tests = sha(root / EVALUATIONS)
    git(root, "add", ".")
    git(root, "commit", "-q", "-m", "answers")
    start = git(root, "rev-parse", "HEAD").strip()
    assert improve(root, "apply", str(root / DIR)) == 0
    assert "0 errors" in capfd.readouterr().out
    log = git(root, "log", "--reverse", "--format=%s", f"{start}..").splitlines()
    assert log == [
        f"docs: change a sentence of {UNIT} for C-2",
        f"test: add test_scale_doubles for {UNIT} C-2",
    ]
    assert git(root, "show", "--name-only", "--format=", "HEAD~1").split() == [RECORD]
    assert sha(root / EVALUATIONS) != tests
    assert "twice a, and 0 for 0, and" in (root / RECORD).read_text()
    assert "test_scale_of_nothing that fails in first candidates" in git(
        root, "log", "-1", "--format=%b", "HEAD~1"
    )
    assert improve(root, "check", str(root / DIR)) == 0


def test_a_patch_is_placed_by_its_lines_and_refused_where_they_are_not_once():
    patch = "--- a/r.toml\n+++ b/r.toml\n@@ -7,2 +7,2 @@\n a = 1\n-b = 1\n+b = 2\n"
    assert patched({"r.toml": "x = 0\na = 1\nb = 1\n"}, patch) == {
        "r.toml": "x = 0\na = 1\nb = 2\n"
    }
    for text, why in (
        ("a = 1\nb = 1\na = 1\nb = 1\n", "there 2 times"),
        ("a = 1\nb = 3\n", "there 0 times"),
    ):
        with pytest.raises(ValueError, match=why):
            patched({"r.toml": text}, patch)
    with pytest.raises(ValueError, match="which it must not change"):
        patched({"other.toml": ""}, patch)
    with pytest.raises(ValueError, match="is no unified diff"):
        patched({"r.toml": ""}, "make it better")


def test_the_leak_rule_spares_what_the_bundle_holds_and_short_lines():
    module = 'def f(a):\n    """Give a number."""\n    x = a * 2 + 1\n    return x\n'
    old = {"m.py": module}

    def fault(words: str, bundle: str = "") -> str:
        new = {"m.py": module.replace("Give a number.", words)}
        return sentence_fault("r.toml", old, new, [module], bundle)

    assert "copies from the line `x = a * 2 + 1`" in fault("Set x = a * 2 + 1 first.")
    assert fault("Set x = a * 2 + 1 first.", "Hint: x = a * 2 + 1") == ""
    assert "copies from the line" in fault("Give = a * 2 + 1 for a."), "a part of it"
    assert fault("Give a * 2, then more.") == "", "three tokens are no copy"
    assert fault("Give return x, a number.") == "", "a line of two tokens is no copy"
    assert fault("Give twice a and one more.") == "", "a paraphrase passes the rule"
    assert "holds the number 3.14159" in fault("Give about 3.14159.")
    assert fault("Give about 3.14159.", "pi is 3.14159") == ""
    assert fault("Give at most 10000 or 3.14.") == ""


def test_the_leak_rule_reads_an_added_line_that_the_module_holds_elsewhere():
    module = 'def add(a, b):\n    """Add two numbers.\n    """\n    return a + b\n'
    new = module.replace("numbers.\n", "numbers.\n\n    return a + b\n")
    why = sentence_fault("r.toml", {"m.py": module}, {"m.py": new}, [module], "")
    assert "copies from the line `return a + b`" in why


@pytest.mark.parametrize(
    "value",
    [
        r'"Do d[\"a\"][\"b\"] = v."',
        r'"Do d[\u0022a\u0022][\u0022b\u0022] = v."',
        '"""Set x = a \\\n* 2 first."""',
    ],
)
def test_the_leak_rule_reads_a_record_as_the_bundle_shows_it(value):
    module = 'def f(d, v, a):\n    d["a"]["b"] = v\n    x = a * 2\n    return d, x\n'
    old = {"r.toml": 'summary = "s"\n[[intent]]\nid = "C-1"\nreason = "r"\n'}
    for key in ('"s"', '"r"'):
        new = {"r.toml": old["r.toml"].replace(key, value)}
        why = sentence_fault("r.toml", old, new, [module], "")
        assert "copies from the line" in why


def test_the_leak_rule_reads_a_docstring_as_the_bundle_shows_it():
    module = 'def f(d, v):\n    """Give d."""\n    d["a"]["b"] = v\n    return d\n'
    new = module.replace("Give d.", r"Do d[\"a\"][\"b\"] = v.")
    why = sentence_fault("r.toml", {"m.py": module}, {"m.py": new}, [module], "")
    assert "copies from the line" in why


def test_the_leak_rule_compares_whole_numbers():
    old, new = {"r.toml": 'summary = "s"\n'}, {"r.toml": 'summary = "Take 12345."\n'}
    why = sentence_fault("r.toml", old, new, [], "The limit is 123456.")
    assert "holds the number 12345," in why
    assert sentence_fault("r.toml", old, new, [], "The limit is 12345.") == ""


def taken_in(root: Path, tmp_path: Path, rows: list[dict]) -> None:
    """Prepare, accept every suggestion, take the answers in and commit them."""
    assert prepare(root, tmp_path, rows) == 0
    given = [("accept", row["code"]) for row in rows]
    assert (
        improve(root, "intake", str(root / DIR), answers(root, tmp_path, *given)) == 0
    )
    git(root, "add", ".")
    git(root, "commit", "-q", "-m", "answers")


@pytest.mark.parametrize("name", [EVALUATIONS, RECORD])
def test_a_file_without_a_final_newline_gives_patches_that_apply(tmp_path, name):
    root = make_study(tmp_path)
    file = root / name
    file.write_text(file.read_text().rstrip("\n"))
    git(root, "commit", "-q", "-a", "-m", "no newline")
    taken_in(root, tmp_path, GOOD)
    assert improve(root, "apply", str(root / DIR)) == 0
    assert git(root, "status", "--porcelain") == ""
    assert "def test_shift_lowers_by_one" in (root / EVALUATIONS).read_text()


def test_answers_are_kept_usable_if_a_patch_would_not_apply(
    tmp_path, capsys, monkeypatch
):
    root = make_study(tmp_path)
    assert prepare(root, tmp_path, GOOD) == 0
    file = answers(root, tmp_path, ("accept", DOUBLES), ("accept", LOWERS))
    with monkeypatch.context() as patch:
        patch.setattr(
            difflib,
            "unified_diff",
            lambda *args: ["--- a/x\n", "+++ b/x\n", "@@ -1 +1 @@\n", "-x\n"],
        )
        capsys.readouterr()
        assert improve(root, "intake", str(root / DIR), file) == 1
    assert "do not apply together" in capsys.readouterr().out
    assert not (root / DIR / "rating.toml").exists()
    assert improve(root, "intake", str(root / DIR), file) == 0


@pytest.mark.parametrize(
    "item",
    [
        'id = "C-3"\nscope = "scale"\ninvariant = "scale(3) is 6"\nreason = "x"\n',
        (
            'id = \'C-3\'\nscope = "scale"\ninvariant = "scale(3) is 6"\n'
            'reason = "x"\nevaluations = []\n'
        ),
    ],
)
def test_an_intent_item_without_a_list_or_in_single_quotes_takes_a_name(tmp_path, item):
    root = make_study(tmp_path)
    record = root / RECORD
    record.write_text(record.read_text() + "\n[[intent]]\n" + item)
    git(root, "commit", "-q", "-a", "-m", "a third item")
    taken_in(root, tmp_path, [suggestion("M004", DOUBLES, "M005", intent="C-3")])
    assert improve(root, "apply", str(root / DIR)) == 0
    found = tomllib.loads(record.read_text())["intent"]
    assert found[-1]["evaluations"] == ["test_scale_doubles"]


@pytest.mark.parametrize(
    "names",
    ['"evaluations" = []', 'evaluations = [\n    "test_scale_of_nothing",  # [1]\n]'],
)
def test_a_suggestion_whose_patch_cannot_be_built_is_not_shown(tmp_path, capsys, names):
    root = make_study(tmp_path)
    record = root / RECORD
    record.write_text(
        record.read_text()
        + '\n[[intent]]\nid = "C-3"\nscope = "scale"\ninvariant = "scale(3) is 6"\n'
        f'reason = "x"\n{names}\n'
    )
    git(root, "commit", "-q", "-a", "-m", "a list that cannot be edited")
    rows = [suggestion("M004", DOUBLES, "M005", intent="C-3"), GOOD[1]]
    assert prepare(root, tmp_path, rows) == 0
    manifest = formats.load(root / DIR / "improve.toml", "improve")
    assert [i["function"] for i in manifest["item"]] == ["test_shift_lowers_by_one"]
    assert "cannot add test_scale_doubles" in manifest["dropped"][0]["why"]


def test_apply_refuses_anything_staged_elsewhere_in_the_repository(tmp_path, capsys):
    """The project is a subfolder of its repository, and ``git commit`` commits the
    whole index."""
    project = make_study(tmp_path)
    top = tmp_path / "mono"
    root = top / "project"
    top.mkdir()
    shutil.rmtree(project / ".git")
    project.rename(root)
    (top / "other.txt").write_text("a\n")
    git(top, "init", "-q")
    git(top, "config", "user.name", "fixture")
    git(top, "config", "user.email", "fixture@example.org")
    git(top, "add", ".")
    git(top, "commit", "-q", "-m", "init")
    taken_in(root, tmp_path, GOOD)
    (top / "other.txt").write_text("half done\n")
    git(top, "add", "other.txt")
    head = git(root, "rev-parse", "HEAD")
    assert improve(root, "apply", str(root / DIR)) == 2
    assert "other.txt" in capsys.readouterr().err
    assert git(root, "rev-parse", "HEAD") == head
    git(top, "commit", "-q", "-m", "other")
    assert improve(root, "apply", str(root / DIR)) == 0
    assert git(top, "show", "--name-only", "--format=", "HEAD").split() == [
        f"project/{RECORD}",
        f"project/{EVALUATIONS}",
    ]


def test_a_failed_commit_is_undone_and_a_second_apply_commits_the_rest(tmp_path, capfd):
    root = make_study(tmp_path)
    taken_in(root, tmp_path, GOOD)
    hook = root / ".git" / "hooks" / "pre-commit"
    # refuses the second evaluation and rewrites its file, as a formatter does
    hook.write_text(
        "#!/bin/sh\n"
        "if git diff --cached | grep -q '+def test_shift_lowers'; then\n"
        f"  echo >> {EVALUATIONS}\n  exit 1\nfi\n"
    )
    hook.chmod(0o755)
    start = git(root, "rev-parse", "HEAD").strip()
    capfd.readouterr()
    assert improve(root, "apply", str(root / DIR)) == 2
    assert "committed: I1; not committed: I2" in capfd.readouterr().err
    assert git(root, "status", "--porcelain") == ""
    hook.unlink()
    assert improve(root, "apply", str(root / DIR)) == 0
    out = capfd.readouterr().out
    assert "I2: committed as" in out and "I1: committed" not in out
    log = git(root, "log", "--reverse", "--format=%s", f"{start}..").splitlines()
    assert log == [
        f"test: add test_scale_doubles for {UNIT} C-2",
        f"test: add test_shift_lowers_by_one for {UNIT} C-2",
    ]


@pytest.mark.parametrize("applied", [0, 1])
def test_apply_refuses_an_input_that_changed_after_the_intake(
    tmp_path, capsys, applied
):
    root = make_study(tmp_path)
    taken_in(root, tmp_path, GOOD)
    if applied:
        git(root, "apply", f"{DIR}/patches/1-scale_doubles.patch")
        git(root, "commit", "-q", "-a", "-m", "the first one by hand")
    module = root / MODULE
    module.write_text(module.read_text() + "\n# a later line\n")
    git(root, "commit", "-q", "-a", "-m", "the module")
    head = git(root, "rev-parse", "HEAD")
    capsys.readouterr()
    assert improve(root, "apply", str(root / DIR)) == 2
    assert f"{MODULE}: changed since" in capsys.readouterr().err
    assert git(root, "rev-parse", "HEAD") == head


def test_prepare_asks_no_proposer_about_records_that_changed(tmp_path, capsys):
    root = make_study(tmp_path)
    weak = "def test_nothing():\n    assert scale(0) == 0\n"
    assert prepare(root, tmp_path, [suggestion("M004", weak)]) == 2
    test = root / EVALUATIONS
    test.write_text(test.read_text() + "\n\ndef test_extra():\n    assert True\n")
    git(root, "commit", "-q", "-a", "-m", "an edit")
    capsys.readouterr()
    assert prepare(root, tmp_path, GOOD) == 2
    err = capsys.readouterr().err
    assert f"{EVALUATIONS}: changed since" in err and "does not exist yet" in err
    assert not (root / DIR / "sealed" / "proposals.toml").exists()


def test_prepare_writes_nothing_into_the_study(tmp_path, capsys):
    root = make_study(tmp_path)
    (tmp_path / "rows.json").write_text(json.dumps(GOOD))
    (tmp_path / "proposer.py").write_text(PROPOSER)
    proposer = [sys.executable, str(tmp_path / "proposer.py"), "{pass}", "{dir}"]
    study = str(root / STUDY)
    for directory in (f"{study}/improve", study):
        args = [
            "prepare",
            directory,
            study,
            "--",
            *proposer,
            str(tmp_path / "rows.json"),
        ]
        assert improve(root, *args) == 2
        assert "lies in the study" in capsys.readouterr().err
    assert git(root, "status", "--porcelain") == ""


def test_two_sentences_for_the_same_lines_are_named_and_only_one_is_taken(
    tmp_path, capfd
):
    root = make_study(tmp_path, failing=True)
    # the first candidates fail a second evaluation of the same intent item
    for run in ("calc-seed1-try1", "calc-seed2-try1"):
        with (root / STUDY / run / "evaluations-1.txt").open("a") as file:
            file.write(
                "FAILED tests/test_regen_eval_calc.py::test_shift_gives_a_number\n"
                "    tests/test_regen_eval_calc.py:18: assert None is not None\n"
            )
    git(root, "commit", "-q", "-a", "-m", "a second failing evaluation")
    other = (PLAINER[0], "scale(a) is the double of a, with 0 for 0, and")
    rows = [
        sentence(root, RECORD, *PLAINER),
        sentence(root, RECORD, *other, id="test_shift_gives_a_number"),
    ]
    assert prepare(root, tmp_path, rows) == 0
    items = formats.load(root / DIR / "improve.toml", "improve")["item"]
    assert [i["kind"] for i in items] == ["sentence", "sentence"]
    page = (root / DIR / "improve.html").read_text()
    # each of the two names the other, and says what to do
    assert f"I1 and I2 change the same lines of {RECORD}." in page
    assert f"I2 and I1 change the same lines of {RECORD}." in page
    assert "Accept at most one of them and refuse the other." in page
    file = answers(root, tmp_path, ("accept", ""), ("accept", ""))
    assert improve(root, "intake", str(root / DIR), file) == 1
    assert "Accept one of them and refuse the other" in capfd.readouterr().out
    file = answers(root, tmp_path, ("accept", ""), ("refuse", ""))
    assert improve(root, "intake", str(root / DIR), file) == 0
