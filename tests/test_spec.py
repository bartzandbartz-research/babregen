# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Tests of spec.py (the schema) and sample.py (the sample repository)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest
from conftest import ARCH_FILE, DECISION_FILE, UNIT_FILE, UNIT_NAME, edit, write

from babregen import (
    SpecError,
    find_repo_root,
    load_spec,
    make_sample_repo,
    resolve_unit,
)
from babregen.spec import load_architecture, load_decision, load_unit, module_path


def test_sample_repo_loads_and_is_idempotent(tmp_path):
    root = make_sample_repo(tmp_path / "a" / "b")
    again = make_sample_repo(root)
    assert again == root
    spec = load_spec(root)
    assert sorted(spec.units) == [UNIT_NAME]
    assert sorted(spec.decisions) == ["why-add"]
    unit = spec.units[UNIT_NAME]
    assert unit.public == ("add",)
    assert [c.kind for c in unit.consumers] == ["code", "doc"]
    assert unit.intent[0].decisions == ("why-add",)
    assert spec.decisions["why-add"].review_after == date(2099, 1, 1)


def test_architecture_defaults_and_fields(repo):
    arch = load_architecture(repo / ARCH_FILE)
    assert arch.package == "samplepkg" and arch.source_dir == "src"
    assert arch.allowed == {"__init__": (), "core": (), "app": ("core",)}
    assert arch.scan_dirs == ("src", "tests", "scripts")  # the generic default
    assert arch.doc_globs == ("docs/*.qmd",)
    assert arch.pace_policy == {"fast": "evals", "slow": "review"}


def test_known_cycles_are_sorted_pairs(repo):
    edit(repo, ARCH_FILE, "known_cycles = []", 'known_cycles = [["core", "app"]]')
    assert load_architecture(repo / ARCH_FILE).known_cycles == (("app", "core"),)


def test_decision_defaults(repo):
    write(
        repo,
        "regen/decisions/min.toml",
        """
        title = "t"
        date = "2026-02-03"
        driver = "d"
        decision = "x"
        approved_by = "me"
        """,
    )
    decision = load_decision(repo / "regen/decisions/min.toml")
    assert decision.id == "min"
    assert decision.date == date(2026, 2, 3)
    assert decision.status == "active"
    assert decision.review_after is None and decision.alternatives == ()


def test_find_repo_root_walks_up(repo):
    assert find_repo_root(repo / "src" / "samplepkg" / "core") == repo.resolve()
    with pytest.raises(FileNotFoundError):
        find_repo_root(repo.parent.parent)


def test_load_unit_reads_every_field(repo):
    unit = load_unit(repo / UNIT_FILE, load_architecture(repo / ARCH_FILE))
    assert unit.name == UNIT_NAME and unit.pace == "fast"
    assert unit.path == "src/samplepkg/core/calc.py"
    assert unit.evaluations == ("tests/test_regen_eval_calc.py",)
    assert unit.source == repo / UNIT_FILE


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ('reason = "arithmetic"', 'reason = ""'),
        ('kind = "code"', 'kind = "x"'),
        ('invariant = "add(a, b) == a + b"', 'invariant = ""'),
        ('summary = "Adds numbers."\n', ""),
    ],
)
def test_malformed_unit_raises_spec_error(repo, old, new):
    edit(repo, UNIT_FILE, old, new)
    with pytest.raises(SpecError):
        load_spec(repo)


def test_invalid_toml_raises_spec_error_naming_the_file(repo):
    (repo / UNIT_FILE).write_text("unit = [", encoding="utf-8")
    with pytest.raises(SpecError, match=r"core\.calc\.toml: invalid TOML"):
        load_spec(repo)


def test_duplicate_intent_id_is_rejected(repo):
    text = (repo / UNIT_FILE).read_text(encoding="utf-8")
    block = text[text.index("[[intent]]") : text.index("[[consumers]]")]
    edit(repo, UNIT_FILE, "[[consumers]]", block + "[[consumers]]")
    with pytest.raises(SpecError, match="appears twice"):
        load_spec(repo)


