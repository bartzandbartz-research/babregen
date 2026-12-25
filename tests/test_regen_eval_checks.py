# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of the unit babregen.checks (regen/units/checks.toml).

They bind to the public contract of the unit only and survive a rewrite of its
implementation: every check ID with its level and its one fault, the line format, the
order of the findings, the pace rules, DELETE03, the archived runs, compaction as a
filter and the promise never to import the code under inspection. Each test builds its
repository from `babregen.make_sample_repo`, so the file is self-contained.
"""

from __future__ import annotations

import ast
import dataclasses
import hashlib
import json
import re
import shutil
from collections.abc import Callable
from datetime import date
from pathlib import Path

import pytest

import babregen
from babregen import (
    build_context,
    deletion_test,
    load_spec,
    make_sample_repo,
    measures_table,
    unit_measures,
)
from babregen.checks import (
    CHECKS,
    Finding,
    check_architecture,
    check_decisions,
    check_unit,
    exit_code,
    run_checks,
    summary_line,
)
from babregen.cli import main
from babregen.compact import compaction_report
from babregen.graph import unit_nodes

pytestmark = pytest.mark.regen

UNIT = "samplepkg.core.calc"
TODAY = date(2026, 10, 1)
CALC = "src/samplepkg/core/calc.py"
CALC_RECORD = "regen/units/core.calc.toml"
EVAL_CALC = "tests/test_regen_eval_calc.py"
DECISION = "regen/decisions/why-add.toml"
ARCH = "regen/architecture.toml"


@pytest.fixture
def root(tmp_path: Path) -> Path:
    return make_sample_repo(tmp_path / "repo")


def put(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def append(root: Path, rel: str, text: str) -> None:
    with (root / rel).open("a", encoding="utf-8") as handle:
        handle.write(text)


def swap(root: Path, rel: str, old: str, new: str) -> None:
    path = root / rel
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new), encoding="utf-8")


def line_of(root: Path, rel: str, needle: str) -> int:
    for number, text in enumerate((root / rel).read_text().splitlines(), 1):
        if needle in text:
            return number
    raise AssertionError(needle)


def findings_of(root: Path) -> list[Finding]:
    return run_checks(load_spec(root), today=TODAY)


def pairs(findings: list[Finding]) -> list[tuple[str, str]]:
    return sorted((f.level, f.id) for f in findings)


def ids(root: Path) -> list[str]:
    return [f.id for f in findings_of(root)]


def hashes(root: Path) -> tuple[str, str]:
    """The SHA-256 of the current bundle and of the current module of the unit."""
    bundle = build_context(load_spec(root), UNIT).encode("utf-8")
    module = (root / CALC).read_bytes()
    return hashlib.sha256(bundle).hexdigest(), hashlib.sha256(module).hexdigest()


def put_run(
    root: Path,
    name: str,
    *,
    unit: str = "core.calc",
    started: str | None = "2026-10-01T10:00:00Z",
    raw_started: str | None = None,
    status: str | None = "completed",
    bundle: str | None = None,
    module: str | None = None,
) -> None:
    """Archive a run. `started` is written as a string, `raw_started` as it is (an
    unquoted TOML datetime, say); `started=None` leaves the key out."""
    text = f'unit = "{unit}"\n'
    if raw_started is not None:
        text += f"started = {raw_started}\n"
    elif started is not None:
        text += f'started = "{started}"\n'
    if status:
        text += f'status = "{status}"\n'
    if bundle or module:
        text += "\n[inputs]\n"
        text += f'bundle_sha256 = "{bundle}"\n' if bundle else ""
        text += f'module_sha256 = "{module}"\n' if module else ""
    put(root, f"regen/runs/{name}/run.toml", text)


OTHER_SRC = '"""Other."""\n\n\ndef f():\n    return 1\n'
OTHER_EVAL = (
    "import pytest\n\nfrom samplepkg.core.{stem} import f\n\n"
    "pytestmark = pytest.mark.regen\n\n\ndef test_f():\n    assert f() == 1\n"
)


def add_unit(
    root: Path,
    stem: str = "other",
    *,
    pace: str = 'pace = "fast"\n',
    top: str = "",
    tail: str = "",
    source: str = OTHER_SRC,
) -> None:
    """A second unit, samplepkg.core.<stem>: a module, its evaluation file and a record.

    The record is consistent by itself; a fault is planted with `pace`, `top` (keys
    above the first table, such as depends_on), `tail` (more tables) or `source`.
    """
    put(root, f"src/samplepkg/core/{stem}.py", source)
    put(root, f"tests/test_regen_eval_{stem}.py", OTHER_EVAL.format(stem=stem))
    put(
        root,
        f"regen/units/core.{stem}.toml",
        f'summary = "Other."\n{pace}public = ["f"]\n{top}'
        f'evaluations = ["tests/test_regen_eval_{stem}.py"]\n\n'
        '[[intent]]\nid = "O-1"\nscope = "f"\ninvariant = "f() == 1"\nreason = "r"\n'
        f'evaluations = ["test_f"]\n{tail}',
    )


USES_CALC = '"""Other."""\n\nfrom samplepkg.core.calc import add\n\n\ndef f():\n    return add(0, 1)\n'
DECLARE_OTHER = '\n[[consumers]]\nref = "src/samplepkg/core/other.py"\nkind = "code"\nnote = "adds"\n'
DECLARE_USE_IT = (
    '\n[[consumers]]\nref = "scripts/use_it.py"\nkind = "code"\nnote = "uses calc"\n'
)

FAULTS: dict[str, tuple[str, Callable[[Path], None]]] = {}


def fault(id_: str, level: str):
    """Register the plant of the one fault of a check ID, with the level it must have."""

    def register(plant: Callable[[Path], None]) -> Callable[[Path], None]:
        FAULTS[id_] = (level, plant)
        return plant

    return register


@fault("INTENT01", "error")
def _(root: Path) -> None:
    put(root, "src/samplepkg/core/other.py", OTHER_SRC)
    put(
        root,
        "regen/units/core.other.toml",
        'summary = "Other."\npace = "fast"\npublic = ["f"]\n',
    )


@fault("INTENT02", "error")
def _(root: Path) -> None:
    append(
        root,
        CALC_RECORD,
        '\n[[intent]]\nid = "C-2"\nscope = "add"\ninvariant = "i"\nreason = "r"\n',
    )


@fault("COMPILE01", "error")
def _(root: Path) -> None:
    put(root, "src/samplepkg/core/broken.py", "def broken(:\n")


@fault("COMPILE02", "error")
def _(root: Path) -> None:
    swap(root, ARCH, "[allowed]", "[allowed]\nextra = []")
    put(root, "src/samplepkg/extra/__init__.py", "from samplepkg import core\n")


@fault("COMPILE03", "error")
def _(root: Path) -> None:
    put(root, "src/samplepkg/extra/__init__.py", "")


@fault("COMPILE04", "error")
def _(root: Path) -> None:
    swap(root, ARCH, "core = []", 'core = ["app"]')
    put(root, "src/samplepkg/core/back.py", "from samplepkg.app import main\n")


@fault("COMPILE05", "error")
def _(root: Path) -> None:
    put(
        root,
        "regen/units/core.ghost.toml",
        f'summary = "Ghost."\npace = "fast"\nevaluations = ["{EVAL_CALC}"]\n\n'
        '[[intent]]\nid = "G-1"\nscope = "g"\n'
        'invariant = "i"\nreason = "r"\nevaluations = ["test_add"]\n',
    )


@fault("COMPILE06", "error")
def _(root: Path) -> None:
    swap(root, CALC_RECORD, 'public = ["add"]', 'public = ["add", "sub"]')


@fault("COMPILE07", "error")
def _(root: Path) -> None:
    put(root, "src/samplepkg/core/other.py", "X = 1\n")
    calc = root / CALC
    calc.write_text("from samplepkg.core.other import X\n" + calc.read_text())


@fault("COMPILE08", "error")
def _(root: Path) -> None:
    put(root, "src/samplepkg/core/other.py", "X = 1\n")
    calc = root / CALC
    calc.write_text("from samplepkg.core.other import Y\n" + calc.read_text())
    swap(
        root, CALC_RECORD, "depends_on = []", 'depends_on = ["samplepkg.core.other.Y"]'
    )


@fault("EVAL01", "error")
def _(root: Path) -> None:
    swap(
        root,
        CALC_RECORD,
        f'evaluations = ["{EVAL_CALC}"]',
        f'evaluations = ["{EVAL_CALC}", "tests/test_regen_eval_gone.py"]',
    )


@fault("EVAL02", "error")
def _(root: Path) -> None:
    swap(
        root,
        CALC_RECORD,
        f'evaluations = ["{EVAL_CALC}"]',
        f'evaluations = ["{EVAL_CALC}", "tests/test_regen_eval_gone.py"]',
    )
    put(root, "tests/test_regen_eval_gone.py", "def broken(:\n")


@fault("EVAL03", "error")
def _(root: Path) -> None:
    append(
        root,
        CALC_RECORD,
        '\n[[intent]]\nid = "C-2"\nscope = "add"\ninvariant = "i"\nreason = "r"\n'
        'evaluations = ["test_gone"]\n',
    )


@fault("EVAL04", "error")
def _(root: Path) -> None:
    swap(root, EVAL_CALC, "pytestmark = pytest.mark.regen", "pytestmark = None")


@fault("EVAL05", "error")
def _(root: Path) -> None:
    swap(root, EVAL_CALC, "import add", "import _helper, add")


@fault("PROV01", "error")
def _(root: Path) -> None:
    swap(root, CALC_RECORD, 'decisions = ["why-add"]', 'decisions = ["why-add", "no"]')


@fault("PROV02", "error")
def _(root: Path) -> None:
    swap(root, ARCH, "decisions = []", 'decisions = ["ghost"]')


@fault("PROV03", "error")
def _(root: Path) -> None:
    swap(root, DECISION, "file:src/samplepkg/core/calc.py", "file:missing.py")


@fault("PROV04", "error")
def _(root: Path) -> None:
    swap(root, DECISION, "file:src/samplepkg/core/calc.py", f"commit:{'0' * 40}")


@fault("PROV05", "error")
def _(root: Path) -> None:
    swap(root, DECISION, "file:src/samplepkg/core/calc.py", "weird:thing")


@fault("PROV06", "warning")
def _(root: Path) -> None:
    swap(root, DECISION, "2099-01-01", "2026-01-02")


@fault("PROV07", "warning")
def _(root: Path) -> None:
    swap(root, DECISION, 'status = "active"', 'status = "superseded"')


@fault("PROV08", "warning")
def _(root: Path) -> None:
    put_run(root, "2026-10-01-calc", bundle="0" * 64)


@fault("PROV09", "warning")
def _(root: Path) -> None:
    put_run(root, "2026-10-01-calc", module="0" * 64)


@fault("PROV10", "warning")
def _(root: Path) -> None:
    put(root, "regen/runs/2026-10-01-calc/run.toml", "unit = \n")


OBSERVED = (
    'unit = "samplepkg.core.calc"\nintent = "C-1"\ndate = 2026-01-01\n'
    'origin = "a report of a user"\nstatement = "add(2, True) returned 3."\n'
)


@fault("PROV11", "error")
def _(root: Path) -> None:
    put(root, "regen/evidence/seen.toml", OBSERVED.replace('"C-1"', '"C-9"'))


@fault("PROV12", "warning")
def _(root: Path) -> None:
    put(root, "regen/evidence/seen.toml", OBSERVED + "review_after = 2026-01-02\n")


@fault("PROV13", "error")
def _(root: Path) -> None:
    put(
        root,
        "regen/evidence/seen.toml",
        OBSERVED + 'status = "promoted"\nsettled = 2026-01-02\n',
    )


SUGGESTED = (
    'unit = "samplepkg.core.calc"\ndate = 2026-01-01\norigin = "a local model"\n'
    'scope = "add"\ninvariant = "add(x, 0) == x"\nreason = "zero is the identity"\n'
)


@fault("PROV14", "error")
def _(root: Path) -> None:
    put(
        root,
        "regen/suggestions/draft.toml",
        SUGGESTED.replace("core.calc", "core.calcs"),
    )


@fault("PROV15", "error")
def _(root: Path) -> None:
    put(root, "regen/suggestions/draft.toml", SUGGESTED + 'status = "accepted"\n')


@fault("PROV16", "error")
def _(root: Path) -> None:
    put(
        root,
        "regen/evidence/seen.toml",
        OBSERVED + 'status = "dismissed"\nsettled = 2026-01-02\n',
    )


@fault("PACE01", "error")
def _(root: Path) -> None:
    add_unit(root, pace="")


@fault("PACE02", "error")
def _(root: Path) -> None:
    add_unit(root, pace='pace = "warp"\n')


@fault("PACE03", "error")
def _(root: Path) -> None:
    add_unit(root, pace='pace = "medium"\n')


@fault("PACE04", "warning")
def _(root: Path) -> None:
    add_unit(
        root,
        pace='pace = "slow"\n',
        top='depends_on = ["samplepkg.core.calc"]\n',
        source=USES_CALC,
    )
    append(root, CALC_RECORD, DECLARE_OTHER)


@fault("DELETE01", "error")
def _(root: Path) -> None:
    put(root, "scripts/use_it.py", "from samplepkg.core import calc\n")


@fault("DELETE02", "error")
def _(root: Path) -> None:
    append(root, CALC_RECORD, '\n[[consumers]]\nref = "gone.py"\nkind = "code"\n')


@fault("DELETE03", "error")
def _(root: Path) -> None:
    put(root, "scripts/use_it.py", "from samplepkg.core.calc import _helper\n")
    append(root, CALC_RECORD, DECLARE_USE_IT)


@fault("COMPACT01", "warning")
def _(root: Path) -> None:
    swap(root, ARCH, "[allowed]", "[allowed]\nghost = []")


@fault("COMPACT02", "warning")
def _(root: Path) -> None:
    swap(root, ARCH, "core = []", 'core = ["app"]')


@fault("COMPACT03", "warning")
def _(root: Path) -> None:
    swap(root, ARCH, "known_cycles = []", 'known_cycles = [["app", "core"]]')


@fault("COMPACT04", "warning")
def _(root: Path) -> None:
    put(root, "src/samplepkg/core/other.py", "X = 1\n")
    swap(root, CALC_RECORD, "depends_on = []", 'depends_on = ["samplepkg.core.other"]')


@fault("COMPACT05", "warning")
def _(root: Path) -> None:
    append(root, EVAL_CALC, "\n\ndef test_extra():\n    pass\n")


@fault("COMPACT06", "warning")
def _(root: Path) -> None:
    put(root, "regen/decisions/orphan.toml", (root / DECISION).read_text())


@fault("COMPACT07", "warning")
def _(root: Path) -> None:
    put(root, "docs/guide.qmd", "nothing here\n")


@pytest.mark.parametrize("id_", sorted(FAULTS))
def test_every_id_is_reported_by_exactly_its_own_fault(root: Path, id_: str):
    """CHK-2: the one fault of an ID yields that ID, with its level, and nothing else."""
    if id_ == "PROV04" and shutil.which("git") is None:
        pytest.skip("git is not installed: PROV04 is not reported without it")
    level, plant = FAULTS[id_]
    plant(root)
    assert {(f.id, f.level) for f in findings_of(root)} == {(id_, level)}


def flagged_items(root: Path, unit) -> int:
    """Intent items of `unit` that `check` reports as INTENT02 or EVAL03 (named in the message)."""
    rel = unit.source.relative_to(root).as_posix()
    named = {
        f.message.split(":")[0].split(" names")[0]
        for f in findings_of(root)
        if f.path == rel and f.id in ("INTENT02", "EVAL03")
    }
    return sum(f"intent {item.id}" in named for item in unit.intent)


@pytest.mark.parametrize("id_", sorted(FAULTS))
def test_covered_items_are_the_items_without_intent02_or_eval03_on_every_fault(
    root: Path, id_: str
):
    """CHK-13: on every planted fault, covered = items - items with INTENT02 or EVAL03."""
    if id_ == "PROV04" and shutil.which("git") is None:
        pytest.skip("git is not installed: PROV04 is not reported without it")
    FAULTS[id_][1](root)
    spec = load_spec(root)
    assert spec.units
    for unit in spec.units.values():
        measured = unit_measures(spec, unit)
        assert measured.intent_items == len(unit.intent)
        assert measured.covered_items == len(unit.intent) - flagged_items(root, unit)


def test_an_item_naming_a_test_method_is_clean_and_covered(root: Path):
    """CHK-13: `TestK::test_k` is defined by a method, so check is clean and coverage is 1/1."""
    put(
        root,
        EVAL_CALC,
        "import pytest\n\nfrom samplepkg.core.calc import add\n\n"
        "pytestmark = pytest.mark.regen\n\n\nclass TestK:\n"
        "    def test_k(self):\n        assert add(2, 3) == 5\n",
    )
    swap(
        root,
        CALC_RECORD,
        'evaluations = ["test_add"]',
        'evaluations = ["TestK::test_k"]',
    )
    assert findings_of(root) == []
    measured = unit_measures(load_spec(root), UNIT)
    assert (measured.covered_items, measured.intent_items) == (1, 1)
    assert "| 1/1 |" in measures_table(load_spec(root))


def test_an_item_is_covered_only_when_every_evaluation_it_names_is_defined(root: Path):
    """CHK-13: one undefined name among defined ones makes the item uncovered and EVAL03."""
    swap(
        root,
        CALC_RECORD,
        'evaluations = ["test_add"]',
        'evaluations = ["test_add", "test_no"]',
    )
    spec = load_spec(root)
    assert unit_measures(spec, UNIT).covered_items == 0
    assert [f.id for f in findings_of(root)] == ["EVAL03"]


def test_intent02_and_eval03_do_not_wait_for_the_module(root: Path):
    """CHK-13: a unit whose module is missing still gets the coverage findings."""
    (root / CALC).unlink()
    swap(root, CALC_RECORD, 'evaluations = ["test_add"]', 'evaluations = ["test_no"]')
    append(
        root,
        CALC_RECORD,
        '\n[[intent]]\nid = "C-2"\nscope = "add"\ninvariant = "i"\nreason = "r"\n',
    )
    # PROV03: the evidence of the decision is the module that was deleted
    assert sorted(set(ids(root))) == ["COMPILE05", "EVAL03", "INTENT02", "PROV03"]
    spec = load_spec(root)
    assert unit_measures(spec, UNIT).covered_items == 0


def test_the_second_unit_of_the_fault_table_is_clean_by_itself(root: Path):
    """CHK-2: add_unit plants nothing, so the faults above are the only findings."""
    add_unit(root)
    assert findings_of(root) == []


def test_the_ids_emitted_by_the_source_are_the_ids_of_the_table():
    """CHK-2: the IDs in the calls of src/ are CHECKS, which is the table of the faults."""
    pattern = re.compile(r"(INTENT|COMPILE|EVAL|PROV|PACE|DELETE|COMPACT)\d\d")
    emitted: set[str] = set()
    for path in Path(babregen.__file__).parent.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call):
                emitted |= {
                    arg.value
                    for arg in node.args
                    if isinstance(arg, ast.Constant)
                    and isinstance(arg.value, str)
                    and pattern.fullmatch(arg.value)
                }
    table = [identifier for identifier, _, _ in CHECKS]
    assert emitted == set(table) and len(set(table)) == len(table)
    assert {i: level for i, level, _ in CHECKS} == {
        i: level for i, (level, _) in FAULTS.items()
    }
    assert all(condition for _, _, condition in CHECKS)
    families: dict[str, list[int]] = {}
    for identifier in table:
        family, number = identifier[:-2], int(identifier[-2:])
        families.setdefault(family, []).append(number)
    assert {f: len(n) for f, n in families.items()} == {
        "INTENT": 2,
        "COMPILE": 8,
        "EVAL": 5,
        "PROV": 16,
        "PACE": 4,
        "DELETE": 3,
        "COMPACT": 7,
    }
    assert all(n == list(range(1, len(n) + 1)) for n in families.values())


def test_finding_line_format_is_pinned():
    placed = Finding("error", "COMPILE02", "src/x.py", 3, "bad import")
    assert placed.format() == "src/x.py:3: error COMPILE02 bad import"
    bare = Finding("warning", "COMPACT04", "regen/units/u.toml", None, "unused")
    assert bare.format() == "regen/units/u.toml: warning COMPACT04 unused"


def test_all_six_fields_take_part_in_equality():
    assert [f.name for f in dataclasses.fields(Finding)] == [
        "level",
        "id",
        "path",
        "line",
        "message",
        "suggestion",
    ]
    base = Finding("error", "COMPILE02", "src/x.py", 3, "bad")
    assert base == Finding("error", "COMPILE02", "src/x.py", 3, "bad")
    for other in (
        Finding("warning", "COMPILE02", "src/x.py", 3, "bad"),
        Finding("error", "COMPILE03", "src/x.py", 3, "bad"),
        Finding("error", "COMPILE02", "src/y.py", 3, "bad"),
        Finding("error", "COMPILE02", "src/x.py", 4, "bad"),
        Finding("error", "COMPILE02", "src/x.py", None, "bad"),
        Finding("error", "COMPILE02", "src/x.py", 3, "worse"),
        Finding("error", "COMPILE02", "src/x.py", 3, "bad", "good"),
    ):
        assert other != base


def test_clean_sample_repository_has_no_findings(root: Path):
    assert findings_of(root) == []


def test_findings_are_placed_at_the_file_and_the_line_they_are_about(root: Path):
    """CHK-6: a record's key, the line of an import, the file of a run record."""
    FAULTS["COMPILE06"][1](root)
    FAULTS["INTENT02"][1](root)
    FAULTS["EVAL05"][1](root)
    FAULTS["PROV03"][1](root)
    put(root, "src/samplepkg/core/bad.py", "\n\nfrom samplepkg.app import main\n")
    put(
        root,
        "scripts/use_it.py",
        "import os\n\nfrom samplepkg.core.calc import _helper\n",
    )
    append(root, CALC_RECORD, DECLARE_USE_IT)
    put(root, "regen/runs/2026-10-01-calc/run.toml", "unit = \n")
    where = {f.id: (f.path, f.line) for f in findings_of(root)}
    assert where["COMPILE06"] == (CALC_RECORD, line_of(root, CALC_RECORD, "public ="))
    assert where["INTENT02"] == (CALC_RECORD, line_of(root, CALC_RECORD, 'id = "C-2"'))
    assert where["EVAL05"] == (EVAL_CALC, line_of(root, EVAL_CALC, "import _helper"))
    assert where["PROV03"] == (DECISION, line_of(root, DECISION, "evidence ="))
    assert where["COMPILE02"] == ("src/samplepkg/core/bad.py", 3)
    assert where["DELETE03"] == ("scripts/use_it.py", 3)
    assert where["PROV10"][0] == "regen/runs/2026-10-01-calc/run.toml"
    for finding in findings_of(root):
        assert finding.path and (root / finding.path).is_file(), finding


