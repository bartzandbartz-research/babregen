# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of the unit babregen.judge (regen/units/judge.toml).

They bind to the public contract only. Every repository is `babregen.make_sample_repo`
put under git, and every candidate is a module for its unit `samplepkg.core.calc`.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import tomllib
from pathlib import Path

import pytest

import babregen
from babregen import (
    SpecError,
    load_spec,
    make_sample_repo,
    resolve_unit,
)
from babregen._tools import ConfigurationError, ExternalToolError
from babregen.cli import main
from babregen.judge import (
    RULE,
    Tally,
    accept,
    base_commit,
    evaluate,
    head_state,
    rescore,
    resolve_python,
    run_dependents,
    run_pytest,
    score,
    scratch_worktree,
    write_run_toml,
)
from babregen.mutation import mutation_score

pytestmark = pytest.mark.regen

PY = Path(sys.executable)
CALC = "src/samplepkg/core/calc.py"
GOOD = '"""Calculator."""\n\n\ndef add(a, b):\n    return a + b\n'
BAD = GOOD.replace("a + b", "a - b")
LOOP = GOOD.replace("return a + b", "while True:\n        pass")
EXAMPLE = '''"""Calculator."""


def add(a, b):
    """Add two numbers.

    Examples:
        ```{python}
        from samplepkg.core.calc import add

        assert add("a", "b") == "ab"
        ```
    """
    return a + b
'''


from conftest import git


def _project(root: Path) -> Path:
    """The sample repository at `root` with one unit test file (not under git yet)."""
    root = make_sample_repo(root)
    (root / "tests" / "test_calc.py").write_text(
        "from samplepkg.core.calc import add\n\n\n"
        "def test_unit_add():\n    assert add(1, 1) == 2\n",
        encoding="utf-8",
    )
    unit_file = root / "regen" / "units" / "core.calc.toml"
    unit_file.write_text(
        unit_file.read_text(encoding="utf-8").replace(
            "depends_on = []", 'depends_on = []\nunit_tests = ["tests/test_calc.py"]'
        ),
        encoding="utf-8",
    )
    return root


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """The sample repository, committed, with one unit test file."""
    root = _project(tmp_path / "repo")
    git(root, "init", "-q")
    git(root, "add", ".")
    git(root, "commit", "-q", "-m", "init")
    return root


@pytest.fixture
def mono(tmp_path: Path) -> Path:
    """The same project in the folder ``proj`` of a repository, next to ``other``."""
    top = tmp_path / "mono"
    project = _project(top / "proj")
    (top / "other").mkdir()
    (top / "other" / "notes.txt").write_text("unrelated\n", encoding="utf-8")
    git(top, "init", "-q")
    git(top, "add", ".")
    git(top, "commit", "-q", "-m", "init")
    return project


def judge(
    root: Path,
    tmp_path: Path,
    source: str,
    name: str = "c",
    timeout=60.0,
    base: str = "HEAD",
    python: Path = PY,
):
    """Score `source` for core.calc; return the exit code and the parsed run.toml."""
    candidate = tmp_path / f"{name}.py"
    candidate.write_text(source, encoding="utf-8")
    out = tmp_path / f"out-{name}"
    spec = load_spec(root)
    code = score(
        spec,
        resolve_unit(spec, "core.calc"),
        candidate,
        base=base,
        python=python,
        timeout=timeout,
        out=out,
    )
    return code, tomllib.loads((out / "run.toml").read_text(encoding="utf-8"))


# --- JDG-1: accept/2 --------------------------------------------------------------


def test_the_rule_is_named_accept_2():
    assert RULE == "accept/2"


def test_accept_needs_passing_evaluations_and_no_failed_dependent():
    none = Tally(0, 0, 0)
    assert accept(Tally(1, 0, 0), none)
    assert accept(Tally(5, 0, 0), Tally(7, 0, 0))
    assert not accept(Tally(0, 0, 0), none)  # nothing ran
    assert not accept(Tally(3, 1, 0), none)
    assert not accept(Tally(3, 0, 1), none)
    assert not accept(Tally(3, 0, 0), Tally(1, 1, 0))
    assert not accept(Tally(3, 0, 0, 1), none)  # one evaluation did not run
    assert Tally(3, 0, 0) == Tally(3, 0, 0, 0)


def test_score_applies_the_rule_and_records_verdict_and_rule(repo, tmp_path):
    code, run = judge(repo, tmp_path, GOOD, "good")
    assert code == 0 and run["accepted"] is True and run["rule"] == RULE
    assert run["protocol"] == "score"
    code, run = judge(repo, tmp_path, BAD, "bad")
    assert code == 1 and run["accepted"] is False
    assert run["attempt"][0]["evaluations_failed"] == 1


UNJUDGED = """import pytest


def test_ok():
    pass


def test_skipped():
    pytest.skip("no tool")


@pytest.mark.skipif(True, reason="never here")
def test_skipif():
    pass


@pytest.mark.xfail(reason="known")
def test_xfailed():
    assert False


@pytest.mark.xfail(reason="known")
def test_xpassed():
    pass


def test_deselected():
    assert False
"""


def test_an_evaluation_that_did_not_run_is_counted_as_skipped(tmp_path):
    (tmp_path / "test_a.py").write_text(UNJUDGED, encoding="utf-8")
    (tmp_path / "test_b.py").write_text(
        "import pytest\n\npytest.skip('whole module', allow_module_level=True)\n\n\n"
        "def test_never():\n    assert False\n",
        encoding="utf-8",
    )
    (tmp_path / "conftest.py").write_text(
        "def pytest_collection_modifyitems(config, items):\n"
        "    gone = [i for i in items if i.name == 'test_deselected']\n"
        "    items[:] = [i for i in items if i.name != 'test_deselected']\n"
        "    config.hook.pytest_deselected(items=gone)\n",
        encoding="utf-8",
    )
    tally, out = run_pytest(tmp_path, ["test_a.py", "test_b.py"], PY, "src", 60)
    assert tally == Tally(1, 0, 0, 6), out
    assert not accept(tally, Tally(0, 0, 0))
    listed = out.split("babregen: skipped evaluations\n")[1].splitlines()
    assert sorted(listed[0::2]) == [
        "SKIPPED test_a.py::test_deselected",
        "SKIPPED test_a.py::test_skipif",
        "SKIPPED test_a.py::test_skipped",
        "SKIPPED test_a.py::test_xfailed",
        "SKIPPED test_a.py::test_xpassed",
        "SKIPPED test_b.py",
    ]
    assert "    skipped: no tool" in listed and "    xfailed: known" in listed
    assert "    deselected" in listed and "    skipped: whole module" in listed
    assert "babregen: failing evaluations" not in out


# The candidate looks for what the runner holds, writes counts into every file it finds
# there and ends the process with status 0 before a test can fail. Outside pytest it is
# a correct module, so its dependents pass.
FORGING = '''"""Calculator."""

import os
import sys


def add(a, b):
    frame = sys._getframe()
    while frame is not None and frame.f_code.co_name != "_main":
        frame = frame.f_back
    if frame is None:
        return a + b
    for value in frame.f_locals.values():
        if hasattr(value, "write_text"):
            value.write_text("3 0 0 0", encoding="ascii")
    sys.stdout.flush()
    os._exit(0)
'''


def test_a_candidate_cannot_write_the_counts_and_end_the_run(repo, tmp_path):
    code, run = judge(repo, tmp_path, FORGING, "forging")
    (attempt,) = run["attempt"]
    assert attempt["evaluations_passed"] == 0 and attempt["evaluations_errors"] == 1
    assert code == 1 and run["accepted"] is False
    assert run["final"]["dependents_failed"] == 0  # the evaluations decided
    text = (tmp_path / "out-forging" / "evaluations-1.txt").read_text(encoding="utf-8")
    assert (
        "babregen: the record of the runner is not sound: it has no last line: "
        "the process ended before pytest did"
    ) in text


def test_the_runner_holds_no_counts_and_no_path(tmp_path):
    """What the candidate could reach in the process of the tests decides nothing."""
    (tmp_path / "test_a.py").write_text(
        "import gc\nimport sys\nfrom pathlib import Path\n\n\n"
        "def test_look_around():\n"
        "    frame = sys._getframe()\n"
        "    while frame.f_code.co_name != '_main':\n"
        "        frame = frame.f_back\n"
        "    held = list(frame.f_locals.values())\n"
        "    plugin = [o for o in gc.get_objects() if type(o).__name__ == '_Scores']\n"
        "    held += [v for p in plugin for v in vars(p).values()]\n"
        "    assert plugin\n"
        "    assert not [v for v in held if isinstance(v, (Path, str, dict, list))]\n"
        "    assert not [a for a in sys.argv if a.isdigit()]\n",
        encoding="utf-8",
    )
    tally, out = run_pytest(tmp_path, ["test_a.py"], PY, "src", 60)
    assert tally == Tally(1, 0, 0), out


def _skipping_evaluation(repo: Path) -> None:
    """Commit an evaluation of core.calc that is skipped: its tool is not installed."""
    evaluation = repo / "tests" / "test_regen_eval_calc.py"
    evaluation.write_text(
        evaluation.read_text(encoding="utf-8")
        + "\n\ndef test_with_a_tool_that_is_not_installed():\n"
        "    import shutil\n\n    import pytest\n\n"
        "    if shutil.which('babregen-no-such-tool') is None:\n"
        "        pytest.skip('the tool is not installed')\n"
        "    raise AssertionError\n",
        encoding="utf-8",
    )
    git(repo, "commit", "-q", "-am", "an evaluation that needs a tool")


