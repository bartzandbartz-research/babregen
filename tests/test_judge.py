# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Unit tests of judge.py: the helpers the durable evaluations do not pin."""

from __future__ import annotations

import ast
import json
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest
from conftest import git

import babregen
from babregen import load_spec
from babregen._tools import ConfigurationError
from babregen.judge import (
    RUN_KEYS,
    Tally,
    _entry,
    _normalise,
    _run,
    base_commit,
    evaluate,
    resolve_python,
    run_dependents,
    run_pytest,
    sha256,
    utc_now,
    write_run_toml,
)

PY = Path(sys.executable)
SRC = Path(babregen.__file__).parent
# The keys of run.toml, as pinned by the stability contract (ADR 0001, decision 10). The
# key `fence_lengths` of an attempt was added after 0.6.0.
PINNED_RUN_KEYS = [
    ("run", "unit", ("regeneration", "canary", "score"), "always", "unit stem"),
    (
        "run",
        "protocol",
        ("regeneration", "canary", "score"),
        "always",
        "`regeneration`, `canary` or `score`",
    ),
    (
        "run",
        "protocol_record",
        ("regeneration", "canary"),
        "always",
        "id of the active decision record that fixes the protocol (`--protocol`)",
    ),
    (
        "run",
        "babregen_version",
        ("regeneration", "canary", "score"),
        "always",
        "installed version",
    ),
    (
        "run",
        "host",
        ("regeneration", "canary"),
        "always",
        "free label of the machine that made the run (`--host`), empty if none",
    ),
    (
        "run",
        "started",
        ("regeneration", "canary", "score"),
        "always",
        "UTC `YYYY-MM-DDTHH:MM:SSZ`",
    ),
    (
        "run",
        "finished",
        ("regeneration", "canary", "score"),
        "always",
        "UTC `YYYY-MM-DDTHH:MM:SSZ`",
    ),
    (
        "run",
        "status",
        ("regeneration", "canary", "score"),
        "always",
        "`completed` or `aborted`",
    ),
    (
        "run",
        "abort_reason",
        ("regeneration", "canary"),
        "aborted",
        "the session and the error that ended the run",
    ),
    (
        "run",
        "abort_class",
        ("regeneration", "canary"),
        "aborted",
        "`network`, `timeout`, `http_<code>`, `bad_json`, `context`, `model_mismatch`, `egress`, `internal` or `interrupted`",
    ),
    (
        "run",
        "report_error",
        ("regeneration",),
        "report_error",
        "why the gap report is missing: its session failed after the verdict",
    ),
    ("run", "accepted", ("regeneration", "score"), "completed", "verdict of `rule`"),
    ("run", "rule", ("regeneration", "score"), "completed", "`accept/2`"),
    (
        "base",
        "commit",
        ("regeneration", "canary", "score"),
        "always",
        "full 40-hex SHA of the commit judged against",
    ),
    (
        "tool",
        "python",
        ("regeneration", "canary", "score"),
        "always",
        "version of the scoring interpreter",
    ),
    (
        "tool",
        "pytest",
        ("regeneration", "canary", "score"),
        "always",
        "version of pytest in it",
    ),
    (
        "tool",
        "packages_sha256",
        ("regeneration", "canary", "score"),
        "always",
        "SHA-256 of the sorted `name==version` lines of the scoring interpreter",
    ),
    (
        "tool",
        "scoring_timeout_s",
        ("regeneration", "canary", "score"),
        "always",
        "seconds each scoring call may take",
    ),
    (
        "tool",
        "requires",
        ("regeneration", "canary", "score"),
        "always",
        "the executables the unit names in `requires`, which scoring put on its `PATH`",
    ),
    (
        "tool",
        "requires_sha256",
        ("regeneration", "canary", "score"),
        "always",
        "SHA-256 of each of these executables, in the order of `requires`",
    ),
    (
        "control",
        "evaluations_passed",
        ("regeneration",),
        "always",
        "evaluations that passed on the original module at the base",
    ),
    (
        "control",
        "evaluations_failed",
        ("regeneration",),
        "always",
        "evaluations that failed on the original module at the base",
    ),
    (
        "control",
        "evaluations_errors",
        ("regeneration",),
        "always",
        "evaluation errors on the original module at the base",
    ),
    (
        "control",
        "evaluations_skipped",
        ("regeneration",),
        "always",
        "evaluations that did not run to a verdict on the original module at the base",
    ),
    (
        "control",
        "dependents_passed",
        ("regeneration",),
        "always",
        "dependents that passed on the original module at the base",
    ),
    (
        "control",
        "dependents_failed",
        ("regeneration",),
        "always",
        "dependents that failed on the original module at the base",
    ),
    ("generator", "model", ("regeneration", "canary"), "always", "model identifier"),
    (
        "generator",
        "model_sha256",
        ("regeneration", "canary"),
        "always",
        "SHA-256 of the model file or of the manifest of a model folder, as given, not verified",
    ),
    (
        "generator",
        "context_length",
        ("regeneration", "canary"),
        "always",
        "context length the server loaded the model with",
    ),
    ("generator", "endpoint", ("regeneration", "canary"), "always", "completions URL"),
    (
        "generator",
        "harness",
        ("regeneration", "canary"),
        "always",
        "driver and version",
    ),
    ("generator", "reasoning", ("regeneration", "canary"), "always", "reasoning mode"),
    ("generator", "template", ("regeneration", "canary"), "always", "prompt template"),
    (
        "generator",
        "max_tokens",
        ("regeneration", "canary"),
        "always",
        "token limit of a code session",
    ),
    (
        "generator",
        "report_tokens",
        ("regeneration", "canary"),
        "always",
        "token limit of the report and canary session",
    ),
    (
        "generator",
        "session_timeout_s",
        ("regeneration", "canary"),
        "always",
        "seconds a session may take",
    ),
    (
        "generator",
        "temperature",
        ("regeneration", "canary"),
        "always",
        "sampling temperature",
    ),
    ("generator", "top_p", ("regeneration", "canary"), "always", "sampling top-p"),
    ("generator", "top_k", ("regeneration", "canary"), "always", "sampling top-k"),
    (
        "generator",
        "seed",
        ("regeneration", "canary"),
        "always",
        "seed of the first session",
    ),
    (
        "generator",
        "attempts",
        ("regeneration", "canary"),
        "always",
        "the most attempts the run may take: the first one and its repairs",
    ),
    (
        "generator",
        "failure_chars",
        ("regeneration", "canary"),
        "always",
        "upper bound, in characters, of the failure summary a repair sees",
    ),
    (
        "inputs",
        "bundle",
        ("regeneration", "score"),
        "always",
        "which bundle was sent: `full` or `contract`",
    ),
    (
        "inputs",
        "bundle_sha256",
        ("regeneration", "score"),
        "always",
        "SHA-256 of the bundle that was sent",
    ),
    (
        "inputs",
        "module_sha256",
        ("regeneration", "score"),
        "always",
        "SHA-256 of the module at the base",
    ),
    (
        "inputs",
        "allowed",
        ("regeneration", "score"),
        "always",
        "the `--allow` files, as given",
    ),
    (
        "inputs",
        "allowed_sha256",
        ("regeneration", "score"),
        "always",
        "their SHA-256 at the base, in the same order",
    ),
    (
        "inputs",
        "nodes",
        ("regeneration", "score"),
        "always",
        "the nodes of the record graph behind the bundle, with bundle and module",
    ),
    (
        "inputs",
        "nodes_sha256",
        ("regeneration", "score"),
        "always",
        "their SHA-256 at the base, in the same order",
    ),
    ("inputs", "candidate_sha256", ("score",), "always", "SHA-256 of the candidate"),
    (
        "egress",
        "lsof_period_s",
        ("regeneration", "canary"),
        "always",
        "seconds between two samples",
    ),
    ("egress", "lsof_samples", ("regeneration", "canary"), "always", "samples taken"),
    (
        "egress",
        "remotes",
        ("regeneration", "canary"),
        "always",
        "every remote endpoint seen",
    ),
    (
        "canary",
        "tools_offered",
        ("canary",),
        "completed",
        "tools the model was offered",
    ),
    (
        "canary",
        "files_before",
        ("canary",),
        "completed",
        "files of the run directory before the session",
    ),
    (
        "canary",
        "files_after",
        ("canary",),
        "completed",
        "files of the run directory after it",
    ),
    (
        "session",
        "n",
        ("regeneration", "canary"),
        "always",
        "position of the session, from 1",
    ),
    (
        "session",
        "kind",
        ("regeneration", "canary"),
        "always",
        "`generate`, `repair`, `report` or `canary`",
    ),
    ("session", "seed", ("regeneration", "canary"), "always", "seed of the session"),
    (
        "session",
        "prompt_sha256",
        ("regeneration", "canary"),
        "always",
        "SHA-256 of the rendered prompt",
    ),
    (
        "session",
        "prompt_tokens",
        ("regeneration", "canary"),
        "always",
        "tokens in the prompt",
    ),
    (
        "session",
        "completion_tokens",
        ("regeneration", "canary"),
        "always",
        "tokens generated",
    ),
    (
        "session",
        "finish_reason",
        ("regeneration", "canary"),
        "always",
        'as the server sends it, `""` for null',
    ),
    ("session", "seconds", ("regeneration", "canary"), "always", "wall-clock seconds"),
    (
        "attempt",
        "n",
        ("regeneration", "score"),
        "always",
        "position of the attempt, from 1",
    ),
    ("attempt", "session", ("regeneration",), "always", "the session that answered"),
    (
        "attempt",
        "wrote_module",
        ("regeneration", "score"),
        "always",
        "whether a module was written and evaluated",
    ),
    (
        "attempt",
        "fence_lengths",
        ("regeneration",),
        "mismatch",
        "backticks of the opening and of the closing fence of the reply, which differ",
    ),
    (
        "attempt",
        "candidate_class",
        ("regeneration",),
        "unwritten",
        "`no_module`, `truncated`, `surrogate`, `unchanged` or `syntax_error`",
    ),
    (
        "attempt",
        "candidate_error",
        ("regeneration",),
        "unwritten",
        "why no module was evaluated",
    ),
    ("attempt", "sha256", ("regeneration", "score"), "wrote", "SHA-256 of the module"),
    (
        "attempt",
        "evaluations_passed",
        ("regeneration", "score"),
        "wrote",
        "evaluations that passed",
    ),
    (
        "attempt",
        "evaluations_failed",
        ("regeneration", "score"),
        "wrote",
        "evaluations that failed",
    ),
    (
        "attempt",
        "evaluations_errors",
        ("regeneration", "score"),
        "wrote",
        "evaluation errors; a timeout is one",
    ),
    (
        "attempt",
        "evaluations_skipped",
        ("regeneration", "score"),
        "wrote",
        "evaluations that did not run to a verdict: skipped, xfailed, xpassed, deselected",
    ),
    (
        "final",
        "attempt",
        ("regeneration", "score"),
        "final",
        "the attempt of the final module",
    ),
    (
        "final",
        "sha256",
        ("regeneration", "score"),
        "final",
        "SHA-256 of the final module",
    ),
    (
        "final",
        "unit_tests_passed",
        ("regeneration", "score"),
        "final",
        "unit tests that passed",
    ),
    (
        "final",
        "unit_tests_failed",
        ("regeneration", "score"),
        "final",
        "unit tests that failed",
    ),
    (
        "final",
        "unit_tests_errors",
        ("regeneration", "score"),
        "final",
        "unit-test errors",
    ),
    (
        "final",
        "unit_tests_skipped",
        ("regeneration", "score"),
        "final",
        "unit tests that did not run to a verdict",
    ),
    (
        "final",
        "dependents_passed",
        ("regeneration", "score"),
        "final",
        "dependents that passed",
    ),
    (
        "final",
        "dependents_failed",
        ("regeneration", "score"),
        "final",
        "dependents that failed",
    ),
]


