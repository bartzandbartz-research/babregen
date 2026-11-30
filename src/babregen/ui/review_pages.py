# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The pages of the two human steps: the page of a gate or coding directory, the review page
itself, the intake of the answers, the commits of the evidence chain and the agent button.

A directory is named by its address (`babregen.ui.status.ReviewDir.id`), chosen from the
directories that the overview lists; a request never carries a path. The page of a directory
is built on `babregen.review.gate.status` and `babregen.review.coding.status` only (see
`babregen.ui.reviews`) and shows nothing below ``sealed/`` or ``proposals/``.

A review page is served only if its bytes equal what the review engine rebuilds for that
stage, so a file that somebody placed there is not served and a page of a later stage cannot
be reached before its stage. It is served unchanged, byte for byte, with a content security
policy for this route alone that allows exactly its own inline style and script by their
hashes. The answers a person gives on the page live in the storage of the browser for the
origin of this server, which is why the port is fixed for a project; nothing of the interface
reads or writes that storage, and no answer travels to the server by script: the person
downloads the answers file and gives it, unchanged, to the intake.
"""

from __future__ import annotations

import base64
import hashlib
import os
import re
import time
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import quote

from babregen._tools import ConfigurationError
from babregen.review import coding, gate
from babregen.spec import RegenSpec
from babregen.ui import agents, commit, html, reviews, status
from babregen.ui.jobs import Busy, Outcome
from babregen.ui.project import load
from babregen.ui.web import (
    App,
    Request,
    Response,
    Route,
    busy,
    file_states,
    problem,
    redirect,
    render,
    start,
)

__all__ = ["ROUTES", "page_policy"]

_ID = r"((?:gate|coding)-[0-9a-f]{10})"
_PAGE = r"((?:gate-(?:blind|second|third))|(?:coding-(?:own|final)))"
_BR = "<br>"


# --- the content security policy of a review page --------------------------------------------


class _Inline(HTMLParser):
    """The text of every executable ``<script>`` and every ``<style>`` of a page."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self.styles: list[str] = []
        self.scripts: list[str] = []
        self._open: list[str] | None = None
        self._kind = ""

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in ("style", "script"):
            kind = dict(attrs).get("type") or ""
            data = tag == "script" and kind not in ("", "text/javascript", "module")
            self._open = [] if not data else None
            self._kind = tag

    def handle_data(self, data: str) -> None:
        if self._open is not None:
            self._open.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == self._kind and self._open is not None:
            (self.styles if tag == "style" else self.scripts).append(
                "".join(self._open)
            )
        if tag in ("style", "script"):
            self._open = None
            self._kind = ""


def _hash(text: str) -> str:
    digest = hashlib.sha256(text.encode("utf-8")).digest()
    return "'sha256-" + base64.b64encode(digest).decode("ascii") + "'"


def page_policy(page: bytes) -> str:
    """The content security policy of a review page, from the bytes that are served.

    It allows the inline style and the inline script of that page by their SHA-256 hashes and
    nothing else: no resource, no connection, no form, no frame, no base address. The JSON
    data block of the page is data, not script, and needs no entry.
    """
    parser = _Inline()
    parser.feed(page.decode("utf-8"))
    parser.close()
    styles = " ".join(_hash(t) for t in parser.styles) or "'none'"
    scripts = " ".join(_hash(t) for t in parser.scripts) or "'none'"
    return (
        f"default-src 'none'; style-src {styles}; script-src {scripts}; "
        "frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
    )


# --- finding the directory ----------------------------------------------------------------------


def _found(request: Request) -> tuple[RegenSpec, status.ReviewDir] | Response:
    """The records and the directory named by the address, or the refusal."""
    root = request.app.project.root
    spec = load(root).spec
    if spec is None:
        return problem(
            request, 400, "Review", "The records do not load; see the start page."
        )
    for info in status.review_dirs(spec):
        if info.id == request.groups[0]:
            return spec, info
    return problem(request, 404, "Not found", "There is no such review directory.")