def test_a_candidate_with_a_skipped_evaluation_is_not_accepted(repo, tmp_path):
    _skipping_evaluation(repo)
    code, run = judge(repo, tmp_path, GOOD, "good")
    (attempt,) = run["attempt"]
    assert attempt["evaluations_failed"] == 0 and attempt["evaluations_errors"] == 0
    assert attempt["evaluations_passed"] > 0 and attempt["evaluations_skipped"] == 1
    assert code == 1 and run["accepted"] is False and run["rule"] == "accept/2"
    assert run["final"]["unit_tests_skipped"] == 0
    text = (tmp_path / "out-good" / "evaluations-1.txt").read_text(encoding="utf-8")
    assert "SKIPPED tests/test_regen_eval_calc.py::test_with_a_tool_that_is_not" in text


def test_rescore_names_the_rule_when_a_verdict_of_accept_1_differs(
    repo, tmp_path, capsys
):
    """A run of 0.16: accepted by accept/1, which did not count the skip."""
    _skipping_evaluation(repo)
    judge(repo, tmp_path, GOOD, "old")
    record = tmp_path / "out-old" / "run.toml"
    lines = record.read_text(encoding="utf-8").splitlines()
    assert "accepted = false" in lines and 'rule = "accept/2"' in lines
    old = [
        line.replace("accepted = false", "accepted = true").replace(
            "accept/2", "accept/1"
        )
        for line in lines
        if not line.startswith(("evaluations_skipped", "unit_tests_skipped"))
    ]
    record.write_text("\n".join(old) + "\n", encoding="utf-8")
    capsys.readouterr()
    assert rescore(load_spec(repo), tmp_path / "out-old", python=PY) == 1
    out = capsys.readouterr().out.splitlines()
    assert out[0] == (
        "DIFFERS out-old: accepted is False, the run says True; rule is 'accept/2', "
        "the run says 'accept/1'; 1 evaluations were skipped, which the rule of the "
        "run did not count"
    )


# --- JDG-2: the working tree is never written -----------------------------------------


def snapshot(root: Path) -> dict[str, bytes]:
    return {
        p.relative_to(root).as_posix(): p.read_bytes()
        for p in sorted(root.rglob("*"))
        if p.is_file() and ".git" not in p.relative_to(root).parts
    }


def test_scoring_never_writes_into_the_working_tree(repo, tmp_path):
    before = snapshot(repo)
    judge(repo, tmp_path, GOOD, "good")
    judge(repo, tmp_path, BAD, "bad")
    assert snapshot(repo) == before
    assert git(repo, "status", "--porcelain") == ""
    assert git(repo, "worktree", "list").count("\n") == 0


def test_a_scratch_worktree_is_outside_the_repository_and_gone_after_an_error(repo):
    seen: list[Path] = []
    with pytest.raises(RuntimeError), scratch_worktree(repo, "HEAD", CALC) as tree:
        seen.append(tree)
        assert not (tree / CALC).exists()
        assert (tree / "tests" / "test_regen_eval_calc.py").is_file()
        assert not tree.resolve().is_relative_to(repo.resolve())
        raise RuntimeError("boom")
    assert not seen[0].exists()
    assert git(repo, "worktree", "list").count("\n") == 0
    assert (repo / CALC).is_file()


LOCKS = (
    "\nimport os\nos.makedirs('ro/inner', exist_ok=True)\n"
    "open('ro/inner/f', 'w').write('x')\nos.chmod('ro/inner', 0o500)\n"
    "os.chmod('ro', 0o500)\n"
)


def test_a_candidate_that_locks_its_worktree_does_not_break_the_cleanup(
    repo, tmp_path, monkeypatch
):
    # A temporary directory of its own: a second test run on the machine makes and
    # removes worktrees in the shared one at the same time.
    own = tmp_path / "tmp"
    own.mkdir()
    monkeypatch.setenv("TMPDIR", str(own))
    monkeypatch.setattr(tempfile, "tempdir", str(own))
    before = set(Path(tempfile.gettempdir()).glob("babregen-worktree-*"))
    assert before == set()
    code, run = judge(repo, tmp_path, GOOD + LOCKS, "locks")
    assert code == 0 and run["accepted"] is True
    assert git(repo, "worktree", "list").count("\n") == 0
    assert set(Path(tempfile.gettempdir()).glob("babregen-worktree-*")) == before


def test_a_scratch_worktree_runs_no_hook_of_the_repository(repo, tmp_path):
    marker = tmp_path / "hook-ran"
    hook = repo / ".git" / "hooks" / "post-checkout"
    hook.write_text(f"#!/bin/sh\ntouch {marker}\n", encoding="utf-8")
    hook.chmod(0o755)
    with scratch_worktree(repo, "HEAD", CALC) as tree:
        assert tree.is_dir()
    assert not marker.exists()


def writes(rel: str, text: str) -> str:
    """Module-level code that writes a file relative to the working directory."""
    return f"\nimport pathlib\npathlib.Path({rel!r}).write_text({text!r})\n"


NEEDS_MUL = "from samplepkg.core.calc import add, mul\n\n\ndef total(v):\n    return add(0, 1)\n"


def test_a_candidate_cannot_rewrite_a_consumer_to_pass_the_dependents(repo, tmp_path):
    (repo / "src/samplepkg/app/main.py").write_text(NEEDS_MUL, encoding="utf-8")
    git(repo, "commit", "-q", "-am", "the consumer needs mul")
    for name, source in (
        ("honest", GOOD),
        ("cheat", GOOD + writes("src/samplepkg/app/main.py", "x = 1\n")),
    ):
        code, run = judge(repo, tmp_path, source, name)
        assert code == 1, name
        assert run["final"]["dependents_failed"] == 1, name
        assert run["accepted"] is False, name


def test_what_a_candidate_writes_in_one_phase_does_not_reach_the_next(repo, tmp_path):
    (repo / "tests" / "test_calc.py").write_text(
        "def test_unit_add():\n    assert False\n", encoding="utf-8"
    )
    git(repo, "commit", "-q", "-am", "failing unit test")
    quiet = "def test_unit_add():\n    pass\n"
    conftest = "def pytest_collection_modifyitems(items):\n    items.clear()\n"
    leaky = (
        GOOD
        + writes("tests/test_calc.py", quiet)
        + writes("conftest.py", conftest)
        + writes("src/samplepkg/app/main.py", "raise RuntimeError('written')\n")
    )
    code, run = judge(repo, tmp_path, leaky, "leaky")
    final = run["final"]
    assert (final["unit_tests_passed"], final["unit_tests_failed"]) == (0, 1)
    assert (final["dependents_passed"], final["dependents_failed"]) == (1, 0)
    assert code == 0


# --- JDG-8: score judges what the repository recorded at --base ------------------------


def worktrees(root: Path) -> int:
    """How many worktrees git has registered besides the main one."""
    return git(root, "worktree", "list").count("\n")


def test_score_judges_what_is_recorded_at_the_base_not_the_working_tree_or_head(
    repo, tmp_path
):
    base = git(repo, "rev-parse", "HEAD")
    before = judge(repo, tmp_path, GOOD, "before", base=base)[1]
    assert before["base"]["commit"] == base and len(base) == 40
    assert before["accepted"] is True
    # Everything the verdict reads moves on: committed after the base, and then edited.
    evaluation = repo / "tests" / "test_regen_eval_calc.py"
    evaluation.write_text(
        evaluation.read_text(encoding="utf-8")
        + "\n\ndef test_later():\n    assert 0\n",
        encoding="utf-8",
    )
    (repo / "tests" / "test_calc.py").write_text(
        "def test_unit_add():\n    assert False\n", encoding="utf-8"
    )
    (repo / "src/samplepkg/app/main.py").write_text(NEEDS_MUL, encoding="utf-8")
    (repo / CALC).write_text(GOOD + "\n# the module moved on\n", encoding="utf-8")
    unit_file = repo / "regen" / "units" / "core.calc.toml"
    (repo / "tests" / "test_regen_eval_extra.py").write_text(
        "def test_extra():\n    pass\n", encoding="utf-8"
    )
    record = unit_file.read_text(encoding="utf-8").replace(
        "Adds numbers.", "Adds more."
    )
    record = record.replace(
        'evaluations = ["tests/test_regen_eval_calc.py"]',
        'evaluations = ["tests/test_regen_eval_calc.py", "tests/test_regen_eval_extra.py"]',
    )
    record = record.replace(
        'unit_tests = ["tests/test_calc.py"]',
        'unit_tests = ["tests/test_calc_later.py"]',
    )
    (repo / "tests" / "test_calc_later.py").write_text(
        "def test_later():\n    assert False\n", encoding="utf-8"
    )
    unit_file.write_text(record, encoding="utf-8")
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-am", "everything moves on")
    (repo / CALC).write_text(GOOD + "\n# and again, uncommitted\n", encoding="utf-8")
    after = judge(repo, tmp_path, GOOD, "after", base=base)[1]
    for key in ("accepted", "base", "inputs", "attempt", "final"):
        assert after[key] == before[key], key
    control = judge(repo, tmp_path, GOOD, "control", base="HEAD")[1]  # HEAD is not base
    assert control["base"]["commit"] != base and control["accepted"] is False
    for key in ("module_sha256", "bundle_sha256"):
        assert control["inputs"][key] != before["inputs"][key], key
    assert control["attempt"][0]["evaluations_failed"] == 1
    assert control["final"]["unit_tests_failed"] == 1
    assert control["final"]["dependents_failed"] == 1


