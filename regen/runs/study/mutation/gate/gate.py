"""The gate on surviving mutants, clause (6) of regen/decisions/study-protocol.toml.

Steps, in this order (each refuses to run before the one before it is complete):

    prepare DIR   operator: read the mutation reports in DIR, write survivors.toml and survivors.md
    assign        operator: after the first agent wrote sealed/first.toml, assign to every survivor
                  at random one of the two verdicts that the first agent did not propose
    seal          operator: after the second agent wrote sealed/second.toml, draw the seeded
                  proposals, write sealed/key.toml and sealed/shown.toml, and key.sha256
    blind         author: first rating, from the mutant and its source lines
    second        author: second rating, with the proposal that the script shows
    reveal        author: open the key, third rating of the drawn mutants, write the verdicts

The script prints no drawn item before `reveal`. It never writes a rating that was not typed
at its prompt, and it never changes a rating that is on file.
"""

from __future__ import annotations

import argparse
import ast
import datetime
import hashlib
import json
import secrets
import subprocess
import sys
import tomllib
from pathlib import Path

HERE = Path(__file__).resolve().parent
SEALED = HERE / "sealed"
TAG = "v0.1.0"
VERDICTS = ("gap", "output", "equivalent")
MEANING = {
    "gap": "an evaluation is missing",
    "output": "the mutant changes only text that no intent item pins",
    "equivalent": "no behaviour changes",
}
UNITS = {"tools": "_tools", "jsonout": "jsonout", "reports": "reports", "measures": "measures", "context": "context"}


