# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Tests that the documentation names what the tree has.

The table of the seven primitives in README.md and docs/schema.qmd is compared with the ID
families of ``checks.CHECKS``; every command and option in a shell example is one that
``cli.build_parser`` defines; every check ID the pages name exists; a removed command is
named only where a page says that it is removed; the first example of QUICKSTART.md
gives the output that the page shows; and a passage that two pages of the tutorial on the
full workflow share is the same text on both.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from babregen.checks import CHECKS
from babregen.cli import build_parser
from babregen.studyplan import SETUP_FILES

ROOT = Path(__file__).resolve().parents[1]
PAGES = [
    "README.md",
    "QUICKSTART.md",
    "CONTRIBUTING.md",
    "RELEASING.md",
    "index.qmd",
    *sorted(str(p.relative_to(ROOT)) for p in (ROOT / "docs").glob("*.qmd")),
    *sorted(str(p.relative_to(ROOT)) for p in (ROOT / "docs/tutorials").glob("*.qmd")),
]
FAMILIES = ["INTENT", "COMPILE", "EVAL", "PROV", "PACE", "DELETE", "COMPACT"]
SHELL_PAGES = [
    "README.md",
    "QUICKSTART.md",
    "docs/drivers.qmd",
]


def text(page: str) -> str:
    return (ROOT / page).read_text(encoding="utf-8")


def subcommands() -> dict[str, argparse.ArgumentParser]:
    for action in build_parser()._actions:
        if isinstance(action, argparse._SubParsersAction):
            return dict(action.choices)
    raise AssertionError("no subcommands")


def table(page: str, header: str) -> list[list[str]]:
    """The rows of the Markdown table whose header line starts with `header`."""
    lines = text(page).splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith(header))
    rows = []
    for line in lines[start + 2 :]:
        if not line.startswith("|"):
            break
        rows.append([cell.strip() for cell in line.strip().strip("|").split("|")])
    return rows


def id_range(family: str) -> str:
    ids = [i for i, _, _ in CHECKS if re.fullmatch(rf"{family}\d\d", i)]
    return f"`{ids[0]}`–`{ids[-1]}`"


def test_the_primitive_tables_agree_with_each_other_and_with_the_checks():
    readme = table("README.md", "| primitive |")
    schema = table("docs/schema.qmd", "| primitive |")
    assert readme == schema
    assert [row[0] for row in readme] == [
        "intent",
        "compilation",
        "evaluation",
        "provenance",
        "pace",
        "deletion",
        "compaction",
    ]
    assert [row[2] for row in readme] == [id_range(f) for f in FAMILIES]
    # No ID of the table belongs to no row, and every family is a row.
    families = {re.sub(r"\d+$", "", i) for i, _, _ in CHECKS}
    assert families == set(FAMILIES)


def test_every_command_of_the_primitive_table_exists():
    commands = subcommands()
    for row in table("README.md", "| primitive |"):
        for name in re.findall(r"`([a-z-]+)`", row[3]):
            assert name in commands, (row[0], name)


def shell_lines(page: str) -> list[str]:
    """The logical command lines that start with `babregen` in the bash blocks of a page."""
    found = []
    for block in re.findall(r"```bash\n(.*?)```", text(page), re.DOTALL):
        joined = re.sub(r"\\\n\s*", " ", block)
        for line in joined.splitlines():
            line = line.strip()
            if re.match(r"(uv run )?babregen\b", line):
                found.append(re.sub(r"\s+#.*$", "", line))
    return found


@pytest.mark.parametrize("page", SHELL_PAGES)
def test_every_babregen_command_and_option_in_a_shell_example_exists(page: str):
    commands = subcommands()
    lines = shell_lines(page)
    assert lines
    for line in lines:
        tokens = line.replace("uv run ", "", 1).split()[1:]
        while tokens and (tokens[0] in ("--root",) or tokens[0].startswith("-")):
            tokens = tokens[2:] if tokens[0] == "--root" else tokens[1:]
        if not tokens:  # `babregen --version`
            assert "--version" in line, line
            continue
        name = tokens[0].rstrip(";")
        assert name in commands, line
        known = set(commands[name]._option_string_actions)
        # a command with sub-commands, such as `add intent`: the options of that one too
        for action in commands[name]._actions:
            if isinstance(action, argparse._SubParsersAction) and len(tokens) > 1:
                inner = action.choices.get(tokens[1])
                assert inner is not None or tokens[1].isupper(), line
                known |= set(inner._option_string_actions) if inner else set()
        for option in re.findall(r"(?<![\w-])--[a-z][a-z0-9-]*", " ".join(tokens)):
            assert option in known, (line, option)


