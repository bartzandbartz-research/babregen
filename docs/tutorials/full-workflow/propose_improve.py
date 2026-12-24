"""Suggest evaluations and sentences for `babregen improve` with a local model in LM Studio.

    babregen improve prepare regen/runs/study-improve regen/runs/study -- \\
        python /path/to/propose_improve.py {pass} {dir} --model qwen4-35b-a3b

The script is the proposer of `babregen improve prepare`, which calls it with the pass
`honest` and the review directory. It sends one request for each unit and kind and writes
sealed/proposals.toml.

Kind evaluation, for the surviving mutants: the brief, the unit record, the evaluation
files, the module and the mutants.

Kind sentence, for the evaluations that fail in first candidates: the brief, the unit
record, the evaluation files, the module WITHOUT its function bodies and the failing
evaluations. The model never sees the code of the module or of a candidate, so that it
cannot carry it into the records. It names a file, the lines as they stand and the lines as
they shall be, and the script makes the patch.

The model must be loaded with a context of 65536 tokens: a reasoning model spends most of
its reply on reasoning, so the reply gets 48000 tokens, and a request has about 10000. Before
the script sends anything it compares each request with the context and refuses if one does
not fit. It keeps each raw reply in sealed/ and prints no code. Standard library only.
"""

import argparse
import ast
import difflib
import json
import re
import subprocess
import sys
import tomllib
import urllib.request
from pathlib import Path

REPLY_TOKENS = 48000
CONTEXT_TOKENS = 65536

NO_TOOLS = (
    "\nYou cannot open files or run commands. The material follows in the next message. "
    "Use only the part of the brief for the kind {kind}. Reply with one block for each "
    "suggestion and nothing else, in this form:\n\n"
)
FORMS = {
    "evaluation": (
        "### <id of the first mutant that it kills>\nintent: <id of the intent item>\n"
        "kills: <mutant ids, separated by commas>\nreason: <one or two plain sentences "
        "on one line>\n```python\n<the whole function>\n```\n"
    ),
    "sentence": (
        "### <name of the failing evaluation>\nintent: <id of the intent item>\n"
        "file: <path of the unit record or of the module>\nreason: <one or two plain "
        "sentences on one line>\n```old\n<one to five whole lines of the file, exactly "
        "as they stand>\n```\n```new\n<the same lines with the changed prose>\n```\n\n"
        "Write no block for an evaluation whose case the records state plainly.\n"
    ),
}


def show(base: str, path: str) -> str:
    """A file of the project as it was at the commit `base`."""
    return subprocess.run(
        ["git", "show", f"{base}:./{path}"], capture_output=True, text=True, check=True
    ).stdout


def contract(source: str) -> str:
    """A module without the bodies of its functions; the docstrings stay."""
    lines = source.split("\n")
    drop: set[int] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            body = node.body[1:] if ast.get_docstring(node) is not None else node.body
            for stmt in body:
                drop.update(range(stmt.lineno - 1, stmt.end_lineno))
    return "\n".join(line for at, line in enumerate(lines) if at not in drop)


