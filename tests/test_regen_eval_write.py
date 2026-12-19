# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of the unit babregen.write (regen/units/write.toml).

The writers are judged against the loader and the check: every record that a writer
produces must load, the old text of a record must survive an append byte for byte, a failed
step must leave the file as it was, and the hostile inputs (quotes, backslashes, triple
quotes, control characters, a record without a final line break, CRLF, an inline array)
must be refused or written faithfully, never written wrongly.
"""

from __future__ import annotations

import os
import re
import tomllib
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from conftest import UNIT_FILE, UNIT_NAME, ids, write

from babregen import (
    SpecError,
    Written,
    add_consumer,
    add_intent,
    check_unit,
    load_spec,
    new_decision,
    run_checks,
    scaffold_unit,
    write_unit,
)
from babregen.spec import fold, load_decision, load_evidence, load_suggestion, load_unit
from babregen.write import (
    add_evidence,
    add_suggestion,
    dismiss_evidence,
    promote_evidence,
)

pytestmark = pytest.mark.regen

DECISION_ARGS = {
    "title": "Subtraction is provided",
    "driver": "A user asked for it.",
    "decision": "Provide sub next to add.",
    "approved_by": "maintainer",
}
INTENT_ARGS = {
    "scope": "add",
    "invariant": "add(0, x) == x",
    "reason": "zero is the identity",
}


def unit_item(repo: Path, item: str) -> object:
    """The intent item `item` of the sample unit, loaded."""
    unit = load_spec(repo).units[UNIT_NAME]
    return next(i for i in unit.intent if i.id == item)


def snapshot(root: Path) -> dict[str, bytes]:
    """Every file below `root` with its bytes."""
    return {
        p.relative_to(root).as_posix(): p.read_bytes()
        for p in sorted(root.rglob("*"))
        if p.is_file() and "__pycache__" not in p.parts
    }


def add_items(repo: Path, *item_ids: str) -> None:
    """Append intent items with the given ids to the sample unit, by hand."""
    path = repo / UNIT_FILE
    text = path.read_text(encoding="utf-8")
    for item_id in item_ids:
        text += (
            f'\n[[intent]]\nid = "{item_id}"\nscope = "add"\n'
            'invariant = "x"\nreason = "y"\nevaluations = ["test_add"]\n'
        )
    path.write_text(text, encoding="utf-8")


# --- WRT-1: the draft of a module -----------------------------------------------------------


def test_the_draft_of_a_module_loads_and_fails_only_with_intent01(repo):
    (repo / UNIT_FILE).unlink()
    write(repo, "tests/test_calc.py", "from samplepkg.core.calc import add\n")
    spec = load_spec(repo)
    target, text = scaffold_unit(spec, "core.calc", "slow")
    target.write_text(text, encoding="utf-8")
    unit = load_unit(target, spec.architecture)
    assert ids(check_unit(spec, unit)) == ["INTENT01"]
    assert unit.pace == "slow"


def test_the_draft_names_what_the_tree_shows(repo):
    (repo / UNIT_FILE).unlink()
    write(repo, "tests/test_calc.py", "from samplepkg.core.calc import add\n")
    write(repo, "tests/helper.py", "from samplepkg.core.calc import add\n")
    write(repo, "scripts/use_it.py", "from samplepkg.core import calc\n")
    spec = load_spec(repo)
    target, text = scaffold_unit(spec, "core.calc", "fast")
    target.write_text(text, encoding="utf-8")
    unit = load_unit(target, spec.architecture)
    assert unit.summary == "Calculator."
    assert unit.public == ("add",)
    assert unit.unit_tests == ("tests/test_calc.py",)
    kinds = {c.ref: c.kind for c in unit.consumers}
    assert kinds["src/samplepkg/app/main.py"] == "code"
    assert kinds["scripts/use_it.py"] == "code"
    assert kinds["tests/helper.py"] == "test"
    assert "tests/test_regen_eval_calc.py" not in kinds
    assert unit.evaluations == ("tests/test_regen_eval_calc.py",)
    assert kinds["docs/guide.qmd"] == "doc"
    assert not re.search(r"^(unit|path|risk) =", text, re.MULTILINE)


def test_the_evaluation_file_of_the_module_is_an_evaluation_of_the_draft(repo):
    (repo / UNIT_FILE).unlink()
    spec = load_spec(repo)
    target, text = scaffold_unit(spec, "core.calc", "slow")
    target.write_text(text, encoding="utf-8")
    unit = load_unit(target, spec.architecture)
    assert unit.evaluations == ("tests/test_regen_eval_calc.py",)
    assert "tests/test_regen_eval_calc.py" not in [c.ref for c in unit.consumers]
    # Without such a file the draft says where to write one.
    target.unlink()
    (repo / "tests/test_regen_eval_calc.py").unlink()
    _, text = scaffold_unit(load_spec(repo), "core.calc", "slow")
    assert "evaluations = []  # e.g. tests/test_regen_eval_calc.py" in text


def test_the_draft_refuses_what_cannot_be_drafted(repo):
    spec = load_spec(repo)
    with pytest.raises(SpecError, match="already defined"):
        scaffold_unit(spec, "core.calc", "fast")
    with pytest.raises(SpecError, match="pace"):
        scaffold_unit(spec, "app.main", "glacial")
    with pytest.raises(FileNotFoundError):
        scaffold_unit(spec, "core.nope", "fast")
    write(repo, "src/samplepkg/core/broken.py", "def broken(:\n")
    with pytest.raises(SpecError, match="does not parse"):
        scaffold_unit(spec, "core.broken", "fast")
    write(repo, "regen/units/app.main.toml", "mine")  # a file without a loaded unit
    with pytest.raises(SpecError, match="already exists"):
        scaffold_unit(spec, "app.main", "fast")


# --- WRT-2: create ---------------------------------------------------------------------------


def test_write_unit_creates_the_draft_and_returns_the_findings(repo):
    (repo / UNIT_FILE).unlink()
    spec = load_spec(repo)
    expected, text = scaffold_unit(spec, "core.calc", "slow")
    done = write_unit(spec, "core.calc", "slow")
    target, findings = done.path, list(done.findings)
    assert done.created and done.written and done.text == text
    assert target == expected == repo / UNIT_FILE
    assert target.read_text(encoding="utf-8") == text
    assert ids(findings) == ["INTENT01"]


def test_a_create_never_overwrites_an_existing_file(repo, monkeypatch):
    spec = load_spec(repo)
    path = repo / "regen/decisions/why-add.toml"
    before = path.read_bytes()
    with pytest.raises(SpecError, match="already exists"):
        new_decision(spec, "why-add", **DECISION_ARGS)
    assert path.read_bytes() == before
    # A file that appears between the draft and the write is not overwritten either.
    target = repo / "regen/units/app.main.toml"
    target.write_text("mine", encoding="utf-8")
    monkeypatch.setattr(
        "babregen.write.scaffold_unit", lambda *a: (target, "summary = 'x'\n")
    )
    with pytest.raises(SpecError, match="already exists"):
        write_unit(spec, "app.main", "fast")
    assert target.read_text(encoding="utf-8") == "mine"


def test_no_temporary_file_is_left_behind(repo):
    spec = load_spec(repo)
    before = snapshot(repo)
    add_intent(spec, "core.calc", **INTENT_ARGS, evaluations=["test_add"])
    new_decision(spec, "why-sub", **DECISION_ARGS)
    after = snapshot(repo)
    assert set(after) - set(before) == {"regen/decisions/why-sub.toml"}
    with pytest.raises(SpecError):
        add_intent(spec, "core.calc", scope="x", invariant="y", reason="")
    assert snapshot(repo) == after
    assert not [p for p in repo.rglob("*") if p.name.endswith(".tmp")]


# --- WRT-3: append ---------------------------------------------------------------------------


def test_an_append_leaves_the_old_text_byte_identical(repo):
    path = repo / UNIT_FILE
    old = (
        "# a comment on top\n\n"
        + path.read_text(encoding="utf-8").replace(
            'pace = "fast"', 'pace   =   "fast"   # trailing\t comment'
        )
    ) + "\n\n\n# a last comment\n"
    path.write_bytes(old.encode())
    spec = load_spec(repo)
    first = add_intent(spec, "core.calc", **INTENT_ARGS, evaluations=["test_add"])
    after_first = path.read_bytes()
    assert after_first.startswith(old.encode())
    assert after_first == old.encode() + first.text.encode()
    write(repo, "scripts/use_it.py", "from samplepkg.core import calc\n")
    add_consumer(load_spec(repo), "core.calc", "scripts/use_it.py", note="runs add")
    assert path.read_bytes().startswith(after_first)


def test_a_record_without_a_final_newline_gets_one_before_the_blank_line(repo):
    path = repo / UNIT_FILE
    old = path.read_text(encoding="utf-8").rstrip("\n")
    path.write_bytes(old.encode())
    done = add_intent(load_spec(repo), "core.calc", **INTENT_ARGS)
    assert done.text.startswith("\n\n[[intent]]\n")
    assert path.read_bytes().startswith(old.encode() + b"\n\n[[intent]]\n")
    assert unit_item(repo, "C-2").scope == "add"


def test_a_record_that_ends_inside_a_comment_keeps_the_comment(repo):
    path = repo / UNIT_FILE
    old = path.read_text(encoding="utf-8") + "# the last words, no line break"
    path.write_bytes(old.encode())
    add_intent(load_spec(repo), "core.calc", **INTENT_ARGS)
    new = path.read_bytes()
    assert new.startswith(old.encode() + b"\n\n[[intent]]\n")
    assert new.count(b"# the last words, no line break") == 1
    assert unit_item(repo, "C-2").id == "C-2"


def test_a_crlf_record_gets_a_crlf_block(repo):
    path = repo / UNIT_FILE
    old = path.read_text(encoding="utf-8").replace("\n", "\r\n").encode()
    path.write_bytes(old)
    done = add_intent(
        load_spec(repo), "core.calc", scope="add", invariant="x " * 80, reason="y"
    )
    new = path.read_bytes()
    assert new.startswith(old)
    appended = new[len(old) :]
    assert appended.startswith(b"\r\n[[intent]]\r\n")
    assert b"\n" not in appended.replace(b"\r\n", b"")
    assert done.text.encode() == appended
    assert unit_item(repo, "C-2").invariant == ("x " * 80).strip()


def test_an_append_adds_exactly_one_item_to_the_parsed_value(repo):
    path = repo / UNIT_FILE
    old = tomllib.loads(path.read_text(encoding="utf-8"))
    add_intent(load_spec(repo), "core.calc", **INTENT_ARGS, decisions=["why-add"])
    new = tomllib.loads(path.read_text(encoding="utf-8"))
    assert new["intent"][:-1] == old["intent"]
    assert new["intent"][-1] == {**INTENT_ARGS, "id": "C-2", "decisions": ["why-add"]}
    assert {k: v for k, v in new.items() if k != "intent"} == {
        k: v for k, v in old.items() if k != "intent"
    }
    old = new
    write(repo, "scripts/use_it.py", "from samplepkg.core import calc\n")
    add_consumer(load_spec(repo), "core.calc", "scripts/use_it.py")
    new = tomllib.loads(path.read_text(encoding="utf-8"))
    assert new["consumers"][:-1] == old["consumers"]
    assert new["consumers"][-1] == {"ref": "scripts/use_it.py", "kind": "code"}
    assert new["intent"] == old["intent"]


def test_an_inline_array_cannot_take_a_block(repo):
    path = repo / UNIT_FILE
    text = path.read_text(encoding="utf-8")
    head, _, tail = text.partition("[[intent]]")
    _, _, consumers = tail.partition("[[consumers]]")
    inline = (
        'intent = [{id = "C-1", scope = "add", invariant = "x", reason = "y", '
        'evaluations = ["test_add"], decisions = ["why-add"]}]\n'
    )
    path.write_text(head + inline + "\n[[consumers]]" + consumers, encoding="utf-8")
    before = path.read_bytes()
    assert load_spec(repo).units[UNIT_NAME].intent[0].id == "C-1"
    with pytest.raises(SpecError, match="inline array"):
        add_intent(load_spec(repo), "core.calc", **INTENT_ARGS)
    assert path.read_bytes() == before


# --- WRT-4: nothing is written when a step fails; dry run ------------------------------------


def test_a_failed_load_leaves_the_file_byte_identical(repo):
    path = repo / UNIT_FILE
    before = path.read_bytes()
    spec = load_spec(repo)
    for args in (
        {**INTENT_ARGS, "reason": ""},  # an empty required string
        {**INTENT_ARGS, "item_id": "C\n9"},  # a line break in a name
        {**INTENT_ARGS, "reason": "   "},
    ):
        with pytest.raises(SpecError):
            add_intent(spec, "core.calc", **args)
        assert path.read_bytes() == before
    with pytest.raises(SpecError):
        add_consumer(spec, "core.calc", "docs/guide.qmd" + "\n", kind="external")
    assert path.read_bytes() == before


def test_a_read_only_directory_writes_nothing_and_is_an_error(repo):
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        pytest.skip("root can write to a read-only directory")
    spec = load_spec(repo)
    units, decisions = repo / "regen/units", repo / "regen/decisions"
    before = snapshot(repo)
    units.chmod(0o555)
    decisions.chmod(0o555)
    try:
        with pytest.raises(SpecError, match="cannot write"):
            add_intent(spec, "core.calc", **INTENT_ARGS)
        with pytest.raises(SpecError, match="cannot write"):
            new_decision(spec, "why-sub", **DECISION_ARGS)
        assert snapshot(repo) == before
    finally:
        units.chmod(0o755)
        decisions.chmod(0o755)


def test_a_dry_run_writes_nothing_and_returns_the_text_of_the_real_write(repo):
    spec = load_spec(repo)
    before = snapshot(repo)
    dry = add_intent(spec, "core.calc", **INTENT_ARGS, dry_run=True)
    assert (dry.written, dry.findings) == (False, ())
    assert snapshot(repo) == before
    real = add_intent(spec, "core.calc", **INTENT_ARGS)
    assert real.written and real.text == dry.text
    # A decision: the file and, in a repository without the directory, the directory too.
    for child in (repo / "regen/decisions").iterdir():
        child.unlink()
    (repo / "regen/decisions").rmdir()
    spec = load_spec(repo)
    dry = new_decision(spec, "why-sub", **DECISION_ARGS, dry_run=True)
    assert not (repo / "regen/decisions").exists() and dry.created
    real = new_decision(spec, "why-sub", **DECISION_ARGS)
    assert real.text == dry.text
    assert (repo / "regen/decisions/why-sub.toml").read_text(
        encoding="utf-8"
    ) == dry.text


def test_a_dry_run_still_refuses_what_a_write_refuses(repo):
    spec = load_spec(repo)
    before = snapshot(repo)
    with pytest.raises(SpecError, match="already exists"):
        new_decision(spec, "why-add", **DECISION_ARGS, dry_run=True)
    with pytest.raises(SpecError, match="test_ad"):
        add_intent(
            spec, "core.calc", **INTENT_ARGS, evaluations=["test_ad"], dry_run=True
        )
    with pytest.raises(SpecError, match="already declared"):
        add_consumer(spec, "core.calc", "docs/guide.qmd", dry_run=True)
    with pytest.raises(SpecError, match="would not load"):
        add_intent(spec, "core.calc", scope="x", invariant="y", reason="", dry_run=True)
    assert snapshot(repo) == before


# --- WRT-5: prose and values -----------------------------------------------------------------


def test_hostile_text_loads_back_as_given(repo):
    values = {
        "scope": 'He said "hi", then \\ and """ and \'\'\' and a final quote"',
        "invariant": 'back\\slash at the end\\ and a tab\there, "quoted", and '
        + "x" * 100,
        "reason": "Größe — 日本語 😀 and a bell \x07 and a DEL \x7f and C:\\path\\",
    }
    done = add_intent(load_spec(repo), "core.calc", **values)
    assert done.written
    item = unit_item(repo, "C-2")
    assert item.scope == values["scope"]
    assert item.invariant == re.sub(r"[ \t]+", " ", values["invariant"])
    assert item.reason == values["reason"]
    assert not any(
        line.endswith("\\") and not line.endswith("\\\\")
        for line in done.text.splitlines()
    )
    # The same values in a decision (a list of prose, a name).
    new_decision(
        load_spec(repo),
        "why-hostile",
        title=values["scope"],
        driver=values["reason"],
        decision=values["invariant"],
        approved_by='O"Brien \\ "quoted"',
        assumes=[values["scope"], "y" * 150 + ' "z"'],
        alternatives=[(values["reason"], values["scope"])],
    )
    decision = load_decision(repo / "regen/decisions/why-hostile.toml")
    assert decision.approved_by == 'O"Brien \\ "quoted"'
    assert decision.assumes == (values["scope"], "y" * 150 + ' "z"')
    assert decision.alternatives[0].option == values["reason"]


