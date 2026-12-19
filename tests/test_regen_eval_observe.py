# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of the unit `observe`: only its public surface is used."""

from __future__ import annotations

import shutil
import stat
import sys
from datetime import date
from pathlib import Path

import pytest

from babregen import load_spec, make_sample_repo
from babregen._tools import ConfigurationError
from babregen.judge import Tally
from babregen.observe import (
    QUEUE_FORMAT,
    Failure,
    Installed,
    Observed,
    installed_package,
    observe_run,
    queue_document,
    signal_key,
    write_failures,
)
from babregen.spec import SpecError, load_evidence
from babregen.write import add_evidence, dismiss_evidence, promote_evidence

pytestmark = pytest.mark.regen

PY = Path(sys.executable)
CALC = "samplepkg.core.calc"
EVALS = "tests/test_regen_eval_calc.py"


@pytest.fixture
def root(tmp_path: Path) -> Path:
    return make_sample_repo(tmp_path / "demo")


def released(root: Path, fault: bool = True) -> Path:
    """A copy of the package outside the repository, as a release that is installed."""
    place = root.parent / "released"
    shutil.copytree(root / "src", place)
    if fault:
        module = place / "samplepkg/core/calc.py"
        module.write_text(
            module.read_text(encoding="utf-8").replace("a + b", "a - b"),
            encoding="utf-8",
        )
    return place


def environment(root: Path, place: Path) -> Path:
    """An interpreter that finds the package of `place` without being told: it stands
    for an environment in which the package is installed."""
    script = root.parent / "python-of-the-environment"
    script.write_text(
        f'#!/bin/sh\nPYTHONPATH="{place}" exec "{PY}" "$@"\n', encoding="utf-8"
    )
    script.chmod(script.stat().st_mode | stat.S_IXUSR)
    return script


def snapshot(root: Path) -> dict[str, bytes]:
    return {
        p.relative_to(root).as_posix(): p.read_bytes()
        for p in sorted(root.rglob("*"))
        if p.is_file() and "__pycache__" not in p.parts
    }


# --- OBS-1: the run against the package that is installed ---------------------------------


def test_a_failed_evaluation_names_its_intent_item_through_the_unit_record(root):
    """OBS-1: the evaluations of the repository run against the package of another
    place, and a failure carries the unit, the item and the names of the evaluations."""
    seen = observe_run(load_spec(root), [], PY, timeout=120, path=released(root))
    assert seen.tallies == {CALC: Tally(0, 1, 0)}
    assert seen.unjudged == () and seen.exit_code == 1
    (failure,) = seen.failures
    assert (failure.unit, failure.intent, failure.evaluations) == (
        CALC,
        "C-1",
        ("test_add",),
    )
    assert "test_add" in failure.statement and "C-1" in failure.statement
    assert failure.signal == signal_key(CALC, "C-1", "", ["test_add"])
    # the source tree was not touched and still passes
    assert "a + b" in (root / "src/samplepkg/core/calc.py").read_text(encoding="utf-8")


def test_a_package_that_keeps_its_promises_has_no_failure(root):
    """OBS-1: no failure, exit code 0, and the run writes nothing."""
    before = snapshot(root)
    place = released(root, fault=False)
    seen = observe_run(load_spec(root), ["core.calc"], PY, timeout=120, path=place)
    assert seen.tallies == {CALC: Tally(1, 0, 0)}
    assert seen.failures == () and seen.exit_code == 0
    assert snapshot(root) == before
    with pytest.raises(SpecError):
        observe_run(load_spec(root), ["core.nothing"], PY, timeout=120, path=place)


def test_failures_are_grouped_by_the_intent_items_that_name_them(root):
    """OBS-1: a parametrised evaluation counts once, an evaluation of two items is a
    failure of both, and one that no item names is a failure without an item."""
    evals = root / EVALS
    evals.write_text(
        evals.read_text(encoding="utf-8")
        + "\n\n@pytest.mark.parametrize('x', [1, 2])\n"
        "def test_zero(x):\n    assert add(x, 0) == x + 0 and add(1, 1) == 2\n"
        "\n\ndef test_unnamed():\n    assert add(1, 1) == 2\n"
        "\n\ndef test_fine():\n    assert True\n",
        encoding="utf-8",
    )
    if "import pytest" not in evals.read_text(encoding="utf-8"):
        evals.write_text(
            "import pytest\n" + evals.read_text(encoding="utf-8"), encoding="utf-8"
        )
    record = root / "regen/units/core.calc.toml"
    text = record.read_text(encoding="utf-8")
    record.write_text(
        text.replace('evaluations = ["test_add"]', 'evaluations = ["test_add", "test_zero"]')
        + '\n[[intent]]\nid = "C-2"\nscope = "add"\ninvariant = "add(x, 0) == x"\n'
        'reason = "zero"\nevaluations = ["test_zero", "test_fine"]\n',
        encoding="utf-8",
    )  # fmt: skip
    seen = observe_run(load_spec(root), [], PY, timeout=120, path=released(root))
    assert [(f.intent, f.evaluations) for f in seen.failures] == [
        ("C-1", ("test_add", "test_zero")),
        ("C-2", ("test_zero",)),
        ("", ("test_unnamed",)),
    ]
    assert "2 of 2" in seen.failures[0].statement
    assert "1 of 2" in seen.failures[1].statement
    assert "no intent item" in seen.failures[2].statement