def test_errors_come_before_warnings(root: Path):
    FAULTS["COMPACT03"][1](root)
    put(root, "scripts/use_it.py", "from samplepkg.core import calc\n")
    findings = findings_of(root)
    levels = [f.level for f in findings]
    assert levels == sorted(levels, key=lambda level: level != "error")
    assert levels[0] == "error" and levels[-1] == "warning"


def test_run_checks_lists_architecture_units_decisions_and_runs_in_order(root: Path):
    """CHK-3: within a level, the architecture, the units by name, the decisions, the runs."""
    put(root, "regen/decisions/orphan.toml", (root / DECISION).read_text())
    FAULTS["COMPILE03"][1](root)  # architecture, error
    FAULTS["COMPACT02"][1](root)  # architecture, warning
    FAULTS["DELETE01"][1](root)  # unit calc, error
    FAULTS["COMPACT07"][1](root)  # unit calc, warning
    FAULTS["INTENT01"][1](root)  # unit other, error
    FAULTS["PROV03"][1](root)  # decision why-add, error
    FAULTS["PROV06"][1](root)  # decision why-add, warning
    FAULTS["PROV10"][1](root)  # run record, warning
    assert ids(root) == [
        "COMPILE03",
        "DELETE01",
        "INTENT01",
        "PROV03",
        "COMPACT02",
        "COMPACT07",
        "COMPACT06",
        "PROV06",
        "PROV10",
    ]
    spec = load_spec(root)
    combined = check_architecture(spec)
    for name in sorted(spec.units):
        combined += check_unit(spec, spec.units[name])
    combined += check_decisions(spec, today=TODAY)
    assert [f for f in findings_of(root) if f.id != "PROV10"] == [
        f for f in combined if f.level == "error"
    ] + [f for f in combined if f.level != "error"]