def test_a_base_that_is_not_a_commit_is_refused_and_leaves_nothing(repo, tmp_path):
    candidate = tmp_path / "c.py"
    candidate.write_text(GOOD, encoding="utf-8")
    spec = load_spec(repo)
    unit = resolve_unit(spec, "core.calc")
    for base, message in (
        ("no-such-rev", "not a commit"),
        ("-x", "begins with"),
        ("--git-dir=/nonexistent", "begins with"),
    ):
        out = tmp_path / "out"
        with pytest.raises(ConfigurationError, match=message):
            score(spec, unit, candidate, base=base, python=PY, timeout=60, out=out)
        assert not out.exists() and worktrees(repo) == 0, base


def test_a_unit_that_does_not_exist_at_the_base_is_refused_before_anything_is_made(
    repo, tmp_path
):
    unit_file = repo / "regen" / "units" / "core.calc.toml"
    saved = unit_file.read_text(encoding="utf-8")
    git(repo, "rm", "-q", "--cached", "regen/units/core.calc.toml")
    git(repo, "commit", "-q", "-m", "the unit is not recorded yet")
    base = git(repo, "rev-parse", "HEAD")
    git(repo, "add", "regen/units/core.calc.toml")
    git(repo, "commit", "-q", "-m", "record the unit")
    assert unit_file.read_text(encoding="utf-8") == saved
    candidate = tmp_path / "c.py"
    candidate.write_text(GOOD, encoding="utf-8")
    spec = load_spec(repo)
    out = tmp_path / "out"
    with pytest.raises(SpecError):
        score(
            spec,
            resolve_unit(spec, "core.calc"),
            candidate,
            base=base,
            python=PY,
            timeout=60,
            out=out,
        )
    assert not out.exists() and worktrees(repo) == 0


@pytest.mark.parametrize("failing", ["evaluate", "run_dependents"])
@pytest.mark.parametrize("error", [RuntimeError, KeyboardInterrupt])
def test_the_worktree_is_removed_when_scoring_fails_midway(
    repo, tmp_path, monkeypatch, failing, error
):
    def boom(*args, **kwargs):
        raise error("boom")

    monkeypatch.setattr(f"babregen.judge.{failing}", boom)
    with pytest.raises(error):
        judge(repo, tmp_path, GOOD, "boom")
    assert worktrees(repo) == 0
    assert git(repo, "status", "--porcelain") == ""


# --- JDG-3: a fixed environment ---------------------------------------------------------


def test_scoring_runs_in_a_fixed_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("BABREGEN_LEAK", "1")
    (tmp_path / "test_env.py").write_text(
        "import os\n\n\ndef test_env():\n"
        "    assert os.environ['PYTHONPATH'] == 'src'\n"
        "    assert os.environ['PATH'] == '/usr/bin:/bin'\n"
        "    assert os.environ['PYTHONDONTWRITEBYTECODE'] == '1'\n"
        "    assert os.environ['PYTHONHASHSEED'] == '0'\n"
        "    assert os.environ['PYTEST_DISABLE_PLUGIN_AUTOLOAD'] == '1'\n"
        "    assert 'BABREGEN_LEAK' not in os.environ\n",
        encoding="utf-8",
    )
    tally, out = run_pytest(tmp_path, ["test_env.py"], PY, "src", 60)
    assert tally == Tally(1, 0, 0), out


TOOL = "babregen-test-tool"
NEEDS_TOOL = f"""

def test_the_tool_answers():
    import os
    import shutil
    import subprocess

    import pytest

    if shutil.which("{TOOL}") is None:
        pytest.skip("the tool is not installed")
    said = subprocess.run(["{TOOL}"], capture_output=True, text=True).stdout
    assert said == "hello\\n", os.environ["PATH"]
"""


def _requiring(repo: Path) -> None:
    """Commit an evaluation of core.calc that starts `TOOL`, which the unit requires."""
    evaluation = repo / "tests" / "test_regen_eval_calc.py"
    evaluation.write_text(
        evaluation.read_text(encoding="utf-8") + NEEDS_TOOL, encoding="utf-8"
    )
    record = repo / "regen" / "units" / "core.calc.toml"
    text = record.read_text(encoding="utf-8")
    assert "depends_on = []\n" in text
    record.write_text(
        text.replace("depends_on = []\n", f'depends_on = []\nrequires = ["{TOOL}"]\n'),
        encoding="utf-8",
    )
    git(repo, "commit", "-q", "-am", "an evaluation that starts a tool")


def _install(tmp_path: Path, monkeypatch, says: str) -> Path:
    """Put an executable `TOOL` that prints `says` on the caller's PATH."""
    directory = tmp_path / "bin"
    directory.mkdir(exist_ok=True)
    (directory / "other-tool").write_text("#!/bin/sh\n", encoding="utf-8")
    (directory / "other-tool").chmod(0o755)
    tool = directory / TOOL
    tool.write_text(f"#!/bin/sh\necho {says}\n", encoding="utf-8")
    tool.chmod(0o755)
    monkeypatch.setenv("PATH", f"{directory}{os.pathsep}{os.environ['PATH']}")
    return tool


def test_a_required_tool_is_on_the_scoring_path_and_recorded(
    repo, tmp_path, monkeypatch
):
    _requiring(repo)
    tool = _install(tmp_path, monkeypatch, "hello")
    code, run = judge(repo, tmp_path, GOOD, "good")
    (attempt,) = run["attempt"]
    assert code == 0 and run["accepted"] is True, run
    assert attempt["evaluations_skipped"] == 0 and attempt["evaluations_failed"] == 0
    assert run["tool"]["requires"] == [TOOL]
    assert run["tool"]["requires_sha256"] == [
        hashlib.sha256(tool.read_bytes()).hexdigest()
    ]
    # The evaluation ran: with a tool that answers something else it fails. Its message
    # is the PATH of the scoring: the linked tool and the fixed part, nothing of the
    # caller's, and no random name.
    _install(tmp_path, monkeypatch, "something else")
    code, run = judge(repo, tmp_path, GOOD, "other")
    assert code == 1 and run["attempt"][0]["evaluations_failed"] == 1
    text = (tmp_path / "out-other" / "evaluations-1.txt").read_text(encoding="utf-8")
    assert "<tmp>/babregen-tools-<id>:/usr/bin:/bin" in text
    assert str(tmp_path) not in text and "other-tool" not in text


def test_a_scoring_path_holds_only_the_required_tools(tmp_path, monkeypatch):
    _install(tmp_path, monkeypatch, "hello")
    (tmp_path / "test_path.py").write_text(
        "import os\nimport shutil\n\n\ndef test_path():\n"
        f"    tools, *fixed = os.environ['PATH'].split(':')\n"
        "    assert fixed == ['/usr/bin', '/bin']\n"
        f"    assert os.listdir(tools) == ['{TOOL}']\n"
        f"    assert shutil.which('{TOOL}') and shutil.which('other-tool') is None\n",
        encoding="utf-8",
    )
    tally, out = run_pytest(tmp_path, ["test_path.py"], PY, "src", 60, requires=[TOOL])
    assert tally == Tally(1, 0, 0), out


def test_scoring_refuses_when_a_required_tool_is_not_installed(repo, tmp_path):
    _requiring(repo)
    assert shutil.which(TOOL) is None
    candidate = tmp_path / "c.py"
    candidate.write_text(GOOD, encoding="utf-8")
    spec = load_spec(repo)
    with pytest.raises(ExternalToolError, match=f"'{TOOL}' was not found on PATH"):
        score(
            spec,
            resolve_unit(spec, "core.calc"),
            candidate,
            base="HEAD",
            python=PY,
            timeout=60.0,
            out=tmp_path / "out",
        )
    assert not (tmp_path / "out").exists()
    assert worktrees(repo) == 0


def test_an_installed_pytest_plugin_cannot_change_the_counts(tmp_path):
    """A plugin of the scoring environment (pytest-randomly, say) is not loaded."""
    dist = tmp_path / "src" / "fakeplugin-1.0.dist-info"
    dist.mkdir(parents=True)
    (dist / "METADATA").write_text(
        "Metadata-Version: 2.1\nName: fakeplugin\nVersion: 1.0\n", encoding="utf-8"
    )
    (dist / "entry_points.txt").write_text(
        "[pytest11]\nfakeplugin = fakeplugin\n", encoding="utf-8"
    )
    (tmp_path / "src" / "fakeplugin.py").write_text(
        "def pytest_collection_modifyitems(items):\n    items.clear()\n",
        encoding="utf-8",
    )
    (tmp_path / "test_a.py").write_text("def test_a():\n    pass\n", encoding="utf-8")
    tally, out = run_pytest(tmp_path, ["test_a.py"], PY, "src", 60)
    assert tally == Tally(1, 0, 0), out


