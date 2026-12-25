# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""``babregen improve prepare | intake | check | report | apply``: from a report to records.

``prepare DIR STUDY -- ARGV...`` takes the surviving mutants with the verdict ``gap`` of a
study and the evaluations that fail in the first scored candidate of at least half its runs.
The proposer suggests a new evaluation for the first and a changed sentence of the records
for the second. Each evaluation is checked by running it, each sentence by applying it in a
copy, and the page ``improve.html`` shows those that pass. ``intake DIR FILE`` takes the answers in and
writes one patch for each accepted suggestion, ``check DIR`` verifies the files, ``report
DIR`` prints what became of each suggestion, and ``apply DIR`` applies and commits the
patches, one commit for each. The finished study is only read. Exit code 0 on success, 1
when checked content fails (one line per problem), 2 for an error of the input.
"""

from __future__ import annotations

import argparse
import ast
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
from collections import Counter
from collections.abc import Mapping
from pathlib import Path

import babregen._git as _git  # noqa: PLR0402 - the check reads "from babregen import" as the root package
from babregen._tools import ConfigurationError
from babregen.checks import run_checks
from babregen.commands import add_command, position
from babregen.commands.gate import Parser, print_checked
from babregen.context import build_context
from babregen.graph import recorded_nodes, stale_units
from babregen.judge import sha256
from babregen.limits import course
from babregen.review import formats, improve
from babregen.review._coding_view import error_line
from babregen.review.runs import failing_evaluations
from babregen.spec import RegenSpec, SpecError, load_spec, resolve_unit
from babregen.study import Study, read_study
from babregen.studyfacts import (
    DEVIATIONS,
    find_results,
    outcomes,
    read_deviations,
    study_facts,
)
from babregen.studyplan import StudyPlan, load_ui

__all__ = ["register"]


def _mutant_rows(spec: RegenSpec, study: Study, unit: str) -> list[dict]:
    """The survivors of `unit` with the verdict gap, as the module gives them now."""
    from babregen.mutation import generate_mutants

    gap = {
        v["id"]: v["reason"]
        for v in study.verdicts
        if v["unit"] == unit and v["verdict"] == "gap"
    }
    module = resolve_unit(spec, unit).path
    now = {
        m.id: m
        for m in generate_mutants((spec.root / module).read_text(encoding="utf-8"))
    }
    recorded = {
        d["id"]: d for m in study.mutation if m["unit"] == unit for d in m["details"]
    }
    rows = []
    for ident, reason in sorted(gap.items()):
        mutant, row = now.get(ident), recorded.get(ident)
        if (
            mutant is None
            or row is None
            or (mutant.operator, mutant.original, mutant.mutated)
            != (row["operator"], row["original"], row["mutated"])
        ):
            raise ConfigurationError(
                f"{unit} {ident}: the module changed since the mutation report of the "
                "study, so the verdicts no longer name its mutants"
            )
        rows.append(
            {
                "unit": unit,
                "id": ident,
                "module": module,
                "line": mutant.line,
                "end_line": mutant.end_line,
                "operator": mutant.operator,
                "original": mutant.original,
                "mutated": mutant.mutated,
                "diff": mutant.diff,
                "reason": reason,
            }
        )
    return rows


def _intent_rows(spec: RegenSpec, unit: str) -> list[dict]:
    """The intent items of `unit`, each with the file for a new evaluation: the one that
    holds its first evaluation, else the first of the unit."""
    found = resolve_unit(spec, unit)
    record = tomllib.loads(found.source.read_text(encoding="utf-8"))
    functions = {
        path: {
            node.name
            for node in ast.parse((spec.root / path).read_text(encoding="utf-8")).body
            if isinstance(node, ast.FunctionDef)
        }
        for path in found.evaluations
    }
    rows = []
    for item in record.get("intent", []):
        named = set(item.get("evaluations", []))
        path = next((p for p, f in functions.items() if f & named), None)
        rows.append(
            {
                "unit": unit,
                "id": item["id"],
                "invariant": " ".join(str(item["invariant"]).split()),
                "path": path or found.evaluations[0],
            }
        )
    return rows


def _shown(run: Path, n: int, name: str) -> str:
    """What pytest shows for the evaluation `name` in attempt `n` of a run: the file, the
    line and the compared values (`error_line`), or ``-`` if the output names none."""
    file = run / f"evaluations-{n}.txt"
    text = file.read_text(encoding="utf-8", errors="replace") if file.is_file() else ""
    for failure in failing_evaluations(text):
        test = failure.nodeid.partition("::")[2].rsplit("::", 1)[-1]
        if test.split("[", 1)[0] == name and failure.crash:
            return error_line(failure.crash)
    return "-"


def _failing_rows(spec: RegenSpec, study: Study) -> list[dict]:
    """The evaluations of the recommendations ``first-failure``, each with the runs whose
    first scored candidate fails it, the failure that most candidates show and the
    intent items that name it."""
    rows = []
    for found in study.recommendations:
        if found.rule != "first-failure":
            continue
        name = found.subject[0]
        firsts: dict[str, tuple] = {}
        tried: dict[str, int] = {}
        for attempt in study.attempts:
            if attempt["unit"] == found.unit and attempt["scored"]:
                firsts.setdefault(str(attempt["run"]), attempt["failing"])
                tried.setdefault(str(attempt["run"]), int(attempt["n"]))
        mine = {
            run: entry
            for run, failing in firsts.items()
            for entry in failing
            if (entry[1] or entry[0]) == name
        }
        texts = Counter(entry[2] for entry in mine.values() if entry[2])
        rows.append(
            {
                "unit": found.unit,
                "evaluation": name,
                "file": next(iter(mine.values()))[0],
                "count": len(mine),
                "scored": len(firsts),
                "text": texts.most_common(1)[0][0] if texts else "",
                "runs": sorted(mine),
                "attempts": [str(tried[run]) for run in sorted(mine)],
                "shows": [
                    _shown(spec.root / study.path / run, tried[run], name)
                    for run in sorted(mine)
                ],
                "intents": [
                    str(i["id"])
                    for i in study.intent
                    if i["unit"] == found.unit and name in i["evaluations"]
                ],
            }
        )
    return rows


def _material(spec: RegenSpec, directory: Path) -> dict[str, object]:
    """What the suggestions are made from: the facts of the study and of the records."""
    root = spec.root.resolve()
    study = read_study(spec, directory)
    failing = _failing_rows(spec, study)
    gaps = {
        v["unit"]
        for v in study.verdicts
        if v["verdict"] == "gap" and study.gate == "complete"
    }
    if not gaps and not failing:
        raise ConfigurationError(
            f"{study.path}: nothing to suggest for: "
            + (
                "no survivor has the verdict gap"
                if study.gate == "complete"
                else f"the gate is {study.gate}"
                + (f" ({study.gate_note})" if study.gate_note else "")
            )
            + ", and no evaluation fails in the first scored candidate of half the runs"
        )
    inputs = [f"{study.path}/gate/verdicts.toml"] * bool(gaps)
    inputs += [m["file"] for m in study.mutation if m["unit"] in gaps]
    material: dict[str, list] = {
        "intent": [],
        "mutant": [],
        "rebuild": [],
        "failing": failing,
        "candidate": [],
    }
    for unit in sorted(gaps | {row["unit"] for row in failing}):
        found = resolve_unit(spec, unit)
        if unit in gaps:
            material["mutant"] += _mutant_rows(spec, study, unit)
        material["intent"] += _intent_rows(spec, unit)
        inputs.append(found.source.resolve().relative_to(root).as_posix())
        inputs += [found.path, *found.evaluations]
        for run in study.runs:
            if run["unit"] != unit:
                continue
            folder = f"{study.path}/{run['name']}"
            kept = run["module_file"] if run["accepted"] is True else ""
            files = {"rebuild": [kept] * bool(kept and unit in gaps)}
            if any(row["unit"] == unit for row in failing):
                files["candidate"] = sorted(
                    p.name
                    for p in (root / folder).glob(f"{Path(found.path).stem}-*.py")
                )
            for key, names in files.items():
                material[key] += [
                    {
                        "unit": unit,
                        "run": run["name"],
                        "path": f"{folder}/{name}",
                        "sha256": sha256(root / folder / name),
                    }
                    for name in names
                ]
    if dirty := _git.status_entries(root, [study.path, *inputs]):
        raise ConfigurationError(
            f"{dirty[0][1]}: not committed; commit the study and the records first"
        )
    return {
        "study": study.path,
        "commit": _git.commit_of(root),
        "input": [{"path": p, "sha256": sha256(root / p)} for p in inputs],
        **material,
    }


def _code_problem(code: str, target: str) -> str:
    """Why the code is no evaluation that may run, or the empty string."""
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        return f"does not parse ({exc.msg})"
    body = tree.body
    if len(body) != 1 or not isinstance(body[0], ast.FunctionDef):
        return "is not one function"
    if not body[0].name.startswith("test_"):
        return "has a name that does not start with test_"
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            return "imports something"
        name = getattr(node, "attr", None) or getattr(node, "id", "")
        if isinstance(name, str) and name.startswith("_") and name != "_":
            return f"uses the private name {name}"
    taken = {getattr(node, "name", "") for node in ast.parse(target).body}
    if body[0].name in taken:
        return f"has the name of something in its file, {body[0].name}"
    return ""


def _failing_line(output: str) -> str:
    """The line of a test that fails in the output of pytest, with what pytest says."""
    parts = [
        found[1].strip()
        for pattern in (r"(?m)^>\s+(.+)$", r"(?m)^E\s+(.+)$")
        if (found := re.search(pattern, output))
    ]
    return "; ".join(dict.fromkeys(parts)) or output.strip().splitlines()[0]


_COPIED = shutil.ignore_patterns("__pycache__", "*.pyc", ".pytest_cache", "sealed")


def _sentence(
    spec: RegenSpec, data: Mapping[str, object], row: Mapping[str, object]
) -> improve.Result:
    """The check of a suggested sentence: the patch is applied in a copy of the records,
    the sources and the tests, and `check`, the bundle and `stale` are read there."""
    unit = str(row["unit"])
    found = resolve_unit(spec, unit)
    root = spec.root.resolve()
    record = found.source.resolve().relative_to(root).as_posix()
    rows = {
        key: [r for r in data.get(key, []) if r["unit"] == unit]  # type: ignore[attr-defined]
        for key in ("intent", "failing", "candidate")
    }
    if row["intent"] not in [r["id"] for r in rows["intent"]]:
        return improve.Result(f"names no intent item of {unit}")
    if row["id"] not in [r["evaluation"] for r in rows["failing"]]:
        return improve.Result(f"names {row['id']}, which is no failing evaluation")
    old = {p: (root / p).read_text(encoding="utf-8") for p in (record, found.path)}
    try:
        new = improve.patched(old, str(row["code"]))
    except ValueError as exc:
        return improve.Result(str(exc))
    if len(new) != 1:
        return improve.Result(f"changes {len(new)} files and not one")
    sources = [old[found.path]] + [
        (root / r["path"]).read_text(encoding="utf-8", errors="replace")
        for r in rows["candidate"]
    ]
    bundle = build_context(spec, unit)
    if why := improve.sentence_fault(record, old, new, sources, bundle):
        return improve.Result(why)
    with tempfile.TemporaryDirectory(prefix="babregen-sentence-") as tmp:
        work = Path(tmp)
        tops = {"regen", Path(found.path).parts[0]}
        for top in sorted(tops | {Path(e).parts[0] for e in found.evaluations}):
            shutil.copytree(root / top, work / top, ignore=_COPIED)
        before = {(f.id, f.path, f.message) for f in run_checks(load_spec(work))}
        for path, text in new.items():
            (work / path).write_text(text, encoding="utf-8")
        try:
            after = load_spec(work)
        except SpecError as exc:
            return improve.Result(f"leaves records that cannot be loaded ({exc})")
        for f in run_checks(after):
            # the archived runs judged the records and the docstrings as they were
            if f.id in ("PROV08", "PROV09"):
                continue
            if (f.id, f.path, f.message) not in before:
                return improve.Result(f"gives the finding {f.id}: {f.message}")
        if build_context(after, unit) == bundle:
            return improve.Result("changes nothing that a generator reads")
        nodes = {name: nodes for name, (_, nodes) in recorded_nodes(after).items()}
        stale = tuple(s.unit for s in stale_units(after, nodes))
    return improve.Result("", stale=stale)


def _checker(spec: RegenSpec, timeout: float) -> improve.Checker:
    """The check of a suggestion: an evaluation is run (`mutation.kills`), a sentence is
    applied in a copy (`_sentence`)."""

    def check(data: Mapping[str, object], row: Mapping[str, object]) -> improve.Result:
        from babregen.mutation import kills

        if row["kind"] == "sentence":
            return _sentence(spec, data, row)
        unit, code = str(row["unit"]), str(row["code"])
        rows = {
            key: [r for r in data.get(key, []) if r["unit"] == unit]  # type: ignore[attr-defined]
            for key in ("intent", "mutant", "rebuild")
        }
        path = next(
            (r["path"] for r in rows["intent"] if r["id"] == row["intent"]), None
        )
        if path is None:
            return improve.Result(f"names no intent item of {unit}")
        ids = [r["id"] for r in rows["mutant"]]
        claimed = list(row["kills"])  # type: ignore[call-overload]
        if unknown := [i for i in claimed if i not in ids]:
            return improve.Result(f"claims {', '.join(unknown)}, which is no gap")
        if why := _code_problem(code, (spec.root / path).read_text(encoding="utf-8")):
            return improve.Result(why)
        name = ast.parse(code).body[0].name  # type: ignore[attr-defined]
        failed = kills(
            spec,
            unit,
            ids,
            f"{path}::{name}",
            code=code,
            modules={
                r["run"]: (spec.root / r["path"]).read_text(encoding="utf-8")
                for r in rows["rebuild"]
            },
            timeout=timeout,
        )
        if failed["original"]:
            return improve.Result("fails with the original module")
        if survive := [i for i in claimed if not failed[i]]:
            return improve.Result(f"does not kill {', '.join(survive)}")
        killed = tuple(i for i in ids if failed[i])
        if not killed:
            return improve.Result("kills no mutant")
        fails = tuple(
            (str(r["run"]), _failing_line(failed[r["run"]]))
            for r in rows["rebuild"]
            if failed[r["run"]]
        )
        count = len(rows["rebuild"])
        return improve.Result("", killed, count - len(fails), count, fails)

    return check


# ---------------------------------------------------------------------------- the steps


def _prepare(args: argparse.Namespace, spec: RegenSpec) -> int:
    if args.dir.resolve().is_relative_to(args.study.resolve()):
        raise ConfigurationError(
            f"{args.dir}: lies in the study, which is only read; give a directory "
            "beside it"
        )
    started = (args.dir / "improve.toml").is_file()
    if started:
        study = formats.load(args.dir / "improve.toml", "improve")["study"]
        if (spec.root / str(study)).resolve() != args.study.resolve():
            raise ConfigurationError(
                f"{args.dir}: holds the suggestions for {study}; give a new directory "
                f"for {args.study}"
            )
    sealed = (args.dir / "seal.toml").is_file()
    page, size, shown, dropped = improve.prepare(
        spec.root,
        args.dir,
        args.proposer,
        _checker(spec, args.timeout),
        None if started else _material(spec, args.study),
        args.rater,
    )
    if sealed:
        print(
            f"{args.dir}: the suggestions are sealed, so the proposer was not asked again "
            "and the page is the one that was built before. For new suggestions give a "
            "directory that does not exist yet."
        )
    print(f"suggestions: {shown} shown, {dropped} failed a check")
    print(f"page: {page.relative_to(spec.root.resolve()).as_posix()} ({size} bytes)")
    print(
        f"next: open the page, answer, and run `babregen improve intake {args.dir} FILE`"
        " with the downloaded file"
    )
    return 0


def _intake(args: argparse.Namespace, spec: RegenSpec) -> int:
    rows = improve.intake(spec.root, args.dir, args.file, _checker(spec, args.timeout))
    for row in rows:
        print(f"{row['item']} {row['kind']} {row['function']}: {row['decision']}")
    print(f"wrote {sum(bool(row['patch']) for row in rows)} patches")
    print(f"next: commit {args.dir}, then `babregen improve apply {args.dir}`")
    return 0


def _check(args: argparse.Namespace, spec: RegenSpec) -> int:
    return print_checked(improve.check(spec.root, args.dir))


def _report(args: argparse.Namespace, spec: RegenSpec) -> int:
    print(improve.report(spec.root, args.dir), end="")
    return 0


def _incomplete(spec: RegenSpec, directory: Path) -> str:
    """Why the study of a directory of suggestions is not complete, or ``""``."""
    data = formats.load(directory / "improve.toml", "improve")
    study = read_study(spec, spec.root / str(data["study"]))
    if study.gate != "complete" and data.get("mutant"):
        return f"the gate is {study.gate}"
    ui = load_ui(spec.root)
    if ui.plan and ui.study_dir == study.path:
        return _open_arms(spec.root, ui.study_dir, ui.plan)
    return ""


def _open_arms(root: Path, study: str, plan: StudyPlan) -> str:
    """The arms of the plan that the stopping rule has not stopped, or ``""``."""
    facts = study_facts(find_results(root, study), study, root, plan)
    blocks = read_deviations(root / study / DEVIATIONS)
    time_up = facts.hours >= plan.limits.hours
    left = [
        (unit, bundle)
        for unit, bundle in plan.arms
        if course(
            outcomes(facts.arms.get((unit, bundle), {}), blocks, unit, bundle),
            plan.limits,
            time_up,
        ).stop
        == "open"
    ]
    if not left:
        return ""
    names = ", ".join(f"{unit} ({bundle})" for unit, bundle in left)
    return (
        f"{len(left)} of the {len(plan.arms)} arms of the plan are still open: {names}"
    )


def _apply(args: argparse.Namespace, spec: RegenSpec) -> int:
    if why := _incomplete(spec, args.dir):
        raise ConfigurationError(f"{args.dir}: the study is not complete: {why}")
    done = improve.apply(spec.root, args.dir)
    for item, commit in done:
        print(f"{item}: committed as {commit[:12]}")
    if not done:
        print("nothing to apply: no accepted suggestion is left to commit")
        return 0
    sys.stdout.flush()
    for command in ("check", "stale"):
        print(f"$ babregen {command}", flush=True)
        subprocess.run(
            [sys.executable, "-m", "babregen", "--root", str(spec.root), command],
            check=False,
        )
    return 0


def _run(args: argparse.Namespace, spec: RegenSpec) -> int:
    try:
        return args.action(args, spec)
    except improve.Failed as failed:
        for problem in failed.problems:
            print(problem)
        return 1


@position(18)
def register(sub: argparse._SubParsersAction) -> None:
    """Add the ``improve`` command with its five subcommands."""
    command = add_command(
        sub,
        "improve",
        _run,
        help="review suggested evaluations and sentences for the findings of a study, "
        "then apply them",
    )
    parts = command.add_subparsers(
        dest="improve_command",
        required=True,
        metavar="STEP",
        help="the step of the review of suggestions",
        parser_class=Parser,
    )

    def step(name: str, action, help: str):  # type: ignore[no-untyped-def]
        parser = parts.add_parser(name, help=help)
        parser.set_defaults(action=action)
        parser.add_argument("dir", type=Path, help="a directory below regen/runs/")
        return parser

    prepare = step(
        "prepare",
        _prepare,
        "let the proposer suggest, check each suggestion and write the page; the "
        "proposer is the program after `--`",
    )
    prepare.add_argument("study", type=Path, help="the directory of the study")
    prepare.add_argument(
        "--rater", metavar="NAME", help="what the field for your name starts with"
    )
    prepare.set_defaults(proposer=[])
    prepare.usage = "%(prog)s [-h] [--rater NAME] dir study -- ARGV [ARGV ...]"
    intake = step("intake", _intake, "take in the answers and write the patches")
    intake.add_argument("file", type=Path, help="the downloaded improve-<hash8>.toml")
    for parser in (prepare, intake):
        parser.add_argument(
            "--timeout",
            type=float,
            default=120.0,
            help="seconds one run of a suggested evaluation may take (default: 120)",
        )
    step("check", _check, "verify the files and the patches")
    step("report", _report, "print what became of each suggestion")
    step("apply", _apply, "apply the accepted patches, one commit for each")