def test_the_code_under_inspection_is_never_imported(root: Path):
    calc = root / CALC
    calc.write_text(
        'raise RuntimeError("the checks must not import this")\n\n\ndef add(a, b): ...\n'
    )
    assert findings_of(root) == []


def test_exit_code_and_summary_line(root: Path):
    error = Finding("error", "DELETE01", "u", None, "m")
    warning = Finding("warning", "COMPACT07", "u", None, "m")
    assert exit_code([]) == 0
    assert exit_code([warning]) == 0
    assert exit_code([warning], strict=True) == 1
    assert exit_code([error]) == 1
    spec = load_spec(root)
    assert summary_line(spec, [error, warning, warning]) == (
        "regen check: 1 units, 1 errors, 2 warnings"
    )


def test_an_unlisted_subpackage_that_imports_a_sibling_is_still_compile03(root: Path):
    """CHK-2: COMPILE03 is reported, and the check goes on, for a subpackage with imports."""
    put(root, "src/samplepkg/extra/__init__.py", "from samplepkg.core import calc\n")
    assert ("error", "COMPILE03") in pairs(check_architecture(load_spec(root)))


def test_relative_imports_are_resolved_for_the_architecture(root: Path):
    """CHK-2: a forbidden relative import is COMPILE02, in a module and in an __init__.py."""
    put(root, "src/samplepkg/core/rel.py", "from ..app import main\n")
    put(root, "src/samplepkg/core/__init__.py", "from ..app import main\n")
    put(
        root,
        "src/samplepkg/app/rel.py",
        "from ..core import calc\nfrom . import main\n",
    )
    forbidden = [f for f in check_architecture(load_spec(root)) if f.id == "COMPILE02"]
    assert sorted(f.path for f in forbidden) == [
        "src/samplepkg/core/__init__.py",
        "src/samplepkg/core/rel.py",
    ]


def test_imports_of_other_packages_and_of_the_own_subpackage_are_no_findings(
    root: Path,
):
    """CHK-4: standard library, third-party and same-subpackage imports are consistent."""
    put(root, "src/samplepkg/core/helpers.py", "X = 1\n")
    put(
        root,
        "src/samplepkg/core/util.py",
        "import os\nimport pytest\nfrom pathlib import Path\n"
        "from samplepkg.core.helpers import X\nfrom samplepkg.core import helpers\n"
        "from . import helpers as again\n",
    )
    assert check_architecture(load_spec(root)) == []
    assert findings_of(root) == []


def test_a_cycle_through_three_subpackages_is_compile04(root: Path):
    """CHK-2: COMPILE04 for a new cycle, however many subpackages it passes through."""
    swap(root, ARCH, "core = []", 'core = ["extra"]')
    swap(root, ARCH, "[allowed]", '[allowed]\nextra = ["app"]')
    put(root, "src/samplepkg/extra/__init__.py", "")
    put(root, "src/samplepkg/extra/tools.py", "from samplepkg.app import main\n")
    put(root, "src/samplepkg/core/uses_extra.py", "from samplepkg.extra import tools\n")
    levels = pairs(check_architecture(load_spec(root)))
    assert ("error", "COMPILE04") in levels
    assert ("error", "COMPILE02") not in levels


def test_a_known_cycle_between_two_subpackages_is_silent(root: Path):
    """CHK-2: a mutual import is one cycle: COMPILE04 until known_cycles lists it."""
    swap(root, ARCH, "core = []", 'core = ["app"]')
    put(root, "src/samplepkg/core/back.py", "from samplepkg.app import main\n")
    assert [f.id for f in check_architecture(load_spec(root))] == ["COMPILE04"]
    swap(root, ARCH, "known_cycles = []", 'known_cycles = [["app", "core"]]')
    assert check_architecture(load_spec(root)) == []


def test_a_unit_whose_module_does_not_parse_is_compile01_once(root: Path):
    """CHK-2: the unit's own checks skip a module that does not parse; COMPILE01 reports it."""
    put(root, CALC, "def (:\n")
    assert ids(root) == ["COMPILE01"]
    (found,) = findings_of(root)
    assert (found.path, found.line) == (CALC, None)