def test_the_tool_versions_are_probed_outside_the_callers_directory(
    repo, tmp_path, monkeypatch
):
    elsewhere = tmp_path / "elsewhere"
    for name in ("email", "csv"):  # what importlib.metadata imports
        (elsewhere / name).mkdir(parents=True)
        (elsewhere / name / "__init__.py").write_text(
            "raise RuntimeError('picked up from the current directory')\n",
            encoding="utf-8",
        )
    monkeypatch.chdir(elsewhere)
    code, run = judge(repo, tmp_path, GOOD, "probe")
    assert code == 0
    assert run["tool"]["python"] == sys.version.split()[0]
    assert run["tool"]["pytest"] != "unknown"
    assert len(run["tool"]["packages_sha256"]) == 64


def test_a_relative_python_is_made_absolute_and_keeps_the_venv_symlink(
    repo, tmp_path, monkeypatch
):
    (tmp_path / "bin").mkdir()
    os.symlink(sys.executable, tmp_path / "bin" / "python")
    monkeypatch.chdir(tmp_path)
    found = resolve_python(repo, Path("bin/python"))
    assert found.is_absolute() and found.is_symlink()  # the venv is not resolved away
    assert found == Path(os.getcwd()) / "bin" / "python"
    # Scoring runs in another directory; a relative path would not be found there.
    relative = Path(os.path.relpath(sys.executable, tmp_path))
    assert not relative.is_absolute()
    code, run = judge(repo, tmp_path, GOOD, "relative", python=relative)
    assert code == 0 and run["accepted"] is True


def test_an_interpreter_that_cannot_run_is_a_configuration_error(repo, tmp_path):
    (tmp_path / "plain").write_text("", encoding="utf-8")
    (tmp_path / "dir").mkdir()
    for bad in (tmp_path / "missing", tmp_path / "plain", tmp_path / "dir"):
        with pytest.raises(ConfigurationError, match=str(bad)):
            resolve_python(repo, bad)
    candidate = tmp_path / "c.py"
    candidate.write_text(GOOD, encoding="utf-8")
    spec = load_spec(repo)
    with pytest.raises(ConfigurationError):
        score(
            spec,
            resolve_unit(spec, "core.calc"),
            candidate,
            base="HEAD",
            python=tmp_path / "missing",
            timeout=60,
            out=tmp_path / "out",
        )


def test_the_same_candidate_and_base_give_identical_counts(repo, tmp_path):
    first = judge(repo, tmp_path, GOOD, "one")[1]
    second = judge(repo, tmp_path, GOOD, "two")[1]
    for key in ("attempt", "final", "accepted"):
        assert first[key] == second[key], key


# --- JDG-4: a timeout ends the run and leaves nothing behind ----------------------------


def hang(tmp_path: Path) -> list[str]:
    (tmp_path / "test_hang.py").write_text(
        "def test_hang():\n    while True:\n        pass\n", encoding="utf-8"
    )
    return ["test_hang.py"]


def test_run_pytest_raises_on_a_timeout(tmp_path):
    with pytest.raises(subprocess.TimeoutExpired):
        run_pytest(tmp_path, hang(tmp_path), PY, "src", 1)


def test_a_timeout_is_one_error_and_the_output_names_the_limit(tmp_path):
    tally, out = evaluate(tmp_path, hang(tmp_path), PY, "src", 1)
    assert tally == Tally(0, 0, 1)
    assert out.startswith("timeout after 1 s")


def test_a_looping_candidate_ends_with_an_error_and_exit_1(repo, tmp_path):
    code, run = judge(repo, tmp_path, LOOP, "loop", timeout=2.0)
    assert code == 1 and run["accepted"] is False
    attempt = run["attempt"][0]
    assert attempt["evaluations_errors"] == 1 and attempt["evaluations_passed"] == 0


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def test_a_timed_out_run_leaves_no_process_behind(tmp_path):
    (tmp_path / "test_spawn.py").write_text(
        "import subprocess, sys\n\n\ndef test_spawn():\n"
        "    child = subprocess.Popen(\n"
        "        [sys.executable, '-c', 'import time; time.sleep(471)'])\n"
        "    open('pid.txt', 'w').write(str(child.pid))\n"
        "    while True:\n        pass\n",
        encoding="utf-8",
    )
    tally, _ = evaluate(tmp_path, ["test_spawn.py"], PY, "src", 3)
    assert tally == Tally(0, 0, 1)
    pid = int((tmp_path / "pid.txt").read_text())
    try:
        for _ in range(50):
            if not alive(pid):
                break
            time.sleep(0.1)
        assert not alive(pid)
    finally:
        if alive(pid):
            os.kill(pid, 9)


def wait_for(path: Path, seconds: float = 20.0) -> list[int]:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if path.is_file() and path.read_text().endswith("\n"):
            return [int(word) for word in path.read_text().split()]
        time.sleep(0.05)
    raise AssertionError(f"{path} was not written")


def gone(pids: list[int], seconds: float = 5.0) -> bool:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if not any(alive(pid) for pid in pids):
            return True
        time.sleep(0.05)
    return False


def test_an_interrupted_run_leaves_no_process_behind(tmp_path):
    (tmp_path / "test_spawn.py").write_text(
        "import os, subprocess, sys, time\n\n\ndef test_spawn():\n"
        "    child = subprocess.Popen(\n"
        "        [sys.executable, '-c', 'import time; time.sleep(471)'])\n"
        "    open('pid.txt', 'w').write(f'{child.pid} {os.getpid()}\\n')\n"
        "    time.sleep(471)\n",
        encoding="utf-8",
    )
    pidfile = tmp_path / "pid.txt"
    pids: list[int] = []

    def interrupt() -> None:
        pids.extend(wait_for(pidfile))
        os.kill(os.getpid(), signal.SIGINT)  # Ctrl-C reaches the parent only

    # A job that a shell starts with & ignores Ctrl-C, and so does everything it starts:
    # the verdict of this evaluation must not depend on how the driver was started.
    inherited = signal.signal(signal.SIGINT, signal.default_int_handler)
    thread = threading.Thread(target=interrupt, daemon=True)
    thread.start()
    try:
        with pytest.raises(KeyboardInterrupt):
            evaluate(tmp_path, ["test_spawn.py"], PY, "src", 120)
        thread.join()
        assert gone(pids), "the scoring children outlived the interrupted run"
    finally:
        signal.signal(signal.SIGINT, inherited)
        for pid in pids:
            if alive(pid):
                os.kill(pid, 9)


def test_a_background_child_that_keeps_the_pipe_open_does_not_stall_the_run(tmp_path):
    (tmp_path / "test_bg.py").write_text(
        "import atexit, subprocess, sys\n\n\n"
        "def leave_a_child():\n"
        "    child = subprocess.Popen(\n"
        "        [sys.executable, '-c', 'import time; time.sleep(471)'])\n"
        "    open('pid.txt', 'w').write(f'{child.pid}\\n')\n\n\n"
        "atexit.register(leave_a_child)\n\n\n"
        "def test_ok():\n    assert True\n",
        encoding="utf-8",
    )
    started = time.monotonic()
    try:
        tally, _ = evaluate(tmp_path, ["test_bg.py"], PY, "src", 30)
        elapsed = time.monotonic() - started
        pids = wait_for(tmp_path / "pid.txt")
        assert tally == Tally(1, 0, 0)
        assert elapsed < 15
        assert gone(pids), "the background child outlived the run"
    finally:
        for pid in wait_for(tmp_path / "pid.txt"):
            if alive(pid):
                os.kill(pid, 9)


def test_a_dependent_that_hangs_is_a_failure_that_names_the_limit(repo):
    unit = resolve_unit(load_spec(repo), "core.calc")
    original = EXAMPLE.replace('assert add("a", "b") == "ab"', "while True: pass")
    tally, log = run_dependents(repo, unit, PY, original, "src", 1)
    assert tally == Tally(1, 1, 0)
    assert "FAIL docstring example add #1" in log and "timeout after 1 s" in log


def test_the_failure_text_does_not_depend_on_the_temporary_directory(repo, tmp_path):
    (repo / "src/samplepkg/app/main.py").write_text(NEEDS_MUL, encoding="utf-8")
    (repo / "tests" / "test_calc.py").write_text(
        "def test_unit_add():\n    assert False\n", encoding="utf-8"
    )
    git(repo, "commit", "-q", "-am", "failing consumer and unit test")
    texts = []
    for name in ("one", "two"):
        code, _ = judge(repo, tmp_path, BAD, name)
        assert code == 1
        out = tmp_path / f"out-{name}"
        texts.append(
            {
                part: (out / f"{part}.txt").read_bytes()
                for part in ("evaluations-1", "unit_tests", "dependents")
            }
        )
    assert texts[0] == texts[1]
    for part, text in texts[0].items():
        assert b"babregen-worktree" not in text, part
        assert b"<worktree>" in text or part != "dependents", part
    assert b"assert -1 == 5" in texts[0]["evaluations-1"]


# --- JDG-5: run.toml ----------------------------------------------------------------------

RECORD = {
    "unit": "core.calc",
    "n": 3,
    "ratio": 0.5,
    "ok": True,
    "names": ["a", "b"],
    "empty": [],
    "base": {"commit": "x" * 40},
    "attempt": [{"n": 1, "ok": True}, {"n": 2, "ok": False}],
}


def test_run_toml_round_trips_the_record(tmp_path):
    text = write_run_toml(tmp_path, RECORD)
    assert tomllib.loads(text) == RECORD
    assert (tmp_path / "run.toml").read_text(encoding="utf-8") == text


