# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of the page engine (`babregen.review.page`).

The tests read the page as text, and run the export function with ``node`` where it is
installed (skipped elsewhere). They need no browser. Every datum is a fixture (the
rater is ``fixture-rater``).
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import tomllib
from dataclasses import replace
from pathlib import Path

import pytest
from review_data import RATER, T0, T1, T2, T3

from babregen._tools import ConfigurationError
from babregen.review import build_page, dump, formats
from babregen.review import page as page_module
from babregen.review._assets import (
    EXPORT_BEGIN,
    EXPORT_END,
    RULE_BEGIN,
    RULE_END,
    STORE_BEGIN,
    STORE_END,
)
from babregen.review.page import (
    Column,
    Item,
    MetaField,
    PageSpec,
    Question,
    details,
    keep_or_write_page,
    page_file_matches,
    page_sha256,
)
from babregen.review.vocab import CODINGS, VERDICTS

pytestmark = pytest.mark.regen

SECRET = "FACT-TEXT-OF-A-RUN"
NASTY = 'quote" back\\slash tab\t del\x7f umlaut ä emoji \U0001f600 </script> <!--'


def coding_spec(with_reason: bool = True) -> PageSpec:
    """A coding page: one field set per item."""
    state = "state"
    row = [
        Column("item", "item"),
        Column("category", state),
        Column("reason", state),
        Column("shown_at", state),
        Column("rated_at", state),
        Column("proposal", "item"),
    ]
    items = (
        Item(
            "run-1",
            "Item 1 of 2: first",
            summary_html="<p>5 of 10 pass</p>",
            facts_html=details("The bundle", "<pre>bundle text</pre>"),
            skip=() if with_reason else ("reason",),
            consts={"item": "I1", "proposal": "records"},
        ),
        Item(
            "run-2",
            "Item 2 of 2: second",
            facts_html=f"<p>{SECRET}</p>",
            consts={"item": "I2", "proposal": ""},
        ),
    )
    return PageSpec(
        title="Coding of two items",
        intro_html="<p>How to code.</p>",
        items=items,
        questions=(
            Question("category", "Category", choices=CODINGS),
            Question("reason", "Reason", kind="text"),
        ),
        start_key="shown_at",
        save_key="rated_at",
        start_label="Start this run",
        save_label="Save my answer",
        meta=(MetaField("rater", "Your name"),),
        kind="coding-rating",
        file_prefix="coding",
        top=(
            Column("format", "const", value=1),
            Column("rater", "meta"),
            Column("page_sha256", "meta"),
            Column("exported_at", "meta"),
        ),
        columns=tuple(row),
    )


def gate_spec() -> PageSpec:
    """A gate page: one field set per item; the second item holds two survivors, each
    of which can get a verdict of its own (the kind ``apart``)."""
    members = ((), (("M002", "two <b>"), ("M003", "three")))
    return PageSpec(
        title="Gate",
        items=tuple(
            Item(
                f"i{n}",
                f"Item {n}",
                facts_html="<pre>code</pre>",
                consts={"item": f"I{n}", "unit": "u.v", "proposal": "gap"},
                parts=members[n - 1],
            )
            for n in (1, 2)
        ),
        questions=(
            Question("verdict", "Verdict", choices=VERDICTS),
            Question("reason", "Reason", kind="text"),
            Question(
                "own",
                "Judged differently",
                kind="apart",
                choices=VERDICTS,
                required=False,
                of="verdict",
            ),
        ),
        part_columns=(
            Column("unit", "item"),
            Column("id", "part"),
            Column("verdict", "state"),
        ),
        start_key="shown_at",
        save_key="rated_at",
        start_label="Show this item",
        save_label="Save rating",
        meta=(MetaField("rater", "Your name"),),
        kind="gate-rating",
        file_prefix="gate",
        top=(
            Column("format", "const", value=1),
            Column("rater", "meta"),
            Column("page_sha256", "meta"),
            Column("exported_at", "meta"),
        ),
        columns=(
            Column("item", "item"),
            Column("verdict", "state"),
            Column("reason", "state"),
            Column("shown_at", "state"),
            Column("rated_at", "state"),
            Column("proposal", "item"),
        ),
    )


def data_of(page: str) -> dict:
    match = re.search(r'<script type="application/json" id="data">(.*?)</script>', page)
    assert match
    return json.loads(match.group(1))


def without_data(page: str) -> str:
    """The visible markup: no script (data block and code) and no style."""
    page = re.sub(r"<script\b.*?</script>", "", page, flags=re.DOTALL)
    return re.sub(r"<style>.*?</style>", "", page, flags=re.DOTALL)


# --- as text ---------------------------------------------------------------------


