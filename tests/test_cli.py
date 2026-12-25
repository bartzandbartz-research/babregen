# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Tests of cli.py: exit codes 0/1/2, stdout and stderr formats."""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest
from conftest import (
    ARCH_FILE,
    BAD_CALC,
    GOOD_CALC,
    UNIT_FILE,
    edit,
    git,
    golden,
    write,
)

from babregen._tools import ConfigurationError, ExternalToolError
from babregen.cli import USER_ERRORS, build_parser, main
from babregen.drivers import lms
from babregen.spec import PACES, SpecError


def run(repo, *args):
    return main(["--root", str(repo), *args])


# What `check --compact` and `check --measures` print between the check and the section.
COMPACT = "\ncompaction candidates:\n"
MEASURES = "\nmeasures:\n"


def test_exit_codes_of_check_and_deletion_test(repo, capsys):
    assert run(repo, "check") == 0
    assert run(repo, "deletion-test", "core.calc") == 0
    assert run(repo, "why", "nope", "--bundle") == 2
    write(repo, "scripts/use_it.py", "from samplepkg.core.calc import add\n")
    assert run(repo, "check") == 1
    assert "DELETE01" in capsys.readouterr().out
    assert run(repo, "deletion-test", "core.calc") == 1


def test_strict_turns_warnings_into_failures(repo, capsys):
    write(repo, "docs/guide.qmd", "nothing here\n")  # COMPACT07, a warning
    capsys.readouterr()
    assert run(repo, "check") == 0
    assert "regen check: 1 units, 0 errors, 1 warnings" in capsys.readouterr().out
    assert run(repo, "check", "--strict") == 1


def test_golden_stdout_of_every_command(repo, broken_repo, capsys):
    del repo  # the fixture shares its directory with broken_repo
    check = golden("broken-check.txt")
    # A section of check has the exit code of check: 1 on the broken sample.
    for argv, expected in (
        (["check", "--measures"], check + MEASURES + golden("broken-measures.txt")),
        (["deletion-test", "core.calc"], golden("broken-deletion-test.txt")),
        (["check"], check),
        (["check", "--compact"], check + COMPACT + golden("broken-compact.txt")),
        (
            ["check", "--compact", "--measures"],
            check
            + COMPACT
            + golden("broken-compact.txt")
            + MEASURES
            + golden("broken-measures.txt"),
        ),
    ):
        assert run(broken_repo, *argv) == 1
        assert capsys.readouterr().out == expected
    assert run(broken_repo, "why", "core.calc", "--bundle") == 0
    assert capsys.readouterr().out == golden("broken-context.txt")


def test_golden_stdout_on_the_clean_sample(repo, capsys):
    check = golden("clean-check.txt")
    for argv, expected in (
        (["check", "--measures"], check + MEASURES + golden("clean-measures.txt")),
        (["check"], check),
        (["check", "--compact"], check + COMPACT + golden("clean-compact.txt")),
    ):
        assert run(repo, *argv) == 0
        assert capsys.readouterr().out == expected
    assert run(repo, "check") == 0
    assert capsys.readouterr().out == "regen check: 1 units, 0 errors, 0 warnings\n"
    assert run(repo, "check", "--compact") == 0
    assert capsys.readouterr().out == (
        "regen check: 1 units, 0 errors, 0 warnings\n"
        "\ncompaction candidates:\nregen compact: 0 candidates\n"
    )


def test_summary_and_line_formats_are_pinned(broken_repo, capsys):
    assert run(broken_repo, "check") == 1
    lines = capsys.readouterr().out.splitlines()
    assert lines[0].startswith("src/samplepkg/core/bad.py:1: error COMPILE02 ")
    assert lines[-1] == "regen check: 1 units, 3 errors, 1 warnings"
    assert [line.split()[1] for line in lines[:-1]] == ["error"] * 3 + ["warning"]
    assert [line.split()[2] for line in lines[:-1]] == [
        "COMPILE02",
        "COMPILE04",
        "DELETE01",
        "COMPACT07",
    ]


def test_context_creates_the_directory_of_the_file(repo, capsys, tmp_path):
    target = tmp_path / "missing" / "b.md"
    assert run(repo, "why", "core.calc", "--bundle", "-o", str(target)) == 0
    assert target.read_text(encoding="utf-8") == golden("clean-context.txt")
    assert capsys.readouterr().out == f"wrote {target}\n"