def test_no_core_module_imports_the_drivers():
    for name in ("judge.py", "mutation.py"):
        tree = ast.parse((SRC / name).read_text(encoding="utf-8"))
        imported = {
            node.module
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom) and node.module
        } | {
            alias.name
            for node in ast.walk(tree)
            if isinstance(node, ast.Import)
            for alias in node.names
        }
        assert not [m for m in imported if m.startswith("babregen.drivers")], name


def test_the_pytest_runner_is_next_to_the_judge():
    assert (SRC / "_pytest_runner.py").is_file()
    assert not (SRC / "drivers" / "_pytest_runner.py").exists()


def test_run_pytest_counts_and_declines_empty_test_lists(tmp_path):
    (tmp_path / "test_a.py").write_text(
        "import pytest\n"
        "def test_ok():\n    pass\n"
        "def test_bad():\n    assert False\n"
        "@pytest.mark.xfail(strict=False)\ndef test_xpass():\n    pass\n",
        encoding="utf-8",
    )
    tally, out = run_pytest(tmp_path, ["test_a.py"], PY, "src", 60)
    assert tally == Tally(1, 1, 0, 1)
    assert "1 failed, 1 passed, 1 xpassed" in out
    assert "babregen: skipped evaluations\nSKIPPED test_a.py::test_xpass\n" in out
    assert run_pytest(tmp_path, [], PY, "src", 60) == (
        Tally(0, 0, 0),
        "no tests declared\n",
    )


