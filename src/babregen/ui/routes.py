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
from collections.abc import Callable
from dataclasses import dataclass, field

from babregen._tools import ConfigurationError
from babregen.review import _git
from babregen.ui import config, html, status
from babregen.ui.jobs import JOB_ID, Busy, Job, JobStore, Outcome
from babregen.ui.project import Loaded, Project, load, packages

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
    """The body for a project whose records do not load."""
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
    try:
        job = app.store.run(
            "pilots",
            "Choose the pilots",
            {"pilots": list(ordered)},
            _pilots_job(app, ordered),
        )
    except Busy as exc:
        return _problem(request, 409, "Busy", str(exc))
    return redirect(f"/jobs/{job.id}")


# --- overview --------------------------------------------------------------------


def _not_committed(app: App) -> int:
    """How many files that jobs wrote are not committed as they are."""
    written = {name for job in app.store.all() for name in job.files}
    return sum(1 for name in written if _git.state(app.project.root, name) != "clean")


def overview_page(request: Request) -> Response:
    """``GET /overview``: the pilots with their modules and records."""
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
    sections = []
    for pilot in status.pilot_status(loaded.spec, chosen.pilots):
        if pilot.problem:
            sections.append(
                f"<h2>Pilot {html.esc(pilot.package)}</h2>"
                f'<p class="error">{html.esc(pilot.problem)}</p>'
            )
            continue
        rows = []
        for row in pilot.rows:
            if row.has_record:
                record = html.editor_link(
                    app.project.root / row.record, text="ok: " + row.record
                )
            else:
                record = html.Html(html.badge("none", "result"))
            rows.append([row.module, record])
        sections.append(
            f"<h2>Pilot {html.esc(pilot.package)}</h2>"
            f'<p class="note">{html.esc(pilot.path)}</p>'
            + html.table(["unit", "record"], rows)
        )
    note = (
        '<p class="note">The state of each unit after the record (the check, the deletion '
        "test, the mutation report, the gate, the run and the coding) and the step to "
        "take next come with the step pages.</p>"
    )
    return _render(request, "Overview", "".join(sections) + note, counters=counters)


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


def job_page(request: Request) -> Response:
    """``GET /jobs/<id>``: the progress or the result of one job."""
    app = request.app
    job = app.store.get(request.groups[0])
    if job is None:
        return _problem(request, 404, "Not found", "There is no such job.")
    facts = [
        ("kind", job.kind),
        ("started", job.started),
        ("ended", job.ended or "still running"),
        ("state", html.badge(job.exit_class, job.exit_class)),
        ("summary", job.summary),
    ]
    parts = [
        '<dl class="facts">'
        + "".join(f"<dt>{html.esc(k)}</dt><dd>{html.cell(v)}</dd>" for k, v in facts)
        + "</dl>"
    ]
    if job.inputs:
        parts.append("<h2>Inputs</h2>")
        parts.append(
            html.table(
                ["name", "value"],
                [
                    [k, ", ".join(v) if isinstance(v, list) else str(v)]
                    for k, v in job.inputs.items()
                ],
            )
        )
    result = app.store.result(job.id) if not job.running else None
    if result:
        if result.get("message"):
            parts.append(f"<p>{html.esc(result['message'])}</p>")
        for shown in result.get("tables", []):
            parts.append(f"<h2>{html.esc(shown.get('title', ''))}</h2>")
            parts.append(html.table(shown.get("headers", []), shown.get("rows", [])))
    if job.files:
        rows = [
            [
                html.editor_link(app.project.root / name, text=name),
                _state_badge(_git.state(app.project.root, name)),
            ]
            for name in job.files
        ]
        parts.append("<h2>Files written</h2>" + html.table(["file", "git"], rows))
    if result and result.get("next"):
        links = "".join(
            f"<li>{html.link(str(item.get('href', '')), item.get('text', ''))}</li>"
            for item in result["next"]
            if isinstance(item, dict)
        )
        parts.append(f"<h2>Next</h2><ul>{links}</ul>")
    return _render(
        request,
        f"Job {job.id}",
        "".join(parts),
        refresh=3 if job.running else 0,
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
