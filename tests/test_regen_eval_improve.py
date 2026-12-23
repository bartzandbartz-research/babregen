# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of `babregen improve`: from the gaps of a study to committed tests.

Everything here is a FIXTURE: the sample repository with a module whose evaluations leave
four mutants alive, a study of it with the verdict gap for each, and a proposer script that
writes the suggestions that a test gives it. The person is always ``fixture-rater``.
"""

from __future__ import annotations

import json
import re
import sys
import textwrap
from pathlib import Path

import pytest
from conftest import git
from gate_project import page_facts, sha

from babregen import load_spec, make_sample_repo
from babregen.cli import main
from babregen.judge import utc_now
from babregen.mutation import kills, mutation_score, score_toml
from babregen.review import formats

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


def make_study(tmp_path: Path) -> Path:
    """The repository with its committed study: two accepted rebuilds, four gaps."""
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
        (study / name / "calc-1.py").write_text(module)
        (study / name / "run.toml").write_text(
            f'unit = "{UNIT}"\nprotocol = "regeneration"\nstatus = "completed"\n'
            "accepted = true\n[generator]\nseed = 1\n"
            '[final]\nattempt = 1\nsha256 = "aa"\n[[attempt]]\nn = 1\n'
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


def answers(root: Path, tmp_path: Path, *given: tuple[str, str]) -> str:
    """The file that the page would download: a decision and a text for each item."""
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
            "proposal": "evaluation",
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
    assert improve(root, "apply", str(root / DIR)) == 2
    assert "patch" in capfd.readouterr().err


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
        f'format = 1\nstudy = "study"\n[plan]\nunits = ["{UNIT}"]\nseeds = [1, 2, 3]\n'
    )
    git(root, "add", ".")
    git(root, "commit", "-q", "-m", "answers and a plan")
    head = git(root, "rev-parse", "HEAD")
    assert improve(root, "apply", str(root / DIR)) == 2
    assert "2 of the 3 runs of the plan are completed" in capsys.readouterr().err
    assert git(root, "rev-parse", "HEAD") == head