def test_the_unit_check_and_the_deletion_test_see_a_module_that_does_not_parse(
    root: Path, capsys: pytest.CaptureFixture[str]
):
    """CHK-2: COMPILE01 is a finding of check_unit too, so the unit is not regenerable."""
    put(root, CALC, "def (:\n")
    spec = load_spec(root)
    unit = spec.units[UNIT]
    assert [(f.id, f.path) for f in check_unit(spec, unit)] == [("COMPILE01", CALC)]
    result = deletion_test(spec, UNIT)
    assert result.regenerable is False
    assert [g.id for g in result.gaps] == ["COMPILE01"]
    assert "Verdict: NOT regenerable yet (1 gaps)." in result.markdown
    assert main(["--root", str(root), "deletion-test", "core.calc"]) == 1
    assert "NOT regenerable" in capsys.readouterr().out
    # The record-only findings of the unit come along with it.
    swap(root, CALC_RECORD, 'pace = "fast"\n', "")
    spec = load_spec(root)
    assert sorted(f.id for f in check_unit(spec, spec.units[UNIT])) == [
        "COMPILE01",
        "PACE01",
    ]


def test_a_unit_whose_module_is_missing_or_does_not_parse_keeps_the_record_findings(
    root: Path,
):
    """CHK-2: check_unit still reports what needs only the record and the evaluations."""
    add_unit(root, "faster")
    # core.calc rests on a faster unit it does not use, has no pace and no intent item.
    put(
        root,
        CALC_RECORD,
        'summary = "Adds numbers."\npublic = ["add"]\n'
        'depends_on = ["samplepkg.core.faster"]\n'
        'evaluations = ["tests/test_regen_eval_calc.py"]\n',
    )
    for module in ("missing", "broken"):
        if module == "missing":
            (root / CALC).unlink()
        else:
            put(root, CALC, "def (:\n")
        spec = load_spec(root)
        wanted = {"missing": "COMPILE05", "broken": "COMPILE01"}[module]
        assert [f.id for f in check_unit(spec, spec.units[UNIT])] == [
            "PACE01",
            "INTENT01",
            wanted,
        ], module
    # With a pace of its own that is slower than its dependency: PACE04 as well.
    swap(root, CALC_RECORD, 'public = ["add"]', 'pace = "slow"\npublic = ["add"]')
    spec = load_spec(root)
    assert [f.id for f in check_unit(spec, spec.units[UNIT])] == [
        "INTENT01",
        "PACE04",
        "COMPILE01",
    ]


def test_declared_dependencies_are_neither_compile07_nor_compact04(root: Path):
    """CHK-2: an import named in depends_on is consistent, absolute or relative."""
    put(root, "src/samplepkg/core/other.py", "X = 1\n")
    swap(root, CALC_RECORD, "depends_on = []", 'depends_on = ["samplepkg.core.other"]')
    calc = root / CALC
    original = calc.read_text()
    for imports in (
        "import samplepkg.core.other\n",
        "from samplepkg.core.other import X\n",
        "from .other import X\n",
    ):
        calc.write_text(imports + original)
        assert not {"COMPILE07", "COMPACT04"} & set(ids(root)), imports
    # A package's __init__.py is its own package for relative imports: the record
    # regen/units/core.toml names the package samplepkg.core, whose module is derived.
    (root / CALC_RECORD).rename(root / "regen/units/core.toml")
    put(root, "src/samplepkg/core/__init__.py", "from .other import X\n")
    spec = load_spec(root)
    found = {f.id for f in check_unit(spec, spec.units["samplepkg.core"])}
    assert not {"COMPILE07", "COMPACT04"} & found


def test_an_evaluation_file_that_is_missing_or_does_not_parse(root: Path):
    """CHK-2: EVAL01 for a listed file that does not exist, EVAL02 for one that does not parse."""
    FAULTS["EVAL01"][1](root)
    assert ids(root) == ["EVAL01"]
    put(root, "tests/test_regen_eval_gone.py", "def broken(:\n")
    assert ids(root) == ["EVAL02"]
    put(
        root,
        "tests/test_regen_eval_gone.py",
        "import pytest\npytestmark = pytest.mark.regen\n",
    )
    assert ids(root) == []


def test_consumers_outside_the_tree_are_not_checked(root: Path):
    """CHK-2: external consumers (a free-text ref) cannot be checked: no DELETE02."""
    append(
        root,
        CALC_RECORD,
        '\n[[consumers]]\nref = "other-repo:src/x.py"\nkind = "external"\n',
    )
    append(
        root,
        CALC_RECORD,
        '\n[[consumers]]\nref = "nightly release"\nkind = "external"\n',
    )
    assert findings_of(root) == []


def set_evidence(root: Path, *refs: str) -> None:
    path = root / DECISION
    lines = path.read_text(encoding="utf-8").splitlines()
    listed = ", ".join(f'"{ref}"' for ref in refs)
    lines = [f"evidence = [{listed}]" if x.startswith("evidence") else x for x in lines]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


from conftest import git


@pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")
def test_commit_evidence_must_be_a_commit_of_the_repository(root: Path):
    """CHK-2: PROV04 for a commit that is not in the repository, nothing for one that is."""
    git(root, "init", "-q")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "sample")
    sha = git(root, "rev-parse", "HEAD")
    set_evidence(root, f"commit:{sha}")
    assert check_decisions(load_spec(root), today=TODAY) == []
    set_evidence(root, f"commit:{sha}", f"commit:{'0' * 40}")
    findings = check_decisions(load_spec(root), today=TODAY)
    assert pairs(findings) == [("error", "PROV04")]
    assert "0" * 40 in findings[0].message


def test_kb_and_url_evidence_are_recorded_not_resolved(root: Path):
    """CHK-2: a KB entry is recorded like a url: no finding, whatever the machine holds."""
    set_evidence(root, "KB:entry", "url:https://example.org/x")
    assert check_decisions(load_spec(root), today=TODAY) == []


def test_evidence_prefixes_are_file_commit_kb_and_url(root: Path):
    """CHK-2: PROV05 for an unknown prefix; KB and url entries are accepted, never resolved."""
    set_evidence(root, "file:src/samplepkg/core/calc.py", "url:https://example.org/x")
    assert check_decisions(load_spec(root), today=TODAY) == []
    set_evidence(root, "url:https://example.org/x", "nonsense:x")
    findings = check_decisions(load_spec(root), today=TODAY)
    assert pairs(findings) == [("error", "PROV05")]
    assert "nonsense:x" in findings[0].message


def test_only_an_active_decision_can_be_cited_by_nothing(root: Path):
    """CHK-2: COMPACT06 is for active decisions; a superseded or expired one is history."""
    put(
        root,
        "regen/decisions/old.toml",
        'title = "Old"\ndate = 2026-01-01\ndriver = "d"\ndecision = "x"\n'
        'approved_by = "m"\n',
    )
    spec = load_spec(root)
    assert pairs(check_decisions(spec, today=TODAY)) == [("warning", "COMPACT06")]
    for status in ("superseded", "expired"):
        swap(
            root,
            "regen/decisions/old.toml",
            'approved_by = "m"\n',
            f'approved_by = "m"\nstatus = "{status}"\n',
        )
        assert check_decisions(load_spec(root), today=TODAY) == [], status
        swap(root, "regen/decisions/old.toml", f'status = "{status}"\n', "")


def test_every_prefix_but_the_four_is_prov05(root: Path):
    """CHK-2: `ftp:`, a bare word and a wrong case are PROV05; the four prefixes are not."""
    for ref in ("ftp://example.org/x", "plain text", "File:x", "kb:entry"):
        set_evidence(root, ref)
        findings = check_decisions(load_spec(root), today=TODAY)
        assert pairs(findings) == [("error", "PROV05")], ref
        assert ref in findings[0].message


def test_review_dates_follow_the_reference_date(root: Path):
    """CHK-2: PROV06 once the review date is past, not on the day; `today` is honoured."""
    swap(root, DECISION, "2099-01-01", "2026-10-01")
    spec = load_spec(root)
    assert check_decisions(spec, today=date(2026, 9, 30)) == []
    assert check_decisions(spec, today=date(2026, 10, 1)) == []
    assert pairs(check_decisions(spec, today=date(2026, 10, 2))) == [
        ("warning", "PROV06")
    ]
    # Without a reference date the current date decides.
    assert pairs(check_decisions(spec)) == [("warning", "PROV06")]
    swap(root, DECISION, "2026-10-01", "2099-01-01")
    assert check_decisions(load_spec(root)) == []


def test_the_newest_run_of_the_unit_is_compared(root: Path):
    """CHK-8: PROV08 for the bundle, PROV09 for the module, by the newest run."""
    bundle, module = hashes(root)
    put_run(root, "2026-10-01-a", bundle="0" * 64, module=module)
    (found,) = findings_of(root)
    assert (found.id, found.path) == ("PROV08", "regen/runs/2026-10-01-a/run.toml")
    assert UNIT in found.message
    assert "2026-10-01T10:00:00Z" in found.message
    put_run(root, "2026-10-01-a", bundle=bundle, module="0" * 64)
    assert ids(root) == ["PROV09"]
    put_run(root, "2026-10-01-a", bundle="0" * 64, module="0" * 64)
    assert ids(root) == ["PROV08", "PROV09"]
    # A newer run bound to the current bundle and module silences both.
    put_run(
        root,
        "2026-10-02-b",
        started="2026-10-02T10:00:00Z",
        bundle=bundle,
        module=module,
    )
    assert findings_of(root) == []
    # Editing the module after the run ages the run.
    append(root, CALC, "\n# touched\n")
    assert ids(root) == ["PROV09"]


RULES = "src/samplepkg/core/rules.py"


