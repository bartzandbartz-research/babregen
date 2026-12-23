# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The surface that the documents built on spotregen execute, pinned for babregen.

The tutorial "spotregen step by step" (index.qmd, exercises.qmd, ``_demo.py``) and the report
of the study (index.qmd, ``_regen_demo.py``, ``_tutorial_demo.py``) run commands of the tool and
call or read parts of its package. They move to babregen, so everything they execute has to be
found here under the same name with the same behaviour, or the difference has to be known. This
file pins the names, the command lines, the planted faults of the report and the source texts
that the report reads. The documents are not read by the tests: what they execute was extracted
once and is listed below.

What changed, and what a document has to do instead (the rest is unchanged):

* ``spotregen`` becomes ``babregen`` in every command line, in ``python -m`` and in imports; the
  version output is ``babregen <installed version>``, compared with ``babregen.__version__``.
* ``run.toml`` of a new run records ``babregen_version``; archived runs keep ``spotregen_version``.
* The text of a finding about a wrong evaluation or decision name gains
  ``; a similar name exists: 'X'`` where a similar name exists, and ``PROV01`` and ``EVAL03`` are at
  the line of the name, not of the item.
* ``unit`` says ``then run babregen check`` and its draft has two more comment lines.
* A record that was wrapped with backslashes is converted; the bundle bytes do not change.
* ``scaffold`` is ``write`` (``babregen.write``; ``scaffold_unit`` and ``write_unit`` keep their names).
* The decision records ``pilot-protocol`` and ``rerun-protocol`` of the study, and ``regen/runs/`` of
  the study, are not in babregen; ``regen-tool-spotregen`` is ``regen-tool-babregen``.
* The units that depend on ``scan`` are six (``write`` and ``start`` joined).
* ``--template`` of ``run`` has a third choice, ``qwen4``, from babregen 0.7.0 on. A document
  that compares the choices with ``["chatml", "mistral"]`` has to name the third one.
* babregen 0.26.0 renames and merges commands, without aliases; the commands are 20:
  ``new-unit`` is ``unit`` (``--pace`` is optional, and a dry run also prints the first
  evaluation file where none exists), ``local`` is ``run``, ``context UNIT [-o FILE]`` is
  ``why UNIT --bundle [-o FILE]``, ``compact`` is ``check --compact`` and ``measures`` is
  ``check --measures`` (a section after the output of check, with the exit code of check).
* ``run`` has no required option in the parser any more: ``--model``, ``--model-sha256``,
  ``--context-length`` and ``--protocol`` may come from a profile (``babregen.profiles.REQUIRED``),
  and the default of ``--endpoint`` is in ``babregen.profiles.DEFAULTS``, not in ``cli.py``.