def test_further_options_of_pytest_stand_before_the_tests(tmp_path):
    (tmp_path / "test_a.py").write_text(
        "def test_one():\n    pass\n\n\ndef test_two():\n    assert False\n"
    )
    assert run_pytest(tmp_path, ["test_a.py"], PY, "src", 60)[0] == Tally(1, 1, 0)
    tally, _ = run_pytest(tmp_path, ["test_a.py"], PY, "src", 60, options=("-k", "one"))
    assert (tally.passed, tally.failed, tally.errors) == (1, 0, 0)
    tally, _ = evaluate(tmp_path, ["test_a.py"], PY, "src", 60, options=("-k", "two"))
    assert (tally.passed, tally.failed, tally.errors) == (0, 1, 0)


def test_a_failing_test_is_named_once_in_the_output(tmp_path):
    (tmp_path / "test_a.py").write_text(
        "def test_one():\n    assert 1 == 2\n"
        "def test_two():\n    assert False\n"
        "def test_ok():\n    pass\n",
        encoding="utf-8",
    )
    tally, out = run_pytest(tmp_path, ["test_a.py"], PY, "src", 60)
    assert tally == Tally(1, 2, 0)
    failed = [line for line in out.splitlines() if line.startswith("FAILED ")]
    assert failed == ["FAILED test_a.py::test_one", "FAILED test_a.py::test_two"]
    assert "2 failed, 1 passed" in out