def test_a_unit_whose_run_has_an_error_is_not_judged(root):
    """OBS-1: an error outside an evaluation says nothing about the package: the unit
    is named as not judged and the exit code is 2."""
    place = released(root, fault=False)
    (place / "samplepkg/core/calc.py").write_text("def other():\n    pass\n")
    seen = observe_run(load_spec(root), [], PY, timeout=120, path=place)
    assert seen.unjudged == (CALC,) and seen.exit_code == 2
    assert seen.failures == () and seen.tallies[CALC].errors == 1
    assert "add" in seen.output[CALC]


# --- OBS-2: which package is observed ------------------------------------------------------


def test_the_source_tree_is_not_observed_unless_it_is_named(root):
    """OBS-2: an environment that imports the package from the source tree is refused,
    a directory that is named on purpose is taken, and a missing package is an error."""
    spec = load_spec(root)
    tree = root / "src"
    found = installed_package(spec, PY, tree)
    assert found.package == "samplepkg" and found.in_source_tree
    assert Path(found.place) == (tree / "samplepkg/__init__.py").resolve()
    editable = environment(root, tree)
    with pytest.raises(ConfigurationError, match="from the source tree"):
        observe_run(spec, [], editable, timeout=120)
    assert observe_run(spec, [], PY, timeout=120, path=tree).exit_code == 0
    with pytest.raises(ConfigurationError, match="does not find the package"):
        observe_run(spec, [], PY, timeout=120)
    with pytest.raises(ConfigurationError, match="cannot start"):
        installed_package(spec, root / "no-such-python")


def test_the_package_of_the_environment_is_observed_without_a_path(root):
    """OBS-2: without a path the package is the one that the interpreter finds, and a
    path setting of pytest does not put the source tree before it."""
    (root / "pytest.ini").write_text(
        (root / "pytest.ini").read_text(encoding="utf-8") + "pythonpath = src\n",
        encoding="utf-8",
    )
    spec = load_spec(root)
    python = environment(root, released(root))
    found = installed_package(spec, python)
    assert not found.in_source_tree and "released" in found.place
    seen = observe_run(spec, [], python, timeout=120)
    assert seen.exit_code == 1 and not seen.from_path
    assert [f.intent for f in seen.failures] == ["C-1"]


# --- OBS-3: the key of a signal -----------------------------------------------------------


def test_the_key_of_a_signal_depends_on_what_failed_and_on_nothing_else():
    """OBS-3: the same failure of the same version has the same key, in any order, and
    another unit, item, version or evaluation has another."""
    key = signal_key(CALC, "C-1", "1.2.0", ["test_b", "test_a"])
    assert key == signal_key(CALC, "C-1", "1.2.0", ["test_a", "test_b", "test_a"])
    assert key.startswith("run:") and len(key) == 20
    others = {
        signal_key("samplepkg.core.other", "C-1", "1.2.0", ["test_a", "test_b"]),
        signal_key(CALC, "C-2", "1.2.0", ["test_a", "test_b"]),
        signal_key(CALC, "", "1.2.0", ["test_a", "test_b"]),
        signal_key(CALC, "C-1", "1.2.1", ["test_a", "test_b"]),
        signal_key(CALC, "C-1", "1.2.0", ["test_a"]),
        signal_key(CALC, "C-1", "1.2.0", ["test_ab"]),
    }
    assert len(others) == 6 and key not in others


# --- OBS-4: the records of a run ----------------------------------------------------------


def test_a_failure_is_written_once_as_an_observed_record_with_its_signal(root):
    """OBS-4: one record for each failure, with the statement of the run, its signal
    and no path of the machine, and a second run of the same version writes none."""
    place = released(root)
    seen = observe_run(load_spec(root), [], PY, timeout=120, path=place)
    ((failure, written, name),) = write_failures(
        load_spec(root), seen, observed_on=date(2026, 12, 1)
    )
    assert written is not None and written.written and written.findings == ()
    record = load_evidence(written.path)
    assert name == record.id == "2026-12-01-calc-c-1"
    assert (record.unit, record.intent, record.status) == (CALC, "C-1", "observed")
    assert (record.statement, record.signal) == (failure.statement, failure.signal)
    assert "babregen observe run" in record.origin and seen.from_path
    assert str(root.parent) not in written.path.read_text(encoding="utf-8")
    before = snapshot(root)
    again = observe_run(load_spec(root), [], PY, timeout=120, path=place)
    assert write_failures(load_spec(root), again) == [(failure, None, name)]
    assert snapshot(root) == before


