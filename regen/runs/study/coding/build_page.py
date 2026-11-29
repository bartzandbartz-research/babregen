"""Build coding.html: one page for the coding of the rejected runs (study-protocol, clause 12).

The page is built from the run directories, from the proposals in proposals/<run>.toml and
from the checks in proposals/<run>.check.toml. Every quote of a proposal is compared with
the file it is quoted from (proposals/check_quotes.py); a quote that does not match stops
the build. The page pre-selects no answer.

    python3 regen/runs/study/coding/build_page.py
"""
import html
import json
import pathlib
import re
import sys
import tomllib

HERE = pathlib.Path(__file__).resolve().parent
STUDY = HERE.parent
sys.path.insert(0, str(HERE / "proposals"))
import check_quotes  # noqa: E402

ORDER = ["measures-e-seed2-try1", "reports-e-seed1-try1", "reports-e-seed3-try1",
         "context-e-seed1-try1", "context-e-seed2-try1", "context-e-seed3-try1",
         "context-e-seed1-again-try1"]
CATEGORIES = check_quotes.CATEGORIES
# One sentence per category on how to tell it from its neighbour. Written by the operating
# agent as reading help; the definitions themselves are quoted from CODEBOOK.md.
HINTS = {
    "missing knowledge": "The records are silent on the point. If they say something that can be read "
                         "in two ways, it is ambiguous knowledge instead.",
    "ambiguous knowledge": "The records speak about the point, and the rebuild follows one fair reading "
                           "of them. If only one reading is fair, it is a generator error instead.",
    "byte-level pinning": "The rebuild behaves as the records say, and only exact text differs (a "
                          "heading, a blank, the wording of a message) that no intent item states. If "
                          "an intent item states the text, it is a generator error instead.",
    "generator error": "The records say it clearly, and the rebuild does not do it. If you cannot point "
                       "to the place in the records, it is missing knowledge instead.",
    "harness error": "The rebuild is not to blame: the driver or the judge failed, for instance a "
                     "timeout or a broken scoring environment.",
}
ROLE_NAMES = {"score": "Score file", "records": "Records", "rebuild": "Rebuild",
              "evaluation": "Evaluation", "gap report": "Gap report"}


def esc(text):
    return html.escape(str(text), quote=True)


def definitions():
    """The five definitions, word for word from CODEBOOK.md."""
    text = (HERE / "CODEBOOK.md").read_text(encoding="utf-8")
    found = dict(re.findall(r"^- ([a-z\- ]+): (.+)$", text, flags=re.M))
    assert list(found) == CATEGORIES, list(found)
    return found


def quote_html(quote):
    label = f"{ROLE_NAMES[quote['role']]}: {quote['file']}, line {quote['line']}"
    return (f'<figure class="quote {esc(quote["role"]).replace(" ", "-")}"><figcaption>{esc(label)}'
            f'</figcaption><pre>{esc(quote["text"])}</pre></figure>')


def load(run):
    problems = check_quotes.check(run)
    if problems:
        raise SystemExit(f"{run}: the proposal does not pass the check:\n" + "\n".join(problems))
    proposal = tomllib.loads((HERE / "proposals" / f"{run}.toml").read_text(encoding="utf-8"))
    record = tomllib.loads((STUDY / run / "run.toml").read_text(encoding="utf-8"))
    check_path = HERE / "proposals" / f"{run}.check.toml"
    check = tomllib.loads(check_path.read_text(encoding="utf-8")) if check_path.exists() else None
    if check is not None:
        assert isinstance(check.get("agrees"), bool) and check.get("category") in CATEGORIES, run
        assert str(check.get("comment", "")).strip(), run
    return proposal, record, check