@pytest.mark.parametrize("make", [coding_spec, gate_spec])
def test_nothing_is_preselected_and_nothing_is_loaded_from_outside(make):
    page = build_page(make())
    assert not re.search(r"\b(checked|selected)\b", without_data(page))
    assert "http:" not in page and "https:" not in page
    assert not re.search(r"(src|href)=", page)
    assert "/Users/" not in page and "/home/" not in page
    assert not re.search(r"20\d\d-\d\d-\d\d", page)  # no timestamp
    assert page.count("<script") == 2 and page.count("<style") == 1
    assert page.count("<link") == page.count("<img") == page.count("<iframe") == 0


@pytest.mark.parametrize("make", [coding_spec, gate_spec])
def test_the_bytes_are_deterministic(make):
    assert build_page(make()) == build_page(make()) == page_module.build_page(make())
    assert page_sha256(make()) == page_sha256(make())


def test_the_page_hash_is_the_hash_of_the_canonical_data():
    spec = coding_spec()
    page = build_page(spec)
    data = data_of(page)
    canonical = json.dumps(data, sort_keys=True, separators=(",", ":"))
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    assert digest == page_sha256(spec)
    assert f'<meta name="page-sha256" content="{digest}">' in page
    assert data["content_sha256"] != digest and len(data["content_sha256"]) == 64


def test_the_hash_changes_with_the_content_that_the_page_shows():
    base = coding_spec()
    hashes = {page_sha256(base)}
    first, second = base.items
    visible = replace(first, facts_html="<p>other facts</p>")
    hashes.add(page_sha256(replace(base, items=(visible, second))))
    hashes.add(page_sha256(replace(base, intro_html="<p>other</p>")))
    hashes.add(page_sha256(replace(base, questions=base.questions[:-1])))
    assert len(hashes) == 4


def test_the_localstorage_key_holds_the_page_hash():
    page = build_page(coding_spec())
    assert 'const KEY = "babregen-review:" + pageSha;' in page
    assert "document.querySelector('meta[name=\"page-sha256\"]')" in page


@pytest.mark.parametrize("make", [coding_spec, gate_spec])
def test_the_export_table_is_the_table_of_the_formats(make):
    spec = make()
    export = data_of(build_page(spec))["export"]
    fields = formats.FIELDS[spec.kind]
    scalars = [f for f in fields if f.type != "table"]
    (table,) = [f for f in fields if f.type == "table"]
    assert export["kind"] == spec.kind and export["table"] == table.key
    assert [c["key"] for c in export["top"]] == [f.key for f in scalars]
    declared = [f.key for f in table.items]
    keys = [c["key"] for c in export["rows"]]
    assert keys == [k for k in declared if k in keys]
    assert {f.key for f in table.items if f.required} <= set(keys)
    types = {f.key: f.type for f in (*scalars, *table.items)}
    assert all(c["type"] == types[c["key"]] for c in (*export["top"], *export["rows"]))


def test_an_export_table_that_is_not_the_formats_table_is_refused():
    spec = gate_spec()
    broken = (
        {"columns": spec.columns[:-2]},  # no rated_at
        {"columns": (*spec.columns, Column("colour", "state"))},  # unknown key
        {"columns": tuple(reversed(spec.columns))},  # wrong order
        {"top": spec.top[:-1]},  # no exported_at
        {"columns": (Column("unit", "elsewhere"), *spec.columns[1:])},  # source
        {"kind": "gate-draw"},  # kind with one table but other columns
        {"kind": "coding"},  # kind with three tables
        {"kind": "report"},
    )
    for change in broken:
        with pytest.raises(ConfigurationError):
            build_page(replace(spec, **change))


def test_the_data_block_holds_the_ids_and_constants_of_the_items_and_no_text():
    page = build_page(coding_spec())
    assert SECRET in without_data(page)
    data = data_of(page)
    assert SECRET not in json.dumps(data)
    assert [sorted(item) for item in data["items"]] == [["consts", "id", "parts"]] * 2
    assert [i["parts"] for i in data_of(build_page(gate_spec()))["items"]] == [
        [],
        ["M002", "M003"],
    ]
    assert data["steps"] == {"start_key": "shown_at", "save_key": "rated_at"}
    block = re.search(r'id="data">(.*?)</script>', page).group(1)
    assert "<" not in block and ">" not in block and "&" not in block
    assert "<template" not in page


def test_the_markup_has_the_start_button_the_facts_and_one_field_set():
    page = without_data(build_page(coding_spec()))
    assert page.count("data-start>") == 2 and "Start this run" in page
    assert "<details><summary>The bundle</summary>" in page
    first, second = page.split('<section class="item" id="run-2">')
    assert first.count("<form>") == 1 and second.count("<form>") == 1
    assert "data-set" not in page and "data-after" not in page
    assert page.count('type="radio"') == 4 + 4
    assert "<legend>Category" in page
    assert page.count("data-submit-below hidden disabled>Submit the answers<") == 1


