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
from review_data import RATER, T0, T1, T2, T3, H

from babregen._tools import ConfigurationError
from babregen.review import build_page, dump, formats
from babregen.review import page as page_module
from babregen.review._assets import EXPORT_BEGIN, EXPORT_END, STORE_BEGIN, STORE_END
from babregen.review.page import (
    Column,
    Item,
    MetaField,
    PageSpec,
    Question,
    details,
    page_sha256,
    terms_table,
)
from babregen.review.vocab import CATEGORIES, CONFIDENCE, GAP_ANSWERS, VERDICTS

pytestmark = pytest.mark.regen

SECRET = "PROPOSAL-TEXT-THAT-MUST-STAY-HIDDEN"
NASTY = 'quote" back\\slash tab\t del\x7f umlaut ä emoji \U0001f600 </script> <!--'


def coding_spec(with_report: bool = True) -> PageSpec:
    """The coding page: own answer first, then a revealed proposal and a final answer."""
    state = "state"
    row = [
        Column("name", "item"),
        Column("run_sha256", "item"),
        Column("proposal_sha256", "item"),
        Column("started_at", state),
        Column("own_saved_at", state),
        Column("own_category", state),
        Column("own_confidence", state),
        Column("own_gap_report", state),
        Column("own_reason", state),
        Column("final_saved_at", state),
        Column("final_category", state),
        Column("final_confidence", state),
        Column("final_reason", state),
        Column("revisions", state),
        Column("note", state),
    ]
    items = (
        Item(
            "run-1",
            "Run 1 of 2: first",
            summary_html="<p>5 of 10 pass</p>",
            facts_html=details("The bundle", "<pre>bundle text</pre>"),
            after_html=f"<p>{SECRET}</p>",
            skip=() if with_report else ("own_gap_report",),
            consts={"name": "first", "run_sha256": H["a"], "proposal_sha256": H["c"]},
        ),
        Item(
            "run-2",
            "Run 2 of 2: second",
            facts_html="<p>no proposal for this run</p>",
            consts={"name": "second", "run_sha256": H["b"], "proposal_sha256": ""},
        ),
    )
    return PageSpec(
        title="Coding of two runs",
        intro_html=terms_table(CATEGORIES),
        items=items,
        first=(
            Question("own_category", "Category", choices=CATEGORIES),
            Question("own_confidence", "Confidence", choices=CONFIDENCE),
            Question(
                "own_gap_report", "Gap report names the cause?", choices=GAP_ANSWERS
            ),
            Question("own_reason", "Reason, one line", kind="line"),
            Question("note", "Note", kind="text", required=False),
        ),
        start_key="started_at",
        first_key="own_saved_at",
        start_label="Start this run",
        first_label="Save my answer",
        second=(
            Question("final_category", "Final category", choices=CATEGORIES),
            Question("final_confidence", "Final confidence", choices=CONFIDENCE),
            Question(
                "final_reason",
                "Reason",
                kind="line",
                required=False,
                differs=("final_category", "own_category"),
            ),
        ),
        second_key="final_saved_at",
        second_label="Save final",
        revisions_key="revisions",
        meta=(MetaField("coder", "Your name"),),
        kind="coding-answers",
        file_prefix="coding",
        top=(
            Column("format", "const", value=1),
            Column("page_sha256", "meta"),
            Column("coder", "meta"),
            Column("exported_at", "meta"),
        ),
        columns=tuple(row),
    )


