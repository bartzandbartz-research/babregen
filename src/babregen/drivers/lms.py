# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The model of a run: found in LM Studio, loaded, hashed and checked.

`ready` leaves the model loaded in the server of LM Studio on this machine and returns
what a run records about it. It finds the command ``lms`` of LM Studio, starts its server
if it does not run, compares the memory of the machine with what the model needs, finds
the model on the disk, loads it unless it is loaded already, hashes its weights and sends
one short request. All reading of what ``lms`` and ``/api/v0/models`` print is in this
module.

Three things cost the person at the machine something, so `ready` returns a `Question`
for them in place of doing them: to download the model, to unload a model that was loaded
by someone else, and to use the weaker model on a machine with too little memory. The
caller asks it and calls `ready` again with the key of the question in `agreed`.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from collections.abc import Callable, Collection
from dataclasses import dataclass
from pathlib import Path

from babregen._tools import (
    CONTEXT_LENGTH,
    ConfigurationError,
    ExternalToolError,
    write_atomic,
)
from babregen.drivers.chat import Session, SessionAborted, exchange
from babregen.studyplan import Generator

__all__ = [
    "DEFAULT_MODEL",
    "KNOWN",
    "Known",
    "Loaded",
    "Question",
    "holds",
    "ready",
]

_DOWNLOAD_PAGE = "https://lmstudio.ai/download"

# The share of the memory that models may take together: macOS gives the graphics
# processor about three quarters of it.
_SHARE = 0.75


@dataclass(frozen=True)
class Known:
    """A model that the tool can find, load and check.

    Attributes:
        name (str): The name of the model, the value of ``run --model``.
        prefix (str): The start of the ``modelKey`` that ``lms ls`` gives.
        variant (str): The build, such as ``@bf16``; ``""`` for a model with one build.
        needs_gb (int): The memory in GB that a machine needs for it.
        reasons (bool): Whether the model reasons before it answers.
        size_gb (int): The size of the download in GB.

    Examples:
        ```{python}
        from babregen.drivers.lms import DEFAULT_MODEL, KNOWN

        model = KNOWN[DEFAULT_MODEL]
        print(model.prefix, model.variant, model.needs_gb)
        ```
    """

    name: str
    prefix: str
    variant: str
    needs_gb: int
    reasons: bool
    size_gb: int


KNOWN: dict[str, Known] = {
    model.name: model
    for model in (
        Known(
            "mistral-5-nano",
            "mistralai/mistral-5-nano-preview",
            "@bf16",
            96,
            True,
            63,
        ),
        Known("devstral-small-2-24b", "devstral-small-2-24b", "", 24, False, 15),
    )
}
"""The models that the tool knows, by name."""

DEFAULT_MODEL = "mistral-5-nano"
"""The model that the tool works with."""

_SMALL = "devstral-small-2-24b"


@dataclass(frozen=True)
class Loaded:
    """A model that is loaded and checked: what a run records about it.

    Attributes:
        model (Known): The model, which is the weaker one if the person agreed to it.
        key (str): The identifier under which the server answers.
        variant (str): The key with the build, such as ``publisher/name@bf16``.
        sha256 (str): The SHA-256 of the weights, see `ready`.
        context_length (int): The context length the model is loaded with.
        endpoint (str): The URL of the server.
        tokens_per_second (float): The speed of the check request.

    Examples:
        ```{python}
        from babregen.drivers.lms import KNOWN, Loaded

        loaded = Loaded(KNOWN["mistral-5-nano"], "k", "k@bf16", "0" * 64, 65536,
                        "http://127.0.0.1:1234", 12.0)
        print(loaded.generator().model, loaded.generator().context_length)
        ```
    """

    model: Known
    key: str
    variant: str
    sha256: str
    context_length: int
    endpoint: str
    tokens_per_second: float

    def generator(self, **settings: float | None) -> Generator:
        """The generator of a run with this model; `settings` are further values."""
        return Generator(
            model=self.key,
            model_variant=self.variant,
            model_sha256=self.sha256,
            context_length=self.context_length,
            **settings,  # type: ignore[arg-type]
        )