def _states(app: App, info: status.ReviewDir) -> tuple[dict[str, str], tuple[str, ...]]:
    names = reviews.run_names(app.project.root, info) if info.kind == "coding" else ()
    paths = reviews.candidate_paths(info, names)
    return file_states(app, paths), names


def _check_link(root: Path, info: status.ReviewDir) -> str:
    """The link to the check of the directory, or the reason that it is not offered yet."""
    reason = reviews.check_refusal(root, info)
    if reason:
        return f"The check is not offered yet. {html.esc(reason)}"
    where = f"/step/{info.kind}-check?dir={quote(info.path)}"
    return str(html.link(where, "Run the check", new_tab=True))


# --- the page of a directory ----------------------------------------------------------------------


def _clock(kind: str) -> str:
    limit = reviews.CLOCK_LIMITS[kind]
    return (
        f'<p id="clock" class="note" data-server-time="{int(time.time())}" '
        f'data-limit="{limit}"></p>'
    )


def _commit_section(request: Request, info: status.ReviewDir) -> str:
    app, root = request.app, request.app.project.root
    states, names = _states(app, info)
    got = reviews.commit_files(root, info, states, names)
    if got is None or not got[0]:
        return "<p>There is nothing to commit for this step.</p>"
    files, message = got
    try:
        plan = commit.plan_files(root, files, message)
    except ConfigurationError as exc:
        return f'<p class="error">{html.esc(exc)}</p>'
    shown = [f for f in plan.files if "sealed" not in Path(f[0]).parts]
    hidden = len(plan.files) - len(shown)
    rows: list[list[object]] = [
        [html.editor_link(root / f, text=f), h[:16] + "..."] for f, h in shown
    ]
    if hidden:
        rows.append([f"{hidden} files below sealed/", "held back, not displayed"])
    upstream = (
        f"{plan.branch} -> {plan.upstream}"
        if plan.upstream
        else f"{plan.branch} (no upstream)"
    )
    facts = "".join(
        f"<dt>{html.esc(k)}</dt><dd>{html.esc(v)}</dd>"
        for k, v in (("branch", upstream), ("message", plan.message))
    )
    field = html.Html(f'<input type="hidden" name="digest" value="{plan.digest}">')
    return (
        html.table(["file", "sha256"], rows) + f'<dl class="facts">{facts}</dl>'
        '<p class="note">Other staged changes stay staged. The commit is verified afterwards. '
        "The hash of a file is shown, never its content.</p>"
        + html.form(f"/review/{info.id}/commit", request.token, field, "Commit")
    )


def _push_section(request: Request, info: status.ReviewDir) -> str:
    try:
        plan = commit.plan_push(request.app.project.root)
    except ConfigurationError as exc:
        return f"<p>{html.esc(exc)}</p>"
    if plan.count == 0:
        return f"<p>{html.esc(plan.upstream)} holds every commit.</p>"
    listed = "".join(f"<li>{html.esc(c)}</li>" for c in plan.commits)
    more = (
        f"<p>and {plan.count - len(plan.commits)} more</p>"
        if plan.count > len(plan.commits)
        else ""
    )
    field = html.Html(f'<input type="hidden" name="head" value="{plan.head}">')
    return (
        f"<p>The push sends every commit that {html.esc(plan.upstream)} lacks, not only this one:</p>"
        f"<ul>{listed}</ul>{more}"
        + html.form(f"/review/{info.id}/push", request.token, field, "Push")
        + '<p class="note">The push is never forced. After a refusal nothing is pulled, rebased or merged.</p>'
    )