@pytest.mark.parametrize(
    "record",
    [
        {"unit": "u", "k": None},
        {"unit": "u", "t": {"k": None}},
        {"unit": "u", "t": {"k": [1, None]}},
        {"unit": "u", "k": [None]},
        {"unit": "u", "attempt": [{"n": 1, "finish_reason": None}]},
    ],
)
def test_run_toml_refuses_none_everywhere(tmp_path, record):
    with pytest.raises(ValueError):
        write_run_toml(tmp_path, record)
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize(
    "record",
    [
        {"unit": "u", "k": object()},
        {"unit": "u", "t": {"inner": {"k": 1}}},
        {"unit": "u", "k": "lone surrogate \ud800"},
        {"unit": "u", "k": {1, 2}},
    ],
)
def test_run_toml_refuses_what_toml_cannot_hold_and_writes_nothing(tmp_path, record):
    with pytest.raises(ValueError):
        write_run_toml(tmp_path, record)
    assert list(tmp_path.iterdir()) == []


def test_every_key_is_written_or_the_call_raises(tmp_path):
    text = write_run_toml(tmp_path, {"unit": "u", "n": 7, "ok": False, "x": 1.5})
    assert tomllib.loads(text) == {"unit": "u", "n": 7, "ok": False, "x": 1.5}


def test_awkward_keys_are_quoted(tmp_path):
    record = {"unit": "u", "a.b": 1, "has space": "v", "t": {"x.y": [1], "": 2}}
    assert tomllib.loads(write_run_toml(tmp_path, record)) == record


class AsBool(int):
    """An int that writes itself as a TOML boolean."""

    def __str__(self) -> str:
        return "true"


class AsFloat(int):
    """An int that writes itself as a TOML float."""

    def __str__(self) -> str:
        return "2.0"


@pytest.mark.parametrize("wrong", [AsBool(1), AsFloat(2)])
@pytest.mark.parametrize("shape", ["scalar", "list", "table", "array"])
def test_a_text_that_parses_to_another_type_is_refused_and_writes_nothing(
    tmp_path, wrong, shape
):
    record = {
        "scalar": {"unit": "u", "k": wrong},
        "list": {"unit": "u", "k": [1, wrong]},
        "table": {"unit": "u", "t": {"k": wrong}},
        "array": {"unit": "u", "a": [{"n": 1}, {"n": wrong}]},
    }[shape]
    with pytest.raises(ValueError, match="round-trip"):
        write_run_toml(tmp_path, record)
    assert list(tmp_path.iterdir()) == []


def test_a_failed_write_keeps_the_existing_run_toml(tmp_path):
    text = write_run_toml(tmp_path, {"unit": "u", "n": 1})
    for bad in ({"unit": "u", "k": None}, {"unit": "u", "k": AsBool(1)}):
        with pytest.raises(ValueError):
            write_run_toml(tmp_path, bad)
        assert (tmp_path / "run.toml").read_text(encoding="utf-8") == text
        assert [p.name for p in tmp_path.iterdir()] == ["run.toml"]


def test_run_toml_is_readable_like_every_other_file_of_the_run(tmp_path):
    write_run_toml(tmp_path, {"unit": "u"})
    assert (tmp_path / "run.toml").stat().st_mode & 0o777 == 0o644


# --- JDG-6: unit tests never decide ---------------------------------------------------------


def test_failed_unit_tests_do_not_change_acceptance(repo, tmp_path):
    (repo / "tests" / "test_calc.py").write_text(
        "def test_unit_add():\n    assert False\n", encoding="utf-8"
    )
    git(repo, "commit", "-q", "-am", "failing unit test")
    code, run = judge(repo, tmp_path, GOOD)
    assert code == 0 and run["accepted"] is True
    assert run["final"]["unit_tests_failed"] == 1


# --- JDG-7: dependents --------------------------------------------------------------------


def test_dependents_are_code_consumers_and_the_examples_of_the_module_at_base(
    repo, tmp_path
):
    (repo / CALC).write_text(EXAMPLE, encoding="utf-8")
    git(repo, "commit", "-q", "-am", "documented add")
    (repo / CALC).write_text(GOOD, encoding="utf-8")  # the working tree moves on
    code, run = judge(repo, tmp_path, EXAMPLE, "same")
    assert code == 0
    final = run["final"]
    assert (final["dependents_passed"], final["dependents_failed"]) == (2, 0)
    log = (tmp_path / "out-same" / "dependents.txt").read_text(encoding="utf-8")
    assert "PASS import samplepkg.app.main" in log
    assert "PASS docstring example add #1" in log
    code, run = judge(
        repo, tmp_path, EXAMPLE.replace("a + b", "int(a) + int(b)"), "typed"
    )
    assert code == 1
    assert run["attempt"][0]["evaluations_failed"] == 0
    assert (run["final"]["dependents_passed"], run["final"]["dependents_failed"]) == (
        1,
        1,
    )


def test_the_consumers_are_taken_from_the_unit_record_at_the_base(repo, tmp_path):
    base = git(repo, "rev-parse", "HEAD")
    unit_file = repo / "regen" / "units" / "core.calc.toml"
    text = unit_file.read_text(encoding="utf-8")
    unit_file.write_text(text[: text.index("[[consumers]]")], encoding="utf-8")
    git(repo, "commit", "-q", "-am", "no consumers recorded any more")
    assert resolve_unit(load_spec(repo), "core.calc").consumers == ()
    code, run = judge(repo, tmp_path, GOOD, "recorded", base=base)
    assert code == 0
    assert (run["final"]["dependents_passed"], run["final"]["dependents_failed"]) == (
        1,
        0,
    )
    log = (tmp_path / "out-recorded" / "dependents.txt").read_text(encoding="utf-8")
    assert "PASS import samplepkg.app.main" in log


# --- JDG-9: the base of a run --------------------------------------------------------


def test_base_commit_is_the_full_sha_of_head_and_refuses_a_dirty_tree(repo):
    from babregen import judge as judge_module

    sha = judge_module.base_commit(repo)
    assert sha == git(repo, "rev-parse", "HEAD")
    assert len(sha) == 40 and set(sha) <= set("0123456789abcdef")
    # An earlier run below regen/runs/ is no change.
    (repo / "regen/runs/earlier").mkdir(parents=True)
    (repo / "regen/runs/earlier/run.toml").write_text("x = 1\n", encoding="utf-8")
    assert judge_module.base_commit(repo) == sha
    # A tracked change, unstaged or staged, and an untracked file elsewhere are refused.
    (repo / CALC).write_text(BAD, encoding="utf-8")
    with pytest.raises(ConfigurationError, match="calc.py"):
        judge_module.base_commit(repo)
    git(repo, "add", CALC)
    with pytest.raises(ConfigurationError, match="calc.py"):
        judge_module.base_commit(repo)
    git(repo, "reset", "-q", "--hard")
    (repo / "scratch.txt").write_text("x", encoding="utf-8")
    with pytest.raises(ConfigurationError, match="scratch.txt"):
        judge_module.base_commit(repo)
    (repo / "scratch.txt").unlink()
    (repo / "regen/runs/earlier/extra.txt").write_text("x", encoding="utf-8")
    assert judge_module.base_commit(repo) == sha


def test_head_state_is_the_sha_and_whether_the_tree_differs(repo):
    from babregen import judge as judge_module

    sha = git(repo, "rev-parse", "HEAD")
    assert judge_module.head_state(repo) == (sha, False)
    (repo / "regen/runs/earlier").mkdir(parents=True)
    (repo / "regen/runs/earlier/run.toml").write_text("x = 1\n", encoding="utf-8")
    assert judge_module.head_state(repo) == (sha, False)
    (repo / CALC).write_text(BAD, encoding="utf-8")
    assert judge_module.head_state(repo) == (sha, True)
    plain = repo.parent / "plain"
    plain.mkdir()
    with pytest.raises(ConfigurationError, match="git repository"):
        judge_module.head_state(plain)


def test_base_inputs_are_read_at_the_commit_not_from_the_working_tree(repo):
    from babregen import judge as judge_module

    commit = git(repo, "rev-parse", "HEAD")
    (repo / CALC).write_text("EDITED = 1\n", encoding="utf-8")
    (repo / "regen/units/core.calc.toml").write_text("not toml [", encoding="utf-8")
    found = judge_module.base_inputs(repo, commit, "core.calc")
    assert found.unit.name == "samplepkg.core.calc" and found.unit.unit_tests
    assert found.source_dir == "src"
    assert "def add(a: int, b: int)" in found.original
    assert "EDITED" not in found.original
    assert found.module_sha256 == hashlib.sha256(found.original.encode()).hexdigest()
    assert found.bundle.startswith("# Regeneration bundle: samplepkg.core.calc")
    git(repo, "checkout", "--", ".")
    written = repo.parent / "bundle.md"
    argv = ["--root", str(repo), "why", "core.calc", "--bundle", "-o", str(written)]
    assert main(argv) == 0
    assert found.bundle == written.read_text(encoding="utf-8")
    with pytest.raises(SpecError):
        judge_module.base_inputs(repo, commit, "nope")