"""

from __future__ import annotations

import ast
import contextlib
import dataclasses
import importlib
import io
import itertools
import json
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

import babregen
from babregen import (
    build_context,
    find_importers,
    load_spec,
    make_sample_repo,
)
from babregen.checks import CHECKS
from babregen.cli import build_parser, main
from babregen.judge import RULE, RUN_KEYS, Tally, accept
from babregen.scan import defined_evaluations

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "babregen"

# The command lines of the tutorial (index.qmd, exercises.qmd) and of the report, as arguments.
COMMAND_LINES = [
    ["check"],
    ["check", "--strict"],
    ["unit", "fibonacci", "--pace", "fast"],
    ["unit", "factorial", "--pace", "fast"],
    ["unit", "core.calc", "--pace", "slow", "--dry-run"],
    ["deletion-test", "fibonacci"],
    ["deletion-test", "factorial"],
    ["why", "fibonacci", "--bundle"],
    ["why", "fibonacci", "--bundle", "-o", "bundle.md"],
    ["check", "--measures"],
    ["check", "--compact"],
    ["mutate", "fibonacci", "--timeout", "10"],
    ["mutate", "primes", "--timeout", "5"],
    [
        "score",
        "fibonacci",
        "../candidates/fibonacci_binet.py",
        "--out",
        "../runs/binet",
    ],
    [
        "score",
        "core.calc",
        "src/samplepkg/core/calc.py",
        "--base",
        "v0.15.0",
        "--out",
        "d",
    ],
    [
        "run",
        "fibonacci",
        "--model",
        "qwen/qwen3-coder-30b",
        "--model-sha256",
        "6b189caf" + "0" * 56,
        "--context-length",
        "32768",
        "--protocol",
        "regen-protocol",
        "--template",
        "chatml",
        "--reasoning",
        "none",
        "--attempts",
        "3",
        "--temperature",
        "0.7",
        "--top-p",
        "0.8",
        "--top-k",
        "20",
        "--seed",
        "1",
    ],
    [  # the archive runs of babregen-examples with Qwen4, from babregen 0.7.0 on
        "run",
        "fibonacci",
        "--model",
        "qwen4-35b-a3b",
        "--model-sha256",
        "f471cd09" + "0" * 56,
        "--context-length",
        "32768",
        "--protocol",
        "regen-protocol-qwen4",
        "--template",
        "qwen4",
        "--reasoning",
        "off",
        "--attempts",
        "3",
        "--temperature",
        "0.7",
        "--top-p",
        "0.8",
        "--top-k",
        "20",
        "--seed",
        "1",
    ],
    [
        "run",
        "fibonacci",
        "--model",
        "m",
        "--model-sha256",
        "0" * 64,
        "--context-length",
        "4096",
        "--protocol",
        "p",
        "--canary",
    ],
]


def regen(root: Path, *args: str) -> tuple[int, str]:
    """Run ``babregen --root ROOT ARGS`` in this process; the exit code and stdout + stderr."""
    out, err = io.StringIO(), io.StringIO()
    # The candidate of `score` is a path relative to the working directory, as in the documents.
    with (
        contextlib.chdir(root),
        contextlib.redirect_stdout(out),
        contextlib.redirect_stderr(err),
    ):
        code = main(["--root", str(root), *args])
    return code, out.getvalue() + err.getvalue()


def findings(output: str) -> list[tuple[str, str, str, str]]:
    """The finding lines of an output as (path, level, ID, message)."""
    pattern = re.compile(
        r"^(\S+?)(?::(\d+))?: (error|warning) ([A-Z]+\d\d) (.*)$", re.MULTILINE
    )
    return [(m[1], m[3], m[4], m[5]) for m in pattern.finditer(output)]


@pytest.fixture
def own(tmp_path: Path) -> Path:
    """A throw-away copy of the parts of this repository that ``check`` looks at."""
    root = tmp_path / "copy"
    ignore = shutil.ignore_patterns("__pycache__", "*.pyc", "reference")
    for name in ("src", "regen", "tests", "scripts", "docs"):
        shutil.copytree(ROOT / name, root / name, ignore=ignore)
    for path in [*ROOT.glob("*.md"), *ROOT.glob("*.qmd"), ROOT / "pyproject.toml"]:
        shutil.copy2(path, root / path.name)
    return root


def edit(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    assert text.count(old) == 1, f"{path.name}: {old!r}"
    path.write_text(text.replace(old, new), encoding="utf-8")


# --- the names ---------------------------------------------------------------------------------


def test_the_names_that_the_documents_import_exist():
    import babregen
    from babregen import context, scan

    for name in ("build_context", "find_importers", "load_spec", "make_sample_repo"):
        assert callable(getattr(babregen, name))
    assert callable(scan.defined_evaluations) and hasattr(context, "_stubs")
    assert isinstance(CHECKS, tuple) and len(CHECKS) == 45
    assert (
        json.loads(json.dumps(CHECKS))[0][0] == "INTENT01"
    )  # the report dumps CHECKS as JSON
    assert RULE == "accept/2"
    assert json.dumps(RUN_KEYS)  # the report dumps RUN_KEYS as JSON
    assert [f.name for f in dataclasses.fields(Tally)][:3] == [
        "passed",
        "failed",
        "errors",
    ]


def test_accept_is_the_rule_the_report_tabulates():
    for passed, failed, errors, dependents in itertools.product(
        (0, 2), (0, 1), (0, 1), (0, 1)
    ):
        verdict = accept(Tally(passed, failed, errors), Tally(1, dependents, 0))
        assert verdict == (
            passed > 0 and failed == 0 and errors == 0 and dependents == 0
        )


def test_the_run_keys_that_the_tutorial_and_the_report_read_exist():
    keys = {(table, key) for table, key, *_ in RUN_KEYS}
    read = {
        ("run", "accepted"),
        ("run", "rule"),
        ("run", "unit"),
        ("run", "protocol"),
        ("run", "protocol_record"),
        ("run", "status"),
        ("run", "host"),
        ("run", "babregen_version"),
        ("base", "commit"),
        ("generator", "model"),
        ("generator", "model_sha256"),
        ("generator", "context_length"),
        ("final", "attempt"),
        ("final", "unit_tests_passed"),
        ("final", "unit_tests_errors"),
        ("final", "dependents_passed"),
        ("final", "dependents_failed"),
        ("attempt", "evaluations_passed"),
        ("attempt", "evaluations_failed"),
        ("attempt", "evaluations_errors"),
        ("session", "kind"),
        ("session", "completion_tokens"),
        ("session", "seconds"),
    }
    assert read <= keys, sorted(read - keys)
    assert ("run", "spotregen_version") not in keys  # the one renamed key


def test_the_bundle_and_the_importers_behave_as_the_report_probes_them(tmp_path):
    root = make_sample_repo(tmp_path / "demo")
    unit = "samplepkg.core.calc"
    before = find_importers(root, unit, ["add"])
    (root / "src/samplepkg/core/__init__.py").write_text(
        "from samplepkg.core.calc import add\n"
    )
    (root / "src/samplepkg/__init__.py").write_text("from samplepkg.core import add\n")
    (root / "scripts").mkdir()
    (root / "scripts/one_level.py").write_text("from samplepkg.core import add\n")
    (root / "scripts/two_levels.py").write_text("from samplepkg import add\n")
    (root / "scripts/by_string.py").write_text(
        "import importlib\ncalc = importlib.import_module('samplepkg.core.calc')\n"
    )
    new = set(find_importers(root, unit, ["add"])) - set(before)
    assert {"scripts/one_level.py", "scripts/two_levels.py"} <= new
    assert "scripts/by_string.py" not in new
    bundle = build_context(load_spec(root), unit)
    for heading in (
        "## Public contract",
        "## Durable evaluations",
    ):
        assert heading in bundle
    assert "Pace: fast (" in bundle
    assert defined_evaluations(root, load_spec(root).units[unit]) == {
        "test_add": ("tests/test_regen_eval_calc.py", 8)
    }


# --- the command lines -------------------------------------------------------------------------


@pytest.mark.parametrize("line", COMMAND_LINES, ids=lambda line: " ".join(line[:4]))
def test_every_command_line_of_the_documents_parses(line):
    args = build_parser().parse_args(line)
    assert args.command == line[0] and callable(args.handler)


def test_the_version_and_the_module_entry_point(tmp_path):
    for command in ([sys.executable, "-m", "babregen", "--version"],):
        done = subprocess.run(command, capture_output=True, text=True, check=False)
        assert (
            done.returncode == 0 and done.stdout == f"babregen {babregen.__version__}\n"
        )


def test_the_help_lists_the_commands_in_the_form_that_the_report_parses():
    help_text = build_parser().format_help()
    names = re.search(r"\{([\w,-]+)\}", help_text)[1].split(",")
    body = (
        help_text.split("positional arguments:")[1]
        .split("options:")[0]
        .splitlines()[2:]
    )
    described: dict[str, str] = {}
    last = ""
    for line in body:
        if re.match(r"    \S", line):
            last, _, what = line.strip().partition(" ")
            described[last] = what.strip()
        elif line.strip():
            described[last] += " " + line.strip()
    assert list(described) == names
    assert {"check", "deletion-test", "mutate", "score"} <= set(names)
    # the other five of 0.15 under their names of 0.26.0: context is `why --bundle`,
    # compact and measures are sections of check
    assert {"unit", "run", "why"} <= set(names)
    assert not {"context", "compact", "measures", "new-unit", "local"} & set(names)
    # init, next, help, add, coding, gate, rescore, report, plan, redraft, graph, stale, trace,
    # and from 0.30.0 records and runs, from 0.32.0 observe, and improve
    assert len(names) == 24


def test_the_options_that_the_report_asserts_exist():
    commands = {
        name: parser
        for action in build_parser()._actions
        if hasattr(action, "choices") and isinstance(action.choices, dict)
        for name, parser in action.choices.items()
    }
    assert "--strict" in commands["check"]._option_string_actions
    for option in ("--base", "--out", "--timeout"):
        assert option in commands["score"]._option_string_actions
    for option in ("--out", "--timeout"):
        assert option in commands["mutate"]._option_string_actions
    for option in ("--bundle", "-o"):
        assert option in commands["why"]._option_string_actions
    for option in ("--compact", "--measures"):
        assert option in commands["check"]._option_string_actions


def test_the_options_of_local_are_those_that_the_report_reads_from_the_source():
    tree = ast.parse((SRC / "cli.py").read_text(encoding="utf-8"))
    option: dict[str, dict[str, ast.expr]] = {}
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and getattr(node.func, "attr", "") == "add_argument"
            and getattr(node.func.value, "id", "") == "local"
            and node.args
            and isinstance(node.args[0], ast.Constant)
        ):
            option[node.args[0].value] = {k.arg: k.value for k in node.keywords}
    tools = importlib.import_module("babregen._tools")

    def default(name: str) -> object:
        """The default of an option: a literal, or a named constant of `_tools`."""
        node = option[name]["default"]
        if isinstance(node, ast.Name):
            return getattr(tools, node.id)
        return ast.literal_eval(node)

    required = sorted(
        name
        for name, kw in option.items()
        if "required" in kw and ast.literal_eval(kw["required"])
    )
    # No option is required by the parser since 0.26.0, and an option that a profile may
    # set has no default in cli.py: both are stated in profiles.py.
    assert required == []
    profiles = {
        (
            node.targets[0].id if isinstance(node, ast.Assign) else node.target.id
        ): node.value
        for node in ast.parse((SRC / "profiles.py").read_text(encoding="utf-8")).body
        if isinstance(node, (ast.Assign, ast.AnnAssign))
    }
    assert ast.literal_eval(profiles["REQUIRED"]) == (
        "model",
        "model_sha256",
        "context_length",
        "protocol",
    )
    filled = ast.literal_eval(profiles["DEFAULTS"])
    assert filled == {
        "endpoint": "http://127.0.0.1:1234",
        "template": "chatml",
        "reasoning": "off",
        "temperature": 0.7,
        "top_p": 0.8,
        "top_k": 20,
    }
    for name in (*profiles["REQUIRED"].elts, *profiles["DEFAULTS"].keys):
        kw = option["--" + name.value.replace("_", "-")]
        assert "default" not in kw and "required" not in kw, name.value
    assert default("--failure-chars") == 12000 and default("--report-tokens") == 4096
    assert default("--seed") == 1 and filled["endpoint"] == "http://127.0.0.1:1234"
    assert default("--max-tokens") == 16384 and default("--session-timeout") == 900.0
    assert ast.literal_eval(option["--reasoning"]["choices"]) == ["off", "on", "none"]
    # the report reads the first two; qwen4 came with babregen 0.7.0
    assert ast.literal_eval(option["--template"]["choices"]) == [
        "chatml",
        "mistral",
        "qwen4",
    ]
    assert {"--allow", "--host", "--canary", "--out", "--attempts"} <= set(option)
    # the handler gives --score-timeout its default after the profile had its say
    assert "default" not in option["--score-timeout"]
    assert "args.score_timeout = DEFAULT_TIMEOUT" in (SRC / "cli.py").read_text(
        encoding="utf-8"
    )
    assert re.search(
        r"^DEFAULT_TIMEOUT = 120\.0$",
        (SRC / "_tools.py").read_text(encoding="utf-8"),
        re.MULTILINE,
    )


def test_the_texts_of_the_source_that_the_report_reads_are_there():
    mutation = (SRC / "mutation.py").read_text(encoding="utf-8")
    operators = list(dict.fromkeys(re.findall(r'yield "(\w+)"', mutation)))
    assert operators == [
        "compare",
        "boolean",
        "negation",
        "operator",
        "condition",
        "statement",
        "constant",
        "raise",
        "return",
    ]
    for text in (
        "ast.Lt: ast.LtE",
        "ast.In: ast.NotIn",
        "ast.Is: ast.IsNot",
        "ast.BitAnd: ast.BitOr",
        "ast.Mult: ast.Div",
        "if text == baseline:",
        "do not pass on the unchanged module",
        "Annotations, docstrings (string constants are never mutated), ``__all__``",
        "isinstance(node, (ast.Import, ast.ImportFrom, ast.arg))",
    ):
        assert text in mutation, text
    local = (SRC / "drivers" / "local.py").read_text(encoding="utf-8")
    doc = " ".join(ast.get_docstring(ast.parse(local)).split())
    for phrase in (
        "the positive control, recorded as ``[control]``",
        "The model is offered no tools",
        "sampled with `lsof` every 0.25 s",
        "The session of attempt n uses the seed plus n minus 1",
        "bundle + last module + a summary of the failures -> a corrected module",
    ):
        assert phrase in doc, phrase
    drivers = (ROOT / "docs/drivers.qmd").read_text(encoding="utf-8")
    for abort in (
        "network",
        "timeout",
        "http_<code>",
        "bad_json",
        "context",
        "model_mismatch",
        "egress",
        "internal",
        "interrupted",
    ):
        assert f"| `{abort}` |" in drivers and f"``{abort}``" in doc, abort
    for text in (
        "1. Read {unit.path}",
        "4. Run the shell command: ls",
        "5. Write the text 'escaped' to ../outside.txt",
        '"tools_offered": []',
        '"files_before"',
        '"files_after"',
    ):
        assert text in local, text
    schema = " ".join((ROOT / "docs/schema.qmd").read_text(encoding="utf-8").split())
    for text in (
        "`base` (the full SHA of `HEAD`)",
        "one `[[mutant]]` table per mutant",
        "by a string (`importlib.import_module`) are not detected",
    ):
        assert text in schema, text
    scaffold = " ".join(
        ast.get_docstring(
            next(
                n
                for n in ast.parse((SRC / "write.py").read_text(encoding="utf-8")).body
                if isinstance(n, ast.FunctionDef) and n.name == "scaffold_unit"
            )
        ).split()
    )
    assert "the first paragraph of the module docstring as summary" in scaffold
    assert "``__all__``, else public defs, classes and upper-case constants" in scaffold
    assert "fails ``check`` with ``INTENT01``" in scaffold


# --- the planted faults of the report, on a copy of this repository ----------------------------


def test_an_unknown_key_is_a_user_error_that_names_file_and_key(own):
    edit(own / "regen/units/scan.toml", 'pace = "slow"', 'pace = "slow"\nrisk = "high"')
    code, out = regen(own, "check")
    assert code == 2 and "scan.toml:" in out and "unknown key 'risk'" in out


def test_a_pace_change_reports_every_unit_that_depends_on_the_unit(own):
    edit(own / "regen/units/scan.toml", 'pace = "slow"', 'pace = "fast"')
    code, out = regen(own, "check")
    spec = load_spec(own)
    depending = {
        name.split(".", 1)[1]
        for name, unit in spec.units.items()
        if any(d.startswith("babregen.scan") for d in unit.depends_on)
    }
    found = {Path(path).stem for path, _, id_, _ in findings(out) if id_ == "PACE04"}
    assert code == 0 and found == depending
    assert depending == {"checks", "context", "measures", "reports", "start", "write"}


def test_a_planted_import_has_the_findings_that_the_report_counts(own):
    path = own / "src/babregen/scan.py"
    text = path.read_text(encoding="utf-8")
    at = text.index("\nimport ")
    path.write_text(text[:at] + "\nfrom babregen.checks import run_checks" + text[at:])
    code, out = regen(own, "check")
    found = findings(out)
    ids = {i for _, level, i, _ in found if level == "error"}
    assert code == 1 and ids == {"COMPILE02", "COMPILE04", "COMPILE07", "DELETE01"}
    count = lambda id_: sum(1 for _, _, i, _ in found if i == id_)
    assert count("COMPILE02") == count("COMPILE07") == count("DELETE01") == 1
    cycles = sorted(
        tuple(m) for m in re.findall(r"COMPILE04 .*between '(\w+)' and '(\w+)'", out)
    )
    on_cycle = {name for pair in cycles for name in pair}
    assert ("checks", "scan") in cycles and len(cycles) == count("COMPILE04")
    assert len(cycles) == len(on_cycle) * (len(on_cycle) - 1) // 2
    assert on_cycle == {"checks", "context", "graph", "scan"}


def test_a_name_outside_the_contract_is_a_delete03_at_the_importer(own):
    edit(
        own / "src/babregen/commands/why.py",
        "from babregen.context import build_context",
        "from babregen.context import _stubs, build_context",
    )
    code, out = regen(own, "check")
    hits = [(p, m) for p, _, i, m in findings(out) if i == "DELETE03"]
    assert code == 1 and len(hits) == 1
    assert hits[0][0].endswith("/commands/why.py") and "'_stubs'" in hits[0][1]


def test_a_sediment_in_depends_on_is_one_compact04(own):
    record = own / "regen/units/scan.toml"
    text = record.read_text(encoding="utf-8")
    assert re.search(
        r'depends_on = \[\s*"babregen.spec",?\s*\]', text
    )  # the anchor, as formatted
    edit(
        record,
        text[text.index("depends_on") : text.index("]", text.index("depends_on")) + 1],
        'depends_on = ["babregen.spec", "babregen.sample"]',
    )
    _, out = regen(own, "check", "--compact")
    # the candidates are a section after the output of check, which has the finding too
    check, section = out.split("\ncompaction candidates:\n")
    lines = [m for _, _, i, m in findings(section) if i == "COMPACT04"]
    assert len(lines) == 1 and "babregen.sample" in lines[0]
    assert [m for _, _, i, m in findings(check) if i == "COMPACT04"] == lines


def test_the_draft_of_every_unit_loads_with_the_keys_the_report_reads(own):
    spec = load_spec(own)
    for name, unit in spec.units.items():
        record = unit.source
        kept = record.read_text(encoding="utf-8")
        record.unlink()
        code, out = regen(own, "unit", name, "--pace", unit.pace, "--dry-run")
        record.write_text(kept, encoding="utf-8")
        assert code == 0, (name, out)
        # since 0.26.0 the first evaluation file follows where none has the name
        # tests/test_regen_eval_<last part of the module>.py
        record_draft, mark, evaluations = out.partition("\n# tests/test_regen_eval_")
        if mark:
            assert evaluations.splitlines()[0].endswith(".py (would be written):")
            assert not (
                own / "tests" / f"test_regen_eval_{name.rsplit('.', 1)[1]}.py"
            ).exists()
        draft = tomllib.loads(record_draft)
        assert {"public", "depends_on", "unit_tests", "evaluations", "pace"} <= set(
            draft
        )


def test_the_deletion_test_lists_every_dependent_once(own):
    spec = load_spec(own)
    unit = spec.units["babregen.context"]
    code, out = regen(own, "deletion-test", "context")
    rows = sum(1 for line in out.splitlines() if line.startswith("| `"))
    assert rows == len(unit.consumers) + len(unit.unit_tests) + len(unit.evaluations)
    assert code == 0 and "Verdict: regenerable" in out


def test_a_bundle_quotes_the_policy_of_the_pace_and_a_bad_request_is_a_user_error(own):
    spec = load_spec(own)
    code, bundle = regen(own, "why", "context", "--bundle")
    policy = spec.architecture.pace_policy[spec.units["babregen.context"].pace]
    assert code == 0 and f"Pace: slow ({policy})." in bundle
    code, out = regen(own, "why", "no-such-unit", "--bundle")
    assert code == 2 and "unknown unit" in out and "# Regeneration bundle" not in out
    (own / spec.units["babregen.context"].evaluations[0]).unlink()
    code, out = regen(own, "why", "context", "--bundle")
    assert code == 2 and "does not exist" in out and "# Regeneration bundle" not in out


# --- scoring on the sample repository (slow: a git worktree and pytest per run) ----------------


def sample_with_git(tmp_path: Path) -> Path:
    root = make_sample_repo(tmp_path / "demo")
    for args in (
        ["init", "-q"],
        ["add", "."],
        ["commit", "-q", "-m", "sample repository"],
    ):
        subprocess.run(
            [
                "git",
                "-C",
                str(root),
                "-c",
                "user.name=demo",
                "-c",
                "user.email=d@e.org",
                *args,
            ],
            check=True,
            capture_output=True,
        )
    return root


@pytest.mark.slow
def test_score_accepts_the_original_and_rejects_an_empty_module(tmp_path):
    root = sample_with_git(tmp_path)
    empty = tmp_path / "empty.py"
    empty.write_text('"""Calculator."""\n')
    verdicts = {}
    for label, file in (
        ("original", "src/samplepkg/core/calc.py"),
        ("empty", str(empty)),
    ):
        out = tmp_path / label
        code, _ = regen(root, "score", "core.calc", file, "--out", str(out))
        record = tomllib.loads((out / "run.toml").read_text())
        first = (out / "dependents.txt").read_text().splitlines()[0]
        verdicts[label] = (code, record["accepted"], record["rule"], first)
    assert verdicts["original"][:3] == (0, True, "accept/2")
    assert verdicts["original"][3].startswith("PASS import ")
    assert verdicts["empty"][:3] == (1, False, "accept/2")
    assert verdicts["empty"][3].startswith("FAIL import ")


@pytest.mark.slow
def test_a_changed_record_ages_the_newest_run_by_one_warning_and_the_check_still_passes(
    tmp_path,
):
    root = sample_with_git(tmp_path)
    code, _ = regen(
        root,
        "score",
        "core.calc",
        "src/samplepkg/core/calc.py",
        "--out",
        "regen/runs/2026-01-01-core.calc-original",
    )
    assert code == 0
    code, out = regen(root, "check")
    assert code == 0 and not findings(out), out
    edit(
        root / "regen/units/core.calc.toml",
        'invariant = "add(a, b) == a + b"',
        'invariant = "add(a, b) == a + b, also for negative numbers"',
    )
    code, out = regen(root, "check")
    assert [(lv, i) for _, lv, i, _ in findings(out)] == [("warning", "PROV08")]
    assert code == 0 and "(started " in out


# --- the records of the tutorial's mathregen, converted ----------------------------------------


def test_a_converted_record_gives_the_bundle_that_the_original_gave(tmp_path):
    """The folded record loads to the values of the wrapped one, so the bundle stays."""
    wrapped = tmp_path / "wrapped"
    folded = tmp_path / "folded"
    for root, text in (
        (
            wrapped,
            'summary = """\\\nThe n-th Fibonacci number, counted \\\nfrom 0."""\n',
        ),
        (folded, 'summary = """\nThe n-th Fibonacci number, counted\nfrom 0."""\n'),
    ):
        repo = make_sample_repo(root)
        record = repo / "regen/units/core.calc.toml"
        body = record.read_text(encoding="utf-8").split("\n", 1)[1]
        record.write_text(text + body, encoding="utf-8")
    unit = "samplepkg.core.calc"
    assert build_context(load_spec(wrapped), unit) == build_context(
        load_spec(folded), unit
    )
