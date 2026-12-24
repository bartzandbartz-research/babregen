# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The style sheet and the script of a review page, as strings.

They are strings and not data files so that nothing depends on how the build backend
packages non-Python files. The script holds no field names: items, questions and the
export table come from the JSON data of the page. The function ``exportToml`` between
``/*export:begin*/`` and ``/*export:end*/`` is pure (no DOM), so a test can run it alone
and compare its output byte for byte with `babregen.review.formats.dump`. So is
``createStore`` between ``/*store:begin*/`` and ``/*store:end*/``: it keeps the answers in
memory and in the storage of the browser where that works, and a test runs it with a storage
that is blocked or throws. So is ``isRequired`` between ``/*rule:begin*/`` and
``/*rule:end*/``: whether a question needs an answer, which for a question with ``differs``
depends on two values that come from the answers or from the constants of the item.
"""

from __future__ import annotations

__all__ = [
    "CSS",
    "EXPORT_BEGIN",
    "EXPORT_END",
    "JS",
    "RULE_BEGIN",
    "RULE_END",
    "STORE_BEGIN",
    "STORE_END",
]

EXPORT_BEGIN = "/*export:begin*/"
EXPORT_END = "/*export:end*/"
RULE_BEGIN = "/*rule:begin*/"
RULE_END = "/*rule:end*/"
STORE_BEGIN = "/*store:begin*/"
STORE_END = "/*store:end*/"

CSS = """\
body{font:16px/1.5 system-ui,sans-serif;color:#1a1a1a;background:#f6f6f4;margin:0}
main{max-width:60rem;margin:0 auto;padding:1rem 1.5rem 6rem}
h1{font-size:1.5rem;margin:.5rem 0}h2{font-size:1.2rem;margin:0 0 .3rem}
h3{font-size:1.05rem;margin:1rem 0 .3rem}
code,pre{font:13px/1.45 ui-monospace,Menlo,monospace}
pre{background:#f2f2ee;border-radius:6px;padding:.5rem .7rem;white-space:pre-wrap;overflow-wrap:anywhere}
.top,.item,.place{background:#fff;border:1px solid #d8d8d2;border-radius:8px;padding:1rem 1.25rem;margin:1rem 0}
.item.done{border-color:#1d6b2f}
.small{font-size:.85rem;color:#555}
table{border-collapse:collapse;width:100%;font-size:.92rem}
td,th{border-top:1px solid #e2e2dc;padding:.35rem .5rem;text-align:left;vertical-align:top}
.bar{position:sticky;top:0;background:#1f3a5f;color:#fff;padding:.5rem 1.5rem;display:flex;gap:1rem;align-items:center;flex-wrap:wrap;z-index:5}
.bar label{display:inline-flex;gap:.4rem;align-items:center}
.bar button{margin-left:auto}
.bar form:not([hidden]){display:contents}
.bar form button{margin-left:0}
.bar.served [data-submit-button]{order:1;margin-left:auto;background:#fff;color:#1f3a5f;border-color:#fff;font-weight:700}
.bar.served [data-export]{order:2;margin-left:0;background:transparent;border-color:transparent;color:#fff;text-decoration:underline;font-size:.85rem;padding:.2rem .4rem}
.bar.served .next{order:3}
.bar .next{flex-basis:100%;background:#fff3cd;color:#664d03;padding:.3rem .6rem;border-radius:4px}
.bar .next pre{margin:.3rem 0 0;background:#fff;color:#222;user-select:all}
[hidden]{display:none !important}
button{font:inherit;padding:.4rem .9rem;border-radius:6px;border:1px solid #1f3a5f;background:#1f3a5f;color:#fff;cursor:pointer}
button[disabled]{opacity:.45;cursor:not-allowed}
button.plain{background:#fff;color:#1f3a5f}
details{margin:.5rem 0}summary{cursor:pointer}
form{border-top:2px solid #1f3a5f;margin-top:1rem}
fieldset{border:0;padding:0;margin:.7rem 0}legend{font-weight:600;padding:0}
fieldset label{display:inline-block;margin:.2rem 1.1rem .2rem 0}
fieldset label.choice{display:block;border:1px solid #d8d8d2;border-radius:6px;padding:.35rem .6rem;margin:.3rem 0}
fieldset label.choice .small{display:block;margin-left:1.5rem}
.warn{border:1px solid #a05a00;border-radius:6px;padding:.3rem .6rem;margin:.5rem 0}
pre.change .a{background:#e3ecdf}pre.change .d{background:#efe0dc}pre.change .m{background:#fff3cd}
fieldset label.part{display:block}select{font:inherit;margin-left:.5rem}
label.text{display:block;font-weight:600;margin:.7rem 0}
textarea.code{font:13px/1.45 ui-monospace,Menlo,monospace;white-space:pre;tab-size:4}
input[type=text],textarea{display:block;width:100%;box-sizing:border-box;font:inherit;margin-top:.2rem}
.storage{margin:0;padding:.4rem 1.5rem;background:#fff3cd;color:#664d03}
.error{color:#a01818;font-weight:600}.saved{color:#1d6b2f;font-weight:600;margin-left:.6rem}
svg{vertical-align:middle}svg text{font:11px system-ui,sans-serif;fill:#1a1a1a}
.legend{font-size:.82rem;color:#555;margin:.3rem 0}
table.ov td,table.ov th{vertical-align:middle}
section:has([data-sentence]) form:not(:has(input[value="change"]:checked)) label[data-kind="code"]{display:none}
pre.change.words{white-space:pre-wrap}
pre.change.words .d{background:#f5b5ad;color:#6d1208;text-decoration:line-through;font-weight:600;border-radius:2px;padding:0 .1em}
pre.change.words .a{background:#a9dba0;color:#0f4a1c;font-weight:600;border-radius:2px;padding:0 .1em}
pre.diff .a{background:#e3ecdf}pre.diff .d{background:#efe0dc}pre.diff .h{color:#555}
.two{display:grid;grid-template-columns:1fr 1fr;gap:1rem}
.two>div{border:1px solid #d8d8d2;border-radius:6px;padding:.5rem .8rem}
.two h4{margin:.1rem 0 .3rem}.two dl{margin:0;font-size:.92rem}.two dt{font-weight:600;margin-top:.35rem}.two dd{margin:0}
.cited{border-left:3px solid #1f3a5f;padding-left:.8rem;margin:.6rem 0}
.cited h4{margin:.8rem 0 .3rem}.cited li{margin:.3rem 0}
.quote{white-space:pre-wrap;overflow-wrap:anywhere;background:#f2f2ee;border-radius:6px;padding:.5rem .7rem;font-size:.92rem}
.quote .n{font:13px/1.45 ui-monospace,Menlo,monospace;color:#555}
.cited code{background:#e9e9e2;border-radius:3px;padding:0 .15rem}
.printnote{display:none;font-size:.85rem;border:1px solid #1a1a1a;padding:.3rem .6rem}
@media print{.bar{position:static}.printnote{display:block}}
"""

JS = r"""
(function () {
"use strict";
const data = JSON.parse(document.getElementById("data").textContent);
const pageSha = document.querySelector('meta[name="page-sha256"]').content;
const KEY = "babregen-review:" + pageSha;

/*export:begin*/
function tomlString(text) {
  return JSON.stringify(text).replace(/\x7f/g, "\\u007f");
}
function tomlValue(type, value) {
  if (type === "text") return tomlString(String(value));
  if (type === "int") return String(value);
  if (type === "bool") return value ? "true" : "false";
  throw new Error("unknown type " + type);
}
function exportToml(table, meta, items, states) {
  const cell = (col, item, state, part) => {
    if (col.source === "const") return col.value;
    if (col.source === "meta") return meta[col.name];
    if (col.source === "item") return item.consts[col.name];
    if (col.source === "part") return part;
    if (col.source === "state") {
      const value = state[col.name];
      return value === undefined ? col.default : value;
    }
    throw new Error("unknown source " + col.source);
  };
  const lines = [];
  for (const col of table.top) {
    lines.push(col.key + " = " + tomlValue(col.type, cell(col, null, null)));
  }
  for (const item of items) {
    lines.push("", "[[" + table.table + "]]");
    for (const col of table.rows) {
      lines.push(col.key + " = " + tomlValue(col.type, cell(col, item, states[item.id])));
    }
    const apart = table.parts ? states[item.id][table.parts.question] || {} : {};
    for (const part of item.parts.filter(id => apart[id])) {
      lines.push("", "[[" + table.parts.table + "]]");
      for (const col of table.parts.rows) {
        const answer = { [col.name]: apart[part] };
        lines.push(col.key + " = " + tomlValue(col.type, cell(col, item, answer, part)));
      }
    }
  }
  return lines.join("\n") + "\n";
}
/*export:end*/

/*store:begin*/
function createStore(getStorage, key) {
  const kept = { saved: true, state: {} };
  let storage = null;
  try { storage = getStorage(); } catch (e) { kept.saved = false; }
  if (storage) {
    let raw = null;
    try { raw = storage.getItem(key); } catch (e) { kept.saved = false; }
    try { kept.state = JSON.parse(raw || "{}"); } catch (e) { kept.state = {}; }
  }
  if (!kept.state || typeof kept.state !== "object") kept.state = {};
  kept.save = function () {
    if (!storage || !kept.saved) { kept.saved = false; return; }
    try { storage.setItem(key, JSON.stringify(kept.state)); } catch (e) { kept.saved = false; }
  };
  return kept;
}
/*store:end*/

/*rule:begin*/
function isRequired(question, answers, consts) {
  const read = key => (answers[key] !== undefined ? answers[key] : consts[key]);
  return question.required ||
    (question.differs.length > 0 && read(question.differs[0]) !== read(question.differs[1]));
}
/*rule:end*/

const steps = data.steps;
const kept = createStore(() => window.localStorage, KEY);
const state = kept.state;
state.meta = state.meta || {};
state.items = state.items || {};
const notice = () => { find(document, "[data-storage]").hidden = kept.saved; };
const store = () => { kept.save(); notice(); };
const now = () => new Date().toISOString().replace(/\.\d+Z$/, "Z");
const find = (root, selector) => root.querySelector(selector);

function blocks(form) { return Array.from(form.querySelectorAll("[data-q]")); }
function read(form, st) {
  for (const block of blocks(form)) {
    const key = block.dataset.q;
    if (block.dataset.kind === "radio") {
      const picked = block.querySelector("input:checked");
      st[key] = picked ? picked.value : "";
    } else if (block.dataset.kind === "apart") {
      st[key] = {};
      for (const list of block.querySelectorAll("select")) {
        if (list.value) st[key][list.dataset.part] = list.value;
      }
    } else if (block.dataset.kind === "code") {
      st[key] = block.querySelector("textarea").value;
    } else {
      st[key] = block.querySelector("input,textarea").value.trim().replace(/\s+/g, " ");
    }
  }
}
function fill(form, st) {
  for (const block of blocks(form)) {
    const key = block.dataset.q, value = st[key] || "";
    if (block.dataset.kind === "radio") {
      for (const input of block.querySelectorAll("input")) input.checked = input.value === value;
    } else if (block.dataset.kind === "apart") {
      for (const list of block.querySelectorAll("select")) list.value = value[list.dataset.part] || "";
      if (Object.keys(value).length) block.querySelector("details").open = true;
    } else if (block.dataset.kind === "code") {
      const box = block.querySelector("textarea");
      box.value = st[key] === undefined ? box.defaultValue : value;
    } else {
      block.querySelector("input,textarea").value = value;
    }
  }
}
function lock(form, locked) {
  for (const el of form.querySelectorAll("input,textarea,select")) el.disabled = locked;
  find(form, "[data-save]").hidden = locked;
  find(form, "[data-change]").hidden = !locked;
}
function shown(value) {
  if (String(value).includes("\n")) return "(see the item)";
  if (!value || typeof value !== "object") return value || "";
  return Object.keys(value).map(part => part + ": " + value[part]).join(", ");
}
function review() {
  const table = find(document, "[data-review-table]");
  table.textContent = "";
  const row = (tag, cells) => {
    const tr = document.createElement("tr");
    for (const cell of cells) {
      const el = document.createElement(tag);
      if (typeof cell === "string") el.textContent = cell; else el.appendChild(cell);
      tr.appendChild(el);
    }
    table.appendChild(tr);
  };
  row("th", ["item"].concat(data.questions.map(q => q.key), [""]));
  for (const item of data.items) {
    const st = state.items[item.id] || {};
    const saved = Boolean(st[steps.save_key]);
    const section = document.getElementById(item.id);
    const jump = document.createElement("button");
    jump.type = "button";
    jump.className = "plain";
    jump.textContent = saved ? "Change" : "Open";
    jump.addEventListener("click", () => {
      find(section, saved ? "[data-change]" : "[data-start]").click();
      section.scrollIntoView();
    });
    row("td", [find(section, "h2").textContent]
      .concat(data.questions.map((q, i) => (saved ? shown(st[q.key]) : i ? "" : "not saved")), [jump]));
  }
}
function problem(form, st, item) {
  for (const q of data.questions) {
    const block = blocks(form).find(b => b.dataset.q === q.key);
    if (!block) continue;
    if (isRequired(q, st, item.consts) && !st[q.key]) return "Please answer: " + block.dataset.label;
    const same = Object.keys(block.dataset.kind === "apart" ? st[q.key] : {})
      .find(part => st[q.key][part] === st[block.dataset.of]);
    if (same) return same + ": choose \"as the group\" or another answer than that of the group";
  }
  return "";
}
function progress() {
  const done = data.items.filter(item => state.items[item.id] && state.items[item.id][steps.save_key]).length;
  const filled = data.meta.every(field => (state.meta[field.key] || "").trim() !== "");
  find(document, "[data-progress]").textContent = done + " of " + data.items.length + " done";
  const ready = done === data.items.length && filled;
  find(document, "[data-export]").disabled = !ready;
  find(document, "[data-submit-button]").disabled = !ready;
  find(document, "[data-submit-below]").disabled = !ready;
  review();
  notice();
}
function render(item, section) {
  const st = state.items[item.id];
  find(section, ".body").hidden = !st;
  find(section, "[data-start]").hidden = Boolean(st);
  if (!st) { progress(); return; }
  const form = find(section, "form");
  const saved = st[steps.save_key];
  fill(form, st);
  lock(form, Boolean(saved));
  const stamp = find(section, "[data-saved]");
  stamp.hidden = !saved;
  stamp.textContent = saved ? "Saved " + saved : "";
  section.classList.toggle("done", Boolean(saved));
  progress();
}

for (const item of data.items) {
  const section = document.getElementById(item.id);
  const form = find(section, "form");
  const error = find(form, "[data-error]");
  find(section, "[data-start]").addEventListener("click", () => {
    if (!state.items[item.id]) {
      state.items[item.id] = { [steps.start_key]: now() };
      store();
    }
    render(item, section);
  });
  form.addEventListener("input", () => {
    const st = state.items[item.id];
    if (!st || st[steps.save_key]) return;
    read(form, st);
    store();
  });
  find(form, "[data-save]").addEventListener("click", () => {
    const st = state.items[item.id];
    read(form, st);
    const message = problem(form, st, item);
    error.hidden = !message;
    error.textContent = message;
    if (message) { store(); return; }
    st[steps.save_key] = now();
    store();
    render(item, section);
  });
  find(form, "[data-change]").addEventListener("click", () => {
    const st = state.items[item.id];
    if (!st) return;
    delete st[steps.save_key];
    store();
    render(item, section);
  });
  render(item, section);
}

for (const field of data.meta) {
  const input = find(document, 'input[data-meta="' + field.key + '"]');
  input.value = state.meta[field.key] || input.defaultValue;
  state.meta[field.key] = input.value.trim();
  input.addEventListener("input", () => {
    state.meta[field.key] = input.value.trim();
    store();
    progress();
  });
}
function canSubmit(protocol) { return /^https?:$/.test(protocol); }
function answersText() {
  const meta = Object.assign({}, state.meta, { page_sha256: pageSha, exported_at: now() });
  return exportToml(data.export, meta, data.items, state.items);
}
const served = canSubmit(location.protocol);
find(document, ".bar").classList.toggle("served", served);
const button = find(document, "[data-export]");
button.textContent = served
  ? "Download the answers as a file (without the interface)"
  : "Download " + data.export.file_prefix + "-" + pageSha.slice(0, 8) + ".toml";
button.addEventListener("click", () => {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob([answersText()], { type: "text/plain" }));
  link.download = data.export.file_prefix + "-" + pageSha.slice(0, 8) + ".toml";
  document.body.appendChild(link);
  link.click();
  link.remove();
  find(document, served ? "[data-next-served]" : "[data-next]").hidden = false;
});
find(document, "[data-submit]").hidden = !served;
find(document, "[data-submit-below]").hidden = !served;
find(document, "[data-submit-below]").addEventListener("click", () => find(document, "[data-submit]").requestSubmit());
find(document, "[data-submit]").addEventListener("submit", () => {
  find(document, '[name="answers"]').value = answersText();
});
progress();
})();
"""
