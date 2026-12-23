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
import study_help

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
        "add suggestion",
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
    assert without_a_tree == {"init", "next", "help", "redraft", "trace", "runs"}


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
    for kind in ("architecture", "unit", "decision", "evidence", "suggestion"):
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
        "babregen: no schema of 'run'; the kinds are: architecture, decision, evidence, suggestion, unit\n"
    )
    assert main(["help", "schema"]) == 2  # the kind is missing
    assert (
        "the kinds are: architecture, decision, evidence, suggestion, unit"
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
    for kind in ("architecture", "unit", "decision", "evidence", "suggestion"):
        assert main(["help", "example", kind]) == 0
        assert capsys.readouterr().out == example_text(kind)
    # a wrong kind is an error of the input, no argument error any more
    assert main(["help", "example", "nothing"]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.startswith(
        "babregen: no example of 'nothing'; the kinds are: agents, architecture, "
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
        main(["--root", str(repo), "add", "suggestion", "core.calc", "--scope", "s"])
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
        "next",
        "deletion-test",
        "mutate",
        "score",
        "unit",
        "run",
        "help",
        "add",
        "coding",
        "gate",
        "improve",
        "rescore",
        "report",
        "plan",
        "redraft",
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
        "suggestion",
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


def test_report_links_a_module_to_read_from_the_place_of_the_report(tmp_path):
    root = make_sample_repo(tmp_path / "demo")
    study = root / "regen" / "runs" / "study"
    run = study / "calc-seed1-try1"
    run.mkdir(parents=True)
    (run / "calc-1.py").write_text("x = 1\n")
    (run / "run.toml").write_text(
        'unit = "calc"\nprotocol = "regeneration"\nstatus = "completed"\n'
        "accepted = true\n[generator]\nseed = 1\n"
        '[final]\nattempt = 1\nsha256 = "aa"\n[[attempt]]\nn = 1\n'
    )
    shown = "`regen/runs/study/calc-seed1-try1/calc-1.py`"
    assert main(["--root", str(root), "report", str(study), "--html"]) == 0
    assert f"[{shown}](calc-seed1-try1/calc-1.py)" in (study / "REPORT.md").read_text()
    page = (study / "REPORT.html").read_text()
    assert '<a href="calc-seed1-try1/calc-1.py"><code>regen/runs/study/' in page
    # a report at another place leads to the file through the study directory
    other = root / "regen" / "runs" / "out" / "r.md"
    code = main(
        ["--root", str(root), "report", str(study), "--html", "--out", str(other)]
    )
    assert code == 0
    assert f"[{shown}](../study/calc-seed1-try1/calc-1.py)" in other.read_text()
    href = "../study/calc-seed1-try1/calc-1.py"
    assert f'<a href="{href}">' in other.with_suffix(".html").read_text()
    assert (other.parent / href).is_file()


def test_report_writes_the_report_the_page_and_the_figures_and_reads_only(
    tmp_path, capsys
):
    root = make_sample_repo(tmp_path / "demo")
    study = root / "regen" / "runs" / "study"
    (study / "mutation").mkdir(parents=True)
    (study / "mutation" / "calc.toml").write_text(
        'unit = "samplepkg.core.calc"\nplanted = 2\nkilled = 1\n'
        '[[mutant]]\nid = "M001"\nkilled = true\n'
        '[[mutant]]\nid = "M002"\nkilled = false\n'
    )
    before = sorted(p for p in root.rglob("*") if p.is_file())
    assert main(["--root", str(root), "report", str(study)]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out == [
        f"wrote {study / 'REPORT.md'}",
        "report: 0 runs, 0 deviations, 1 recommendations",
    ]
    first = (study / "REPORT.md").read_bytes()
    survivor = b"[M002](#mut-samplepkg.core.calc-M002)"
    assert b"| samplepkg.core.calc | 2 | 1 | 1 | 50.0% | " + survivor + b" |" in first
    after = sorted(p for p in root.rglob("*") if p.is_file())
    assert after == sorted([*before, study / "REPORT.md"])
    figures = study / "figures"
    figures.mkdir()
    (figures / "runs.svg").write_text("<svg/>")  # a chart of an earlier layout
    (figures / "notes.txt").write_text("kept")
    code = main(
        ["--root", str(root), "report", str(study), "--html", "--figures", str(figures)]
    )
    assert code == 0
    # only the chart of the part that is done, and no chart of an earlier layout
    names = sorted(p.name for p in figures.iterdir())
    assert names == ["mutation.pdf", "mutation.svg", "notes.txt"]
    assert (figures / "mutation.pdf").read_bytes().startswith(b"%PDF-1.4")
    text = (study / "REPORT.md").read_text()
    assert "](figures/mutation.svg)" in text
    assert (
        text.replace(
            "![Mutants of each unit: killed, and surviving by the verdict of the gate.]"
            "(figures/mutation.svg)\n\n",
            "",
        )
        == first.decode()
    )
    # the page shows the chart of the one part that is done
    assert (study / "REPORT.html").read_text().count("<figure>") == 1
    # another place for the report, and figures that do not lie below it
    other = tmp_path / "out" / "r.md"
    code = main(
        ["--root", str(root), "report", str(study), "--out", str(other),
         "--figures", str(figures)]
    )  # fmt: skip
    assert code == 0 and other.read_bytes() == first
    capsys.readouterr()
    assert main(["--root", str(root), "report", str(root / "nope")]) == 2
    assert "is not a directory" in capsys.readouterr().err


def test_building_the_parser_and_a_plain_report_import_no_driver(tmp_path):
    root = make_sample_repo(tmp_path / "demo")
    (root / "regen" / "runs" / "study").mkdir(parents=True)
    code = (
        "import sys\n"
        "from babregen.cli import main\n"
        f"assert main(['--root', {str(root)!r}, 'report', "
        f"{str(root / 'regen' / 'runs' / 'study')!r}]) == 0\n"
        "assert not [m for m in sys.modules if m.startswith('babregen.drivers.')]\n"
        "assert 'babregen.mutation' not in sys.modules\n"
    )
    done = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=False
    )
    assert done.returncode == 0, done.stderr


# --- CLI-9: babregen plan ---------------------------------------------------------------------

PLAN_FILE = """
[plan]
units = ["samplepkg.core.calc"]
seeds = [1, 2]
mutate_timeout = 10
attempts = 3

[[plan.controls]]
name = "calc-positive"
unit = "samplepkg.core.calc"
expected = "accepted"
source = "module"

[[plan.repetitions]]
unit = "samplepkg.core.calc"
seed = 1
"""


def _plan_repo(tmp_path):
    repo = make_sample_repo(tmp_path / "repo")
    plan = tmp_path / "plan.toml"
    plan.write_text(PLAN_FILE, encoding="utf-8")
    return repo, plan


def test_plan_writes_the_three_values_of_a_study_and_says_the_plan_in_words(
    tmp_path, capsys
):
    from babregen import studyplan as config

    repo, plan = _plan_repo(tmp_path)
    code, out, err = run_writer(repo, capsys, "plan")
    assert (code, err) == (0, "")
    assert out.splitlines() == [
        "protocol record: regen-protocol (no such decision record)",
        "study directory: none",
        "plan: none (regen/ui.toml has no table [plan])",
    ]
    assert not (repo / "regen/ui.toml").exists()  # the command without options reads
    args = ("plan", str(plan), "--protocol", "why-add", "--study", "study")
    code, out, err = run_writer(repo, capsys, *args)
    assert (code, err) == (0, "")
    lines = out.splitlines()
    assert lines[:4] == [
        "wrote regen/ui.toml",
        "protocol record: why-add",
        "study directory: regen/runs/study",
        "plan:",
    ]
    wanted = config.load_plan(PLAN_FILE, "p")
    words = "\n".join(config.plan_words(wanted)).splitlines()
    assert lines[4:-1] == [f"  {line}" for line in words]
    assert lines[-1] == (
        "next: compare the plan with the clauses of regen/decisions/why-add.toml, "
        "which stays the authority, and commit regen/ui.toml before the first result "
        "of the study"
    )
    ui = config.load_ui(repo)
    assert (ui.protocol, ui.study, ui.plan) == ("why-add", "study", wanted)
    # the same call again changes nothing and says so
    before = (repo / "regen/ui.toml").read_bytes()
    code, out, _ = run_writer(repo, capsys, *args)
    assert code == 0
    assert out.splitlines()[0] == "regen/ui.toml says this already; it was not written"
    assert (repo / "regen/ui.toml").read_bytes() == before
    # and the command without options now reads the plan back
    code, out, _ = run_writer(repo, capsys, "plan")
    assert out.splitlines() == lines[1:-1]


def test_plan_shows_the_sampling_of_the_generator_when_the_plan_names_it(
    tmp_path, capsys
):
    repo, plan = _plan_repo(tmp_path)
    plan.write_text(
        PLAN_FILE
        + '\n[plan.generator]\ntemplate = "qwen4"\ntemperature = 0.7\ntop_p = 0.8\n'
        "top_k = 20\nscore_timeout = 120\n",
        encoding="utf-8",
    )
    args = ("plan", str(plan), "--study", "study")
    code, out, err = run_writer(repo, capsys, *args)
    assert (code, err) == (0, "")
    assert (
        "  generator: model open, SHA-256 of the model file open, context length open, "
        "template qwen4, reasoning open, temperature 0.7, top-p 0.8, top-k 20, "
        "time limit of a scoring call 120 seconds"
    ) in out.splitlines()
    text = (repo / "regen/ui.toml").read_text(encoding="utf-8")
    assert "top_p = 0.8\n" in text and "score_timeout = 120\n" in text
    code, out, _ = run_writer(repo, capsys, "plan")
    assert "top-k 20" in out
    # a plan without the values does not mention them
    plan.write_text(PLAN_FILE + '\n[plan.generator]\ntemplate = "qwen4"\n')
    code, out, _ = run_writer(repo, capsys, "plan", str(plan))
    assert code == 0
    assert "template qwen4, reasoning open\n" in out + "\n"
    for word in ("temperature", "top-p", "top-k", "scoring call"):
        assert word not in out
    # a value out of range is refused with its key and nothing is written
    plan.write_text(PLAN_FILE + "\n[plan.generator]\ntop_p = 1.5\n")
    before = (repo / "regen/ui.toml").read_bytes()
    code, _, err = run_writer(repo, capsys, "plan", str(plan))
    assert code == 2 and "top_p" in err
    assert (repo / "regen/ui.toml").read_bytes() == before


def test_plan_keeps_what_it_is_not_given_and_writes_what_the_start_page_writes(
    tmp_path, capsys
):
    from babregen import studyplan as config

    repo, plan = _plan_repo(tmp_path)
    config.write_ui(repo, config.UiConfig(protocol="why-add"))
    code, out, _ = run_writer(repo, capsys, "plan", "--study", "study")
    assert code == 0 and out.splitlines()[-1] == (
        "next: commit regen/ui.toml before the first result of the study"
    )
    code, _, _ = run_writer(repo, capsys, "plan", str(plan))
    assert code == 0
    ui = config.load_ui(repo)
    assert ui.protocol == "why-add"
    assert ui.study == "study" and ui.plan == config.load_plan(PLAN_FILE, "p")
    # the file is the text that the interface writes for these values
    assert (repo / "regen/ui.toml").read_text(encoding="utf-8") == config.dump_ui(ui)


def test_plan_refuses_a_ui_toml_of_babregen_0_13_that_still_has_pilots(
    tmp_path, capsys
):
    repo, _ = _plan_repo(tmp_path)
    (repo / "regen").mkdir(exist_ok=True)
    (repo / "regen/ui.toml").write_text('format = 1\npilots = ["samplepkg.core"]\n')
    code, out, err = run_writer(repo, capsys, "plan")
    assert code != 0 and out == ""
    assert "pilots is no longer a key of this file since babregen 0.14" in err
    assert "delete the line" in err


def test_plan_reads_the_plan_from_standard_input_and_previews_with_dry_run(
    tmp_path, capsys, monkeypatch
):
    import io

    from babregen import studyplan as config

    repo, _ = _plan_repo(tmp_path)
    monkeypatch.setattr("sys.stdin", io.StringIO(PLAN_FILE))
    args = ("plan", "-", "--protocol", "why-add", "--study", "study", "--dry-run")
    code, out, err = run_writer(repo, capsys, *args)
    assert (code, err) == (0, "")
    assert not (repo / "regen/ui.toml").exists()
    wanted = config.UiConfig(
        protocol="why-add",
        study="study",
        plan=config.load_plan(PLAN_FILE, "standard input"),
    )
    assert out == config.dump_ui(wanted)


@pytest.mark.parametrize(
    ("args", "said"),
    [
        (("plan", "PLAN"), "a plan needs the study directory: give --study NAME"),
        (
            ("plan", "PLAN", "--study", "study", "--protocol", "why-ad"),
            (
                "--protocol: regen/decisions/why-ad.toml does not exist; write the record "
                "first (babregen add decision); a similar name exists: 'why-add'"
            ),
        ),
        (("plan", "--study", "gate"), "is not the name of a study directory"),
        (("plan", "nope.toml", "--study", "study"), "cannot read nope.toml"),
        (("plan", "ODD", "--study", "study"), "unknown key plan.'trys'"),
        (
            ("plan", "UNIT", "--study", "study"),
            (
                "the plan names the unit 'samplepkg.core.clac', which has no unit record; "
                "a similar name exists: 'samplepkg.core.calc'"
            ),
        ),
        (("plan", "--dry-run"), "--dry-run needs a plan file, --protocol or --study"),
    ],
)
def test_a_refusal_of_plan_exits_2_and_writes_nothing(tmp_path, capsys, args, said):
    repo, plan = _plan_repo(tmp_path)
    odd = tmp_path / "odd.toml"
    odd.write_text(PLAN_FILE.replace("attempts = 3", "trys = 3"), encoding="utf-8")
    unit = tmp_path / "unit.toml"
    unit.write_text(PLAN_FILE.replace("core.calc", "core.clac"), encoding="utf-8")
    files = {"PLAN": str(plan), "ODD": str(odd), "UNIT": str(unit)}
    code, out, err = run_writer(repo, capsys, *(files.get(a, a) for a in args))
    assert code == 2 and out == ""
    assert err.startswith("babregen: ") and said in err
    assert not (repo / "regen/ui.toml").exists()


# --- CLI-10: the gate and the coding of a study start after its machine part ------------


def _proposer(tmp_path_factory) -> tuple[str, ...]:
    """The words after `--` of `gate prepare`: the proposer of the gate tests."""
    import sys

    from gate_project import PROPOSER

    script = tmp_path_factory.mktemp("proposer") / "propose.py"
    script.write_text(PROPOSER, encoding="utf-8")
    return ("--", sys.executable, str(script), "{pass}", "{dir}", "gap")


def _coder(tmp_path_factory) -> tuple[str, ...]:
    """The words after `--` of `coding prepare`: the proposer of the coding tests."""
    import sys

    from coding_project import PROPOSER

    folder = tmp_path_factory.mktemp("coder")
    (folder / "propose.py").write_text(PROPOSER, encoding="utf-8")
    plan = {"honest": {}, "omit": [], "place": {}, "fail": []}
    (folder / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
    script, plan_file = str(folder / "propose.py"), str(folder / "plan.json")
    return ("--", sys.executable, script, "{pass}", "{dir}", plan_file)


def test_gate_prepare_and_coding_prepare_refuse_while_the_machine_part_is_not_committed(
    sub, capsys, monkeypatch, tmp_path_factory
):
    proposer, coder = _proposer(tmp_path_factory), _coder(tmp_path_factory)
    monkeypatch.chdir(sub)  # the commands are typed in the project root
    from conftest import git
    from study_help import STUDY

    from babregen.commands._study import MACHINE_COMMIT

    report, rejected = study_help.closed_machine_part(sub, commit=False)
    changed = sorted(
        path.relative_to(sub).as_posix()
        for path in (sub / STUDY).rglob("*")
        if path.is_file()
    )
    for what, argv in (
        ("gate", ("gate", "prepare", f"{STUDY}/gate", report, *proposer)),
        ("coding", ("coding", "prepare", f"{STUDY}/coding", rejected, *coder)),
        ("coding", ("coding", "prepare", f"{STUDY}/practice/coding", rejected, *coder)),
    ):
        code, out, err = run_main(sub, capsys, *argv)
        assert (code, out) == (2, ""), (argv, out, err)
        assert err.startswith(f"babregen: {argv[2]} lies in the study {STUDY}, whose ")
        assert "machine part is not committed" in err
        assert (
            f"{len(changed)} files are new or changed, the first is {changed[0]}" in err
        )
        assert f"The {what} commits only its own files" in err
        assert f'`git add {STUDY} && git commit -m "{MACHINE_COMMIT}"`' in err
        assert err.endswith("Nothing was written.\n")
        assert not (sub / argv[2]).exists()
    # the command of the message is what opens the way
    git(sub, "add", STUDY)
    git(sub, "commit", "-q", "-m", MACHINE_COMMIT)
    code, out, err = run_main(
        sub, capsys, "gate", "prepare", f"{STUDY}/gate", report, *proposer
    )
    assert (code, err) == (0, ""), (out, err)
    assert out.startswith("sealed: 1 question for 2 survivors"), out
    code, out, err = run_main(
        sub, capsys, "coding", "prepare", f"{STUDY}/coding", rejected, *coder
    )
    assert (code, err) == (0, "") and out.startswith("sealed: 1 run in 1 item"), out


def test_gate_prepare_and_coding_prepare_refuse_before_the_runs_are_reproduced(
    sub, capsys, monkeypatch
):
    monkeypatch.chdir(sub)
    import shutil

    from study_help import STUDY

    report, rejected = study_help.closed_machine_part(sub, commit=True)
    shutil.rmtree(sub / STUDY / "rescore" / "core.calc-seed2-try1")
    for what, argv in (
        ("gate", ("gate", "prepare", f"{STUDY}/gate", report, "--", "true")),
        ("coding", ("coding", "prepare", f"{STUDY}/coding", rejected, "--", "true")),
    ):
        code, out, err = run_main(sub, capsys, *argv)
        assert (code, out) == (2, ""), (argv, out, err)
        assert f"the {what} of a study starts after its machine part" in err
        assert "The runs of the study are not all reproduced" in err
        assert f"`babregen rescore {STUDY} --out {STUDY}/rescore`" in err
        assert not (sub / argv[2]).exists()


def test_the_order_of_a_study_is_asked_only_inside_the_study_directory(
    sub, capsys, monkeypatch, tmp_path_factory
):
    proposer, coder = _proposer(tmp_path_factory), _coder(tmp_path_factory)
    monkeypatch.chdir(sub)
    from study_help import STUDY

    from babregen import studyplan as config

    report, rejected = study_help.closed_machine_part(sub, commit=False)
    # a review directory beside the study: no rule of the study holds for it
    code, out, err = run_main(
        sub, capsys, "gate", "prepare", "regen/runs/gate-x", report, *proposer
    )
    assert (code, err) == (0, "") and out.startswith("sealed: "), (out, err)
    code, out, err = run_main(
        sub, capsys, "coding", "prepare", "regen/runs/coding-x", rejected, *coder
    )
    assert (code, err) == (0, ""), (out, err)
    # a project without a study: the same directory is opened
    config.write_ui(sub, config.UiConfig())
    code, out, err = run_main(
        sub, capsys, "gate", "prepare", f"{STUDY}/gate", report, *proposer
    )
    assert (code, err) == (0, "") and out.startswith("sealed: "), (out, err)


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


# --- CLI-12: measures and report print one document -------------------------------------------


def _small_study(tmp_path: Path) -> tuple[Path, Path]:
    root = make_sample_repo(tmp_path / "demo")
    study = root / "regen" / "runs" / "study"
    (study / "mutation").mkdir(parents=True)
    (study / "mutation" / "calc.toml").write_text(
        'unit = "samplepkg.core.calc"\nplanted = 2\nkilled = 1\n'
        '[[mutant]]\nid = "M001"\nkilled = true\n'
        '[[mutant]]\nid = "M002"\nkilled = false\n'
    )
    return root, study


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


def test_report_with_format_json_prints_the_document_and_writes_no_file(
    tmp_path, capsys
):
    from babregen import load_spec
    from babregen.study import read_study, report_document

    root, study = _small_study(tmp_path)
    before = sorted(p for p in root.rglob("*") if p.is_file())
    capsys.readouterr()
    assert main(["--root", str(root), "report", str(study), "--format", "json"]) == 0
    out = capsys.readouterr().out
    document = json.loads(out)
    assert document == report_document(read_study(load_spec(root), study))
    assert out == json.dumps(document, indent=2) + "\n"
    assert sorted(p for p in root.rglob("*") if p.is_file()) == before


@pytest.mark.parametrize(
    "option",
    [
        ["--out", "r.md"],
        ["--html"],
        ["--figures", "figs"],
        ["--summary-model", "local/m"],
    ],
)
def test_report_with_format_json_refuses_every_option_that_writes_or_asks_a_model(
    tmp_path, capsys, option
):
    root, study = _small_study(tmp_path)
    before = sorted(p for p in tmp_path.rglob("*"))
    code = main(
        ["--root", str(root), "report", str(study), "--format", "json", *option]
    )
    assert code == 2
    out = capsys.readouterr().out
    message = json.loads(out)["error"]["message"]
    assert "--format json" in message and option[0] in message
    assert sorted(p for p in tmp_path.rglob("*")) == before  # nothing was written
    # the same options are fine for the text format: the refusal is of the combination
    assert main(["--root", str(root), "report", str(study), "--format", "text"]) == 0


def test_report_with_format_json_names_every_refused_option(tmp_path, capsys):
    root, study = _small_study(tmp_path)
    args = ["--out", "r.md", "--html", "--figures", "f"]
    assert (
        main(["--root", str(root), "report", str(study), "--format", "json", *args])
        == 2
    )
    message = json.loads(capsys.readouterr().out)["error"]["message"]
    assert "--out, --html, --figures" in message


def test_gate_report_with_format_json_prints_the_document_at_every_stage(
    tmp_path, capsys
):
    from gate_project import Flow

    from babregen.review import results

    flow = Flow(tmp_path)
    argv = ["--root", str(flow.root), "gate", "report", str(flow.dir)]
    assert main([*argv, "--format", "json"]) == 0
    out = capsys.readouterr().out
    assert json.loads(out) == results.gate_document(flow.root, flow.dir)
    assert out.startswith('{\n  "directory"')  # an indent of 2
    assert main(argv) == 2  # the text format needs a started gate
    capsys.readouterr()
    flow.complete()
    assert main([*argv, "--format", "json"]) == 0
    document = json.loads(capsys.readouterr().out)
    assert document == results.gate_document(flow.root, flow.dir)
    assert document["missing"] == [] and len(document["rows"]) == 3
    assert main([*argv, "--format", "text"]) == 0
    assert capsys.readouterr().out.startswith("gate regen/runs/")


def test_coding_report_with_format_json_prints_the_document_of_a_coding_that_was_not_started(
    tmp_path, capsys
):
    from coding_project import DIR, make_project

    from babregen.review import results

    root = make_project(tmp_path)
    argv = ["--root", str(root), "coding", "report", str(root / DIR)]
    assert main(argv) == 2
    capsys.readouterr()
    assert main([*argv, "--format", "json"]) == 0
    document = json.loads(capsys.readouterr().out)
    assert document == results.coding_document(root, root / DIR)
    assert document["exists"] is False
    assert document["missing"] == list(results.CODING_RESULTS)