def depend_on_rules(root: Path, text: str) -> None:
    """Let the unit depend on a module `rules` that holds `text`."""
    put(root, RULES, text)
    swap(root, CALC_RECORD, "depends_on = []", 'depends_on = ["samplepkg.core.rules"]')


def test_the_contract_of_a_dependency_is_part_of_what_a_run_is_bound_to(root: Path):
    """CHK-8: the bundle holds the contracts of the dependencies (CTX-8), so a change of
    a signature is PROV08 and a change of a body is not."""
    depend_on_rules(root, "def check(v: int) -> bool:\n    return v > 0\n")
    bundle, module = hashes(root)
    put_run(root, "2026-10-01-a", bundle=bundle, module=module)
    assert "PROV08" not in ids(root)
    put(root, RULES, "def check(v: int) -> bool:\n    return v >= 0\n")
    assert "PROV08" not in ids(root)
    put(root, RULES, "def check(v: int, strict: bool = False) -> bool:\n    return v\n")
    assert "PROV08" in ids(root)


def test_a_bundle_that_cannot_be_built_gives_no_prov08(root: Path):
    """CHK-8: a dependency that is missing or does not parse stops the bundle, not the
    check; the finding of that file reports it."""
    depend_on_rules(root, "def check(v: int) -> bool:\n    return v > 0\n")
    bundle, module = hashes(root)
    put_run(root, "2026-10-01-a", bundle=bundle, module=module)
    put(root, RULES, "def check(:\n")
    found = ids(root)
    assert "COMPILE01" in found and "PROV08" not in found
    (root / RULES).unlink()
    found = ids(root)
    assert "COMPILE08" in found and "PROV08" not in found


def test_a_depends_on_entry_that_names_nothing_is_compile08(root: Path):
    """CHK-2, CHK-8: a module that does not exist and a name that the module does not
    define are an error of check, as of context; a module and a name that exist are not.
    """
    put(root, "src/samplepkg/core/other.py", "X = 1\n")
    calc = root / CALC
    for entry, imports in (
        ("samplepkg.core.other", "from samplepkg.core import other\n"),
        ("samplepkg.core.other.X", "from samplepkg.core.other import X\n"),
    ):
        calc.write_text(imports + '"""Calculator."""\n')
        swap(root, CALC_RECORD, "depends_on = []", f'depends_on = ["{entry}"]')
        assert "COMPILE08" not in ids(root), entry
        swap(root, CALC_RECORD, f'depends_on = ["{entry}"]', "depends_on = []")
    for entry in (
        "samplepkg.nothere",
        "samplepkg.core.other.Y",
        "samplepkg.core.nothere.name",
        "nowhere",
    ):
        swap(root, CALC_RECORD, "depends_on = []", f'depends_on = ["{entry}"]')
        spec = load_spec(root)
        found = [f for f in check_unit(spec, spec.units[UNIT]) if f.id == "COMPILE08"]
        assert len(found) == 1 and found[0].level == "error", entry
        assert found[0].path == CALC_RECORD
        assert found[0].line == line_of(root, CALC_RECORD, "depends_on")
        assert entry in found[0].message
        swap(root, CALC_RECORD, f'depends_on = ["{entry}"]', "depends_on = []")


def test_an_aborted_run_and_a_run_without_hashes_are_ignored(root: Path):
    """CHK-8: aborted runs, canaries without hashes and runs of other units are no evidence."""
    bundle, module = hashes(root)
    put_run(root, "2026-10-01-ok", bundle=bundle, module=module)
    put_run(
        root,
        "2026-10-02-aborted",
        started="2026-10-02T10:00:00Z",
        status="aborted",
        bundle="0" * 64,
        module="0" * 64,
    )
    put_run(root, "2026-10-03-canary", started="2026-10-03T10:00:00Z")
    put_run(
        root,
        "2026-10-04-other",
        unit="other",
        started="2026-10-04T10:00:00Z",
        bundle="0" * 64,
    )
    assert findings_of(root) == []
    # Without an older run, an aborted one is not compared either.
    (root / "regen/runs/2026-10-01-ok/run.toml").unlink()
    assert findings_of(root) == []


def newest_path(root: Path) -> str:
    """The run that PROV08 names: the newest of the archived runs, which all judge
    another bundle."""
    (found,) = [f for f in findings_of(root) if f.id == "PROV08"]
    return found.path


def test_a_run_without_a_readable_started_is_the_oldest_not_the_newest(root: Path):
    """CHK-8: "unknown", a number, a boolean or no `started` never beat a dated run."""
    put_run(root, "2026-10-01-a", bundle="0" * 64)
    for name, kwargs in [
        ("zz-text", {"started": "unknown"}),
        ("zz-number", {"raw_started": "20261002"}),
        ("zz-bool", {"raw_started": "true"}),
        ("zz-none", {"started": None}),
        ("zz-empty", {"started": ""}),
    ]:
        put_run(root, name, bundle="0" * 64, **kwargs)
        assert newest_path(root) == "regen/runs/2026-10-01-a/run.toml", name
        shutil.rmtree(root / "regen/runs" / name)
    # With nothing dated, the unreadable ones are compared like any other: by path.
    shutil.rmtree(root / "regen/runs/2026-10-01-a")
    put_run(root, "b", started="unknown", bundle="0" * 64)
    put_run(root, "c", started=None, bundle="0" * 64)
    assert newest_path(root) == "regen/runs/c/run.toml"


def test_only_the_started_that_babregen_writes_is_read(root: Path):
    """CHK-8: `YYYY-MM-DDTHH:MM:SSZ` as a string orders runs; every other spelling is unread."""
    put_run(root, "a", started="2026-10-01T10:00:00Z", bundle="0" * 64)
    put_run(root, "b", started="2026-10-02T10:00:00Z", bundle="0" * 64)
    assert newest_path(root) == "regen/runs/b/run.toml"
    # The other spellings are not read, so they are the oldest and never the newest.
    for name, kwargs in [
        ("zz-datetime", {"raw_started": "2026-10-09T10:00:00Z"}),
        ("zz-offset", {"started": "2026-10-09T10:00:00+00:00"}),
        ("zz-naive", {"started": "2026-10-09T10:00:00"}),
        ("zz-date", {"raw_started": "2026-10-09"}),
    ]:
        put_run(root, name, bundle="0" * 64, **kwargs)
        assert newest_path(root) == "regen/runs/b/run.toml", name
    # A record without `status`, or with another one, is not read at all.
    put_run(
        root,
        "zz-nostatus",
        status=None,
        started="2026-10-09T10:00:00Z",
        bundle="0" * 64,
    )
    put_run(
        root,
        "zz-other",
        status="running",
        started="2026-10-09T10:00:00Z",
        bundle="0" * 64,
    )
    assert newest_path(root) == "regen/runs/b/run.toml"


def test_runs_that_started_together_are_told_apart_by_their_path(root: Path):
    """CHK-8: equal `started`: the later path is the newer run, whatever the order of writing."""
    bundle, module = hashes(root)
    put_run(root, "2026-10-01-b", bundle="0" * 64)
    put_run(root, "2026-10-01-a", bundle=bundle, module=module)
    assert newest_path(root) == "regen/runs/2026-10-01-b/run.toml"
    put_run(root, "2026-10-01-c", bundle=bundle, module=module)
    assert findings_of(root) == []


def test_an_unreadable_run_is_prov10_once_whatever_it_names(root: Path):
    """CHK-8: one PROV10 per file, at the file, for every unit and for none."""
    add_unit(root)  # two units: a record read per unit would report twice
    put(root, "regen/runs/2026-10-01-a/run.toml", 'unit = "core.calc"\nx = null\n')
    (root / "regen/runs/2026-10-01-b").mkdir(parents=True)
    (root / "regen/runs/2026-10-01-b/run.toml").write_bytes(b"\xff\xfe\x00")
    put(root, "regen/runs/2026-10-01-c/run.toml", 'unit = "elsewhere"\nx = null\n')
    put(root, "regen/runs/2026-10-01-d/run.toml", "x = \n")
    put_run(
        root, "2026-10-02-core.calc", started="2026-10-02T10:00:00Z", bundle="0" * 64
    )
    findings = findings_of(root)
    unreadable = [(f.level, f.path) for f in findings if f.id == "PROV10"]
    assert unreadable == [
        ("warning", f"regen/runs/2026-10-01-{name}/run.toml") for name in "abcd"
    ]
    # The line of the TOML error is the line of the finding; none where there is none
    # (a file that is not UTF-8).
    assert [f.line for f in findings if f.id == "PROV10"] == [2, None, 2, 1]
    assert [f.id for f in findings if f.id != "PROV10"] == ["PROV08"]


def test_a_missing_or_invalid_pace_loads_and_is_pace01_or_pace02(
    root: Path, capsys: pytest.CaptureFixture[str]
):
    """CHK-9: no exit 2 and no traceback; the bundle and the deletion report still work."""
    swap(root, CALC_RECORD, 'pace = "fast"\n', "")
    spec = load_spec(root)
    (found,) = run_checks(spec, today=TODAY)
    assert (found.id, found.path) == ("PACE01", CALC_RECORD)
    assert found.line == line_of(root, CALC_RECORD, "summary =")
    assert "Pace: none declared." in build_context(spec, UNIT)
    assert deletion_test(spec, UNIT).regenerable is False
    assert main(["--root", str(root), "check"]) == 1
    swap(
        root,
        CALC_RECORD,
        'summary = "Adds numbers."',
        'summary = "Adds numbers."\npace = "warp"',
    )
    spec = load_spec(root)
    (found,) = run_checks(spec, today=TODAY)
    assert (found.id, found.path) == ("PACE02", CALC_RECORD)
    assert found.line == line_of(root, CALC_RECORD, "pace =")
    assert "warp" in found.message
    build_context(spec, UNIT)
    deletion_test(spec, UNIT)
    capsys.readouterr()
    assert main(["--root", str(root), "check"]) == 1
    assert "PACE02" in capsys.readouterr().out
    # the measures are a section of check and have its exit code
    assert main(["--root", str(root), "check", "--measures"]) == 1
    check, measures = capsys.readouterr().out.split("\nmeasures:\n")
    assert "PACE02" in check and "PACE02" not in measures
    assert "| samplepkg.core.calc | warp |" in measures