def test_long_prose_is_wrapped_without_a_backslash_or_a_broken_word(repo):
    long_word = "w" * 130
    prose = (
        "A state-of-the-art, non-trivial, well-known invariant that holds for every "
        "implementation of this unit, now and in the future, with "
        + long_word
        + " inside it, "
        "and another sentence of ordinary words to make the paragraph run over several lines."
    )
    done = add_intent(
        load_spec(repo), "core.calc", scope="add", invariant=prose, reason="r"
    )
    lines = done.text.splitlines()
    assert 'invariant = """' in lines
    assert not any(line.endswith("\\") for line in lines)
    assert "state-of-the-art," in done.text and long_word in done.text
    assert all(
        len(line.removesuffix('"""')) <= 96 for line in lines if long_word not in line
    )
    assert unit_item(repo, "C-2").invariant == prose


def test_a_line_break_in_a_name_is_an_error_and_in_prose_is_folded(repo):
    spec = load_spec(repo)
    with pytest.raises(SpecError, match="line break"):
        add_intent(spec, "core.calc", **INTENT_ARGS, item_id="C\n9")
    with pytest.raises(SpecError, match="line break"):
        new_decision(spec, "why-sub", **{**DECISION_ARGS, "approved_by": "a\nb"})
    add_intent(
        spec,
        "core.calc",
        scope="one\ntwo",
        invariant="three\r\nfour  \n   five",
        reason="six",
    )
    item = unit_item(repo, "C-2")
    assert (item.scope, item.invariant) == ("one two", "three four five")