def section(number, run, proposal, record, check):
    final = record["final"]["attempt"]
    attempts = {a["n"]: a for a in record["attempt"]}
    last = attempts[final]
    passed = last["evaluations_passed"]
    total = passed + last["evaluations_failed"] + last["evaluations_errors"]
    assert proposal["evaluations_failed"] == total - passed, run
    assert proposal["evaluations_total"] == total, run
    history = []
    for n in sorted(attempts):
        a = attempts[n]
        if a.get("wrote_module"):
            all_ = a["evaluations_passed"] + a["evaluations_failed"] + a["evaluations_errors"]
            history.append(f"attempt {n}: {a['evaluations_passed']} of {all_} passed")
        else:
            history.append(f"attempt {n}: no module written")
    out = [f'<section class="run" id="{esc(run)}" data-run="{esc(run)}">',
           f'<h2><span class="status" data-status></span>Run {number} of {len(ORDER)}: {esc(run)}</h2>',
           '<p class="facts">Unit <code>babregen.' + esc(record["unit"]) + '</code>, seed '
           + esc(record["generator"]["seed"]) + f', final attempt {final}. The final rebuild passes '
           f'<strong>{passed} of {total}</strong> evaluations. ' + esc("; ".join(history)) + '.</p>',
           '<button type="button" class="start" data-start>Start this run</button>',
           '<div class="body" hidden>',
           f'<h3>What failed, grouped by cause ({len(proposal["group"])} '
           f'{"cause" if len(proposal["group"]) == 1 else "causes"})</h3>',
           '<p class="small">An agent grouped the failures and chose the passages. A script compared every '
           'quoted line with its file.</p>']
    for index, group in enumerate(proposal["group"], 1):
        dominant = index == proposal["dominant_group"]
        records = [q for q in group["quote"] if q["role"] == "records"]
        others = [q for q in group["quote"] if q["role"] != "records"]
        out += [f'<div class="group{" dominant" if dominant else ""}">',
                f'<h4>Cause {index}: {esc(group["title"])} <span class="count">fails {group["evaluations"]} of '
                f'{total} evaluations{", proposed as dominant" if dominant else ""}</span></h4>',
                f'<p><strong>Expected:</strong> {esc(group["expected"])}</p>',
                f'<p><strong>Delivered:</strong> {esc(group["delivered"])}</p>']
        out += [quote_html(q) for q in others]
        if records:
            out += [quote_html(q) for q in records]
        else:
            out.append('<p class="nothing"><strong>Records:</strong> no passage found. Searched for: '
                       + esc(group["records_searched"]) + '</p>')
        out += ['<details><summary>The failing evaluations of this cause</summary><ul>'
                + "".join(f"<li><code>{esc(t)}</code></li>" for t in group["tests"]) + '</ul></details>',
                '</div>']
    out += ['<h3>Gap report of the generator</h3>',
            f'<p>Proposed answer to "does it name the dominant cause?": <strong>{esc(proposal["gap_report"])}'
            f'</strong>. {esc(proposal["gap_report_comment"])}</p>']
    out += [quote_html(q) for q in proposal.get("quote", [])]
    out += ['<div class="proposal"><h3>Proposal of an agent</h3>',
            f'<p><strong>Dominant cause:</strong> {esc(proposal["dominant_cause"])}</p>',
            f'<p><strong>Proposed category:</strong> <span class="cat">{esc(proposal["category"])}</span> '
            f'(confidence of the agent: {esc(proposal["confidence"])})</p>',
            f'<p><strong>Why this category:</strong> {esc(proposal["reason"])}</p>']
    if check is None:
        out.append('<p class="small">This proposal was not checked by a second agent.</p>')
    elif check["agrees"]:
        out.append(f'<p class="agree"><strong>Second agent:</strong> agrees. {esc(check["comment"])}</p>')
    else:
        out.append(f'<p class="disagree"><strong>Second agent disagrees</strong> and reads the run as '
                   f'<span class="cat">{esc(check["category"])}</span>. {esc(check["comment"])}</p>')
    out.append('</div>')
    name = esc(run)
    out += ['<form class="answer" data-form><h3>Your answer</h3>',
            '<fieldset><legend>1. Category of the run</legend>'
            + "".join(f'<label><input type="radio" name="category-{name}" value="{esc(c)}"> {esc(c)}</label>'
                      for c in CATEGORIES) + '</fieldset>',
            '<fieldset><legend>2. Do you follow the proposal (cause, category and reason)?</legend>'
            f'<label><input type="radio" name="follow-{name}" value="yes"> yes</label>'
            f'<label><input type="radio" name="follow-{name}" value="no"> no</label></fieldset>',
            '<fieldset><legend>3. Your confidence</legend>'
            + "".join(f'<label><input type="radio" name="confidence-{name}" value="{v}"> {v}</label>'
                      for v in ("high", "medium", "low")) + '</fieldset>',
            '<fieldset><legend>4. Does the gap report name the dominant cause?</legend>'
            + "".join(f'<label><input type="radio" name="gap-{name}" value="{v}"> {v}</label>'
                      for v in ("yes", "partly", "no")) + '</fieldset>',
            f'<label class="text">5. Reason <span class="small">(required if you do not follow the proposal: '
            f'the cause and why this category)</span><textarea name="reason-{name}" rows="3"></textarea></label>',
            f'<label class="text">6. Note <span class="small">(optional)</span>'
            f'<textarea name="note-{name}" rows="2"></textarea></label>',
            '<p class="error" data-error hidden></p>',
            '<button type="button" data-save>Save answer</button> '
            '<button type="button" data-change hidden>Change answer</button>',
            '<span class="saved" data-saved hidden></span>',
            '</form></div></section>']
    return "\n".join(out)


