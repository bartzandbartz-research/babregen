# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""One entry per command of the interface: its form, and what it runs.

A `Step` lists its fields, each chosen from a list that the server made or checked against
a limit, and a function that runs the command's value-returning function and returns an
`Outcome` of tables, text and the files written; no terminal text is captured. The four
writers run twice: ``phase=preview`` shows what would be written and writes nothing; the
follow-up form of the preview posts the same fields with ``phase=write``. The interface
does what the command does and edits no source file or record by hand.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from babregen.checks import Finding, exit_code, run_checks, summary_line
from babregen.compact import compaction_report, compaction_summary
from babregen.context import build_context
from babregen.measures import measures_table
from babregen.reports import deletion_test
from babregen.spec import CONSUMER_KINDS, DECISION_STATUSES, PACES, RegenSpec
from babregen.ui import html
from babregen.ui.jobs import Outcome
from babregen.ui.project import pilot_modules
from babregen.write import (
    add_consumer,
    add_intent,
    new_decision,
    scaffold_unit,
    write_unit,
)

__all__ = ["STEPS", "Context", "Field", "Step", "form_html", "read_values"]

MAX_TEXT = 20000
"""The longest text of a field, in characters."""

Values = dict[str, Any]


@dataclass(frozen=True)
class Context:
    """What a step may look at: the project root, its loaded records and the chosen pilots."""

    root: Path
    spec: RegenSpec
    pilots: tuple[str, ...] = ()


@dataclass(frozen=True)
class Field:
    """One field of a form."""

    name: str
    label: str
    kind: str = "text"
    options: str = ""
    required: bool = True
    help: str = ""


@dataclass(frozen=True)
class Step:
    """A command in the interface: ``run(context, values, phase)`` returns the `Outcome`.

    `phase` is ``run`` for a step that only reads, ``preview`` or ``write`` for a writer.
    """

    name: str
    title: str
    fields: tuple[Field, ...]
    run: Callable[[Context, Values, str], Outcome]
    writes: bool = False


def _pairs(values) -> list[tuple[str, str]]:
    return [(v, v) for v in values]


LISTS: dict[str, Callable[[Context], list[tuple[str, str]]]] = {
    "units": lambda c: _pairs(sorted(c.spec.units)),
    "decisions": lambda c: _pairs(sorted(c.spec.decisions)),
    "unrecorded": lambda c: _pairs(
        m for m in pilot_modules(c.spec, c.pilots) if m not in c.spec.units
    ),
    "paces": lambda c: _pairs(PACES),
    "kinds": lambda c: _pairs(CONSUMER_KINDS),
    "statuses": lambda c: _pairs(DECISION_STATUSES),
}
"""The lists that the server makes from the project, by name."""


def read_values(step: Step, context: Context, form: Mapping[str, list[str]]) -> Values:
    """The validated values of a form.

    Raises:
        ValueError: If a value is not one of the listed options, a required one is empty,
            or a text is longer than `MAX_TEXT` or holds a control character.
    """
    values: Values = {}
    for f in step.fields:
        got = form.get(f.name, [])
        if f.kind == "check":
            values[f.name] = got[:1] == ["on"]
            continue
        options = {v for v, _ in LISTS[f.options](context)} if f.options else set()
        if f.kind == "pick":
            if not set(got) <= options:
                raise ValueError(f"{f.label}: choose from the list")
            values[f.name] = sorted(got)
            continue
        text = (got[0] if got else "").replace("\r\n", "\n").strip()
        if len(text) > MAX_TEXT or re.search(r"[\x00-\x08\x0b-\x1f\x7f]", text):
            raise ValueError(
                f"{f.label}: the text is too long or has a control character"
            )
        if f.required and not text:
            raise ValueError(f"{f.label}: fill this in")
        if f.kind == "select" and text and text not in options:
            raise ValueError(f"{f.label}: choose from the list")
        values[f.name] = text
    return values


def form_html(
    step: Step, context: Context, token: str, chosen: Mapping[str, str]
) -> html.Html:
    """The form of a step; `chosen` preselects an option that the overview linked, if listed."""
    rows = []
    for f in step.fields:
        e, name = html.esc, f.name
        hint = f'<span class="note">{e(f.help)}</span>' if f.help else ""
        options = LISTS[f.options](context) if f.options else []
        if f.kind == "check":
            rows.append(
                f'<label><input type="checkbox" name="{name}"> {e(f.label)}</label><br>'
            )
        elif f.kind == "pick":
            boxes = "".join(
                f'<label><input type="checkbox" name="{name}" value="{e(v)}"> {e(t)}</label> '
                for v, t in options
            )
            rows.append(
                f"<fieldset><legend>{e(f.label)}</legend>{boxes}{hint}</fieldset>"
            )
        elif f.kind == "select":
            picked = chosen.get(name, "")
            items = "".join(
                f'<option value="{e(v)}"{" selected" if v == picked else ""}>{e(t)}</option>'
                for v, t in options
            )
            blank = (
                "" if picked in dict(options) else '<option value="">choose</option>'
            )
            field = f'<select name="{name}">{blank}{items}</select>'
            rows.append(f'<label class="text">{e(f.label)}{field}{hint}</label>')
        else:
            field = (
                f'<textarea name="{name}" rows="4"></textarea>'
                if f.kind == "area"
                else f'<input type="text" name="{name}">'
            )
            rows.append(f'<label class="text">{e(f.label)}{field}{hint}</label>')
    phase = '<input type="hidden" name="phase" value="preview">' if step.writes else ""
    return html.form(
        f"/step/{step.name}",
        token,
        "".join(rows) + phase,
        "Preview" if step.writes else "Run",
    )