def test_a_blank_line_in_prose_is_an_error(repo):
    spec = load_spec(repo)
    before = snapshot(repo)
    with pytest.raises(SpecError, match="blank line"):
        add_intent(spec, "core.calc", scope="a\n\nb", invariant="i", reason="r")
    with pytest.raises(SpecError, match="blank line"):
        new_decision(spec, "why-sub", **DECISION_ARGS, assumes=["a\n \nb"])
    assert snapshot(repo) == before
    assert fold("a\nb") == "a b"


# --- WRT-6: new_decision ---------------------------------------------------------------------


def test_a_new_decision_is_created_and_loads(repo):
    arch = repo / "regen/architecture.toml"
    arch.write_text(
        "# SPDX-FileCopyrightText: 2026 x\n# SPDX-License-Identifier: MIT\n\n"
        + arch.read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    done = new_decision(
        load_spec(repo),
        "why-sub",
        **DECISION_ARGS,
        evidence=["file:src/samplepkg/core/calc.py", "url:https://example.org/adr"],
        assumes=["integers only"],
        review_after=date(2099, 1, 1),
    )
    path = repo / "regen/decisions/why-sub.toml"
    assert (done.path, done.created, done.written) == (path, True, True)
    text = path.read_text(encoding="utf-8")
    assert text.startswith(
        "# SPDX-FileCopyrightText: 2026 x\n# SPDX-License-Identifier: MIT\n\n"
    )
    assert text.index("title") < text.index("evidence") < text.index("review_after")
    decision = load_decision(path)
    assert decision.id == "why-sub" and decision.status == "active"
    assert decision.title == DECISION_ARGS["title"]
    assert decision.evidence == (
        "file:src/samplepkg/core/calc.py",
        "url:https://example.org/adr",
    )
    assert decision.review_after == date(2099, 1, 1)
    assert "[[alternatives]]" not in text  # nothing was made up


def test_a_decision_id_must_be_a_plain_file_name(repo):
    spec = load_spec(repo)
    before = snapshot(repo)
    for bad in (
        "",
        "a/b",
        "../x",
        "a b",
        ".hidden",
        "x.",
        "a--b",
        "-a",
        "é",
        "a\nb",
        "a.toml/",
    ):
        with pytest.raises(SpecError, match="not a decision id"):
            new_decision(spec, bad, **DECISION_ARGS)
    assert snapshot(repo) == before
    for good in (
        "pilot-gaps-0.13",
        "adr_0001",
        "x",
        "2026-11-28-local-make-workflow",
        "a" * 100,
    ):
        new_decision(spec, good, **DECISION_ARGS)
        assert load_decision(repo / f"regen/decisions/{good}.toml").id == good


def test_a_decision_refuses_an_existing_file_an_unknown_evidence_prefix_and_a_missing_file(
    repo,
):
    spec = load_spec(repo)
    before = snapshot(repo)
    with pytest.raises(SpecError, match="already exists"):
        new_decision(spec, "why-add", **DECISION_ARGS)
    with pytest.raises(SpecError, match="unknown prefix") as raised:
        new_decision(spec, "why-sub", **DECISION_ARGS, evidence=["fil:src/x.py"])
    assert "file:" in str(raised.value)
    with pytest.raises(SpecError, match="does not exist") as raised:
        new_decision(
            spec,
            "why-sub",
            **DECISION_ARGS,
            evidence=["file:src/samplepkg/core/calcs.py"],
        )
    assert raised.value.suggestion == "file:src/samplepkg/core/calc.py"
    with pytest.raises(SpecError, match="2 problems"):
        new_decision(
            spec, "why-sub", **DECISION_ARGS, evidence=["foo:bar", "file:nowhere.py"]
        )
    with pytest.raises(SpecError, match="given twice"):
        new_decision(spec, "why-sub", **DECISION_ARGS, evidence=["url:a", "url:a"])
    with pytest.raises(SpecError, match="status"):
        new_decision(spec, "why-sub", **DECISION_ARGS, status="dead")
    assert snapshot(repo) == before


def test_a_decision_without_a_required_text_is_an_error_and_nothing_is_written(repo):
    spec = load_spec(repo)
    before = snapshot(repo)
    for key in DECISION_ARGS:
        with pytest.raises(SpecError, match="would not load"):
            new_decision(spec, "why-sub", **{**DECISION_ARGS, key: "  "})
    assert snapshot(repo) == before


def test_a_decision_takes_the_date_and_the_status_it_is_given_and_today_by_default(
    repo,
):
    spec = load_spec(repo)
    start = datetime.now(UTC).date()
    new_decision(spec, "why-today", **DECISION_ARGS)
    assert load_decision(repo / "regen/decisions/why-today.toml").date in {
        start,
        datetime.now(UTC).date(),
    }
    new_decision(
        spec,
        "why-then",
        **DECISION_ARGS,
        decided_on=date(2025, 3, 4),
        status="superseded",
    )
    decision = load_decision(repo / "regen/decisions/why-then.toml")
    assert (decision.date, decision.status) == (date(2025, 3, 4), "superseded")


def test_alternatives_are_written_in_pairs(repo):
    new_decision(
        load_spec(repo),
        "why-sub",
        **DECISION_ARGS,
        alternatives=[("keep a copy", "it drifts"), ("use numpy", "a dependency")],
    )
    decision = load_decision(repo / "regen/decisions/why-sub.toml")
    assert [(a.option, a.rejected_because) for a in decision.alternatives] == [
        ("keep a copy", "it drifts"),
        ("use numpy", "a dependency"),
    ]


# --- WRT-7: add_intent -----------------------------------------------------------------------


# --- WRT-10: new_decision with cite -----------------------------------------------------------


def _decisions_line(repo: Path, line: str) -> bytes:
    """Give the architecture of the sample this line for ``decisions``; return the bytes."""
    arch = repo / "regen/architecture.toml"
    text = arch.read_text(encoding="utf-8")
    assert "decisions = []\n" in text
    arch.write_text(text.replace("decisions = []\n", line, 1), encoding="utf-8")
    return arch.read_bytes()


@pytest.mark.parametrize(
    ("line", "wanted"),
    [
        ("decisions = []\n", 'decisions = ["why-sub"]\n'),
        ('decisions = ["why-add"]\n', 'decisions = ["why-add", "why-sub"]\n'),
        (
            'decisions = ["why-add",]  # the protocol\n',
            'decisions = ["why-add", "why-sub"]  # the protocol\n',
        ),
        ('decisions=[ "why-add" ]\r\n', 'decisions=[ "why-add", "why-sub"]\r\n'),
    ],
)
def test_cite_adds_the_id_to_the_one_line_list_and_changes_no_other_byte(
    repo, line, wanted
):
    before = _decisions_line(repo, line)
    done = new_decision(load_spec(repo), "why-sub", **DECISION_ARGS, cite=True)
    after = (repo / "regen/architecture.toml").read_bytes()
    assert after == before.replace(line.encode(), wanted.encode(), 1)
    assert after.count(b"why-sub") == 1
    assert done.path == repo / "regen/decisions/why-sub.toml" and done.written
    assert done.next == (
        "it is cited in `decisions` of regen/architecture.toml; run babregen check"
    )
    # The record is cited, so the check has nothing to say about it.
    assert done.findings == ()
    assert load_spec(repo).architecture.decisions[-1] == "why-sub"


def test_without_cite_the_architecture_stays_and_the_check_names_the_record(repo):
    before = (repo / "regen/architecture.toml").read_bytes()
    done = new_decision(load_spec(repo), "why-sub", **DECISION_ARGS)
    assert (repo / "regen/architecture.toml").read_bytes() == before
    assert [f.id for f in done.findings] == ["COMPACT06"]
    assert "cite it from an intent item" in done.next


@pytest.mark.parametrize(
    "line",
    [
        'decisions = [\n    "why-add",\n]\n',  # the list is not on one line
        "",  # no list, and the file has tables
    ],
)
def test_cite_refuses_a_list_it_cannot_edit_before_the_record_is_created(repo, line):
    _decisions_line(repo, line)
    before = snapshot(repo)
    with pytest.raises(SpecError, match="--cite cannot add 'why-sub'") as caught:
        new_decision(load_spec(repo), "why-sub", **DECISION_ARGS, cite=True)
    assert "Nothing was written" in str(caught.value)
    assert snapshot(repo) == before


def test_cite_changes_only_the_list_and_not_a_line_that_looks_like_it(repo):
    arch = repo / "regen/architecture.toml"
    text = arch.read_text(encoding="utf-8")
    arch.write_text(
        text.replace(
            "decisions = []\n",
            'note = """\ndecisions = ["x"]\n"""\ndecisions = []\n',
            1,
        ),
        encoding="utf-8",
    )
    before = snapshot(repo)
    # Two lines match the form of the list: the writer does not guess which one it is.
    with pytest.raises(SpecError):
        new_decision(load_spec(repo), "why-sub", **DECISION_ARGS, cite=True)
    assert snapshot(repo) == before


def test_cite_in_a_dry_run_writes_nothing_and_still_refuses(repo):
    before = snapshot(repo)
    done = new_decision(
        load_spec(repo), "why-sub", **DECISION_ARGS, cite=True, dry_run=True
    )
    assert not done.written and snapshot(repo) == before
    assert (
        done.text
        == new_decision(load_spec(repo), "why-sub", **DECISION_ARGS, dry_run=True).text
    )
    _decisions_line(repo, "decisions = [\n]\n")
    with pytest.raises(SpecError, match="--cite cannot add"):
        new_decision(
            load_spec(repo), "why-sub", **DECISION_ARGS, cite=True, dry_run=True
        )


def test_cite_of_an_id_that_the_list_names_already_leaves_the_architecture(repo):
    before = _decisions_line(repo, 'decisions = ["why-sub"]\n')
    done = new_decision(load_spec(repo), "why-sub", **DECISION_ARGS, cite=True)
    assert done.written and done.findings == ()
    assert (repo / "regen/architecture.toml").read_bytes() == before


def test_the_default_intent_id_is_the_dominant_prefix_plus_the_highest_number(repo):
    add_items(repo, "CLI-1", "CLI-4", "CLI-2", "X-9")
    # C-1 (sample), CLI-1, CLI-4, CLI-2, X-9: CLI is the dominant prefix.
    done = add_intent(load_spec(repo), "core.calc", **INTENT_ARGS)
    assert 'id = "CLI-5"' in done.text
    (repo / UNIT_FILE).write_text(
        (repo / UNIT_FILE)
        .read_text(encoding="utf-8")
        .split('\n[[intent]]\nid = "CLI-1"')[0],
        encoding="utf-8",
    )
    add_items(repo, "CAL-007", "CAL-3", "B-1")
    assert (
        'id = "CAL-008"' in add_intent(load_spec(repo), "core.calc", **INTENT_ARGS).text
    )


def test_a_prefix_that_is_a_prefix_of_another_is_not_confused_with_it(repo):
    path = repo / UNIT_FILE
    base = path.read_text(encoding="utf-8")
    add_items(repo, "CAL-1", "CAL-2", "CALC-7")
    assert (
        'id = "CAL-3"'
        in add_intent(load_spec(repo), "core.calc", **INTENT_ARGS, dry_run=True).text
    )
    path.write_text(base, encoding="utf-8")
    add_items(repo, "CALC-1", "CALC-2", "CAL-8")
    assert (
        'id = "CALC-3"'
        in add_intent(load_spec(repo), "core.calc", **INTENT_ARGS, dry_run=True).text
    )
    # No dominant prefix: the first one seen wins, the sample's C-.
    path.write_text(base, encoding="utf-8")
    add_items(repo, "D-1")
    assert (
        'id = "C-2"'
        in add_intent(load_spec(repo), "core.calc", **INTENT_ARGS, dry_run=True).text
    )


def test_the_first_item_gets_the_prefix_of_new_unit(repo):
    path = repo / UNIT_FILE
    text = path.read_text(encoding="utf-8")
    path.write_text(
        text.split("[[intent]]")[0]
        + "[[consumers]]"
        + text.split("[[consumers]]", 1)[1],
        encoding="utf-8",
    )
    assert not load_spec(repo).units[UNIT_NAME].intent
    done = add_intent(load_spec(repo), "core.calc", **INTENT_ARGS)
    assert 'id = "CAL-1"' in done.text  # the first three letters of the module, as unit
    assert unit_item(repo, "CAL-1").scope == "add"


def test_a_given_id_that_exists_is_an_error(repo):
    before = (repo / UNIT_FILE).read_bytes()
    with pytest.raises(SpecError, match="'C-1' already exists"):
        add_intent(load_spec(repo), "core.calc", **INTENT_ARGS, item_id="C-1")
    assert (repo / UNIT_FILE).read_bytes() == before
    done = add_intent(load_spec(repo), "core.calc", **INTENT_ARGS, item_id="OWN-1")
    assert 'id = "OWN-1"' in done.text


def test_evaluations_and_decisions_must_exist_and_all_wrong_names_are_reported_with_suggestions(
    repo,
):
    spec = load_spec(repo)
    before = (repo / UNIT_FILE).read_bytes()
    with pytest.raises(SpecError) as one:
        add_intent(spec, "core.calc", **INTENT_ARGS, evaluations=["test_ad"])
    assert one.value.suggestion == "test_add"
    assert str(one.value).endswith("; a similar name exists: 'test_add'")
    with pytest.raises(SpecError) as two:
        add_intent(spec, "core.calc", **INTENT_ARGS, decisions=["why-ad"])
    assert two.value.suggestion == "why-add"
    with pytest.raises(SpecError) as many:
        add_intent(
            spec,
            "core.calc",
            **INTENT_ARGS,
            evaluations=["test_ad", "test_nothing_like_it", "test_add"],
            decisions=["why-ad"],
        )
    message = str(many.value)
    assert "3 problems" in message
    assert "'test_ad'" in message and "similar name exists: 'test_add'" in message
    assert "'test_nothing_like_it'" in message and "'why-ad'" in message
    assert "similar name exists: 'why-add'" in message
    with pytest.raises(SpecError, match="given twice"):
        add_intent(
            spec, "core.calc", **INTENT_ARGS, evaluations=["test_add", "test_add"]
        )
    with pytest.raises(SpecError, match="unknown unit"):
        add_intent(spec, "core.cal", **INTENT_ARGS)
    assert (repo / UNIT_FILE).read_bytes() == before


def test_a_unit_without_an_evaluation_file_says_so_and_names_the_record(repo):
    text = (repo / UNIT_FILE).read_text(encoding="utf-8")
    assert 'evaluations = ["tests/test_regen_eval_calc.py"]' in text
    (repo / UNIT_FILE).write_text(
        text.replace(
            'evaluations = ["tests/test_regen_eval_calc.py"]', "evaluations = []"
        ),
        encoding="utf-8",
    )
    before = (repo / UNIT_FILE).read_bytes()
    spec = load_spec(repo)
    for names in (["test_add"], ["test_add", "test_sub"]):
        with pytest.raises(SpecError) as caught:
            add_intent(spec, "core.calc", **INTENT_ARGS, evaluations=names)
        message = str(caught.value)
        assert "lists no evaluation file" in message
        assert UNIT_FILE in message and "'test_add'" in message
        assert "is not defined" not in message and "problems" not in message
    assert (repo / UNIT_FILE).read_bytes() == before
    # An item without an evaluation is still written, as before.
    assert "evaluations" not in add_intent(spec, "core.calc", **INTENT_ARGS).text


def test_an_added_item_has_the_keys_it_was_given_and_nothing_else(repo):
    spec = load_spec(repo)
    bare = add_intent(spec, "core.calc", **INTENT_ARGS)
    assert "evaluations" not in bare.text and "decisions" not in bare.text
    assert "evaluation" in bare.next and "INTENT02" in {f.id for f in bare.findings}
    half = add_intent(
        load_spec(repo), "core.calc", **INTENT_ARGS, evaluations=["test_add"]
    )
    assert 'evaluations = ["test_add"]' in half.text and "decisions" not in half.text
    assert "decision" in half.next
    full = add_intent(
        load_spec(repo),
        "core.calc",
        **INTENT_ARGS,
        evaluations=["test_add"],
        decisions=["why-add"],
    )
    assert full.next == "run babregen check"
    item = unit_item(repo, "C-4")
    assert (item.evaluations, item.decisions) == (("test_add",), ("why-add",))


# --- WRT-8: add_consumer ---------------------------------------------------------------------


def test_a_consumer_gets_the_kind_that_new_unit_infers(repo):
    for ref in (
        "scripts/use_it.py",
        "tests/test_extra.py",
        "README.md",
        "src/samplepkg/app/__init__.py",
        "tools/build.py",
        "docs/extra.qmd",
    ):
        write(repo, ref, "")
    kinds = {
        ref: re.search(
            r'kind = "(\w+)"',
            add_consumer(load_spec(repo), "core.calc", ref, dry_run=True).text,
        )[1]
        for ref in (
            "scripts/use_it.py",
            "tests/test_extra.py",
            "README.md",
            "src/samplepkg/app/__init__.py",
            "tools/build.py",
            "docs/extra.qmd",
        )
    }
    assert kinds == {
        "scripts/use_it.py": "code",
        "tests/test_extra.py": "test",
        "README.md": "doc",
        "src/samplepkg/app/__init__.py": "code",
        "tools/build.py": "code",
        "docs/extra.qmd": "doc",
    }
    done = add_consumer(load_spec(repo), "core.calc", "scripts/use_it.py", kind="test")
    assert 'kind = "test"' in done.text


def test_an_external_consumer_is_free_text(repo):
    done = add_consumer(
        load_spec(repo),
        "core.calc",
        "spotforecast2-safe:regen/runs/",
        kind="external",
        note="archived runs name the unit",
    )
    consumer = load_spec(repo).units[UNIT_NAME].consumers[-1]
    assert (consumer.ref, consumer.kind) == (
        "spotforecast2-safe:regen/runs/",
        "external",
    )
    assert done.findings == () or ids(done.findings) == []
    with pytest.raises(SpecError, match="already declared"):
        add_consumer(
            load_spec(repo),
            "core.calc",
            "spotforecast2-safe:regen/runs/",
            kind="external",
        )


def test_a_declared_or_missing_ref_is_an_error_with_a_similar_path(repo):
    spec = load_spec(repo)
    before = snapshot(repo)
    with pytest.raises(SpecError, match="already declared as a consumer"):
        add_consumer(spec, "core.calc", "docs/guide.qmd")
    with pytest.raises(SpecError, match="already declared as an evaluation file"):
        add_consumer(spec, "core.calc", "tests/test_regen_eval_calc.py")
    with pytest.raises(SpecError, match="does not exist") as raised:
        add_consumer(spec, "core.calc", "docs/guid.qmd")
    assert raised.value.suggestion == "docs/guide.qmd"
    assert str(raised.value).endswith("a similar name exists: 'docs/guide.qmd'")
    with pytest.raises(SpecError, match="does not exist") as raised:
        add_consumer(spec, "core.calc", "nowhere/at_all.py")
    assert raised.value.suggestion is None
    for bad in ("../outside.py", "/etc/passwd", "./docs/guide.qmd", "docs//guide.qmd"):
        with pytest.raises(SpecError, match="plain form"):
            add_consumer(spec, "core.calc", bad)
    assert snapshot(repo) == before


def test_a_consumer_without_a_note_has_none_and_says_so_in_next(repo):
    write(repo, "scripts/use_it.py", "from samplepkg.core import calc\n")
    done = add_consumer(load_spec(repo), "core.calc", "scripts/use_it.py")
    assert "note" not in done.text and "`note`" in done.next
    write(repo, "scripts/other.py", "from samplepkg.core import calc\n")
    done = add_consumer(
        load_spec(repo), "core.calc", "scripts/other.py", note="runs add on every call"
    )
    assert 'note = "runs add on every call"' in done.text
    assert done.next == "run babregen check"


# --- WRT-9: the report -----------------------------------------------------------------------


def test_the_report_is_wrote_then_next_then_the_findings(repo):
    write(repo, "scripts/use_it.py", "from samplepkg.core import calc\n")
    spec = load_spec(repo)
    done = add_intent(spec, "core.calc", **INTENT_ARGS)
    assert isinstance(done, Written)
    lines = done.report(repo).splitlines()
    fresh = load_spec(repo)
    expected = [f.format() for f in check_unit(fresh, fresh.units[UNIT_NAME])]
    assert lines[0] == "wrote regen/units/core.calc.toml"
    assert lines[1] == f"next: {done.next}"
    assert lines[2] == "still open (babregen check will report):"
    assert lines[3:] == expected and expected  # DELETE01 and INTENT02 are open
    decision = new_decision(load_spec(repo), "why-sub", **DECISION_ARGS)
    lines = decision.report(repo).splitlines()
    assert lines[0] == "wrote regen/decisions/why-sub.toml"
    assert lines[1].startswith("next: cite it")
    assert lines[2] == "still open (babregen check will report):"
    assert [line.split()[1] for line in lines[3:]] == ["warning"]
    assert "COMPACT06" in lines[3]


def test_a_new_file_has_the_permissions_of_an_ordinary_file_and_a_replaced_one_keeps_its_own(
    repo,
):
    umask = os.umask(0)
    os.umask(umask)
    new_decision(load_spec(repo), "why-sub", **DECISION_ARGS)
    created = repo / "regen/decisions/why-sub.toml"
    assert created.stat().st_mode & 0o777 == 0o666 & ~umask
    record = repo / UNIT_FILE
    record.chmod(0o640)
    add_intent(load_spec(repo), "core.calc", **INTENT_ARGS)
    assert record.stat().st_mode & 0o777 == 0o640


# --- the review of the writers ---------------------------------------------------------------


def test_no_temporary_file_is_left_behind_when_the_commit_step_fails(repo, monkeypatch):
    spec = load_spec(repo)
    before = snapshot(repo)

    def refuse(*args, **kwargs):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr("babregen.write.os.replace", refuse)
    with pytest.raises(SpecError, match="cannot write"):
        add_intent(spec, "core.calc", **INTENT_ARGS)
    assert snapshot(repo) == before
    monkeypatch.undo()

    def collide(source, target):
        raise FileExistsError(17, "File exists", target)

    monkeypatch.setattr("babregen.write.os.link", collide)
    with pytest.raises(SpecError, match="already exists"):
        new_decision(spec, "why-sub", **DECISION_ARGS)
    assert snapshot(repo) == before
    assert not [p for p in repo.rglob("*") if p.name.endswith(".tmp")]


def test_a_symbolic_link_to_a_record_stays_a_link_and_the_target_gets_the_block(repo):
    record = repo / UNIT_FILE
    store = repo / "store"
    store.mkdir()
    real = store / "core.calc.toml"
    real.write_bytes(record.read_bytes())
    record.unlink()
    record.symlink_to(real)
    before = real.read_bytes()
    done = add_intent(load_spec(repo), "core.calc", **INTENT_ARGS)
    assert record.is_symlink() and record.resolve() == real.resolve()
    assert real.read_bytes() == before + done.text.encode()
    assert unit_item(repo, "C-2").scope == "add"


def test_a_record_that_is_not_writable_is_refused(repo):
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        pytest.skip("root can write to a read-only file")
    record = repo / UNIT_FILE
    before = record.read_bytes()
    record.chmod(0o444)
    try:
        with pytest.raises(SpecError, match="is read-only"):
            add_intent(load_spec(repo), "core.calc", **INTENT_ARGS)
        with pytest.raises(SpecError, match="is read-only"):
            add_intent(load_spec(repo), "core.calc", **INTENT_ARGS, dry_run=True)
    finally:
        record.chmod(0o644)
    assert record.read_bytes() == before


def test_an_over_long_decision_id_is_an_error_and_not_a_traceback(repo):
    import babregen.write as write_module

    spec = load_spec(repo)
    for too_long in ("a" * 101, "a" * 300):
        with pytest.raises(SpecError, match="not a decision id"):
            new_decision(spec, too_long, **DECISION_ARGS)
    # Below the cap of the id, a file system can still refuse a name: that is a SpecError too.
    name = "a" * 300 + ".toml"
    target = repo / "regen/decisions" / name
    with pytest.raises(SpecError, match="cannot"):
        write_module._create(target, "x = 1\n", name, lambda path: None, False)
    assert not target.exists()


def test_the_block_takes_the_line_ending_of_the_last_line_of_a_mixed_record(repo):
    path = repo / UNIT_FILE
    lines = path.read_text(encoding="utf-8").splitlines()
    first = "\r\n".join(lines[:-3]) + "\r\n"
    last = "\n".join(lines[-3:]) + "\n"
    path.write_bytes((first + last).encode())
    done = add_intent(load_spec(repo), "core.calc", **INTENT_ARGS)
    assert "\r" not in done.text and done.text.startswith("\n[[intent]]\n")
    crlf_last = "\n".join(lines[:-3]) + "\n" + "\r\n".join(lines[-3:]) + "\r\n"
    path.write_bytes(crlf_last.encode())
    done = add_intent(load_spec(repo), "core.calc", **INTENT_ARGS)
    assert done.text.startswith("\r\n[[intent]]\r\n") and "\n" not in done.text.replace(
        "\r\n", ""
    )


def test_a_value_that_cannot_be_kept_is_refused_with_its_key(repo):
    before = snapshot(repo)
    with pytest.raises(SpecError) as raised:
        add_intent(
            load_spec(repo),
            "core.calc",
            scope="s",
            invariant="word\x0bword " * 40,
            reason="r",
        )
    message = str(raised.value)
    assert "'invariant'" in message and "{" not in message and "word" not in message
    assert snapshot(repo) == before


def test_evidence_needs_a_value_and_a_review_date_after_the_decision_date(repo):
    spec = load_spec(repo)
    for bad in ("commit:", "url:   ", "KB:"):
        with pytest.raises(SpecError, match="nothing after the prefix"):
            new_decision(spec, "why-sub", **DECISION_ARGS, evidence=[bad])
    for review in (date(2026, 1, 1), date(2025, 12, 31)):
        with pytest.raises(SpecError, match="must be later"):
            new_decision(
                spec,
                "why-sub",
                **DECISION_ARGS,
                decided_on=date(2026, 1, 1),
                review_after=review,
            )
    with pytest.raises(SpecError, match="must be later"):
        new_decision(spec, "why-sub", **DECISION_ARGS, review_after=date(2000, 1, 1))
    done = new_decision(
        spec,
        "why-sub",
        **DECISION_ARGS,
        decided_on=date(2026, 1, 1),
        review_after=date(2026, 1, 2),
    )
    assert done.written


def test_a_file_that_leads_out_of_the_repository_is_not_evidence_or_a_consumer(
    repo, tmp_path
):
    outside = tmp_path / "outside.py"
    outside.write_text("x = 1\n")
    (repo / "escape.py").symlink_to(outside)
    spec = load_spec(repo)
    with pytest.raises(SpecError, match="leads out of the repository"):
        new_decision(spec, "why-sub", **DECISION_ARGS, evidence=["file:escape.py"])
    with pytest.raises(SpecError, match="leads out of the repository"):
        add_consumer(spec, "core.calc", "escape.py")


def test_a_directory_the_unit_record_and_a_second_spelling_are_not_consumers(repo):
    (repo / "scripts").mkdir()
    if not (
        repo / "docs/Guide.qmd"
    ).exists():  # a case-sensitive file system: use a link
        (repo / "docs/Guide.qmd").symlink_to(repo / "docs/guide.qmd")
    spec = load_spec(repo)
    before = snapshot(repo)
    with pytest.raises(SpecError, match="is not a file"):
        add_consumer(spec, "core.calc", "scripts")
    with pytest.raises(SpecError, match="record of samplepkg.core.calc itself"):
        add_consumer(spec, "core.calc", "regen/units/core.calc.toml")
    with pytest.raises(
        SpecError, match="already declared as a consumer of .*as 'docs/guide.qmd'"
    ):
        add_consumer(spec, "core.calc", "docs/Guide.qmd")
    assert snapshot(repo) == before


# --- WRT-11: add_evidence ----------------------------------------------------------------


def test_add_evidence_writes_a_record_that_loads_and_names_the_item(repo):
    """WRT-11: the record is created below regen/evidence/ under a name built from the
    date, the unit and the item, and it loads as an observed record."""
    done = add_evidence(
        load_spec(repo),
        "core.calc",
        "C-1",
        origin="a report of a user",
        statement="add(2, True) returned 3.",
        observed_on=date(2026, 12, 1),
        review_after=date(2027, 6, 1),
    )
    assert done.path == repo / "regen/evidence/2026-12-01-calc-c-1.toml"
    assert done.created and done.written and done.findings == ()
    seen = load_evidence(done.path)
    assert (seen.unit, seen.intent, seen.status) == (
        "samplepkg.core.calc",
        "C-1",
        "observed",
    )
    assert seen.review_after == date(2027, 6, 1) and seen.became == ""
    assert done.path.read_text(encoding="utf-8") == done.text
    # a record without a status line is observed, so settling can append to it
    assert "status" not in tomllib.loads(done.text) and seen.signal == ""
    by_tool = add_evidence(
        load_spec(repo), "core.calc", "C-1", origin="o", statement="s",
        observed_on=date(2026, 12, 1), evidence_id="by-tool", signal="run:0123",
    )  # fmt: skip
    assert load_evidence(by_tool.path).signal == "run:0123"
    # a second observation of the same day gets a number and overwrites nothing
    again = add_evidence(
        load_spec(repo), "core.calc", "C-1", origin="o", statement="s",
        observed_on=date(2026, 12, 1),
    )  # fmt: skip
    assert again.path.name == "2026-12-01-calc-c-1-2.toml"
    assert load_evidence(done.path) == seen


def test_add_evidence_refuses_what_it_cannot_place_and_writes_nothing(repo):
    """WRT-11: an unknown item, a date that is not later, a bad id and an existing file
    are refused, and a dry run writes nothing."""
    spec = load_spec(repo)
    before = snapshot(repo)
    given = {"origin": "o", "statement": "s", "observed_on": date(2026, 12, 1)}
    with pytest.raises(SpecError, match="has no intent item 'C-9'"):
        add_evidence(spec, "core.calc", "C-9", **given)
    with pytest.raises(SpecError, match="must be later than the date"):
        add_evidence(spec, "core.calc", "C-1", review_after=date(2026, 12, 1), **given)
    with pytest.raises(SpecError, match="is not an evidence id"):
        add_evidence(spec, "core.calc", "C-1", evidence_id="Seen.toml", **given)
    dry = add_evidence(spec, "core.calc", "C-1", dry_run=True, **given)
    assert not dry.written and "status" not in tomllib.loads(dry.text)
    assert snapshot(repo) == before
    add_evidence(spec, "core.calc", "C-1", evidence_id="seen", **given)
    with pytest.raises(SpecError, match="already exists"):
        add_evidence(load_spec(repo), "core.calc", "C-1", evidence_id="seen", **given)


def test_add_evidence_without_an_item_writes_a_record_that_names_none(repo):
    """WRT-11: without an intent item the record has no key intent, its name is the date
    and the unit, and it loads with an empty intent."""
    given = {"origin": "o", "statement": "s", "observed_on": date(2026, 12, 1)}
    done = add_evidence(load_spec(repo), "core.calc", **given)
    assert done.path == repo / "regen/evidence/2026-12-01-calc.toml"
    assert done.created and done.written and done.findings == ()
    assert "intent" not in tomllib.loads(done.text)
    seen = load_evidence(done.path)
    assert (seen.unit, seen.intent, seen.status) == (
        "samplepkg.core.calc",
        "",
        "observed",
    )
    again = add_evidence(load_spec(repo), "core.calc", None, **given)
    assert again.path.name == "2026-12-01-calc-2.toml"
    with pytest.raises(SpecError, match="has no intent item ''"):
        add_evidence(load_spec(repo), "core.calc", "", **given)


# --- WRT-12: add_suggestion and the acceptance of a suggestion ------------------------------

DRAFT = {
    "origin": "a local model",
    "scope": "add",
    "invariant": "add(x, 0) == x",
    "reason": "zero is the identity",
    "suggested_on": date(2026, 12, 1),
}


def test_add_suggestion_writes_a_suggested_record_and_changes_no_unit(repo):
    """WRT-12: the record is created below regen/suggestions/, loads as suggested, carries
    no status line, and no unit record changes."""
    units = {p: p.read_bytes() for p in (repo / "regen/units").iterdir()}
    done = add_suggestion(load_spec(repo), "core.calc", **DRAFT)
    assert done.path == repo / "regen/suggestions/2026-12-01-calc.toml"
    assert done.created and done.written and done.findings == ()
    draft = load_suggestion(done.path)
    assert (draft.unit, draft.status, draft.became) == (
        "samplepkg.core.calc",
        "suggested",
        "",
    )
    assert "status" not in tomllib.loads(done.text)
    assert {p: p.read_bytes() for p in (repo / "regen/units").iterdir()} == units
    again = add_suggestion(load_spec(repo), "core.calc", **DRAFT)
    assert again.path.name == "2026-12-01-calc-2.toml"
    assert load_suggestion(done.path) == draft
    before = snapshot(repo)
    with pytest.raises(SpecError, match="is not a suggestion id"):
        add_suggestion(
            load_spec(repo), "core.calc", suggestion_id="Draft.toml", **DRAFT
        )
    dry = add_suggestion(load_spec(repo), "core.calc", dry_run=True, **DRAFT)
    assert not dry.written and snapshot(repo) == before


def test_add_intent_accepts_one_suggestion_and_appends_to_both_records(repo):
    """WRT-12: the item takes the prose of the suggestion unless it is given, and the
    suggestion gets the status accepted and the id of the item, by appending only."""
    made = add_suggestion(load_spec(repo), "core.calc", **DRAFT)
    old = made.path.read_text(encoding="utf-8")
    done = add_intent(
        load_spec(repo),
        "core.calc",
        suggestion="2026-12-01-calc",
        reason="zero is the identity of the sum",
    )
    spec = load_spec(repo)
    item = spec.units["samplepkg.core.calc"].intent[-1]
    assert (item.scope, item.invariant, item.reason) == (
        "add",
        "add(x, 0) == x",
        "zero is the identity of the sum",
    )
    assert done.written and item.id in done.text
    now = made.path.read_text(encoding="utf-8")
    assert now == old + f'status = "accepted"\nbecame = "{item.id}"\n'
    assert spec.suggestions["2026-12-01-calc"].became == item.id
    assert not [f for f in run_checks(spec) if f.path.startswith("regen/suggestions")]


def test_a_suggestion_that_cannot_be_accepted_changes_nothing(repo):
    """WRT-12: an unknown suggestion, one of another unit, one that is settled and a dry
    run write nothing, and an item without prose and without a suggestion is refused."""
    add_suggestion(load_spec(repo), "core.calc", suggestion_id="one", **DRAFT)
    before = snapshot(repo)
    with pytest.raises(SpecError, match="unknown suggestion 'two'"):
        add_intent(load_spec(repo), "core.calc", suggestion="two")
    with pytest.raises(SpecError, match="needs invariant, reason"):
        add_intent(load_spec(repo), "core.calc", scope="add")
    dry = add_intent(load_spec(repo), "core.calc", suggestion="one", dry_run=True)
    assert not dry.written and "add(x, 0) == x" in dry.text
    assert snapshot(repo) == before
    path = repo / "regen/suggestions/one.toml"
    path.write_text(
        path.read_text(encoding="utf-8") + 'status = "rejected"\n', encoding="utf-8"
    )
    before = snapshot(repo)
    with pytest.raises(SpecError, match="is rejected"):
        add_intent(load_spec(repo), "core.calc", suggestion="one")
    assert snapshot(repo) == before


# --- WRT-13: settling an observation -----------------------------------------------------

SEEN = {
    "origin": "a report of a user",
    "statement": "add(2, True) returned 3.",
    "observed_on": date(2026, 12, 1),
}


def test_promote_evidence_appends_the_status_what_it_became_and_the_day(repo):
    """WRT-13: the record gets the status promoted, what it became and the day by
    appending only, and what it became is something that exists."""
    made = add_evidence(load_spec(repo), "core.calc", "C-1", evidence_id="one", **SEEN)
    old = made.path.read_text(encoding="utf-8")
    done = promote_evidence(
        load_spec(repo), "one", "test_add", settled_on=date(2026, 12, 5)
    )
    assert done.written and not done.created and done.findings == ()
    appended = 'status = "promoted"\nbecame = "test_add"\nsettled = 2026-12-05\n'
    assert done.text == appended
    assert made.path.read_text(encoding="utf-8") == old + appended
    seen = load_evidence(made.path)
    assert (seen.status, seen.became, seen.settled) == (
        "promoted",
        "test_add",
        date(2026, 12, 5),
    )
    for number, became in enumerate(("C-1", "why-add", "commit:abc1234", "url:x"), 2):
        add_evidence(load_spec(repo), "core.calc", evidence_id=f"n{number}", **SEEN)
        promote_evidence(
            load_spec(repo), f"n{number}", became, reason="a note", settled_on=None
        )
        settled = load_evidence(repo / f"regen/evidence/n{number}.toml")
        assert (settled.became, settled.reason) == (became, "a note")
        assert settled.settled == datetime.now(UTC).date()
    assert not [f for f in run_checks(load_spec(repo)) if "evidence" in f.path]


def test_dismiss_evidence_appends_the_status_the_day_and_the_reason(repo):
    """WRT-13: a dismissed record keeps its text and gets the status, the day and the
    reason, and the check finds nothing in it."""
    made = add_evidence(load_spec(repo), "core.calc", evidence_id="one", **SEEN)
    old = made.path.read_text(encoding="utf-8")
    done = dismiss_evidence(
        load_spec(repo), "one", "True is a number in Python.", settled_on=date(2026, 12, 5)
    )  # fmt: skip
    appended = (
        'status = "dismissed"\nsettled = 2026-12-05\n'
        'reason = "True is a number in Python."\n'
    )
    assert done.written and done.text == appended and done.findings == ()
    assert made.path.read_text(encoding="utf-8") == old + appended
    assert load_evidence(made.path).status == "dismissed"
    assert not [f for f in run_checks(load_spec(repo)) if "evidence" in f.path]


def test_add_intent_promotes_one_observation_and_appends_to_both_records(repo):
    """WRT-13: the item is appended to the unit record, and the observation gets the
    status promoted and the id of the item."""
    made = add_evidence(load_spec(repo), "core.calc", evidence_id="one", **SEEN)
    old = made.path.read_text(encoding="utf-8")
    done = add_intent(
        load_spec(repo),
        "core.calc",
        scope="add",
        invariant="add refuses a bool",
        reason="True is no number of items",
        evaluations=["test_add"],
        observation="one",
    )
    spec = load_spec(repo)
    item = spec.units["samplepkg.core.calc"].intent[-1]
    assert done.written and item.id in done.text
    today = datetime.now(UTC).date().isoformat()
    assert made.path.read_text(encoding="utf-8") == (
        old + f'status = "promoted"\nbecame = "{item.id}"\nsettled = {today}\n'
    )
    assert spec.evidence["one"].became == item.id
    assert not [f for f in run_checks(spec) if f.path.startswith("regen/evidence")]


def test_an_observation_that_cannot_be_settled_changes_nothing(repo):
    """WRT-13: an unknown record, a settled one, one with a status line, a name that
    nothing has, a blank reason, a day before the observation and a dry run write
    nothing."""
    add_evidence(load_spec(repo), "core.calc", evidence_id="one", **SEEN)
    spec = load_spec(repo)
    before = snapshot(repo)
    with pytest.raises(SpecError, match="unknown evidence record 'two'"):
        promote_evidence(spec, "two", "C-1")
    with pytest.raises(SpecError, match="no intent item and no evaluation"):
        promote_evidence(spec, "one", "C-9")
    with pytest.raises(SpecError, match="no intent item and no evaluation"):
        promote_evidence(spec, "one", "commit:")
    with pytest.raises(SpecError, match="needs a reason"):
        dismiss_evidence(spec, "one", "  ")
    with pytest.raises(SpecError, match="before the date of the observation"):
        dismiss_evidence(spec, "one", "no promise", settled_on=date(2026, 11, 30))
    with pytest.raises(SpecError, match="unknown evidence record 'two'"):
        add_intent(spec, "core.calc", scope="s", invariant="i", reason="r", observation="two")  # fmt: skip
    dry = dismiss_evidence(spec, "one", "no promise", dry_run=True)
    assert not dry.written and 'status = "dismissed"' in dry.text
    dry = add_intent(
        spec, "core.calc", scope="s", invariant="i", reason="r", observation="one",
        dry_run=True,
    )  # fmt: skip
    assert not dry.written
    # an observation of a later day is not promoted, and the item is not appended either
    add_evidence(
        load_spec(repo), "core.calc", origin="o", statement="s",
        observed_on=date(2999, 1, 1), evidence_id="later",
    )  # fmt: skip
    before = snapshot(repo)
    with pytest.raises(SpecError, match="before the date of the observation"):
        add_intent(
            load_spec(repo), "core.calc", scope="s", invariant="i", reason="r",
            observation="later",
        )  # fmt: skip
    assert snapshot(repo) == before
    (repo / "regen/evidence/later.toml").unlink()
    path = repo / "regen/evidence/one.toml"
    path.write_text(
        path.read_text(encoding="utf-8") + 'status = "observed"\n', encoding="utf-8"
    )
    before = snapshot(repo)
    with pytest.raises(SpecError, match="has a `status` line"):
        dismiss_evidence(load_spec(repo), "one", "no promise")
    assert snapshot(repo) == before
    path.write_text(
        path.read_text(encoding="utf-8").replace(
            'status = "observed"\n',
            'status = "dismissed"\nsettled = 2026-12-02\nreason = "r"\n',
        ),
        encoding="utf-8",
    )
    before = snapshot(repo)
    with pytest.raises(SpecError, match="is dismissed: only an observed record"):
        promote_evidence(load_spec(repo), "one", "C-1")
    assert snapshot(repo) == before