@pytest.mark.parametrize(
    ("old", "new", "pace"),
    [('pace = "fast"', 'pace = "warp"', "warp"), ('pace = "fast"\n', "", "")],
)
def test_a_missing_or_unknown_pace_loads_and_check_reports_it(repo, old, new, pace):
    edit(repo, UNIT_FILE, old, new)
    assert load_spec(repo).units[UNIT_NAME].pace == pace


@pytest.mark.parametrize("value", ["false", "0", "[]", '["fast"]', "{ a = 1 }", "1.5"])
def test_a_pace_of_the_wrong_type_is_a_spec_error_not_a_missing_pace(repo, value):
    edit(repo, UNIT_FILE, 'pace = "fast"', f"pace = {value}")
    with pytest.raises(
        SpecError, match=r"core\.calc\.toml:\d+: key 'pace'.*must be a string"
    ):
        load_spec(repo)


def test_architecture_requires_allowed_table_and_known_pace(repo):
    edit(repo, ARCH_FILE, "fast =", "warp =")
    with pytest.raises(SpecError, match="pace"):
        load_spec(repo)
    make_sample_repo(repo)
    write(repo, ARCH_FILE, 'package = "samplepkg"\nsource_dir = "src"\n')
    with pytest.raises(SpecError, match=r"\[allowed\]"):
        load_spec(repo)
    write(repo, ARCH_FILE, 'source_dir = "src"\n[allowed]\ncore = []\n')
    with pytest.raises(SpecError, match="'package'"):
        load_spec(repo)


def test_malformed_known_cycle_raises_spec_error(repo):
    edit(repo, ARCH_FILE, "known_cycles = []", 'known_cycles = [["core"]]')
    with pytest.raises(SpecError):
        load_spec(repo)


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("date = 2026-01-01", 'date = "yesterday"'),
        ('status = "active"', 'status = "gone"'),
        ('approved_by = "tester"\n', ""),
        ("review_after = 2099-01-01", 'review_after = "soon"'),
    ],
)
def test_malformed_decision_raises_spec_error(repo, old, new):
    edit(repo, DECISION_FILE, old, new)
    with pytest.raises(SpecError):
        load_spec(repo)


