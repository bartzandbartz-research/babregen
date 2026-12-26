# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of finding and loading a model (`babregen.drivers.lms`).

A fake ``lms`` and a fake server share one state file, so that what the one loads the
other lists. No test reaches LM Studio.
"""

from __future__ import annotations

import hashlib
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from babregen._tools import ConfigurationError, ExternalToolError
from babregen.drivers import lms
from babregen.drivers.lms import DEFAULT_MODEL, KNOWN, Loaded, Question, ready

pytestmark = pytest.mark.regen

KEY = "mistralai/mistral-5-nano-preview"
SMALL = "devstral-small-2-24b-instruct-2512"
PARTS = ("m-BF16-00001-of-00002.gguf", "m-BF16-00002-of-00002.gguf")

FAKE_LMS = """
import json, sys
from pathlib import Path

where = Path({state!r})
state = json.loads(where.read_text())
args = [a for a in sys.argv[1:] if a != "--json"]
state["calls"].append(args)
if args == ["server", "status"]:
    print("Waking up LM Studio service...")
    print(json.dumps({{"running": state["running"], "port": state["port"]}}))
elif args == ["server", "start"]:
    state["running"] = True
elif args == ["ls"]:
    print(json.dumps([e for e in state["models"].values()]))
elif args[0] == "ls":
    build = args[1] + "@bf16"
    path = args[1] + "@pub/Repo/" + state["file"]
    print(json.dumps([{{"modelKey": build, "indexedModelIdentifier": path}}]))
elif args[0] == "load":
    state["loaded"][args[args.index("--identifier") + 1]] = int(
        args[args.index("--context-length") + 1]
    )
elif args[0] == "unload":
    del state["loaded"][args[1]]
elif args[0] == "get":
    state["models"].update(state["downloads"])
else:
    sys.exit("unknown command")
