# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Propose or check the coding of rejected runs with a local model in LM Studio.

    python regen/runs/study/propose_coding.py regen/runs/study/coding/BRIEF.md --model MODEL
    python regen/runs/study/propose_coding.py regen/runs/study/coding/BRIEF-CHECK.md --model MODEL

The brief decides the role: BRIEF.md writes proposals/<run>.toml, BRIEF-CHECK.md writes
proposals/<run>.check.toml. Without a run name every run of coding.toml is taken that has no
such file yet. The script is the agent of the brief. It sends the brief and the files that
the brief allows, with line numbers, to the model. The model names every quotation by file
and line numbers, and the script copies the text of these lines from the file. After each
reply the script runs `babregen coding check` and sends its messages back to the model. A
proposal that does not pass is removed. The script prints no category. Standard library only.
"""

import argparse
import contextlib
import hashlib
import itertools
import json
import subprocess
import sys
import threading
import time
import tomllib
import urllib.request
from pathlib import Path

CATEGORIES = (
    "missing knowledge",
    "ambiguous knowledge",
    "byte-level pinning",
    "generator error",
    "harness error",
)
ROLES = ("score", "records", "rebuild", "evaluation", "gap report")

PROPOSAL_REPLY = """
You cannot open files or run commands. The files that the brief allows follow in the next
message, every line with its number in front (`  12| text`). A script writes the file of the
brief from your reply, copies the text of every quotation from the file, and runs the check.
Reply with one JSON object and nothing else:

{"dominant_cause": "...", "reason": "...", "confidence": "high | medium | low",
 "gap_report": "yes | partly | no", "gap_report_comment": "...",
 "gap_report_lines": [{"line": 12, "last_line": 12}],
 "groups": [{"title": "...", "category": "one of the five categories",
             "tests": ["the node id of every evaluation that this cause fails, as in the score file"],
             "expected": "...", "delivered": "...", "records_searched": "",
             "quotes": [{"role": "score | records | rebuild | evaluation", "file": "...",
                         "line": 120, "last_line": 121}]}]}