def test_a_skipped_question_is_not_asked_and_a_save_can_be_opened_again():
    page = without_data(build_page(coding_spec(with_reason=False)))
    first = page.split('<section class="item" id="run-2">')[0]
    assert "<textarea" not in first.split('id="run-1"')[1]
    for built in (page, build_page(gate_spec())):
        assert built.count("data-change hidden>Change</button>") == 2
        assert built.count("(can be changed until the answers are submitted)") == 2
        assert built.count("<table data-review-table></table>") == 1


def test_a_choice_stands_with_its_definition_and_its_hint():
    page = build_page(gate_spec())
    for term in VERDICTS:
        assert f"<strong>{term.name}</strong>: {term.definition}" in page
        assert term.hint and term.hint in page


def test_a_page_with_bad_items_or_questions_is_refused():
    spec = gate_spec()
    item = spec.items[0]
    for items in ((), (item, item), (Item("1bad", "x"),)):
        with pytest.raises(ConfigurationError):
            build_page(replace(spec, items=items))
    for bad in ((), (Question("verdict", "v"),), (Question("v", "v", kind="x"),)):
        with pytest.raises(ConfigurationError):
            build_page(replace(spec, questions=bad))
    # an ``apart`` names a radio question, and stands for the table inside a row
    verdict, reason, own = spec.questions
    for bad in ((verdict, reason), (verdict, reason, replace(own, of="reason"))):
        with pytest.raises(ConfigurationError):
            build_page(replace(spec, questions=bad))
    with pytest.raises(ConfigurationError, match="no column for id"):
        build_page(replace(spec, part_columns=spec.part_columns[::2]))


def test_an_item_with_several_parts_offers_each_part_an_answer_of_its_own():
    first, second = without_data(build_page(gate_spec())).split('id="i2"')
    # an item with fewer than two parts is not asked; nothing is chosen for a part
    assert "<select" not in first and second.count("<select") == 2
    assert (
        'data-kind="apart" data-label="Judged differently" data-of="verdict">'
        '<details class="apart"><summary>Judged differently</summary>' in second
    )
    assert (
        '<label class="part">two &lt;b&gt; <select name="i2__own__M002" '
        'data-part="M002"><option value="">as the group</option>'
        '<option value="gap">gap</option>' in second
    )


@pytest.mark.parametrize(
    "bad",
    [
        '<label><input type="radio" checked> x</label>',
        "<select><option selected>x</option></select>",
        '<img src="https://example.org/x.png">',
        '<a href="//example.org/">x</a>',
        '<div style="background:url(https://example.org/x)">x</div>',
        '<object data="//example.org/x.swf"></object>',
        '<style>@import "https://example.org/x.css";</style>',
        "<style>p{background:url(//example.org/x)}</style>",
        '<script src="//example.org/x.js"></script>',
        '<IMG SRC=" HTTP://example.org/x.png">',
    ],
)
def test_pre_selection_and_external_resources_are_refused(bad: str):
    spec = gate_spec()
    item = replace(spec.items[0], facts_html=bad)
    with pytest.raises(ConfigurationError, match="pre-selects|external resource"):
        build_page(replace(spec, items=(item,)))


@pytest.mark.parametrize(
    "code",
    [
        "from importlib import import_module  # @importlib",
        "css = 'background: url(//x)'",
        'page = \'<object data=//x src="//x" href="http://x">\'',
        "@import something",
    ],
)
def test_code_that_mentions_a_resource_as_text_does_not_refuse_the_page(code: str):
    spec = gate_spec()
    from babregen.review._engine import esc

    shown = f"<pre>{esc(code)}</pre>"
    item = replace(spec.items[0], facts_html=shown)
    page = build_page(replace(spec, items=(item,)))
    assert esc(code) in page


def test_a_url_as_text_is_fine_but_the_project_root_is_not(tmp_path: Path):
    spec = gate_spec()
    text = replace(spec.items[0], facts_html="<pre>see https://x.org</pre>")
    assert "https://x.org" in build_page(replace(spec, items=(text,)))
    leaky = replace(spec.items[0], facts_html=f"<pre>{tmp_path}/x</pre>")
    with pytest.raises(ConfigurationError, match="absolute path"):
        build_page(replace(spec, items=(leaky,)), root=tmp_path)


def test_text_is_escaped_in_titles_labels_and_the_data_block():
    spec = gate_spec()
    item = replace(spec.items[0], title="<b>T&C</b>")
    page = build_page(replace(spec, items=(item,), title="<i>"))
    assert (
        "<h2>&lt;b&gt;T&amp;C&lt;/b&gt;</h2>" in page and "<h1>&lt;i&gt;</h1>" in page
    )