def _upload_section(request: Request, info: status.ReviewDir) -> str:
    root = request.app.project.root
    stage = reviews.next_stage(root, info)
    name = f"{info.kind}-{stage}.html"
    opened = html.link(
        f"/review/{info.id}/{name}", f"Open the {stage} page", new_tab=True
    )
    file = html.Html(
        '<label class="text">The downloaded answers file, unchanged'
        '<input type="file" name="answers" required></label>'
    )
    form = (
        f'<form method="post" action="/review/{info.id}/intake" enctype="multipart/form-data">'
        f'<input type="hidden" name="token" value="{html.esc(request.token)}">{file}'
        '<p><button type="submit">Take the answers in</button></p></form>'
    )
    return (
        f"<p>{opened}. It opens in its own tab.</p>"
        '<p class="note">The answers you give on the page are kept by your browser for this '
        "address, which includes the port. That is why the port of a project is fixed: a page "
        "opened from another address, or from a file, does not see them. Nothing is sent to the "
        "server while you answer. When you are done, press the download button of the page and "
        "choose the downloaded file here; the interface passes exactly its bytes to the intake, "
        "which checks them.</p>"
        f"{_clock(info.kind)}{form}"
    )


def _agent_section(request: Request, info: status.ReviewDir) -> str:
    root = request.app.project.root
    status_ = info.raw
    final = (root / info.path / "coding-final.html").exists()
    reason = reviews.agent_allowed(info, final)
    if reason:
        return f"<p>{html.esc(reason)}</p>"
    out = [
        '<p class="note">The agent\'s output is not shown here, because it can hold the proposal. This page shows the state and the exit only.</p>'
    ]
    running = request.app.store.current()
    if running is not None and running.kind == "agent":
        out.append(
            f"<p>An agent runs: {html.link(f'/jobs/{running.id}', running.title)}</p>"
        )
    roles = [
        r
        for r in agents.ROLES
        if r == "coding-propose" or (status_ and status_.proposals)
    ]
    for role in roles:
        try:
            agent = agents.find(root, role)
        except ConfigurationError as exc:
            out.append(f'<p class="error">{html.esc(exc)}</p>')
            continue
        if agent is None:
            out.append(
                f"<p>No command is configured for <code>{role}</code>. Write "
                "<code>regen/agents.toml</code> (<code>babregen example agents</code> prints a "
                "template) and approve it with <code>babregen ui --approve</code>.</p>"
            )
        elif not agents.is_approved(root, agent):
            out.append(
                f"<p>The command for <code>{role}</code> is not approved, or it changed since it "
                "was. Run <code>babregen ui --approve</code> in a terminal.</p>"
            )
        else:
            field = html.Html(f'<input type="hidden" name="role" value="{role}">')
            label = (
                "Run the proposing agent"
                if role == "coding-propose"
                else "Run the checking agent"
            )
            out.append(
                html.form(f"/review/{info.id}/agent", request.token, field, label)
            )
    if status_ is not None and status_.proposals is not None:
        have = "yes" if status_.proposals else "no"
        passes = (
            ""
            if status_.proposals_pass is None
            else f"; they pass the check: {'yes' if status_.proposals_pass else 'no'}"
        )
        out.append(f"<p>A proposal is present: {have}{passes}.</p>")
    return "".join(out)