def test_context_writes_a_file_and_reports_it(repo, capsys, tmp_path):
    target = tmp_path / "bundle.md"
    assert run(repo, "why", "core.calc", "--bundle", "-o", str(target)) == 0
    assert capsys.readouterr().out == f"wrote {target}\n"
    assert target.read_text(encoding="utf-8") == golden("clean-context.txt")


def test_spec_errors_exit_2_with_the_babregen_prefix(repo, capsys):
    (repo / UNIT_FILE).write_text("unit = [", encoding="utf-8")
    assert run(repo, "check") == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.startswith("babregen: ")
    assert "invalid TOML" in captured.err and "regen.py" not in captured.err


@pytest.mark.parametrize(
    ("old", "new"),
    [('reason = "arithmetic"', 'reason = ""'), ('kind = "code"', 'kind = "x"')],
)
def test_malformed_records_exit_2_for_every_command(repo, capsys, old, new):
    edit(repo, UNIT_FILE, old, new)
    for argv in (
        ["check"],
        ["check", "--measures"],
        ["check", "--compact"],
        ["why", "core.calc", "--bundle"],
    ):
        assert run(repo, *argv) == 2
    assert capsys.readouterr().err.count("babregen: ") == 4


def test_unknown_unit_prints_the_known_ones(repo, capsys):
    assert run(repo, "deletion-test", "nope") == 2
    err = capsys.readouterr().err
    assert err.startswith(
        "babregen: unknown unit 'nope'; known: ['samplepkg.core.calc']"
    )


def test_missing_architecture_and_unreadable_context_target_exit_2(tmp_path, capsys):
    assert main(["--root", str(tmp_path), "check"]) == 2
    assert "architecture.toml" in capsys.readouterr().err


def test_root_defaults_to_searching_upwards(repo, monkeypatch, capsys):
    monkeypatch.chdir(repo / "src" / "samplepkg" / "core")
    assert main(["check"]) == 0
    assert "1 units" in capsys.readouterr().out
    monkeypatch.chdir(repo.parent)
    assert main(["check"]) == 2
    assert capsys.readouterr().err.startswith("babregen: no regen/architecture.toml")


def test_argparse_errors_exit_2(repo, capsys):
    # `unit x` is no argument error any more: --pace is optional (see the next test)
    for argv in ([], ["bogus"], ["deletion-test"], ["unit"]):
        with pytest.raises(SystemExit) as exc:
            main(argv)
        assert exc.value.code == 2
    assert "usage: babregen" in capsys.readouterr().err


def test_unit_without_a_pace_is_a_user_error_where_the_architecture_has_several(
    repo, capsys
):
    assert run(repo, "unit", "app.main") == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert (
        captured.err.startswith("babregen: ") and "--pace: fast, slow" in captured.err
    )
    assert not (repo / "regen/units/app.main.toml").exists()
    assert not (repo / "tests/test_regen_eval_main.py").exists()


def test_new_unit_cli_writes_a_draft_that_fails_the_check(repo, capsys):
    new = ["unit", "app.main", "--pace", "fast"]
    assert run(repo, *new) == 0
    out = capsys.readouterr().out
    assert (repo / "regen/units/app.main.toml").is_file()
    assert (repo / "tests/test_regen_eval_main.py").is_file()
    lines = out.splitlines()
    assert lines[0] == "wrote tests/test_regen_eval_main.py"
    assert lines[1] == "wrote regen/units/app.main.toml"
    assert lines[2] == (
        "next: write the intent items and evaluations, then run babregen check"
    )
    assert lines[3] == "still open (babregen check will report):"
    assert "INTENT01" in lines[4] and "COMPACT05" in lines[5] and len(lines) == 6
    assert run(repo, *new) == 2
    assert "already defined" in capsys.readouterr().err
    assert run(repo, "check") == 1
    assert "INTENT01" in capsys.readouterr().out


def test_new_unit_dry_run_prints_the_draft_without_writing(repo, capsys):
    assert (
        run(
            repo,
            "unit",
            "app.main",
            "--pace",
            "slow",
            "--dry-run",
        )
        == 0
    )
    out = capsys.readouterr().out
    assert "# Drafted by `babregen unit`" in out
    assert "\n# tests/test_regen_eval_main.py (would be written):\n" in out
    assert not (repo / "regen/units/app.main.toml").exists()
    assert not (repo / "tests/test_regen_eval_main.py").exists()
    assert run(repo, "unit", "app.nope", "--pace", "slow") == 2
    assert "app.nope" in capsys.readouterr().err