def test_run_pytest_ignores_output_that_looks_like_a_summary(tmp_path):
    (tmp_path / "test_a.py").write_text(
        "import atexit\nimport pytest\n"
        "atexit.register(print, '1 passed in 0.01s')\n"
        "def test_skipped():\n    pytest.skip('unavailable')\n",
        encoding="utf-8",
    )
    tally, out = run_pytest(tmp_path, ["test_a.py"], PY, "src", 60)
    assert tally == Tally(0, 0, 0, 1)
    assert "1 skipped" in out and "1 passed in <time>" in out


def _record(*entries: dict) -> bytes:
    import json

    return "".join(json.dumps(entry) + "\n" for entry in entries).encode("ascii")


def test_the_judge_counts_what_the_runner_recorded():
    from babregen.judge import _counts

    def line(kind, nodeid, *detail):
        return {"kind": kind, "id": nodeid, "detail": list(detail)}

    end = {"kind": "end", "status": 1}
    raw = _record(
        line("passed", "t.py::a"),
        line("failed", "t.py::b", "t.py:3: assert 1 == 2"),
        line("skipped", "t.py::c", "skipped: no tool"),
        line("error", "t.py::d", "E boom", "E more"),
        end,
    )
    tally, text = _counts(raw, 1)
    assert tally == Tally(1, 1, 1, 1)
    assert text == (
        "babregen: skipped evaluations\nSKIPPED t.py::c\n    skipped: no tool\n"
        "babregen: failing evaluations\nFAILED t.py::b\n    t.py:3: assert 1 == 2\n"
        "ERROR t.py::d\n    E boom\n    E more\n"
    )
    assert _counts(
        _record(line("passed", "t.py::a"), {"kind": "end", "status": 0}), 0
    ) == (
        Tally(1, 0, 0),
        "",
    )
    # a usage error of pytest: a sound record, and an exit status the counts do not explain
    assert _counts(_record({"kind": "end", "status": 4}), 4) == (
        Tally(0, 0, 1),
        "\nbabregen: pytest exited with status 4\n",
    )