# --- the script, run with node -------------------------------------------------------

NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="node is not installed")

DRIVER = """
const fs = require("fs");
const [jsPath, inputPath] = process.argv.slice(2);
const source = fs.readFileSync(jsPath, "utf8");
const exportToml = new Function(source + "; return exportToml;")();
const input = JSON.parse(fs.readFileSync(inputPath, "utf8"));
process.stdout.write(exportToml(input.table, input.meta, input.items, input.states));
"""


def export_source(page: str) -> str:
    head = page.index(EXPORT_BEGIN) + len(EXPORT_BEGIN)
    return page[head : page.index(EXPORT_END)]


def run_node(tmp_path: Path, page: str, meta: dict, states: dict) -> str:
    data = data_of(page)
    (tmp_path / "export.js").write_text(export_source(page), encoding="utf-8")
    (tmp_path / "driver.js").write_text(DRIVER, encoding="utf-8")
    (tmp_path / "input.json").write_text(
        json.dumps(
            {
                "table": data["export"],
                "meta": meta,
                "items": data["items"],
                "states": states,
            }
        ),
        encoding="utf-8",
    )
    done = subprocess.run(
        [
            NODE,
            str(tmp_path / "driver.js"),
            str(tmp_path / "export.js"),
            str(tmp_path / "input.json"),
        ],
        capture_output=True,
        check=True,
        timeout=60,
        encoding="utf-8",
    )
    return done.stdout


def expected(spec: PageSpec, meta: dict, states: dict) -> str:
    """What `dump` writes for the same facts: the reference of the script."""

    def cell(col: Column, item: Item | None, state: dict | None):
        name = col.name or col.key
        if col.source == "const":
            return col.value
        if col.source == "meta":
            return meta[name]
        if col.source == "item":
            return item.consts[name]
        default = {"text": "", "int": 0, "bool": False}
        return state.get(name, default[_type(spec, col.key)])

    top = {c.key: cell(c, None, None) for c in spec.top}
    rows = [
        {c.key: cell(c, item, states[item.id]) for c in spec.columns}
        for item in spec.items
    ]
    (table,) = [f for f in formats.FIELDS[spec.kind] if f.type == "table"]
    return dump(spec.kind, {**top, table.key: rows})


def _type(spec: PageSpec, key: str) -> str:
    (table,) = [f for f in formats.FIELDS[spec.kind] if f.type == "table"]
    return {f.key: f.type for f in (*formats.FIELDS[spec.kind], *table.items)}[key]


@needs_node
def test_the_export_equals_dump_byte_for_byte_for_coding(tmp_path: Path):
    spec = coding_spec()
    page = build_page(spec)
    sha = page_sha256(spec)
    meta = {"rater": RATER, "page_sha256": sha, "exported_at": T3}
    states = {
        "run-1": {
            "shown_at": T0,
            "rated_at": T1,
            "category": "generator",
            "reason": NASTY,
        },
        "run-2": {
            "shown_at": T0,
            "rated_at": T1,
            "category": "unknown",
            "reason": "second\\ thoughts ä",
        },
    }
    text = run_node(tmp_path, page, meta, states)
    assert text == expected(spec, meta, states)
    parsed = tomllib.loads(text)
    assert parsed["rater"] == RATER and parsed["page_sha256"] == sha
    assert parsed["rating"][0]["reason"] == NASTY
    assert parsed["rating"][1]["proposal"] == ""
    # the file is valid for its kind
    formats.validate("coding-rating", parsed)


@needs_node
def test_the_export_equals_dump_byte_for_byte_for_the_gate(tmp_path: Path):
    spec = gate_spec()
    page = build_page(spec)
    meta = {"rater": RATER, "page_sha256": page_sha256(spec), "exported_at": T3}
    first = {"shown_at": T0, "rated_at": T1, "verdict": "gap", "reason": NASTY}
    second = {"shown_at": T1, "rated_at": T2, "verdict": "output", "reason": "ok"}
    # a part without an answer of its own ("" or no entry) writes no row
    own = {"M002": "", "M003": "equivalent"}
    states = {"i1": {**first, "own": {}}, "i2": {**second, "own": own}}
    text = run_node(tmp_path, page, meta, states)
    rows = [
        {"item": "I1", **first, "proposal": "gap"},
        {
            "item": "I2",
            **second,
            "proposal": "gap",
            "except": [{"unit": "u.v", "id": "M003", "verdict": "equivalent"}],
        },
    ]
    assert text == dump("gate-rating", {"format": 1, **meta, "rating": rows})
    assert text.count("[[rating.except]]") == 1
    assert text.startswith('format = 1\nrater = "fixture-rater"\n')
    formats.validate("gate-rating", tomllib.loads(text))
    # without an exception the file is the plain table
    plain = {"i1": first, "i2": second}
    assert run_node(tmp_path, page, meta, plain) == expected(spec, meta, plain)


