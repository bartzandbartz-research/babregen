# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The route table and the pages.

`ROUTES` is the one list of what the server answers: a method, a pattern for the whole
path and a function. No address is mapped to the disk; a path that matches no pattern is
unknown, however it is written. The server (`babregen.ui.server`) checks the host, the
session, the origin and the token before it asks `resolve`; a function here gets a
`Request` and returns a `Response`, and a POST that changes something runs through
`JobStore.run` and answers with a redirect to the page of its job. A new page is one entry of
`ROUTES` (the pages of the two human steps are the entries of `babregen.ui.review_pages`), built
with `babregen.ui.html` and, if it changes anything, a job made by `babregen.ui.web.start`.
"""

from __future__ import annotations

import re
import shlex
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import quote

from babregen._tools import ConfigurationError
from babregen.spec import SpecError
from babregen.ui import commit, config, html, review_pages, sections, status, steps
from babregen.ui.jobs import HIDDEN_LOG_KINDS, JOB_ID, Busy, Job, Outcome
from babregen.ui.project import below_project, load, packages
from babregen.ui.web import (
    App,
    Handler,
    Request,
    Response,
    Route,
    bar,
    busy,
    file_states,
    problem,
    redirect,
    render,
    start,
    state_badge,
    unreadable,
)

__all__ = ["ROUTES", "App", "Request", "Response", "Route", "resolve"]


# --- start page and pilots -------------------------------------------------------


def start_page(request: Request) -> Response:
    """``GET /``: the project and its package directories as check boxes."""
    app = request.app
    loaded = load(app.project.root)
    chosen = config.load_ui(app.project.root).pilots
    root = app.project.root
    if loaded.spec is None:
        return render(request, "Start", unreadable(request, loaded))
    spec = loaded.spec
    found = packages(spec)
    rows = []
    for package in found:
        box = html.Html(
            f'<input type="checkbox" name="pilot" value="{html.esc(package.name)}"'
            f'{" checked" if package.name in chosen else ""}>'
        )
        modules = ", ".join(m.rsplit(".", 1)[-1] for m in package.modules) or "none"
        rows.append(
            [
                box,
                package.name,
                package.path,
                f"{len(package.modules)} modules: {modules}",
                f"{len(package.recorded)} unit records",
            ]
        )
    if found:
        fields = html.table(["", "package", "directory", "modules", "records"], rows)
        choice = html.form("/pilots", request.token, fields, "Save and continue")
    else:
        choice = html.Html(
            "<p>The directory of the package "
            f"<code>{html.esc(spec.architecture.package)}</code> was not found below "
            f"<code>{html.esc(spec.architecture.source_dir)}</code>.</p>"
        )
    body = (
        f"<p>Project <strong>{html.esc(app.project.name)}</strong> "
        f"(regen/architecture.toml found, package "
        f'"{html.esc(spec.architecture.package)}"; '
        f"{html.editor_link(root / 'regen' / 'architecture.toml', text='open')})</p>"
        "<h2>Where is babregen applied?</h2>"
        '<p class="note">A pilot is a package directory whose modules become units. '
        "Tick the directories; nothing is chosen for you.</p>"
        f"{choice}"
    )
    return render(request, "Start", body)


def _pilots_job(app: App, pilots: tuple[str, ...]) -> Callable[[], Outcome]:
    def work() -> Outcome:
        current = config.load_ui(app.project.root)
        path = config.write_ui(app.project.root, replace(current, pilots=pilots))
        relative = path.relative_to(app.project.root).as_posix()
        return Outcome(
            "ok",
            f"{len(pilots)} pilots chosen",
            message=f"{relative} was written.",
            files=(relative,),
            next=({"text": "Open the overview", "href": "/overview"},),
        )

    return work


def post_pilots(request: Request) -> Response:
    """``POST /pilots``: a job that writes ``regen/ui.toml``."""
    app = request.app
    loaded = load(app.project.root)
    if loaded.spec is None:
        return problem(request, 400, "Pilots", loaded.problem)
    listed = {package.name for package in packages(loaded.spec)}
    posted = tuple(dict.fromkeys(request.form.get("pilot", [])))
    if not posted:
        return problem(request, 400, "Pilots", "Choose at least one package directory.")
    unknown = [name for name in posted if name not in listed]
    if unknown:
        return problem(
            request, 400, "Pilots", "These are not package directories of the list."
        )
    ordered = tuple(name for name in sorted(listed) if name in posted)
    return start(
        request,
        "pilots",
        "Choose the pilots",
        {"pilots": list(ordered)},
        _pilots_job(app, ordered),
        True,
    )


# --- overview --------------------------------------------------------------------


OVERVIEW_REFRESH = 10
"""Seconds after which the overview reloads itself while a gate waits for the operator."""


def _not_committed(app: App) -> int:
    written = sorted({name for job in app.store.all() for name in job.files})
    return sum(1 for state in file_states(app, written).values() if state != "clean")


def _step_address(step: str, unit: str) -> str:
    """The address of a step page with the unit of the row chosen in its form."""
    key = "module" if step == "new-unit" else "unit"
    return f"/step/{step}" + ("" if step == "check" else f"?{key}={quote(unit)}")


def _cell(unit: str, cell: status.Cell) -> html.Html:
    if not cell.step:
        return html.badge(cell.text, cell.kind)
    return html.link(
        _step_address(cell.step, unit), cell.text, new_tab=True, kind=cell.kind
    )


def _unit_rows(root: Path, row: status.UnitRow) -> list[list[object]]:
    first = (
        html.editor_link(root / row.record, text=row.module)
        if row.record
        else row.module
    )
    cells: list[object] = [first, *(_cell(row.module, c) for c in row.cells)]
    out: list[list[object]] = [cells]
    if row.next:
        why = html.esc(row.blocked)
        if row.where[0]:
            why = f"{why} {html.editor_link(root / row.where[0], row.where[1], 'open')}"
        go = "".join(
            f" {html.link(_step_address(name, row.module), name, new_tab=True, kind='')}"
            for name in row.go
        )
        if row.review:
            opens = f"open the {row.review.split('-')[0]}"
            go += f" {html.link(f'/review/{row.review}/', opens, new_tab=True)}"
        text = f"next: {html.esc(row.next)}{go}" + (
            f"<br>{row.label}: {why}" if row.blocked else ""
        )
        if row.hint:
            said = f" <code>{html.esc(row.command)}</code>" if row.command else ""
            text += f"<br>{html.esc(row.hint)}{said}"
        out.append([html.Html(""), html.Html(text)] + [""] * 6)
    return out


def _review_rows(reviews: tuple[status.ReviewDir, ...]) -> html.Html:
    rows: list[list[object]] = []
    for r in reviews:
        text = html.esc(r.next) + (
            f"<br>{r.label}: {html.esc(r.blocked)}" if r.blocked else ""
        )
        facts = ", ".join(r.facts)
        opened = html.link(f"/review/{r.id}/", r.path, new_tab=True)
        rows.append([opened, r.kind, html.badge(r.stage), html.Html(text), facts])
    return html.table(["directory", "kind", "stage", "next", "facts"], rows)


STUDY_STEPS = ("score", "mutate", "local", "rescore", "gate-start", "coding-start")
"""The steps that write into the study directory, in the order of a study."""


def _study_section(study: str, found: status.Results) -> str:
    """The study directory: the steps that write into it and what it holds."""
    links = " ".join(
        html.link(f"/step/{name}", name, new_tab=True) for name in STUDY_STEPS
    )
    rows = status.study_rows(found, study)
    held = (
        html.table(["part", "name", "unit", "result"], rows)
        if rows
        else "<p>It holds no control, no mutation report and no run yet.</p>"
    )
    return (
        f"<h2>Study {html.esc(study)}</h2>"
        '<p class="note">These steps write into the study directory, in the places that '
        "babregen report reads: score a control, mutate, local (the canary and the runs), "
        "rescore, and the starts of the gate and of the coding. Commit after the last "
        "run: a commit between two runs gives them different base commits.</p>"
        f"<p>{links}</p>{held}"
    )


def overview_page(request: Request) -> Response:
    """``GET /overview``: the state of every unit of the pilots and the review directories."""
    app = request.app
    loaded = load(app.project.root)
    chosen = config.load_ui(app.project.root)
    counters = bar(app) + [("not committed", _not_committed(app))]
    if loaded.spec is None:
        return render(
            request, "Overview", unreadable(request, loaded), counters=counters
        )
    if not chosen.pilots:
        body = html.Html(
            "<p>No pilot is chosen yet. "
            f"{html.link('/', 'Choose the package directories')} first.</p>"
        )
        return render(request, "Overview", body, counters=counters)
    found = status.find_results(app.project.root, chosen.study_dir)
    reviews = status.review_dirs(loaded.spec, found)
    sections = []
    heads = ["unit", *status.COLUMNS]
    for pilot in status.pilot_status(loaded.spec, chosen.pilots, reviews, found):
        title = f"<h2>Pilot {html.esc(pilot.package)}</h2>"
        if pilot.problem:
            sections.append(f'{title}<p class="error">{html.esc(pilot.problem)}</p>')
            continue
        rows = [r for row in pilot.rows for r in _unit_rows(app.project.root, row)]
        sections.append(
            f'{title}<p class="note">{html.esc(pilot.path)}</p>'
            + html.table(heads, rows)
        )
    tools = " ".join(
        html.link(f"/step/{name}", name, new_tab=True)
        for name in (
            "check",
            "compact",
            "measures",
            "new-decision",
            "schema",
            "explain",
            "example",
        )
    )
    sections.append(f"<h2>Steps without a unit</h2><p>{tools}</p>")
    if chosen.study:
        sections.append(_study_section(chosen.study_dir, found))
    if found.unreadable:
        rows = [[name, reason] for name, reason in found.unreadable]
        sections.append(
            "<h2>Files that cannot be read</h2>"
            '<p class="note">These files below regen/runs/ are left out of the table above.</p>'
            + html.table(["file", "reason"], rows)
        )
    sections.append("<h2>Review directories</h2>")
    if reviews:
        sections.append(_review_rows(reviews))
    else:
        sections.append("<p>There is none below regen/runs/.</p>")
    # a step of the operator changes the state without a request: look again by itself
    refresh = OVERVIEW_REFRESH if status.waits_for_operator(reviews) else 0
    return render(
        request, "Overview", "".join(sections), counters=counters, refresh=refresh
    )


# --- jobs ------------------------------------------------------------------------


def _job_row(job: Job) -> list[object]:
    return [
        html.link(f"/jobs/{job.id}", job.id),
        job.kind,
        job.title,
        job.started,
        html.badge(job.exit_class, job.exit_class),
        len(job.files),
    ]


def jobs_page(request: Request) -> Response:
    """``GET /jobs``: every job, newest first."""
    jobs = request.app.store.all()
    if jobs:
        body = html.table(
            ["job", "kind", "title", "started", "state", "files"],
            [_job_row(job) for job in jobs],
        )
    else:
        body = html.Html("<p>No action has run yet.</p>")
    return render(request, "Jobs", body)


def _result_cell(value: object, root: Path) -> object:
    if isinstance(value, dict) and "path" in value:
        return html.editor_link(
            root / str(value["path"]), value.get("line"), str(value["path"])
        )
    return value


def _commit_section(request: Request, job: Job, states: dict[str, str]) -> str:
    root = request.app.project.root
    if job.kind in ("commit", "review-commit") and job.exit_class == "ok":
        return "<h2>Push</h2>" + sections.push_block(request, f"/push/{job.id}")
    if not job.files or commit.message_for(job) is None:
        return ""
    if all(states[f] == "clean" for f in job.files):
        return "<h2>Commit</h2><p>The files are committed as they are.</p>"
    try:
        plan = commit.plan_commit(root, job)
    except ConfigurationError as exc:
        return f'<h2>Commit</h2><p class="error">{html.esc(exc)}</p>'
    return (
        "<h2>Commit</h2>"
        + _study_note(root, job)
        + sections.commit_block(request, plan, f"/commit/{job.id}", root)
    )


def _study_note(root: Path, job: Job) -> str:
    """A sentence above the commit button of a result of the study: when to commit."""
    study = config.load_ui(root).study_dir
    if not study or not any(name.startswith(study + "/") for name in job.files):
        return ""
    if job.kind not in ("mutate", "score", "local"):
        return ""
    return (
        '<p class="note">This result belongs to the study. A commit moves HEAD, and a run '
        "that starts afterwards names another base commit, which babregen report lists "
        "as a deviation. Commit after the last run of the study.</p>"
    )


def _elapsed(job: Job) -> str:
    """How long the job has run, or ran, as ``1 min 12 s``."""
    form = "%Y-%m-%dT%H:%M:%SZ"
    start = datetime.strptime(job.started, form).replace(tzinfo=UTC)
    end = (
        datetime.strptime(job.ended, form).replace(tzinfo=UTC)
        if job.ended
        else datetime.now(UTC)
    )
    seconds = max(0, int((end - start).total_seconds()))
    return f"{seconds // 60} min {seconds % 60} s" if seconds >= 60 else f"{seconds} s"


def _log_may_show(request: Request, job: Job) -> bool:
    """Whether the log of an agent may be shown: after ``answers-final.toml`` is taken in."""
    where = job.inputs.get("dir")
    if not isinstance(where, str) or not below_project(where):
        return False
    return (request.app.project.root / where / "answers-final.toml").is_file()


def _process_section(request: Request, job: Job) -> str:
    """The command line, the progress, the end of the log and the cancel button of a long job."""
    if not job.argv:
        return ""
    runner = request.app.store.runner
    parts = [f'<h2>Command</h2><pre class="log">{html.esc(shlex.join(job.argv))}</pre>']
    hidden = job.kind in HIDDEN_LOG_KINDS and not _log_may_show(request, job)
    if hidden:
        # the output of an agent can hold its proposal: the state and the exit are all there is
        parts.append(
            "<p>The output of this command is not shown here. It can hold the proposal of an "
            "agent; it is shown after the coding is complete.</p>"
        )
        if job.running:
            parts.append(
                html.form(f"/jobs/{job.id}/cancel", request.token, "", "Cancel")
            )
        return "".join(parts)
    if job.kind == "mutate":
        done = sum(
            1
            for x in runner.tail(job.id, 100000, 1 << 20).splitlines()
            if re.match(r"M[0-9]+ ", x)
        )
        parts.append(f"<p>{done} mutants done.</p>")
    shown = runner.tail(job.id, reveal=job.kind in HIDDEN_LOG_KINDS)
    parts.append(f'<h2>Log</h2><pre class="log">{html.esc(shown)}</pre>')
    if job.running:
        parts.append(html.form(f"/jobs/{job.id}/cancel", request.token, "", "Cancel"))
    return "".join(parts)


def job_page(request: Request) -> Response:
    """``GET /jobs/<id>``: the progress or the result of one job, and its commit button."""
    app = request.app
    root = app.project.root
    job = app.store.get(request.groups[0])
    if job is None:
        return problem(request, 404, "Not found", "There is no such job.")
    facts = [
        ("kind", job.kind),
        ("started", job.started),
        ("ended", job.ended or "still running"),
        ("elapsed", _elapsed(job)),
        ("state", html.badge(job.exit_class, job.exit_class)),
        ("summary", job.summary),
    ]
    parts = [
        '<dl class="facts">'
        + "".join(f"<dt>{html.esc(k)}</dt><dd>{html.cell(v)}</dd>" for k, v in facts)
        + "</dl>"
    ]
    shown = [
        (k, ", ".join(v) if isinstance(v, list) else str(v))
        for k, v in job.inputs.items()
    ]
    if shown:
        parts.append(
            "<h2>Inputs</h2>"
            + html.table(["name", "value"], [[k, v[:200]] for k, v in shown])
        )
    parts.append(_process_section(request, job))
    result = app.store.result(job.id) if not job.running else None
    if result:
        if result.get("message"):
            parts.append(f"<p>{html.esc(result['message'])}</p>")
        for table in result.get("tables", []):
            rows = [
                [_result_cell(c, root) for c in row] for row in table.get("rows", [])
            ]
            parts.append(f"<h2>{html.esc(table.get('title', ''))}</h2>")
            parts.append(html.table(table.get("headers", []), rows))
        for block in result.get("texts", []):
            parts.append(f"<h2>{html.esc(block.get('title', ''))}</h2>")
            parts.append(f'<pre class="log">{html.esc(block.get("text", ""))}</pre>')
        follow = result.get("form") or {}
        name = str(follow.get("action", "")).removeprefix("/step/")
        if name in steps.STEPS and follow.get("action", "").startswith("/step/"):
            hidden = "".join(
                f'<input type="hidden" name="{html.esc(k)}" value="{html.esc(x)}">'
                for k, x in steps.hidden_fields(follow.get("fields", {}))
            )
            parts.append(
                html.form(
                    follow["action"],
                    request.token,
                    hidden,
                    str(follow.get("button", "Go")),
                )
            )
    states = file_states(app, job.files)  # one git call for the page
    if job.files:
        rows = [
            [html.editor_link(root / n, text=n), state_badge(states[n])]
            for n in job.files
        ]
        parts.append("<h2>Files written</h2>" + html.table(["file", "git"], rows))
    if not job.running:
        parts.append(_commit_section(request, job, states))
    if result and result.get("next"):
        links = "".join(
            f"<li>{html.link(str(i.get('href', '')), i.get('text', ''))}</li>"
            for i in result["next"]
            if isinstance(i, dict)
        )
        parts.append(f"<h2>Next</h2><ul>{links}</ul>")
    return render(
        request, f"Job {job.id}", "".join(parts), refresh=3 if job.running else 0
    )


# --- settings --------------------------------------------------------------------

_FIELDS = (
    (
        "port",
        "Port of the server",
        (
            "The port is fixed for a project: the browser keeps the answers of a "
            "review page for one origin. A change takes effect at the next start."
        ),
    ),
    ("model", "Model", "Model identifier of the model server."),
    ("model_sha256", "Model SHA-256", "64 hexadecimal digits."),
    (
        "context_length",
        "Context length",
        "The context length the model was loaded with.",
    ),
    ("endpoint", "Endpoint", "URL of the model server on this machine."),
    (
        "template",
        "Template",
        (
            f"The prompt format of the model: {', '.join(config.TEMPLATES)}. "
            "Empty means the default of local."
        ),
    ),
    (
        "reasoning",
        "Reasoning",
        (
            f"The reasoning mode: {', '.join(config.REASONING)}. "
            "Empty means the default of local."
        ),
    ),
)


def _values(machine: config.MachineConfig) -> dict[str, str]:
    local = machine.local
    raw = {
        "port": machine.port,
        "model": local.model,
        "model_sha256": local.model_sha256,
        "context_length": local.context_length,
        "endpoint": local.endpoint,
        "template": local.template,
        "reasoning": local.reasoning,
    }
    return {key: "" if value is None else str(value) for key, value in raw.items()}


def settings_page(request: Request) -> Response:
    """``GET /settings``: the values of this machine."""
    machine = config.load_machine(request.app.project.state_dir)
    values = _values(machine)
    inner = "".join(
        f'<label class="text">{html.esc(label)}'
        f'<input type="text" name="{key}" value="{html.esc(values[key])}">'
        f'<span class="note">{html.esc(hint)}</span></label>'
        for key, label, hint in _FIELDS
    )
    body = (
        "<p>These values belong to this clone on this machine. They are kept below the "
        "git directory and are never committed. Empty means not set; the port is "
        f"{config.DEFAULT_PORT} then.</p>"
        + html.form("/settings", request.token, inner, "Save")
    )
    return render(request, "Settings", body)


def post_settings(request: Request) -> Response:
    """``POST /settings``: a job that writes ``machine.toml``."""
    app = request.app
    try:
        machine = config.machine_from_fields(
            {key: request.one(key) for key, _label, _hint in _FIELDS}
        )
    except ConfigurationError as exc:
        return problem(request, 400, "Settings", str(exc))

    def work() -> Outcome:
        path = config.write_machine(app.project.state_dir, machine)
        return Outcome(
            "ok",
            "settings saved",
            message=f"{path.name} was written below the git directory. A new port "
            "takes effect at the next start.",
            next=({"text": "Back to the settings", "href": "/settings"},),
        )

    try:
        inputs = {k: v for k, v in _values(machine).items() if v}
        job = app.store.run(
            "settings", "Save the settings of this machine", inputs, work
        )
    except Busy as exc:
        return problem(request, 409, "Busy", str(exc))
    return redirect(f"/jobs/{job.id}")


# --- steps, commit and push -----------------------------------------------------


def _step(request: Request) -> tuple[steps.Step, steps.Context] | Response:
    step = steps.STEPS.get(request.groups[0])
    if step is None:
        return problem(request, 404, "Not found", "There is no such step.")
    root = request.app.project.root
    spec = load(root).spec
    if spec is None and step.needs_spec:
        return problem(
            request, 400, step.title, "The records do not load; see the start page."
        )
    ui = config.load_ui(root)
    machine = config.load_machine(request.app.project.state_dir)
    return step, steps.Context(
        root, spec, ui.pilots, machine, ui.protocol, ui.study_dir
    )


def step_page(request: Request) -> Response:
    """``GET /step/<name>``: the form of a step; a query may preselect a listed unit."""
    found = _step(request)
    if isinstance(found, Response):
        return found
    step, context = found
    chosen = {k: v[0] for k, v in request.query.items() if v}
    if step.refuses and chosen and (reason := step.refuses(context, chosen)):
        return problem(request, 409, step.title, reason)
    return render(
        request,
        step.title,
        steps.form_html(step, context, request.token, chosen),
    )


def _long(
    request: Request,
    step: steps.Step,
    context: steps.Context,
    values: dict,
    inputs: dict,
):
    """The two requests of a long step: the preview of its command line, then the start."""
    make = step.plan
    assert make is not None  # only a long step comes here
    missing = step.blockers(context) if step.blockers else []
    if missing:
        return problem(request, 400, step.title, "Missing: " + "; ".join(missing))
    try:
        plan = make(context, values)
    except (ConfigurationError, SpecError, ValueError) as exc:
        return problem(request, 400, step.title, str(exc))
    if inputs["phase"] == "preview":
        work = lambda: steps.preview(step, plan, values)
        return start(request, step.name, step.title, inputs, work)
    if request.one("argv_sha256") != plan.digest:
        return problem(
            request,
            400,
            step.title,
            "The command line differs from the one that the preview showed. "
            "Preview it again.",
        )
    if plan.out:
        inputs = {**inputs, "out": plan.out}
    try:
        job = request.app.store.runner.start(
            step.name, step.title, inputs, list(plan.argv), context.root, plan.collect()
        )
    except Busy as exc:
        return busy(request, exc)
    return redirect(f"/jobs/{job.id}")


def post_step(request: Request) -> Response:
    """``POST /step/<name>``: run the step as a job, show the preview of a writer or of a
    long step, or start a long step."""
    found = _step(request)
    if isinstance(found, Response):
        return found
    step, context = found
    phases = ("preview", "write") if step.writes else ("preview", "start")
    phase = request.one("phase") if (step.writes or step.plan) else "run"
    if phase not in (*phases, "run") or (phase == "run" and (step.writes or step.plan)):
        return problem(request, 400, step.title, "Unknown phase.")
    try:
        values = steps.read_values(step, context, dict(request.form))
    except ValueError as exc:
        return problem(request, 400, step.title, str(exc))
    inputs = {
        **{k: v for k, v in values.items() if v not in ("", False)},
        "phase": phase,
    }
    if step.refuses and (reason := step.refuses(context, values)):
        return problem(request, 409, step.title, reason)
    if step.plan:
        return _long(request, step, context, values, inputs)
    writes = (
        (step.writes and phase == "write")
        or step.locks
        or bool(values.get("save") or values.get("write"))
    )
    work = lambda: step.run(context, values, phase)
    return start(request, step.name, step.title, inputs, work, writes)


def post_cancel(request: Request) -> Response:
    """``POST /jobs/<id>/cancel``: stop the running long job."""
    if not request.app.store.runner.cancel(request.groups[0]):
        return busy(request, Busy("This job is not running."))
    return redirect(f"/jobs/{request.groups[0]}")


def post_commit(request: Request) -> Response:
    """``POST /commit/<job-id>``: commit the files of the job; a job of its own."""
    root = request.app.project.root
    job = request.app.store.get(request.groups[0])
    if job is None or commit.message_for(job) is None:
        return problem(
            request, 404, "Not found", "There is nothing to commit for this job."
        )
    return sections.commit_job(
        request,
        f"Commit the files of {job.id}",
        {"job": job.id},
        lambda digest: commit.run_commit(root, job, digest),
    )


def post_push(request: Request) -> Response:
    """``POST /push/<job-id>``: push the branch to its upstream; a job of its own."""
    job = request.app.store.get(request.groups[0])
    if (
        job is None
        or job.kind not in ("commit", "review-commit")
        or job.exit_class != "ok"
    ):
        return problem(
            request, 404, "Not found", "There is no commit job with this id."
        )
    return sections.push_job(request, f"Push after {job.id}", {"job": job.id})


# --- static ----------------------------------------------------------------------


def style_sheet(request: Request) -> Response:
    """``GET /static/style.css``: the style sheet of the review pages plus the rules of
    the interface."""
    return Response(200, html.stylesheet().encode("utf-8"), "text/css; charset=utf-8")


def script(request: Request) -> Response:
    """``GET /static/ui.js``: the script of the interface."""
    return Response(200, html.SCRIPT.encode("utf-8"), "text/javascript; charset=utf-8")


def _route(method: str, pattern: str, handler: Handler) -> Route:
    return Route(method, re.compile(pattern), handler)


ROUTES: tuple[Route, ...] = (
    _route("GET", r"/", start_page),
    _route("POST", r"/pilots", post_pilots),
    _route("GET", r"/overview", overview_page),
    _route("GET", r"/jobs", jobs_page),
    _route("GET", rf"/jobs/({JOB_ID.pattern})", job_page),
    _route("GET", r"/settings", settings_page),
    _route("POST", r"/settings", post_settings),
    _route("GET", r"/step/([a-z-]+)", step_page),
    _route("POST", r"/step/([a-z-]+)", post_step),
    _route("POST", rf"/jobs/({JOB_ID.pattern})/cancel", post_cancel),
    _route("POST", rf"/commit/({JOB_ID.pattern})", post_commit),
    _route("POST", rf"/push/({JOB_ID.pattern})", post_push),
    _route("GET", r"/static/style\.css", style_sheet),
    _route("GET", r"/static/ui\.js", script),
    *review_pages.ROUTES,
)
"""The fixed table of the interface. Nothing else is answered."""


def resolve(method: str, path: str) -> tuple[Route, tuple[str, ...]] | list[str] | None:
    """Find the route for a request.

    Args:
        method: The HTTP method.
        path: The path as sent, without the query. It is matched as it is, never
            decoded and never joined to a directory.

    Returns:
        The route and the captured groups; a list of the methods that this path allows
        if it exists for another method; ``None`` if no route has this path.

    """
    allowed = []
    for route in ROUTES:
        match = route.pattern.fullmatch(path)
        if match is None:
            continue
        if route.method == method:
            return route, match.groups()
        allowed.append(route.method)
    return allowed or None