# --- results as data: tables, text, files -----------------------------------------------


def _blocks(markdown: str) -> tuple[list[dict], str]:
    tables: list[dict] = []
    other: list[str] = []
    title = ""
    current: dict[str, Any] | None = None
    for line in markdown.splitlines():
        if line.startswith("|"):
            cells = [c.strip().strip("`") for c in line.strip().strip("|").split("|")]
            if current is None:
                current = {"title": title, "headers": cells, "rows": []}
                tables.append(current)
            elif not set(line) <= set("|-: "):
                current["rows"].append(cells)
            continue
        current = None
        if line.startswith("#"):
            title = line.lstrip("# ").strip()
        elif line.strip():
            other.append(line.strip())
    return tables, "\n".join(other)


def _findings(findings: list[Finding], title: str = "Findings") -> dict:
    rows = [
        [
            {"path": f.path, "line": f.line} if f.path else "",
            f.level,
            f.id,
            f.message,
            f.suggestion or "",
        ]
        for f in findings
    ]
    return {
        "title": title,
        "headers": ["file", "level", "id", "message", "similar"],
        "rows": rows,
    }


def _save(root: Path, rel_dir: str, stem: str, suffix: str, text: str) -> str:
    directory = root / rel_dir
    directory.mkdir(parents=True, exist_ok=True)
    path, k = directory / f"{stem}{suffix}", 2
    while path.exists():
        path, k = directory / f"{stem}-r{k}{suffix}", k + 1
    with path.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    return path.relative_to(root).as_posix()


# --- the steps that only read ------------------------------------------------------------


def _check(c: Context, v: Values, phase: str) -> Outcome:
    findings = run_checks(c.spec)
    code = exit_code(findings, bool(v["strict"]))
    summary = summary_line(c.spec, findings)
    return Outcome("result" if code else "ok", summary, tables=(_findings(findings),))


def _deletion(c: Context, v: Values, phase: str) -> Outcome:
    done = deletion_test(c.spec, str(v["unit"]))
    tables, text = _blocks(done.markdown)
    if done.gaps:
        tables.append(_findings(list(done.gaps), "Gaps"))
    summary = (
        "regenerable" if done.regenerable else f"not regenerable: {len(done.gaps)} gaps"
    )
    return Outcome(
        "ok" if done.regenerable else "result",
        summary,
        message=text,
        tables=tuple(tables),
    )


def _context(c: Context, v: Values, phase: str) -> Outcome:
    unit = str(v["unit"])
    bundle = build_context(c.spec, unit)
    digest = hashlib.sha256(bundle.encode("utf-8")).hexdigest()
    files = (
        (_save(c.root, "regen/runs/context", f"{unit}-{digest[:12]}", ".md", bundle),)
        if v["save"]
        else ()
    )
    message = f"sha256 {digest}, {len(bundle.encode('utf-8'))} bytes."
    texts = ({"title": "Bundle", "text": bundle},)
    return Outcome("ok", f"bundle of {unit}", message=message, texts=texts, files=files)


def _compact(c: Context, v: Values, phase: str) -> Outcome:
    findings = compaction_report(c.spec)
    return Outcome("ok", compaction_summary(findings), tables=(_findings(findings),))


def _measures(c: Context, v: Values, phase: str) -> Outcome:
    return Outcome(
        "ok", "measures of every unit", tables=tuple(_blocks(measures_table(c.spec))[0])
    )


# --- the writers: first a preview, then the write ------------------------------------------


def _lines(value: object) -> list[str]:
    return [line.strip() for line in str(value).splitlines() if line.strip()]


def _day(text: object) -> date | None:
    return date.fromisoformat(str(text)) if text else None