@needs_node
def test_a_code_field_starts_with_the_text_and_is_exported_with_its_lines(
    tmp_path: Path,
):
    text = 'def test_a():\n    assert f("<b>") == 1\n'
    spec = PageSpec(
        title="Code",
        items=(
            Item("i1", "I1", consts={"item": "I1", "kind": "evaluation"}, code=text),
        ),
        questions=(
            Question("decision", "Decision", choices=CODINGS),
            Question("code", "The function", kind="code", required=False),
        ),
        start_key="shown_at",
        save_key="rated_at",
        meta=(MetaField("rater", "Your name"),),
        kind="improve-rating",
        file_prefix="improve",
        top=(
            Column("format", "const", value=1),
            Column("rater", "meta"),
            Column("page_sha256", "meta"),
            Column("exported_at", "meta"),
        ),
        columns=(
            Column("item", "item"),
            Column("decision", "state"),
            Column("reason", "const", value="ok"),
            Column("code", "state"),
            Column("shown_at", "state"),
            Column("rated_at", "state"),
            Column("proposal", "item", name="kind"),
        ),
    )
    page = build_page(spec)
    field = 'class="code" spellcheck="false">def test_a():\n'
    assert field in page and "&lt;b&gt;" in page
    meta = {"rater": RATER, "page_sha256": page_sha256(spec), "exported_at": T3}
    state = {"shown_at": T0, "rated_at": T1, "decision": "unknown", "code": text}
    out = run_node(tmp_path, page, meta, {"i1": state})
    assert tomllib.loads(out)["rating"][0]["code"] == text


@needs_node
def test_the_whole_script_is_valid_javascript(tmp_path: Path):
    page = build_page(coding_spec())
    script = re.search(r"<script>(.*?)</script>", page, re.DOTALL).group(1)
    path = tmp_path / "page.js"
    path.write_text(script, encoding="utf-8")
    subprocess.run([NODE, "--check", str(path)], check=True, capture_output=True)


def test_the_export_function_holds_no_field_names():
    page = build_page(coding_spec())
    source = export_source(page)
    for word in ("category", "verdict", "reason", "coder", "rater", "revisions"):
        assert word not in source


RULE_DRIVER = """
const fs = require("fs");
const isRequired = new Function(fs.readFileSync(process.argv[2], "utf8") + "; return isRequired;")();
const plain = { required: true, differs: [] };
const reason = { required: false, differs: ["category", "own_category"] };
const consts = { own_category: "harness error" };
process.stdout.write(JSON.stringify([
  isRequired(plain, {}, consts),
  isRequired(reason, { category: "harness error" }, consts),
  isRequired(reason, { category: "generator error" }, consts),
  isRequired(reason, { category: "" }, consts),
  isRequired({ required: false, differs: ["category", "confidence"] },
             { category: "x", confidence: "x" }, consts),
]));
"""


@needs_node
def test_a_reason_is_required_exactly_when_the_final_category_differs_from_the_own_one(
    tmp_path: Path,
):
    page = build_page(coding_spec())
    head = page.index(RULE_BEGIN) + len(RULE_BEGIN)
    (tmp_path / "rule.js").write_text(
        page[head : page.index(RULE_END)], encoding="utf-8"
    )
    (tmp_path / "driver.js").write_text(RULE_DRIVER, encoding="utf-8")
    done = subprocess.run(
        [NODE, str(tmp_path / "driver.js"), str(tmp_path / "rule.js")],
        capture_output=True,
        check=True,
        timeout=60,
        encoding="utf-8",
    )
    # the own category is a constant of the item, the final one is an answer
    assert json.loads(done.stdout) == [True, False, True, True, False]


PROBLEM_DRIVER = """
const fs = require("fs");
const data = { questions: [{ key: "verdict" }, { key: "own" }] };
const problem = new Function("data", "blocks", "isRequired",
  fs.readFileSync(process.argv[2], "utf8") + "; return problem;")(data, form => form, () => false);
const form = [{ dataset: { q: "verdict", kind: "radio" } },
              { dataset: { q: "own", kind: "apart", of: "verdict" } }];
const ask = own => problem(form, { verdict: "gap", own: own }, { consts: {} });
process.stdout.write(JSON.stringify([ask({ M002: "output" }), ask({ M002: "output", M003: "gap" })]));
"""