def test_a_settled_signal_is_not_written_again_and_a_dry_run_writes_nothing(root):
    """OBS-4: a dismissed failure of one version does not come back, a failure without
    an item is a record without one, and a dry run leaves the repository as it is."""
    evals = root / EVALS
    evals.write_text(
        evals.read_text(encoding="utf-8")
        + "\n\ndef test_unnamed():\n    assert add(1, 1) == 2\n",
        encoding="utf-8",
    )
    seen = observe_run(load_spec(root), [], PY, timeout=120, path=released(root))
    before = snapshot(root)
    dry = write_failures(load_spec(root), seen, dry_run=True)
    assert [w is not None and not w.written for _, w, _ in dry] == [True, True]
    assert snapshot(root) == before
    done = write_failures(load_spec(root), seen, observed_on=date(2026, 12, 1))
    assert [load_evidence(w.path).intent for _, w, _ in done] == ["C-1", ""]
    dismiss_evidence(load_spec(root), done[0][2], "the release was withdrawn")
    promote_evidence(load_spec(root), done[1][2], "commit:abc1234")
    before = snapshot(root)
    assert [w for _, w, _ in write_failures(load_spec(root), seen)] == [None, None]
    assert snapshot(root) == before


# --- OBS-5: the queue ---------------------------------------------------------------------


def test_the_queue_lists_the_observed_records_oldest_first_with_their_age(root):
    """OBS-5: the records that wait, by date and id, with the days they wait and the
    mark of a passed review date, and the counts of every status."""
    given = {"origin": "a report of a user", "statement": "add(2, True) returned 3."}
    for name, day, more in (
        ("late", date(2026, 12, 10), {}),
        ("early", date(2026, 12, 1), {"review_after": date(2026, 12, 5)}),
        ("gone", date(2026, 12, 2), {}),
        ("kept", date(2026, 12, 3), {}),
    ):
        add_evidence(
            load_spec(root), "core.calc", evidence_id=name, observed_on=day, **given, **more
        )  # fmt: skip
    dismiss_evidence(
        load_spec(root), "gone", "no promise", settled_on=date(2026, 12, 4)
    )
    promote_evidence(load_spec(root), "kept", "C-1", settled_on=date(2026, 12, 13))
    spec = load_spec(root)
    queue = queue_document(spec, today=date(2026, 12, 20))
    assert queue["format"] == QUEUE_FORMAT and queue["today"] == "2026-12-20"
    assert queue["counts"] == {"observed": 2, "promoted": 1, "dismissed": 1}
    rows = queue["observations"]
    assert [(r["id"], r["days"], r["due"]) for r in rows] == [
        ("early", 19, True),
        ("late", 10, False),
    ]
    assert rows[0]["path"] == "regen/evidence/early.toml" and rows[0]["intent"] == ""
    assert rows[0]["unit"] == CALC and rows[0]["settled"] is None
    every = queue_document(spec, status=None, today=date(2026, 12, 20))
    assert [(r["id"], r["status"], r["days"]) for r in every["observations"]] == [
        ("early", "observed", 19),
        ("gone", "dismissed", 2),
        ("kept", "promoted", 10),
        ("late", "observed", 10),
    ]
    settled = queue_document(spec, status="dismissed", unit="calc")["observations"]
    assert [(r["id"], r["reason"], r["settled"]) for r in settled] == [
        ("gone", "no promise", "2026-12-04")
    ]
    with pytest.raises(SpecError):
        queue_document(spec, unit="core.nothing")


def test_the_records_of_this_unit_are_plain_values():
    """OBS-1, OBS-5: the label of a package and the exit code of a run follow from the
    values, and nothing else."""
    package = Installed("samplepkg", "/x/samplepkg/__init__.py", "", False)
    assert package.label == "samplepkg (no version found)"
    assert Installed("samplepkg", "/x", "1.2.0", False).label == "samplepkg 1.2.0"
    failure = Failure(CALC, "C-1", ("test_add",), "s", "run:0")
    assert Observed(package, {}, (), (), {}).exit_code == 0
    assert Observed(package, {}, (failure,), (), {}).exit_code == 1
    assert Observed(package, {}, (failure,), (CALC,), {}).exit_code == 2
