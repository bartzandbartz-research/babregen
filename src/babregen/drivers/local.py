# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Regeneration with a local model in short sessions (``babregen run``).

A deterministic driver splits the work into fresh model sessions. Each session
receives only the context of its step, has its own output and time budget, and leaves
its result in a file; no conversation history is carried from one session to the next.

0. Setup (no model). The run is refused, before any session, for a dirty working tree
   (`babregen.judge.base_commit`), a ``--out`` that is not empty, an endpoint that is
   not plainly local, does not answer or does not list ``--model``, a missing ``lsof``
   or ``git``, an ``--allow`` file that is not in the base commit, a ``--protocol`` that
   is not an active decision record, an option that cannot work, a scoring interpreter
   that cannot be probed, and evaluations or dependents that do not pass on the original
   module (the positive control, recorded as ``[control]``). The unit's regeneration
   bundle is built from the base commit (`babregen.judge.base_inputs`) and written to
   ``bundle.md``.
1. Generate: prompt + bundle + allowed files -> the whole module in one code block.
2. Score (no model): the module is copied into a fresh scratch git worktree of the base
   commit in which the original was deleted (`babregen.judge`), and judged by the
   unit's evaluations. Every attempt has a worktree of its own, so nothing a failed
   attempt writes reaches the next.
3. Repair (at most ``--attempts - 1`` times): bundle + last module + a summary of the
   failures -> a corrected module. The summary holds the counts and, for each failing
   durable evaluation, its test id and the line of its assertion or exception, whole
   entries up to `FAILURE_CHARS` characters, and how many were left out; without such a
   list (a timeout, a conftest that does not import) it holds the tail of the output. A
   module that does not compile is not scored: it is named (``syntax_error``) and the
   repair shows it with the error. A reply without a complete fenced module, one that
   hits the output token limit and one with a lone surrogate use up their attempt
   without being scored; the next attempt is a repair with the notice in place of the
   failures. A reply that ends with a fence of another length than its opening fence
   (four backticks opened, three closed) holds a complete module: it is read, and the
   attempt records both lengths as ``fence_lengths``. A reply to a repair that returns
   the module of its prompt unchanged is not scored either (``unchanged``); the next
   attempt is a fresh generation. Every attempt of one of these classes has
   ``wrote_module = false`` and a ``candidate_class``. The session of attempt n uses the
   seed plus n minus 1.