@needs_node
def test_the_script_refuses_a_part_that_repeats_the_answer_of_its_item(tmp_path):
    """The rule of the page before a save, run on the function of the built page."""
    page = build_page(gate_spec())
    head = page.index("function problem(")
    (tmp_path / "problem.js").write_text(
        page[head : page.index("function progress(")], encoding="utf-8"
    )
    (tmp_path / "driver.js").write_text(PROBLEM_DRIVER, encoding="utf-8")
    done = subprocess.run(
        [NODE, str(tmp_path / "driver.js"), str(tmp_path / "problem.js")],
        capture_output=True,
        check=True,
        timeout=60,
        encoding="utf-8",
    )
    assert json.loads(done.stdout) == [
        "",
        'M003: choose "as the group" or another answer than that of the group',
    ]


FILL_DRIVER = """
const fs = require("fs");
const fill = new Function("blocks",
  fs.readFileSync(process.argv[2], "utf8") + "; return fill;")(form => form);
const result = [];
for (const own of [undefined, {}, { M002: "gap" }]) {
  const list = { dataset: { part: "M002" }, value: "" };
  const folded = { open: false };
  const block = { dataset: { q: "own", kind: "apart" },
    querySelectorAll: () => [list], querySelector: () => folded };
  fill([block], { own });
  result.push([folded.open, list.value]);
}
console.log(JSON.stringify(result));
"""


@needs_node
def test_the_folded_parts_open_when_a_saved_answer_holds_one(tmp_path: Path):
    """The function of the built page that shows a saved answer again."""
    page = build_page(gate_spec())
    head = page.index("function fill(")
    (tmp_path / "fill.js").write_text(
        page[head : page.index("function lock(")], encoding="utf-8"
    )
    (tmp_path / "driver.js").write_text(FILL_DRIVER, encoding="utf-8")
    done = subprocess.run(
        [NODE, str(tmp_path / "driver.js"), str(tmp_path / "fill.js")],
        capture_output=True,
        check=True,
        timeout=60,
        encoding="utf-8",
    )
    assert json.loads(done.stdout) == [[False, ""], [False, ""], [True, "gap"]]


STORE_DRIVER = """
const fs = require("fs");
const createStore = new Function(fs.readFileSync(process.argv[2], "utf8") + "; return createStore;")();
const blocked = () => { throw new Error("blocked"); };
const result = {};
let store = createStore(blocked, "k");        // the storage cannot even be reached
store.state.meta = { a: 1 };
store.save();
result.blocked = [store.saved, store.state.meta.a];
const full = { getItem: () => null, setItem: () => { throw new Error("quota"); } };
store = createStore(() => full, "k");         // writing fails
store.state.x = 1;
store.save();
store.state.x = 2;
store.save();
result.quota = [store.saved, store.state.x];
const unreadable = { getItem: () => { throw new Error("denied"); }, setItem: () => {} };
store = createStore(() => unreadable, "k");   // reading fails
store.save();
result.unreadable = [store.saved, Object.keys(store.state).length];
const memory = {};
const works = { getItem: k => (k in memory ? memory[k] : null), setItem: (k, v) => { memory[k] = v; } };
store = createStore(() => works, "k");
store.state.x = 3;
store.save();
store = createStore(() => works, "k");
result.works = [store.saved, store.state.x];
memory.k = "{not json";                        // garbage that an old page left
store = createStore(() => works, "k");
result.garbage = [store.saved, Object.keys(store.state).length];
memory.k = "7";                                // valid JSON that is no state
store = createStore(() => works, "k");
result.number = [store.saved, Object.keys(store.state).length];
process.stdout.write(JSON.stringify(result));
"""


def store_source(page: str) -> str:
    head = page.index(STORE_BEGIN) + len(STORE_BEGIN)
    return page[head : page.index(STORE_END)]


@needs_node
def test_a_blocked_or_throwing_storage_keeps_the_answers_in_memory(tmp_path: Path):
    (tmp_path / "store.js").write_text(
        store_source(build_page(coding_spec())), encoding="utf-8"
    )
    (tmp_path / "driver.js").write_text(STORE_DRIVER, encoding="utf-8")
    done = subprocess.run(
        [NODE, str(tmp_path / "driver.js"), str(tmp_path / "store.js")],
        capture_output=True,
        check=True,
        timeout=60,
        encoding="utf-8",
    )
    assert json.loads(done.stdout) == {
        "blocked": [False, 1],
        "quota": [False, 2],
        "unreadable": [False, 0],
        "works": [True, 3],
        "garbage": [True, 0],
        "number": [True, 0],
    }


def test_the_script_touches_the_storage_only_through_the_guarded_store():
    page = build_page(coding_spec())
    script = re.search(r"<script>(.*?)</script>", page, re.DOTALL).group(1)
    assert script.count("localStorage") == 1 and "window.localStorage" in script
    assert script.count(".setItem(") == 1 and script.count(".getItem(") == 1
    assert "data-storage hidden>Your answers are not kept across reloads" in page
    assert 'find(document, "[data-storage]").hidden = kept.saved' in script