def test_missing_architecture_is_file_not_found(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_spec(tmp_path)


def test_resolve_unit_by_name_and_unique_suffix(repo):
    spec = load_spec(repo)
    assert resolve_unit(spec, UNIT_NAME).name == UNIT_NAME
    assert resolve_unit(spec, "core.calc").name == UNIT_NAME
    with pytest.raises(SpecError, match="unknown unit 'nope'; known: "):
        resolve_unit(spec, "nope")
    write(repo, "src/samplepkg/app/calc.py", "X = 1\n")
    other = (repo / UNIT_FILE).read_text(encoding="utf-8")
    (repo / "regen/units/app.calc.toml").write_text(other, encoding="utf-8")
    with pytest.raises(SpecError):  # "calc" is now ambiguous
        resolve_unit(load_spec(repo), "calc")


def line_of(root, rel, needle):
    """1-based line of the first line that contains `needle`."""
    for number, text in enumerate((root / rel).read_text().splitlines(), 1):
        if needle in text:
            return number
    raise AssertionError(needle)


ALT = '\n[[alternatives]]\noption = "o"\ncolour = "x"\n'
UNKNOWN_KEYS = [  # (file, old, new): `new` adds the unknown key `colour`
    (UNIT_FILE, 'summary = "Adds numbers."', 'colour = "x"\nsummary = "Adds numbers."'),
    (UNIT_FILE, 'scope = "add"', 'scope = "add"\ncolour = "x"'),
    (UNIT_FILE, 'kind = "code"', 'kind = "code"\ncolour = "x"'),
    (DECISION_FILE, 'driver = "a user asked"', 'driver = "a user asked"\ncolour = "x"'),
    (DECISION_FILE, "review_after = 2099-01-01", "review_after = 2099-01-01" + ALT),
    (ARCH_FILE, "decisions = []", 'decisions = []\ncolour = "x"'),
    (ARCH_FILE, 'fast = "evals"', 'fast = "evals"\ncolour = "x"'),
]


@pytest.mark.parametrize(("rel", "old", "new"), UNKNOWN_KEYS)
def test_an_unknown_key_at_any_level_raises_with_file_key_and_line(repo, rel, old, new):
    edit(repo, rel, old, new)
    with pytest.raises(SpecError) as caught:
        load_spec(repo)
    line = line_of(repo, rel, "colour")
    assert caught.value.path == repo.resolve() / rel
    assert caught.value.line == line
    assert str(caught.value) == (
        f"{repo.resolve() / rel}:{line}: unknown key 'colour' in "
        f"{str(caught.value).split(' in ', 1)[1]}"
    )


@pytest.mark.parametrize(
    ("rel", "old", "new"),
    [
        (UNIT_FILE, "summary =", 'unit = "samplepkg.core.calc"\nsummary ='),
        (UNIT_FILE, "summary =", 'path = "src/samplepkg/core/calc.py"\nsummary ='),
        (UNIT_FILE, "summary =", 'risk = "low"\nsummary ='),
        (DECISION_FILE, "driver =", 'origin = "human"\ndriver ='),
        (DECISION_FILE, "driver =", 'invariant = "x"\ndriver ='),
        (ARCH_FILE, "decisions =", 'kb_dir = "kb"\ndecisions ='),
    ],
)
def test_the_removed_keys_are_rejected_without_a_hint(repo, rel, old, new):
    edit(repo, rel, old, new)
    key = new.split(" = ")[0]
    with pytest.raises(SpecError) as caught:
        load_spec(repo)
    assert f"unknown key '{key}'" in str(caught.value)
    assert caught.value.line == line_of(repo, rel, f"{key} =")
    # the message ends with the place; no hint on how to migrate follows it
    assert str(caught.value).endswith(
        ("a unit record", "a decision record", "the architecture")
    )


def test_the_invariant_of_an_intent_item_stays_and_is_required(repo):
    assert load_spec(repo).units[UNIT_NAME].intent[0].invariant == "add(a, b) == a + b"
    edit(repo, UNIT_FILE, 'invariant = "add(a, b) == a + b"\n', "")
    with pytest.raises(SpecError, match="missing required key 'invariant'"):
        load_spec(repo)


@pytest.mark.parametrize("kind", ["script", "book", "operational", "human", "x"])
def test_a_consumer_kind_outside_the_four_raises(repo, kind):
    edit(repo, UNIT_FILE, 'kind = "code"', f'kind = "{kind}"')
    with pytest.raises(SpecError, match="key 'kind'") as caught:
        load_spec(repo)
    assert str(repo.resolve() / UNIT_FILE) in str(caught.value) and kind in str(
        caught.value
    )


@pytest.mark.parametrize("kind", ["code", "test", "doc", "external"])
def test_the_four_consumer_kinds_load(repo, kind):
    edit(repo, UNIT_FILE, 'kind = "code"', f'kind = "{kind}"')
    assert load_spec(repo).units[UNIT_NAME].consumers[0].kind == kind


def test_an_unknown_key_exits_2_on_the_command_line(repo, capsys):
    from babregen.cli import main

    edit(repo, UNIT_FILE, 'pace = "fast"', 'pace = "fast"\nrisk = "low"')
    assert main(["--root", str(repo), "check"]) == 2
    err = capsys.readouterr().err
    assert "core.calc.toml" in err and "unknown key 'risk'" in err


def test_an_array_of_tables_must_be_one(repo):
    edit(repo, DECISION_FILE, "driver =", 'alternatives = "x"\ndriver =')
    with pytest.raises(SpecError, match="key 'alternatives' .* an array of tables"):
        load_spec(repo)


# The `path` value of every unit record of spotregen at commit 75e7f0f (0.12.2 plus
# steps 1 to 3 of 0.13), under the new name. Since 0.13 the path is derived from the name.
BABREGEN_PATHS_AT_75E7F0F = {
    "babregen.checks": "src/babregen/checks.py",
    "babregen.context": "src/babregen/context.py",
    "babregen.judge": "src/babregen/judge.py",
    "babregen.scan": "src/babregen/scan.py",
}


def test_the_derived_path_equals_the_former_path_of_every_unit_of_the_tool():
    spec = load_spec(Path(__file__).parent.parent)
    paths = {u.name: u.path for u in spec.units.values()}
    # The units of that commit keep their paths; a unit added later follows the same rule.
    assert {n: paths[n] for n in BABREGEN_PATHS_AT_75E7F0F} == BABREGEN_PATHS_AT_75E7F0F
    for name, path in paths.items():
        assert path == "src/" + name.replace(".", "/") + ".py", name


def test_the_stem_names_the_unit_and_the_module_path_follows(repo):
    spec = load_spec(repo)
    arch = spec.architecture
    text = (repo / UNIT_FILE).read_text(encoding="utf-8")
    cases = {  # record stem -> (unit name, module path)
        "__init__": ("samplepkg", "src/samplepkg/__init__.py"),
        "core": ("samplepkg.core", "src/samplepkg/core/__init__.py"),  # a package
        "core.calc": ("samplepkg.core.calc", "src/samplepkg/core/calc.py"),
        "core.gone": ("samplepkg.core.gone", "src/samplepkg/core/gone.py"),  # missing
    }
    for stem, (name, path) in cases.items():
        record = repo / "regen/units" / f"{stem}.toml"
        record.write_text(text, encoding="utf-8")
        unit = load_unit(record, arch)
        assert (unit.name, unit.path) == (name, path)
        if stem != "core.calc":
            record.unlink()


def set_key(root, rel, key, value, section=None):
    """Set `key = value` in a section of a file ("[[intent]]" is its first table); return the line."""
    path = root / rel
    lines = path.read_text(encoding="utf-8").splitlines()
    start = 0 if section is None else lines.index(section) + 1
    end = next(
        (n for n in range(start, len(lines)) if lines[n].startswith("[")), len(lines)
    )
    for n in range(start, end):
        if lines[n].split("=")[0].strip() == key:
            lines[n] = f"{key} = {value}"
            break
    else:
        n = start
        lines.insert(start, f"{key} = {value}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return n + 1


ALTERNATIVE = '\n[[alternatives]]\noption = "o"\nrejected_because = "r"\n'
LIST_KEYS = [  # (file, section, key): every key that holds an array of strings
    (ARCH_FILE, None, "conventions"),
    (ARCH_FILE, None, "open_choices"),
    (ARCH_FILE, None, "decisions"),
    (ARCH_FILE, None, "scan_dirs"),
    (ARCH_FILE, None, "doc_globs"),
    (ARCH_FILE, "[allowed]", "app"),
    (UNIT_FILE, None, "public"),
    (UNIT_FILE, None, "depends_on"),
    (UNIT_FILE, None, "evaluations"),
    (UNIT_FILE, None, "unit_tests"),
    (UNIT_FILE, None, "requires"),
    (UNIT_FILE, "[[intent]]", "evaluations"),
    (UNIT_FILE, "[[intent]]", "decisions"),
    (DECISION_FILE, None, "evidence"),
    (DECISION_FILE, None, "assumes"),
]
SCALAR_KEYS = [  # (file, section, key): every key that holds one string
    (ARCH_FILE, None, "package"),
    (ARCH_FILE, None, "source_dir"),
    (ARCH_FILE, "[pace]", "fast"),
    (UNIT_FILE, None, "summary"),
    (UNIT_FILE, None, "pace"),
    (UNIT_FILE, "[[intent]]", "id"),
    (UNIT_FILE, "[[intent]]", "scope"),
    (UNIT_FILE, "[[intent]]", "invariant"),
    (UNIT_FILE, "[[intent]]", "reason"),
    (UNIT_FILE, "[[consumers]]", "ref"),
    (UNIT_FILE, "[[consumers]]", "kind"),
    (UNIT_FILE, "[[consumers]]", "note"),
    (DECISION_FILE, None, "title"),
    (DECISION_FILE, None, "driver"),
    (DECISION_FILE, None, "decision"),
    (DECISION_FILE, None, "approved_by"),
    (DECISION_FILE, None, "status"),
    (DECISION_FILE, "[[alternatives]]", "option"),
    (DECISION_FILE, "[[alternatives]]", "rejected_because"),
]


def assert_wrong_type(repo, rel, key, line, expected):
    with pytest.raises(SpecError) as caught:
        load_spec(repo)
    error = caught.value
    assert error.path == repo.resolve() / rel and error.line == line
    assert str(error).startswith(f"{repo.resolve() / rel}:{line}: ")
    assert f"key '{key}'" in str(error) and f"must be {expected}" in str(error)
    assert "found " in str(error)


@pytest.mark.parametrize("bad", ['"src"', '{ a = "b" }', "[1]", "3"])
@pytest.mark.parametrize(("rel", "section", "key"), LIST_KEYS)
def test_a_list_key_of_another_type_is_a_spec_error(repo, rel, section, key, bad):
    if rel == DECISION_FILE:
        (repo / rel).write_text((repo / rel).read_text() + ALTERNATIVE)
    line = set_key(repo, rel, key, bad, section)
    assert_wrong_type(repo, rel, key, line, "an array of strings")


@pytest.mark.parametrize("bad", ['["a"]', '{ a = "b" }', "1", "true"])
@pytest.mark.parametrize(("rel", "section", "key"), SCALAR_KEYS)
def test_a_string_key_of_another_type_is_a_spec_error(repo, rel, section, key, bad):
    if rel == DECISION_FILE:
        (repo / rel).write_text((repo / rel).read_text() + ALTERNATIVE)
    line = set_key(repo, rel, key, bad, section)
    assert_wrong_type(repo, rel, key, line, "a string")


@pytest.mark.parametrize(
    "bad", ['"ab"', '{ a = "b" }', '["ab"]', '[["a"]]', '[["a", 1]]']
)
def test_known_cycles_must_be_pairs_of_strings(repo, bad):
    line = set_key(repo, ARCH_FILE, "known_cycles", bad)
    assert_wrong_type(repo, ARCH_FILE, "known_cycles", line, "an array of pairs")


@pytest.mark.parametrize("key", ["date", "review_after"])
@pytest.mark.parametrize("bad", ['["2026-01-01"]', "20260101", "true"])
def test_a_date_of_another_type_is_a_spec_error(repo, key, bad):
    line = set_key(repo, DECISION_FILE, key, bad)
    assert_wrong_type(repo, DECISION_FILE, key, line, "a date or an ISO date string")


@pytest.mark.parametrize(
    ("key", "text"),
    [
        ("pace", 'pace = "x"\n[allowed]\ncore = []\n'),
        ("allowed", 'allowed = "x"\n'),
    ],
)
def test_a_table_key_of_another_type_is_a_spec_error(repo, key, text):
    write(repo, ARCH_FILE, f'package = "samplepkg"\nsource_dir = "src"\n{text}')
    with pytest.raises(SpecError, match=f"key '{key}' .* must be a table") as caught:
        load_spec(repo)
    assert caught.value.line == line_of(repo, ARCH_FILE, f"{key} =")


def test_a_bare_string_no_longer_loads_as_characters(repo):
    set_key(repo, ARCH_FILE, "doc_globs", '"docs/*.qmd"')
    with pytest.raises(SpecError, match="key 'doc_globs'"):
        load_spec(repo)
    set_key(repo, ARCH_FILE, "doc_globs", '["docs/*.qmd"]')
    set_key(repo, ARCH_FILE, "scan_dirs", '"src"')
    with pytest.raises(SpecError, match="key 'scan_dirs'"):
        load_spec(repo)


def test_a_wrong_type_exits_2_on_the_command_line(repo, capsys):
    from babregen.cli import main

    set_key(repo, ARCH_FILE, "doc_globs", '"docs/*.qmd"')
    for argv in (["check"], ["check", "--measures"]):
        assert main(["--root", str(repo), *argv]) == 2
    err = capsys.readouterr().err
    assert "architecture.toml:" in err and "an array of strings" in err
    assert "Traceback" not in err


def test_the_error_names_what_was_found(repo):
    set_key(repo, UNIT_FILE, "public", '"add"')
    with pytest.raises(SpecError) as caught:
        load_spec(repo)
    assert str(caught.value).endswith(
        "key 'public' in a unit record must be an array of strings, "
        "found a string 'add'"
    )


def test_a_key_in_an_item_is_found_in_that_item_when_the_name_repeats(repo):
    with (repo / UNIT_FILE).open("a") as handle:
        handle.write('\n[[consumers]]\nref = "x"\nkind = "code"\nnote = 3\n')
    with pytest.raises(SpecError) as caught:
        load_spec(repo)
    assert caught.value.line == line_of(repo, UNIT_FILE, "note = 3")
    assert "the [[consumers]] item 'x'" in str(caught.value)


# The stem of a record names a dotted module below the package.
@pytest.mark.parametrize("stem", ["core.__init__", "__init__.core", "app.__init__"])
def test_a_stem_with_init_as_a_part_names_no_module(repo, stem):
    record = repo / "regen/units" / f"{stem}.toml"
    record.write_text((repo / UNIT_FILE).read_text(encoding="utf-8"), encoding="utf-8")
    with pytest.raises(SpecError, match=r"names no module|not a dotted") as caught:
        load_spec(repo)
    assert caught.value.path == record.resolve() and f"{stem}.toml" in str(caught.value)
    if stem.endswith(".__init__"):
        assert f"is {stem.removesuffix('.__init__')}.toml" in str(caught.value)


def test_the_record_of_a_package_and_its_init_record_cannot_both_exist(repo):
    text = (repo / UNIT_FILE).read_text(encoding="utf-8")
    (repo / "regen/units/core.toml").write_text(text, encoding="utf-8")
    (repo / "regen/units/core.__init__.toml").write_text(text, encoding="utf-8")
    with pytest.raises(SpecError, match=r"core\.__init__\.toml"):
        load_spec(repo)


@pytest.mark.parametrize("stem", ["my-mod", "a..b", ".a", "a.", "1x", "a b"])
def test_a_stem_that_is_no_dotted_module_name_is_a_spec_error(repo, stem):
    record = repo / "regen/units" / f"{stem}.toml"
    record.write_text((repo / UNIT_FILE).read_text(encoding="utf-8"), encoding="utf-8")
    with pytest.raises(SpecError, match="not a dotted module name") as caught:
        load_spec(repo)
    assert caught.value.path == record.resolve()


def test_a_dotted_stem_is_a_nested_module_and_a_package_wins_over_a_module(repo):
    text = (repo / UNIT_FILE).read_text(encoding="utf-8")
    write(repo, "src/samplepkg/core/sub/__init__.py", "")
    write(repo, "src/samplepkg/core/sub/mod.py", "")
    write(repo, "src/samplepkg/pk.py", "")  # a module and a package of one name
    write(repo, "src/samplepkg/pk/__init__.py", "")
    for stem in ("core.sub.mod", "core.sub", "pk"):
        (repo / "regen/units" / f"{stem}.toml").write_text(text, encoding="utf-8")
    units = load_spec(repo).units
    assert units["samplepkg.core.sub.mod"].path == "src/samplepkg/core/sub/mod.py"
    assert units["samplepkg.core.sub"].path == "src/samplepkg/core/sub/__init__.py"
    assert units["samplepkg.pk"].path == "src/samplepkg/pk/__init__.py"
    assert (
        resolve_unit(load_spec(repo), "core.sub.mod").name == "samplepkg.core.sub.mod"
    )


@pytest.mark.parametrize(
    ("source_dir", "path"),
    [
        ("src", "src/p/m.py"),
        ("src/", "src/p/m.py"),
        ("./src", "src/p/m.py"),
        ("src//", "src/p/m.py"),
        (".", "p/m.py"),
        ("./", "p/m.py"),
        ("lib/sub/", "lib/sub/p/m.py"),
    ],
)
def test_the_module_path_is_normalised(tmp_path, source_dir, path):
    assert module_path(tmp_path, source_dir, "p", "p.m") == path


def test_the_module_path_of_a_package_is_its_init(tmp_path):
    assert module_path(tmp_path, "src/", "p", "p") == "src/p/__init__.py"
    (tmp_path / "src/p/m").mkdir(parents=True)
    (tmp_path / "src/p/m/__init__.py").write_text("")
    assert module_path(tmp_path, "src/", "p", "p.m") == "src/p/m/__init__.py"


@pytest.mark.parametrize(
    ("source_dir", "problem"),
    [
        ("", "is empty"),
        ("  ", "is empty"),
        ("/abs", "is absolute"),
        ("C:\\x", "is absolute"),
        ("..", "leaves the repository"),
        ("../x", "leaves the repository"),
        ("a/../../x", "leaves the repository"),
    ],
)
def test_a_source_dir_that_is_empty_absolute_or_outside_is_a_spec_error(
    repo, tmp_path, source_dir, problem
):
    with pytest.raises(SpecError, match=problem):
        module_path(tmp_path, source_dir, "p", "p.m")
    set_key(repo, ARCH_FILE, "source_dir", f"'{source_dir}'")
    with pytest.raises(SpecError, match=problem) as caught:
        load_spec(repo)
    assert caught.value.path == repo.resolve() / ARCH_FILE


def test_the_architecture_holds_the_normalised_source_dir(repo):
    set_key(repo, ARCH_FILE, "source_dir", '"src/"')
    spec = load_spec(repo)
    assert spec.architecture.source_dir == "src"
    assert spec.units[UNIT_NAME].path == "src/samplepkg/core/calc.py"
    set_key(repo, ARCH_FILE, "source_dir", '"."')
    assert load_spec(repo).units[UNIT_NAME].path == "samplepkg/core/calc.py"


def test_a_missing_key_names_the_item_and_the_line_of_its_table(repo):
    edit(repo, UNIT_FILE, 'scope = "add"\n', "")
    with pytest.raises(SpecError) as caught:
        load_spec(repo)
    line = line_of(repo, UNIT_FILE, "[[intent]]")
    assert caught.value.line == line
    assert str(caught.value).endswith(
        f":{line}: missing required key 'scope' in the [[intent]] item 'C-1'"
    )


def test_a_missing_consumer_kind_reads_like_the_other_missing_keys(repo):
    edit(repo, UNIT_FILE, 'kind = "doc"\n', "")
    with pytest.raises(SpecError) as caught:
        load_spec(repo)
    assert caught.value.line == line_of(repo, UNIT_FILE, 'ref = "docs/guide.qmd"') - 1
    assert str(caught.value).endswith(
        "missing required key 'kind' in the [[consumers]] item 'docs/guide.qmd'"
    )


def test_an_item_without_its_name_is_named_by_its_position(repo):
    edit(repo, UNIT_FILE, 'ref = "docs/guide.qmd"\n', "")
    with pytest.raises(SpecError) as caught:
        load_spec(repo)
    assert str(caught.value).endswith(
        "missing required key 'ref' in the [[consumers]] item 2"
    )
    assert caught.value.line is not None


@pytest.mark.parametrize("rel", [ARCH_FILE, UNIT_FILE, DECISION_FILE])
def test_an_unknown_table_has_a_line(repo, rel):
    with (repo / rel).open("a") as handle:
        handle.write("\n[extra]\nx = 1\n")
    with pytest.raises(SpecError, match="unknown key 'extra'") as caught:
        load_spec(repo)
    assert caught.value.line == line_of(repo, rel, "[extra]")


def test_a_file_that_is_not_utf8_is_a_spec_error(repo):
    (repo / UNIT_FILE).write_bytes(b'summary = "caf\xe9"\n')
    with pytest.raises(SpecError, match="not UTF-8") as caught:
        load_spec(repo)
    assert caught.value.path == repo.resolve() / UNIT_FILE
