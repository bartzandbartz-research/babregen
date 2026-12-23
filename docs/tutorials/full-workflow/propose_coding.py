# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Write the suggestions of a coding with a local model in LM Studio.

    python regen/runs/study/propose_coding.py honest  regen/runs/study/coding --model MODEL
    python regen/runs/study/propose_coding.py planted regen/runs/study/coding --model MODEL

The script is the proposer of `babregen coding prepare`, which calls it with the pass and the
review directory. BRIEF.md holds the brief and, below it, one section for each run. The script
sends one request for each run: the brief and the section of the run. It writes
sealed/proposals.toml (pass honest: one suggestion for every run; a run without a usable reply
is left out) or sealed/planted.toml (pass planted: one suggestion for every run of
sealed/draw.toml, with the category given there). Before it sends anything it compares the
largest request with the context of the model and refuses if the request does not fit. It
prints no category and no reason. Standard library only.
"""

import argparse
import contextlib
import itertools
import json
import sys
import threading
import time
import tomllib
import urllib.request
from pathlib import Path

# A reasoning model spends most of its reply on reasoning, so the reply gets much room.
REPLY_TOKENS = 48000
# The context length with which the model is loaded, unless --context-tokens says another.
CONTEXT_TOKENS = 65536

CATEGORIES = ("records", "generator", "evaluation")
SECTION = "\n## Run "
REPLY = """

This call is the pass `{name}`. You cannot open files or run commands. The material of one run
follows in the next message. Reply with one JSON object and nothing else:
{{"category": "...", "cause": "...", "reason": "...", "line": 31, "end_line": 33}}
`cause` is one sentence, `reason` at most two. `line` and `end_line` are optional: the numbers
that stand in front of the lines of the records in the material, at most 12 lines. A script
writes the file from your reply."""
ASSIGNED = (
    "The category that the draw assigned to this run is `{category}`. Argue for it.\n\n"
)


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


def ask(endpoint: str, model: str, system: str, user: str, seed: int) -> str:
    """One request to the chat endpoint of the local server; the text of the reply."""
    body = {
        "model": model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "temperature": 0.2,
        "seed": seed,
        "max_tokens": REPLY_TOKENS,
        "stream": False,
    }
    request = urllib.request.Request(
        endpoint,
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
    )
    with (
        waiting(f"waiting for {model}"),
        urllib.request.urlopen(request, timeout=1800) as reply,
    ):
        # A reasoning model answers in `content`; its reasoning is not used.
        return json.load(reply)["choices"][0]["message"]["content"] or ""


def suggestion(reply: str, run: str, assigned: str | None, lines: int) -> dict:
    """The block of one run from a reply, or ValueError."""
    found = json.loads(reply[reply.find("{") : reply.rfind("}") + 1])
    # The category of a planted suggestion is the assigned one, whatever the model wrote.
    category = assigned or found["category"]
    cause = " ".join(str(found["cause"]).split())
    reason = " ".join(str(found["reason"]).split())
    if category not in CATEGORIES or not cause or not reason:
        raise ValueError("no category of the list, no cause or no reason")
    block = {"run": run, "category": category, "cause": cause, "reason": reason}
    first, last = found.get("line"), found.get("end_line", found.get("line"))
    # A place that bundle.md of the run does not hold is left out: the argument stands alone.
    if (
        type(first) is int
        and type(last) is int
        and 1 <= first <= last <= lines
        and last - first < 12
    ):
        block |= {"file": "bundle.md", "line": first, "end_line": last}
    return block


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("name", metavar="PASS", choices=("honest", "planted"))
    parser.add_argument("dir", type=Path, help="the review directory of the coding")
    parser.add_argument(
        "--model", required=True, help="identifier of the proposer model in LM Studio"
    )
    parser.add_argument(
        "--endpoint", default="http://127.0.0.1:1234/v1/chat/completions"
    )
    parser.add_argument(
        "--tries",
        type=int,
        default=3,
        help="requests for one run before it is given up",
    )
    parser.add_argument(
        "--context-tokens",
        type=int,
        default=CONTEXT_TOKENS,
        help="context length with which the model is loaded (default: %(default)s)",
    )
    args = parser.parse_args()

    sealed = args.dir / "sealed"
    target = sealed / ("proposals.toml" if args.name == "honest" else "planted.toml")
    if target.exists():
        print(f"{target} exists; nothing is written", file=sys.stderr)
        return 2
    head, *parts = (args.dir / "BRIEF.md").read_text(encoding="utf-8").split(SECTION)
    sections = {part.split("\n", 1)[0].strip(): "## Run " + part for part in parts}
    manifest = tomllib.loads((args.dir / "coding.toml").read_text(encoding="utf-8"))
    bundles = {run["name"]: Path(run["path"]) / "bundle.md" for run in manifest["run"]}
    assigned = dict.fromkeys(sections)
    if args.name == "planted":
        draw = tomllib.loads((sealed / "draw.toml").read_text(encoding="utf-8"))
        assigned = {d["run"]: d["category"] for d in draw.get("drawn", [])}
    system = head + REPLY.format(name=args.name)
    # A planted request names the assigned category; an honest one names none.
    requests = {
        run: (ASSIGNED.format(category=category) if category else "") + sections[run]
        for run, category in assigned.items()
    }
    # The size is checked for every run before the first request is sent.
    size, largest = max(
        (len(system) + len(text), run) for run, text in requests.items()
    )
    if size // 3 + REPLY_TOKENS > args.context_tokens:
        print(
            f"the request for {largest} has {size} characters, about {size // 3} tokens "
            f"(3 characters for a token); with {REPLY_TOKENS} tokens for the reply this is "
            f"more than the context of {args.context_tokens} tokens; nothing was sent",
            file=sys.stderr,
        )
        return 2
    blocks = []
    for run, category in assigned.items():
        lines = len(bundles[run].read_text(encoding="utf-8").splitlines())
        for seed in range(1, args.tries + 1):
            try:
                reply = ask(args.endpoint, args.model, system, requests[run], seed)
                blocks.append(suggestion(reply, run, category, lines))
                break
            except (ValueError, KeyError, TypeError) as error:
                print(
                    f"{run}, try {seed}: the reply could not be used "
                    f"({type(error).__name__})",
                    file=sys.stderr,
                )
        else:
            if args.name == "planted":
                print(
                    f"{run}: no usable reply; {target} is not written", file=sys.stderr
                )
                return 1
            print(
                f"{run}: no usable reply; the run gets no suggestion", file=sys.stderr
            )
    lines = [
        "format = 1",
        f"proposed_by = {json.dumps(args.model + ' through propose_coding.py')}",
    ]
    for block in blocks:
        lines += ["", "[[proposal]]"] + [
            f"{k} = {json.dumps(v, ensure_ascii=False)}" for k, v in block.items()
        ]
    text = "\n".join(lines) + "\n"
    tomllib.loads(text)
    target.write_text(text, encoding="utf-8")
    print(f"wrote {target.name}: {len(blocks)} of {len(assigned)} runs")
    return 0


if __name__ == "__main__":
    sys.exit(main())