def data_for_export(run, proposal, record):
    dominant = proposal["group"][proposal["dominant_group"] - 1]

    def evidence(role):
        quotes = [q for q in dominant["quote"] if q["role"] == role]
        if not quotes:
            return "nothing found; searched for " + dominant["records_searched"]
        return f"{quotes[0]['file']}:{quotes[0]['line']}: {quotes[0]['text']}"

    others = [{"category": g["category"], "what": g["title"], "evaluations": str(g["evaluations"])}
              for i, g in enumerate(proposal["group"], 1) if i != proposal["dominant_group"]]
    return {"name": run, "final_attempt": record["final"]["attempt"], "category": proposal["category"],
            "dominant_cause": proposal["dominant_cause"], "bundle_evidence": evidence("records"),
            "candidate_evidence": evidence("rebuild"),
            "evaluations_affected": f"{dominant['evaluations']} of {proposal['evaluations_total']}",
            "reason": proposal["reason"], "other_causes": others}


CSS = """
body{font:16px/1.5 system-ui,sans-serif;color:#1a1a1a;background:#f6f6f4;margin:0}
main{max-width:60rem;margin:0 auto;padding:1rem 1.5rem 6rem}
h1{font-size:1.6rem;margin:.5rem 0}h2{font-size:1.25rem;margin:0 0 .3rem}h3{font-size:1.05rem;margin:1.2rem 0 .3rem}
h4{font-size:1rem;margin:0 0 .3rem}code,pre{font:13px/1.45 ui-monospace,Menlo,monospace}
.top,.run{background:#fff;border:1px solid #d8d8d2;border-radius:8px;padding:1rem 1.25rem;margin:1rem 0}
.steps{margin:.3rem 0 .6rem 1.2rem;padding:0}.small{font-size:.85rem;color:#555}
table{border-collapse:collapse;width:100%;font-size:.92rem}td,th{border-top:1px solid #e2e2dc;padding:.35rem .5rem;text-align:left;vertical-align:top}
.bar{position:sticky;top:0;background:#1f3a5f;color:#fff;padding:.5rem 1.5rem;display:flex;gap:1rem;align-items:center;z-index:5}
.bar button{margin-left:auto}.bar a{color:#fff;margin-right:.4rem}
button{font:inherit;padding:.4rem .9rem;border-radius:6px;border:1px solid #1f3a5f;background:#1f3a5f;color:#fff;cursor:pointer}
button[disabled]{opacity:.45;cursor:not-allowed}button[data-change]{background:#fff;color:#1f3a5f}
.group{border-left:4px solid #b9b9b0;padding:.2rem 0 .2rem .9rem;margin:.9rem 0}.group.dominant{border-color:#1f3a5f}
.count{font-weight:400;color:#555;font-size:.9rem}
.quote{margin:.5rem 0}.quote figcaption{font-size:.8rem;color:#555}
.quote pre{background:#f2f2ee;border-radius:6px;padding:.5rem .7rem;margin:.15rem 0 0;white-space:pre-wrap;overflow-wrap:anywhere}
.quote.records pre{background:#eaf1ea}.quote.rebuild pre{background:#f5ecec}
.nothing{background:#fff6dc;padding:.4rem .6rem;border-radius:6px}
.proposal{background:#eef2f8;border:1px dashed #1f3a5f;border-radius:8px;padding:.2rem 1rem .6rem;margin-top:1.2rem}
.cat{font-weight:600}.disagree{background:#fde8e4;padding:.4rem .6rem;border-radius:6px}
.answer{border-top:2px solid #1f3a5f;margin-top:1.2rem}
fieldset{border:0;padding:0;margin:.7rem 0}legend{font-weight:600;padding:0}
fieldset label{display:inline-block;margin:.2rem 1.1rem .2rem 0}label.text{display:block;font-weight:600;margin:.7rem 0}
textarea{display:block;width:100%;box-sizing:border-box;font:inherit;margin-top:.2rem}
.error{color:#a01818;font-weight:600}.saved{color:#1d6b2f;font-weight:600;margin-left:.6rem}
.status{display:inline-block;width:1.4rem}.done>h2 .status::before{content:"\\2713";color:#1d6b2f}
"""