@pytest.mark.parametrize(
    "raw, returncode, defect",
    [
        (b"", 0, "it has no last line: the process ended before pytest did"),
        (
            _record({"kind": "passed", "id": "t.py::a", "detail": []}),
            0,
            "it has no last line: the process ended before pytest did",
        ),
        (
            _record({"kind": "end", "status": 0}),
            1,
            "it ends with exit status 0, the process ended with 1",
        ),
        (
            _record(
                {"kind": "passed", "id": "t.py::a", "detail": []},
                {"kind": "passed", "id": "t.py::a", "detail": []},
                {"kind": "end", "status": 0},
            ),
            0,
            "t.py::a passed more than once",
        ),
        (b"3 0 0 0\n", 0, "a line is not one that the runner writes"),
        (
            _record({"kind": "passed", "id": "t.py::a"}, {"kind": "end", "status": 0}),
            0,
            "a line is not one that the runner writes",
        ),
        (
            _record({"kind": "end", "status": True}),
            1,
            "a line is not one that the runner writes",
        ),
        (
            _record(
                {"kind": "end", "status": 0},
                {"kind": "passed", "id": "t.py::a", "detail": []},
            ),
            0,
            "a line follows the last line",
        ),
        (
            _record(
                {"kind": "failed", "id": "t.py::a", "detail": []},
                {"kind": "end", "status": 0},
            ),
            0,
            "it holds a failure, and the process ended with status 0",
        ),
    ],
)
def test_a_record_that_is_not_sound_is_one_error(raw, returncode, defect):
    from babregen.judge import _counts, accept

    tally, text = _counts(raw, returncode)
    assert tally.errors == 1 and not accept(tally, Tally(0, 0, 0))
    assert f"\nbabregen: the record of the runner is not sound: {defect}\n" in text


def test_resolve_python_prefers_the_option_then_the_venv(tmp_path):
    option = tmp_path / "py"
    option.write_text("", encoding="utf-8")
    option.chmod(0o755)
    assert resolve_python(tmp_path, option) == option
    assert str(resolve_python(tmp_path, None)) == sys.executable
    venv = tmp_path / ".venv" / "bin"
    venv.mkdir(parents=True)
    (venv / "python").write_text("", encoding="utf-8")
    (venv / "python").chmod(0o755)
    assert resolve_python(tmp_path, None) == venv / "python"


def test_resolve_python_refuses_a_venv_interpreter_that_is_not_executable(tmp_path):
    venv = tmp_path / ".venv" / "bin"
    venv.mkdir(parents=True)
    (venv / "python").write_text("", encoding="utf-8")
    with pytest.raises(ConfigurationError, match="not an executable file"):
        resolve_python(tmp_path, None)