4. Judge: the unit tests and the dependents inside the repository (declared ``code``
   consumers imported, the original's docstring examples run) judge the final module
   once, each in a fresh worktree; `babregen.judge.accept` decides, and ``run.toml``
   records the verdict. The final module is the one of the first attempt whose
   evaluations pass, else of the last attempt that wrote a module.

A failure of the harness, the network or the scoring environment is never recorded as a
failure of the model: ``run.toml`` is written with ``status = "aborted"``, an
``abort_reason`` and an ``abort_class`` (``network``, ``timeout``, ``http_<code>``,
``bad_json``, ``context``, ``model_mismatch``, ``egress``, ``internal`` or
``interrupted``) and the exit code is 2; after Ctrl-C (or any other exit) it is raised
again. An aborted run is repeated, and its directory stays.

The model is asked through `babregen.drivers.chat`: the server applies the chat template
of the model file and decides how the model reasons. The model is offered no tools: it
sees only what the driver puts into the messages, so the generator is memoryless by
construction, independent of a harness refusing file access. The remote endpoints of the
driver's own sockets are sampled with `lsof` every 0.25 s and recorded; that is a record
and not a proof (only this process, only at the sampling instants, and the loopback
address of the server is always among them), and a run that reached an address that is
not loopback is aborted. The command refuses to run where ``lsof`` is missing.

The run directory is ``regen/runs/<date>-<unit>-<model>-seed<seed>[-<host>][-r<k>]/``
(``--out`` changes it; ``-<host>`` is the ``--host`` label, ``-r<k>`` the first free
repeat, claimed with ``mkdir``, so two drivers never share a directory); it holds
``run.toml`` (the keys of `babregen.judge.RUN_KEYS`: base commit, tool versions,
model and its hash, the bundle, every session with the hash of its messages, the
attempts and the scores), ``sessions.jsonl`` (every request and reply), ``bundle.md``,
one ``<module>-N.py`` and ``evaluations-N.txt`` per attempt that wrote a module,
``unit_tests.txt`` and ``dependents.txt``. This command is non-deterministic and never
belongs in ``make guard``; what it archives can be judged again with ``babregen score``.

Usage::

    babregen run core.calc --protocol <decision id> \\
        --allow src/samplepkg/core/helpers.py
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import ipaddress
import os
import re
import socket
import subprocess
import tempfile
import threading
import traceback
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

import babregen._git as _git  # noqa: PLR0402 - the check reads "from babregen import" as the root package
from babregen import __version__
from babregen._pytest_runner import SUMMARY
from babregen._tools import (
    ENDPOINT,
    ConfigurationError,
    require_executable,
)
from babregen.context import BEFORE, BUNDLES
from babregen.drivers.chat import (
    Session,
    SessionAborted,
    local_address,
    probe_endpoint,
)
from babregen.events import EVENTS_FILE, recording, span, step
from babregen.judge import (
    RULE,
    BaseInputs,
    Tally,
    accept,
    attempt_counts,
    base_commit,
    base_inputs,
    control_table,
    evaluate,
    final_table,
    resolve_python,
    run_dependents,
    score,
    scratch_worktree,
    sha256,
    tool_table,
    tool_versions,
    utc_now,
    write_run_toml,
)
from babregen.spec import RegenSpec, Unit
from babregen.studyplan import Generator

__all__ = [
    "FAILURE_CHARS",
    "Egress",
    "code_block",
    "read_allowed",
    "rebuild",
]

FAILURE_CHARS = 12000
"""The upper bound, in characters, of the failure summary that a repair prompt shows."""

SYSTEM = """\
You are the generator in a "regenerative software" experiment. You write Python code
from a regeneration bundle, without seeing any existing implementation of it. You have
no tools and no files: everything you may use is in this message."""

GENERATE = """\
Write the module {target} from the regeneration bundle below.

Follow the task that the bundle states before its first section, and follow every
convention of its section Architecture. The durable evaluations will be run on your
module afterwards.

Answer with the complete module in one code block and nothing else. Open with
````python and close with four backticks on their own line.

<bundle file="bundle.md">
{bundle}
</bundle>
{allowed}"""

REPAIR = """\
The module {target} below was written from the regeneration bundle below, but it did
not pass. The failures list each failing durable evaluation with its test id and the
line of its assertion or exception, or the error that kept the module from being
compiled or evaluated. Write the corrected module. If a test contradicts the
bundle, follow the bundle and add a comment
``# BUNDLE-CONFLICT: <reason>`` at that place.

If the previous response was truncated, return the entire module within the output budget.
Answer with the complete corrected module in one code block and nothing else. Open with
````python and close with four backticks on their own line.

<failures>
{failures}
</failures>

<module file="{target}">
{module}
</module>

<bundle file="bundle.md">
{bundle}
</bundle>
{allowed}"""


def code_block(text: str) -> str | None:
    """The module in `text` between its outer fences of at least three backticks.

    The opening fence starts in the first column. The closing fence is the last line
    that matches its length; it can be indented when it has exactly four backticks, and
    all other closing fences start in the first column. A reply without such a line
    still has a module if it ends with a fence of another length: its last line that
    is not blank consists of at least three backticks and starts in the first column.
    A generator that is asked for four backticks and closes with three is read this
    way. A reply that ends with anything else has no module.

    Args:
        text: The model's answer.

    Returns:
        str | None: The module source, or None if the block is not closed.

    Examples:
        ```{python}
        from babregen.drivers.local import code_block

        answer = "Here:\\n```python\\nX = 1\\n```\\n"
        print(repr(code_block(answer)))
        print(repr(code_block("````python\\nX = 1\\n```\\n")))
        print(code_block("no fence"))
        ```
    """
    block = _block(text)
    return None if block is None else block[0]


def _block(text: str) -> tuple[str, int, int] | None:
    """The module of `code_block` with the backticks of its opening and closing fence."""
    # Only "\n" ends a line: str.splitlines would also split a module at \x0b, \x0c,
    # \x85, U+2028 and U+2029, which Python source may contain.
    lines = text.replace("\r\n", "\n").split("\n")
    opening = re.compile(r"(`{3,})(?:(?:python|py)(?:[ \t]+[^`]*)?)?[ \t]*")
    for start, line in enumerate(lines):
        match = opening.fullmatch(line)
        if match:
            fence = match[1]
            break
    else:
        return None
    trim_fence = str.strip if len(fence) == 4 else str.rstrip
    end = next(
        (i for i in range(len(lines) - 1, start, -1) if trim_fence(lines[i]) == fence),
        None,
    )
    closing = fence
    if end is None:
        # No line closes the block with the length of its opening. A reply that ends
        # with a fence of another length is read up to that line; a fence line further
        # up could be one of a docstring in a module that was never closed.
        last = next(
            (i for i in range(len(lines) - 1, start, -1) if lines[i].strip()), None
        )
        if last is None or not re.fullmatch(r"`{3,}", lines[last].rstrip()):
            return None
        end, closing = last, lines[last].rstrip()
    module = "\n".join(lines[start + 1 : end]).rstrip() + "\n"
    return module, len(fence), len(closing)


def _is_loopback(remote: str) -> bool:
    """Whether the ``host:port`` that lsof shows is a loopback address."""
    try:
        return ipaddress.ip_address(remote.rpartition(":")[0].strip("[]")).is_loopback
    except ValueError:  # a name, not an address
        return False


class Egress(threading.Thread):
    """Samples the remote endpoints of this process's internet sockets with lsof.

    This is a record, not a proof: ``lsof`` is asked about the sockets of this process
    only, every `period` seconds, so a connection that opens and closes in between is
    missed, and a server on loopback may itself contact anything. The remotes always
    include the loopback address of the model server.

    Attributes:
        period (float): Seconds between samples.
        remotes (set[str]): Every remote ``host:port`` seen so far.
        samples (int): Number of samples taken.
        stop (threading.Event): Set to end the sampling.

    Examples:
        ```{python}
        from babregen.drivers.local import Egress

        egress = Egress(period=0.5)
        print(egress.period, egress.samples, sorted(egress.remotes), egress.non_loopback)
        ```
    """

    def __init__(self, period: float = 0.25) -> None:
        """Prepare the sampler; call ``start()`` to begin.

        Args:
            period: Seconds between samples. Defaults to 0.25.
        """
        super().__init__(daemon=True)
        self.period = period
        self.remotes: set[str] = set()
        self.samples = 0
        self.stop = threading.Event()

    @property
    def non_loopback(self) -> list[str]:
        """The remotes seen that are not a loopback address, sorted."""
        return sorted(r for r in self.remotes if not _is_loopback(r))

    def run(self) -> None:
        """Sample until `stop` is set."""
        cmd = ["lsof", "-nP", "-a", "-i", "-p", str(os.getpid())]
        while not self.stop.wait(self.period):
            try:
                out = subprocess.run(
                    cmd, capture_output=True, text=True, check=False, timeout=5
                ).stdout
            except subprocess.TimeoutExpired:  # no sample: a stuck lsof cannot hang us
                continue
            self.samples += 1
            for line in out.splitlines()[1:]:
                name = line.split()[8] if len(line.split()) > 8 else ""
                if "->" in name:
                    self.remotes.add(name.split("->")[1])


def read_allowed(
    root: Path, commit: str, allow: Sequence[str]
) -> list[tuple[str, str, str]]:
    """The ``--allow`` files as the base commit has them.

    Args:
        root: Repository root.
        commit: The base commit; the working tree is not read.
        allow: Repository-relative file names the generator may see.

    Returns:
        list[tuple[str, str, str]]: ``(name as given, text, SHA-256 of the bytes)``.

    Raises:
        ConfigurationError: If a file lies outside `root`, is not a UTF-8 file of
            `commit` (untracked and ignored files are not), or is a directory.

    Examples:
        ```{python}
        import subprocess
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen._tools import ConfigurationError
        from babregen.drivers.local import read_allowed

        def git(root, *args):
            subprocess.run(
                ["git", "-c", "user.name=t", "-c", "user.email=t@example.org", *args],
                cwd=root, check=True, capture_output=True,
            )

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a.py").write_text("X = 1\\n")
            git(root, "init", "-q")
            git(root, "add", ".")
            git(root, "commit", "-q", "-m", "init")
            print([(name, text) for name, text, _ in read_allowed(root, "HEAD", ["a.py"])])
            try:
                read_allowed(root, "HEAD", ["../escape.py"])
            except ConfigurationError:
                print("refused")
        ```
    """
    resolved = root.resolve()
    found = []
    for rel in allow:
        path = (resolved / rel).resolve()
        if not path.is_relative_to(resolved):
            raise ConfigurationError(
                f"--allow {rel}: outside the repository {resolved}"
            )
        raw = _git.blob(root, commit, path.relative_to(resolved).as_posix())
        if raw is None:
            raise ConfigurationError(
                f"--allow {rel}: not in the base commit {commit[:12]}"
            )
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ConfigurationError(f"--allow {rel}: not a UTF-8 text file") from exc
        found.append((rel, text, hashlib.sha256(raw).hexdigest()))
    return found


def _run_directory(
    root: Path,
    out: Path | None,
    unit: Unit,
    model: str,
    seed: int,
    host: str,
    started: str,
) -> Path:
    """Claim the run directory: `out`, else a name below ``regen/runs`` of the root.

    The directory is created here, where its name is chosen, so that two drivers
    started with the same options end in two directories. The default name is
    ``<date>-<unit stem>-<model>-seed<seed>``, followed by ``-<host>`` if a host label
    was given and, when that directory exists, by ``-r2``, ``-r3`` and so on: the first
    that `Path.mkdir` creates. The date is the UTC day of the start. In `model` and
    `host`, every character outside ``[A-Za-z0-9._-]`` becomes ``-``.

    Raises:
        ConfigurationError: If `out` exists and is not empty.
    """
    if out is not None:
        out = out.resolve()
        try:
            out.mkdir(parents=True)
        except FileExistsError:
            if not out.is_dir() or any(out.iterdir()):
                raise ConfigurationError(
                    f"the run directory {out} exists and is not empty; a run never "
                    "overwrites an earlier one (choose another --out or remove it)"
                ) from None
        return out
    model = re.sub(r"[^A-Za-z0-9._-]", "-", model)
    host = re.sub(r"[^A-Za-z0-9._-]", "-", host)
    name = f"{started[:10]}-{unit.source.stem}-{model}-seed{seed}"
    name += f"-{host}" if host else ""
    repeat = 1
    while True:
        made = root / "regen" / "runs" / (name if repeat == 1 else f"{name}-r{repeat}")
        try:
            made.mkdir(parents=True)
        except FileExistsError:
            repeat += 1
        else:
            return made


def _control(
    root: Path, base: str, at_base: BaseInputs, python: Path, timeout: float
) -> tuple[Tally, Tally]:
    """Judge the original module at the base like a candidate, before any session.

    A built-in positive control: the original is what the evaluations and the
    dependents were written for, so `babregen.judge.accept` must accept it. If it does
    not, the scoring environment (the interpreter, pytest, a missing package, a time
    limit that is too short) is broken, and every verdict of the run would be a verdict
    about the machine.

    Returns:
        tuple[Tally, Tally]: The tallies of the evaluations and of the dependents.

    Raises:
        ConfigurationError: If the original is not accepted, with the end of the output
            of the evaluations or of the dependents.
    """
    unit, source_dir = at_base.unit, at_base.source_dir
    module = Path(unit.path)
    with tempfile.TemporaryDirectory(prefix="babregen-control-") as directory:
        original = Path(directory) / module.name
        original.write_bytes(at_base.original.encode("utf-8"))
        with scratch_worktree(root, base, module, original) as worktree:
            e_tally, e_out = evaluate(
                worktree,
                unit.evaluations,
                python,
                source_dir,
                timeout,
                requires=unit.requires,
            )
        with scratch_worktree(root, base, module, original) as worktree:
            d_tally, d_out = run_dependents(
                worktree, unit, python, at_base.original, source_dir, timeout
            )
    if not accept(e_tally, d_tally):
        raise ConfigurationError(
            f"the original module {module} does not pass at the base commit "
            f"{base[:12]} (evaluations: {e_tally.passed} passed, {e_tally.failed} "
            f"failed, {e_tally.errors} errors, {e_tally.skipped} skipped; dependents: "
            f"{d_tally.passed} passed, "
            f"{d_tally.failed} failed): the scoring environment is not sound. "
            f"Output:\n{(d_out if accept(e_tally, Tally(0, 0, 0)) else e_out)[-1500:]}"
        )
    return e_tally, d_tally


def _finish(
    out: Path,
    record: dict[str, object],
    session: Session,
    attempts: list[dict[str, object]],
    egress: Egress,
    status: int,
    say: Callable[[str], None],
) -> int:
    """Stop the egress sampler, write ``run.toml`` and say it.

    A run whose driver reached an address that is not loopback is aborted: its claim
    that nothing left the machine is gone.
    """
    egress.stop.set()
    egress.join()
    if egress.non_loopback and record["status"] == "completed":
        status = _abort(
            record,
            "egress",
            "the sockets of the driver reached " + ", ".join(egress.non_loopback),
            say,
        )
    record["finished"] = utc_now()
    record["egress"] = {
        "lsof_period_s": egress.period,
        "lsof_samples": egress.samples,
        "remotes": sorted(egress.remotes),
    }
    if session.records:
        record["session"] = session.records
    if attempts:
        record["attempt"] = attempts
    text = write_run_toml(out, record)
    say(text)
    say(f"run directory: {out}")
    return status


def _abort(
    record: dict[str, object], kind: str, reason: str, say: Callable[[str], None]
) -> int:
    """Turn `record` into the record of an aborted run; the exit code, 2.

    An aborted run has no verdict. The reason is kept printable: it can quote a reply
    that is not valid Unicode.
    """
    record["status"] = "aborted"
    record["abort_reason"] = reason.encode("utf-8", "replace").decode("utf-8")
    record["abort_class"] = kind
    for key in ("accepted", "rule", "final"):
        record.pop(key, None)
    say(f"babregen: the run is aborted: {record['abort_reason']}")
    return 2


def _failures(output: str, tally: Tally, limit: int) -> str:
    """The ``<failures>`` block of a repair prompt, of at most `limit` characters.

    The counts, then the entries that the runner listed after `SUMMARY` (whole
    entries, in its order, as many as fit) and how many were left out. Without such a
    section (a timeout, a usage error, a conftest that does not import) the counts are
    followed by the tail of `output`.
    """
    head = (
        f"Evaluations: {tally.passed} passed, {tally.failed} failed, "
        f"{tally.errors} errors"
        # said only when there is one: the prompt of a run without skips keeps its bytes
        + (f", {tally.skipped} skipped." if tally.skipped else ".")
    )
    opening = SUMMARY + "\n"
    if not (output.startswith(opening) or "\n" + opening in output):
        return (head + "\n" + output[-max(limit - len(head) - 1, 0) :])[:limit]
    # The last section: the output of a test may quote the line itself.
    section = ("\n" + output).rsplit("\n" + opening, 1)[1]
    entries: list[str] = []
    for line in section.splitlines():
        if line.startswith(("FAILED ", "ERROR ")):
            entries.append(line)
        elif entries:
            entries[-1] += "\n" + line

    def render(kept: int) -> str:
        text = "\n".join([head, *entries[:kept]])
        left = len(entries) - kept
        if left:
            text += f"\n{left} more failing evaluations are not shown."
        return text

    kept = len(entries)
    while kept and len(render(kept)) > limit:
        kept -= 1
    return render(kept)[:limit]


_COMPILE = (
    "import sys, traceback\n"
    "try:\n    compile(sys.stdin.buffer.read(), sys.argv[1], 'exec')\n"
    "except (SyntaxError, RecursionError, MemoryError, ValueError) as exc:\n"
    "    sys.stdout.write(''.join(traceback.format_exception_only(type(exc), exc)))\n"
)


def _compile_error(python: Path, code: str, path: str, timeout: float) -> str:
    """Why `code` does not compile, or ``""`` if it does.

    The scoring interpreter compiles the module in isolated mode and does not run it.
    The text is that of the exception (a ``SyntaxError``, or a ``RecursionError`` or
    ``MemoryError`` of the compiler), ``timeout after S s`` if compiling takes longer
    than `timeout`, or the exit status if the compiler process dies.

    Raises:
        RuntimeError: If the interpreter cannot be started.
    """
    try:
        proc = subprocess.run(
            [str(python), "-I", "-c", _COMPILE, path],
            input=code.encode("utf-8"),
            capture_output=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return f"timeout after {timeout:g} s\n"
    except OSError as exc:
        raise RuntimeError(f"the scoring interpreter could not be started: {exc}")
    if proc.returncode:
        return f"the compiler process ended with status {proc.returncode}\n"
    return proc.stdout.decode(errors="replace")


def _syntax_message(error: str) -> str:
    """``candidate_error`` for the ``SyntaxError`` text `error`."""
    lines = error.rstrip().splitlines()
    found = re.search(r"line (\d+)", error)
    where = f", line {found[1]}" if found else ""
    return f"The module does not compile ({lines[-1]}{where}); it was not evaluated."


def _candidate(
    text: str, truncated: bool, shown: str | None
) -> tuple[str | None, str, str]:
    """The module in a reply, or the class of the reply and why it was not evaluated.

    `shown` is the module a repair prompt showed, ``None`` for a generation. A reply
    that returns it byte for byte is ``"unchanged"`` and has no text here: only the
    driver knows which attempt it repeats.
    """
    if truncated:
        return (
            None,
            "truncated",
            (
                "Model response was truncated at the output token limit "
                "(finish_reason=length); this response was not evaluated."
            ),
        )
    code = code_block(text)
    if code is None:
        return (
            None,
            "no_module",
            (
                "Model response did not contain a complete fenced Python "
                "module; this response was not evaluated."
            ),
        )
    try:
        code.encode("utf-8")
    except UnicodeEncodeError:
        return (
            None,
            "surrogate",
            (
                "Model response contained characters that are not valid Unicode "
                "(a lone surrogate); this response was not evaluated."
            ),
        )
    if code == shown:
        return None, "unchanged", ""
    return code, "", ""


def _regenerate(
    root: Path,
    base: str,
    at_base: BaseInputs,
    allowed: str,
    out: Path,
    python: Path,
    seed: int,
    tries: int,
    session: Session,
    record: dict[str, object],
    attempts: list[dict[str, object]],
) -> int:
    """Generate, score and repair up to `tries` times, then judge the final module."""
    unit, bundle = at_base.unit, at_base.bundle
    module = Path(unit.path)
    target = module.name
    source_dir = at_base.source_dir
    timeout = session.generator.score_timeout
    final: Path | None = None
    final_n = 0
    final_tally = Tally(0, 0, 0)
    kind, failures, shown, shown_n = "generate", "", "", 0
    for n in range(1, tries + 1):
        step("attempt", n=n, kind=kind)
        if kind == "generate":
            prompt = GENERATE.format(target=target, bundle=bundle, allowed=allowed)
        else:
            prompt = REPAIR.format(
                target=target,
                failures=failures,
                module=shown,
                bundle=bundle,
                allowed=allowed,
            )
        text = session(kind, prompt, seed + n - 1)
        answered = len(session.records)
        code, klass, why = _candidate(
            text,
            session.records[-1]["finish_reason"] == "length",
            shown if kind == "repair" else None,
        )
        if code is not None:
            syntax = _compile_error(python, code, unit.path, timeout)
            if syntax:  # the next repair shows the module and the error
                klass, why = "syntax_error", _syntax_message(syntax)
                shown, shown_n, failures, code = code, n, syntax, None
        if klass == "unchanged":
            digest = hashlib.sha256(shown.encode("utf-8")).hexdigest()
            of = f"attempt {shown_n}" if shown_n else "the empty module"
            why = (
                f"Model response returned the module of {of} (sha256 {digest}) "
                "unchanged; this response was not evaluated."
            )
        attempt: dict[str, object] = {
            "n": n,
            "session": answered,
            "wrote_module": code is not None,
        }
        if klass != "truncated":  # a truncated reply is not read
            block = _block(text)
            if block is not None and block[1] != block[2]:
                attempt["fence_lengths"] = [block[1], block[2]]
        if code is None:
            attempt |= {"candidate_class": klass, "candidate_error": why}
        else:
            candidate = out / f"{module.stem}-{n}.py"
            candidate.write_text(code, encoding="utf-8")
            final, final_n = candidate, n
            with scratch_worktree(root, base, module, candidate) as worktree:
                final_tally, e_out = evaluate(
                    worktree,
                    unit.evaluations,
                    python,
                    source_dir,
                    timeout,
                    requires=unit.requires,
                )
            attempt |= {"sha256": sha256(candidate), **attempt_counts(final_tally)}
            (out / f"evaluations-{n}.txt").write_text(e_out, encoding="utf-8")
            failures = _failures(e_out, final_tally, FAILURE_CHARS)
            shown, shown_n = code, n
        # An attempt is recorded when it is complete, so an interrupt leaves none half.
        attempts.append(attempt)
        # The evaluations alone pass: no dependent has run yet, so none failed.
        if code is not None and accept(final_tally, Tally(0, 0, 0)):
            break
        if klass == "unchanged":
            kind, failures, shown, shown_n = "generate", "", "", 0
        else:
            kind = "repair"
            if klass not in ("", "syntax_error"):
                failures = why

    accepted = False
    if final is not None:
        step("unit_tests")
        with scratch_worktree(root, base, module, final) as worktree:
            u_tally, u_out = evaluate(
                worktree,
                unit.unit_tests,
                python,
                source_dir,
                timeout,
                requires=unit.requires,
            )
        (out / "unit_tests.txt").write_text(u_out, encoding="utf-8")
        counted = step("dependents")
        with scratch_worktree(root, base, module, final) as worktree:
            d_tally, d_out = run_dependents(
                worktree, unit, python, at_base.original, source_dir, timeout
            )
        (out / "dependents.txt").write_text(d_out, encoding="utf-8")
        counted |= {"passed": d_tally.passed, "failed": d_tally.failed}
        record["final"] = final_table(final_n, sha256(final), u_tally, d_tally)
        accepted = accept(final_tally, d_tally)
    record["accepted"] = accepted
    record["rule"] = RULE
    step("verdict", accepted=accepted, attempt=final_n)
    return 0 if accepted else 1


def _judge_now(
    spec: RegenSpec,
    unit: Unit,
    out: Path,
    head: str,
    python: Path,
    made: Generator,
    record: dict[str, object],
    attempts: Sequence[Mapping[str, object]],
) -> int:
    """Score the accepted final module of a run from an earlier commit against `head`:
    both arms of a follow-up study are measured by the same evaluations. The verdict
    goes into ``record["judged"]``; 0 if accepted, else 1."""
    number = next(a["n"] for a in reversed(attempts) if a["wrote_module"])
    with contextlib.redirect_stdout(io.StringIO()):
        code = score(
            spec,
            unit,
            out / f"{Path(unit.path).stem}-{number}.py",
            base=head,
            python=python,
            timeout=made.score_timeout,
            out=out / "judged",
        )
    record["judged"] = {"commit": head, "accepted": code == 0}
    return code


def _require_options(
    generator: Generator, endpoint: str, attempts: int, bundle: str
) -> None:
    """Refuse what is wrong or missing before anything is looked at. The values that
    `Generator` holds are valid already."""
    local_address(endpoint)
    if not generator.model:
        raise ConfigurationError("no model is named")
    if not generator.model_sha256:
        raise ConfigurationError("the hash of the model is not named")
    if generator.context_length is None:
        raise ConfigurationError("the context length of the model is not named")
    if attempts < 1:
        raise ConfigurationError("--attempts must be at least 1")
    if bundle not in (*BUNDLES, BEFORE):
        raise ConfigurationError(
            f"the bundle is one of: {', '.join((*BUNDLES, BEFORE))}"
        )


def _allowed_block(allowed_texts: Sequence[tuple[str, str, str]]) -> str:
    """The ``--allow`` files as the prompts show them."""
    return "".join(
        f'\n<file name="{Path(rel).name}" note="a copy of {rel}, read only">\n'
        f"{text}\n</file>\n"
        for rel, text, _ in allowed_texts
    )


def rebuild(
    spec: RegenSpec,
    unit: Unit,
    generator: Generator,
    *,
    seed: int,
    protocol: str,
    bundle: str = "full",
    attempts: int = 3,
    endpoint: str = ENDPOINT,
    allow: Sequence[str] = (),
    host: str = "",
    out: Path | None = None,
    python: Path | None = None,
    say: Callable[[str], None] = print,
    base: str = "",
) -> int:
    """Regenerate one unit with a local model in short sessions and score the result.

    Args:
        spec: The loaded spec; its root is the repository.
        unit: The unit to regenerate.
        generator: The model, its hash and the context length it is loaded with. A
            setting that is left out has its default (`Generator.filled`).
        seed: The seed of the first session; the session of attempt n uses seed + n - 1.
        protocol: The id of the active decision record that fixes the protocol.
        bundle: The bundle that is sent, one of `babregen.context.BUNDLES`, or
            `babregen.context.BEFORE` with `base`.
        attempts: The most attempts: the first one and its repairs.
        endpoint: Base URL of the model server, a local address.
        allow: Repository files the generator may see.
        host: A label of this machine, added to the default run directory name. The
            record names it, else the short host name.
        out: The run directory, which must not exist or be empty.
        python: The interpreter that scores candidates.
        say: What takes the lines about the run.
        base: The commit whose records and module are used; ``HEAD`` of a clean working
            tree if empty. A `bundle` ``before`` needs it: its evaluations
            score the attempts and the repairs, and a final module that they accept is
            scored once more against ``HEAD``; that verdict is in the table ``judged`` of
            the record and is what the call returns.

    Returns:
        int: 0 if `babregen.judge.accept` accepts the final module, 1 if not, 2 if the
            run was aborted (``run.toml`` is written with ``status = "aborted"`` and an
            ``abort_class``). An interrupt (Ctrl-C) is raised again once ``run.toml`` is
            written.

    Raises:
        ConfigurationError: If the endpoint is not plainly local or does not list the
            model, a time limit is not positive and finite, the hash of the model or
            another setting is not valid, `protocol` is not an active decision record,
            an allowed file lies outside the repository or is not in the base commit,
            the working tree is dirty, `out` exists and is not empty, or the evaluations
            or the dependents do not pass on the original module.
        ExternalToolError: If ``lsof`` or ``git`` is missing, the endpoint does not
            answer ``GET /v1/models`` or the scoring interpreter cannot be probed.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import load_spec, make_sample_repo
        from babregen._tools import ConfigurationError
        from babregen.drivers.local import rebuild
        from babregen.studyplan import Generator

        with TemporaryDirectory() as tmp:
            spec = load_spec(make_sample_repo(Path(tmp) / "demo"))
            unit = spec.units["samplepkg.core.calc"]
            made = Generator(model="m", model_sha256="0" * 64, context_length=65536)
            try:
                rebuild(spec, unit, made, seed=1, protocol="nope")
            except ConfigurationError as exc:
                print(str(exc).splitlines()[0])
        ```
    """
    # Everything that can be refused is refused here, before the first session.
    made = generator.filled()
    _require_options(made, endpoint, attempts, bundle)
    require_executable("lsof", "the driver samples its own sockets to prove no egress")
    require_executable("git", "the driver scores candidates in a git worktree")
    decision = spec.decisions.get(protocol)
    if decision is None:
        raise ConfigurationError(
            f"--protocol {protocol}: no such decision record in regen/decisions/"
        )
    if decision.status != "active":
        raise ConfigurationError(
            f"--protocol {protocol}: the decision is '{decision.status}', not active"
        )
    root = spec.root
    interpreter = resolve_python(root, python)
    if bundle == BEFORE and not base:
        raise ConfigurationError(f"the bundle {BEFORE} needs a base commit")
    head = base_commit(root) if bundle == BEFORE else ""
    base = _git.commit_of(root, base) if base else base_commit(root)
    allowed_texts = read_allowed(root, base, allow)
    started = utc_now()
    given = out
    out = _run_directory(root, out, unit, made.model, seed, host, started)
    try:
        served = probe_endpoint(endpoint)
        if made.model not in served:
            raise ConfigurationError(
                f"--model {made.model}: the server lists "
                f"{', '.join(served) or 'no model'}"
            )
        at_base = base_inputs(root, base, unit.name, bundle)
        python_version, pytest_version, packages = tool_versions(
            interpreter, at_base.source_dir, made.score_timeout
        )
        # A tool the unit requires and the machine lacks is a refusal, not a run.
        tool = tool_table(
            python_version,
            pytest_version,
            packages,
            made.score_timeout,
            at_base.unit.requires,
        )
        control = _control(root, base, at_base, interpreter, made.score_timeout)
    except BaseException:
        # A refusal leaves nothing behind; nothing is written there yet.
        out.rmdir()
        if given is None:
            with contextlib.suppress(OSError):  # only if it is empty
                out.parent.rmdir()
        raise

    session = Session(
        made, out / "sessions.jsonl", system=SYSTEM, endpoint=endpoint, say=say
    )
    egress = Egress()
    egress.start()
    record: dict[str, object] = {
        "unit": unit.source.stem,
        "protocol": "regeneration",
        "protocol_record": protocol,
        "babregen_version": __version__,
        "host": host or socket.gethostname().split(".")[0],
        "started": started,
        "status": "completed",
        "base": {"commit": base},
        "tool": tool,
        "generator": {
            "model": made.model,
            "model_variant": made.model_variant,
            "model_sha256": made.model_sha256,
            "context_length": made.context_length,
            "endpoint": endpoint + "/v1/chat/completions",
            "harness": f"babregen {__version__} local (standard-library HTTP, no tools)",
            "reasoning": "as the server applies it",
            "max_tokens": made.max_tokens,
            "session_timeout_s": made.session_timeout,
            "temperature": made.temperature,
            "top_p": made.top_p,
            "top_k": made.top_k,
            "seed": seed,
            "attempts": attempts,
            "failure_chars": FAILURE_CHARS,
        },
        "control": control_table(*control),
    }
    done: list[dict[str, object]] = []
    status = 2
    interrupted: BaseException | None = None
    try:
        status = _recorded(
            root,
            base,
            at_base,
            bundle,
            allowed_texts,
            out,
            interpreter,
            seed,
            attempts,
            session,
            record,
            done,
            say,
        )
        if status == 0 and bundle == BEFORE:
            status = _judge_now(spec, unit, out, head, interpreter, made, record, done)
    except SessionAborted as exc:
        status = _abort(record, exc.kind, str(exc), say)
    except Exception as exc:  # noqa: BLE001
        # a bug of the harness: recorded, never mistaken for a verdict of the model
        say(traceback.format_exc())
        status = _abort(record, "internal", f"{type(exc).__name__}: {exc}", say)
    except BaseException as exc:  # noqa: BLE001
        # Ctrl-C or an exit: the run is recorded, then it goes on
        interrupted = exc
        if isinstance(exc, KeyboardInterrupt):
            reason = "KeyboardInterrupt: the run was interrupted"
            _abort(record, "interrupted", reason, say)
        else:
            _abort(record, "internal", f"{type(exc).__name__}: {exc}", say)
    status = _finish(out, record, session, done, egress, status, say)
    if interrupted is not None:
        raise interrupted
    return status


def _recorded(
    root: Path,
    base: str,
    at_base: BaseInputs,
    variant: str,
    allowed_texts: Sequence[tuple[str, str, str]],
    out: Path,
    python: Path,
    seed: int,
    tries: int,
    session: Session,
    record: dict[str, object],
    attempts: list[dict[str, object]],
    say: Callable[[str], None],
) -> int:
    """The regeneration with its events: `_regenerate` inside the step ``run``.

    The events go to ``events.jsonl`` of the run directory. A session that aborts ends
    the steps that are open with the status ``error``, and the exception goes on.
    """
    unit = at_base.unit
    bundle = at_base.bundle.encode("utf-8")
    (out / "bundle.md").write_bytes(bundle)
    allowed = _allowed_block(allowed_texts)
    record["inputs"] = {
        "bundle": variant,
        "bundle_sha256": hashlib.sha256(bundle).hexdigest(),
        "module_sha256": at_base.module_sha256,
        "allowed": [name for name, _, _ in allowed_texts],
        "allowed_sha256": [digest for _, _, digest in allowed_texts],
        "nodes": [node for node, _ in at_base.nodes],
        "nodes_sha256": [digest for _, digest in at_base.nodes],
    }
    with (
        recording(out / EVENTS_FILE) as log,
        span(
            "run",
            unit=unit.name,
            protocol="regeneration",
            model=session.generator.model,
            seed=seed,
        ),
    ):
        status = _regenerate(
            root,
            base,
            at_base,
            allowed,
            out,
            python,
            seed,
            tries,
            session,
            record,
            attempts,
        )
    if log.failed:
        say(f"babregen: {log.failed} events could not be written to {EVENTS_FILE}")
    return status
