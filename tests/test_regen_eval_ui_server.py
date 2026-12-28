# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of the server of the page (`babregen.ui.server`)."""

from __future__ import annotations

from pathlib import Path

import pytest
from page_client import Client

from babregen.ui import server
from babregen.ui.page import Page

pytestmark = pytest.mark.regen


@pytest.fixture
def served(tmp_path, monkeypatch):
    """A running server, its page and a browser."""
    made = Page(tmp_path)
    running = server.start(made, 0, "secret")
    try:
        yield made, Client(running.url)
    finally:
        running.stop()


def test_every_other_request_is_refused(served):
    made, client = served
    for name, kind in (("", "text/html"), ("app.js", "text/javascript")):
        status, headers, body = client.request(name)
        assert status == 200 and headers["Content-Type"].startswith(kind) and body
        assert "script-src 'self'" in headers["Content-Security-Policy"]
        assert headers["Referrer-Policy"] == "no-referrer"
        assert headers["Cache-Control"] == "no-store"
    assert client.request("app.css")[0] == 200
    assert b"SPDX-License-Identifier" in client.request("app.css")[2]
    stranger = Client(client.url.replace("/secret/", "/guessed/"))
    assert stranger.request("state")[0] == 404
    assert Client(client.url.removesuffix("secret/")).request("state")[0] == 404
    assert client.request("../etc/passwd")[0] == 404
    assert client.request("state", Host="example.org")[0] == 403
    assert client.request("state", Host="localhost:1")[0] == 200
    stop = client.url + "stop"
    assert stop.startswith("http://127.0.0.1:")
    assert client.request("stop", b"{}", Origin="http://example.org")[0] == 403
    form = "application/x-www-form-urlencoded"
    assert client.request("stop", b"a=1", Content_Type=form)[0] == 415
    assert client.request("stop", b" " * 70000)[0] == 413
    assert client.request("answer", b"[]")[0] == 400
    assert client.request("nothing", b"{}")[0] == 400
    assert not made.stopped


def test_a_new_stream_gets_all_parts_and_then_those_that_changed(served):
    made, client = served
    made.show({"headline": "One."})
    with client.events() as stream:
        first = next(stream)
        assert set(first["html"]) == {"talk", "panel", "ask"}
        made.show({"headline": "Two."})
        later = next(stream)
    assert set(later["html"]) == {"talk"} and "Two." in later["html"]["talk"]


def test_the_page_says_once_why_no_file_opened():
    script = (Path(server.__file__).parent / "static/app.js").read_text()
    assert '!chosen.nextSibling?.data?.startsWith(" VS Code")' in script  # said once
    assert "VS Code did not open${away}. The file is ${reply.path}." in script
    assert (
        "started for another machine (--away), and no babregen page MACHINE" in script
    )


def test_only_a_link_that_the_page_shows_is_opened(served, monkeypatch):
    made, client = served
    opened = []
    monkeypatch.setattr(
        "babregen.ui.page.open_in_code",
        lambda path, line: opened.append((path, line)) or True,
    )
    monkeypatch.setattr(
        "babregen.ui.page.compare_in_code",
        lambda a, b: opened.append((a, b)) or False,
    )
    decision = {
        "id": "coding-calc-1",
        "question": "Why?",
        "options": [],
        "evidence": [{"title": "The code", "text": "x", "path": "calc.py", "line": 4}],
        "whole": [
            {
                "title": "Rebuild",
                "text": "x",
                "path": "run/calc-1.py",
                "against": "calc.py",
            }
        ],
    }
    made.show({"headline": "Why?", "decision": decision})
    assert client.post("open", {"at": "calc.py:4"})[0] == 400  # not shown yet
    with client.events() as stream:
        assert 'data-at="calc.py:4"' in next(stream)["html"]["panel"]
    assert client.post("open", {"at": "calc.py:4"}) == (
        200,
        {"opened": True, "path": "calc.py"},
    )
    assert client.post("open", {"compare": True}) == (
        200,
        {"opened": False, "path": "run/calc-1.py"},
    )
    for wrong in ({"at": "calc.py:5"}, {"at": "/etc/passwd"}, {"piece": 0}):
        assert client.post("open", wrong)[0] == 400
    root = made.root
    assert opened == [
        (root / "calc.py", 4),
        (root / "calc.py", root / "run/calc-1.py"),
    ]


def test_the_button_stop_ends_the_wait_for_the_model(served):
    made, client = served
    client.request("hush", b"{}")  # nothing is awaited
    with made.heeding() as stop:
        assert not stop.is_set()
        assert client.request("hush", b"{}")[0] == 200
        assert stop.wait(5) and not made.stopped