where.write_text(json.dumps(state))
"""


class Machine:
    """A home directory with a fake LM Studio."""

    def __init__(self, home: Path, url: str, port: int) -> None:
        self.state_file = home / "state.json"
        mistral = {
            "modelKey": KEY,
            "indexedModelIdentifier": KEY,
            "variants": [KEY + "@bf16"],
            "selectedVariant": KEY + "@bf16",
            "sizeBytes": 63 * 10**9,
        }
        small = {
            "modelKey": SMALL,
            "indexedModelIdentifier": "local/Small",
            "sizeBytes": 15 * 10**9,
        }
        self.write(
            running=True,
            port=port,
            models={KEY: mistral, SMALL: small},
            downloads={KEY: mistral},
            loaded={},
            file=PARTS[0],
            calls=[],
            reasoning_tokens=12,
        )
        bin_dir = home / ".lmstudio" / "bin"
        bin_dir.mkdir(parents=True)
        script = bin_dir / "fake.py"
        script.write_text(FAKE_LMS.format(state=str(self.state_file)))
        command = bin_dir / "lms"
        command.write_text(f'#!/bin/sh\nexec {sys.executable} {script} "$@"\n')
        command.chmod(0o755)
        downloads = home / "models"
        (home / ".lmstudio" / "settings.json").write_text(
            json.dumps({"downloadsFolder": str(downloads)})
        )
        (downloads / "pub" / "Repo").mkdir(parents=True)
        for name in PARTS:
            (downloads / "pub" / "Repo" / name).write_bytes(name.encode())
        (downloads / "local" / "Small").mkdir(parents=True)
        for name in ("b.safetensors", "a.json", "README.md", ".hidden"):
            (downloads / "local" / "Small" / name).write_bytes(name.encode())

    def state(self) -> dict:
        return json.loads(self.state_file.read_text())

    def write(self, **changes) -> None:
        old = self.state() if self.state_file.exists() else {}
        self.state_file.write_text(json.dumps(old | changes))

    def calls(self, verb: str) -> list[list[str]]:
        return [c for c in self.state()["calls"] if c[0] == verb]


@pytest.fixture
def machine(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    state_file = home / "state.json"

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def send(self, payload):
            data = json.dumps(payload).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            state = json.loads(state_file.read_text())
            self.send(
                {
                    "data": [
                        {
                            "id": key,
                            "state": "loaded",
                            "quantization": "BF16",
                            "loaded_context_length": length,
                        }
                        for key, length in state["loaded"].items()
                    ]
                }
            )

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            state = json.loads(state_file.read_text())
            details = {"reasoning_tokens": state["reasoning_tokens"]}
            self.send(
                {
                    "model": body["model"],
                    "choices": [{"message": {"content": "391"}}],
                    "usage": {
                        "prompt_tokens": 20,
                        "completion_tokens": 30,
                        "completion_tokens_details": details,
                    },
                }
            )

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    port = httpd.server_address[1]
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    monkeypatch.setattr(lms, "_memory_gb", lambda: 128.0)
    try:
        yield Machine(home, f"http://127.0.0.1:{port}", port)
    finally:
        httpd.shutdown()
        httpd.server_close()


def model(**answers) -> Loaded | Question:
    return ready(KNOWN[DEFAULT_MODEL], say=lambda line: None, **answers)


def manifest(*names: str) -> str:
    lines = "".join(f"{hashlib.sha256(n.encode()).hexdigest()}  {n}\n" for n in names)
    return hashlib.sha256(lines.encode()).hexdigest()


def test_the_model_is_loaded_hashed_and_checked(machine):
    machine.write(running=False)
    loaded = model()
    assert isinstance(loaded, Loaded)
    assert (loaded.key, loaded.variant) == (KEY, KEY + "@bf16")
    assert loaded.context_length == 131072 and loaded.tokens_per_second > 0
    assert loaded.sha256 == manifest(*PARTS)
    assert machine.calls("server")[1] == ["server", "start"]
    assert machine.calls("load") == [
        ["load", KEY, "--context-length", "131072", "--parallel", "1"]
        + ["--identifier", KEY, "--yes"]
    ]
    generator = loaded.generator()
    assert generator.model == KEY and generator.model_variant == KEY + "@bf16"
    assert generator.model_sha256 == loaded.sha256


def test_only_the_hashing_of_a_large_file_is_said(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    weights = tmp_path / "model"
    weights.mkdir()
    (weights / "config.json").write_text("{}")
    with (weights / "weights.safetensors").open("wb") as file:
        file.truncate(100_000_000)
    said: list[str] = []
    lms._weights_hash(weights, said.append)
    assert said == ["model: hashing weights.safetensors (0.1 GB), once"]


def test_a_loaded_model_is_reused(machine):
    machine.write(loaded={KEY: 131072})
    loaded = model()
    assert isinstance(loaded, Loaded) and loaded.context_length == 131072
    assert machine.calls("load") == [] and machine.calls("unload") == []


def test_no_model_is_unloaded_without_a_yes(machine, monkeypatch):
    monkeypatch.setattr(lms, "_memory_gb", lambda: 96.0)
    machine.write(loaded={"someone/else": 4096})
    other = {
        "modelKey": "someone/else",
        "indexedModelIdentifier": "x",
        "sizeBytes": 20 * 10**9,
    }
    machine.write(models=machine.state()["models"] | {"someone/else": other})
    asked = model()
    assert isinstance(asked, Question) and asked.key == "unload"
    assert "someone/else" in asked.text and asked.choices[1] == "stop"
    assert machine.calls("unload") == [] and machine.calls("load") == []
    assert isinstance(model(agreed={"unload"}), Loaded)
    assert machine.calls("unload") == [["unload", "someone/else"]]


def test_the_model_with_a_shorter_context_is_loaded_again_and_others_stay(machine):
    machine.write(loaded={KEY: 65536, SMALL: 4096})
    loaded = model()
    assert isinstance(loaded, Loaded) and loaded.context_length == 131072
    assert machine.calls("unload") == [["unload", KEY]]
    assert machine.state()["loaded"] == {SMALL: 4096, KEY: 131072}


def test_a_model_that_is_not_on_disk_is_downloaded_only_after_a_yes(machine):
    machine.write(models={})
    asked = model()
    assert isinstance(asked, Question) and asked.key == "download"
    assert asked.choices == ("download it (63 GB)", "stop")
    assert machine.calls("get") == []
    assert isinstance(model(agreed={"download"}), Loaded)
    assert machine.calls("get") == [["get", KEY + "@bf16", "--yes"]]


def test_a_small_machine_gets_the_weaker_model_only_after_a_yes(machine, monkeypatch):
    monkeypatch.setattr(lms, "_memory_gb", lambda: 64.0)
    asked = model()
    assert isinstance(asked, Question) and asked.key == "small"
    assert "10 of 34" in asked.text and machine.calls("load") == []
    machine.write(reasoning_tokens=0)  # the weaker model does not reason
    loaded = model(agreed={"small"})
    assert isinstance(loaded, Loaded)
    assert loaded.model.name == "devstral-small-2-24b"
    assert loaded.key == SMALL and loaded.variant == SMALL
    assert loaded.sha256 == manifest("a.json", "b.safetensors")
    monkeypatch.setattr(lms, "_memory_gb", lambda: 16.0)
    with pytest.raises(ConfigurationError, match="needs 24 GB"):
        model()


def test_a_model_that_should_reason_and_does_not_is_refused(machine):
    machine.write(reasoning_tokens=0)
    with pytest.raises(ExternalToolError, match="did not reason"):
        model()


def test_without_lms_the_message_says_where_to_get_it(machine):
    (Path.home() / ".lmstudio" / "bin" / "lms").unlink()
    with pytest.raises(ExternalToolError, match="lmstudio.ai/download"):
        model()