@dataclass(frozen=True)
class Question:
    """What `ready` does not do without a yes.

    Attributes:
        key (str): ``download``, ``unload`` or ``small``: put it into ``agreed`` to go on.
        text (str): What would happen and what it costs.
        choices (tuple[str, str]): The two answers: to go on, and to stop.

    Examples:
        ```{python}
        from babregen.drivers.lms import Question

        asked = Question("unload", "Another model is loaded.", ("unload it", "stop"))
        print([f"{n} {choice}" for n, choice in enumerate(asked.choices, 1)])
        ```
    """

    key: str
    text: str
    choices: tuple[str, str]


def _find_lms() -> str:
    found = shutil.which("lms")
    if found:
        return found
    own = Path.home() / ".lmstudio" / "bin" / "lms"
    if own.is_file() and os.access(own, os.X_OK):
        return str(own)
    raise ExternalToolError(
        "the command lms of LM Studio was not found on PATH and not in ~/.lmstudio/bin; "
        f"install LM Studio from {_DOWNLOAD_PAGE}, start it once and try again"
    )


def _call(lms: str, *args: str, timeout: float | None = 120, show: bool = False) -> str:
    """Run ``lms ARGS``; its standard output, or nothing if it goes to the terminal."""
    command = " ".join(("lms", *args))
    try:
        done = subprocess.run(
            [lms, *args],
            capture_output=not show,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ExternalToolError(f"{command}: {exc}") from exc
    if done.returncode != 0:
        said = "" if show else (done.stderr or done.stdout).strip()
        raise ExternalToolError(
            f"{command} failed with status {done.returncode}: {said}"
        )
    return "" if show else done.stdout


def _json(lms: str, *args: str) -> object:
    """The JSON that ``lms ARGS --json`` prints, behind any line of a greeting."""
    text = _call(lms, *args, "--json")
    start = re.search(r"^[\[{]", text, re.MULTILINE)
    try:
        return json.loads(text[start.start() :] if start else text)
    except ValueError as exc:
        raise ExternalToolError(
            f"lms {' '.join(args)} --json did not print JSON: {text[:200]!r}"
        ) from exc


def _server(lms: str) -> str:
    """The URL of the server of LM Studio, which is started if it does not run."""
    status = _json(lms, "server", "status")
    if not status.get("running"):  # type: ignore[union-attr]
        _call(lms, "server", "start")
        status = _json(lms, "server", "status")
    if not status.get("running") or not status.get("port"):  # type: ignore[union-attr]
        raise ExternalToolError("the server of LM Studio does not start")
    return f"http://127.0.0.1:{int(status['port'])}"  # type: ignore[index]


def _listed(endpoint: str) -> list[dict]:
    """The models of ``/api/v0/models``, each with its state."""
    try:
        data = json.loads(exchange(endpoint, "/api/v0/models", 30.0))["data"]
        return [dict(item) for item in data]
    except (SessionAborted, ValueError, KeyError, TypeError) as exc:
        raise ExternalToolError(f"{endpoint}/api/v0/models: {exc}") from exc


def _on_disk(lms: str, model: Known) -> tuple[dict, str] | None:
    """The entry of ``lms ls`` for `model` and its path below the download folder."""
    entries: list[dict] = _json(lms, "ls")  # type: ignore[assignment]
    found = sorted(
        (e for e in entries if str(e.get("modelKey", "")).startswith(model.prefix)),
        key=lambda e: str(e["modelKey"]),
    )
    for entry in found:
        if not entry.get("variants"):
            if model.variant:
                continue
            return entry, str(entry["indexedModelIdentifier"])
        wanted = str(entry["modelKey"]) + model.variant
        # ``lms load`` takes the key without the build and loads the selected one
        if wanted not in entry["variants"] or entry.get("selectedVariant") != wanted:
            continue
        for build in _json(lms, "ls", str(entry["modelKey"])):  # type: ignore[attr-defined]
            if build.get("modelKey") == wanted:
                return entry, str(build["indexedModelIdentifier"]).split("@", 1)[-1]
    return None


def _downloads() -> Path:
    settings = Path.home() / ".lmstudio" / "settings.json"
    try:
        folder = json.loads(settings.read_text(encoding="utf-8"))["downloadsFolder"]
        return Path(folder)
    except (OSError, ValueError, KeyError, TypeError):
        return Path.home() / ".lmstudio" / "models"


def _files(path: Path) -> list[Path]:
    """The files that hold a model at `path`: a folder, one file or the parts of one."""
    if path.is_dir():
        return sorted(
            (
                p
                for p in path.iterdir()
                if p.is_file() and not p.name.startswith(".") and p.name != "README.md"
            ),
            key=lambda p: p.name,
        )
    part = re.fullmatch(r"(.*)-\d{5}-of-(\d{5})\.gguf", path.name)
    if not part:
        return [path]
    stem, count = part[1], int(part[2])
    return [
        path.with_name(f"{stem}-{n:05d}-of-{count:05d}.gguf")
        for n in range(1, count + 1)
    ]


def _weights_hash(path: Path, say: Callable[[str], None]) -> str:
    """The SHA-256 of a model in one file, else that of its manifest.

    The manifest has one line ``<sha256 of the file>  <file name>`` for each file, sorted
    by name. A file that was hashed before and has the same size and time is not read
    again (``~/.cache/babregen/models.json``).
    """
    cache_file = Path.home() / ".cache" / "babregen" / "models.json"
    try:
        cache = json.loads(cache_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cache = {}

    def of(file: Path) -> str:
        stat = file.stat()
        seen = cache.get(str(file))
        if seen and seen[:2] == [stat.st_size, stat.st_mtime_ns]:
            return str(seen[2])
        if stat.st_size >= 1e8:  # a smaller file takes no time that is noticed
            say(f"model: hashing {file.name} ({stat.st_size / 1e9:.1f} GB), once")
        with file.open("rb") as fh:
            digest = hashlib.file_digest(fh, "sha256").hexdigest()
        cache[str(file)] = [stat.st_size, stat.st_mtime_ns, digest]
        return digest

    try:
        files = _files(path)
        digests = [of(file) for file in files]
    except OSError as exc:
        raise ExternalToolError(f"the model file cannot be read: {exc}") from exc
    if not files:
        raise ExternalToolError(f"{path} holds no model file")
    cache_file.parent.mkdir(parents=True, exist_ok=True)
    write_atomic(cache_file, json.dumps(cache).encode("utf-8"))
    if files == [path]:
        return digests[0]
    manifest = "".join(
        f"{digest}  {file.name}\n" for digest, file in zip(digests, files, strict=True)
    )
    return hashlib.sha256(manifest.encode("utf-8")).hexdigest()


def _memory_gb() -> float:
    return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2**30


def _check(model: Known, key: str, length: int, endpoint: str) -> float:
    """One short request: the tokens per second; a fault if the model does not answer
    or should reason and does not."""
    made = Generator(
        model=key, context_length=length, max_tokens=4096, session_timeout=600.0
    ).filled()
    with tempfile.TemporaryDirectory() as tmp:
        session = Session(
            made,
            Path(tmp) / "check.jsonl",
            system="Answer briefly.",
            endpoint=endpoint,
            say=lambda line: None,
        )
        started = time.monotonic()
        try:
            session("generate", "What is 17 times 23? Give the number.", 1)
        except SessionAborted as exc:
            raise ExternalToolError(f"the model {key} does not answer: {exc}") from exc
        seconds = max(time.monotonic() - started, 1e-6)
    record = session.records[0]
    if model.reasons and not record["reasoning_tokens"]:
        raise ExternalToolError(
            f"the model {key} did not reason. Switch reasoning on for it in LM Studio: "
            "without it, it rebuilt 6 of 30 modules in place of 26 of 30."
        )
    return round(int(record["completion_tokens"]) / seconds, 1)  # type: ignore[call-overload]


def holds(model: Known) -> bool:
    """Whether this machine has the memory for `model`; nothing is started or asked.

    Examples:
        ```{python}
        from babregen.drivers.lms import DEFAULT_MODEL, KNOWN, holds

        print(holds(KNOWN[DEFAULT_MODEL]))
        ```
    """
    return _memory_gb() >= model.needs_gb


def ready(
    model: Known,
    *,
    agreed: Collection[str] = (),
    say: Callable[[str], None] = print,
) -> Loaded | Question:
    """Find, load, hash and check the model.

    Args:
        model: The model that is wanted, one of `KNOWN`.
        agreed: The keys of the questions that were answered with yes.
        say: What takes the lines about what is done.

    Returns:
        Loaded | Question: The loaded model, or the question that has to be answered
            first. The hash is that of the model file; for a model in a folder or in
            several parts it is the hash of the manifest of its files.

    Raises:
        ExternalToolError: If ``lms`` is not installed or fails, the server does not
            start, a model file cannot be read, the model does not answer, or a model
            that should reason does not.
        ConfigurationError: If the machine has too little memory for every known model.

    Examples:
        ```{python}
        import os
        from tempfile import TemporaryDirectory
        from unittest.mock import patch

        from babregen._tools import ExternalToolError
        from babregen.drivers.lms import DEFAULT_MODEL, KNOWN, ready

        # a home directory and a PATH without LM Studio: nothing is asked or loaded
        with TemporaryDirectory() as tmp, patch.dict(os.environ, HOME=tmp, PATH=tmp):
            try:
                ready(KNOWN[DEFAULT_MODEL])
            except ExternalToolError as exc:
                print(str(exc).split(";")[0])
        ```
    """
    lms = _find_lms()
    endpoint = _server(lms)
    memory = _memory_gb()
    if memory < model.needs_gb:
        small = KNOWN[_SMALL]
        if memory < small.needs_gb:
            raise ConfigurationError(
                f"this machine has {memory:.0f} GB of memory; {small.name}, the "
                f"smallest model that the tool knows, needs {small.needs_gb} GB"
            )
        if "small" not in agreed:
            return Question(
                "small",
                f"This machine has {memory:.0f} GB of memory; {model.name} needs "
                f"{model.needs_gb} GB. {small.name} is weaker: in the study behind "
                "this tool it rebuilt 10 of 34 runs, and no run of the units "
                "parameters, linalg and update.",
                (f"use {small.name}", "stop"),
            )
        model = small
    found = _on_disk(lms, model)
    if found is None:
        if "download" not in agreed:
            return Question(
                "download",
                f"The model {model.name} is not on this machine.",
                (f"download it ({model.size_gb} GB)", "stop"),
            )
        _call(
            lms, "get", model.prefix + model.variant, "--yes", timeout=None, show=True
        )
        found = _on_disk(lms, model)
        if found is None:
            raise ExternalToolError(f"{model.name} is not there after the download")
    entry, path = found
    key = str(entry["modelKey"])
    loaded = [m for m in _listed(endpoint) if m.get("state") == "loaded"]
    length = next(
        (
            int(m.get("loaded_context_length") or 0)
            for m in loaded
            if m.get("id") == key
            and model.variant.lstrip("@") in str(m.get("quantization", "")).lower()
        ),
        0,
    )
    if length < CONTEXT_LENGTH:
        sizes = {
            str(e.get("modelKey")): int(e.get("sizeBytes") or 0)
            for e in _json(lms, "ls")  # type: ignore[attr-defined]
        }
        others = [str(m["id"]) for m in loaded if m.get("id") != key]
        again = [key] * (len(others) < len(loaded))  # loaded with a shorter context
        taken = sum(sizes.get(other, 0) for other in others)
        room = memory * 2**30 * _SHARE - int(entry.get("sizeBytes") or 0)
        if taken <= room:
            others = []  # they fit beside the model and stay
        elif "unload" not in agreed:
            return Question(
                "unload",
                f"Loaded now: {', '.join(others)}. There is no room for "
                f"{model.name} beside it.",
                ("unload it and go on", "stop"),
            )
        for other in others + again:  # the model itself goes without a question
            say(f"model: unloading {other}")
            _call(lms, "unload", other)
        say(f"model: loading {key}{model.variant}")
        _call(
            lms,
            "load",
            key,
            "--context-length",
            str(CONTEXT_LENGTH),
            "--parallel",
            "1",
            "--identifier",
            key,
            "--yes",
            timeout=1800,
        )
        length = CONTEXT_LENGTH
    digest = _weights_hash(_downloads() / path, say)
    speed = _check(model, key, length, endpoint)
    say(f"model: {key}{model.variant} is ready, {speed} tokens per second")
    return Loaded(model, key, key + model.variant, digest, length, endpoint, speed)