def test_a_pace_without_a_policy_is_pace03_once_per_pace(root: Path):
    """CHK-9: one finding for each valid pace without a policy, at architecture.toml."""
    add_unit(root, "one", pace='pace = "medium"\n')
    add_unit(root, "two", pace='pace = "medium"\n')
    (found,) = findings_of(root)
    assert (found.id, found.path) == ("PACE03", ARCH)
    assert "medium" in found.message
    assert found.message.endswith(
        "which samplepkg.core.one, samplepkg.core.two declare"
    )
    swap(root, ARCH, 'slow = "review"', 'slow = "review"\nmedium = "tests"')
    assert findings_of(root) == []
    # One unit: the verb agrees.
    swap(root, ARCH, 'medium = "tests"\n', "")
    (root / "regen/units/core.two.toml").unlink()
    (found,) = findings_of(root)
    assert found.message.endswith("which samplepkg.core.one declares")


def test_a_unit_that_depends_on_a_faster_unit_is_pace04(root: Path):
    """CHK-9: slow < medium < fast; a name of the unit (`module.name`) counts as the unit."""
    FAULTS["PACE04"][1](root)
    (found,) = findings_of(root)
    assert (found.id, found.path) == ("PACE04", "regen/units/core.other.toml")
    assert found.line == line_of(root, "regen/units/core.other.toml", "depends_on")
    assert "samplepkg.core.calc" in found.message
    swap(
        root,
        "regen/units/core.other.toml",
        'depends_on = ["samplepkg.core.calc"]',
        'depends_on = ["samplepkg.core.calc.add"]',
    )
    assert ids(root) == ["PACE04"]
    # medium depends on fast: still a faster layer.
    swap(root, ARCH, 'slow = "review"', 'slow = "review"\nmedium = "tests"')
    swap(root, "regen/units/core.other.toml", 'pace = "slow"', 'pace = "medium"')
    assert ids(root) == ["PACE04"]


def test_nested_unit_names_give_one_pace04_for_the_most_specific_unit(root: Path):
    """CHK-9: `sub` and `sub.leaf` are both faster; a dependency on `sub.leaf.X` is one finding."""
    put(root, "src/samplepkg/core/sub/__init__.py", "")
    put(root, "src/samplepkg/core/sub/leaf.py", "X = 1\n")
    for stem in ("sub", "sub.leaf"):
        put(root, f"regen/units/core.{stem}.toml", 'summary = "s"\npace = "fast"\n')
    add_unit(
        root,
        pace='pace = "slow"\n',
        top='depends_on = ["samplepkg.core.sub.leaf.X", "samplepkg.core.sub"]\n',
    )
    found = [f for f in findings_of(root) if f.id == "PACE04"]
    # One per dependency entry, each at the most specific unit that it names.
    assert len(found) == 2
    assert "of samplepkg.core.sub.leaf," in found[0].message
    assert "of samplepkg.core.sub," in found[1].message


def test_a_unit_that_depends_on_an_equal_or_slower_unit_is_not_pace04(root: Path):
    """CHK-9: equal pace, a slower dependency, and a unit or dependency without a valid pace."""
    FAULTS["PACE04"][1](root)
    other = "regen/units/core.other.toml"
    swap(root, other, 'pace = "slow"', 'pace = "fast"')  # equal
    assert findings_of(root) == []
    swap(root, other, 'pace = "fast"', 'pace = "slow"')
    swap(
        root, CALC_RECORD, 'pace = "fast"', 'pace = "warp"'
    )  # no valid pace to compare
    assert ids(root) == ["PACE02"]
    swap(root, CALC_RECORD, 'pace = "warp"\n', "")
    assert ids(root) == ["PACE01"]
    swap(root, other, 'pace = "slow"\n', "")
    assert sorted(ids(root)) == ["PACE01", "PACE01"]


def test_pace04_alone_passes_the_check_and_fails_it_under_strict(root: Path):
    """CHK-9: a slow unit on a faster one is a risk that is shown and stops nothing."""
    FAULTS["PACE04"][1](root)
    found = findings_of(root)
    assert [(f.id, f.level) for f in found] == [("PACE04", "warning")]
    assert exit_code(found) == 0
    assert exit_code(found, strict=True) == 1


def test_a_slower_dependency_is_not_pace04(root: Path):
    """CHK-9: a fast unit may rest on a slow unit."""
    add_unit(root, pace='pace = "slow"\n', tail=DECLARE_CALC_AS_CONSUMER)
    swap(root, CALC_RECORD, "depends_on = []", 'depends_on = ["samplepkg.core.other"]')
    calc = root / CALC
    calc.write_text("from samplepkg.core.other import f\n" + calc.read_text())
    assert findings_of(root) == []


DECLARE_CALC_AS_CONSUMER = (
    f'\n[[consumers]]\nref = "{CALC}"\nkind = "code"\nnote = "uses f"\n'
)


def test_a_consumer_that_uses_a_non_public_name_is_delete03_at_its_line(root: Path):
    """CHK-10: a script is a consumer; a unit test is not judged; an evaluation is EVAL05."""
    put(
        root,
        "scripts/use_it.py",
        "import os\n\nfrom samplepkg.core.calc import _helper\n",
    )
    append(root, CALC_RECORD, DECLARE_USE_IT)
    (found,) = findings_of(root)
    assert (found.id, found.path, found.line) == ("DELETE03", "scripts/use_it.py", 3)
    assert "_helper" in found.message
    # The same import in a unit test of the unit, or an evaluation, is not DELETE03.
    swap(
        root,
        CALC_RECORD,
        "depends_on = []",
        'depends_on = []\nunit_tests = ["tests/test_calc_unit.py"]',
    )
    put(root, "tests/test_calc_unit.py", "from samplepkg.core.calc import _helper\n")
    (root / "scripts/use_it.py").write_text("from samplepkg.core.calc import add\n")
    assert findings_of(root) == []
    FAULTS["EVAL05"][1](root)
    assert ids(root) == ["EVAL05"]


def test_a_declared_consumer_of_kind_test_is_not_exempt_from_delete03(root: Path):
    """CHK-10: only the files in `unit_tests` and `evaluations` are exempt, not every test."""
    put(root, "tests/test_uses_calc.py", "from samplepkg.core.calc import _helper\n")
    append(
        root,
        CALC_RECORD,
        '\n[[consumers]]\nref = "tests/test_uses_calc.py"\nkind = "test"\nnote = "t"\n',
    )
    (found,) = findings_of(root)
    assert (found.id, found.path, found.line) == (
        "DELETE03",
        "tests/test_uses_calc.py",
        1,
    )
    # Listed in unit_tests, the same file is the unit's own test and is not judged.
    swap(
        root,
        CALC_RECORD,
        "depends_on = []",
        'depends_on = []\nunit_tests = ["tests/test_uses_calc.py"]',
    )
    assert ids(root) == []


def test_a_name_that_a_function_rebinds_is_not_the_alias_of_the_unit(root: Path):
    """CHK-10: `def f(calc): calc.size` uses a parameter; the same alias elsewhere is seen."""
    put(
        root,
        "scripts/use_it.py",
        "from samplepkg.core import calc\n\n\n"
        "def f(calc):\n    return calc.size\n\n\n"
        "def g():\n    return calc._hidden\n",
    )
    append(root, CALC_RECORD, DECLARE_USE_IT)
    assert [(f.id, f.line) for f in findings_of(root)] == [("DELETE03", 9)]


def test_delete03_follows_aliases_and_ignores_submodules_dunders_and_documents(
    root: Path,
):
    """CHK-10: `<alias>.X` at the line of the use; a submodule, a dunder, a document: nothing."""
    put(
        root,
        "scripts/use_it.py",
        "from samplepkg.core import calc as c\nimport samplepkg.core.calc\n\n"
        "c._helper()\nsamplepkg.core.calc._other\nc.__doc__\nc.add(1, 2)\n",
    )
    append(root, CALC_RECORD, DECLARE_USE_IT)
    put(root, "docs/guide.qmd", "Use `samplepkg.core.calc._helper` to add numbers.\n")
    found = [(f.id, f.path, f.line) for f in findings_of(root)]
    assert found == [
        ("DELETE03", "scripts/use_it.py", 4),
        ("DELETE03", "scripts/use_it.py", 5),
    ]
    # `leaf` is a submodule of the package unit: not a name of the unit.
    put(root, "src/samplepkg/core/sub/__init__.py", "def g():\n    return 1\n")
    put(root, "src/samplepkg/core/sub/leaf.py", "X = 1\n")
    put(
        root,
        "tests/test_regen_eval_sub.py",
        "import pytest\n\nfrom samplepkg.core.sub import g\n\n"
        "pytestmark = pytest.mark.regen\n\n\ndef test_g():\n    assert g() == 1\n",
    )
    put(
        root,
        "regen/units/core.sub.toml",
        'summary = "Sub."\npace = "fast"\npublic = ["g"]\n'
        'evaluations = ["tests/test_regen_eval_sub.py"]\n\n'
        '[[intent]]\nid = "S-1"\nscope = "g"\ninvariant = "g() == 1"\nreason = "r"\n'
        'evaluations = ["test_g"]\n\n'
        '[[consumers]]\nref = "scripts/use_sub.py"\nkind = "code"\n',
    )
    put(
        root,
        "scripts/use_sub.py",
        "from samplepkg.core.sub import leaf, g\nfrom samplepkg.core.sub import _private\n",
    )
    found = [(f.id, f.path, f.line) for f in findings_of(root) if "use_sub" in f.path]
    assert found == [("DELETE03", "scripts/use_sub.py", 2)]