JS = r"""
const KEY = "babregen-study-0.1.0-coding";
const state = JSON.parse(localStorage.getItem(KEY) || "{}");
const now = () => new Date().toISOString().replace(/\.\d+Z$/, "Z");
const store = () => localStorage.setItem(KEY, JSON.stringify(state));
const picked = (form, name, run) => { const el = form.querySelector(`input[name="${name}-${run}"]:checked`); return el ? el.value : ""; };
function lock(section, locked) {
  section.querySelectorAll("form input, form textarea").forEach(el => el.disabled = locked);
  section.querySelector("[data-save]").hidden = locked;
  section.querySelector("[data-change]").hidden = !locked;
}
function progress() {
  const done = ORDER.filter(run => state[run] && state[run].ended_at).length;
  document.querySelector("[data-progress]").textContent = `${done} of ${ORDER.length} runs coded`;
  document.querySelector("[data-export]").disabled = done !== ORDER.length;
}
document.querySelectorAll("section.run").forEach(section => {
  const run = section.dataset.run, form = section.querySelector("form"), body = section.querySelector(".body");
  const error = section.querySelector("[data-error]"), saved = section.querySelector("[data-saved]");
  const open = () => { body.hidden = false; section.querySelector("[data-start]").hidden = true; };
  const mine = state[run];
  if (mine) {
    open();
    for (const key of ["category", "follow", "confidence", "gap"]) {
      const el = mine[key] && form.querySelector(`input[name="${key}-${run}"][value="${mine[key]}"]`);
      if (el) el.checked = true;
    }
    form.querySelector(`[name="reason-${run}"]`).value = mine.reason || "";
    form.querySelector(`[name="note-${run}"]`).value = mine.note || "";
    if (mine.ended_at) { lock(section, true); section.classList.add("done"); saved.hidden = false; saved.textContent = "Saved " + mine.ended_at; }
  }
  section.querySelector("[data-start]").addEventListener("click", () => {
    state[run] = state[run] || { started_at: now(), revisions: 0 }; store(); open();
  });
  form.addEventListener("change", () => {
    const entry = state[run];
    if (!entry || entry.ended_at) return;
    for (const key of ["category", "follow", "confidence", "gap"]) entry[key] = picked(form, key, run);
    entry.reason = form.querySelector(`[name="reason-${run}"]`).value.trim();
    entry.note = form.querySelector(`[name="note-${run}"]`).value.trim();
    store();
  });
  section.querySelector("[data-save]").addEventListener("click", () => {
    const entry = state[run];
    for (const key of ["category", "follow", "confidence", "gap"]) entry[key] = picked(form, key, run);
    entry.reason = form.querySelector(`[name="reason-${run}"]`).value.trim();
    entry.note = form.querySelector(`[name="note-${run}"]`).value.trim();
    let problem = "";
    if (!entry.category || !entry.follow || !entry.confidence || !entry.gap) problem = "Please answer questions 1 to 4.";
    else if (entry.follow === "yes" && entry.category !== PROPOSALS[run].category) problem = "You chose a category other than the proposed one. Then answer question 2 with no and give your reason.";
    else if (entry.follow === "no" && !entry.reason) problem = "You do not follow the proposal: please give your reason in field 5.";
    error.hidden = !problem; error.textContent = problem;
    if (problem) { store(); return; }
    entry.ended_at = now(); store(); lock(section, true); section.classList.add("done");
    saved.hidden = false; saved.textContent = "Saved " + entry.ended_at; progress();
  });
  section.querySelector("[data-change]").addEventListener("click", () => {
    const entry = state[run]; entry.revisions = (entry.revisions || 0) + 1; delete entry.ended_at; store();
    lock(section, false); section.classList.remove("done"); saved.hidden = true; progress();
  });
});
const q = text => '"' + String(text).replace(/\\/g, "\\\\").replace(/"/g, '\\"').replace(/\n/g, "\\n").replace(/\t/g, "\\t").replace(/\r/g, "") + '"';
function toml() {
  const lines = ["# Coding of the rejected runs (study-protocol, clause 12, with deviation C2).",
    "# Written by coding.html from the answers that the author clicked and typed. Where",
    "# proposal_followed is true, the fields named in from_proposal are those of the agent's",
    "# proposal in proposals/<run>.toml; every other value is the author's.",
    'coder = "author"', "exported_at = " + q(now()), ""];
  for (const run of ORDER) {
    const mine = state[run], prop = PROPOSALS[run], follow = mine.follow === "yes";
    const from = follow ? ["dominant_cause", "bundle_evidence", "candidate_evidence", "evaluations_affected", "other_causes"] : [];
    if (follow && !mine.reason) from.push("reason");
    const other = follow ? prop.other_causes.map(o => `{ category = ${q(o.category)}, what = ${q(o.what)}, evaluations = ${q(o.evaluations)} }`).join(", ") : "";
    lines.push("[[run]]", "name = " + q(run), "final_attempt = " + prop.final_attempt,
      "started_at = " + q(mine.started_at), "ended_at = " + q(mine.ended_at),
      "category = " + q(mine.category), "confidence = " + q(mine.confidence),
      "dominant_cause = " + q(follow ? prop.dominant_cause : ""),
      "bundle_evidence = " + q(follow ? prop.bundle_evidence : ""),
      "candidate_evidence = " + q(follow ? prop.candidate_evidence : ""),
      "evaluations_affected = " + q(follow ? prop.evaluations_affected : ""),
      "reason = " + q(mine.reason || (follow ? prop.reason : "")),
      "other_causes = [" + other + "]",
      "gap_report_names_cause = " + q(mine.gap), "note = " + q(mine.note || ""),
      "proposal_category = " + q(prop.category), "proposal_followed = " + follow,
      "from_proposal = [" + from.map(q).join(", ") + "]", "revisions = " + (mine.revisions || 0), "");
  }
  return lines.join("\n");
}
document.querySelector("[data-export]").addEventListener("click", () => {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob([toml()], { type: "text/plain" }));
  link.download = "coding-author.toml"; document.body.appendChild(link); link.click(); link.remove();
});
progress();
"""