def directory_page(request: Request) -> Response:
    """``GET /review/<id>/``: where the directory stands, who acts next and the buttons."""
    got = _found(request)
    if isinstance(got, Response):
        return got
    _spec, info = got
    root = request.app.project.root
    st = info.raw
    facts = [
        ("kind", info.kind),
        ("directory", html.editor_link(root / info.path, text=info.path)),
    ]
    facts.append(
        (
            "stage",
            html.badge(info.stage, "result" if info.stage != "complete" else "ok"),
        )
    )
    if info.facts:
        facts.append(("facts", ", ".join(info.facts)))
    parts = [
        '<dl class="facts">'
        + "".join(f"<dt>{html.esc(k)}</dt><dd>{html.cell(v)}</dd>" for k, v in facts)
        + "</dl>"
    ]
    if info.kind == "gate":
        parts.append(
            '<p class="note">Whoever drew and sealed the proposals does not rate.</p>'
        )
    refresh = 0
    if st is None or st.stage == "other-version":
        why = info.blocked or "The state of this directory could not be made."
        parts.append(f'<p class="error">{html.esc(why)}</p>')
        parts.append(
            f"<p>Only the check is offered here. {_check_link(root, info)}</p>"
        )
        return render(request, f"{info.kind.title()} {info.path}", "".join(parts))
    step = reviews.WHO[info.kind].get(
        st.next_step, reviews.Step("person", st.next_step)
    )
    parts.append(
        f"<h2>Next: {html.esc(info.next)}</h2><p><strong>{html.esc(step.who)}</strong> acts. {html.esc(step.text)}</p>"
    )
    if step.command:
        parts.append(
            f'<pre class="log">{html.esc(step.command.replace("{dir}", info.path))}</pre>'
        )
    if step.who == "operator" or st.next_step == "propose":
        refresh = 5
    if st.blocked and st.next_step not in (
        "commit-seal",
        "commit-rating",
        "commit-last",
        "commit-answers",
        "commit-final",
        "push-seal",
    ):
        parts.append(f'<p class="error">{html.esc(st.blocked)}</p>')
    elif st.blocked:
        parts.append(f"<p>{html.esc(st.blocked)}</p>")
    action = st.next_step
    if action == "page" and not st.blocked:
        stage = reviews.next_stage(root, info)
        parts.append(
            html.form(
                f"/review/{info.id}/page", request.token, "", f"Build the {stage} page"
            )
        )
    elif action == "intake":
        parts.append(_upload_section(request, info))
    elif action in (
        "commit-seal",
        "commit-rating",
        "commit-last",
        "commit-answers",
        "commit-final",
    ):
        parts.append(_commit_section(request, info))
    elif action == "push-seal":
        parts.append(_push_section(request, info))
    if (
        info.kind == "coding"
        and action in ("propose", "check", "page", "commit-final")
        and st.committed
    ):
        parts.append("<h2>Agent</h2>" + _agent_section(request, info))
    parts.append(f"<p>{_check_link(root, info)}</p>")
    return render(
        request, f"{info.kind.title()} {info.path}", "".join(parts), refresh=refresh
    )


# --- serving a review page --------------------------------------------------------------------------


def serve_page(request: Request) -> Response:
    """``GET /review/<id>/<page>.html``: the review page, if it equals the rebuild.

    The page is served byte for byte, with a policy for this route alone. A file that is not
    the page that the records give, a page of a stage that is not reached, a directory of
    another version: nothing is served, and the reason says why.
    """
    got = _found(request)
    if isinstance(got, Response):
        return got
    spec, info = got
    name = request.groups[1]
    kind, _, stage = name.partition("-")
    root = request.app.project.root
    path = root / info.path / f"{name}.html"
    if kind != info.kind:
        return problem(
            request, 404, "Not found", "This page does not belong to this directory."
        )
    if info.raw is None or info.raw.stage == "other-version":
        why = info.blocked or "The state of this directory could not be made."
        return problem(request, 409, "Not served", why)
    if not path.is_file():
        return problem(request, 404, "Not found", "This page is not built yet.")
    try:
        if kind == "gate":
            wanted = set(gate.rebuild_pages(spec, root / info.path, stage).values())
        else:
            wanted = {coding.rebuild_page(spec, root / info.path, stage)}
    except ConfigurationError as exc:
        return problem(request, 409, "Not served", str(exc))
    data = path.read_bytes()
    if data not in wanted:
        return problem(
            request, 409, "Not served",
            "The page file is not the page that the records give; it is not served.",
        )  # fmt: skip
    return Response(200, data, "text/html; charset=utf-8", policy=page_policy(data))


# --- building a page, taking answers in, committing, pushing -----------------------------------------


def _require_step(
    request: Request, info: status.ReviewDir, *steps: str
) -> Response | None:
    st = info.raw
    if st is None or st.stage == "other-version":
        return problem(
            request, 409, "Not now", info.blocked or "The state could not be made."
        )
    if st.next_step not in steps:
        return problem(
            request, 409, "Not now", f"The next step is not this one: {info.next}."
        )
    return None