def put_compact_faults(root: Path) -> None:
    for id_ in ("COMPACT01", "COMPACT05", "COMPACT07", "PROV10", "PROV06", "DELETE01"):
        FAULTS[id_][1](root)


def test_compaction_report_is_the_compact_findings_of_run_checks(root: Path):
    """CHK-11: a filter by ID prefix, in the order of run_checks; nothing else."""
    spec = load_spec(root)
    assert compaction_report(spec) == []
    put_compact_faults(root)
    spec = load_spec(root)
    everything = run_checks(spec)
    report = compaction_report(spec)
    assert report == [f for f in everything if f.id.startswith("COMPACT")]
    assert [f.id for f in report] == ["COMPACT01", "COMPACT05", "COMPACT07"]
    assert {f.id for f in everything} - {f.id for f in report} == {
        "DELETE01",
        "PROV10",
        "PROV06",
    }


def test_the_compact_command_prints_exactly_the_compact_lines_of_check(
    root: Path, capsys: pytest.CaptureFixture[str]
):
    """CHK-11: the same lines, then `regen compact: N candidates`.

    Since 0.26.0 the command is the section ``--compact`` of check: the output of check,
    an empty line, ``compaction candidates:`` and the lines of the command of before.
    """
    put_compact_faults(root)
    code = main(["--root", str(root), "check"])
    check_lines = capsys.readouterr().out.splitlines()
    assert main(["--root", str(root), "check", "--compact"]) == code
    lines = capsys.readouterr().out.splitlines()
    assert lines[: len(check_lines) + 2] == [*check_lines, "", "compaction candidates:"]
    compact_lines = lines[len(check_lines) + 2 :]
    wanted = [line for line in check_lines if " warning COMPACT" in line]
    assert len(wanted) == 3
    assert compact_lines == [*wanted, "regen compact: 3 candidates"]
    assert check_lines[-1].startswith("regen check: ")


def marker_findings(root: Path, source: str) -> list[str]:
    put(root, EVAL_CALC, source)
    return sorted(ids(root))


@pytest.mark.parametrize(
    "body",
    [
        "# pytest.mark.regen\n",
        '"""pytest.mark.regen"""\n',
        'NOTE = "pytest.mark.regen"\n',
        "pytestmark = pytest.mark.slow  # pytest.mark.regen\n",
    ],
)
def test_a_mention_of_the_marker_does_not_mark_an_evaluation_file(
    root: Path, body: str
):
    """CHK-12: the match is on the syntax tree, not on the text."""
    source = (
        "import pytest\n\nfrom samplepkg.core.calc import add\n\n"
        + body
        + "\n\ndef test_add():\n    assert add(2, 3) == 5\n"
    )
    assert marker_findings(root, source) == ["EVAL04"]


@pytest.mark.parametrize(
    "head, decorator",
    [
        ("pytestmark = pytest.mark.regen\n", ""),
        ("pytestmark = pytest.mark.regen()\n", ""),
        ("pytestmark = [pytest.mark.slow, pytest.mark.regen]\n", ""),
        ("pytestmark = (pytest.mark.slow, pytest.mark.regen)\n", ""),
        ("", "@pytest.mark.regen\n"),
    ],
)
def test_a_real_marker_marks_an_evaluation_file(root: Path, head: str, decorator: str):
    """CHK-12: a pytestmark of any of the forms, or a decorator on every test."""
    source = (
        "import pytest\n\nfrom samplepkg.core.calc import add\n\n"
        + head
        + "\n\n"
        + decorator
        + "def test_add():\n    assert add(2, 3) == 5\n"
    )
    assert marker_findings(root, source) == []
    # The decorator on the class counts for its methods.
    klass = (
        "import pytest\n\nfrom samplepkg.core.calc import add\n\n"
        "@pytest.mark.regen\nclass TestAdd:\n    def test_add(self):\n"
        "        assert add(2, 3) == 5\n"
    )
    swap(root, CALC_RECORD, '"test_add"', '"TestAdd::test_add"')
    assert marker_findings(root, klass) == []


def test_a_partly_decorated_file_and_a_file_without_tests_are_not_marked(root: Path):
    """CHK-12: every test must carry the marker, and there must be a test."""
    partly = (
        "import pytest\n\nfrom samplepkg.core.calc import add\n\n"
        "@pytest.mark.regen\ndef test_add():\n    assert add(2, 3) == 5\n\n\n"
        "def test_more():\n    assert add(1, 1) == 2\n"
    )
    swap(root, CALC_RECORD, '["test_add"]', '["test_add", "test_more"]')
    assert marker_findings(root, partly) == ["EVAL04"]
    assert marker_findings(root, "import pytest\n\nX = 1\n") == [
        "EVAL03",
        "EVAL03",
        "EVAL04",
    ]
    assert marker_findings(
        root, "import pytest\n\npytestmark = pytest.mark.regen\n"
    ) == [
        "EVAL03",
        "EVAL03",
    ]


def by_id(root: Path, id_: str) -> list[Finding]:
    return [f for f in findings_of(root) if f.id == id_]


def test_a_misspelled_evaluation_name_gets_the_right_suggestion_and_the_right_line(
    root: Path,
):
    """CHK-14, CHK-6: the name `test_ad` is two lines below the `id` line of its item."""
    swap(
        root,
        CALC_RECORD,
        'evaluations = ["test_add"]',
        'evaluations = [\n    "test_ad",\n]',
    )
    (found,) = by_id(root, "EVAL03")
    assert found.suggestion == "test_add"
    assert found.path == CALC_RECORD
    assert found.line == line_of(root, CALC_RECORD, '"test_ad"')
    assert found.line != line_of(root, CALC_RECORD, 'id = "C-1"')
    assert found.format().endswith(
        "intent C-1: evaluation 'test_ad' not found; a similar name exists: 'test_add'"
    )


def test_a_misspelled_decision_id_gets_a_suggestion_at_the_line_of_the_id(root: Path):
    swap(
        root,
        CALC_RECORD,
        'decisions = ["why-add"]',
        'decisions = [\n    "why-ad",\n]',
    )
    (found,) = by_id(root, "PROV01")
    assert found.suggestion == "why-add"
    assert found.line == line_of(root, CALC_RECORD, '"why-ad"')


def test_a_misspelled_decision_id_of_the_architecture_gets_a_suggestion(root: Path):
    swap(root, ARCH, "decisions = []", 'decisions = ["why-ad"]')
    (found,) = by_id(root, "PROV02")
    assert found.suggestion == "why-add"
    assert found.line == line_of(root, ARCH, "decisions =")


def test_a_misspelled_public_name_gets_a_suggestion_at_the_line_of_the_name(root: Path):
    swap(root, CALC_RECORD, 'public = ["add"]', 'public = [\n    "ad",\n]')
    (found,) = by_id(root, "COMPILE06")
    assert found.suggestion == "add"
    assert found.line == line_of(root, CALC_RECORD, '"ad"')


def test_a_misspelled_dependency_gets_a_suggestion(root: Path):
    put(root, "src/samplepkg/core/other.py", "VALUE_ONE = 1\n")
    calc = root / CALC
    calc.write_text("from samplepkg.core.other import VALUE_ONE\n" + calc.read_text())
    entry = "samplepkg.core.other.VALUE_ONE"
    swap(
        root,
        CALC_RECORD,
        "depends_on = []",
        'depends_on = ["samplepkg.core.oter.VALUE_ONE"]',
    )
    (found,) = by_id(root, "COMPILE08")  # the module is misspelled
    assert found.suggestion == entry
    swap(root, CALC_RECORD, "oter.VALUE_ONE", "other.VALUE_ON")
    (found,) = by_id(root, "COMPILE08")  # the name is misspelled
    assert found.suggestion == entry
    assert found.line == line_of(root, CALC_RECORD, "depends_on")
    swap(root, CALC_RECORD, "other.VALUE_ON", "other.Zebra")
    (found,) = by_id(root, "COMPILE08")
    assert found.suggestion is None


def test_nothing_close_gives_no_suggestion(root: Path):
    append(
        root,
        CALC_RECORD,
        '\n[[intent]]\nid = "C-2"\nscope = "add"\ninvariant = "i"\nreason = "r"\n'
        'evaluations = ["test_gone"]\ndecisions = ["no"]\n',
    )
    (eval03,) = by_id(root, "EVAL03")
    (prov01,) = by_id(root, "PROV01")
    assert eval03.suggestion is None and prov01.suggestion is None
    assert "similar" not in eval03.format() and "similar" not in prov01.format()


def test_format_ends_with_the_suggestion_and_the_message_does_not():
    plain = Finding("error", "EVAL03", "a.toml", 3, "evaluation 'x' not found")
    hinted = Finding("error", "EVAL03", "a.toml", 3, "evaluation 'x' not found", "y")
    assert plain.suggestion is None
    assert plain.format() == "a.toml:3: error EVAL03 evaluation 'x' not found"
    assert hinted.format() == plain.format() + "; a similar name exists: 'y'"
    assert hinted.message == plain.message and hinted != plain


def test_a_wrong_name_is_placed_at_the_line_of_the_name_in_a_multi_line_array(
    root: Path,
):
    """CHK-6: the second of two wrong names is reported at its own line."""
    swap(
        root,
        CALC_RECORD,
        'evaluations = ["test_add"]',
        'evaluations = [\n    "test_add",\n    "test_first",\n    "test_second",\n]',
    )
    lines = sorted(f.line for f in by_id(root, "EVAL03"))
    assert lines == [
        line_of(root, CALC_RECORD, '"test_first"'),
        line_of(root, CALC_RECORD, '"test_second"'),
    ]


