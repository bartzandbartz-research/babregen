# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The conversion script of spotregen 0.15 records (scripts/convert_spotregen_0_15.py)."""

from __future__ import annotations

import importlib.util
import sys
import tomllib
from pathlib import Path

import pytest

from babregen import build_context, load_spec, make_sample_repo

SCRIPT = Path(__file__).parent.parent / "scripts" / "convert_spotregen_0_15.py"
spec_ = importlib.util.spec_from_file_location("convert_spotregen_0_15", SCRIPT)
assert spec_ is not None and spec_.loader is not None
convert = importlib.util.module_from_spec(spec_)
sys.modules["convert_spotregen_0_15"] = convert
spec_.loader.exec_module(convert)

UNIT = "regen/units/core.calc.toml"
NAME = "samplepkg.core.calc"
OLD = '''# the summary, wrapped as spotregen 0.15 needed it
summary = """
Adds the numbers that a caller gives it, \\
  returns their sum \\
and nothing more."""  # no more
'''
FOLDED = "Adds the numbers that a caller gives it, returns their sum and nothing more."


@pytest.fixture()
def root(tmp_path: Path) -> Path:
    return make_sample_repo(tmp_path / "demo")


def put(root: Path, text: str, name: str = UNIT) -> Path:
    path = root / name
    lines = path.read_text(encoding="utf-8").split("\n", 1)[1]  # drop the old summary
    path.write_bytes((text + lines).encode("utf-8"))
    return path


def run(root: Path, *args: str) -> int:
    return convert.main([str(root / "regen"), *args])


def test_the_backslashes_go_and_comments_and_layout_stay(root: Path):
    path = put(root, OLD)
    assert run(root) == 0
    text = path.read_text(encoding="utf-8")
    assert text.startswith(
        "# the summary, wrapped as spotregen 0.15 needed it\n"
        'summary = """\n'
        "Adds the numbers that a caller gives it,\n"
        "  returns their sum\n"
        'and nothing more."""  # no more\n'
    )
    assert "\\" not in text


def test_every_value_is_what_spotregen_0_15_read(root: Path):
    path = put(root, OLD)
    old = tomllib.loads(path.read_text(encoding="utf-8"))["summary"]
    assert old == FOLDED
    run(root)
    assert load_spec(root).units[NAME].summary == old


def test_the_bundle_of_the_sample_repository_is_the_same_before_and_after(root: Path):
    put(root, OLD)
    before = build_context(load_spec(root), NAME)
    assert run(root) == 0
    assert build_context(load_spec(root), NAME) == before


def test_a_converted_file_is_not_written_again(root: Path):
    # The script is for one conversion: records that are folded already hold wrapped
    # values without a backslash, which 0.15 would have read with line breaks, so a second
    # run lists them. It never changes the file.
    path = put(root, OLD)
    run(root)
    once = path.read_bytes()
    assert run(root) == 1
    assert path.read_bytes() == once


def test_dry_run_writes_nothing(root: Path, capsys):
    path = put(root, OLD)
    before = path.read_bytes()
    assert run(root, "--dry-run") == 0
    assert path.read_bytes() == before
    assert "2 backslashes removed" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("old", "kept"),
    [
        ('summary = """\nfoo\\\nbar"""\n', "foo\\\nbar"),  # no blank: joins the words
        ('summary = """\nfoo  \\\nbar"""\n', "foo  \\\nbar"),  # two blanks stay
        ('summary = """\nfoo \\\n\nbar"""\n', "foo \\\n\nbar"),  # joins the paragraphs
        ('summary = "a\\\\"\n', 'summary = "a\\\\"\n'),  # an escaped backslash
        ("summary = 'a \\\n'\n", None),  # a literal string, not touched
    ],
)
def test_a_backslash_that_cannot_go_without_a_change_stays(root: Path, old, kept):
    if kept is None:
        old = 'summary = "x"\n# a \\\n'
        kept = old
    path = put(root, old)
    before = tomllib.loads(path.read_text(encoding="utf-8"))["summary"]
    assert run(root) == 0
    assert kept in path.read_text(encoding="utf-8")
    assert tomllib.loads(path.read_text(encoding="utf-8"))["summary"] == before


def test_an_inner_line_break_without_a_backslash_is_listed_and_the_file_stays(
    root: Path, capsys
):
    path = put(root, 'summary = """\nOne.\nTwo."""\n')
    before = path.read_bytes()
    assert run(root) == 1
    assert path.read_bytes() == before
    err = capsys.readouterr().err
    assert f"{path}:1: the loaded value would change: summary" in err


def test_whitespace_at_the_edge_of_a_prose_value_is_listed(root: Path, capsys):
    path = put(root, 'summary = "  padded "\n')
    assert run(root) == 1
    assert "would change: summary" in capsys.readouterr().err
    assert path.read_text(encoding="utf-8").startswith('summary = "  padded "')


def test_a_line_break_in_a_name_and_the_line_of_an_item_are_listed(root: Path, capsys):
    path = root / UNIT
    text = path.read_text(encoding="utf-8").replace(
        'evaluations = ["test_add"]', 'evaluations = ["test_\\nadd"]'
    )
    path.write_text(text, encoding="utf-8")
    assert run(root) == 1
    assert f"{path}:12: a line break in a name: intent.0.evaluations.0" in (
        capsys.readouterr().err
    )


def test_other_files_are_written_when_one_cannot_be(root: Path):
    bad = put(root, 'summary = """\nOne.\nTwo."""\n')
    good = root / "regen/decisions/why-add.toml"
    good.write_text(
        'title = """Addition \\\nis needed"""\n' + good.read_text().split("\n", 1)[1],
        encoding="utf-8",
    )
    assert run(root) == 1
    assert bad.read_text(encoding="utf-8").count("\n") > 1
    assert load_spec(root).decisions["why-add"].title == "Addition is needed"
    assert "\\" not in good.read_text(encoding="utf-8")


def test_crlf_files_keep_their_line_ends(root: Path):
    path = put(root, OLD)
    path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
    assert run(root) == 0
    data = path.read_bytes()
    assert (
        b"\\" not in data
        and b"\r\n" in data
        and b"\n" not in data.replace(b"\r\n", b"")
    )
    assert load_spec(root).units[NAME].summary == FOLDED


def test_a_directory_without_architecture_is_a_usage_error(tmp_path: Path):
    assert convert.main([str(tmp_path)]) == 2


def test_a_file_that_is_not_toml_is_named_and_left_alone(root: Path, capsys):
    path = put(root, "summary = [\n")
    before = path.read_bytes()
    assert run(root) == 1
    assert path.read_bytes() == before
    assert f"{path}:1: not valid TOML, left alone" in capsys.readouterr().err
    path.write_bytes(b'summary = "\xff"\n')
    assert run(root) == 1
    assert "not UTF-8 text" in capsys.readouterr().err


def test_the_folding_rule_is_the_one_of_the_package():
    from babregen.spec import fold

    assert convert.fold is fold