def gate_spec() -> PageSpec:
    """A gate page: Show button, facts, one field set, saving is final."""
    return PageSpec(
        title="Gate, stage 2",
        items=tuple(
            Item(
                f"m{n}",
                f"Survivor {n}",
                facts_html="<pre>code</pre>",
                consts={"unit": "u.v", "id": f"M00{n}", "proposal_shown": "gap"},
            )
            for n in (1, 2)
        ),
        first=(
            Question("verdict", "Verdict", choices=VERDICTS),
            Question("reason", "Reason, one line", kind="line"),
        ),
        start_key="shown_at",
        first_key="rated_at",
        start_label="Show this mutant",
        first_label="Save rating",
        final=True,
        meta=(MetaField("rater", "Your name"),),
        kind="gate-rating",
        file_prefix="gate-second",
        top=(
            Column("format", "const", value=1),
            Column("stage", "const", value="second"),
            Column("rater", "meta"),
            Column("page_sha256", "meta"),
            Column("seal_sha256", "const", value=H["b"]),
            Column("previous_sha256", "const", value=H["c"]),
            Column("exported_at", "meta"),
        ),
        columns=(
            Column("unit", "item"),
            Column("id", "item"),
            Column("verdict", "state"),
            Column("reason", "state"),
            Column("shown_at", "state"),
            Column("rated_at", "state"),
            Column("proposal_shown", "item"),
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
    changed_facts = replace(base, intro_html="<p>other</p>")
    first, second = base.items
    hidden = replace(first, after_html="<p>other proposal</p>")
    visible = replace(first, facts_html="<p>other facts</p>")
    for items in ((hidden, second), (visible, second)):
        hashes.add(page_sha256(replace(base, items=items)))
    hashes.add(page_sha256(changed_facts))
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
        {"kind": "gate-key"},  # kind with one table but other columns
        {"kind": "proposal"},  # kind with two tables
        {"kind": "report"},
    )
    for change in broken:
        with pytest.raises(ConfigurationError):
            build_page(replace(spec, **change))


def test_the_hidden_block_is_only_in_the_data_and_not_in_visible_markup():
    page = build_page(coding_spec())
    assert SECRET not in without_data(page)
    data = data_of(page)
    assert data["items"][0]["after_html"] == f"<p>{SECRET}</p>"
    assert data["items"][1]["has_after"] is False
    block = re.search(r'id="data">(.*?)</script>', page).group(1)
    assert "<" not in block and ">" not in block and "&" not in block
    assert "<template" not in page


def test_the_markup_has_the_start_button_the_facts_and_the_two_field_sets():
    page = without_data(build_page(coding_spec()))
    assert page.count("data-start>") == 2 and "Start this run" in page
    assert "<details><summary>The bundle</summary>" in page
    first, second = page.split('<section class="item" id="run-2">')
    assert (
        first.count('data-set="first"') == 1 and first.count('data-set="second"') == 1
    )
    assert second.count('data-set="first"') == 1 and 'data-set="second"' not in second
    assert 'data-set="second" hidden' in first and "data-change" in first
    assert page.count('type="radio"') == 11 + 8 + 11
    assert "<legend>Gap report names the cause?" in page


def test_a_skipped_question_is_not_asked_and_a_final_page_has_no_change_button():
    page = without_data(build_page(coding_spec(with_report=False)))
    first = page.split('<section class="item" id="run-2">')[0]
    assert "Gap report names" not in first.split('id="run-1"')[1]
    gate = build_page(gate_spec())
    assert "data-change" not in without_data(gate)
    assert "(cannot be changed after saving)" in gate


def test_the_second_save_needs_a_counter_unless_the_page_is_final():
    spec = coding_spec()
    for change in ({"revisions_key": ""}, {"second_key": ""}, {"second": ()}):
        with pytest.raises(ConfigurationError):
            build_page(replace(spec, **change))


def test_a_page_with_bad_items_or_questions_is_refused():
    spec = gate_spec()
    item = spec.items[0]
    for items in ((), (item, item), (Item("1bad", "x"),)):
        with pytest.raises(ConfigurationError):
            build_page(replace(spec, items=items))
    for first in ((), (Question("verdict", "v"),), (Question("v", "v", kind="x"),)):
        with pytest.raises(ConfigurationError):
            build_page(replace(spec, first=first))


def with_second_set(spec: PageSpec) -> PageSpec:
    """The spec with a second field set, which an item with a revealed block needs."""
    return replace(
        spec, second=(Question("final", "Final", choices=VERDICTS),), second_key="saved"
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
    with pytest.raises(ConfigurationError):
        build_page(replace(spec, items=(item,)))
    hidden = replace(spec.items[0], after_html=bad)
    with pytest.raises(ConfigurationError, match="pre-selects|external resource"):
        build_page(with_second_set(replace(spec, items=(hidden,))))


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
    item = replace(spec.items[0], facts_html=shown, after_html=shown)
    page = build_page(with_second_set(replace(spec, items=(item,))))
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
    assert terms_table(VERDICTS, hints=False).count("<tr>") == 4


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
    meta = {"coder": RATER, "page_sha256": sha, "exported_at": T3}
    states = {
        "run-1": {
            "started_at": T0,
            "own_saved_at": T1,
            "own_category": "generator error",
            "own_confidence": "high",
            "own_gap_report": "partly",
            "own_reason": NASTY,
            "final_saved_at": T2,
            "final_category": "missing knowledge",
            "final_confidence": "low",
            "final_reason": "second\\ thoughts ä",
            "revisions": 2,
            "note": "line one\nline two",
        },
        "run-2": {
            "started_at": T0,
            "own_saved_at": T1,
            "own_category": "harness error",
            "own_confidence": "medium",
            "own_gap_report": "",
            "own_reason": "no proposal here",
        },
    }
    text = run_node(tmp_path, page, meta, states)
    assert text == expected(spec, meta, states)
    parsed = tomllib.loads(text)
    assert parsed["coder"] == RATER and parsed["page_sha256"] == sha
    assert parsed["run"][0]["own_reason"] == NASTY
    assert (
        parsed["run"][1]["final_category"] == "" and parsed["run"][1]["revisions"] == 0
    )
    # the file is valid for its kind
    formats.validate("coding-answers", parsed)


@needs_node
def test_the_export_equals_dump_byte_for_byte_for_the_gate(tmp_path: Path):
    spec = gate_spec()
    page = build_page(spec)
    meta = {"rater": RATER, "page_sha256": page_sha256(spec), "exported_at": T3}
    states = {
        "m1": {
            "shown_at": T0,
            "rated_at": T1,
            "verdict": "gap",
            "reason": NASTY,
        },
        "m2": {"shown_at": T1, "rated_at": T2, "verdict": "output", "reason": "ok"},
    }
    text = run_node(tmp_path, page, meta, states)
    assert text == expected(spec, meta, states)
    assert tomllib.loads(text)["rating"][1]["id"] == "M002"
    assert text.startswith('format = 1\nstage = "second"\n')
    formats.validate("gate-rating", tomllib.loads(text))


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
