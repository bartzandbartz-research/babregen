# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of the unit babregen.cli (regen/units/cli.toml)."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from babregen import make_sample_repo
from babregen.cli import build_parser, main
from babregen.commands import add_command, registrars
from babregen.explain import example_text
from babregen.schema import schema_text

pytestmark = pytest.mark.regen


def subparsers(parser: argparse.ArgumentParser) -> dict[str, argparse.ArgumentParser]:
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            return dict(action.choices)
    raise AssertionError("no sub-parsers")


def test_a_command_that_needs_no_tree_runs_without_regen(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)  # no regen/ here or above
    assert main(["help", "schema", "unit"]) == 0
    assert capsys.readouterr().out == schema_text("unit")


def test_a_command_that_needs_the_tree_fails_without_it(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert main(["check"]) == 2
    assert "no regen/architecture.toml" in capsys.readouterr().err


def test_every_command_of_the_parser_has_a_handler_and_says_whether_it_needs_the_tree():
    commands = subparsers(build_parser())
    assert "check" in commands and "help" in commands
    # `add` has no handler of its own: each of its kinds is a command with one
    kinds = {
        f"add {kind}": parser
        for kind, parser in subparsers(commands.pop("add")).items()
    }
    assert list(kinds) == [
        "add decision",
        "add intent",
        "add consumer",
        "add deviation",
        "add evidence",
    ]
    for name, parser in (commands | kinds).items():
        defaults = parser._defaults
        assert callable(defaults["handler"]), name
        assert isinstance(defaults["needs_spec"], bool), name
    assert commands["help"]._defaults["needs_spec"] is False
    assert commands["check"]._defaults["needs_spec"] is True
    without_a_tree = {
        n for n, p in (commands | kinds).items() if not p._defaults["needs_spec"]
    }
    assert without_a_tree == {"init", "help", "page", "trace", "runs"}


def test_a_module_of_the_commands_package_is_registered_without_a_list():
    names = []
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command")
    for register in registrars():
        register(sub)
    names = list(sub.choices)
    assert "help" in names and "add" in names
    add_command(sub, "extra", lambda args, spec: 0, needs_spec=False)
    assert parser.parse_args(["extra"]).needs_spec is False


def test_the_schema_command_prints_the_schema_text(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    for kind in ("architecture", "unit", "decision", "evidence"):
        assert main(["help", "schema", kind]) == 0
        assert capsys.readouterr().out == schema_text(kind)


def test_the_schema_command_writes_a_file_with_o(tmp_path, capsys):
    target = tmp_path / "unit.schema.json"
    assert main(["help", "schema", "unit", "-o", str(target)]) == 0
    assert target.read_text(encoding="utf-8") == schema_text("unit")
    assert f"wrote {target}" in capsys.readouterr().out
    assert json.loads(target.read_text(encoding="utf-8"))["type"] == "object"


def test_o_creates_the_directories_above_the_file(tmp_path, capsys):
    schema = tmp_path / "regen" / "schemas" / "unit.json"
    assert main(["help", "schema", "unit", "-o", str(schema)]) == 0
    assert schema.read_text(encoding="utf-8") == schema_text("unit")
    assert capsys.readouterr().out == f"wrote {schema}\n"
    root = make_sample_repo(tmp_path / "demo")
    bundle = tmp_path / "out" / "deep" / "bundle.md"
    argv = ["--root", str(root), "why", "core.calc", "--bundle", "-o", str(bundle)]
    assert main(argv) == 0
    assert bundle.read_text(encoding="utf-8").startswith("# Regeneration bundle: ")
    assert capsys.readouterr().out == f"wrote {bundle}\n"


def test_an_unknown_kind_is_an_argument_error(capsys):
    # the name is that of the record regen/units/cli.toml; since 0.26.0 the kind is
    # checked by the command, so the error is one of the input (exit 2, no usage text)
    assert main(["help", "schema", "run"]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == (
        "babregen: no schema of 'run'; the kinds are: architecture, decision, evidence, unit\n"
    )
    assert main(["help", "schema"]) == 2  # the kind is missing
    assert (
        "the kinds are: architecture, decision, evidence, unit"
        in capsys.readouterr().err
    )


def test_a_command_with_a_tree_still_gets_its_records(tmp_path, capsys):
    root = make_sample_repo(tmp_path / "demo")
    assert main(["--root", str(root), "check"]) == 0
    assert os.path.isdir(root / "regen")


def run_main(root, capsys, *argv):
    code = main(["--root", str(root), *argv])
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def faulty(tmp_path: Path) -> Path:
    root = make_sample_repo(tmp_path / "demo")
    unit = root / "regen/units/core.calc.toml"
    unit.write_text(
        unit.read_text(encoding="utf-8").replace(
            'evaluations = ["test_add"]',
            'evaluations = [\n    "test_add",\n    "test_ad",\n]',
        ),
        encoding="utf-8",
    )
    return root


def test_the_text_format_is_the_default_and_is_unchanged(tmp_path, capsys):
    root = faulty(tmp_path)
    default = run_main(root, capsys, "check")
    explicit = run_main(root, capsys, "check", "--format", "text")
    assert default == explicit and default[0] == 1 and default[2] == ""
    lines = default[1].splitlines()
    assert lines[-1] == "regen check: 1 units, 1 errors, 0 warnings"
    assert lines[0].endswith(
        "error EVAL03 intent C-1: evaluation 'test_ad' not found; "
        "a similar name exists: 'test_add'"
    )


def test_the_json_format_prints_one_document_and_the_exit_code_of_the_text_format(
    tmp_path, capsys
):
    root = faulty(tmp_path)
    code, out, err = run_main(root, capsys, "check", "--format", "json")
    document = json.loads(out)  # the whole of stdout is one document
    assert code == 1 and err == "" and out.endswith("}\n")
    assert list(document) == ["format", "summary", "findings"]
    assert document["summary"] == {"units": 1, "errors": 1, "warnings": 0}
    clean = make_sample_repo(tmp_path / "clean")
    code, out, _ = run_main(clean, capsys, "check", "--format", "json", "--strict")
    assert code == 0 and json.loads(out)["findings"] == []


def test_the_json_findings_are_those_of_the_text_output_in_the_same_order(
    tmp_path, capsys
):
    root = faulty(tmp_path)
    (root / "regen/decisions/why-add.toml").write_text(
        (root / "regen/decisions/why-add.toml")
        .read_text(encoding="utf-8")
        .replace("2099-01-01", "2000-01-01"),
        encoding="utf-8",
    )
    _, text, _ = run_main(root, capsys, "check")
    _, out, _ = run_main(root, capsys, "check", "--format", "json")
    listed = json.loads(out)["findings"]
    assert len(listed) >= 2
    rebuilt = []
    for item in listed:
        where = (
            item["path"] if item["line"] is None else f"{item['path']}:{item['line']}"
        )
        hint = (
            f"; a similar name exists: '{item['suggestion']}'"
            if item["suggestion"]
            else ""
        )
        rebuilt.append(f"{where}: {item['level']} {item['id']} {item['message']}{hint}")
    assert rebuilt == text.splitlines()[:-1]


def test_a_suggestion_is_a_field_of_the_json_finding(tmp_path, capsys):
    root = faulty(tmp_path)
    _, out, _ = run_main(root, capsys, "check", "--format", "json")
    (item,) = json.loads(out)["findings"]
    assert item == {
        "path": "regen/units/core.calc.toml",
        "line": 14,
        "level": "error",
        "id": "EVAL03",
        "message": "intent C-1: evaluation 'test_ad' not found",
        "suggestion": "test_add",
    }


def test_unloadable_records_with_json_give_the_error_document_and_nothing_on_stderr(
    tmp_path, capsys
):
    root = make_sample_repo(tmp_path / "demo")
    unit = root / "regen/units/core.calc.toml"
    unit.write_text(
        unit.read_text(encoding="utf-8").replace('pace = "fast"', 'pase = "fast"'),
        encoding="utf-8",
    )
    code, out, err = run_main(root, capsys, "check", "--format", "json")
    assert code == 2 and err == ""
    assert json.loads(out) == {
        "format": 1,
        "error": {
            "path": "regen/units/core.calc.toml",
            "line": 2,
            "message": "unknown key 'pase' in a unit record",
            "suggestion": "pace",
        },
    }
    code, out, err = run_main(root, capsys, "check")  # the text format is as before
    assert code == 2 and out == ""
    assert err.startswith("babregen: ") and err.endswith(
        "; a similar name exists: 'pace'\n"
    )


def test_a_missing_tree_with_json_gives_an_error_document_without_a_path(
    tmp_path, monkeypatch, capsys
):
    monkeypatch.chdir(tmp_path)
    assert main(["check", "--format", "json"]) == 2
    captured = capsys.readouterr()
    assert captured.err == ""
    error = json.loads(captured.out)["error"]
    assert error["path"] is None and error["line"] is None
    assert error["message"].startswith("no regen/architecture.toml above")


def test_the_error_path_is_relative_to_the_repository_from_a_subdirectory(
    tmp_path, monkeypatch, capsys
):
    root = make_sample_repo(tmp_path / "demo")
    unit = root / "regen/units/core.calc.toml"
    unit.write_text(
        unit.read_text(encoding="utf-8").replace('pace = "fast"', 'pase = "fast"'),
        encoding="utf-8",
    )
    monkeypatch.chdir(root / "src" / "samplepkg")
    assert main(["check", "--format", "json"]) == 2  # the root is found upwards
    error = json.loads(capsys.readouterr().out)["error"]
    assert error["path"] == "regen/units/core.calc.toml"
    assert main(["--root", str(root), "check", "--format", "json"]) == 2
    assert json.loads(capsys.readouterr().out)["error"]["path"] == error["path"]


def test_stdout_of_the_json_format_survives_an_ascii_terminal(tmp_path):
    root = make_sample_repo(tmp_path / "demo")
    unit = root / "regen/units/core.calc.toml"
    unit.write_text(
        unit.read_text(encoding="utf-8").replace(
            'evaluations = ["test_add"]', 'evaluations = ["test_add", "t\u00e9st"]'
        ),
        encoding="utf-8",
    )
    done = subprocess.run(
        [
            sys.executable,
            "-m",
            "babregen",
            "--root",
            str(root),
            "check",
            "--format",
            "json",
        ],
        capture_output=True,
        env={**os.environ, "PYTHONIOENCODING": "ascii"},
        check=False,
    )
    assert done.returncode == 1 and done.stderr == b""
    document = json.loads(done.stdout.decode("ascii"))
    assert "t\u00e9st" in document["findings"][0]["message"]


def test_an_argument_error_stays_text_on_stderr_with_json(capsys):
    with pytest.raises(SystemExit) as exc:
        main(["check", "--format", "json", "--nope"])
    assert exc.value.code == 2
    captured = capsys.readouterr()
    assert captured.out == "" and "unrecognized arguments" in captured.err


def test_the_explain_command_prints_the_explanation_without_a_tree(
    tmp_path, monkeypatch, capsys
):
    monkeypatch.chdir(tmp_path)  # no regen/ here or above
    assert main(["help", "EVAL03"]) == 0
    first = capsys.readouterr().out
    assert first.startswith("EVAL03 (error): ")
    assert main(["help", "eval03"]) == 0
    assert capsys.readouterr().out == first


def test_the_explain_command_fails_with_a_suggestion_for_an_unknown_id(
    tmp_path, monkeypatch, capsys
):
    monkeypatch.chdir(tmp_path)
    assert main(["help", "EVAL3"]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.startswith("babregen: unknown check ID 'EVAL3'")
    assert captured.err.rstrip().endswith("a similar name exists: 'EVAL03'")


def test_the_example_command_prints_the_record_without_a_tree(
    tmp_path, monkeypatch, capsys
):
    monkeypatch.chdir(tmp_path)
    for kind in ("architecture", "unit", "decision", "evidence"):
        assert main(["help", "example", kind]) == 0
        assert capsys.readouterr().out == example_text(kind)
    # a wrong kind is an error of the input, no argument error any more
    assert main(["help", "example", "nothing"]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.startswith(
        "babregen: no example of 'nothing'; the kinds are: architecture, "
    )


def run_writer(repo, capsys, *args):
    code = main(["--root", str(repo), *args])
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def test_new_decision_with_cite_prints_two_lines_and_leaves_nothing_open(
    tmp_path, capsys
):
    repo = make_sample_repo(tmp_path / "repo")
    args = (
        "add", "decision", "why-sub", "--title", "Subtraction", "--driver", "asked",
        "--decision", "provide sub", "--approved-by", "maintainer", "--cite",
    )  # fmt: skip
    code, out, err = run_writer(repo, capsys, *args)
    assert (code, err) == (0, "")
    assert out.splitlines() == [
        "wrote regen/decisions/why-sub.toml",
        "next: it is cited in `decisions` of regen/architecture.toml; run babregen check",
    ]
    assert 'decisions = ["why-sub"]' in (repo / "regen/architecture.toml").read_text()
    code, out, err = run_writer(repo, capsys, "check", "--strict")
    assert code == 0 and "0 errors, 0 warnings" in out


def test_the_three_writers_print_wrote_next_and_the_findings(tmp_path, capsys):
    repo = make_sample_repo(tmp_path / "repo")
    (repo / "scripts").mkdir()
    (repo / "scripts/use_it.py").write_text("from samplepkg.core import calc\n")
    code, out, err = run_writer(
        repo,
        capsys,
        "add",
        "decision",
        "why-sub",
        "--title",
        "Subtraction",
        "--driver",
        "asked",
        "--decision",
        "provide sub",
        "--approved-by",
        "maintainer",
        "--date",
        "2026-02-03",
        "--alternative",
        "none",
        "--rejected-because",
        "users",
    )
    lines = out.splitlines()
    assert (code, err) == (0, "")
    assert lines[0] == "wrote regen/decisions/why-sub.toml"
    assert lines[1].startswith("next: ")
    assert lines[2] == "still open (babregen check will report):"
    assert "COMPACT06" in lines[3] and len(lines) == 4
    code, out, _ = run_writer(
        repo,
        capsys,
        "add",
        "intent",
        "core.calc",
        "--scope",
        "add",
        "--invariant",
        "add(0, x) == x",
        "--reason",
        "zero",
        "--evaluation",
        "test_add",
        "--decision",
        "why-sub",
    )
    assert code == 0 and out.splitlines()[0] == "wrote regen/units/core.calc.toml"
    code, out, _ = run_writer(
        repo,
        capsys,
        "add",
        "consumer",
        "core.calc",
        "scripts/use_it.py",
        "--note",
        "runs add",
    )
    assert code == 0 and out.splitlines() == [
        "wrote regen/units/core.calc.toml",
        "next: run babregen check",
    ]  # nothing is open: no heading either
    assert main(["--root", str(repo), "check", "--strict"]) == 0


def test_a_writer_dry_run_prints_the_text_and_writes_nothing(tmp_path, capsys):
    repo = make_sample_repo(tmp_path / "repo")
    before = {p: p.read_bytes() for p in repo.rglob("*.toml")}
    code, out, _ = run_writer(
        repo,
        capsys,
        "add",
        "intent",
        "core.calc",
        "--scope",
        "s",
        "--invariant",
        "i",
        "--reason",
        "r",
        "--dry-run",
    )
    assert code == 0 and out.startswith('\n[[intent]]\nid = "C-2"\n')
    code, out, _ = run_writer(
        repo,
        capsys,
        "add",
        "decision",
        "why-sub",
        "--title",
        "t",
        "--driver",
        "d",
        "--decision",
        "x",
        "--approved-by",
        "me",
        "--dry-run",
    )
    assert code == 0 and out.startswith("title = ") and "wrote" not in out
    code, out, _ = run_writer(
        repo, capsys, "add", "consumer", "core.calc", "README.md", "--dry-run"
    )
    assert code == 2  # README.md does not exist in the sample repository
    assert {p: p.read_bytes() for p in repo.rglob("*.toml")} == before
    assert not (repo / "regen/decisions/why-sub.toml").exists()


def test_a_refusal_of_a_writer_exits_2_with_the_message_on_stderr(tmp_path, capsys):
    repo = make_sample_repo(tmp_path / "repo")
    code, out, err = run_writer(
        repo,
        capsys,
        "add",
        "intent",
        "core.calc",
        "--scope",
        "s",
        "--invariant",
        "i",
        "--reason",
        "r",
        "--evaluation",
        "test_ad",
    )
    assert (code, out) == (2, "")
    assert err.startswith("babregen: evaluation 'test_ad' is not defined")
    assert err.rstrip().endswith("a similar name exists: 'test_add'")
    code, _, err = run_writer(
        repo, capsys, "add", "consumer", "core.calc", "docs/guide.qmd"
    )
    assert code == 2 and "already declared" in err
    with pytest.raises(SystemExit) as raised:  # an argument error, as everywhere
        main(["--root", str(repo), "add", "decision", "why-sub", "--date", "yesterday"])
    assert raised.value.code == 2


def test_unequal_alternatives_and_reasons_exit_2(tmp_path, capsys):
    repo = make_sample_repo(tmp_path / "repo")
    code, out, err = run_writer(
        repo,
        capsys,
        "add",
        "decision",
        "why-sub",
        "--title",
        "t",
        "--driver",
        "d",
        "--decision",
        "x",
        "--approved-by",
        "me",
        "--alternative",
        "a",
        "--alternative",
        "b",
        "--rejected-because",
        "only one reason",
    )
    assert (code, out) == (2, "")
    assert "2 --alternative but 1 --rejected-because" in err
    assert not (repo / "regen/decisions/why-sub.toml").exists()


def test_no_writer_reads_standard_input(tmp_path, capsys, monkeypatch):
    class Closed:
        def read(self, *args):
            raise AssertionError("a writer read standard input")

        readline = readlines = __iter__ = read

    monkeypatch.setattr("sys.stdin", Closed())
    repo = make_sample_repo(tmp_path / "repo")
    # a missing option is an error, not a prompt
    call = ["--root", str(repo), "add", "intent", "core.calc", "--scope", "s"]
    assert main(call) == 2
    assert "needs invariant, reason" in capsys.readouterr().err
    with pytest.raises(SystemExit) as raised:
        main(["--root", str(repo), "add", "consumer", "core.calc"])
    assert raised.value.code == 2
    capsys.readouterr()
    code, _, _ = run_writer(
        repo,
        capsys,
        "add",
        "intent",
        "core.calc",
        "--scope",
        "s",
        "--invariant",
        "i",
        "--reason",
        "r",
    )
    assert code == 0


def test_the_commands_are_listed_in_a_deliberate_order():
    names = list(subparsers(build_parser()))
    assert names == [
        "init",
        "check",
        "page",
        "deletion-test",
        "mutate",
        "score",
        "unit",
        "run",
        "help",
        "add",
        "rescore",
        "graph",
        "why",
        "stale",
        "trace",
        "records",
        "runs",
        "observe",
    ]
    kinds = list(subparsers(subparsers(build_parser())["add"]))
    assert kinds == [
        "decision",
        "intent",
        "consumer",
        "deviation",
        "evidence",
    ]


def test_a_command_without_a_position_comes_last():
    from babregen.commands import order

    def late(sub):
        pass

    def early(sub):
        pass

    early.position = 1
    assert order([late, early]) == [early, late]


def test_a_dry_run_prints_the_bytes_of_the_text_even_where_stdout_translates_newlines(
    tmp_path, monkeypatch
):
    import io

    from babregen import add_intent, load_spec

    repo = make_sample_repo(tmp_path / "repo")
    wanted = add_intent(
        load_spec(repo), "core.calc", scope="s", invariant="i", reason="r", dry_run=True
    ).text.encode()
    translating = io.TextIOWrapper(io.BytesIO(), encoding="utf-8", newline="\r\n")
    monkeypatch.setattr("sys.stdout", translating)
    code = main(
        [
            "--root",
            str(repo),
            "add",
            "intent",
            "core.calc",
            "--scope",
            "s",
            "--invariant",
            "i",
            "--reason",
            "r",
            "--dry-run",
        ]
    )
    translating.flush()
    assert code == 0 and translating.buffer.getvalue() == wanted
    assert b"\r" not in wanted


def test_building_the_parser_imports_no_driver():
    code = (
        "import sys\n"
        "from babregen.cli import build_parser\n"
        "build_parser().format_help()\n"
        "assert not [m for m in sys.modules if m.startswith('babregen.drivers.')]\n"
        "assert 'babregen.mutation' not in sys.modules\n"
    )
    done = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=False
    )
    assert done.returncode == 0, done.stderr


# --- CLI-9: babregen without a command -------------------------------------------------------


def test_babregen_without_a_command_walks_and_exits_by_the_place(
    tmp_path, capsys, monkeypatch
):
    monkeypatch.chdir(tmp_path)
    assert main([]) == 0
    assert "babregen init" in capsys.readouterr().out
    monkeypatch.setattr("babregen.walk.walk", lambda root, view: "fault")
    assert main([]) == 2

    def stopped(root, view):
        raise KeyboardInterrupt

    monkeypatch.setattr("babregen.walk.walk", stopped)
    assert main(["--root", str(tmp_path)]) == 130
    assert "Type babregen to continue" in capsys.readouterr().out


# --- CLI-11: a crash has a code of its own, from every entry ----------------------------


def test_a_crash_exits_70_from_the_installed_command_and_from_python_dash_m(
    tmp_path, monkeypatch, capsys
):
    import tomllib

    from babregen import __main__ as dash_m
    from babregen import cli

    def crash(argv=None):
        raise RuntimeError("no command expected this")

    monkeypatch.setattr(cli, "main", crash)
    assert cli.run() == cli.CRASH_CODE == dash_m.CRASH_CODE == 70
    err = capsys.readouterr().err
    assert "Traceback" in err and "RuntimeError: no command expected this" in err
    project = Path(__file__).resolve().parents[1]
    scripts = tomllib.loads((project / "pyproject.toml").read_text())["project"][
        "scripts"
    ]
    assert scripts == {"babregen": "babregen.cli:run"}
    assert "sys.exit(run())" in Path(dash_m.__file__).read_text(encoding="utf-8")


def test_run_gives_the_exit_code_of_a_command(tmp_path, monkeypatch, capsys):
    from babregen import cli

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["babregen", "check"])
    assert cli.run() == 2  # no regen/ tree: an error of the input, not a crash
    assert capsys.readouterr().err.startswith("babregen: ")


def test_a_file_that_cannot_be_written_is_an_error_of_the_input(tmp_path, capsys):
    (tmp_path / "taken").mkdir()
    assert main(["help", "schema", "unit", "-o", str(tmp_path / "taken")]) == 2
    assert "cannot write the file" in capsys.readouterr().err


# --- CLI-12: measures print one document ------------------------------------------------------


def test_measures_prints_the_document_with_format_json_and_the_table_without(
    tmp_path, capsys
):
    from babregen import load_spec
    from babregen.measures import measures_document, measures_table

    root = make_sample_repo(tmp_path / "demo")
    spec = load_spec(root)
    # the measures are a section of check: the key "measures" of its document
    assert main(["--root", str(root), "check", "--format", "json"]) == 0
    check = json.loads(capsys.readouterr().out)
    assert "measures" not in check
    assert main(["--root", str(root), "check", "--measures", "--format", "json"]) == 0
    out = capsys.readouterr().out
    assert json.loads(out)["measures"] == measures_document(spec)
    document = {**check, "measures": measures_document(spec)}
    assert list(json.loads(out)) == list(document)
    assert out == json.dumps(document, indent=2) + "\n"
    assert main(["--root", str(root), "check"]) == 0
    check = capsys.readouterr().out
    section = check + "\nmeasures:\n" + measures_table(spec) + "\n"
    assert main(["--root", str(root), "check", "--measures"]) == 0
    assert capsys.readouterr().out == section
    assert main(["--root", str(root), "check", "--measures", "--format", "text"]) == 0
    assert capsys.readouterr().out == section
    # a project without records: the error document of every JSON command
    argv = ["--root", str(tmp_path), "check", "--measures", "--format", "json"]
    assert main(argv) == 2
    assert list(json.loads(capsys.readouterr().out)) == ["format", "error"]


def test_babregen_page_serves_the_project_and_needs_no_records(tmp_path, monkeypatch):
    from babregen.ui import page

    served = []
    monkeypatch.setattr(page, "run", lambda root: served.append(root) or 130)
    assert main(["--root", str(tmp_path), "page"]) == 130
    assert served == [tmp_path]


def test_check_says_that_suggestion_files_are_no_longer_read(tmp_path, capsys):
    root = make_sample_repo(tmp_path / "demo")
    assert main(["--root", str(root), "check"]) == 0
    assert "regen/suggestions/" not in capsys.readouterr().out
    (root / "regen" / "suggestions").mkdir()
    (root / "regen" / "suggestions" / "one.toml").write_text("x = 1\n")
    assert main(["--root", str(root), "check"]) == 0
    assert capsys.readouterr().out.count("regen/suggestions/") == 1
