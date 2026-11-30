# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The route table and the pages.

`ROUTES` is the one list of what the server answers: a method, a pattern for the whole
path and a function. No address is mapped to the disk; a path that matches no pattern is
unknown, however it is written. The server (`babregen.ui.server`) checks the host, the
session, the origin and the token before it asks `resolve`; a function here gets a
`Request` and returns a `Response`, and a POST that changes something runs through
`JobStore.run` and answers with a redirect to the page of its job.

A step page of a later stage registers with one `Route` entry, builds its page with
`babregen.ui.html` and makes its job with `app.store.run`.
"""

from __future__ import annotations

import re
import shlex
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import quote

import babregen._git as _git  # noqa: PLR0402 - the check reads "from babregen import" as the root package
from babregen._tools import ConfigurationError
from babregen.spec import SpecError
from babregen.ui import commit, config, html, status, steps
from babregen.ui.jobs import JOB_ID, Busy, Job, JobStore, Outcome
from babregen.ui.project import Loaded, Project, below_project, load, packages

__all__ = ["ROUTES", "App", "Request", "Response", "Route", "resolve"]

HTML = "text/html; charset=utf-8"


@dataclass
class App:
    """What the pages need: the project and its jobs.

    Attributes:
        project (Project): The project of this server.
        store (JobStore): Its jobs.

    """

    project: Project
    store: JobStore


@dataclass
class Request:
    """One request that passed the checks of the server.

    Attributes:
        method (str): ``GET`` or ``POST``.
        path (str): The path as sent, without the query.
        query (dict[str, list[str]]): The parsed query.
        form (dict[str, list[str]]): The parsed form of a POST, without the token.
        token (str): The token of this session, for the forms of a page.
        app (App): The project and its jobs.
        groups (tuple[str, ...]): The parts of the path that the pattern captured.

    """

    method: str
    path: str
    query: dict[str, list[str]]
    form: dict[str, list[str]]
    token: str
    app: App
    groups: tuple[str, ...] = ()

    def one(self, name: str) -> str:
        """The first value of a form field; ``""`` if it is absent."""
        return (self.form.get(name) or [""])[0]


@dataclass
class Response:
    """What a page function returns.

    Attributes:
        status (int): The HTTP status.
        body (bytes): The content.
        content_type (str): The media type.
        location (str): For a redirect, the address to go to.

    """

    status: int = 200
    body: bytes = b""
    content_type: str = HTML
    location: str = ""
    headers: dict[str, str] = field(default_factory=dict)


Handler = Callable[[Request], Response]


@dataclass(frozen=True)
class Route:
    """One entry of the table: a method, a pattern for the whole path and the function."""

    method: str
    pattern: re.Pattern[str]
    handler: Handler


def _bar(app: App) -> list[tuple[str, object]]:
    pilots = len(config.load_ui(app.project.root).pilots)
    running = app.store.current()
    return [
        ("pilots", f"{pilots} chosen"),
        ("running", running.title if running else "nothing"),
    ]


def _render(
    request: Request,
    title: str,
    body: str,
    *,
    status_code: int = 200,
    refresh: int = 0,
    counters: list[tuple[str, object]] | None = None,
) -> Response:
    app = request.app
    shown = _bar(app) if counters is None else counters
    text = html.page(
        title=title,
        project=app.project.name,
        counters=shown,
        body=body,
        refresh=refresh,
    )
    return Response(status_code, text.encode("utf-8"))


def _problem(request: Request, status_code: int, title: str, message: str) -> Response:
    body = f'<p class="error">{html.esc(message)}</p>'
    return _render(request, title, body, status_code=status_code, counters=[])


def redirect(location: str) -> Response:
    """A 303 to `location`, which the browser follows with a GET."""
    return Response(303, b"", location=location)


def _state_badge(state: str) -> html.Html:
    return html.badge(state, "ok" if state == "clean" else "result")


# --- start page and pilots -------------------------------------------------------


def _unreadable(request: Request, loaded: Loaded) -> str:
    root = request.app.project.root
    if loaded.missing:
        hint = (
            "<p>This project has no architecture record yet. Print the example with "
            "<code>babregen example architecture</code>, save it as "
            f"{html.editor_link(root / 'regen' / 'architecture.toml', text='regen/architecture.toml')}"
            ", and reload this page. Pilots can be chosen once the record loads.</p>"
        )
        return hint
    return (
        '<p class="error">The records of this project do not load.</p>'
        f'<pre class="log">{html.esc(loaded.problem)}</pre>'
        "<p>Fix them in VS Code and reload this page; <code>babregen check</code> "
        "names every problem.</p>"
    )


def start_page(request: Request) -> Response:
    """``GET /``: the project and its package directories as check boxes."""
    app = request.app
    loaded = load(app.project.root)
    chosen = config.load_ui(app.project.root).pilots
    root = app.project.root
    if loaded.spec is None:
        return _render(request, "Start", _unreadable(request, loaded))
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
    return _render(request, "Start", body)


def _pilots_job(app: App, pilots: tuple[str, ...]) -> Callable[[], Outcome]:
    def work() -> Outcome:
        current = config.load_ui(app.project.root)
        path = config.write_ui(
            app.project.root, config.UiConfig(pilots, current.protocol)
        )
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
        return _problem(request, 400, "Pilots", loaded.problem)
    listed = {package.name for package in packages(loaded.spec)}
    posted = tuple(dict.fromkeys(request.form.get("pilot", [])))
    if not posted:
        return _problem(
            request, 400, "Pilots", "Choose at least one package directory."
        )
    unknown = [name for name in posted if name not in listed]
    if unknown:
        return _problem(
            request, 400, "Pilots", "These are not package directories of the list."
        )
    ordered = tuple(name for name in sorted(listed) if name in posted)
    return _start(
        request,
        "pilots",
        "Choose the pilots",
        {"pilots": list(ordered)},
        _pilots_job(app, ordered),
        True,
    )


# --- overview --------------------------------------------------------------------


def _file_states(app: App, names: list[str] | tuple[str, ...]) -> dict[str, str]:
    """The git state of project files with one git call; a name that is not a plain path
    below the project (a damaged record) is ``unreadable``."""
    good = [n for n in names if below_project(n)]
    found = _git.states(app.project.root, good, app.project.prefix)
    return {n: found.get(n, "unreadable") for n in names}


def _not_committed(app: App) -> int:
    written = sorted({name for job in app.store.all() for name in job.files})
    return sum(1 for state in _file_states(app, written).values() if state != "clean")


def _cell(unit: str, cell: status.Cell) -> html.Html:
    if not cell.step:
        return html.badge(cell.text, cell.kind)
    key = "module" if cell.step == "new-unit" else "unit"
    query = "" if cell.step == "check" else f"?{key}={quote(unit)}"
    return html.link(
        f"/step/{cell.step}{query}", cell.text, new_tab=True, kind=cell.kind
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
            f" {html.link(f'/step/{name}?unit={quote(row.module)}', name, new_tab=True, kind='')}"
            for name in row.go
        )
        text = f"next: {html.esc(row.next)}{go}" + (
            f"<br>blocked: {why}" if row.blocked else ""
        )
        out.append([html.Html(""), html.Html(text)] + [""] * 6)
    return out


def _review_rows(reviews: tuple[status.ReviewDir, ...]) -> html.Html:
    rows: list[list[object]] = []
    for r in reviews:
        text = html.esc(r.next) + (
            f"<br>blocked: {html.esc(r.blocked)}" if r.blocked else ""
        )
        facts = ", ".join(r.facts)
        rows.append([r.path, r.kind, html.badge(r.stage), html.Html(text), facts])
    return html.table(["directory", "kind", "stage", "next", "facts"], rows)


def overview_page(request: Request) -> Response:
    """``GET /overview``: the state of every unit of the pilots and the review directories."""
    app = request.app
    loaded = load(app.project.root)
    chosen = config.load_ui(app.project.root)
    counters = _bar(app) + [("not committed", _not_committed(app))]
    if loaded.spec is None:
        return _render(
            request, "Overview", _unreadable(request, loaded), counters=counters
        )
    if not chosen.pilots:
        body = html.Html(
            "<p>No pilot is chosen yet. "
            f"{html.link('/', 'Choose the package directories')} first.</p>"
        )
        return _render(request, "Overview", body, counters=counters)
    found = status.find_results(app.project.root)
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
    if found.unreadable:
        rows = [[name, reason] for name, reason in found.unreadable]
        sections.append(
            "<h2>Files that cannot be read</h2>"
            '<p class="note">These files below regen/runs/ are left out of the table above.</p>'
            + html.table(["file", "reason"], rows)
        )
    sections.append("<h2>Review directories</h2>")
    if reviews:
        sections.append(
            _review_rows(reviews)
            + '<p class="note">The pages of the gate and the coding come with a later stage.</p>'
        )
    else:
        sections.append("<p>There is none below regen/runs/.</p>")
    return _render(request, "Overview", "".join(sections), counters=counters)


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
    return _render(request, "Jobs", body)


def _result_cell(value: object, root: Path) -> object:
    if isinstance(value, dict) and "path" in value:
        return html.editor_link(
            root / str(value["path"]), value.get("line"), str(value["path"])
        )
    return value


def _commit_section(request: Request, job: Job, states: dict[str, str]) -> str:
    app = request.app
    root = app.project.root
    if job.kind == "commit" and job.exit_class == "ok":
        return _push_section(request, job)
    if not job.files or commit.message_for(job) is None:
        return ""
    if all(states[f] == "clean" for f in job.files):
        return "<h2>Commit</h2><p>The files are committed as they are.</p>"
    try:
        plan = commit.plan_commit(root, job)
    except ConfigurationError as exc:
        return f'<h2>Commit</h2><p class="error">{html.esc(exc)}</p>'
    rows = [[f, h[:16] + "..."] for f, h in plan.files]
    upstream = (
        f"{plan.branch} -> {plan.upstream}"
        if plan.upstream
        else f"{plan.branch} (no upstream: nothing is pushed)"
    )
    facts = [("branch", upstream), ("message", plan.message)]
    dl = "".join(f"<dt>{html.esc(k)}</dt><dd>{html.esc(v)}</dd>" for k, v in facts)
    body = html.Html(f'<input type="hidden" name="digest" value="{plan.digest}">')
    button = html.form(f"/commit/{job.id}", request.token, body, "Commit")
    return (
        "<h2>Commit</h2>"
        + html.table(["file", "sha256"], rows)
        + f'<dl class="facts">{dl}</dl><p class="note">Other staged changes stay staged. '
        f"The commit is verified afterwards; nothing is pushed by this button.</p>{button}"
    )


def _push_section(request: Request, job: Job) -> str:
    try:
        plan = commit.plan_push(request.app.project.root)
    except ConfigurationError as exc:
        return f"<h2>Push</h2><p>{html.esc(exc)}</p>"
    if plan.count == 0:
        return f"<h2>Push</h2><p>{html.esc(plan.upstream)} holds every commit.</p>"
    listed = "".join(f"<li>{html.esc(c)}</li>" for c in plan.commits)
    more = (
        f" and {plan.count - len(plan.commits)} more"
        if plan.count > len(plan.commits)
        else ""
    )
    body = html.Html(f'<input type="hidden" name="head" value="{plan.head}">')
    return (
        f"<h2>Push</h2><p>The push sends every commit that {html.esc(plan.upstream)} lacks, "
        f"not only this one:</p><ul>{listed}</ul><p>{more}</p>"
        + html.form(f"/push/{job.id}", request.token, body, "Push")
        + '<p class="note">The push is never forced. After a refusal nothing is pulled, '
        "rebased or merged.</p>"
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


def _process_section(request: Request, job: Job) -> str:
    """The command line, the progress, the end of the log and the cancel button of a long job."""
    if not job.argv:
        return ""
    runner = request.app.store.runner
    parts = [f'<h2>Command</h2><pre class="log">{html.esc(shlex.join(job.argv))}</pre>']
    if job.kind == "mutate":
        done = sum(
            1
            for x in runner.tail(job.id, 100000, 1 << 20).splitlines()
            if re.match(r"M[0-9]+ ", x)
        )
        parts.append(f"<p>{done} mutants done.</p>")
    parts.append(f'<h2>Log</h2><pre class="log">{html.esc(runner.tail(job.id))}</pre>')
    if job.running:
        parts.append(html.form(f"/jobs/{job.id}/cancel", request.token, "", "Cancel"))
    return "".join(parts)


def job_page(request: Request) -> Response:
    """``GET /jobs/<id>``: the progress or the result of one job, and its commit button."""
    app = request.app
    root = app.project.root
    job = app.store.get(request.groups[0])
    if job is None:
        return _problem(request, 404, "Not found", "There is no such job.")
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
    states = _file_states(app, job.files)  # one git call for the page
    if job.files:
        rows = [
            [html.editor_link(root / n, text=n), _state_badge(states[n])]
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
    return _render(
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
)


def _values(machine: config.MachineConfig) -> dict[str, str]:
    local = machine.local
    raw = {
        "port": machine.port,
        "model": local.model,
        "model_sha256": local.model_sha256,
        "context_length": local.context_length,
        "endpoint": local.endpoint,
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
    return _render(request, "Settings", body)


def post_settings(request: Request) -> Response:
    """``POST /settings``: a job that writes ``machine.toml``."""
    app = request.app
    try:
        machine = config.machine_from_fields(
            {key: request.one(key) for key, _label, _hint in _FIELDS}
        )
    except ConfigurationError as exc:
        return _problem(request, 400, "Settings", str(exc))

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
        return _problem(request, 409, "Busy", str(exc))
    return redirect(f"/jobs/{job.id}")


# --- steps, commit and push -----------------------------------------------------


def _busy(request: Request, exc: Busy) -> Response:
    """The 409 for a refused action; it links to the long job that runs, if that is why."""
    body = f'<p class="error">{html.esc(exc)}</p>'
    if exc.job_id:
        body += f"<p>{html.link(f'/jobs/{exc.job_id}', 'Open the running job')}</p>"
    return _render(request, "Busy", body, status_code=409, counters=[])


def _start(
    request: Request,
    kind: str,
    title: str,
    inputs: dict,
    work: Callable[[], Outcome],
    writes: bool = False,
) -> Response:
    """Run `work` as a job and redirect to its page; a busy project answers 409."""
    try:
        job = request.app.store.run(kind, title, inputs, work, writes=writes)
    except Busy as exc:
        return _busy(request, exc)
    return redirect(f"/jobs/{job.id}")


def _step(request: Request) -> tuple[steps.Step, steps.Context] | Response:
    step = steps.STEPS.get(request.groups[0])
    if step is None:
        return _problem(request, 404, "Not found", "There is no such step.")
    root = request.app.project.root
    spec = load(root).spec
    if spec is None and step.needs_spec:
        return _problem(
            request, 400, step.title, "The records do not load; see the start page."
        )
    ui = config.load_ui(root)
    machine = config.load_machine(request.app.project.state_dir)
    return step, steps.Context(root, spec, ui.pilots, machine, ui.protocol)


def step_page(request: Request) -> Response:
    """``GET /step/<name>``: the form of a step; a query may preselect a listed unit."""
    found = _step(request)
    if isinstance(found, Response):
        return found
    step, context = found
    chosen = {k: v[0] for k, v in request.query.items() if v}
    return _render(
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
        return _problem(request, 400, step.title, "Missing: " + "; ".join(missing))
    try:
        plan = make(context, values)
    except (ConfigurationError, SpecError, ValueError) as exc:
        return _problem(request, 400, step.title, str(exc))
    if inputs["phase"] == "preview":
        work = lambda: steps.preview(step, plan, values)
        return _start(request, step.name, step.title, inputs, work)
    if request.one("argv_sha256") != plan.digest:
        return _problem(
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
        return _busy(request, exc)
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
        return _problem(request, 400, step.title, "Unknown phase.")
    try:
        values = steps.read_values(step, context, dict(request.form))
    except ValueError as exc:
        return _problem(request, 400, step.title, str(exc))
    inputs = {
        **{k: v for k, v in values.items() if v not in ("", False)},
        "phase": phase,
    }
    if step.plan:
        return _long(request, step, context, values, inputs)
    writes = (step.writes and phase == "write") or bool(
        values.get("save") or values.get("write")
    )
    work = lambda: step.run(context, values, phase)
    return _start(request, step.name, step.title, inputs, work, writes)


def post_cancel(request: Request) -> Response:
    """``POST /jobs/<id>/cancel``: stop the running long job."""
    if not request.app.store.runner.cancel(request.groups[0]):
        return _busy(request, Busy("This job is not running."))
    return redirect(f"/jobs/{request.groups[0]}")


def post_commit(request: Request) -> Response:
    """``POST /commit/<job-id>``: commit the files of the job; a job of its own."""
    app, root = request.app, request.app.project.root
    job = app.store.get(request.groups[0])
    if job is None or commit.message_for(job) is None:
        return _problem(
            request, 404, "Not found", "There is nothing to commit for this job."
        )
    digest = request.one("digest")
    return _start(
        request, "commit", f"Commit the files of {job.id}", {"job": job.id},
        lambda: commit.run_commit(root, job, digest), True,
    )  # fmt: skip


def post_push(request: Request) -> Response:
    """``POST /push/<job-id>``: push the branch to its upstream; a job of its own."""
    app, root = request.app, request.app.project.root
    job = app.store.get(request.groups[0])
    if job is None or job.kind != "commit" or job.exit_class != "ok":
        return _problem(
            request, 404, "Not found", "There is no commit job with this id."
        )
    head = request.one("head")
    return _start(
        request, "push", f"Push after {job.id}", {"job": job.id},
        lambda: commit.run_push(root, head), True,
    )  # fmt: skip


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