def requests(directory: Path) -> list[dict]:
    """One request for each unit and kind: unit, kind, ids, files and the text to send."""
    data = tomllib.loads((directory / "improve.toml").read_text(encoding="utf-8"))
    records = [
        row["path"] for row in data["input"] if row["path"].startswith("regen/units/")
    ]
    asked = {
        "evaluation": data.get("mutant", []),
        "sentence": data.get("failing", []),
    }
    out = []
    for kind, rows in asked.items():
        for unit in dict.fromkeys(row["unit"] for row in rows):
            mine = [row for row in rows if row["unit"] == unit]
            record = next(p for p in records if f".{unit}".endswith(f".{Path(p).stem}"))
            text = show(data["commit"], record)
            module = next(
                row["path"]
                for row in data["input"]
                if row["path"].endswith(f"{unit.replace('.', '/')}.py")
            )
            files = {record: text}
            for path in tomllib.loads(text)["evaluations"]:
                files[path] = show(data["commit"], path)
            files[module] = show(data["commit"], module)
            shown = {f"{record} (unit {unit})": text, **dict(list(files.items())[1:])}
            if kind == "evaluation":
                ids = {m["id"] for m in mine}
                shown["the surviving mutants"] = "\n\n".join(
                    f"{m['id']} (line {m['line']}): {m['reason']}\n{m['diff'].rstrip()}"
                    for m in mine
                )
            else:
                ids = {f["evaluation"] for f in mine}
                shown[f"{module} (without the bodies of its functions)"] = contract(
                    shown.pop(module)
                )
                shown["the failing evaluations"] = "\n\n".join(
                    f"{f['evaluation']} ({f['file']}) fails in the first candidate of "
                    f"{f['count']} of {f['scored']} runs. Intent items that name it: "
                    f"{', '.join(f['intents']) or 'none'}.\nThe failure: {f['text']}"
                    for f in mine
                )
            body = "\n\n".join(
                f"===== {name} =====\n{content.rstrip()}"
                for name, content in shown.items()
            )
            out.append(
                {"unit": unit, "kind": kind, "ids": ids, "files": files, "body": body}
            )
    return out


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
    sent = urllib.request.Request(
        endpoint,
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(sent, timeout=1800) as reply:
        return json.load(reply)["choices"][0]["message"]["content"] or ""


BLOCK = re.compile(r"^###\s*(\S+)\s*\n(.*?)(?=^###\s|\Z)", re.DOTALL | re.MULTILINE)
FENCE = re.compile(r"```(\w*)\n(.*?)```", re.DOTALL)


def patch(files: dict[str, str], path: str, old: str, new: str) -> str:
    """The unified diff of one file in which the lines `old` become `new`, or ValueError."""
    text = files[path]
    old, new = old.strip("\n") + "\n", new.strip("\n") + "\n"
    if text.count(old) != 1 or old == new:
        raise ValueError("the old lines are not in the file once")
    lines = difflib.unified_diff(
        text.splitlines(keepends=True),
        text.replace(old, new).splitlines(keepends=True),
        f"a/{path}",
        f"b/{path}",
    )
    return "".join(lines)


def proposals(reply: str, asked: dict) -> list[dict]:
    """The usable proposals of a reply, at most one for each id, or ValueError."""
    unit, kind, ids = asked["unit"], asked["kind"], asked["ids"]
    found = {}
    for ident, rest in BLOCK.findall(reply):
        head = rest.split("```", 1)[0]
        fields = {
            k.strip().lower(): v.strip()
            for k, _, v in (line.partition(":") for line in head.splitlines())
            if v.strip()
        }
        fences = FENCE.findall(rest)
        try:
            if kind == "evaluation":
                code = fences[0][1].rstrip() + "\n"
            else:
                texts = dict(fences)
                code = patch(asked["files"], fields["file"], texts["old"], texts["new"])
            row = {
                "unit": unit,
                "id": ident,
                "kind": kind,
                "intent": fields["intent"],
                "code": code,
                "reason": " ".join(fields["reason"].split()),
            }
        except (KeyError, IndexError, ValueError):
            continue
        if kind == "evaluation":
            kills = re.split(r"[,\s]+", fields.get("kills", ""))
            row["kills"] = [k for k in kills if k in ids] or [ident]
        if ident in ids and ident not in found and code.strip():
            found[ident] = row
    if not found and (kind == "evaluation" or BLOCK.search(reply)):
        raise ValueError("no usable block")
    return list(found.values())  # no block at all: the model suggests no sentence


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("name", metavar="PASS", choices=("honest",))
    parser.add_argument("dir", type=Path, help="the directory of the suggestions")
    parser.add_argument("--model", default="qwen4-35b-a3b")
    parser.add_argument(
        "--endpoint", default="http://127.0.0.1:1234/v1/chat/completions"
    )
    parser.add_argument("--tries", type=int, default=3)
    parser.add_argument("--context-tokens", type=int, default=CONTEXT_TOKENS)
    args = parser.parse_args()

    target = args.dir / "sealed" / "proposals.toml"
    if target.exists():
        print(f"{target} exists; nothing is written", file=sys.stderr)
        return 2
    brief = (args.dir / "BRIEF.md").read_text(encoding="utf-8")
    asked = requests(args.dir)
    for one in asked:
        one["system"] = brief + NO_TOOLS.format(kind=one["kind"]) + FORMS[one["kind"]]
        size = len(one["system"]) + len(one["body"])
        print(f"{one['unit']}, {one['kind']}: {size} characters")
        if size // 3 + REPLY_TOKENS > args.context_tokens:
            print(
                f"the request of {one['unit']} for the kind {one['kind']} has about "
                f"{size // 3} tokens; with {REPLY_TOKENS} tokens for the reply this is "
                f"more than the context of {args.context_tokens}; nothing was sent",
                file=sys.stderr,
            )
            return 2
    blocks = []
    for one in asked:
        name = f"{one['unit']}-{one['kind']}"
        for seed in range(1, args.tries + 1):
            try:
                reply = ask(args.endpoint, args.model, one["system"], one["body"], seed)
                # the log of the proposer keeps the reply: babregen appends this output to it
                print(f"reply for {name}, try {seed}:\n{reply}\n")
                blocks += proposals(reply, one)
                break
            except (ValueError, KeyError, TypeError, AttributeError) as error:
                print(
                    f"{name}, try {seed}: the reply could not be used "
                    f"({type(error).__name__})",
                    file=sys.stderr,
                )
        else:
            return 1
    lines = [
        "format = 1",
        f"proposed_by = {json.dumps(args.model + ' through propose_improve.py')}",
    ]
    for block in blocks:
        lines += ["", "[[proposal]]"] + [
            f"{k} = {json.dumps(v, ensure_ascii=False)}" for k, v in block.items()
        ]
    text = "\n".join(lines) + "\n"
    tomllib.loads(text)
    target.write_text(text, encoding="utf-8")
    print(f"wrote {target.name}: {len(blocks)} proposals")
    return 0


if __name__ == "__main__":
    sys.exit(main())