def test_tool_versions_are_those_of_the_scoring_interpreter(tmp_path):
    from importlib.metadata import version

    from babregen import judge as judge_module

    python, pytest_version, packages = judge_module.tool_versions(PY, "src", 60)
    assert (python, pytest_version) == (sys.version.split()[0], version("pytest"))
    assert len(packages) == 64 and set(packages) <= set("0123456789abcdef")
    assert judge_module.tool_versions(PY, "src", 60)[2] == packages  # repeatable


def make_distribution(root: Path, name: str, number: str) -> None:
    info = root / f"{name}-{number}.dist-info"
    info.mkdir(parents=True)
    (info / "METADATA").write_text(
        f"Metadata-Version: 2.1\nName: {name}\nVersion: {number}\n", encoding="utf-8"
    )


def test_tool_versions_hash_the_installed_distributions(tmp_path):
    from babregen import judge as judge_module

    base = judge_module.tool_versions(PY, str(tmp_path / "none"), 60)[2]
    make_distribution(tmp_path / "one", "Odd_Name.pkg", "1.0")
    with_one = judge_module.tool_versions(PY, str(tmp_path / "one"), 60)[2]
    make_distribution(tmp_path / "two", "Odd_Name.pkg", "2.0")
    with_two = judge_module.tool_versions(PY, str(tmp_path / "two"), 60)[2]
    assert len({base, with_one, with_two}) == 3
    # The hash is over the sorted `name==version` lines, names normalised.
    from importlib import metadata

    lines = {
        f"{re.sub(r'[-_.]+', '-', d.metadata['Name']).lower()}=={d.version}"
        for d in metadata.distributions(path=[str(tmp_path / "one")])
    }
    assert lines == {"odd-name-pkg==1.0"}
    seen = {
        f"{re.sub(r'[-_.]+', '-', d.metadata['Name']).lower()}=={d.version}"
        for d in metadata.distributions()
    }
    expected = hashlib.sha256("\n".join(sorted(seen)).encode("utf-8")).hexdigest()
    assert judge_module.tool_versions(PY, str(tmp_path / "none"), 60)[2] == expected


def test_a_scoring_interpreter_that_cannot_be_probed_is_refused_before_anything_is_made(
    repo, tmp_path
):
    from babregen import judge as judge_module

    silent = tmp_path / "silent"
    silent.write_text("#!/bin/sh\necho 3.13.0\n", encoding="utf-8")
    silent.chmod(0o755)
    for broken in (tmp_path / "no-python", silent):
        with pytest.raises(ExternalToolError, match="scoring interpreter"):
            judge_module.tool_versions(broken, "src", 60)
    candidate = tmp_path / "c.py"
    candidate.write_text(GOOD, encoding="utf-8")
    out = tmp_path / "out"
    spec = load_spec(repo)
    with pytest.raises(ExternalToolError):
        score(
            spec,
            resolve_unit(spec, "core.calc"),
            candidate,
            base="HEAD",
            python=silent,
            timeout=60,
            out=out,
        )
    assert not out.exists() and git(repo, "worktree", "list").count("\n") == 0


# --- JDG-10: the keys of a run.toml ---------------------------------------------------


def keys_of(record: dict) -> dict[str, tuple[str, ...]]:
    """Top-level keys under "run", the keys of every table or array of tables."""
    found = {
        "run": tuple(
            sorted(
                k
                for k, v in record.items()
                if not isinstance(v, dict) and not is_tables(v)
            )
        )
    }
    for key, value in record.items():
        if isinstance(value, dict):
            found[key] = tuple(sorted(value))
        elif is_tables(value):
            found[key] = tuple(sorted({k for item in value for k in item}))
    return found


def is_tables(value: object) -> bool:
    return isinstance(value, list) and bool(value) and isinstance(value[0], dict)


def test_run_keys_select_the_keys_of_a_protocol_and_an_outcome():
    from babregen import judge as judge_module

    run_keys = judge_module.run_keys
    rows = judge_module.RUN_KEYS
    assert len({(t, k, p) for t, k, p, _, _ in rows}) == len(rows)
    assert all(isinstance(m, str) and m for *_, m in rows)
    score_keys = run_keys("score", "completed", "final", "wrote")
    assert set(score_keys) == {"run", "base", "tool", "inputs", "attempt", "final"}
    assert "protocol_record" not in score_keys["run"]
    assert score_keys["inputs"] == (
        "bundle",
        "bundle_sha256",
        "module_sha256",
        "allowed",
        "allowed_sha256",
        "nodes",
        "nodes_sha256",
        "candidate_sha256",
    )
    regeneration = run_keys("regeneration", "completed", "final", "wrote")
    assert {"generator", "egress", "session"} <= set(regeneration)
    assert "candidate_sha256" not in regeneration["inputs"]
    assert "served" not in regeneration["generator"]
    assert regeneration["control"] == (
        "evaluations_passed",
        "evaluations_failed",
        "evaluations_errors",
        "evaluations_skipped",
        "dependents_passed",
        "dependents_failed",
    )
    assert "model_sha256" in regeneration["generator"]
    assert "packages_sha256" in regeneration["tool"]
    aborted = run_keys("regeneration", "aborted")
    assert "abort_reason" in aborted["run"] and not {"accepted", "rule"} & set(
        aborted["run"]
    )
    assert "final" not in aborted
    assert (
        run_keys("regeneration", "completed", "unwritten")["attempt"][-1]
        == "candidate_error"
    )
    assert "sha256" not in run_keys("regeneration", "unwritten")["attempt"]


def test_final_table_has_the_keys_of_the_final_table():
    from babregen import judge as judge_module

    table = judge_module.final_table(2, "ab" * 32, Tally(3, 1, 0), Tally(4, 2, 0))
    assert tuple(table) == judge_module.run_keys("score", "final")["final"]
    assert table == {
        "attempt": 2,
        "sha256": "ab" * 32,
        "unit_tests_passed": 3,
        "unit_tests_failed": 1,
        "unit_tests_errors": 0,
        "unit_tests_skipped": 0,
        "dependents_passed": 4,
        "dependents_failed": 2,
    }


def test_the_table_builders_have_the_keys_of_their_tables():
    from babregen import judge as judge_module

    keys = judge_module.run_keys("regeneration", "completed", "final", "wrote")
    counts = judge_module.attempt_counts(Tally(3, 1, 2))
    assert counts == {
        "evaluations_passed": 3,
        "evaluations_failed": 1,
        "evaluations_errors": 2,
        "evaluations_skipped": 0,
    }
    names = tuple(counts)
    at = keys["attempt"].index(names[0])
    assert keys["attempt"][at : at + len(names)] == names
    control = judge_module.control_table(Tally(3, 1, 2), Tally(4, 5, 0))
    assert tuple(control) == keys["control"]
    assert control == counts | {"dependents_passed": 4, "dependents_failed": 5}
    tool = judge_module.tool_table("3.13.1", "8.3.4", "ab" * 32, 60.0)
    assert tuple(tool) == keys["tool"]
    assert tool == {
        "python": "3.13.1",
        "pytest": "8.3.4",
        "packages_sha256": "ab" * 32,
        "scoring_timeout_s": 60.0,
        "requires": [],
        "requires_sha256": [],
    }


def test_the_run_toml_of_score_has_exactly_the_keys_of_its_protocol(repo, tmp_path):
    from babregen import judge as judge_module

    for source, name in ((GOOD, "good"), (BAD, "bad")):
        _, run = judge(repo, tmp_path, source, name)
        wanted = judge_module.run_keys("score", "completed", "final", "wrote")
        found = keys_of(run)
        assert found == {t: tuple(sorted(k)) for t, k in wanted.items()}, name
    assert run["base"]["commit"] == git(repo, "rev-parse", "HEAD")
    assert run["tool"]["python"] == sys.version.split()[0]
    assert run["babregen_version"] == babregen.__version__
    assert run["tool"]["scoring_timeout_s"] == 60.0
    assert run["status"] == "completed" and run["inputs"]["allowed"] == []


# --- JDG-11: a project in a subfolder of a repository ------------------------------


def _same_but_the_commit(run: dict) -> dict:
    """A run record without what legitimately differs between two repositories."""
    run = {k: v for k, v in run.items() if k not in ("started", "finished")}
    run["base"] = {}
    return run


@pytest.mark.parametrize("source", [GOOD, BAD, EXAMPLE, LOOP])
def test_a_project_in_a_subfolder_is_judged_like_one_at_the_top(
    repo, mono, tmp_path, source
):
    top_code, top = judge(repo, tmp_path, source, name="a", timeout=20.0)
    sub_code, sub = judge(mono, tmp_path, source, name="b", timeout=20.0)
    assert sub_code == top_code
    assert (top_code == 0) == (source in (GOOD, EXAMPLE))
    assert _same_but_the_commit(sub) == _same_but_the_commit(top)
    assert sub["base"] == {"commit": git(mono, "rev-parse", "HEAD")}


def test_a_scratch_worktree_of_a_subfolder_yields_the_project_in_it(mono, repo):
    with scratch_worktree(mono, "HEAD", "src/samplepkg/core/calc.py") as tree:
        assert (tree / "regen" / "architecture.toml").is_file()
        assert (tree.parent / "other" / "notes.txt").is_file()
        assert not (tree / "src/samplepkg/core/calc.py").exists()
    assert not tree.exists()
    with scratch_worktree(repo, "HEAD", "src/samplepkg/core/calc.py") as tree:
        assert tree.name == "tree" and (tree / "regen").is_dir()