def test_sha256_and_utc_now(tmp_path):
    (tmp_path / "x").write_text("abc")
    assert sha256(tmp_path / "x").startswith("ba7816bf8f01cfea")
    stamp = utc_now()
    assert len(stamp) == 20 and stamp[10] == "T" and stamp.endswith("Z")


def test_write_run_toml_writes_floats_and_strings_toml_can_read(tmp_path):
    odd = 'tab\t DEL\x7f emoji \U0001f600 quote " back\\'
    record = {"unit": "u", "t": {"s": odd, "inf": float("inf"), "nan": float("nan")}}
    parsed = tomllib.loads(write_run_toml(tmp_path, record))["t"]
    assert parsed["s"] == odd and parsed["inf"] == float("inf")
    assert parsed["nan"] != parsed["nan"]


def test_run_dependents_imports_code_consumers_below_the_source_dir(repo):
    unit = load_spec(repo).units["samplepkg.core.calc"]
    tally, log = run_dependents(repo, unit, PY, "", "src", 60)
    assert tally == Tally(1, 0, 0) and "PASS import samplepkg.app.main" in log
    tally, log = run_dependents(repo, unit, PY, "", "lib", 60)
    assert tally == Tally(0, 0, 0)  # the consumer is not below lib: it is not run
    tally, log = run_dependents(repo, unit, PY, "def broken(:\n", "src", 60)
    assert tally.failed == 0


def test_run_dependents_reads_the_cells_of_public_names_only(repo):
    unit = load_spec(repo).units["samplepkg.core.calc"]
    source = (
        'def add(a, b):\n    """Add.\n\n    Examples:\n        ```{python}\n'
        '        print("ran")\n        ```\n    """\n\n\n'
        'def _hidden():\n    """Hidden.\n\n    Examples:\n        ```{python}\n'
        '        raise SystemExit(1)\n        ```\n    """\n'
    )
    tally, log = run_dependents(repo, unit, PY, source, "src", 60)
    assert tally == Tally(2, 0, 0)
    assert "docstring example add #1" in log and "_hidden" not in log


def test_base_commit_is_the_full_sha_of_a_clean_tree(git_repo):
    sha = base_commit(git_repo)
    assert sha == git(git_repo, "rev-parse", "HEAD") and len(sha) == 40


def test_base_commit_refuses_a_dirty_tree_but_not_earlier_runs(git_repo):
    (git_repo / "regen" / "runs" / "earlier").mkdir(parents=True)
    (git_repo / "regen" / "runs" / "earlier" / "run.toml").write_text("x = 1\n")
    assert len(base_commit(git_repo)) == 40  # untracked below regen/runs/
    (git_repo / "src" / "samplepkg" / "core" / "calc.py").write_text("X = 1\n")
    with pytest.raises(ConfigurationError, match="not clean"):
        base_commit(git_repo)
    git(git_repo, "checkout", "--", ".")
    (git_repo / "stray.txt").write_text("x")
    with pytest.raises(ConfigurationError, match="stray.txt"):
        base_commit(git_repo)


def test_score_needs_a_commit_that_exists(tmp_path):
    repo = tmp_path / "plain"
    repo.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    from babregen.judge import _resolve_commit

    with pytest.raises(ConfigurationError, match="has no commit"):
        _resolve_commit(repo, "HEAD")
    git(repo, "commit", "-q", "--allow-empty", "-m", "i")
    with pytest.raises(ConfigurationError, match="not a commit"):
        _resolve_commit(repo, "no-such-revision")