def _writer(step: str, button: str):

    def build(make):
        def run(c: Context, v: Values, phase: str) -> Outcome:
            path, text, then, found = make(c.spec, v, phase != "write")
            rel = path.resolve().relative_to(c.root.resolve()).as_posix()
            if phase != "write":
                form = {
                    "action": f"/step/{step}",
                    "fields": {**v, "phase": "write"},
                    "button": button,
                }
                message = (
                    f"This is what would be written to {rel}. Nothing is written yet."
                )
                return Outcome(
                    "ok",
                    f"preview: {rel}",
                    message=message,
                    texts=({"title": rel, "text": text},),
                    form=form,
                )
            tables = (_findings(list(found)),) if found else ()
            return Outcome(
                "ok",
                f"wrote {rel}",
                message=f"next: {then}",
                tables=tables,
                files=(rel,),
            )

        return run

    return build


@_writer("new-unit", "Write the record")
def _new_unit(spec: RegenSpec, v: Values, dry: bool):
    if dry:
        path, text = scaffold_unit(spec, str(v["module"]), str(v["pace"]))
        return path, text, "", ()
    done = write_unit(spec, str(v["module"]), str(v["pace"]))
    return done.path, done.text, done.next, done.findings


@_writer("add-intent", "Append the item")
def _add_intent(spec: RegenSpec, v: Values, dry: bool):
    done = add_intent(
        spec, str(v["unit"]), scope=str(v["scope"]), invariant=str(v["invariant"]),
        reason=str(v["reason"]), item_id=str(v["id"]) or None,
        evaluations=_lines(v["evaluations"]), decisions=list(v["decisions"]), dry_run=dry,
    )  # fmt: skip
    return done.path, done.text, done.next, done.findings


@_writer("add-consumer", "Append the consumer")
def _add_consumer(spec: RegenSpec, v: Values, dry: bool):
    done = add_consumer(
        spec, str(v["unit"]), str(v["ref"]), kind=str(v["kind"]) or None,
        note=str(v["note"]), dry_run=dry,
    )  # fmt: skip
    return done.path, done.text, done.next, done.findings


@_writer("new-decision", "Write the record")
def _new_decision(spec: RegenSpec, v: Values, dry: bool):
    options, reasons = _lines(v["alt_option"]), _lines(v["alt_reason"])
    if len(options) != len(reasons):
        raise ValueError(
            f"{len(options)} rejected options but {len(reasons)} reasons: one reason on each line"
        )
    done = new_decision(
        spec, str(v["id"]), title=str(v["title"]), driver=str(v["driver"]),
        decision=str(v["decision"]), approved_by=str(v["approved_by"]),
        decided_on=_day(v["date"]), status=str(v["status"]), review_after=_day(v["review_after"]),
        evidence=_lines(v["evidence"]), assumes=_lines(v["assumes"]),
        alternatives=list(zip(options, reasons, strict=True)), dry_run=dry,
    )  # fmt: skip
    return done.path, done.text, done.next, done.findings


# --- the table -----------------------------------------------------------------------------


def _fields(*specs: str) -> tuple[Field, ...]:
    out = []
    for spec in specs:
        name, label, *rest = spec.split("|")
        rest += [""] * (3 - len(rest))
        out.append(Field(name, label, rest[0] or "text", rest[1], rest[2] != "*"))
    return tuple(out)


_UNIT = "unit|Unit|select|units"
# fmt: off
STEPS: dict[str, Step] = {
    s.name: s
    for s in (
        Step("check", "Check", _fields("strict|Fail on warnings as well|check||*"), _check),
        Step("deletion-test", "Deletion test", _fields(_UNIT), _deletion),
        Step("context", "Context", _fields(_UNIT, "save|Save it below regen/runs/context/|check||*"), _context),
        Step("compact", "Compaction", (), _compact),
        Step("measures", "Measures", (), _measures),
        Step("new-unit", "New unit", _fields("module|Module|select|unrecorded", "pace|Pace|select|paces"), _new_unit, writes=True),
        Step("add-intent", "Add an intent item", _fields(_UNIT, "scope|Scope", "invariant|Invariant|area", "reason|Reason|area", "id|Id|text||*", "evaluations|Evaluations (one test name per line)|area||*", "decisions|Decisions|pick|decisions|*"), _add_intent, writes=True),
        Step("add-consumer", "Add a consumer", _fields(_UNIT, "ref|Reference (a repository path, or text for external)", "kind|Kind|select|kinds|*", "note|Note|text||*"), _add_consumer, writes=True),
        Step("new-decision", "New decision", _fields("id|Id (the file name without .toml)", "title|Title", "driver|Driver|area", "decision|Decision|area", "approved_by|Approved by", "date|Date (YYYY-MM-DD, empty: today)|text||*", "status|Status|select|statuses", "review_after|Review after (YYYY-MM-DD)|text||*", "evidence|Evidence (one reference per line)|area||*", "assumes|Assumes (one per line)|area||*", "alt_option|Rejected options (one per line)|area||*", "alt_reason|Reasons (one per line, same order)|area||*"), _new_decision, writes=True),
    )
}
"""The steps of the interface by name."""