def test_every_check_id_a_page_names_exists():
    known = {i for i, _, _ in CHECKS}
    pattern = re.compile(rf"\b(?:{'|'.join(FAMILIES)})\d\d\b")
    for page in PAGES:
        for name in pattern.findall(text(page)):
            assert name in known, (page, name)


def test_a_removed_command_is_named_by_no_page():
    removed = re.compile(r"babregen(?:-gui|\s+(?:status|claude|gui|ui)\b)")
    for page in PAGES:
        assert not removed.search(text(page)), page


# The tutorial on the full workflow is two pages that are read independently, so a
# passage that more than one of them needs is a copy. The copies are compared here,
# because a page does not read another page.
WORKFLOW_PAGES = [
    f"docs/tutorials/full-workflow-{name}.qmd" for name in ("setup", "terminal")
]
SHARED_BLOCKS = [
    "def-fw-regenerative",
    "def-fw-unit",
    "def-fw-generator",
    "def-fw-freeze",
    "imp-fw-directory",
]
SHARED_TABLES = ["tbl-fw-roles"]


def fenced_block(page: str, label: str) -> str | None:
    """The fenced div with the id `label`, from its opening line to its closing line."""
    found = re.search(
        rf"^::: \{{#{label}[ }}].*?^:::$", text(page), re.DOTALL | re.MULTILINE
    )
    return found.group(0) if found else None


def labelled_table(page: str, label: str) -> str | None:
    """The table whose caption carries `label`: its rows and its caption."""
    lines = text(page).splitlines()
    for end, line in enumerate(lines):
        if line.startswith(": ") and f"{{#{label}}}" in line:
            start = end
            while start and (
                not lines[start - 1].strip() or lines[start - 1].startswith("|")
            ):
                start -= 1
            return "\n".join(lines[start : end + 1]).strip()
    return None


@pytest.mark.parametrize("label", SHARED_BLOCKS + SHARED_TABLES)
def test_a_passage_that_pages_of_the_full_workflow_share_is_the_same_text(label: str):
    read = labelled_table if label.startswith("tbl-") else fenced_block
    copies = {page: read(page, label) for page in WORKFLOW_PAGES}
    found = {page: copy for page, copy in copies.items() if copy is not None}
    assert len(found) >= 2, (label, sorted(found))
    assert len(set(found.values())) == 1, (label, sorted(found))


def run(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "babregen", "--root", str(root), *args],
        capture_output=True,
        text=True,
        check=False,
    )


def test_the_first_example_of_the_quickstart_gives_the_output_it_shows(tmp_path: Path):
    page = text("QUICKSTART.md")
    script = re.search(r"cat > /tmp/demo.py <<'EOF'\n(.*?)\nEOF", page, re.DOTALL)
    assert script is not None
    root = tmp_path / "babregen-demo"
    demo = tmp_path / "demo.py"
    demo.write_text(script.group(1).replace("/tmp/babregen-demo", str(root)))
    subprocess.run([sys.executable, str(demo)], check=True, capture_output=True)
    blocks = [
        body
        for language, body in re.findall(
            r"^```(\w*)\n(.*?)^```$", page, re.DOTALL | re.MULTILINE
        )
        if not language
    ]
    planted = next(b for b in blocks if b.startswith("src/samplepkg/core/bad.py"))
    done = run(root, "check")
    assert (done.stdout, done.returncode) == (planted, 1)
    # The fixes of step 3, as the page gives them.
    (root / "src/samplepkg/core/bad.py").unlink()
    written = next(
        b for b in blocks if b.startswith("wrote regen/units/core.calc.toml")
    )
    done = run(
        root,
        "add",
        "consumer",
        "core.calc",
        "scripts/use_it.py",
        "--note",
        "example script",
    )
    assert (done.stdout, done.returncode) == (written, 0)
    (root / "docs/guide.qmd").write_text(
        "# Guide\n\nUse `samplepkg.core.calc` to add numbers.\n", encoding="utf-8"
    )
    fixed = next(b for b in blocks if b.endswith("0 warnings\nexit 0\n"))
    done = run(root, "check")
    assert done.stdout + f"exit {done.returncode}\n" == fixed
    verdict = run(root, "deletion-test", "samplepkg.core.calc")
    assert verdict.returncode == 0 and "Verdict: regenerable" in verdict.stdout