def test_a_dependent_that_times_out_leaves_no_process_behind(repo, tmp_path):
    import os
    import time

    unit = load_spec(repo).units["samplepkg.core.calc"]
    pid_file = tmp_path / "pid.txt"
    cell = (
        "import subprocess, sys\n"
        "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(472)'])\n"
        f"open({str(pid_file)!r}, 'w').write(str(child.pid))\n"
        "while True: pass\n"
    )
    fence = "`" * 3
    source = (
        'def add(a, b):\n    """Add.\n\n    Examples:\n'
        f"        {fence}{{python}}\n"
        + "".join(f"        {line}\n" for line in cell.splitlines())
        + f'        {fence}\n    """\n'
    )
    tally, log = run_dependents(repo, unit, PY, source, "src", 2)
    assert tally.failed == 1 and "timeout after 2 s" in log
    pid = int(pid_file.read_text())
    try:
        for _ in range(50):
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                break
            time.sleep(0.1)
        with pytest.raises(ProcessLookupError):
            os.kill(pid, 0)
    finally:
        try:
            os.kill(pid, 9)
        except ProcessLookupError:
            pass


def test_the_parsed_text_must_equal_the_record(tmp_path, monkeypatch):
    monkeypatch.setattr("babregen.judge.toml_string", lambda value: '"always"')
    with pytest.raises(ValueError, match="round-trip"):
        write_run_toml(tmp_path, {"unit": "u"})
    assert list(tmp_path.iterdir()) == []


def test_key_order_of_the_record_does_not_matter(tmp_path):
    record = {"a": 1, "t": {"x": 1}, "b": [1, 2], "arr": [{"n": 1}], "z": "s"}
    assert tomllib.loads(write_run_toml(tmp_path, record)) == record


def test_a_key_that_is_not_a_string_is_refused(tmp_path):
    with pytest.raises(ValueError, match="not a string"):
        write_run_toml(tmp_path, {"unit": "u", 3: "x"})
    assert list(tmp_path.iterdir()) == []


def test_a_failed_replacement_leaves_the_old_file_and_no_temporary(tmp_path):
    write_run_toml(tmp_path, {"unit": "old"})
    with pytest.raises(ValueError):
        write_run_toml(tmp_path, {"unit": "new", "k": None})
    assert (tmp_path / "run.toml").read_text(encoding="utf-8") == 'unit = "old"\n'
    assert [p.name for p in tmp_path.iterdir()] == ["run.toml"]


def test_the_table_of_run_keys_is_the_pinned_table():
    assert list(RUN_KEYS) == PINNED_RUN_KEYS


LEAKY = """
import os
import shutil
import tempfile


def test_a_path_that_is_long_enough_for_pytest_to_abbreviate_it(tmp_path):
    # Nothing named babregen-* may appear in the shared temporary directory: the
    # regen evaluations of the judge count what it holds.
    made = tempfile.mkdtemp(prefix="babregen-worktree-", dir=tmp_path)
    plain = tempfile.mkdtemp()
    shutil.rmtree(plain)
    values = [tmp_path, made, plain, object(), os.getcwd()]
    assert False, "\\n".join(map(str, values))
"""


def _scored_in(parent: Path, name: str) -> str:
    worktree = parent / name
    worktree.mkdir(parents=True)
    (worktree / "test_leaky.py").write_text(LEAKY, encoding="utf-8")
    return run_pytest(worktree, ["test_leaky.py"], PY, "src", 60)[1]


def test_two_scorings_of_one_file_give_one_text(tmp_path, tmp_path_factory):
    first = _scored_in(tmp_path, "a" * 40)
    second = _scored_in(tmp_path_factory.mktemp("elsewhere"), "b")
    assert first == second
    assert "<worktree>" in first and "<tmp>/" in first
    assert "pytest-of-<user>/pytest-<n>" in first
    assert "babregen-worktree-<id>" in first and "<tmp>/tmp<id>" in first
    assert "object object at 0x<addr>" in first


def test_a_timed_out_run_shows_the_duration_as_a_placeholder(tmp_path):
    script = "import time; print('1 passed in 1.23s', flush=True); time.sleep(600)"
    with pytest.raises(subprocess.TimeoutExpired) as caught:
        _run([str(PY), "-c", script], tmp_path, "src", 20)
    out = caught.value.stdout
    assert "1 passed in <time>" in out and "1.23s" not in out


