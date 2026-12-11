# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Helpers of the step-by-step pages: a throw-away git repository that replays mathregen.

The example package ``mathregen`` is not part of babregen. It lives in the repository
babregen-examples. `examples` returns a checkout of it at the pinned ref `EXAMPLES_REF`
and clones it into the ignored directory ``.examples/`` at the root of the babregen
repository when it is missing. The tracked files of its folder ``mathregen/`` are the
single source. A `Sandbox` copies them, one stage at a time, into a temporary git
repository, and runs the real ``babregen``, ``pytest`` and ``git`` commands there, with
the interpreter of the kernel. Planted faults and deleted modules exist only in the
sandbox, so the checkout stays clean and every render starts from the same state.

The pages step-by-step.qmd, step-by-step-exercises.qmd and walkthrough.qmd import this
module. ``python docs/tutorials/_mathregen_demo.py`` prints the path of the folder
``mathregen/`` (and clones first if needed).
"""

from __future__ import annotations

import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]

EXAMPLES_URL = "https://gitlab.git.nrw/thomas.bartz-beielstein/babregen-examples.git"
# The pinned state of the example: the tag that says which release of babregen the
# examples were checked against (the tag names the commit).
EXAMPLES_REF = "babregen-v0.12.1"
EXAMPLES_ENV = "BABREGEN_EXAMPLES"


def _git_out(cwd: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", *args], cwd=cwd, capture_output=True, text=True, check=False
    )
    if done.returncode:
        raise RuntimeError(f"git {' '.join(args)} failed in {cwd}:\n{done.stderr}")
    return done.stdout.strip()


def examples() -> Path:
    """Return a checkout of babregen-examples.

    If the environment variable ``BABREGEN_EXAMPLES`` is set, it names an existing
    checkout, which is used as it is. Otherwise the repository is cloned once into
    ``.examples/babregen-examples`` at the root of the babregen repository and set to
    `EXAMPLES_REF`.
    """
    given = os.environ.get(EXAMPLES_ENV)
    if given:
        root = Path(given).expanduser().resolve()
        if not (root / "mathregen" / "regen" / "architecture.toml").is_file():
            raise FileNotFoundError(
                f"{EXAMPLES_ENV}={given} is not a checkout of babregen-examples"
            )
        return root
    root = ROOT / ".examples" / "babregen-examples"
    if not (root / ".git").exists():
        root.parent.mkdir(exist_ok=True)
        _git_out(HERE, "clone", "--quiet", EXAMPLES_URL, str(root))
    try:
        pinned = _git_out(
            root, "rev-parse", "--verify", "--quiet", EXAMPLES_REF + "^{commit}"
        )
    except RuntimeError:
        _git_out(root, "fetch", "--quiet", "--tags", "origin")
        try:
            pinned = _git_out(root, "rev-parse", "--verify", EXAMPLES_REF + "^{commit}")
        except RuntimeError as error:
            raise RuntimeError(
                f"the tag {EXAMPLES_REF} does not exist in {EXAMPLES_URL}. Until it is "
                f"pushed, set {EXAMPLES_ENV} to a checkout of babregen-examples that holds "
                "the commit of the tag."
            ) from error
    if _git_out(root, "rev-parse", "HEAD") != pinned:
        _git_out(root, "checkout", "--quiet", "--detach", pinned)
    return root


EXAMPLES = examples()
MATHREGEN = EXAMPLES / "mathregen"
RUNS = MATHREGEN / "regen" / "runs"
SKIP = {".venv", "__pycache__", ".pytest_cache", ".ruff_cache", "uv.lock", "runs"}


class Sandbox:
    """A temporary git repository that is filled from the example ``mathregen/`` in stages."""

    def __init__(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="mathregen-")
        self.root = Path(self._tmp.name).resolve() / "mathregen"
        self.root.mkdir()
        self.last: tuple[int, str] = (0, "")
        self._git("init", "-q")

    # -- files ------------------------------------------------------------------------

    def add(self, *rels: str) -> None:
        """Copy files or directories of the example ``mathregen/`` into the sandbox."""
        for rel in rels:
            source = MATHREGEN / rel
            if not source.exists():
                raise FileNotFoundError(source)
            files = [source] if source.is_file() else sorted(source.rglob("*"))
            for path in files:
                if path.is_file() and not SKIP & set(path.relative_to(MATHREGEN).parts):
                    target = self.root / path.relative_to(MATHREGEN)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(path, target)

    def write(self, rel: str, text: str) -> None:
        """Write a file of the sandbox."""
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def read(self, rel: str) -> str:
        return (self.root / rel).read_text(encoding="utf-8")

    def edit(self, rel: str, old: str, new: str) -> None:
        """Replace `old` by `new` in a file of the sandbox, which must contain it."""
        text = self.read(rel)
        if old not in text:
            raise ValueError(f"{old!r} not in {rel}")
        self.write(rel, text.replace(old, new, 1))

    def append(self, rel: str, text: str) -> None:
        self.write(rel, self.read(rel) + text)

    def show(self, rel: str, start: int = 1, end: int | None = None) -> None:
        """Print a file of the sandbox, or the lines `start` to `end` of it."""
        lines = self.read(rel).splitlines()
        part = lines[start - 1 : end]
        whole = start == 1 and (end is None or end >= len(lines))
        print(
            f"# {rel}"
            + ("" if whole else f", lines {start} to {start + len(part) - 1}")
        )
        print("\n".join(part))

    def tree(self) -> None:
        """Print the files of the sandbox as a sorted list."""
        for path in sorted(self.root.rglob("*")):
            rel = path.relative_to(self.root)
            if path.is_file() and ".git" not in rel.parts and not SKIP & set(rel.parts):
                print(rel)

    # -- commands ---------------------------------------------------------------------

    def _env(self) -> dict[str, str]:
        env = dict(os.environ)
        env["PYTHONPATH"] = str(self.root / "src")
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        env["PYTHONHASHSEED"] = "0"
        env["NO_COLOR"] = "1"
        # Fixed dates make the commit hashes of the sandbox the same in every render.
        env["GIT_AUTHOR_DATE"] = env["GIT_COMMITTER_DATE"] = "2026-11-28T12:00:00+00:00"
        for name in ("FORCE_COLOR", "PY_COLORS", "CLICOLOR_FORCE"):
            env.pop(name, None)
        return env

    def _run(self, argv: list[str], stderr_first: bool = False) -> tuple[int, str]:
        done = subprocess.run(
            argv,
            cwd=self.root,
            env=self._env(),
            capture_output=True,
            text=True,
            check=False,
        )
        parts = (
            (done.stderr, done.stdout) if stderr_first else (done.stdout, done.stderr)
        )
        out = "".join(parts).replace(str(self.root), "<repo>")
        return done.returncode, out.replace(str(self.root.parent), "<tmp>")

    def _git(self, *args: str) -> str:
        code, out = self._run(
            [
                "git",
                "-c",
                "user.name=mathregen",
                "-c",
                "user.email=mathregen@example.org",
                *args,
            ]
        )
        if code:
            raise RuntimeError(out)
        return out

    def _print(self, shown: str, code: int, out: str, head, tail, drop) -> None:
        lines = [x for x in out.splitlines() if not (drop and drop in x)]
        if head is not None and len(lines) > head:
            lines = lines[:head] + [f"... ({len(lines) - head} more lines)"]
        if tail is not None and len(lines) > tail:
            lines = [f"... ({len(lines) - tail} lines before)"] + lines[-tail:]
        print("$", shown)
        if lines:
            print("\n".join(lines))
        print(f"[exit {code}]")

    def babregen(self, *args: str, head=None, tail=None, drop=None) -> None:
        """Run ``babregen`` in the sandbox; print the call, its output and exit code.

        `mutate` writes its progress to standard error while it works and the report to
        standard output at the end, so its progress is printed first. The exit code and
        the whole output stay in ``self.last`` for the assertions of the page.
        """
        code, out = self._run(
            [sys.executable, "-m", "babregen", *args], stderr_first=args[0] == "mutate"
        )
        self.last = (code, out)
        self._print("babregen " + shlex.join(args), code, out, head, tail, drop)

    def run(self, tool: str, *args: str) -> tuple[int, str]:
        """Run ``babregen`` or ``pytest`` in the sandbox; return exit code and output."""
        extra = ["-p", "no:cacheprovider"] if tool == "pytest" else []
        return self._run([sys.executable, "-m", tool, *extra, *args])

    def capture(self, *args: str) -> str:
        """Run ``babregen`` in the sandbox and return its output without printing it."""
        return self._run([sys.executable, "-m", "babregen", *args])[1]

    def pytest(self, *args: str, tail=None) -> None:
        """Run ``pytest`` in the sandbox with ``PYTHONPATH=src``."""
        code, out = self._run(
            [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", *args]
        )
        self._print("pytest " + " ".join(args), code, out, None, tail, None)

    def python(self, rel: str) -> None:
        """Run a script of the sandbox."""
        code, out = self._run([sys.executable, rel])
        self._print(f"python {rel}", code, out, None, None, None)

    def score(self, unit: str, candidate: str) -> dict:
        """Judge ``candidates/<candidate>.py``; print the verdict lines, return run.toml."""
        out = f"../runs/{candidate}"
        self.babregen("score", unit, f"candidates/{candidate}.py", "--out", out, tail=1)
        record = tomllib.loads((self.root / out / "run.toml").read_text())
        attempt, final = record["attempt"][0], record["final"]
        print(f"accepted = {str(record['accepted']).lower()}   (rule {record['rule']})")
        for name, table, keys in [
            ("evaluations", attempt, ("passed", "failed", "errors")),
            ("unit tests ", final, ("passed", "failed", "errors")),
            ("dependents ", final, ("passed", "failed")),
        ]:
            prefix = name.strip().replace(" ", "_")
            print(name, ", ".join(f"{table[f'{prefix}_{k}']} {k}" for k in keys))
        return record

    def commit(self, message: str) -> None:
        """Commit everything in the sandbox and print the one-line log entry."""
        self._git("add", "-A")
        self._git("commit", "-q", "-m", message)
        print("$ git add -A && git commit -m", repr(message))
        print(self._git("log", "--oneline", "-1").strip())

    def reset(self) -> None:
        """Return to the last commit: drop every change and every untracked file."""
        self._git("reset", "-q", "--hard")
        self._git("clean", "-q", "-fd")


class Clone(Sandbox):
    """A temporary clone of the checkout of babregen-examples, with its archived runs.

    ``root`` is the folder ``mathregen/`` of the clone, a subfolder of the repository, as
    in the clone of a reader.
    """

    def __init__(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="babregen-examples-")
        top = Path(self._tmp.name).resolve() / "babregen-examples"
        _git_out(HERE, "clone", "--quiet", str(EXAMPLES), str(top))
        self.root = top / "mathregen"
        self.last = (0, "")


# -- the archived model runs of mathregen/regen/runs ---------------------------------------


def protocol_id() -> str:
    """The id of the active protocol record that archived runs name.

    The archive keeps the runs of an earlier protocol record beside the current ones.
    That record is superseded, so the status of the records tells the two sets apart.
    """
    named = {
        tomllib.loads(p.read_text()).get("protocol_record", "")
        for p in sorted(RUNS.glob("*/run.toml"))
    }
    active = [
        name
        for name in sorted(named)
        if name
        and tomllib.loads(
            (MATHREGEN / "regen" / "decisions" / f"{name}.toml").read_text()
        ).get("status", "active")
        == "active"
    ]
    if len(active) != 1:
        raise RuntimeError(
            f"expected one active protocol record among the runs, found {active}"
        )
    return active[0]


def run_records() -> list[tuple[Path, dict]]:
    """The run directories of the active protocol record with their records, sorted."""
    current = protocol_id()
    return [
        (p.parent, record)
        for p in sorted(RUNS.glob("*/run.toml"))
        if (record := tomllib.loads(p.read_text())).get("protocol_record") == current
    ]


def run_dir(unit: str) -> Path:
    """The directory of the archived `babregen local` run of one unit."""
    found = [
        path
        for path, record in run_records()
        if record.get("unit") == unit and record.get("protocol") == "regeneration"
    ]
    if len(found) != 1:
        raise RuntimeError(
            f"expected one regeneration run of {unit}, found {len(found)}"
        )
    return found[0]


def run_record(unit: str) -> dict:
    return tomllib.loads((run_dir(unit) / "run.toml").read_text())


def show_file(path: Path, start: int = 1, end: int | None = None) -> None:
    """Print a file of the archive with its path relative to ``mathregen/``."""
    lines = path.read_text(encoding="utf-8").splitlines()
    print(f"# {path.relative_to(MATHREGEN)}")
    print("\n".join(lines[start - 1 : end]))


if __name__ == "__main__":
    print(MATHREGEN)