def build():
    defs = definitions()
    loaded = {run: load(run) for run in ORDER}
    rows = "".join(f"<tr><th>{esc(c)}</th><td>{esc(defs[c])}</td><td>{esc(HINTS[c])}</td></tr>" for c in CATEGORIES)
    sections = "\n".join(section(i, run, *loaded[run]) for i, run in enumerate(ORDER, 1))
    proposals = {run: data_for_export(run, loaded[run][0], loaded[run][1]) for run in ORDER}
    links = " ".join(f'<a href="#{esc(run)}">{i}</a>' for i, run in enumerate(ORDER, 1))
    page = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Coding of the rejected runs: babregen 0.1.0</title><style>{CSS}</style></head><body>
<div class="bar"><strong data-progress></strong><span>Runs: {links}</span>
<button type="button" data-export disabled>Download coding-author.toml</button></div>
<main>
<h1>Coding of the rejected runs</h1>
<div class="top">
<p>Seven runs of the study on babregen 0.1.0 were rejected. For each run you decide which of five
categories explains the rejection. Everything you need for a run is in its section.</p>
<ol class="steps">
<li>Click <em>Start this run</em>. The page notes the time.</li>
<li>Read the causes, the passages and the proposal of the agent.</li>
<li>Answer questions 1 to 4. Nothing is selected for you. Give a reason if you do not follow the proposal.</li>
<li>Click <em>Save answer</em>. The page notes the time and keeps your answers when you close the browser.</li>
<li>After the seventh run, click <em>Download coding-author.toml</em> in the blue bar.</li>
</ol>
<table><tr><th>Category</th><th>Definition of the codebook</th><th>How to tell it from its neighbour</th></tr>{rows}</table>
<p class="small">"The records" are what the generator saw (<code>bundle.md</code>). The category of a run is that of
its dominant cause: the cause that keeps the most evaluations from passing. The proposals are those of agents; the
decision is yours.</p>
</div>
{sections}
</main>
<script>const ORDER = {json.dumps(ORDER)}; const PROPOSALS = {json.dumps(proposals).replace("</", "<\\/")};
{JS}</script></body></html>
"""
    assert not re.search(r"<(input|option)[^>]*\b(checked|selected)\b", page), "an answer is pre-selected"
    assert "/Users/" not in page.replace("/Users/USER", "")
    (HERE / "coding.html").write_text(page, encoding="utf-8")
    print(f"coding.html: {len(ORDER)} runs, {len(page.encode('utf-8'))} bytes, all quotes match")


if __name__ == "__main__":
    build()