def test_the_page_says_where_the_file_goes_after_the_download():
    """The page ended with the download: nothing said that the file goes to the intake
    next. The bar now holds a hint that is hidden until the download button is pressed.
    """
    page = build_page(coding_spec())
    script = re.search(r"<script>(.*?)</script>", page, re.DOTALL).group(1)
    assert '<span class="next" data-next hidden>The file is downloaded.' in page
    assert "give the file, unchanged, to the intake of this review" in page
    assert "open its page Study" in page
    click = script.split('button.addEventListener("click"', 1)[1]
    assert '"[data-next-served]" : "[data-next]"' in click
    assert ".hidden = false;" in click


# --- the form that a local server can receive -----------------------------------------


def script_of(page: str) -> str:
    return re.search(r"<script>(.*?)</script>", page, re.DOTALL).group(1)


@pytest.mark.parametrize("make", [coding_spec, gate_spec])
def test_the_page_carries_one_post_form_with_the_answers_and_the_page_hash(make):
    page = build_page(make())
    markup = without_data(page)
    forms = re.findall(r"<form method=\"post\"[^>]*>.*?</form>", markup, re.DOTALL)
    assert len(forms) == 1
    form = forms[0]
    assert form.startswith('<form method="post" action="" data-submit hidden>')
    assert re.search(r'<(textarea|input)\b[^>]*name="answers"', form)
    digest = re.search(r'name="page-sha256" content="([0-9a-f]{64})"', page)[1]
    assert digest == page_sha256(make())
    assert re.search(
        rf'<input type="hidden" name="page_sha256" value="{digest}">', form
    )
    assert re.search(r'<button type="submit"[^>]*>Submit the answers</button>', form)


@pytest.mark.parametrize("make", [coding_spec, gate_spec])
def test_the_form_holds_no_absolute_address(make):
    page = build_page(make())
    form = re.search(r"<form method=\"post\".*?</form>", page, re.DOTALL).group(0)
    for word in ("http://", "https://", "127.0.0.1", "localhost"):
        assert word not in form
        assert word not in page


@needs_node
def test_the_form_is_shown_only_over_http_or_https(tmp_path: Path):
    script = script_of(build_page(coding_spec()))
    line = re.search(r"^function canSubmit\(protocol\).*$", script, re.MULTILINE)
    assert line, "the script has the pure function canSubmit(protocol)"
    path = tmp_path / "can.js"
    path.write_text(line.group(0), encoding="utf-8")
    driver = tmp_path / "driver.js"
    driver.write_text(
        'const fs = require("fs");'
        'const f = new Function(fs.readFileSync(process.argv[2], "utf8")'
        '  + "; return canSubmit;")();'
        'process.stdout.write(JSON.stringify(["http:", "https:", "file:", "", "ftp:"]'
        ".map(f)));",
        encoding="utf-8",
    )
    out = subprocess.run(
        [NODE, str(driver), str(path)], check=True, capture_output=True, text=True
    ).stdout
    assert json.loads(out) == [True, True, False, False, False]
    assert "const served = canSubmit(location.protocol);" in script
    assert 'find(document, "[data-submit]").hidden = !served;' in script


def test_the_download_and_the_form_put_out_the_same_text():
    script = script_of(build_page(coding_spec()))
    assert script.count("exportToml(data.export") == 1
    assert script.count("answersText()") == 3  # the definition and the two handlers
    assert "function answersText()" in script
    download = script.split('button.addEventListener("click"', 1)[1]
    assert "new Blob([answersText()]" in download
    assert ".value = answersText()" in script.split('addEventListener("submit"', 1)[1]
    ready = script.split("function progress()", 1)[1].split("notice();", 1)[0]
    assert '"[data-export]").disabled = !ready' in ready
    assert '"[data-submit-button]").disabled = !ready' in ready


def test_the_script_opens_no_connection():
    script = script_of(build_page(coding_spec()))
    for word in ("fetch", "XMLHttpRequest", "sendBeacon", "WebSocket"):
        assert word not in script


# --- the four faults of the served page -------------------------------------------------


def css_of(page: str) -> str:
    return re.search(r"<style>(.*?)</style>", page, re.DOTALL).group(1)


@pytest.mark.parametrize("make", [coding_spec, gate_spec])
def test_an_element_with_the_attribute_hidden_is_not_displayed(make):
    page = build_page(make())
    assert "[hidden]{display:none !important}" in css_of(page)
    assert '<textarea name="answers" hidden></textarea>' in page