def post_page(request: Request) -> Response:
    """``POST /review/<id>/page``: build the next page as a job."""
    got = _found(request)
    if isinstance(got, Response):
        return got
    spec, info = got
    refused = _require_step(request, info, "page")
    if refused is not None:
        return refused
    if info.raw and info.raw.blocked:
        return problem(request, 409, "Not now", info.raw.blocked)
    root = request.app.project.root

    def work() -> Outcome:
        if info.kind == "gate":
            built = gate.page(spec, root / info.path)
            path, problems = built.path, []
        else:
            made, problems = coding.page(root, root / info.path)
            path = made.path if made is not None else root
        if problems:
            rows = [[p.format()] for p in problems]
            tables = ({"title": "Problems", "headers": ["problem"], "rows": rows},)
            return Outcome("result", f"{len(problems)} problems", tables=tables)
        rel = path.resolve().relative_to(root.resolve()).as_posix()
        return Outcome(
            "ok", f"built {Path(rel).name}",
            message=f"The page {rel} was built from the records. It is opened from the page of the directory.",
            files=(rel,), next=({"text": "Back to the directory", "href": f"/review/{info.id}/"},),
        )  # fmt: skip

    inputs = {"dir": info.path}
    return start(
        request, "review-page", f"Build a page of {info.path}", inputs, work, True
    )


def post_intake(request: Request) -> Response:
    """``POST /review/<id>/intake``: hand the uploaded bytes, unchanged, to the intake."""
    got = _found(request)
    if isinstance(got, Response):
        return got
    spec, info = got
    refused = _require_step(request, info, "intake")
    if refused is not None:
        return refused
    data = request.files.get("answers", b"")
    root = request.app.project.root
    store = request.app.store

    def work() -> Outcome:
        job = store.current()
        assert job is not None
        target = store.directory / job.id / "upload.toml"
        descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(data)  # exactly the bytes that were sent
        try:
            return _intake(spec, root, info, target)
        finally:
            target.unlink(missing_ok=True)

    inputs = {"dir": info.path, "bytes": len(data)}
    return start(
        request, "review-intake", f"Take answers into {info.path}", inputs, work, True
    )


def _intake(
    spec: RegenSpec, root: Path, info: status.ReviewDir, source: Path
) -> Outcome:
    back = ({"text": "Back to the directory", "href": f"/review/{info.id}/"},)

    def words(line: str) -> str:
        # the engine names the file it was given; for the person it is the file they chose
        return line.replace(str(source), "the uploaded file").replace(
            str(source.resolve()), "the uploaded file"
        )

    if info.kind == "gate":
        try:
            taken = gate.intake(spec, root / info.path, source)
        except gate.Failed as exc:
            rows = [[words(line)] for line in exc.problems]
            tables = ({"title": "Problems", "headers": ["problem"], "rows": rows},)
            return Outcome(
                "result",
                f"refused: {len(exc.problems)} problems",
                tables=tables,
                next=back,
            )
        written = [f"{info.path}/rating-{taken.stage}.toml"]
        if taken.verdicts is not None:
            written.append(f"{info.path}/verdicts.toml")
        message = f"Taken in: the {taken.stage} stage, {taken.ratings} ratings."
        if taken.verdicts is not None:
            message += (
                " The last stage is in: "
                + ", ".join(f"{k} {v}" for k, v in taken.verdicts.items())
                + "."
            )
        return Outcome(
            "ok",
            f"taken in: {taken.stage}",
            message=message,
            files=tuple(written),
            next=back,
        )
    problems, got = coding.intake(root, root / info.path, source)
    if problems or got is None:
        rows = [[p.format()] for p in problems]
        tables = ({"title": "Problems", "headers": ["problem"], "rows": rows},)
        return Outcome(
            "result", f"refused: {len(problems)} problems", tables=tables, next=back
        )
    rel = got.path.resolve().relative_to(root.resolve()).as_posix()
    texts = ({"title": "Both answers", "text": got.summary},) if got.summary else ()
    return Outcome(
        "ok", f"taken in: {got.stage}", message=f"Taken in: the {got.stage} answers, {got.runs} runs.",
        files=(rel,), texts=texts, next=back,
    )  # fmt: skip


