# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""``babregen report`` and the driver of its option ``--summary-model``."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from test_regen_eval_study import STUDY, make_study

from babregen._tools import ConfigurationError, ExternalToolError
from babregen.cli import main
from babregen.drivers.summary import INSTRUCTION, summarise


class Server:
    """A model server on the loopback that answers every chat request with `content`."""

    def __init__(
        self, content: object = "Of 4 runs 2 were accepted (50%).", status=200
    ):
        seen = self.seen = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                length = int(self.headers["Content-Length"])
                seen.append((self.path, json.loads(self.rfile.read(length))))
                reply = {"choices": [{"message": {"content": content}}]}
                raw = json.dumps(reply).encode()
                self.send_response(status)
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"

    def __enter__(self):
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *exc):
        self.server.shutdown()
        self.server.server_close()


def test_summarise_sends_one_chat_request_with_the_report_and_drops_the_reasoning():
    with Server("<think>let me see</think>\n\nTwo runs.\n") as server:
        text = summarise(server.url, "local/m", "# Report\n", seed=7)
    assert text == "Two runs."
    ((path, body),) = server.seen
    assert path == "/v1/chat/completions"
    assert (body["model"], body["seed"], body["stream"]) == ("local/m", 7, False)
    assert body["messages"] == [
        {"role": "system", "content": INSTRUCTION},
        {"role": "user", "content": "# Report\n"},
    ]


def test_summarise_refuses_a_remote_endpoint_and_names_a_server_that_fails():
    with pytest.raises(ConfigurationError, match="not a local endpoint"):
        summarise("http://example.org:1234", "m", "r")
    with pytest.raises(ExternalToolError, match="no summary from the model m"):
        summarise("http://127.0.0.1:9", "m", "r", timeout=2.0)
    with (
        Server(status=500) as server,
        pytest.raises(ExternalToolError, match="HTTP 500"),
    ):
        summarise(server.url, "m", "r")
    with Server("") as server, pytest.raises(ExternalToolError, match="without a text"):
        summarise(server.url, "m", "r")
    with (
        Server("<think>only this</think>") as server,
        pytest.raises(ExternalToolError, match="without a text"),
    ):
        summarise(server.url, "m", "r")


def test_report_with_a_summary_model_appends_the_marked_section(repo, capsys):
    make_study(repo)
    with Server() as server:
        code = main(
            ["--root", str(repo), "report", str(repo / STUDY), "--html",
             "--summary-model", "local/m", "--endpoint", server.url, "--seed", "5"]
        )  # fmt: skip
    captured = capsys.readouterr()
    assert code == 0 and "asking local/m for the summary" in captured.err
    text = (repo / STUDY / "REPORT.md").read_text()
    plain, _, section = text.partition("\n## Summary written by a model\n")
    ((_, body),) = server.seen
    assert body["messages"][1]["content"] == plain  # the model got the report, no more
    assert body["seed"] == 5
    assert "`local/m` (seed 5)" in section
    assert "Of 4 runs 2 were accepted (50%)." in section
    assert "do not occur in the report: 50." in section
    page = (repo / STUDY / "REPORT.html").read_text()
    assert "Summary written by a model" in page and "Of 4 runs 2 were accepted" in page


def test_report_without_the_option_calls_no_model_and_a_failure_writes_nothing(
    repo, capsys
):
    make_study(repo)
    with Server() as server:
        assert main(["--root", str(repo), "report", str(repo / STUDY)]) == 0
        assert server.seen == []
    first = (repo / STUDY / "REPORT.md").read_bytes()
    assert b"written by a model" not in first
    capsys.readouterr()
    code = main(
        ["--root", str(repo), "report", str(repo / STUDY), "--summary-model", "m",
         "--endpoint", "http://127.0.0.1:9", "--summary-timeout", "2"]
    )  # fmt: skip
    assert code == 2 and "no summary from the model m" in capsys.readouterr().err
    assert (repo / STUDY / "REPORT.md").read_bytes() == first
