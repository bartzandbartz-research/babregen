# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""A smoke test of the page in a headless Chrome: only it shows that the script runs under
the content policy. It is no durable evaluation, since it is skipped without Chrome."""

from __future__ import annotations

import io
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

import pytest
from conftest import git_available
from page_client import drive
from studio import studio
from walk_project import UNIT, project

from babregen.studyplan import StudyPlan, UiConfig, write_ui
from babregen.ui import server

CHROME = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")

pytestmark = [
    pytest.mark.slow,
    pytest.mark.skipif(not CHROME.is_file(), reason="Chrome is not installed"),
    pytest.mark.skipif(not git_available(), reason="git is not installed"),
    pytest.mark.skipif(shutil.which("lsof") is None, reason="lsof is not installed"),
]

# presses "not now" at the plan
CLICK = b"""const look = setInterval(() => {
  const button = document.querySelector('button[data-choice="4"]');
  if (button) { clearInterval(look); button.click(); }
}, 100);"""
# what the test adds to the page: the click and an image that keeps Chrome waiting
ADDED = b'<script src="click.js"></script><img src="hold"></body>'


def _send(handler, kind: str, body: bytes) -> None:
    handler.send_response(200)
    handler.send_header("Content-Type", kind)
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


def _serve(handler, get) -> None:
    if handler.path.endswith("/click.js"):
        _send(handler, "text/javascript", CLICK)
    elif handler.path.endswith("/hold"):  # until the answer is shown
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            asked = handler.server.page.snapshot()[0].get("decision") or {}
            if asked.get("id") == "end":
                break
            time.sleep(0.1)
        time.sleep(1)
        _send(handler, "image/png", b"")
    elif handler.path.count("/") == 2 and handler.path.endswith("/"):  # the page
        real, handler.wfile = handler.wfile, io.BytesIO()
        get(handler)  # with the content policy of the server
        head, body = handler.wfile.getvalue().split(b"\r\n\r\n", 1)
        body = body.replace(b"</body>", ADDED)
        length = f"Content-Length: {len(body)}".encode()
        head = re.sub(rb"Content-Length: \d+", length, head)
        handler.wfile = real
        real.write(head + b"\r\n\r\n" + body)
    else:
        get(handler)


class Changed(server.Server):
    def __init__(self, *args: object) -> None:
        super().__init__(*args)  # type: ignore[arg-type]
        made = self.RequestHandlerClass
        get = made.do_GET  # type: ignore[attr-defined]
        self.RequestHandlerClass = type(
            "Handler", (made,), {"do_GET": lambda handler: _serve(handler, get)}
        )


def test_the_script_shows_the_question_and_sends_the_answer(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "Server", Changed)
    dumped = []
    home = os.environ["HOME"]  # Chrome does not start in the home of the fake lms

    def browse(client):
        command = [
            str(CHROME),
            "--headless=new",
            "--disable-gpu",
            "--no-first-run",
            f"--user-data-dir={tmp_path / 'chrome'}",
            "--dump-dom",
            client.url,
        ]
        env = os.environ | {"HOME": home}
        done = subprocess.run(
            command, capture_output=True, text=True, timeout=60, env=env, check=True
        )
        dumped.append(done.stdout)

    with studio(tmp_path, monkeypatch):
        root = project(tmp_path / "demo")
        plan = StudyPlan(units=(UNIT,))
        write_ui(root, UiConfig(protocol="study-protocol", study="study", plan=plan))
        drive(root, monkeypatch, browse)
    (dom,) = dumped
    assert "Your answer: not now." in dom
    assert "babregen waits for you, and all that you did is stored." in dom
    assert "<title>Needs you: samplepkg - babregen</title>" in dom