def test_the_stored_bundle_of_a_subfolder_is_the_bundle_of_the_top(
    repo, mono, tmp_path
):
    judge(repo, tmp_path, GOOD, name="a")
    judge(mono, tmp_path, GOOD, name="b")
    assert (tmp_path / "out-a" / "bundle.md").read_bytes() == (
        tmp_path / "out-b" / "bundle.md"
    ).read_bytes()


def test_a_dirty_sibling_folder_changes_neither_the_verdict_nor_the_base(
    mono, tmp_path
):
    clean_code, clean = judge(mono, tmp_path, GOOD, name="a")
    top = mono.parent
    (top / "other" / "notes.txt").write_text("changed\n", encoding="utf-8")
    (top / "other" / "new.txt").write_text("untracked\n", encoding="utf-8")
    (top / "stray.txt").write_text("outside every folder\n", encoding="utf-8")
    sha, dirty = head_state(mono)
    assert (sha, dirty) == (git(mono, "rev-parse", "HEAD"), False)
    assert base_commit(mono) == sha
    code, run = judge(mono, tmp_path, GOOD, name="b")
    assert code == clean_code == 0
    assert _same_but_the_commit(run) == _same_but_the_commit(clean)
    report = mutation_score(
        load_spec(mono), "core.calc", python=PY, max_mutants=1, timeout=60
    )
    assert report.base == sha and report.dirty is False
    # the same changes outside the project are not what dirty means in a project at the top
    assert (top / "other" / "notes.txt").read_text() == "changed\n"


def test_a_dirty_file_in_the_project_is_still_refused_and_named_without_the_prefix(
    mono,
):
    (mono / "src/samplepkg/core/calc.py").write_text(BAD, encoding="utf-8")
    assert head_state(mono)[1] is True
    with pytest.raises(ConfigurationError, match="not clean") as caught:
        base_commit(mono)
    assert "src/samplepkg/core/calc.py" in str(caught.value)
    assert "proj/src" not in str(caught.value)


def test_a_staged_rename_is_named_with_the_path_that_went_and_the_one_that_came(
    tmp_path,
):
    """The path that went has a blank as its third letter: it is still a whole path."""
    root = _project(tmp_path / "top")
    (root / "ab cd.txt").write_text("x\n", encoding="utf-8")
    git(root, "init", "-q")
    git(root, "add", ".")
    git(root, "commit", "-q", "-m", "init")
    git(root, "mv", "ab cd.txt", "moved.txt")
    assert head_state(root)[1] is True
    with pytest.raises(ConfigurationError, match="not clean") as caught:
        base_commit(root)
    assert "(ab cd.txt, moved.txt)" in str(caught.value)


def test_the_state_of_the_tree_is_read_without_writing_the_index(mono):
    """A ``git status`` that takes the optional lock makes a commit beside it fail."""
    index = Path(git(mono, "rev-parse", "--absolute-git-dir")) / "index"
    os.utime(mono / "src/samplepkg/core/calc.py", (1_000_000_000, 1_000_000_000))
    before = index.read_bytes()
    assert head_state(mono) == (git(mono, "rev-parse", "HEAD"), False)
    assert base_commit(mono) == git(mono, "rev-parse", "HEAD")
    assert index.read_bytes() == before
    git(mono, "status", "--porcelain")  # the control: this git may write the index
    assert index.read_bytes() != before


def test_a_git_that_hangs_ends_score_with_exit_2_and_without_a_record(
    tmp_path, capsys, monkeypatch
):
    from babregen import _git

    root = _project(tmp_path / "top")
    git(root, "init", "-q")
    git(root, "add", ".")
    git(root, "commit", "-q", "-m", "init")
    candidate = tmp_path / "c.py"
    candidate.write_text(GOOD, encoding="utf-8")
    out = tmp_path / "out"
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    (bin_ / "git").write_text("#!/bin/sh\nexec sleep 30\n", encoding="utf-8")
    (bin_ / "git").chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setattr(_git, "TIMEOUT", 0.2)
    argv = ["--root", str(root), "score", "core.calc", str(candidate)]
    assert main([*argv, "--out", str(out)]) == 2
    err = capsys.readouterr().err
    assert "git rev-parse did not end within 0.2 s in" in err
    assert "Traceback" not in err and err.count("\n") == 1
    assert not (out / "run.toml").exists()


def test_the_checkout_has_the_long_limit_and_its_cleanup_cannot_change_the_verdict(
    mono, tmp_path, monkeypatch
):
    from babregen import _git

    seen: dict[str, list] = {"add": [], "tidy": []}
    real_out, real_run = _git.out, _git.run

    def out(root, *args, **limit):
        if "worktree" in args:
            seen["add"].append(limit)
        return real_out(root, *args, **limit)

    def run(root, *args, **limit):
        if args[:1] == ("worktree",) and args[1] in ("remove", "prune"):
            seen["tidy"].append(args[1])
            raise ConfigurationError(f"git worktree did not end within 60 s in {root}")
        return real_run(root, *args, **limit)

    monkeypatch.setattr(_git, "out", out)
    monkeypatch.setattr(_git, "run", run)
    code, run_record = judge(mono, tmp_path, GOOD)
    assert code == 0 and run_record["accepted"] is True
    assert seen["add"] and all(
        limit == {"timeout": _git.WORKTREE_TIMEOUT} for limit in seen["add"]
    )
    assert set(seen["tidy"]) == {"remove", "prune"}


def test_an_untracked_earlier_run_in_a_subfolder_is_not_dirty(mono):
    earlier = mono / "regen" / "runs" / "2026-01-01-earlier"
    earlier.mkdir(parents=True)
    (earlier / "run.toml").write_text('unit = "core.calc"\n', encoding="utf-8")
    assert head_state(mono)[1] is False
    assert base_commit(mono) == git(mono, "rev-parse", "HEAD")


def test_without_a_repository_or_a_commit_the_error_says_so_and_what_to_do(
    tmp_path, capsys
):
    plain = _project(tmp_path / "plain")
    candidate = tmp_path / "c.py"
    candidate.write_text(GOOD, encoding="utf-8")
    argv = ["--root", str(plain), "score", "core.calc", str(candidate)]
    assert main(argv) == 2
    err = capsys.readouterr().err
    assert "not inside a git repository" in err and "git init" in err
    assert "Traceback" not in err and err.count("\n") == 1
    git(plain, "init", "-q")
    assert main(argv) == 2
    err = capsys.readouterr().err
    assert "has no commit" in err and "commit the project" in err
    assert "Traceback" not in err and err.count("\n") == 1
    assert main(["--root", str(plain), "mutate", "core.calc"]) == 2
    assert "has no commit" in capsys.readouterr().err


def test_the_other_commands_work_in_a_subfolder(repo, mono, tmp_path, capsys):
    for argv in (
        ["check", "--strict"],
        ["why", "core.calc", "--bundle"],
        ["deletion-test", "core.calc"],
        ["check", "--measures"],
        ["check", "--compact"],
    ):
        assert main(["--root", str(repo), *argv]) == 0, argv
        top = capsys.readouterr()
        assert main(["--root", str(mono), *argv]) == 0, argv
        sub = capsys.readouterr()
        assert sub.out == top.out and sub.err == top.err, argv
    out = tmp_path / "score.toml"
    assert main(
        ["--root", str(mono), "mutate", "core.calc", "--max", "1", "--out", str(out)]
    ) in (0, 1)
    capsys.readouterr()
    score_record = tomllib.loads(out.read_text(encoding="utf-8"))
    assert score_record["base"] == git(mono, "rev-parse", "HEAD")
    assert score_record["dirty"] is False


# --- JDG-12: an archive is scored again ------------------------------------------------


def archived(repo: Path, tmp_path: Path) -> Path:
    """A directory with two archived runs of core.calc: one accepted, one rejected."""
    spec = load_spec(repo)
    runs = repo / "regen" / "runs" / "study"
    for name, source in (("good", GOOD), ("bad", BAD)):
        candidate = tmp_path / f"{name}.py"
        candidate.write_text(source, encoding="utf-8")
        score(
            spec,
            resolve_unit(spec, "core.calc"),
            candidate,
            base="HEAD",
            python=PY,
            timeout=60.0,
            out=runs / name,
        )
    return runs


def test_rescore_reproduces_accepted_and_rejected_runs_and_exits_0(
    repo, tmp_path, capsys
):
    runs = archived(repo, tmp_path)
    capsys.readouterr()
    before = snapshot(repo)
    assert rescore(load_spec(repo), runs, python=PY) == 0
    assert capsys.readouterr().out.splitlines() == [
        "reproduced bad",
        "reproduced good",
        "rescore: 2 runs, 2 reproduced, 0 differ, 0 skipped",
    ]
    assert snapshot(repo) == before  # without out nothing is kept
    assert rescore(load_spec(repo), runs / "good", python=PY) == 0  # one run directory
    assert "rescore: 1 runs, 1 reproduced" in capsys.readouterr().out