A quotation is the lines `line` to `last_line` of `file`, at most six lines. `file` is a name
of the headings below. Leave out the three keys of the gap report if the run has no report.md.
Every failing evaluation belongs to at least one group.
"""

CHECK_REPLY = """
You cannot open files or run commands. The files that the brief allows follow in the next
message, every line with its number in front. Follow the order of the brief: decide first, the
proposal comes in a later message. Reply now with one JSON object and nothing else:
{"dominant_cause": "...", "category": "one of the five categories"}
"""


def numbered(text: str) -> str:
    return "\n".join(
        f"{n:4d}| {line}" for n, line in enumerate(text.splitlines(), start=1)
    )


class Run:
    """One run of coding.toml with the files that the brief allows."""

    def __init__(self, table: dict) -> None:
        self.name, self.path, self.base = (
            table["name"],
            Path(table["path"]),
            table["base"],
        )
        self.record = tomllib.loads(
            (self.path / "run.toml").read_text(encoding="utf-8")
        )
        self.attempt = table.get("final_attempt")
        unit = table["unit"]
        names = [
            "run.toml",
            "bundle.md",
            f"evaluations-{self.attempt}.txt",
            f"{unit}-{self.attempt}.py",
            "dependents.txt",
            "unit_tests.txt",
            "report.md",
        ]
        if self.attempt is None:
            names = ["run.toml", "bundle.md", "sessions.jsonl"]
        self.files = {
            name: (self.path / name).read_text(encoding="utf-8", errors="replace")
            for name in names
            if (self.path / name).is_file()
        }
        evaluation = f"tests/test_regen_eval_{unit}.py"
        shown = subprocess.run(
            ["git", "show", f"{self.base}:./{evaluation}"],
            capture_output=True,
            text=True,
            check=False,
        )
        if shown.returncode == 0:
            self.files[evaluation] = shown.stdout

    def text(self) -> str:
        head = f"The run is `{self.name}`. Its files:\n\n"
        return head + "\n\n".join(
            f"===== {name} =====\n{numbered(body)}" for name, body in self.files.items()
        )

    def quote(self, role: str, spec: dict) -> dict:
        """A quotation of the proposal: the text is copied from the file."""
        name, first = str(spec.get("file", "report.md")), int(spec["line"])
        last = min(int(spec.get("last_line", first)), first + 5)
        if name not in self.files:
            raise ValueError(f"no file {name}; the files are {', '.join(self.files)}")
        lines = self.files[name].splitlines()
        if not 1 <= first <= last <= len(lines):
            raise ValueError(f"{name} has no lines {first} to {last}")
        return {
            "role": role,
            "file": name,
            "line": first,
            "text": "\n".join(lines[first - 1 : last]),
        }


@contextlib.contextmanager
def waiting(label: str):
    """Show on a terminal that a request runs: a turning bar and the seconds so far.

    The line goes to standard error and is erased at the end. Nothing is shown if standard
    error is not a terminal, for example behind a button of the browser interface.
    """
    if not sys.stderr.isatty():
        yield
        return
    done, start = threading.Event(), time.monotonic()

    def turn() -> None:
        for mark in itertools.cycle("|/-\\"):
            sys.stderr.write(f"\r{mark} {label}, {int(time.monotonic() - start)} s ")
            sys.stderr.flush()
            if done.wait(0.25):
                return

    thread = threading.Thread(target=turn, daemon=True)
    thread.start()
    try:
        yield
    finally:
        done.set()
        thread.join()
        sys.stderr.write("\r\033[K")
        sys.stderr.flush()


def ask(endpoint: str, model: str, messages: list[dict], seed: int) -> dict:
    """One request to the chat endpoint of the local server; the JSON object of the reply."""
    body = {
        "model": model,
        "messages": messages,
        "temperature": 0.2,
        "seed": seed,
        "max_tokens": 16384,
        "stream": False,
    }
    request = urllib.request.Request(
        endpoint,
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
    )
    with (
        waiting(f"waiting for {model}"),
        urllib.request.urlopen(request, timeout=3600) as reply,
    ):
        # A reasoning model answers in `content`; its reasoning is not used.
        text = json.load(reply)["choices"][0]["message"]["content"] or ""
    messages.append({"role": "assistant", "content": text})
    try:
        return json.loads(text[text.find("{") : text.rfind("}") + 1])
    except json.JSONDecodeError as error:
        raise ValueError(f"the reply is not one JSON object ({error.msg})") from error


def toml(value: object) -> str:
    return json.dumps(value, ensure_ascii=False)


def proposal(run: Run, reply: dict, label: str) -> str:
    """The text of proposals/<run>.toml from a reply, or ValueError with what is wrong."""
    groups = reply["groups"]
    if not groups:
        raise ValueError("no group")
    for group in groups:
        if group["category"] not in CATEGORIES:
            raise ValueError(
                f"{group['category']!r} is not one of the categories: {', '.join(CATEGORIES)}"
            )
    # The dominant group is the largest; of two equal groups the category that comes first in the list.
    groups = sorted(
        groups, key=lambda g: (-len(set(g["tests"])), CATEGORIES.index(g["category"]))
    )
    # The counts of the final attempt are in its [[attempt]] table of run.toml.
    final = next(
        (a for a in run.record.get("attempt", []) if a.get("n") == run.attempt), {}
    )
    failed = final.get("evaluations_failed", 0) + final.get("evaluations_errors", 0)
    lines = ["format = 1", f"run = {toml(run.name)}", f"proposed_by = {toml(label)}"]
    if run.attempt is not None:
        lines.append(f"final_attempt = {run.attempt}")
    lines += [
        f"category = {toml(groups[0]['category'])}",
        f"confidence = {toml(reply['confidence'])}",
        "dominant_group = 1",
        f"dominant_cause = {toml(reply['dominant_cause'])}",
        f"reason = {toml(reply['reason'])}",
        f"evaluations_failed = {failed}",
        f"evaluations_total = {failed + final.get('evaluations_passed', 0)}",
    ]
    if "report.md" in run.files:
        lines += [
            f"gap_report = {toml(reply['gap_report'])}",
            f"gap_report_comment = {toml(reply['gap_report_comment'])}",
        ]
        if reply["gap_report"] in ("yes", "partly"):
            for spec in reply.get("gap_report_lines", []):
                quote = run.quote("gap report", {**spec, "file": "report.md"})
                lines += ["", "[[quote]]"] + [
                    f"{k} = {toml(v)}" for k, v in quote.items()
                ]
    for group in groups:
        tests = list(dict.fromkeys(group["tests"]))
        lines += [
            "",
            "[[group]]",
            f"title = {toml(group['title'])}",
            f"category = {toml(group['category'])}",
            f"evaluations = {len(tests)}",
            f"tests = {toml(tests)}",
            f"expected = {toml(group['expected'])}",
            f"delivered = {toml(group['delivered'])}",
            f"records_searched = {toml(group.get('records_searched', ''))}",
        ]
        for spec in group["quotes"]:
            if spec["role"] not in ROLES:
                raise ValueError(f"{spec['role']!r} is not a role: {', '.join(ROLES)}")
            quote = run.quote(spec["role"], spec)
            lines += ["", "[[group.quote]]"] + [
                f"{k} = {toml(v)}" for k, v in quote.items()
            ]
    text = "\n".join(lines) + "\n"
    tomllib.loads(text)
    return text


def checked(directory: Path, name: str) -> str:
    """The messages of `babregen coding check` for one run, or the empty string if it passes."""
    done = subprocess.run(
        [sys.executable, "-m", "babregen", "coding", "check", str(directory), name],
        capture_output=True,
        text=True,
        check=False,
    )
    return "" if done.returncode == 0 else (done.stdout + done.stderr).strip()


def propose(args: argparse.Namespace, directory: Path, run: Run, brief: str) -> bool:
    target = directory / "proposals" / f"{run.name}.toml"
    messages = [
        {"role": "system", "content": brief + PROPOSAL_REPLY},
        {"role": "user", "content": run.text()},
    ]
    for round_ in range(1, args.rounds + 1):
        try:
            text = proposal(
                run,
                ask(args.endpoint, args.model, messages, round_),
                f"{args.model} through propose_coding.py",
            )
            target.write_text(text, encoding="utf-8")
            problems = checked(directory, run.name)
        except (ValueError, KeyError, TypeError) as error:
            problems = f"The reply could not be used: {type(error).__name__}: {error}"
        if not problems:
            print(f"{run.name}: wrote {target}, the check passes (round {round_})")
            return True
        print(f"{run.name}: round {round_} does not pass", file=sys.stderr)
        if args.log:
            with args.log.open("a", encoding="utf-8") as log:
                log.write(f"--- {run.name}, round {round_}\n{problems}\n")
        messages.append(
            {
                "role": "user",
                "content": "The check of the file refuses it:\n\n"
                + problems
                + "\n\nCorrect this and reply with the whole JSON object again, and nothing else.",
            }
        )
    target.unlink(missing_ok=True)
    print(
        f"{run.name}: no proposal passed in {args.rounds} rounds; the run is coded without a proposal"
    )
    return False


def check(args: argparse.Namespace, directory: Path, run: Run, brief: str) -> bool:
    source = directory / "proposals" / f"{run.name}.toml"
    target = directory / "proposals" / f"{run.name}.check.toml"
    if not source.is_file():
        print(f"{run.name}: no proposal to check")
        return False
    digest, found = hashlib.sha256(source.read_bytes()).hexdigest(), tomllib.loads(
        source.read_text(encoding="utf-8")
    )
    messages = [
        {"role": "system", "content": brief + CHECK_REPLY},
        {"role": "user", "content": run.text()},
    ]
    request = (
        "This is the proposal of the other agent:\n\n"
        + source.read_text(encoding="utf-8")
        + "\n\nCheck it as the brief says and reply with one JSON object and nothing else: "
        '{"category": "the category you would give the run", "comment": "two to four sentences"}'
    )
    for round_ in range(1, args.rounds + 1):
        try:
            if len(messages) == 2:
                ask(args.endpoint, args.model, messages, round_)
                messages.append({"role": "user", "content": request})
            reply = ask(args.endpoint, args.model, messages, round_)
            if reply["category"] not in CATEGORIES:
                raise ValueError(
                    f"{reply['category']!r} is not one of the categories: {', '.join(CATEGORIES)}"
                )
            lines = [
                "format = 1",
                f"run = {toml(run.name)}",
                f"checked_by = {toml(args.model + ' through propose_coding.py')}",
                f"proposal_sha256 = {toml(digest)}",
                f"agrees = {toml(reply['category'] == found['category'])}",
                f"category = {toml(reply['category'])}",
                f"comment = {toml(reply['comment'])}",
            ]
            target.write_text("\n".join(lines) + "\n", encoding="utf-8")
            problems = checked(directory, run.name)
        except (ValueError, KeyError, TypeError) as error:
            problems = f"The reply could not be used: {type(error).__name__}: {error}"
        if not problems:
            print(f"{run.name}: wrote {target}, the check passes (round {round_})")
            return True
        print(f"{run.name}: round {round_} does not pass", file=sys.stderr)
        if args.log:
            with args.log.open("a", encoding="utf-8") as log:
                log.write(f"--- {run.name}, round {round_}\n{problems}\n")
        messages.append(
            {
                "role": "user",
                "content": "The check refuses the file:\n\n"
                + problems
                + "\n\nCorrect this and reply with the JSON object again, and nothing else.",
            }
        )
    target.unlink(missing_ok=True)
    print(
        f"{run.name}: no check passed in {args.rounds} rounds; the proposal stays without a check"
    )
    return False


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "brief", type=Path, help="BRIEF.md or BRIEF-CHECK.md of the coding directory"
    )
    parser.add_argument(
        "runs",
        nargs="*",
        help="names of runs; default: every run without a file of this role",
    )
    parser.add_argument(
        "--model", required=True, help="identifier of the proposer model in LM Studio"
    )
    parser.add_argument(
        "--endpoint", default="http://127.0.0.1:1234/v1/chat/completions"
    )
    parser.add_argument(
        "--log",
        type=Path,
        help="file that gets the messages of the check; it can hold parts of a proposal",
    )
    parser.add_argument(
        "--rounds",
        type=int,
        default=4,
        help="replies for one run before the script gives up",
    )
    args = parser.parse_args()

    directory, second = args.brief.parent, args.brief.name == "BRIEF-CHECK.md"
    brief = args.brief.read_text(encoding="utf-8")
    tables = tomllib.loads((directory / "coding.toml").read_text(encoding="utf-8"))[
        "run"
    ]
    suffix = ".check.toml" if second else ".toml"
    passed = total = 0
    for table in tables:
        if args.runs and table["name"] not in args.runs:
            continue
        if (
            not args.runs
            and (directory / "proposals" / (table["name"] + suffix)).exists()
        ):
            continue
        total += 1
        passed += (check if second else propose)(args, directory, Run(table), brief)
    print(
        f"{passed} of {total} runs have a {'check' if second else 'proposal'} that passes"
    )
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