def post_commit(request: Request) -> Response:
    """``POST /review/<id>/commit``: commit the fixed files of the next step; a job of its own."""
    got = _found(request)
    if isinstance(got, Response):
        return got
    _spec, info = got
    refused = _require_step(
        request,
        info,
        "commit-seal",
        "commit-rating",
        "commit-last",
        "commit-answers",
        "commit-final",
    )
    if refused is not None:
        return refused
    app, root = request.app, request.app.project.root
    states, names = _states(app, info)
    picked = reviews.commit_files(root, info, states, names)
    if picked is None or not picked[0]:
        return problem(
            request, 409, "Not now", "There is nothing to commit for this step."
        )
    files, message = picked
    digest = request.one("digest")
    inputs = {"dir": info.path, "step": info.raw.next_step if info.raw else ""}
    work = lambda: commit.run_files(root, files, message, digest)
    return start(
        request, "review-commit", f"Commit the files of {info.path}", inputs, work, True
    )


def post_push(request: Request) -> Response:
    """``POST /review/<id>/push``: push the branch to its upstream, never forced."""
    got = _found(request)
    if isinstance(got, Response):
        return got
    _spec, info = got
    refused = _require_step(request, info, "push-seal")
    if refused is not None:
        return refused
    root = request.app.project.root
    head = request.one("head")
    work = lambda: commit.run_push(root, head)
    return start(
        request, "push", f"Push for {info.path}", {"dir": info.path}, work, True
    )


def post_agent(request: Request) -> Response:
    """``POST /review/<id>/agent``: run an approved agent command as a long job."""
    got = _found(request)
    if isinstance(got, Response):
        return got
    _spec, info = got
    root = request.app.project.root
    role = request.one("role")
    if role not in agents.ROLES:
        return problem(request, 400, "Agent", "There is no button for this role.")
    reason = reviews.agent_allowed(
        info, (root / info.path / "coding-final.html").exists()
    )
    if reason:
        return problem(request, 409, "Not now", reason)
    if role == "coding-check" and not (info.raw and info.raw.proposals):
        return problem(request, 409, "Not now", "There is no proposal to check yet.")
    try:
        agent = agents.find(root, role)
    except ConfigurationError as exc:
        return problem(request, 400, "Agent", str(exc))
    if agent is None:
        return problem(request, 400, "Agent", f"No command is configured for {role}.")
    if not agents.is_approved(root, agent):
        return problem(
            request, 403, "Agent",
            f"The command for {role} is not approved, or it changed since it was approved. "
            "Run babregen ui --approve in a terminal.",
        )  # fmt: skip
    brief = (
        f"{info.path}/{'BRIEF.md' if role == 'coding-propose' else 'BRIEF-CHECK.md'}"
    )
    argv = agents.expand(agent, brief, f"{info.path}/proposals")
    argv[0] = str(
        agents.resolve_program(root, agent.argv[0])
    )  # exactly what was approved

    def collect(code: int) -> Outcome:
        return Outcome(
            summary=f"the {role} agent ended",
            message="The agent ended. Its output is not shown here: it can hold the proposal. "
            "The directory page shows whether a proposal is present and passes the check.",
            next=({"text": "Back to the directory", "href": f"/review/{info.id}/"},),
        )

    inputs = {"dir": info.path, "role": role}
    try:
        job = request.app.store.runner.start(
            "agent",
            f"Run the {role} agent",
            inputs,
            argv,
            root,
            collect,
            timeout=agent.timeout_s,
        )
    except Busy as exc:
        return busy(request, exc)
    return redirect(f"/jobs/{job.id}")


ROUTES: tuple[Route, ...] = tuple(
    Route(method, re.compile(pattern), handler)
    for method, pattern, handler in (
        ("GET", rf"/review/{_ID}/", directory_page),
        ("GET", rf"/review/{_ID}/{_PAGE}\.html", serve_page),
        ("POST", rf"/review/{_ID}/page", post_page),
        ("POST", rf"/review/{_ID}/intake", post_intake),
        ("POST", rf"/review/{_ID}/commit", post_commit),
        ("POST", rf"/review/{_ID}/push", post_push),
        ("POST", rf"/review/{_ID}/agent", post_agent),
    )
)
"""The routes of the review pages, added to the table of `babregen.ui.routes`."""
