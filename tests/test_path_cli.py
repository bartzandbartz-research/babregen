# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The commands of the path of a new project, through ``main``: init, unit, next, help,
add, the sections of check, the bundle of why and the profile of run."""

from __future__ import annotations

import json
import tomllib
from pathlib import Path

import pytest

from babregen import load_spec, make_sample_repo
from babregen.cli import build_parser, main

SHA = "ab" * 32


@pytest.fixture
def root(tmp_path: Path) -> Path:
    return make_sample_repo(tmp_path / "demo")


def run(root: Path, *args: str) -> int:
    return main(["--root", str(root), *args])


def fresh(tmp_path: Path) -> Path:
    """A project with one module and no records."""
    root = tmp_path / "shop"
    (root / "src/shop").mkdir(parents=True)
    (root / "src/shop/__init__.py").write_text('"""A shop."""\n')
    (root / "src/shop/prices.py").write_text(
        '"""Prices of the shop."""\n\n__all__ = ["total"]\n\n\n'
        'def total(prices):\n    """Return the sum."""\n    return sum(prices)\n'
    )
    return root


def test_init_unit_and_next_lead_from_a_tree_to_a_drafted_unit(tmp_path, capsys):
    root = fresh(tmp_path)
    assert run(root, "next") == 0
    assert capsys.readouterr().out.endswith("next: babregen init\n")
    assert run(root, "init", "--dry-run") == 0
    assert 'package = "shop"' in capsys.readouterr().out
    assert not (root / "regen").exists()
    assert run(root, "init") == 0
    out = capsys.readouterr().out
    assert out == "wrote regen/architecture.toml\nnext: babregen unit shop.prices\n"
    assert run(root, "init") == 2
    assert "not overwritten" in capsys.readouterr().err
    assert run(root, "unit", "prices", "--dry-run") == 0
    out = capsys.readouterr().out
    assert 'public = ["total"]' in out and "def test_total():" in out
    assert not (root / "tests").exists()
    assert run(root, "unit", "prices") == 0
    out = capsys.readouterr().out.splitlines()
    assert out[:2] == [
        "wrote tests/test_regen_eval_prices.py",
        "wrote regen/units/prices.toml",
    ]
    unit = load_spec(root).units["shop.prices"]
    assert unit.pace == "slow" and list(unit.evaluations) == [
        "tests/test_regen_eval_prices.py"
    ]
    assert run(root, "next") == 0
    assert capsys.readouterr().out.endswith("next: babregen help INTENT01\n")
    # a second call refuses before it writes anything
    (root / "tests/test_regen_eval_prices.py").unlink()
    assert run(root, "unit", "prices") == 2
    assert not (root / "tests/test_regen_eval_prices.py").exists()


def test_unit_needs_a_pace_when_the_architecture_declares_several(root, capsys):
    (root / "regen/units/core.calc.toml").unlink()
    assert run(root, "unit", "core.calc") == 2
    assert "--pace: fast, slow" in capsys.readouterr().err
    assert run(root, "unit", "core.calc", "--pace", "fast") == 0
    assert load_spec(root).units["samplepkg.core.calc"].pace == "fast"


def test_help_explains_a_check_and_prints_examples_and_schemas(tmp_path, capsys):
    assert main(["help"]) == 0
    listed = capsys.readouterr().out
    assert (
        "babregen help ID" in listed
        and "architecture, decision, evidence, profile, suggestion, unit" in listed
    )
    assert main(["help", "eval03"]) == 0
    assert capsys.readouterr().out.startswith("EVAL03")
    assert main(["help", "example", "unit"]) == 0
    assert "[[intent]]" in capsys.readouterr().out
    # the example of a profile is a profile: the file loads, and the hint of run names it
    assert (
        main(["help", "example", "profile", "-o", str(tmp_path / "regen/models.toml")])
        == 0
    )
    capsys.readouterr()
    assert (
        tomllib.loads((tmp_path / "regen/models.toml").read_text())["small"]["top_k"]
        == 20
    )
    assert (
        main(["--root", str(make_sample_repo(tmp_path / "p")), "run", "core.calc"]) == 2
    )
    assert "babregen help example profile" in capsys.readouterr().err
    out = tmp_path / "unit.schema.json"
    assert main(["help", "schema", "unit", "-o", str(out)]) == 0
    assert json.loads(out.read_text())["type"] == "object"
    for wrong in (["help", "example"], ["help", "schema", "nope"], ["help", "a", "b"]):
        assert main(wrong) == 2
        assert "babregen" in capsys.readouterr().err


def test_add_has_one_sub_command_for_each_kind(root, capsys):
    assert (
        run(root, "add", "consumer", "core.calc", "README.md", "--kind", "external")
        == 0
    )
    assert "wrote regen/units/core.calc.toml" in capsys.readouterr().out
    refs = [c.ref for c in load_spec(root).units["samplepkg.core.calc"].consumers]
    assert "README.md" in refs
    with pytest.raises(SystemExit):
        build_parser().parse_args(["add"])
    with pytest.raises(SystemExit):
        build_parser().parse_args(["add", "nothing"])
    capsys.readouterr()
    kinds = build_parser().parse_args(
        ["add", "intent", "u", "--scope", "s", "--invariant", "i", "--reason", "r"]
    )
    assert kinds.command == "add" and kinds.kind == "intent"


def test_check_adds_the_sections_compact_and_measures(root, capsys):
    assert run(root, "check") == 0
    plain = capsys.readouterr().out
    assert "compaction candidates:" not in plain and "measures:" not in plain
    assert run(root, "check", "--compact", "--measures") == 0
    out = capsys.readouterr().out
    assert out.startswith(plain)
    assert out.index("compaction candidates:") < out.index("measures:")
    assert "samplepkg.core.calc" in out.split("measures:")[1]
    assert run(root, "check", "--format", "json", "--compact", "--measures") == 0
    document = json.loads(capsys.readouterr().out)
    assert isinstance(document["compact"], list) and "measures" in document
    assert run(root, "check", "--format", "json") == 0
    assert "compact" not in json.loads(capsys.readouterr().out)


def test_why_prints_the_bundle_on_request(root, tmp_path, capsys):
    assert run(root, "why", "core.calc", "--bundle") == 0
    bundle = capsys.readouterr().out
    assert bundle.startswith("# Regeneration bundle: samplepkg.core.calc")
    out = tmp_path / "bundle.md"
    assert run(root, "why", "core.calc", "--bundle", "-o", str(out)) == 0
    assert out.read_text(encoding="utf-8") == bundle
    assert run(root, "why", "core.calc", "-o", str(out)) == 2
    assert "needs --bundle" in capsys.readouterr().err


def test_run_takes_its_options_from_the_profile(root, capsys):
    # no profile and no option: the missing options are named, nothing is started
    assert run(root, "run", "core.calc") == 2
    assert (
        "--model, --model-sha256, --context-length, --protocol"
        in capsys.readouterr().err
    )
    (root / "regen/models.toml").write_text(
        f'[small]\nmodel = "m"\nmodel_sha256 = "{SHA}"\ncontext_length = 8192\n'
        'protocol = "no-such-record"\nendpoint = "http://example.com:1"\n'
    )
    # the endpoint of the profile is used: it is refused as not local
    assert run(root, "run", "core.calc") == 2
    assert "example.com" in capsys.readouterr().err
    # an option of the command line wins: a local endpoint gets as far as the protocol
    assert run(root, "run", "core.calc", "--endpoint", "http://127.0.0.1:9") == 2
    err = capsys.readouterr().err
    assert "example.com" not in err
    assert run(root, "run", "core.calc", "--profile", "tiny") == 2
    assert "no profile 'tiny'" in capsys.readouterr().err


def test_the_removed_command_names_are_gone():
    parser = build_parser()
    for name in (
        "new-unit",
        "local",
        "context",
        "compact",
        "measures",
        "explain",
        "example",
        "schema",
        "new-decision",
        "add-intent",
        "add-consumer",
        "add-deviation",
    ):
        with pytest.raises(SystemExit):
            parser.parse_args([name])