def test_the_first_records_of_the_quickstart_give_the_output_they_show(tmp_path: Path):
    page = text("QUICKSTART.md")
    section = page[page.index("## 2. Write the first records") : page.index("\n## 3. ")]
    script = "set -e\n" + "\n".join(
        re.findall(r"```bash\n(.*?)```", section, re.DOTALL)
    )
    shim = tmp_path / "bin"
    shim.mkdir()
    (shim / "babregen").write_text(
        f'#!/bin/sh\nexec "{sys.executable}" -m babregen "$@"\n'
    )
    (shim / "babregen").chmod(0o755)
    env = {**os.environ, "PATH": f"{shim}{os.pathsep}{os.environ['PATH']}"}
    done = subprocess.run(
        ["bash", "-c", script],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    shown = [
        body
        for language, body in re.findall(
            r"^```(\w*)\n(.*?)^```$", section, re.DOTALL | re.MULTILINE
        )
        if not language
    ]
    assert len(shown) == 3
    actual = (done.stdout + done.stderr).splitlines()
    for line in "".join(shown).splitlines():
        assert line in actual, line
    assert actual[-1] == "regen check: 1 units, 0 errors, 0 warnings"


def test_the_commands_page_documents_every_command_with_an_example():
    page = text("docs/commands.qmd")
    commands = subcommands()
    for name in commands:
        assert f"## {name} {{#{name}}}" in page, name
    called = set(re.findall(r'^babregen\(\s*"([a-z-]+)"', page, re.MULTILINE))
    assert called == set(commands)
    # The table lists each command once, and no other.
    listed = re.findall(r"^\| \[`([a-z-]+)`\]", page, re.MULTILINE)
    assert sorted(listed) == sorted(commands)


def _steps(group: str) -> set[str]:
    parser = subcommands()[group]
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            return set(action.choices)
    raise AssertionError(f"{group} has no steps")


@pytest.mark.parametrize("page", ["README.md", "docs/commands.qmd", "docs/review.qmd"])
def test_every_step_of_coding_and_gate_that_a_page_names_exists(page: str):
    for group in ("coding", "gate"):
        steps = _steps(group)
        found = re.findall(rf"babregen {group} ([a-z]+)", text(page))
        found += re.findall(rf'babregen\(\s*"{group}",\s*"([a-z]+)"', text(page))
        assert set(found) <= steps, (page, group, set(found) - steps)


def test_the_readme_and_the_commands_page_name_every_step_of_coding_and_gate():
    for group in ("coding", "gate"):
        for page in ("README.md", "docs/commands.qmd"):
            for step in _steps(group):
                assert f"{group} {step}" in text(page), (page, group, step)


def test_the_review_page_states_the_proposer_contract_and_the_limits_of_the_gate():
    page = text("docs/review.qmd")
    for word in (
        "{pass}",
        "sealed/proposals.toml",
        "sealed/planted.toml",
        "sealed/draw.toml",
        "own answer first",
        "no rating is made without a proposal",
        "support no estimate",
    ):
        assert word in page.lower() or word in page, word
    assert "does not contain the proposal" in page
    assert "spotregen" not in page.lower()
    assert "**" not in page


def test_the_schema_page_has_a_row_for_every_file_kind_of_the_review():
    from babregen.review.formats import KINDS

    page = text("docs/schema.qmd")
    for kind in KINDS:
        assert f'"{kind}": (' in page, kind


def test_the_setup_files_of_the_plan_are_those_that_the_setup_page_checks():
    """The plan is a template of the examples, which the setup page reads at the pinned tag:
    its check cell compares the files of that plan with the files that the block writes.
    """
    docs = ROOT / "docs" / "tutorials"
    names = ", ".join(f'"{name}"' for name in SETUP_FILES)
    setup = (docs / "full-workflow-setup.qmd").read_text(encoding="utf-8")
    assert f"assert PLAN.setup == ({names})" in setup
    assert 'PLAN = load_plan((TEMPLATES / "plan.toml").read_text(' in setup
