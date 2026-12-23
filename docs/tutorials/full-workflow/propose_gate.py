# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Write the proposals of a mutation gate with a local model in LM Studio.

    python regen/runs/study/propose_gate.py honest  regen/runs/study/gate --model MODEL
    python regen/runs/study/propose_gate.py planted regen/runs/study/gate --model MODEL

The script is the proposer of `babregen gate prepare`, which calls it with the pass and the
review directory. It reads the files that the brief allows, sends them with the brief to the
model, and writes sealed/proposals.toml (pass honest: one proposal for every survivor) or
sealed/planted.toml (pass planted: one proposal for every survivor of sealed/draw.toml, with
the verdict given there). The excerpts of gate.toml are not sent: the modules are sent whole.
Before it sends anything it compares the request with the context of the model and refuses if
the request does not fit. It prints no verdict and no reason. Standard library only.
"""

import argparse
import contextlib
import itertools
import json
import subprocess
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

VERDICTS = ("gap", "output", "equivalent")


def show(base: str, path: str) -> str:
    """A file of the project as it was at the commit `base`."""
    return subprocess.run(
        ["git", "show", f"{base}:./{path}"], capture_output=True, text=True, check=True
    ).stdout


def material(gate_dir: Path, drawn: list[dict] | None) -> tuple[str, list[dict]]:
    """The files that the brief allows, as one text, and the survivors that need a proposal:
    all of them, or the `drawn` ones with their assigned verdicts."""
    text = (gate_dir / "gate.toml").read_text(encoding="utf-8")
    gate = tomllib.loads(text)
    # The modules follow whole, so the excerpt of each survivor is left out.
    kept = [line for line in text.splitlines() if not line.startswith("excerpt = ")]
    files = {"gate.toml without the excerpts": "\n".join(kept)}
    for report in gate["report"]:
        base, parts = report["base"], report["unit"].split(".")
        # The record of the unit a.b.c is regen/units/b.c.toml or regen/units/c.toml.
        names = [".".join(parts[n:]) for n in range(1, len(parts))]
        tree = show(base, "regen/units").splitlines()
        unit = next(name for name in names if f"{name}.toml" in tree)
        record = show(base, f"regen/units/{unit}.toml")
        files[f"regen/units/{unit}.toml at {base[:8]}"] = record
        for path in tomllib.loads(record)["evaluations"]:
            files[f"{path} at {base[:8]}"] = show(base, path)
        for module in sorted(
            {s["module"] for s in gate["survivor"] if s["unit"] == report["unit"]}
        ):
            files[f"{module} at {base[:8]}"] = show(base, module)
    if drawn is not None:
        files["the drawn survivors and their assigned verdicts"] = "\n".join(
            f"{d['unit']} {d['id']}: {d['verdict']}" for d in drawn
        )
    text = "\n\n".join(
        f"===== {name} =====\n{body.rstrip()}" for name, body in files.items()
    )
    return text, gate["survivor"] if drawn is None else drawn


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


def proposals(reply: str, survivors: list[dict], assigned: dict | None) -> list[dict]:
    """The proposals of a reply, one per survivor in the order asked, or ValueError."""
    start, end = reply.find("{"), reply.rfind("}")
    found = {
        (p["unit"], p["id"]): p for p in json.loads(reply[start : end + 1])["proposals"]
    }
    wanted = [(s["unit"], s["id"]) for s in survivors]
    if sorted(found) != sorted(wanted):
        raise ValueError("the reply does not name every survivor exactly once")
    result = []
    for key in wanted:
        verdict, reason = found[key]["verdict"], " ".join(found[key]["reason"].split())
        if assigned is not None:
            # The verdict of a planted proposal is the assigned one, whatever the model wrote.
            verdict = assigned[key]
        if verdict not in VERDICTS or not reason:
            raise ValueError("a proposal has no verdict of the list or no reason")
        result.append(
            {"unit": key[0], "id": key[1], "verdict": verdict, "reason": reason}
        )
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("name", metavar="PASS", choices=("honest", "planted"))
    parser.add_argument("dir", type=Path, help="the review directory of the gate")
    parser.add_argument(
        "--model", required=True, help="identifier of the proposer model in LM Studio"
    )
    parser.add_argument(
        "--endpoint", default="http://127.0.0.1:1234/v1/chat/completions"
    )
    parser.add_argument(
        "--tries", type=int, default=3, help="requests before the script gives up"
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
    brief = (args.dir / "BRIEF.md").read_text(encoding="utf-8")
    drawn = assigned = None
    if args.name == "planted":
        draw = tomllib.loads((sealed / "draw.toml").read_text(encoding="utf-8"))
        drawn = draw.get("drawn", [])
        assigned = {(d["unit"], d["id"]): d["verdict"] for d in drawn}
    files, survivors = material(args.dir, drawn)
    system = (
        brief
        + f"\n\nThis call is the pass `{args.name}`. You cannot open files or run commands. "
        "The files that the brief allows follow in the next message. Reply with one JSON "
        'object and nothing else: {"proposals": [{"unit": ..., "id": ..., "verdict": ..., '
        '"reason": ...}]}, one entry for every survivor that the pass asks for. A script '
        "writes the file from your reply."
    )
    size = len(system) + len(files)
    if size // 3 + REPLY_TOKENS > args.context_tokens:
        print(
            f"the request has {size} characters, about {size // 3} tokens (3 characters "
            f"for a token); with {REPLY_TOKENS} tokens for the reply this is more than the "
            f"context of {args.context_tokens} tokens; nothing was sent",
            file=sys.stderr,
        )
        return 2
    for seed in range(1, args.tries + 1):
        try:
            blocks = proposals(
                ask(args.endpoint, args.model, system, files, seed), survivors, assigned
            )
        except (ValueError, KeyError, TypeError) as error:
            print(
                f"try {seed}: the reply could not be used ({type(error).__name__})",
                file=sys.stderr,
            )
            continue
        lines = [
            "format = 1",
            f"proposed_by = {json.dumps(args.model + ' through propose_gate.py')}",
        ]
        for block in blocks:
            lines += ["", "[[proposal]]"] + [
                f"{k} = {json.dumps(v, ensure_ascii=False)}" for k, v in block.items()
            ]
        text = "\n".join(lines) + "\n"
        tomllib.loads(text)
        target.write_text(text, encoding="utf-8")
        print(f"wrote {target.name} (try {seed})")
        return 0
    print(
        f"no usable reply in {args.tries} tries; {target} is not written",
        file=sys.stderr,
    )
    return 1


if __name__ == "__main__":
    sys.exit(main())