def test_prov08_names_the_parts_that_differ_when_the_run_recorded_its_nodes(root: Path):
    """CHK-8: with `inputs.nodes` the message names the differing parts, else none."""
    nodes = unit_nodes(load_spec(root), UNIT)
    bundle, module = hashes(root)
    text = (
        'unit = "core.calc"\nstarted = "2026-10-01T10:00:00Z"\nstatus = "completed"\n'
        f'\n[inputs]\nbundle_sha256 = "{bundle}"\nmodule_sha256 = "{module}"\n'
        f"nodes = {json.dumps(list(nodes))}\n"
        f"nodes_sha256 = {json.dumps(list(nodes.values()))}\n"
    )
    put(root, "regen/runs/2026-10-01-a/run.toml", text)
    assert ids(root) == []
    swap(root, DECISION, "provide add", "provide add, always")
    (found,) = findings_of(root)
    assert found.id == "PROV08"
    assert found.message.endswith("(differs in: decision:why-add (changed))")
    # A run without the lists is compared as before, and no part is named.
    put_run(root, "2026-10-01-a", bundle=bundle, module=module)
    (found,) = findings_of(root)
    assert found.id == "PROV08" and "differs in" not in found.message


# --- CHK-15: evidence records ------------------------------------------------------------

SEEN = (
    'unit = "samplepkg.core.calc"\nintent = "C-1"\ndate = 2026-12-01\n'
    'origin = "a report of a user"\nstatement = "add(2, True) returned 3."\n'
)
WHERE = "regen/evidence/seen.toml"


def evidence_findings(root: Path, text: str, today: date) -> list[tuple]:
    put(root, WHERE, text)
    found = [f for f in run_checks(load_spec(root), today=today) if f.path == WHERE]
    return [(f.level, f.id, f.line) for f in found]


def test_an_evidence_record_in_order_has_no_finding(root):
    """CHK-15: an observation alone reports nothing and changes no other finding."""
    before = run_checks(load_spec(root), today=date(2026, 12, 18))
    assert evidence_findings(root, SEEN, date(2026, 12, 18)) == []
    assert run_checks(load_spec(root), today=date(2026, 12, 18)) == before


def test_evidence_that_names_nothing_known_is_prov11(root):
    """CHK-15: an unknown unit and an unknown intent item are PROV11 at their key."""
    day = date(2026, 12, 18)
    wrong_item = SEEN.replace('"C-1"', '"C-9"')
    assert evidence_findings(root, wrong_item, day) == [("error", "PROV11", 2)]
    wrong_unit = SEEN.replace("core.calc", "core.calcs")
    assert evidence_findings(root, wrong_unit, day) == [("error", "PROV11", 1)]
    finding = next(f for f in run_checks(load_spec(root), today=day) if f.path == WHERE)
    assert finding.suggestion == "samplepkg.core.calc"


def test_evidence_without_an_intent_item_is_in_order_when_its_unit_exists(root):
    """CHK-15: a record that names no intent item has no finding, and its unit is
    still checked."""
    day = date(2026, 12, 18)
    no_item = SEEN.replace('intent = "C-1"\n', "")
    assert "intent" not in no_item
    assert evidence_findings(root, no_item, day) == []
    wrong_unit = no_item.replace("core.calc", "core.calcs")
    assert evidence_findings(root, wrong_unit, day) == [("error", "PROV11", 1)]


def test_observed_evidence_past_its_date_is_prov12_and_settled_evidence_is_not(root):
    """CHK-15: only an observed record is due; the day itself is not past."""
    due = SEEN + "review_after = 2026-12-10\n"
    assert evidence_findings(root, due, date(2026, 12, 10)) == []
    assert evidence_findings(root, due, date(2026, 12, 11)) == [
        ("warning", "PROV12", 6)
    ]
    for status in (
        'status = "dismissed"\nsettled = 2026-12-20\nreason = "no promise"\n',
        'status = "promoted"\nbecame = "C-2"\nsettled = 2026-12-20\n',
    ):
        assert evidence_findings(root, due + status, date(2027, 1, 1)) == []


def test_promoted_evidence_that_became_nothing_is_prov13(root):
    """CHK-15: a promoted record names what it became."""
    day = date(2026, 12, 18)
    promoted = SEEN + 'settled = 2026-12-10\nstatus = "promoted"\n'
    assert evidence_findings(root, promoted, day) == [("error", "PROV13", 7)]
    assert evidence_findings(root, promoted + 'became = " "\n', day) == [
        ("error", "PROV13", 7)
    ]
    assert evidence_findings(root, promoted + 'became = "C-2"\n', day) == []


def test_a_record_whose_status_and_keys_disagree_is_prov16(root):
    """CHK-17: a settled record names the day, a dismissed one the reason, and an
    observed one names neither `settled` nor `became`."""
    day = date(2026, 12, 18)
    promoted = SEEN + 'status = "promoted"\nbecame = "C-1"\n'
    assert evidence_findings(root, promoted, day) == [("error", "PROV16", 6)]
    assert evidence_findings(root, promoted + "settled = 2026-12-10\n", day) == []
    dismissed = SEEN + 'status = "dismissed"\nsettled = 2026-12-10\n'
    assert evidence_findings(root, dismissed, day) == [("error", "PROV16", 6)]
    assert evidence_findings(root, dismissed + 'reason = " "\n', day) == [
        ("error", "PROV16", 6)
    ]
    assert evidence_findings(root, dismissed + 'reason = "no promise"\n', day) == []
    assert evidence_findings(root, SEEN + 'status = "dismissed"\n', day) == [
        ("error", "PROV16", 6),
        ("error", "PROV16", 6),
    ]
    assert evidence_findings(root, SEEN + "settled = 2026-12-10\n", day) == [
        ("error", "PROV16", 6)
    ]
    assert evidence_findings(root, SEEN + 'became = "C-1"\n', day) == [
        ("error", "PROV16", 6)
    ]


def test_evidence_is_no_part_of_the_bundle_and_of_no_node(root):
    """CHK-15: an observation is no authority: the bundle and the nodes do not change."""
    name = "samplepkg.core.calc"
    spec = load_spec(root)
    before = (build_context(spec, name), unit_nodes(spec, name))
    put(root, WHERE, SEEN)
    spec = load_spec(root)
    assert (
        spec.evidence and (build_context(spec, name), unit_nodes(spec, name)) == before
    )


# --- CHK-16: suggestion records ------------------------------------------------------------

DRAFT = "regen/suggestions/draft.toml"


def suggestion_findings(root: Path, text: str) -> list[tuple]:
    put(root, DRAFT, text)
    found = [f for f in run_checks(load_spec(root)) if f.path == DRAFT]
    return [(f.level, f.id, f.line) for f in found]


def test_a_suggestion_record_in_order_has_no_finding(root):
    """CHK-16: an open, a rejected and an accepted suggestion report nothing."""
    before = run_checks(load_spec(root))
    assert suggestion_findings(root, SUGGESTED) == []
    assert run_checks(load_spec(root)) == before
    assert suggestion_findings(root, SUGGESTED + 'status = "rejected"\n') == []
    accepted = SUGGESTED + 'status = "accepted"\nbecame = "C-1"\n'
    assert suggestion_findings(root, accepted) == []


def test_a_suggestion_for_an_unknown_unit_is_prov14(root):
    """CHK-16: an unknown unit is PROV14 at its key, with a similar name."""
    wrong = SUGGESTED.replace("core.calc", "core.calcs")
    assert suggestion_findings(root, wrong) == [("error", "PROV14", 1)]
    finding = next(f for f in run_checks(load_spec(root)) if f.path == DRAFT)
    assert finding.suggestion == "samplepkg.core.calc"


def test_status_and_became_of_a_suggestion_that_disagree_are_prov15(root):
    """CHK-16: accepted needs an intent item of the unit, and only accepted has one."""
    accepted = SUGGESTED + 'status = "accepted"\n'
    assert suggestion_findings(root, accepted) == [("error", "PROV15", 7)]
    assert suggestion_findings(root, accepted + 'became = "C-9"\n') == [
        ("error", "PROV15", 8)
    ]
    assert suggestion_findings(root, SUGGESTED + 'became = "C-1"\n') == [
        ("error", "PROV15", 7)
    ]
    rejected = SUGGESTED + 'status = "rejected"\nbecame = "C-1"\n'
    assert suggestion_findings(root, rejected) == [("error", "PROV15", 8)]


def test_a_suggestion_is_no_part_of_the_bundle_and_of_no_node(root):
    """CHK-16: a suggestion is no authority: the bundle and the nodes do not change."""
    name = "samplepkg.core.calc"
    spec = load_spec(root)
    before = (build_context(spec, name), unit_nodes(spec, name))
    put(root, DRAFT, SUGGESTED)
    spec = load_spec(root)
    assert (
        spec.suggestions
        and (build_context(spec, name), unit_nodes(spec, name)) == before
    )


def test_a_run_with_the_contract_bundle_is_not_compared(root: Path):
    bundle, module = hashes(root)
    put_run(root, "2026-10-01-a", bundle=bundle, module=module)
    put_run(
        root,
        "2026-10-02-b",
        started="2026-10-02T10:00:00Z",
        bundle="0" * 64,
        module=module,
    )
    assert ids(root) == ["PROV08"]
    swap(
        root,
        "regen/runs/2026-10-02-b/run.toml",
        "[inputs]\n",
        '[inputs]\nbundle = "contract"\n',
    )
    assert findings_of(root) == []