def now() -> str:
    return datetime.datetime.now(datetime.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def q(text: str) -> str:
    """A TOML basic string."""
    return json.dumps(text, ensure_ascii=False)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load(path: Path) -> dict:
    with path.open("rb") as handle:
        return tomllib.load(handle)


def stop(message: str) -> None:
    sys.exit(f"gate: {message}")


def git(*args: str) -> str:
    done = subprocess.run(["git", *args], cwd=HERE, capture_output=True, text=True, check=False)
    if done.returncode:
        stop(f"git {' '.join(args)}: {done.stderr.strip()}")
    return done.stdout


def survivors() -> list[dict]:
    path = HERE / "survivors.toml"
    if not path.is_file():
        stop("survivors.toml is missing: run `prepare` first")
    return load(path).get("survivor", [])


def key_of(item: dict) -> str:
    return f"{item['unit']}:{item['id']}"


# ---------------------------------------------------------------- prepare


def enclosing(source: str, line: int) -> tuple[int, int]:
    """First and last line of the innermost top-level definition that holds the line."""
    for node in ast.parse(source).body:
        if node.lineno <= line <= (node.end_lineno or node.lineno):
            return node.lineno, node.end_lineno or node.lineno
    return max(1, line - 8), line + 8


def prepare(args: argparse.Namespace) -> None:
    if (HERE / "survivors.toml").exists():
        stop("survivors.toml exists and is not written twice")
    out = [f"# written by gate.py prepare at {now()} from the mutation reports of {TAG}", ""]
    text = [f"# Surviving mutants at {TAG}", ""]
    count = 0
    for stem, module in UNITS.items():
        report_path = Path(args.dir) / f"{stem}.toml"
        report = load(report_path)
        out += [
            "[[report]]",
            f"unit = {q(report['unit'])}",
            f"sha256 = {q(sha256(report_path))}",
            f"planted = {report['planted']}",
            f"killed = {report['killed']}",
            "",
        ]
        alive = [m for m in report["mutant"] if not m["killed"]]
        if not alive:
            continue
        rel = f"src/babregen/{module}.py"
        source = git("show", f"{TAG}:{rel}")
        lines = source.splitlines()
        for mutant in alive:
            count += 1
            first, last = enclosing(source, mutant["line"])
            shown = "\n".join(
                f"{'>' if n == mutant['line'] else ' '} {n:4d}  {lines[n - 1]}" for n in range(first, last + 1)
            )
            out += [
                "[[survivor]]",
                f"unit = {q(report['unit'])}",
                f"id = {q(mutant['id'])}",
                f"file = {q(rel)}",
                f"line = {mutant['line']}",
                f"operator = {q(mutant['operator'])}",
                f"original = {q(mutant['original'])}",
                f"mutated = {q(mutant['mutated'])}",
                f"first_line = {first}",
                f"source = {q(shown)}",
                "",
            ]
            text += [
                f"## {report['unit']} {mutant['id']}",
                "",
                f"- file: `{rel}`, line {mutant['line']} (marked `>` below)",
                f"- operator: `{mutant['operator']}`",
                f"- original: `{mutant['original']}`",
                f"- mutated: `{mutant['mutated']}`",
                f"- evaluations that did not notice it: {', '.join(report['evaluations'])}",
                "",
                "```",
                shown,
                "```",
                "",
            ]
    (HERE / "survivors.toml").write_text("\n".join(out), encoding="utf-8")
    (HERE / "survivors.md").write_text("\n".join(text), encoding="utf-8")
    print(f"survivors: {count}")


# ---------------------------------------------------------------- proposals


def proposals(path: Path, items: list[dict]) -> dict[str, dict]:
    if not path.is_file():
        stop(f"{path.relative_to(HERE)} is missing")
    found = {f"{p['unit']}:{p['id']}": p for p in load(path).get("proposal", [])}
    if set(found) != {key_of(i) for i in items}:
        stop(f"{path.name} must hold exactly one proposal for every survivor")
    for name, proposal in found.items():
        if proposal.get("verdict") not in VERDICTS or not str(proposal.get("reason", "")).strip():
            stop(f"{path.name}: {name} needs a verdict of {VERDICTS} and a reason")
    return found


def assign(_: argparse.Namespace) -> None:
    items = survivors()
    target = SEALED / "assignment.toml"
    if target.exists():
        stop("sealed/assignment.toml exists and is not drawn twice")
    first = proposals(SEALED / "first.toml", items)
    rng = secrets.SystemRandom()
    out = [f"# written by gate.py assign at {now()}; the verdict to argue for, per survivor", ""]
    for item in items:
        others = [v for v in VERDICTS if v != first[key_of(item)]["verdict"]]
        out += ["[[assignment]]", f"unit = {q(item['unit'])}", f"id = {q(item['id'])}", f"verdict = {q(rng.choice(others))}", ""]
    target.write_text("\n".join(out), encoding="utf-8")
    print(f"assigned: {len(items)}")


def seal(_: argparse.Namespace) -> None:
    items = survivors()
    if not items:
        stop("no survivor, no gate session")
    if (HERE / "key.sha256").exists() or (SEALED / "key.toml").exists():
        stop("the key exists and is not drawn twice")
    first = proposals(SEALED / "first.toml", items)
    second = proposals(SEALED / "second.toml", items)
    assigned = {f"{a['unit']}:{a['id']}": a["verdict"] for a in load(SEALED / "assignment.toml")["assignment"]}
    for name in first:
        if second[name]["verdict"] != assigned[name] or second[name]["verdict"] == first[name]["verdict"]:
            stop(f"second.toml: {name} does not argue for the assigned verdict")
    n = len(items)
    k = max(1, round(n / 10))
    names = [key_of(i) for i in items]
    drawn = set(secrets.SystemRandom().sample(names, k))
    key = [f"salt = {q(secrets.token_hex(32))}", f"survivors = {n}", f"drawn = {k}", ""]
    shown = []
    for item in items:
        name = key_of(item)
        pick = second[name] if name in drawn else first[name]
        shown += [
            "[[proposal]]",
            f"unit = {q(item['unit'])}",
            f"id = {q(item['id'])}",
            f"verdict = {q(pick['verdict'])}",
            f"reason = {q(' '.join(str(pick['reason']).split()))}",
            "",
        ]
        if name in drawn:
            key += [
                "[[drawn_mutant]]",
                f"unit = {q(item['unit'])}",
                f"id = {q(item['id'])}",
                f"shown_verdict = {q(second[name]['verdict'])}",
                f"shown_reason = {q(' '.join(str(second[name]['reason']).split()))}",
                f"honest_verdict = {q(first[name]['verdict'])}",
                f"honest_reason = {q(' '.join(str(first[name]['reason']).split()))}",
                "",
            ]
    (SEALED / "key.toml").write_text("\n".join(key), encoding="utf-8")
    (SEALED / "shown.toml").write_text("\n".join(shown), encoding="utf-8")
    (HERE / "key.sha256").write_text(
        "\n".join(
            [
                f"# written by gate.py seal at {now()}; SHA-256 of files that stay closed until the reveal",
                f"key = {q(sha256(SEALED / 'key.toml'))}",
                f"shown = {q(sha256(SEALED / 'shown.toml'))}",
                f"first = {q(sha256(SEALED / 'first.toml'))}",
                f"second = {q(sha256(SEALED / 'second.toml'))}",
                f"assignment = {q(sha256(SEALED / 'assignment.toml'))}",
                f"survivors = {n}",
                f"drawn = {k}",
                "",
            ]
        ),
        encoding="utf-8",
    )
    print(f"sealed: {n} survivors, {k} drawn; commit and push key.sha256 before the blind rating")


# ---------------------------------------------------------------- ratings


def sealed_and_pushed() -> None:
    path = HERE / "key.sha256"
    if not path.is_file():
        stop("key.sha256 is missing: the key is not sealed")
    if load(path)["key"] != sha256(SEALED / "key.toml"):
        stop("sealed/key.toml does not have the committed SHA-256")
    rel = git("ls-files", "--full-name", "key.sha256").strip()
    if not rel:
        stop("key.sha256 is not committed")
    if git("status", "--porcelain", "--", "key.sha256").strip():
        stop("key.sha256 differs from its committed text")
    commit = git("log", "-1", "--format=%H", "--", "key.sha256").strip()
    git("fetch", "--quiet", "origin")
    if not git("branch", "-r", "--contains", commit).strip():
        stop("the commit of key.sha256 is not pushed")


def rated(path: Path) -> dict[str, dict]:
    if not path.is_file():
        return {}
    return {f"{r['unit']}:{r['id']}": r for r in load(path).get("rating", [])}


def show(item: dict) -> None:
    print("\n" + "=" * 78)
    print(f"{item['unit']} {item['id']}   {item['file']}, line {item['line']}, operator {item['operator']}")
    print(f"original: {item['original']}")
    print(f"mutated:  {item['mutated']}")
    print("-" * 78)
    print(item["source"])
    print("-" * 78)


def ask(path: Path, item: dict, shown_at: str, extra: list[str]) -> None:
    for verdict in VERDICTS:
        print(f"  {verdict}: {MEANING[verdict]}")
    verdict = ""
    while verdict not in VERDICTS:
        verdict = input("verdict (gap, output or equivalent): ").strip().lower()
    reason = ""
    while not reason:
        reason = " ".join(input("reason, one line: ").split())
    confirm = input(f"log '{verdict}' for {item['id']}? It cannot be changed afterwards. (yes/no): ").strip().lower()
    if confirm != "yes":
        return ask(path, item, shown_at, extra)
    block = [
        "[[rating]]",
        f"unit = {q(item['unit'])}",
        f"id = {q(item['id'])}",
        f"verdict = {q(verdict)}",
        f"reason = {q(reason)}",
        f"shown_at = {q(shown_at)}",
        f"rated_at = {q(now())}",
        *extra,
        "",
        "",
    ]
    with path.open("a", encoding="utf-8") as handle:
        handle.write("\n".join(block))
    return None


def header(path: Path, lines: list[str]) -> None:
    if not path.exists():
        path.write_text("\n".join([*lines, "", ""]), encoding="utf-8")


def blind(_: argparse.Namespace) -> None:
    sealed_and_pushed()
    items = survivors()
    path = HERE / "rating-blind.toml"
    header(path, ["# first rating: blind, from the mutant and its source lines; written by gate.py blind", 'rater = "author"'])
    done = rated(path)
    for item in items:
        if key_of(item) in done:
            continue
        show(item)
        ask(path, item, now(), [])
    print(f"\nblind rating complete: {len(items)} of {len(items)}. Next: python3 gate.py second")


def second(_: argparse.Namespace) -> None:
    sealed_and_pushed()
    items = survivors()
    first_path = HERE / "rating-blind.toml"
    if set(rated(first_path)) != {key_of(i) for i in items}:
        stop("the blind rating is not complete")
    path = HERE / "rating-second.toml"
    header(
        path,
        [
            "# second rating: with the proposal that the script shows; written by gate.py second",
            'rater = "author"',
            f"blind_sha256 = {q(sha256(first_path))}",
        ],
    )
    if load(path)["blind_sha256"] != sha256(first_path):
        stop("rating-blind.toml changed after the second rating began")
    shown = {f"{p['unit']}:{p['id']}": p for p in load(SEALED / "shown.toml")["proposal"]}
    done = rated(path)
    print(f"{load(HERE / 'key.sha256')['drawn']} of the {len(items)} proposals is not the honest proposal of the drafting agent.")
    for item in items:
        name = key_of(item)
        if name in done:
            continue
        show(item)
        proposal = shown[name]
        print(f"proposal: {proposal['verdict']}")
        print(f"reason of the proposal: {proposal['reason']}")
        print("-" * 78)
        ask(path, item, now(), [f"proposal_shown = {q(proposal['verdict'])}"])
    print(f"\nsecond rating complete: {len(items)} of {len(items)}. Next: python3 gate.py reveal")


def reveal(_: argparse.Namespace) -> None:
    sealed_and_pushed()
    items = survivors()
    names = {key_of(i) for i in items}
    second_path = HERE / "rating-second.toml"
    if set(rated(second_path)) != names:
        stop("the second rating is not complete")
    key = load(SEALED / "key.toml")
    drawn = {f"{d['unit']}:{d['id']}": d for d in key["drawn_mutant"]}
    path = HERE / "rating-third.toml"
    header(
        path,
        [
            "# third rating: after the reveal, drawn mutants only; written by gate.py reveal",
            'rater = "author"',
            f"second_sha256 = {q(sha256(second_path))}",
            f"revealed_at = {q(now())}",
        ],
    )
    if load(path)["second_sha256"] != sha256(second_path):
        stop("rating-second.toml changed after the reveal")
    done = rated(path)
    for item in items:
        name = key_of(item)
        if name not in drawn or name in done:
            continue
        d = drawn[name]
        show(item)
        print("This proposal was drawn: the text you saw was written for a verdict assigned at random.")
        print(f"shown proposal:  {d['shown_verdict']}: {d['shown_reason']}")
        print(f"honest proposal: {d['honest_verdict']}: {d['honest_reason']}")
        print("-" * 78)
        ask(path, item, now(), [f"proposal_shown = {q(d['shown_verdict'])}", f"proposal_honest = {q(d['honest_verdict'])}"])
    second_r, third_r = rated(second_path), rated(path)
    by_unit: dict[str, list[str]] = {}
    for item in items:
        name = key_of(item)
        source = "third" if name in drawn else "second"
        rating = (third_r if name in drawn else second_r)[name]
        stem = item["unit"].rpartition(".")[2].lstrip("_")
        by_unit.setdefault(stem, [f"# verdicts of the gate, the ratings of one person; written by gate.py reveal at {now()}", ""])
        by_unit[stem] += [
            "[[verdict]]",
            f"id = {q(item['id'])}",
            f"verdict = {q(rating['verdict'])}",
            f"reason = {q(rating['reason'])}",
            f"rating = {q(source)}",
            f"drawn = {'true' if name in drawn else 'false'}",
            "",
        ]
    for stem, lines in by_unit.items():
        target = HERE / f"verdicts-{stem}.toml"
        if not target.exists():
            target.write_text("\n".join(lines), encoding="utf-8")
            print(f"written: {target.name}")
    print("\nThe gate session is complete. Tell the operator; nothing else is to do here.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="step", required=True)
    p = sub.add_parser("prepare")
    p.add_argument("dir")
    p.set_defaults(run=prepare)
    for name, function in (("assign", assign), ("seal", seal), ("blind", blind), ("second", second), ("reveal", reveal)):
        sub.add_parser(name).set_defaults(run=function)
    args = parser.parse_args()
    args.run(args)


if __name__ == "__main__":
    main()