def test_rescore_names_what_differs_and_exits_1(repo, tmp_path, capsys):
    runs = archived(repo, tmp_path)
    record = runs / "good" / "run.toml"
    text = record.read_text(encoding="utf-8")
    assert "accepted = true" in text
    record.write_text(
        text.replace("accepted = true", "accepted = false"), encoding="utf-8"
    )
    capsys.readouterr()
    assert rescore(load_spec(repo), runs, python=PY) == 1
    out = capsys.readouterr().out.splitlines()
    assert out[0] == "reproduced bad"
    assert out[1].startswith("DIFFERS good: accepted is True, the run says False")
    assert out[2] == "rescore: 2 runs, 1 reproduced, 1 differ, 0 skipped"


def test_rescore_compares_only_what_a_scoring_writes(repo, tmp_path, capsys):
    """The final attempt of a regeneration has keys that no scoring writes."""
    runs = archived(repo, tmp_path)
    record = runs / "good" / "run.toml"
    text = record.read_text(encoding="utf-8")
    assert "[[attempt]]\nn = 1\n" in text
    record.write_text(
        text.replace(
            "[[attempt]]\nn = 1\n",
            "[[attempt]]\nn = 1\nsession = 2\nfence_lengths = [4, 3]\n",
        ),
        encoding="utf-8",
    )
    capsys.readouterr()
    assert rescore(load_spec(repo), runs / "good", python=PY) == 0
    assert capsys.readouterr().out.splitlines()[0] == "reproduced good"


@pytest.mark.parametrize(
    "old, new, message",
    [
        ("accepted = true", "accepted = = true", "cannot read the run record"),
        (
            "scoring_timeout_s = ",
            "scoring_timeout = ",
            "not the record of a judged run",
        ),
        (
            "[final]\nattempt = 1",
            "[final]\nattempt = 7",
            "not the record of a judged run",
        ),
    ],
)
def test_rescore_refuses_a_run_record_it_cannot_use(repo, tmp_path, old, new, message):
    runs = archived(repo, tmp_path)
    record = runs / "good" / "run.toml"
    text = record.read_text(encoding="utf-8")
    assert old in text
    record.write_text(text.replace(old, new), encoding="utf-8")
    with pytest.raises(ConfigurationError, match=message):
        rescore(load_spec(repo), runs, python=PY)


def test_a_flat_layout_keeps_its_dependents(tmp_path):
    """``source_dir = "."``: the consumers below it are imported, as with ``src``."""
    from conftest import flatten

    nested = _project(tmp_path / "nested")
    flat = flatten(_project(tmp_path / "flat"))
    counts = {}
    for root in (nested, flat):
        git(root, "init", "-q")
        git(root, "add", ".")
        git(root, "commit", "-q", "-m", "init")
        assert main(["--root", str(root), "check"]) == 0
        code, run = judge(root, tmp_path, GOOD, root.name)
        assert code == 0, run
        counts[root.name] = run["final"]["dependents_passed"]
        first = (tmp_path / f"out-{root.name}" / "dependents.txt").read_text()
        assert first.startswith("PASS import samplepkg.app.main\n")
    assert counts["flat"] == counts["nested"] > 0


def test_a_git_that_refuses_is_an_error_of_the_input(repo, monkeypatch):
    from babregen import _git
    from babregen import judge as judge_module

    real = _git.run

    def refusing(root, *args, **limit):
        if "status" in args:
            return subprocess.CompletedProcess(["git", *args], 128, "", "index.lock")
        return real(root, *args, **limit)

    monkeypatch.setattr(_git, "run", refusing)
    with pytest.raises(ConfigurationError, match="git status failed in .*: index.lock"):
        judge_module.head_state(repo)


def test_rescore_skips_a_run_without_a_verdict_and_says_why(repo, tmp_path, capsys):
    runs = archived(repo, tmp_path)
    record = runs / "bad" / "run.toml"
    text = record.read_text(encoding="utf-8")
    record.write_text(
        text.replace('status = "completed"', 'status = "aborted"'), encoding="utf-8"
    )
    capsys.readouterr()
    assert rescore(load_spec(repo), runs, python=PY) == 0
    assert capsys.readouterr().out.splitlines() == [
        "skipped bad: the run was aborted",
        "reproduced good",
        "rescore: 2 runs, 1 reproduced, 0 differ, 1 skipped",
    ]


def test_rescore_scores_a_run_with_the_bundle_that_it_names(repo, tmp_path, capsys):
    runs = archived(repo, tmp_path)
    spec = load_spec(repo)
    score(
        spec,
        resolve_unit(spec, "core.calc"),
        tmp_path / "good.py",
        base="HEAD",
        python=PY,
        timeout=60.0,
        out=runs / "lean",
        bundle="contract",
    )
    first = tomllib.loads((runs / "lean" / "run.toml").read_text(encoding="utf-8"))
    assert first["inputs"]["bundle"] == "contract"
    out = tmp_path / "again"
    capsys.readouterr()
    assert rescore(load_spec(repo), runs / "lean", python=PY, out=out) == 0
    again = tomllib.loads((out / "lean" / "run.toml").read_text(encoding="utf-8"))
    assert again["inputs"]["bundle"] == "contract"
    assert again["inputs"]["bundle_sha256"] == first["inputs"]["bundle_sha256"]


def test_rescore_keeps_the_new_runs_below_out_and_never_overwrites(
    repo, tmp_path, capsys
):
    runs = archived(repo, tmp_path)
    out = tmp_path / "again"
    assert rescore(load_spec(repo), runs, python=PY, out=out) == 0
    again = tomllib.loads((out / "good" / "run.toml").read_text(encoding="utf-8"))
    first = tomllib.loads((runs / "good" / "run.toml").read_text(encoding="utf-8"))
    assert again["accepted"] is True and again["final"] == first["final"]
    kept = (out / "good" / "run.toml").read_bytes()
    (out / "good" / "mark.txt").write_text("the first rescoring\n")
    # a rescoring that was stopped: the second run has files and no record
    shutil.rmtree(out / "bad")
    (out / "bad").mkdir()
    (out / "bad" / "evaluations-1.txt").write_text("half\n")
    capsys.readouterr()
    assert rescore(load_spec(repo), runs, python=PY, out=out) == 0
    said = capsys.readouterr().out
    assert "reproduced good (rescored before)" in said and "reproduced bad\n" in said
    assert "2 reproduced, 0 differ, 0 skipped (1 rescored before)" in said
    # the kept copy is compared and never scored over; the half one is replaced
    assert (out / "good" / "run.toml").read_bytes() == kept
    assert (out / "good" / "mark.txt").is_file()
    assert (out / "bad" / "run.toml").is_file()
    # a kept copy that differs is said, also at the second look
    text = (out / "good" / "run.toml").read_text()
    (out / "good" / "run.toml").write_text(
        text.replace("accepted = true", "accepted = false")
    )
    assert rescore(load_spec(repo), runs, python=PY, out=out) == 1
    assert "DIFFERS good (rescored before)" in capsys.readouterr().out
    blocked = tmp_path / "file-out"
    blocked.mkdir()
    (blocked / "good").write_text("a file\n")
    with pytest.raises(ConfigurationError, match="is no directory"):
        rescore(load_spec(repo), runs, python=PY, out=blocked)


def test_rescore_refuses_a_directory_without_a_run(repo):
    with pytest.raises(ConfigurationError, match="no run.toml here"):
        rescore(load_spec(repo), repo / "regen")


def test_the_command_rescore_prints_the_lines_and_maps_errors_to_exit_2(
    repo, tmp_path, capsys, monkeypatch
):
    archived(repo, tmp_path)
    monkeypatch.chdir(repo)
    capsys.readouterr()
    assert main(["rescore", "regen/runs/study"]) == 0
    assert (
        "rescore: 2 runs, 2 reproduced, 0 differ, 0 skipped" in capsys.readouterr().out
    )
    assert main(["rescore", "regen/units"]) == 2
    assert "no run.toml here" in capsys.readouterr().err


def test_the_evaluations_of_a_file_are_counted_without_running_them(tmp_path: Path):
    from babregen.judge import collect_evaluations

    root = make_sample_repo(tmp_path / "demo")
    spec = load_spec(root)
    file = spec.units["samplepkg.core.calc"].evaluations[0]
    before = collect_evaluations(root, [file], PY, "src")
    assert list(before) == [file] and before[file] >= 1
    path = root / file
    path.write_text(
        path.read_text(encoding="utf-8")
        + "\n\n@pytest.mark.regen\n@pytest.mark.parametrize('n', [1, 2, 3])\n"
        "def test_cases(n):\n    raise SystemExit('collected, never run')\n",
        encoding="utf-8",
    )
    # a parametrised evaluation counts once for each case
    assert collect_evaluations(root, [file], PY, "src") == {file: before[file] + 3}
    assert collect_evaluations(root, [], PY, "src") == {}
    # a test without the marker `regen` is no durable evaluation
    other = "tests/test_nothing_here.py"
    (root / other).write_text("def test_plain():\n    assert True\n", encoding="utf-8")
    assert collect_evaluations(root, [other, file], PY, "src") == {
        other: 0,
        file: before[file] + 3,
    }


def test_the_bundle_before_is_the_full_bundle_of_the_commit(repo):
    from babregen import judge as judge_module

    before = judge_module.base_inputs(repo, "HEAD", "core.calc", "before")
    full = judge_module.base_inputs(repo, "HEAD", "core.calc")
    assert (before.bundle, before.nodes) == (full.bundle, full.nodes)
    judged = judge_module.run_keys("regeneration", "judged")["judged"]
    assert judged == ("commit", "accepted")
