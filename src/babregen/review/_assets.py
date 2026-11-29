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
that is blocked or throws.
"""

from __future__ import annotations

__all__ = ["CSS", "EXPORT_BEGIN", "EXPORT_END", "JS", "STORE_BEGIN", "STORE_END"]

EXPORT_BEGIN = "/*export:begin*/"
EXPORT_END = "/*export:end*/"
STORE_BEGIN = "/*store:begin*/"
STORE_END = "/*store:end*/"

CSS = """\
body{font:16px/1.5 system-ui,sans-serif;color:#1a1a1a;background:#f6f6f4;margin:0}
main{max-width:60rem;margin:0 auto;padding:1rem 1.5rem 6rem}
h1{font-size:1.5rem;margin:.5rem 0}h2{font-size:1.2rem;margin:0 0 .3rem}
h3{font-size:1.05rem;margin:1rem 0 .3rem}
code,pre{font:13px/1.45 ui-monospace,Menlo,monospace}
pre{background:#f2f2ee;border-radius:6px;padding:.5rem .7rem;white-space:pre-wrap;overflow-wrap:anywhere}
.top,.item{background:#fff;border:1px solid #d8d8d2;border-radius:8px;padding:1rem 1.25rem;margin:1rem 0}
.item.done{border-color:#1d6b2f}
.small{font-size:.85rem;color:#555}
table{border-collapse:collapse;width:100%;font-size:.92rem}
td,th{border-top:1px solid #e2e2dc;padding:.35rem .5rem;text-align:left;vertical-align:top}
.bar{position:sticky;top:0;background:#1f3a5f;color:#fff;padding:.5rem 1.5rem;display:flex;gap:1rem;align-items:center;flex-wrap:wrap;z-index:5}
.bar label{display:inline-flex;gap:.4rem;align-items:center}
.bar button{margin-left:auto}
button{font:inherit;padding:.4rem .9rem;border-radius:6px;border:1px solid #1f3a5f;background:#1f3a5f;color:#fff;cursor:pointer}
button[disabled]{opacity:.45;cursor:not-allowed}
button.plain{background:#fff;color:#1f3a5f}
details{margin:.5rem 0}summary{cursor:pointer}
form{border-top:2px solid #1f3a5f;margin-top:1rem}
fieldset{border:0;padding:0;margin:.7rem 0}legend{font-weight:600;padding:0}
fieldset label{display:inline-block;margin:.2rem 1.1rem .2rem 0}
label.text{display:block;font-weight:600;margin:.7rem 0}
input[type=text],textarea{display:block;width:100%;box-sizing:border-box;font:inherit;margin-top:.2rem}
.storage{margin:0;padding:.4rem 1.5rem;background:#fff3cd;color:#664d03}
.error{color:#a01818;font-weight:600}.saved{color:#1d6b2f;font-weight:600;margin-left:.6rem}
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
  const cell = (col, item, state) => {
    if (col.source === "const") return col.value;
    if (col.source === "meta") return meta[col.name];
    if (col.source === "item") return item.consts[col.name];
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
    } else {
      st[key] = block.querySelector("input,textarea").value.trim();
    }
  }
}
function fill(form, st) {
  for (const block of blocks(form)) {
    const key = block.dataset.q, value = st[key] || "";
    if (block.dataset.kind === "radio") {
      for (const input of block.querySelectorAll("input")) input.checked = input.value === value;
    } else {
      block.querySelector("input,textarea").value = value;
    }
  }
}
function lock(form, locked) {
  for (const el of form.querySelectorAll("input,textarea")) el.disabled = locked;
  const button = find(form, "[data-save]");
  if (button) button.hidden = locked;
}
function problem(set, form, st) {
  for (const q of data.questions[set]) {
    const block = blocks(form).find(b => b.dataset.q === q.key);
    if (!block) continue;
    const needed = q.required || (q.differs.length && st[q.differs[0]] !== st[q.differs[1]]);
    if (needed && !st[q.key]) return "Please answer: " + block.dataset.label;
  }
  return "";
}
function isDone(item, st) {
  return Boolean(item.has_after ? st[steps.second_key] : st[steps.first_key]);
}
function progress() {
  const done = data.items.filter(item => state.items[item.id] && isDone(item, state.items[item.id])).length;
  const filled = data.meta.every(field => (state.meta[field.key] || "").trim() !== "");
  find(document, "[data-progress]").textContent = done + " of " + data.items.length + " done";
  find(document, "[data-export]").disabled = !(done === data.items.length && filled);
  notice();
}
function render(item, section) {
  const st = state.items[item.id];
  find(section, ".body").hidden = !st;
  find(section, "[data-start]").hidden = Boolean(st);
  if (!st) return;
  const first = find(section, 'form[data-set="first"]');
  const second = find(section, 'form[data-set="second"]');
  const savedFirst = Boolean(st[steps.first_key]);
  fill(first, st);
  lock(first, savedFirst);
  const reveal = find(section, "[data-after]");
  if (item.has_after) {
    if (savedFirst && !reveal.dataset.filled) {
      reveal.innerHTML = item.after_html;
      reveal.dataset.filled = "1";
    }
    reveal.hidden = !savedFirst;
    second.hidden = !savedFirst;
    fill(second, st);
    lock(second, Boolean(st[steps.second_key]));
    const change = find(second, "[data-change]");
    change.hidden = steps.final || !st[steps.second_key];
  }
  const stamp = find(section, "[data-saved]");
  const last = item.has_after ? st[steps.second_key] : st[steps.first_key];
  stamp.hidden = !last;
  stamp.textContent = last ? "Saved " + last : "";
  section.classList.toggle("done", isDone(item, st));
  progress();
}

for (const item of data.items) {
  const section = document.getElementById(item.id);
  const first = find(section, 'form[data-set="first"]');
  const second = find(section, 'form[data-set="second"]');
  find(section, "[data-start]").addEventListener("click", () => {
    if (!state.items[item.id]) {
      state.items[item.id] = { [steps.start_key]: now() };
      store();
    }
    render(item, section);
  });
  const forms = [["first", first, steps.first_key], ["second", second, steps.second_key]];
  for (const [set, form, timeKey] of forms) {
    if (!form) continue;
    const error = find(form, "[data-error]");
    form.addEventListener("input", () => {
      const st = state.items[item.id];
      if (!st || st[timeKey]) return;
      read(form, st);
      store();
    });
    find(form, "[data-save]").addEventListener("click", () => {
      const st = state.items[item.id];
      read(form, st);
      const message = problem(set, form, st);
      error.hidden = !message;
      error.textContent = message;
      if (message) { store(); return; }
      st[timeKey] = now();
      store();
      render(item, section);
    });
  }
  if (second) {
    find(second, "[data-change]").addEventListener("click", () => {
      const st = state.items[item.id];
      st[steps.revisions_key] = (st[steps.revisions_key] || 0) + 1;
      delete st[steps.second_key];
      store();
      render(item, section);
    });
  }
  render(item, section);
}

for (const field of data.meta) {
  const input = find(document, 'input[data-meta="' + field.key + '"]');
  input.value = state.meta[field.key] || "";
  input.addEventListener("input", () => {
    state.meta[field.key] = input.value.trim();
    store();
    progress();
  });
}
const button = find(document, "[data-export]");
button.textContent = "Download " + data.export.file_prefix + "-" + pageSha.slice(0, 8) + ".toml";
button.addEventListener("click", () => {
  const meta = Object.assign({}, state.meta, { page_sha256: pageSha, exported_at: now() });
  const text = exportToml(data.export, meta, data.items, state.items);
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob([text], { type: "text/plain" }));
  link.download = data.export.file_prefix + "-" + pageSha.slice(0, 8) + ".toml";
  document.body.appendChild(link);
  link.click();
  link.remove();
});
progress();
})();
"""