def test_the_submit_button_is_the_main_control_of_a_served_page():
    page = build_page(coding_spec())
    script = script_of(page)
    sheet = css_of(page)
    assert "const served = canSubmit(location.protocol);" in script
    assert 'find(document, ".bar").classList.toggle("served", served);' in script
    assert ".bar.served [data-submit-button]" in sheet
    assert ".bar.served [data-export]" in sheet
    assert "Download the answers as a file (without the interface)" in script
    # offline: the label of the download is the file name, as before
    assert '"Download " + data.export.file_prefix' in script
    # nothing of this needs the network
    assert "fetch" not in script


def test_the_note_after_a_download_depends_on_where_the_page_is_served():
    page = build_page(coding_spec())
    script = script_of(page)
    served = re.search(r'<span class="next" data-next-served hidden>(.*?)</span>', page)
    assert served
    text = served[1]
    assert (
        "copy" in text and "not yet taken in" in text and "Submit the answers" in text
    )
    assert "babregen-slm" not in text and "the interface that serves this page" in text
    assert "data-next hidden>The file is downloaded." in page  # the offline note stays
    click = script.split('button.addEventListener("click"', 1)[1]
    assert "served" in click
    assert "disabled" not in click  # the submit stays enabled


_NAME = "<b>&'\""


@pytest.mark.parametrize("make", [coding_spec, gate_spec])
def test_the_page_is_built_with_the_name_of_the_person_escaped(make):
    spec = make()
    page = build_page(spec, rater=_NAME)
    key = spec.meta[0].key
    field = re.search(rf'<input type="text" data-meta="{key}"([^>]*)>', page)
    assert field
    assert field[1] == f' value="{page_module.esc(_NAME)}"'
    assert "<b>&'" not in page
    assert (
        page_sha256(spec) == re.search(r'name="page-sha256" content="(\w+)"', page)[1]
    )
    assert page_module.strip_rater(page) == build_page(spec)


@pytest.mark.parametrize("make", [coding_spec, gate_spec])
def test_without_a_name_the_field_has_no_value(make):
    page = build_page(make())
    field = re.search(r'<input type="text" data-meta="[^"]*"([^>]*)>', page)
    assert field and field[1] == ""
    assert build_page(make(), rater=None) == page


def test_a_name_with_words_that_the_checks_look_for_is_no_refusal():
    page = build_page(gate_spec(), rater="checked selected http://x")
    assert 'value="checked selected http://x"' in page


def test_a_name_stored_by_the_browser_wins_over_the_prefilled_one():
    script = script_of(build_page(gate_spec(), rater="Ada"))
    line = re.search(r"input\.value = (.*);", script)[1]
    assert line == "state.meta[field.key] || input.defaultValue"
    assert (
        "state.meta[field.key] = input.value.trim();"
        in script.split("input.defaultValue", 1)[1].split("addEventListener", 1)[0]
    )
    assert "state.meta[field.key] = input.value.trim();" in script


def test_a_page_file_matches_its_rebuild_whatever_name_it_holds(tmp_path):
    spec = coding_spec()
    plain = build_page(spec)
    path = tmp_path / "page.html"
    path.write_text(build_page(spec, rater=_NAME), encoding="utf-8")
    assert page_file_matches(path, {plain})
    assert page_file_matches(path, ["another page", plain])
    assert not page_file_matches(path, {"another page"})
    assert not page_file_matches(path, set())
    path.write_text(plain + " ", encoding="utf-8")  # one more byte
    assert not page_file_matches(path, {plain})


def test_a_missing_page_is_written_and_a_page_that_exists_is_kept_or_refused(tmp_path):
    spec = coding_spec()
    plain, with_name = build_page(spec), build_page(spec, rater=_NAME)
    path = tmp_path / "page.html"
    calls = []

    def named() -> str:
        calls.append("built")
        return with_name

    def never() -> str:
        raise AssertionError("a page that exists is not built again")

    size = keep_or_write_page(path, {plain}, named, "shown/page.html")
    assert calls == ["built"]
    assert path.read_text(encoding="utf-8") == with_name
    assert size == path.stat().st_size == len(with_name.encode("utf-8")) > len(plain)
    # the page that exists is kept, with the name in it, and its size is named
    assert keep_or_write_page(path, {plain}, never, "shown/page.html") == size
    assert path.read_text(encoding="utf-8") == with_name
    # a page that the files do not give is refused and left as it is
    path.write_text(with_name + "\n", encoding="utf-8")
    with pytest.raises(ConfigurationError) as refused:
        keep_or_write_page(path, {plain}, never, "shown/page.html")
    assert (
        str(refused.value)
        == "shown/page.html: exists and is not the page that the files give"
    )
    assert path.read_text(encoding="utf-8") == with_name + "\n"