def test_normalise_replaces_the_scratch_names_of_babregen():
    text = "babregen-worktree-ab_C-1 babregen-pytest-x9 babregen-control-Q_z"
    assert _normalise(text, Path("/nowhere")) == (
        "babregen-worktree-<id> babregen-pytest-<id> babregen-control-<id>"
    )


def test_normalise_replaces_a_temporary_root_and_nothing_that_merely_ends_in_it():
    text = "/tmp/a /private/tmp/b src/tmp/f.py /var/tmp/x 'x/tmp/y' tmp/z"
    assert _normalise(text, Path("/nowhere")) == (
        "<tmp>/a <tmp>/b src/tmp/f.py /var/tmp/x 'x/tmp/y' tmp/z"
    )


FAILING = """
import pytest


def helper():
    raise ValueError("boom in helper")


@pytest.fixture
def broken():
    raise RuntimeError("setup is broken")


def test_assertion():
    assert 1 + 1 == 3


def test_exception_in_a_helper():
    helper()


def test_setup_error(broken):
    pass


def test_long_message():
    assert False, "\\n".join(f"line {i} " + "x" * 400 for i in range(1000))


def test_passes():
    assert True
"""


def _entries(out: str) -> list[list[str]]:
    """The entries of the section after `SUMMARY`: a heading and its indented lines."""
    from babregen._pytest_runner import SUMMARY

    section = out.split(SUMMARY + "\n", 1)[1].splitlines()
    entries: list[list[str]] = []
    for line in section:
        if line.startswith(("FAILED ", "ERROR ")):
            entries.append([line])
        else:
            assert line.startswith("    "), line
            entries[-1].append(line)
    return entries


def test_the_runner_lists_each_failing_evaluation_with_its_crash(tmp_path):
    (tmp_path / "test_a.py").write_text(FAILING, encoding="utf-8")
    tally, out = run_pytest(tmp_path, ["test_a.py"], PY, "src", 60)
    assert tally == Tally(1, 3, 1)
    entries = _entries(out)
    assert [e[0] for e in entries] == [
        "FAILED test_a.py::test_assertion",
        "FAILED test_a.py::test_exception_in_a_helper",
        "ERROR test_a.py::test_setup_error",
        "FAILED test_a.py::test_long_message",
    ]
    assertion, helper, setup, long = entries
    assert "assert (1 + 1) == 3" in "\n".join(assertion)
    assert "    test_a.py:6: ValueError: boom in helper" in helper
    assert "setup is broken" in "\n".join(setup)
    assert 2 <= len(long) <= 11 and all(len(line) <= 4 + 240 for line in long)


def test_the_runner_lists_an_import_error_of_a_second_file(tmp_path):
    (tmp_path / "test_a.py").write_text("def test_a():\n    pass\n", encoding="utf-8")
    (tmp_path / "test_b.py").write_text("import not_a_module_xyz\n", encoding="utf-8")
    tally, out = run_pytest(tmp_path, ["test_a.py", "test_b.py"], PY, "src", 60)
    assert tally == Tally(0, 0, 1)
    [entry] = _entries(out)
    assert entry[0] == "ERROR test_b.py"
    assert "ModuleNotFoundError" in "\n".join(entry)


def test_a_passing_run_has_no_failure_section(tmp_path):
    from babregen._pytest_runner import SUMMARY

    (tmp_path / "test_a.py").write_text("def test_a():\n    pass\n", encoding="utf-8")
    tally, out = run_pytest(tmp_path, ["test_a.py"], PY, "src", 60)
    assert tally == Tally(1, 0, 0) and SUMMARY not in out


def test_the_judge_reads_an_outcome_line_with_or_without_seconds():
    line = {"kind": "passed", "id": "t::a", "detail": []}
    assert _entry(json.dumps(line)) == line
    assert _entry(json.dumps(line | {"seconds": 0.25})) == line | {"seconds": 0.25}
    assert _entry(json.dumps(line | {"seconds": "fast"})) is None
    assert _entry(json.dumps(line | {"seconds": True})) is None
    assert _entry(json.dumps(line | {"other": 1})) is None