def test_python_dash_m_and_the_console_script_agree(repo):
    result = subprocess.run(
        [sys.executable, "-m", "babregen", "--root", str(repo), "check"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0
    assert result.stdout == "regen check: 1 units, 0 errors, 0 warnings\n"
    bad = subprocess.run(
        [sys.executable, "-m", "babregen", "--root", str(repo), "why", "nope"]
        + ["--bundle"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert bad.returncode == 2 and bad.stderr.startswith("babregen: ")
    usage = subprocess.run(
        [sys.executable, "-m", "babregen"], capture_output=True, text=True, check=False
    )
    assert usage.returncode == 2 and "usage: babregen" in usage.stderr


def test_importing_the_core_does_not_load_urllib_or_the_drivers():
    code = (
        "import sys, babregen, babregen.cli;"
        "print(sorted(m for m in ('urllib.request', 'babregen.drivers',"
        " 'babregen.drivers.local') if m in sys.modules))"
    )
    out = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=True
    ).stdout
    assert out.strip() == "[]"


def test_architecture_override_changes_the_default_scan(repo, capsys):
    write(repo, "tools/t.py", "from samplepkg.core import calc\n")
    assert run(repo, "check") == 0
    edit(
        repo,
        ARCH_FILE,
        "known_cycles = []",
        'known_cycles = []\nscan_dirs = ["src", "tools"]',
    )
    assert run(repo, "check") == 1
    assert "tools/t.py" in capsys.readouterr().out


def test_version_flag_prints_installed_version(capsys):
    """``babregen --version`` prints the program name and the installed version."""
    import pytest

    from babregen import __version__
    from babregen.cli import main

    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0
    assert capsys.readouterr().out.strip() == f"babregen {__version__}"


@pytest.mark.parametrize("command", ["claude", "blind", "status", "gui"])
def test_a_removed_or_unknown_command_is_an_argparse_error_with_exit_2(
    repo, capsys, command
):
    with pytest.raises(SystemExit) as exc:
        main(["--root", str(repo), command, "core.calc"])
    assert exc.value.code == 2
    assert "invalid choice" in capsys.readouterr().err


def test_status_is_gone_and_exits_2_with_measures_as_the_only_table(repo, capsys):
    with pytest.raises(SystemExit) as exc:
        main(["--root", str(repo), "status"])
    assert exc.value.code == 2
    assert "invalid choice: 'status'" in capsys.readouterr().err
    assert run(repo, "check", "--measures") == 0


@pytest.mark.parametrize(
    "option", [["--mutation-score"], ["--timeout", "5"], ["--python", "p"]]
)
def test_measures_has_no_options_and_reads_files_only(repo, capsys, option):
    with pytest.raises(SystemExit) as exc:
        main(["--root", str(repo), "check", "--measures", *option])
    assert exc.value.code == 2
    assert "unrecognized arguments" in capsys.readouterr().err


def test_help_lists_the_nine_commands_first_and_no_removed_one(capsys):
    with pytest.raises(SystemExit) as exc:
        main(["--help"])
    assert exc.value.code == 0
    text = capsys.readouterr().out
    commands = text[text.index("{") + 1 : text.index("}")].split(",")
    assert commands[:9] == [
        "init",
        "check",
        "next",
        "deletion-test",
        "mutate",
        "score",
        "unit",
        "run",
        "help",
    ]
    assert "status" not in commands
    for merged in ("context", "compact", "measures", "new-unit", "local"):
        assert merged not in commands


def test_context_of_an_unknown_unit_exits_2(repo, capsys):
    assert run(repo, "why", "nope", "--bundle") == 2
    assert "unknown unit 'nope'" in capsys.readouterr().err


def test_a_key_error_inside_build_context_is_a_bug_not_a_user_error(repo, monkeypatch):
    def broken(spec, name):
        raise KeyError("internal bug")

    monkeypatch.setattr("babregen.commands.why.build_context", broken)
    with pytest.raises(KeyError, match="internal bug"):
        run(repo, "why", "core.calc", "--bundle")


# --- babregen score ------------------------------------------------------------------


def score(repo, tmp_path, source, *extra, name="candidate"):
    candidate = tmp_path / f"{name}.py"
    candidate.write_text(source, encoding="utf-8")
    out = tmp_path / f"out-{name}"
    code = run(
        repo,
        "score",
        "core.calc",
        str(candidate),
        "--python",
        sys.executable,
        "--out",
        str(out),
        *extra,
    )
    return code, out


def test_score_accepts_a_good_candidate_and_rejects_a_wrong_one(
    git_repo, tmp_path, capsys
):
    code, out = score(git_repo, tmp_path, GOOD_CALC, name="good")
    assert code == 0
    run_toml = tomllib.loads((out / "run.toml").read_text(encoding="utf-8"))
    assert run_toml["accepted"] is True and run_toml["rule"] == "accept/2"
    assert run_toml["protocol"] == "score" and run_toml["unit"] == "core.calc"
    assert f"run directory: {out}" in capsys.readouterr().out
    code, out = score(git_repo, tmp_path, BAD_CALC, name="bad")
    assert code == 1
    run_toml = tomllib.loads((out / "run.toml").read_text(encoding="utf-8"))
    assert run_toml["accepted"] is False
    assert run_toml["attempt"][0]["evaluations_failed"] == 1


def test_score_ends_a_candidate_that_loops_forever_with_an_error_and_exit_1(
    git_repo, tmp_path
):
    looping = GOOD_CALC.replace("return a + b", "while True:\n        pass")
    code, out = score(git_repo, tmp_path, looping, "--timeout", "2", name="loop")
    assert code == 1
    run_toml = tomllib.loads((out / "run.toml").read_text(encoding="utf-8"))
    assert run_toml["attempt"][0]["evaluations_errors"] == 1
    assert run_toml["tool"]["scoring_timeout_s"] == 2
    assert "timeout after 2 s" in (out / "evaluations-1.txt").read_text()


@pytest.mark.parametrize("value", ["0", "-3", "nan", "inf"])
def test_score_refuses_a_timeout_that_is_not_positive_and_finite(
    git_repo, tmp_path, capsys, value
):
    code, _ = score(git_repo, tmp_path, GOOD_CALC, "--timeout", value)
    assert code == 2
    assert "--timeout must be positive and finite" in capsys.readouterr().err


def test_score_user_errors_exit_2(git_repo, tmp_path, capsys):
    assert score(git_repo, tmp_path, GOOD_CALC, "--base", "no-such-rev")[0] == 2
    assert "not a commit" in capsys.readouterr().err
    assert (
        run(git_repo, "score", "core.calc", str(tmp_path / "missing.py")) == 2
    )  # no such file
    assert "no such file" in capsys.readouterr().err
    assert run(git_repo, "score", "nope", str(tmp_path / "missing.py")) == 2
    assert "unknown unit 'nope'" in capsys.readouterr().err


def test_score_with_an_interpreter_that_does_not_exist_exits_2(
    git_repo, tmp_path, capsys
):
    code, out = score(git_repo, tmp_path, GOOD_CALC, "--python", str(tmp_path / "nope"))
    assert code == 2 and "not an executable file" in capsys.readouterr().err
    assert not out.exists()


def test_score_judges_against_the_base_revision_not_the_working_tree(
    git_repo, tmp_path
):
    base = git(git_repo, "rev-parse", "HEAD")
    (git_repo / "tests/test_regen_eval_calc.py").write_text(
        "import pytest\npytestmark = pytest.mark.regen\n\n\ndef test_add():\n"
        "    assert False\n",
        encoding="utf-8",
    )  # uncommitted: the evaluations at HEAD still pass
    code, out = score(git_repo, tmp_path, GOOD_CALC, "--base", base)
    assert code == 0
    run_toml = tomllib.loads((out / "run.toml").read_text(encoding="utf-8"))
    assert run_toml["base"]["commit"] == base


@pytest.mark.parametrize("value", ["0", "nan", "inf"])
def test_mutate_refuses_a_timeout_that_is_not_positive_and_finite(repo, capsys, value):
    assert run(repo, "mutate", "core.calc", "--timeout", value) == 2
    assert "--timeout must be positive and finite" in capsys.readouterr().err


# --- the parser -----------------------------------------------------------------------


def test_every_option_and_argument_of_every_command_has_a_help_text():
    def commands(parser, prefix=""):
        """Every command with its parser; the kinds of ``add`` are commands as well."""
        for action in parser._actions:
            if isinstance(action, argparse._SubParsersAction):
                for name, sub in action.choices.items():
                    yield prefix + name, sub
                    yield from commands(sub, f"{prefix}{name} ")

    found = dict(commands(build_parser()))
    assert {"add decision", "add intent", "add consumer", "add deviation"} <= set(found)
    missing = [
        f"{name} {action.option_strings or action.dest}"
        for name, sub in found.items()
        for action in sub._actions
        # the choice of a sub-command is described by the help of each sub-command
        if not action.help and not isinstance(action, argparse._SubParsersAction)
    ]
    assert missing == []


SUBCOMMANDS = {
    "init",
    "check",
    "next",
    "deletion-test",
    "help",
    "mutate",
    "score",
    "unit",
    "run",
}

PARSED = [
    (["check"], {"command": "check", "strict": False, "root": None}),
    (["--root", "r", "check", "--strict"], {"strict": True, "root": Path("r")}),
    (["deletion-test", "u"], {"unit": "u"}),
    (["why", "u"], {"command": "why", "unit": "u", "bundle": False, "output": None}),
    (["why", "u", "--bundle"], {"unit": "u", "bundle": True, "output": None}),
    (["why", "u", "--bundle", "-o", "f"], {"bundle": True, "output": Path("f")}),
    (["why", "u", "--bundle", "--output", "f"], {"output": Path("f")}),
    (["check"], {"compact": False, "measures": False}),
    (["check", "--compact"], {"command": "check", "compact": True}),
    (["check", "--measures"], {"command": "check", "measures": True}),
    (
        ["mutate", "u"],
        {"unit": "u", "max": None, "timeout": 120.0, "python": None, "out": None},
    ),
    (
        ["mutate", "u", "--max", "3", "--timeout", "5", "--python", "p", "--out", "o"],
        {"max": 3, "timeout": 5.0, "python": Path("p"), "out": Path("o")},
    ),
    (["unit", "m"], {"module": "m", "pace": None, "dry_run": False}),
    (
        ["unit", "m", "--pace", "slow"],
        {"module": "m", "pace": "slow", "dry_run": False},
    ),
    (
        ["unit", "m", "--pace", "fast", "--dry-run"],
        {"dry_run": True},
    ),
    (
        ["score", "u", "f.py"],
        {
            "unit": "u",
            "candidate": Path("f.py"),
            "base": "HEAD",
            "timeout": 120.0,
            "python": None,
            "out": None,
        },
    ),
    (
        ["score", "u", "f.py", "--base", "abc", "--timeout", "5", "--python", "p"]
        + ["--out", "o"],
        {"base": "abc", "timeout": 5.0, "python": Path("p"), "out": Path("o")},
    ),
    (
        ["run", "u", "--protocol", "p"],
        {
            "unit": "u",
            "model": None,
            "protocol": "p",
            "allow": [],
            "attempts": 3,
            "out": None,
            "host": "",
            "session_timeout": 3600.0,
            "score_timeout": 120.0,
            "seed": 1,
            "python": None,
        },
    ),
    (
        ["run", "u", "--model", "m", "--allow", "a", "--allow", "b", "--protocol", "p"],
        {"model": "m", "allow": ["a", "b"]},
    ),
]


LOCAL = ["run", "u", "--protocol", "p"]


def subparsers(parser):
    (action,) = [
        a for a in parser._actions if isinstance(a, argparse._SubParsersAction)
    ]
    return action.choices


def test_every_subcommand_parses_the_options_the_command_line_reads():
    parser = build_parser()
    assert SUBCOMMANDS <= set(
        subparsers(parser)
    )  # commands of babregen.commands come on top
    for argv, expected in PARSED:
        args = parser.parse_args(argv)
        for dest, value in expected.items():
            assert getattr(args, dest) == value, (argv, dest)
            assert type(getattr(args, dest)) is type(value), (argv, dest)
    choices = {a.dest: a.choices for a in subparsers(parser)["unit"]._actions}
    assert tuple(choices["pace"]) == PACES and "risk" not in choices


@pytest.mark.parametrize(
    "argv",
    [
        [],
        ["bogus"],
        ["check", "--nope"],
        ["check", "--root", "r"],  # --root belongs before the command
        ["unit", "m", "--pace", "slow", "--risk", "low"],  # --risk is gone
        ["unit", "m", "--pace", "never"],
        ["mutate", "u", "--max", "x"],
        ["run"],  # the unit is required
        ["why"],
        ["add"],  # the kind is required
        ["add", "nothing"],
        ["compact"],  # merged into check
        ["measures"],
        ["context", "u"],  # merged into why
        ["new-unit", "m", "--pace", "slow"],  # renamed to unit
        ["local", *LOCAL[1:]],  # renamed to run
        [*LOCAL, "--template", "chatml"],  # the server renders the template
        [*LOCAL, "--canary"],
        [*LOCAL, "--nope"],
        [
            *LOCAL,
            "--repair-seed",
            "step",
        ],  # removed: the repair of attempt n is seed + n
        [*LOCAL, "--attempts", "many"],
        [*LOCAL, "--endpoint", "http://127.0.0.1:1234"],  # lms says where it is
        [*LOCAL, "--model-sha256", "ab" * 32],  # the model is hashed by the tool
    ],
)
def test_bad_arguments_exit_with_code_2(argv, capsys):
    with pytest.raises(SystemExit) as exc:
        build_parser().parse_args(argv)
    assert exc.value.code == 2


def test_a_run_without_a_protocol_is_an_argument_error(capsys):
    with pytest.raises(SystemExit) as exc:
        build_parser().parse_args(["run", "u"])
    assert exc.value.code == 2
    assert "required: --protocol" in capsys.readouterr().err


def loaded_model():
    return lms.Loaded(
        lms.KNOWN[lms.DEFAULT_MODEL],
        "key",
        "key@bf16",
        "ab" * 32,
        65536,
        "http://127.0.0.1:4321",
        1.0,
    )


def test_the_handler_of_run_gives_the_driver_the_loaded_model(repo, monkeypatch):
    seen = []

    def started(spec, unit, generator, **settings):
        seen.append((unit.name, generator, settings))
        return 0

    monkeypatch.setattr("babregen.drivers.local.rebuild", started)
    monkeypatch.setattr(lms, "ready", lambda model, **kwargs: loaded_model())
    argv = ["run", "core.calc", "--protocol", "p", "--seed", "4"]
    assert run(repo, *argv, "--session-timeout", "9", "--score-timeout", "5") == 0
    ((name, generator, settings),) = seen
    assert name == "samplepkg.core.calc"
    assert (generator.model, generator.model_variant) == ("key", "key@bf16")
    assert (generator.model_sha256, generator.context_length) == ("ab" * 32, 65536)
    assert (generator.session_timeout, generator.score_timeout) == (9, 5)
    assert settings == {
        "seed": 4,
        "protocol": "p",
        "attempts": 3,
        "endpoint": "http://127.0.0.1:4321",
        "allow": [],
        "host": "",
        "out": None,
        "python": None,
    }


@pytest.mark.parametrize(
    ("terminal", "answer", "status", "said"),
    [
        (True, "1", 0, ""),
        (True, "2", 2, "stopped, as you chose"),
        (True, "", 2, "stopped, as you chose"),
        (False, "1", 2, "run the command in a terminal"),
    ],
)
def test_a_question_about_the_model_is_asked_only_in_a_terminal(
    repo, capsys, monkeypatch, terminal, answer, status, said
):
    asked = lms.Question("unload", "Another model is loaded.", ("go on", "stop"))

    def ready(model, *, agreed):
        return loaded_model() if "unload" in agreed else asked

    def reply(prompt):
        assert terminal, "standard input is no terminal: nothing may be asked"
        return answer

    monkeypatch.setattr(lms, "ready", ready)
    monkeypatch.setattr("babregen.drivers.local.rebuild", lambda *a, **k: 0)
    monkeypatch.setattr("builtins.input", reply)
    monkeypatch.setattr("sys.stdin.isatty", lambda: terminal, raising=False)
    assert run(repo, "run", "core.calc", "--protocol", "p") == status
    out, err = capsys.readouterr()
    assert "Another model is loaded.\n  1  go on\n  2  stop\n" in out
    assert said in err


def test_an_unknown_model_is_refused_before_lm_studio_is_asked(
    repo, capsys, monkeypatch
):
    monkeypatch.setattr(lms, "ready", lambda *a, **k: pytest.fail("asked"))
    assert run(repo, "run", "core.calc", "--protocol", "p", "--model", "m") == 2
    assert "the known models are mistral-5-nano" in capsys.readouterr().err


def test_a_module_that_does_not_parse_is_a_user_error_of_context(repo, capsys):
    """CTX-1: exit code 2 and one line naming file and line, no traceback."""
    write(repo, "src/samplepkg/core/calc.py", "def add(a, b:\n    return a + b\n")
    assert run(repo, "why", "core.calc", "--bundle") == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert re.fullmatch(
        r"babregen: src/samplepkg/core/calc\.py:\d+: .+\n", captured.err
    ), captured.err


def test_user_errors_cover_the_exceptions_that_mean_exit_code_2():
    for error in (
        SpecError,
        FileNotFoundError,
        SyntaxError,
        ExternalToolError,
        ConfigurationError,
    ):
        assert issubclass(error, USER_ERRORS), error
    # A programming error is not a user error: it must surface as a traceback.
    for error in (KeyError, TypeError, AttributeError, AssertionError, RuntimeError):
        assert not issubclass(error, USER_ERRORS), error


@pytest.mark.parametrize("command", ["gui", "claude"])
def test_the_gui_and_the_cloud_generator_are_unknown_commands(repo, capsys, command):
    with pytest.raises(SystemExit) as exc:
        main(["--root", str(repo), command])
    assert exc.value.code == 2
    assert "invalid choice" in capsys.readouterr().err


def test_the_graphical_interface_is_gone():
    with pytest.raises(ModuleNotFoundError):
        import babregen.gui
    with pytest.raises(ModuleNotFoundError):
        import babregen.parser  # noqa: F401


def run_fresh(code):
    return subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=False
    )


def test_building_the_parser_does_not_import_the_local_driver():
    done = run_fresh(
        "import sys\nfrom babregen.cli import build_parser\nbuild_parser()\n"
        "print('babregen.drivers.local' in sys.modules)"
    )
    assert done.returncode == 0 and done.stdout.strip() == "False"


def test_local_help_prints_without_importing_the_driver():
    done = run_fresh(
        "import sys\nfrom babregen.cli import main\n"
        "try:\n    main(['run', '--help'])\nexcept SystemExit as exc:\n"
        "    print('exit', exc.code)\n"
        "print('babregen.drivers.local' in sys.modules)"
    )
    assert done.returncode == 0
    assert "--score-timeout" in done.stdout
    assert done.stdout.rstrip().endswith("exit 0\nFalse")


def test_local_help_lists_the_options_of_a_run(capsys):
    with pytest.raises(SystemExit):
        build_parser().parse_args(["run", "--help"])
    listed = set(
        re.findall(r"^  (--[a-z0-9-]+)", capsys.readouterr().out, re.MULTILINE)
    )
    assert listed == {
        "--model",
        "--protocol",
        "--allow",
        "--host",
        "--attempts",
        "--out",
        "--session-timeout",
        "--score-timeout",
        "--seed",
        "--python",
    }


def test_a_missing_evaluation_file_is_a_one_line_user_error(repo, capsys):
    (repo / "tests/test_regen_eval_calc.py").unlink()
    assert run(repo, "why", "core.calc", "--bundle") == 2
    err = capsys.readouterr().err
    assert err == (
        "babregen: unit samplepkg.core.calc: evaluation file "
        "tests/test_regen_eval_calc.py does not exist\n"
    )


def test_the_sizes_for_a_new_study_come_from_the_named_constants():
    from babregen import _tools
    from babregen.drivers.summary import summarise

    run = build_parser().parse_args(LOCAL)
    assert run.session_timeout == _tools.SESSION_TIMEOUT
    report = build_parser().parse_args(["report", "d"])
    assert report.endpoint == _tools.ENDPOINT
    report = build_parser().parse_args(["report", "d", "--summary-tokens", "7"])
    assert report.summary_tokens == 7
    assert build_parser().parse_args(["report", "d"]).summary_tokens == 32768
    assert summarise.__kwdefaults__["max_tokens"] == _tools.SUMMARY_TOKENS == 32768
