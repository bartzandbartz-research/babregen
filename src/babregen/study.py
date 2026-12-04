# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""What a study directory holds, as one report: ``babregen report DIR``.

A study is a directory below ``regen/runs/`` in which the steps of a protocol leave their
files. `read_study` reads them by their place:

- ``DIR/<run>/run.toml``: a run of ``babregen local``; one with the protocol ``canary`` is
  a canary;
- ``DIR/controls/<name>/run.toml``: a control scored with ``babregen score``. A name that
  ends in ``-positive`` is expected to be accepted, one that ends in ``-negative`` to be
  rejected; another name carries no expectation;
- ``DIR/mutation/<file>.toml``: a result of ``babregen mutate --out``;
- ``DIR/rescore/<run>/run.toml``: a run scored again with ``babregen rescore --out``;
- ``DIR/gate/`` and ``DIR/coding/``: the review directories of the two human steps.

A part that is missing is "not done", never an error: the report of an unfinished study
says what is left. `report_markdown` and `report_html` give the same sections: the
protocol and the freeze, the controls, the mutation analysis, the runs and their
reproduction, the gate, the coding, the deviations from the protocol that the files show,
the recommendations and the limits. `study_charts` gives the charts of these numbers.

Everything here is deterministic and reads only. The recommendations come from fixed
rules: the consequences of a verdict and of a category are those of
`babregen.review.results`, and every recommendation names the finding it rests on. A
report is no check: it trusts the files, and ``babregen gate check``, ``babregen coding
check`` and ``babregen rescore`` verify them. `model_summary` wraps a text that a language
model wrote from the report, so that a reader sees who wrote it and which of its numbers
the report does not hold; the model is called elsewhere (``babregen.drivers``).
"""

from __future__ import annotations

import hashlib
import re
import tomllib
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from html import escape
from pathlib import Path

from babregen._git import run as _git_run
from babregen._tools import ConfigurationError
from babregen.figures import Chart, Series, chart_svg
from babregen.review import vocab
from babregen.review.results import CATEGORY_ACTIONS, VERDICT_ACTIONS
from babregen.spec import RegenSpec

__all__ = [
    "ModelSummary",
    "Recommendation",
    "Study",
    "model_summary",
    "read_study",
    "report_html",
    "report_markdown",
    "study_charts",
]

Row = Mapping[str, object]


@dataclass(frozen=True)
class Recommendation:
    """One thing to do after a study, and the finding it rests on.

    Attributes:
        place (str): Where the change is due: ``specification``, ``generator``,
            ``harness`` (the words of `babregen.review.results.PLACES`), ``study`` for a
            step of the study that is left, or ``report`` for a statement that the
            written results need.
        finding (str): What the files show.
        action (str): What the maintainer can do.
        where (str): The files or the command that the action concerns.

    Examples:
        ```{python}
        from babregen.study import Recommendation

        print(Recommendation("study", "3 survivors have no verdict", "run the gate",
                             "babregen gate start").place)
        ```
    """

    place: str
    finding: str
    action: str
    where: str


@dataclass(frozen=True)
class Study:
    """The numbers of a study directory, as `read_study` found them.

    The rows are mappings with the keys named below; a value that the files do not give
    is ``""`` or None.

    Attributes:
        path (str): The directory, relative to the project root.
        protocol (Mapping[str, object]): ``record`` (the id of the protocol record of the
            runs), ``title``, ``approved_by``, ``status``, ``base`` (the base commits of
            the runs, the controls and the mutation analysis), ``tags`` (the tags on the
            first base commit), ``versions`` (the babregen versions), ``models`` (pairs of
            model and hash), ``context_lengths``, ``started`` and ``finished`` (the first
            and the last time of a run).
        controls (tuple[Mapping[str, object], ...]): ``name``, ``unit``, ``accepted``,
            ``expected`` (True, False or None).
        mutation (tuple[Mapping[str, object], ...]): ``unit``, ``planted``, ``killed``,
            ``survivors`` (the ids), ``evaluations``, ``file``.
        canaries (tuple[Mapping[str, object], ...]): ``name``, ``status``.
        runs (tuple[Mapping[str, object], ...]): ``name``, ``unit``, ``seed``,
            ``status``, ``accepted`` (None without a verdict), ``attempts``,
            ``reproduction`` (``reproduced``, ``differs``, ``not done`` or ``-``).
        gate (str): ``not done``, ``open`` or ``complete``.
        verdicts (tuple[Mapping[str, object], ...]): ``unit``, ``id``, ``verdict``.
        coding (str): ``not done``, ``open`` or ``complete``.
        categories (tuple[Mapping[str, object], ...]): ``run``, ``unit``, ``category``,
            ``confidence``.
        deviations (tuple[str, ...]): What the files show against the protocol.
        recommendations (tuple[Recommendation, ...]): What follows, from fixed rules.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import load_spec, make_sample_repo
        from babregen.study import read_study

        with TemporaryDirectory() as tmp:
            root = make_sample_repo(Path(tmp) / "demo")
            (root / "regen" / "runs" / "study").mkdir(parents=True)
            study = read_study(load_spec(root), root / "regen" / "runs" / "study")
            print(study.path, study.gate, study.coding, len(study.runs))
        ```
    """

    path: str
    protocol: Row
    controls: tuple[Row, ...]
    mutation: tuple[Row, ...]
    canaries: tuple[Row, ...]
    runs: tuple[Row, ...]
    gate: str
    verdicts: tuple[Row, ...]
    coding: str
    categories: tuple[Row, ...]
    deviations: tuple[str, ...]
    recommendations: tuple[Recommendation, ...]


@dataclass(frozen=True)
class ModelSummary:
    """A summary of a report that a language model wrote, with what a reader must know.

    Attributes:
        model (str): The identifier of the model.
        seed (int): The seed of the request.
        text (str): The summary as the model wrote it, without surrounding blank lines.
        report_sha256 (str): The SHA-256 of the report text that the model got.
        unknown_numbers (tuple[str, ...]): The numbers of `text` that do not occur in
            the report, in the order of their first use.

    Examples:
        ```{python}
        from babregen.study import model_summary

        summary = model_summary("# Report\\n\\n11 runs, 9 accepted.\\n",
                                "Of 11 runs 9 were accepted, that is 82%.", "m", 1)
        print(summary.unknown_numbers)
        ```
    """

    model: str
    seed: int
    text: str
    report_sha256: str
    unknown_numbers: tuple[str, ...]


# ---------------------------------------------------------------------------- reading


def _toml(path: Path) -> dict[str, object]:
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as exc:
        raise ConfigurationError(f"{path}: is not a TOML file ({exc})") from None


def _table(record: Row, key: str) -> Row:
    value = record.get(key)
    return value if isinstance(value, Mapping) else {}


def _tables(record: Row, key: str) -> list[Row]:
    value = record.get(key)
    if not isinstance(value, list):
        return []
    return [v for v in value if isinstance(v, Mapping)]


def _full_unit(spec: RegenSpec, name: str) -> str:
    """The dotted name of the unit that a run names by a suffix; `name` if none fits."""
    found = [u for u in spec.units if u == name or u.endswith("." + name)]
    return found[0] if len(found) == 1 else name


def _records(directory: Path) -> list[tuple[str, dict[str, object]]]:
    """The ``run.toml`` of every directory directly below `directory`, by name."""
    if not directory.is_dir():
        return []
    return [
        (path.parent.name, _toml(path)) for path in sorted(directory.glob("*/run.toml"))
    ]


def _tags(root: Path, commit: str) -> tuple[str, ...]:
    try:
        done = _git_run(root, "tag", "--points-at", commit)
    except ConfigurationError:
        return ()
    return tuple(sorted(done.stdout.split())) if done.returncode == 0 else ()


def _cited_at(root: Path, commit: str, record: str) -> bool | None:
    """Whether the records at `commit` name `record`; None if git cannot say.

    The architecture and the unit records are searched for the id as a quoted string,
    which is how a ``decisions`` array holds it.
    """
    try:
        done = _git_run(
            root,
            "grep",
            "-q",
            "-F",
            f'"{record}"',
            commit,
            "--",
            "regen/architecture.toml",
            "regen/units",
        )
    except ConfigurationError:
        return None
    return {0: True, 1: False}.get(done.returncode)


def _expected(name: str) -> bool | None:
    if name.endswith("-positive"):
        return True
    if name.endswith("-negative"):
        return False
    return None


def _reproduction(run: Row, again: Row | None) -> str:
    if run.get("status") != "completed" or "accepted" not in run or "final" not in run:
        return "-"
    if again is None:
        return "not done"
    same = again.get("accepted") == run["accepted"] and _table(again, "final").get(
        "sha256"
    ) == _table(run, "final").get("sha256")
    return "reproduced" if same else "differs"


def read_study(spec: RegenSpec, directory: Path | str) -> Study:
    """Read a study directory (see the module text for the places of the files).

    The function reads TOML files and asks git for the tags of the base commit and for
    ``regen/architecture.toml`` at that commit. Without git, or outside a repository,
    these two facts are left out. Nothing is written and no command is run.

    Args:
        spec: The loaded spec; its root is the project.
        directory: The study directory.

    Returns:
        Study: The numbers, the deviations and the recommendations.

    Raises:
        ConfigurationError: If `directory` is no directory, or a file in one of the
            places is not a TOML file.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import load_spec, make_sample_repo
        from babregen.study import read_study

        with TemporaryDirectory() as tmp:
            root = make_sample_repo(Path(tmp) / "demo")
            runs = root / "regen" / "runs" / "study"
            (runs / "mutation").mkdir(parents=True)
            (runs / "mutation" / "calc.toml").write_text(
                'unit = "samplepkg.core.calc"\\nplanted = 2\\nkilled = 1\\n'
                '[[mutant]]\\nid = "M001"\\nkilled = true\\n'
                '[[mutant]]\\nid = "M002"\\nkilled = false\\n'
            )
            study = read_study(load_spec(root), runs)
            print(study.mutation[0]["survivors"])
            for item in study.recommendations:
                print(item.place, "-", item.finding)
        ```
    """
    path = Path(directory)
    if not path.is_dir():
        raise ConfigurationError(f"{directory}: is not a directory")
    root = spec.root.resolve()
    try:
        rel = path.resolve().relative_to(root).as_posix()
    except ValueError:
        rel = path.as_posix()

    again = dict(_records(path / "rescore"))
    runs: list[dict[str, object]] = []
    canaries: list[dict[str, object]] = []
    raw: list[Row] = []
    for name, record in _records(path):
        if record.get("protocol") == "canary":
            canaries.append({"name": name, "status": record.get("status", "")})
            raw.append(record)
            continue
        if record.get("protocol") == "score":
            continue  # a candidate scored by hand is no run of the generator
        raw.append(record)
        runs.append(
            {
                "name": name,
                "unit": _full_unit(spec, str(record.get("unit", ""))),
                "seed": _table(record, "generator").get("seed", ""),
                "status": record.get("status", ""),
                "accepted": record.get("accepted"),
                "attempts": len(_tables(record, "attempt")),
                "reproduction": _reproduction(record, again.get(name)),
            }
        )

    controls = []
    for name, record in _records(path / "controls"):
        raw.append(record)
        controls.append(
            {
                "name": name,
                "unit": _full_unit(spec, str(record.get("unit", ""))),
                "accepted": record.get("accepted"),
                "expected": _expected(name),
            }
        )

    mutation = []
    dirty = []
    bases = Counter(str(_table(r, "base").get("commit", "")) for r in raw)
    files = sorted((path / "mutation").glob("*.toml")) if path.is_dir() else []
    for file in files:
        record = _toml(file)
        if "unit" not in record:
            continue
        bases[str(record.get("base", ""))] += 1
        if record.get("dirty"):
            dirty.append(file.name)
        mutation.append(
            {
                "unit": str(record["unit"]),
                "planted": record.get("planted", 0),
                "killed": record.get("killed", 0),
                "survivors": tuple(
                    str(m.get("id", ""))
                    for m in _tables(record, "mutant")
                    if not m.get("killed")
                ),
                "evaluations": tuple(record.get("evaluations", ())),  # type: ignore[arg-type]
                "file": f"{rel}/mutation/{file.name}",
            }
        )
    bases.pop("", None)

    gate, verdicts = "not done", []
    if (path / "gate").is_dir():
        gate = "open"
        if (path / "gate" / "verdicts.toml").is_file():
            gate = "complete"
            for verdict in _tables(_toml(path / "gate" / "verdicts.toml"), "verdict"):
                verdicts.append(
                    {
                        "unit": str(verdict.get("unit", "")),
                        "id": str(verdict.get("id", "")),
                        "verdict": str(verdict.get("verdict", "")),
                    }
                )

    coding, categories = "not done", []
    units_of = {str(r["name"]): str(r["unit"]) for r in runs}
    if (path / "coding").is_dir():
        coding = "open"
        if (path / "coding" / "answers-final.toml").is_file():
            coding = "complete"
            answers = _toml(path / "coding" / "answers-final.toml")
            for answer in _tables(answers, "run"):
                name = str(answer.get("name", ""))
                categories.append(
                    {
                        "run": name,
                        "unit": units_of.get(name, ""),
                        "category": str(answer.get("category", "")),
                        "confidence": str(answer.get("confidence", "")),
                    }
                )

    generators = [_table(r, "generator") for r in raw if "generator" in r]
    records = sorted(
        {str(r["protocol_record"]) for r in raw if r.get("protocol_record")}
    )
    decision = spec.decisions.get(records[0]) if len(records) == 1 else None
    first_base = bases.most_common(1)[0][0] if bases else ""
    times = sorted(str(r[k]) for r in raw for k in ("started", "finished") if r.get(k))
    protocol: dict[str, object] = {
        "record": ", ".join(records),
        "title": decision.title if decision else "",
        "approved_by": decision.approved_by if decision else "",
        "status": decision.status if decision else "",
        "base": tuple(sorted(bases)),
        "tags": _tags(root, first_base) if first_base else (),
        "versions": tuple(
            sorted(
                {str(r["babregen_version"]) for r in raw if r.get("babregen_version")}
            )
        ),
        "models": tuple(
            sorted(
                {
                    (str(g.get("model", "")), str(g.get("model_sha256", "")))
                    for g in generators
                }
            )
        ),
        "context_lengths": tuple(
            sorted(
                {str(g["context_length"]) for g in generators if "context_length" in g}
            )
        ),
        "started": times[0] if times else "",
        "finished": times[-1] if times else "",
    }

    cited = (
        _cited_at(root, first_base, records[0])
        if first_base and len(records) == 1
        else None
    )
    cited_now = len(records) == 1 and (
        records[0] in spec.architecture.decisions
        or any(
            records[0] in item.decisions
            for unit in spec.units.values()
            for item in unit.intent
        )
    )
    study = Study(
        path=rel,
        protocol=protocol,
        controls=tuple(controls),
        mutation=tuple(mutation),
        canaries=tuple(canaries),
        runs=tuple(runs),
        gate=gate,
        verdicts=tuple(verdicts),
        coding=coding,
        categories=tuple(categories),
        deviations=(),
        recommendations=(),
    )
    deviations = _deviations(study, records, decision is not None, cited, cited_now)
    deviations += [
        f"the mutation analysis of {name} ran on a working tree with changes "
        "(dirty = true)"
        for name in dirty
    ]
    study = _with(study, deviations=tuple(deviations))
    return _with(study, recommendations=tuple(_recommendations(spec, study)))


def _with(study: Study, **changes: object) -> Study:
    fields = {name: getattr(study, name) for name in study.__dataclass_fields__}
    return Study(**{**fields, **changes})  # type: ignore[arg-type]


# ------------------------------------------------------------------- rules: deviations


def _verdict_runs(study: Study) -> list[Row]:
    return [r for r in study.runs if r["status"] == "completed"]


def _rejected(study: Study) -> list[Row]:
    return [r for r in _verdict_runs(study) if r["accepted"] is False]


def _survivors(study: Study) -> list[tuple[str, str]]:
    return [(str(m["unit"]), s) for m in study.mutation for s in m["survivors"]]  # type: ignore[union-attr]


def _deviations(
    study: Study,
    records: Sequence[str],
    record_found: bool,
    cited: bool | None,
    cited_now: bool,
) -> list[str]:
    found: list[str] = []
    protocol = study.protocol
    if study.runs and not records:
        found.append("no run names a protocol record")
    if len(records) > 1:
        found.append(
            f"the runs name {len(records)} protocol records: {', '.join(records)}"
        )
    if len(records) == 1 and not record_found:
        found.append(
            f"the protocol record `{records[0]}` is not in regen/decisions/ of the project"
        )
    approved = str(protocol["approved_by"])
    if record_found and (
        not approved.strip() or re.fullmatch(r"<.*>", approved.strip())
    ):
        found.append(
            f"the protocol record `{records[0]}` has no approver: approved_by is "
            f"`{approved}`, a placeholder"
        )
    if len(records) == 1 and record_found and cited is False:
        found.append(
            f"no record cited the protocol record `{records[0]}` at the base commit of "
            "the runs"
            + (
                "; it is cited now, so the citation was added later"
                if cited_now
                else ""
            )
        )
    for key, what in (
        ("base", "base commits"),
        ("versions", "versions of babregen"),
        ("models", "generators (model and hash)"),
        ("context_lengths", "context lengths"),
    ):
        values = protocol[key]
        if len(values) > 1:  # type: ignore[arg-type]
            shown = ", ".join(
                v[:12] if isinstance(v, str) else " ".join(v)[:60]
                for v in values  # type: ignore[union-attr]
            )
            found.append(f"the files name {len(values)} {what}: {shown}")  # type: ignore[arg-type]
    seeds: dict[tuple[str, str], list[str]] = {}
    for run in _verdict_runs(study):
        seeds.setdefault((str(run["unit"]), str(run["seed"])), []).append(
            str(run["name"])
        )
    for (unit, seed), names in sorted(seeds.items()):
        if len(names) > 1:
            found.append(
                f"{unit}, seed {seed}: {len(names)} completed runs ({', '.join(names)}). "
                "A protocol that repeats only aborted runs must name this repetition"
            )
    if study.runs and not study.canaries:
        found.append("the runs have no canary")
    for canary in study.canaries:
        if canary["status"] != "completed":
            found.append(f"the canary {canary['name']} is {canary['status']}")
    for control in study.controls:
        expected = control["expected"]
        if expected is not None and control["accepted"] is not expected:
            found.append(
                f"the control {control['name']} is "
                f"{_verdict(control['accepted'])}, expected was {_verdict(expected)}"
            )
    for run in study.runs:
        if run["reproduction"] == "differs":
            found.append(
                f"the run {run['name']} is not reproduced by its rescored copy"
            )
    if study.gate == "complete":
        judged = {(v["unit"], v["id"]) for v in study.verdicts}
        missing = [f"{u} {i}" for u, i in _survivors(study) if (u, i) not in judged]
        if missing and study.mutation:
            found.append(
                f"survivors of the mutation files have no verdict: {', '.join(missing)}"
            )
    if study.coding == "complete":
        coded = {c["run"] for c in study.categories}
        missing = [str(r["name"]) for r in _rejected(study) if r["name"] not in coded]
        if missing:
            found.append(f"rejected runs have no category: {', '.join(missing)}")
    return found


# -------------------------------------------------------------- rules: recommendations


def _verdict(accepted: object) -> str:
    return {True: "accepted", False: "rejected"}.get(accepted, "without a verdict")  # type: ignore[arg-type]


def _unit_files(spec: RegenSpec, unit: str, place: str) -> str:
    known = spec.units.get(unit)
    if place == "specification" and known is not None:
        files = [Path(known.source).name, *known.evaluations]
        return "regen/units/" + ", ".join(files)
    if place == "generator":
        return "the options of `babregen local` in the protocol record"
    if place == "harness":
        return "the driver or the judge (report it to babregen)"
    return "-"


def _recommendations(spec: RegenSpec, study: Study) -> list[Recommendation]:
    found: list[Recommendation] = []
    path = study.path
    for control in study.controls:
        expected = control["expected"]
        if expected is not None and control["accepted"] is not expected:
            found.append(
                Recommendation(
                    "harness",
                    f"the control {control['name']} is {_verdict(control['accepted'])}, "
                    f"expected was {_verdict(expected)}",
                    "do not use a verdict of this study until the control behaves as "
                    "expected: the evaluations or the judge are not what the protocol "
                    "assumes",
                    f"{path}/controls/{control['name']}/",
                )
            )
    differs = [str(r["name"]) for r in study.runs if r["reproduction"] == "differs"]
    if differs:
        found.append(
            Recommendation(
                "harness",
                f"{len(differs)} runs are not reproduced: {', '.join(differs)}",
                "do not use these verdicts; `babregen rescore` names what differs",
                f"babregen rescore {path}",
            )
        )
    open_runs = [str(r["name"]) for r in study.runs if r["reproduction"] == "not done"]
    if open_runs:
        found.append(
            Recommendation(
                "study",
                f"{len(open_runs)} runs with a verdict were not scored again",
                "score the final candidates again and keep the result",
                f"babregen rescore {path} --out {path}/rescore",
            )
        )
    survivors = _survivors(study)
    if survivors and study.gate != "complete":
        found.append(
            Recommendation(
                "study",
                f"{len(survivors)} surviving mutants have no verdict (the gate is "
                f"{study.gate})",
                "give every survivor a verdict; until then the mutation score says "
                "nothing about unguarded promises",
                (
                    f"babregen gate start {path}/gate"
                    if study.gate == "not done"
                    else f"babregen gate check {path}/gate"
                ),
            )
        )
    for word in vocab.names(vocab.VERDICTS):
        members = [v for v in study.verdicts if v["verdict"] == word]
        action = VERDICT_ACTIONS.get(word)
        if not members or action is None or action.place == "nowhere":
            continue
        for unit in sorted({str(v["unit"]) for v in members}):
            ids = [str(v["id"]) for v in members if v["unit"] == unit]
            found.append(
                Recommendation(
                    action.place,
                    f"verdict {word} for {len(ids)} mutants of {unit} "
                    f"({', '.join(ids)}): {action.says}",
                    action.action,
                    _unit_files(spec, unit, action.place),
                )
            )
    rejected = _rejected(study)
    if rejected and study.coding != "complete":
        found.append(
            Recommendation(
                "study",
                f"{len(rejected)} rejected runs have no category (the coding is "
                f"{study.coding})",
                "code every rejected run; a rejection without a category does not "
                "say where a change is due",
                (
                    f"babregen coding start {path}/coding RUN..."
                    if study.coding == "not done"
                    else f"babregen coding check {path}/coding"
                ),
            )
        )
    for word in vocab.names(vocab.CATEGORIES):
        members = [c for c in study.categories if c["category"] == word]
        action = CATEGORY_ACTIONS.get(word)
        if not members or action is None:
            continue
        for unit in sorted({str(c["unit"]) for c in members}):
            names = [str(c["run"]) for c in members if c["unit"] == unit]
            found.append(
                Recommendation(
                    action.place,
                    f"category {word} for {len(names)} rejected runs of "
                    f"{unit or 'an unknown unit'} ({', '.join(names)}): {action.says}",
                    action.action,
                    _unit_files(spec, unit, action.place),
                )
            )
    if study.deviations:
        found.append(
            Recommendation(
                "report",
                f"the files show {len(study.deviations)} deviations from the protocol",
                "name each of them where the results are written up, with its reason; "
                "do not delete a run and do not move a tag",
                "the section Deviations of this report",
            )
        )
    return found


# -------------------------------------------------------------------------- the charts


def _units(study: Study) -> tuple[str, ...]:
    names = {str(r["unit"]) for r in study.runs} | {
        str(m["unit"]) for m in study.mutation
    }
    return tuple(sorted(names))


def _short(units: Sequence[str]) -> tuple[str, ...]:
    """The last part of each dotted name, if the parts are distinct."""
    short = tuple(u.rsplit(".", 1)[-1] for u in units)
    return short if len(set(short)) == len(units) else tuple(units)


def study_charts(study: Study) -> dict[str, Chart]:
    """The charts of a study, by the name of their file.

    ``runs`` counts the runs of each unit as accepted, rejected and aborted. ``attempts``
    counts the completed runs by the number of attempts they made. ``mutation`` counts
    the mutants of each unit as killed and surviving. ``verdicts`` counts the verdicts of
    the gate and ``categories`` the categories of the coding, by unit. A chart of a part
    that is not done has no bar and says "no data".

    Args:
        study: The study.

    Returns:
        dict[str, Chart]: The five charts, in the order of the report.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import load_spec, make_sample_repo
        from babregen.study import read_study, study_charts

        with TemporaryDirectory() as tmp:
            root = make_sample_repo(Path(tmp) / "demo")
            (root / "regen" / "runs" / "study").mkdir(parents=True)
            study = read_study(load_spec(root), root / "regen" / "runs" / "study")
            for name, chart in study_charts(study).items():
                print(name, "-", chart.title)
        ```
    """
    units = _units(study)
    short = _short(units)

    def count(rows: Sequence[Row], unit: str, **where: object) -> int:
        return sum(
            1
            for r in rows
            if r["unit"] == unit and all(r[k] == v for k, v in where.items())
        )

    completed = _verdict_runs(study)
    most = max([int(r["attempts"]) for r in completed] or [0])  # type: ignore[call-overload]
    tries = tuple(range(1, most + 1))
    verdict_words = tuple(vocab.names(vocab.VERDICTS))
    category_words = tuple(vocab.names(vocab.CATEGORIES))
    return {
        "runs": Chart(
            "Runs of the generator by verdict",
            "unit",
            "runs",
            short,
            (
                Series(
                    "accepted",
                    tuple(count(completed, u, accepted=True) for u in units),
                ),
                Series(
                    "rejected",
                    tuple(count(completed, u, accepted=False) for u in units),
                ),
                Series(
                    "aborted or without a module",
                    tuple(
                        sum(
                            1
                            for r in study.runs
                            if r["unit"] == u
                            and (r["status"] != "completed" or r["accepted"] is None)
                        )
                        for u in units
                    ),
                ),
            ),
        ),
        "attempts": Chart(
            "Completed runs by the attempts they made",
            "attempts",
            "runs",
            tuple(str(n) for n in tries),
            (
                Series(
                    "accepted",
                    tuple(
                        sum(
                            1 for r in completed if r["attempts"] == n and r["accepted"]
                        )
                        for n in tries
                    ),
                ),
                Series(
                    "rejected",
                    tuple(
                        sum(
                            1
                            for r in completed
                            if r["attempts"] == n and r["accepted"] is False
                        )
                        for n in tries
                    ),
                ),
            ),
        ),
        "mutation": Chart(
            "Mutants by outcome",
            "unit",
            "mutants",
            _short([str(m["unit"]) for m in study.mutation]),
            (
                Series("killed", tuple(int(m["killed"]) for m in study.mutation)),  # type: ignore[call-overload]
                Series(
                    "survived",
                    tuple(len(m["survivors"]) for m in study.mutation),  # type: ignore[arg-type]
                ),
            ),
        ),
        "verdicts": Chart(
            "Verdicts of the gate on the surviving mutants",
            "verdict",
            "survivors",
            verdict_words,
            tuple(
                Series(
                    name,
                    tuple(count(study.verdicts, u, verdict=w) for w in verdict_words),
                )
                for u, name in zip(units, short, strict=True)
            ),
        ),
        "categories": Chart(
            "Categories of the coding of the rejected runs",
            "category",
            "rejected runs",
            category_words,
            tuple(
                Series(
                    name,
                    tuple(
                        count(study.categories, u, category=w) for w in category_words
                    ),
                )
                for u, name in zip(units, short, strict=True)
            ),
        ),
    }


# -------------------------------------------------------------------------- the report

_Block = str | list[str] | list[list[str]] | tuple[str, str]
"""A paragraph, a list of items, a table (the first row is the header), or a figure as
the pair of its chart name and its caption."""


def _percent(part: int, whole: int) -> str:
    return f"{100 * part / whole:.1f}%" if whole else "-"


def _sections(study: Study) -> list[tuple[str, list[_Block]]]:
    protocol = study.protocol
    completed = _verdict_runs(study)
    accepted = [r for r in completed if r["accepted"] is True]
    rejected = _rejected(study)
    other = [r for r in study.runs if r not in accepted and r not in rejected]
    units = _units(study)

    def joined(key: str, empty: str = "not known") -> str:
        values: Sequence[object] = protocol[key]  # type: ignore[assignment]
        texts = [
            f"`{v}`" if isinstance(v, str) else f"`{v[0]}`, SHA-256 `{v[1]}`"  # type: ignore[index]
            for v in values
        ]
        return "; ".join(texts) if texts else empty

    head: list[_Block] = [
        [
            ["item", "value"],
            ["study directory", f"`{study.path}`"],
            ["protocol record", f"`{protocol['record']}`" if protocol["record"] else "none"],
            ["title of the record", str(protocol["title"]) or "not known"],
            ["approved by", str(protocol["approved_by"]) or "not known"],
            ["base commit", joined("base")],
            ["tags on the base commit", joined("tags", "none found")],
            ["babregen", joined("versions")],
            ["generator", joined("models", "no run of a generator")],
            ["context length", joined("context_lengths")],
            ["first and last time of a run", (f"{protocol['started'] or '-'} to "
             f"{protocol['finished'] or '-'}")],
        ]
    ]  # fmt: skip

    controls: list[_Block] = (
        [
            [["control", "unit", "expected", "observed", "as expected"]]
            + [
                [
                    str(c["name"]),
                    str(c["unit"]),
                    (
                        "no expectation in the name"
                        if c["expected"] is None
                        else _verdict(c["expected"])
                    ),
                    _verdict(c["accepted"]),
                    (
                        "-"
                        if c["expected"] is None
                        else "yes" if c["accepted"] is c["expected"] else "NO"
                    ),
                ]
                for c in study.controls
            ],
            (
                "A control whose name ends in `-positive` must be accepted and one whose "
                "name ends in `-negative` must be rejected. For any other control the "
                "protocol record states the expectation."
            ),
        ]
        if study.controls
        else [f"Not done: `{study.path}/controls/` holds no scored control."]
    )

    mutation: list[_Block] = (
        [
            [["unit", "mutants", "killed", "survived", "mutation score", "survivors"]]
            + [
                [
                    str(m["unit"]),
                    str(m["planted"]),
                    str(m["killed"]),
                    str(len(m["survivors"])),  # type: ignore[arg-type]
                    _percent(int(m["killed"]), int(m["planted"])),  # type: ignore[call-overload]
                    ", ".join(m["survivors"]) or "-",  # type: ignore[arg-type]
                ]
                for m in study.mutation
            ],
            ("mutation", "Mutants of each unit, killed and surviving."),
        ]
        if study.mutation
        else [
            f"Not done: `{study.path}/mutation/` holds no result of `babregen mutate`."
        ]
    )

    runs: list[_Block]
    if study.runs:
        per_unit = [["unit", "runs", "accepted", "rejected", "aborted or no module",
                     "accepted of completed"]]  # fmt: skip
        for unit in units:
            mine = [r for r in study.runs if r["unit"] == unit]
            if not mine:
                continue
            good = sum(1 for r in mine if r in accepted)
            bad = sum(1 for r in mine if r in rejected)
            per_unit.append(
                [unit, str(len(mine)), str(good), str(bad), str(len(mine) - good - bad),
                 f"{good} of {good + bad}"]
            )  # fmt: skip
        per_unit.append(
            ["all", str(len(study.runs)), str(len(accepted)), str(len(rejected)),
             str(len(other)), f"{len(accepted)} of {len(completed)}"]
        )  # fmt: skip
        reproduced = Counter(str(r["reproduction"]) for r in study.runs)
        runs = [
            per_unit,
            ("runs", "Runs of the generator for each unit, by verdict."),
            ("attempts", "Completed runs by the number of attempts they made."),
            "Canary: "
            + (
                ", ".join(f"`{c['name']}` {c['status']}" for c in study.canaries)
                or "none"
            )
            + ". Reproduction of the runs with a verdict: "
            + f"{reproduced['reproduced']} reproduced, {reproduced['differs']} differ, "
            + f"{reproduced['not done']} not scored again.",
            [["run", "unit", "seed", "status", "verdict", "attempts", "reproduction"]]
            + [
                [
                    str(r["name"]),
                    str(r["unit"]),
                    str(r["seed"]),
                    str(r["status"]),
                    _verdict(r["accepted"]),
                    str(r["attempts"]),
                    str(r["reproduction"]),
                ]
                for r in study.runs
            ],
        ]
    else:
        runs = [f"Not done: `{study.path}/` holds no run of `babregen local`."]

    gate: list[_Block]
    if study.gate == "complete":
        words = vocab.names(vocab.VERDICTS)
        gate = [
            [["unit", *words]]
            + [
                [
                    unit,
                    *(
                        str(
                            sum(
                                1
                                for v in study.verdicts
                                if v["unit"] == unit and v["verdict"] == w
                            )
                        )
                        for w in words
                    ),
                ]
                for unit in sorted({str(v["unit"]) for v in study.verdicts})
            ],
            ("verdicts", "Verdicts of the gate, by unit."),
            [["survivor", "verdict", "what it says"]]
            + [
                [
                    f"{v['unit']} {v['id']}",
                    str(v["verdict"]),
                    (
                        VERDICT_ACTIONS[str(v["verdict"])].says
                        if v["verdict"] in VERDICT_ACTIONS
                        else "-"
                    ),
                ]
                for v in study.verdicts
            ],
            (
                f"`babregen gate report {study.path}/gate` prints every rating in its "
                f"order, and `babregen gate check {study.path}/gate` verifies the files."
            ),
        ]
    elif study.gate == "open":
        gate = [
            (
                f"Open: `{study.path}/gate/` exists and has no `verdicts.toml` yet. "
                f"`babregen gate check {study.path}/gate` prints the stage that is reached."
            )
        ]
    else:
        gate = [
            f"Not done: there is no `{study.path}/gate/`. "
            + (
                f"{len(_survivors(study))} surviving mutants wait for a verdict."
                if _survivors(study)
                else "No mutation file names a survivor."
            )
        ]

    coding: list[_Block]
    if study.coding == "complete":
        coding = [
            [["run", "unit", "category", "confidence", "what it says"]]
            + [
                [
                    str(c["run"]),
                    str(c["unit"]) or "-",
                    str(c["category"]),
                    str(c["confidence"]) or "-",
                    (
                        CATEGORY_ACTIONS[str(c["category"])].says
                        if c["category"] in CATEGORY_ACTIONS
                        else "-"
                    ),
                ]
                for c in study.categories
            ],
            ("categories", "Categories of the coding, by unit."),
            (
                f"`babregen coding report {study.path}/coding` prints the answers of both "
                "stages, and `babregen coding check` verifies the files."
            ),
        ]
    elif study.coding == "open":
        coding = [
            f"Open: `{study.path}/coding/` exists and has no `answers-final.toml` yet."
        ]
    else:
        coding = [
            f"Not done: there is no `{study.path}/coding/`. "
            + (
                f"{len(rejected)} rejected runs wait for a category."
                if rejected
                else "No run was rejected, so the study has no coding."
            )
        ]

    deviations: list[_Block] = (
        [
            (
                "The files show the following against the protocol. The report cannot know "
                "whether the protocol record allows a case; the record decides."
            ),
            list(study.deviations),
        ]
        if study.deviations
        else ["The rules of this report found no deviation in the files."]
    )

    recommendations: list[_Block] = (
        [
            (
                "Each row comes from a fixed rule and names the finding it rests on. The "
                "tool acts on none of them: every change is a decision of the maintainer."
            ),
            [["where a change is due", "finding", "what to do", "files or command"]]
            + [[r.place, r.finding, r.action, r.where] for r in study.recommendations],
        ]
        if study.recommendations
        else [
            (
                "No rule of this report asks for a change: no step is left, and no verdict "
                "and no category names a change in the specification, the generator or the "
                "harness."
            )
        ]
    )

    models = protocol["models"]
    limits: list[_Block] = [
        [
            f"The study has {len(completed)} completed runs of {len(units)} units"
            + (
                f" with {len(models)} generator"  # type: ignore[arg-type]
                + ("" if len(models) == 1 else "s")  # type: ignore[arg-type]
                if models
                else ""
            )
            + ". These are counts, not rates: they say nothing about another model, "
            "another unit or another setting of the generator.",
            (
                "An accepted run passed the durable evaluations of its unit. It says that "
                "the records and the evaluations were enough for this generator and this "
                "seed, not that the module is correct beyond the evaluations."
            ),
            (
                "The mutation score counts the mutants that the tool planted. A survivor "
                "with the verdict `equivalent` or `output` is no gap, and a score below "
                "100% is no defect by itself."
            ),
            (
                "The verdicts of the gate and the categories of the coding are the "
                "judgement of one person. The proposals of a model are proposals."
            ),
            (
                "This report reads the files and trusts them. `babregen gate check`, "
                "`babregen coding check` and `babregen rescore` verify them."
            ),
        ]
    ]
    return [
        ("Protocol and freeze", head),
        ("Controls", controls),
        ("Mutation analysis", mutation),
        ("Runs and reproduction", runs),
        ("Gate on the surviving mutants", gate),
        ("Coding of the rejected runs", coding),
        ("Deviations", deviations),
        ("Recommendations", recommendations),
        ("Limits", limits),
    ]


def _cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


_NOTE = (
    "This section was written by the language model `{model}` (seed {seed}) from the "
    "text of the report above (SHA-256 `{sha}`). It is not part of the deterministic "
    "report and it may be wrong: where it differs from the sections above, they hold."
)


def _summary_tail(summary: ModelSummary) -> str:
    if summary.unknown_numbers:
        return (
            "Numbers of this summary that do not occur in the report: "
            + ", ".join(summary.unknown_numbers)
            + ". Check each of them before it is used."
        )
    return "Every number of this summary occurs in the report."


def report_markdown(
    study: Study, figures: str | None = None, summary: ModelSummary | None = None
) -> str:
    """The report of a study as Markdown.

    The text holds no time of its writing and no absolute path, so the same files give
    the same bytes. With `figures` each chart is shown from ``<figures>/<name>.svg``, a
    path relative to the report. With `summary` a last section holds the text of the
    model between a note that names the model and a line that lists the numbers that the
    report does not hold.

    Args:
        study: The study.
        figures: The directory of the figure files relative to the report, or None to
            show the tables only.
        summary: The summary of a model, or None.

    Returns:
        str: The Markdown text, ending with a line break.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import load_spec, make_sample_repo
        from babregen.study import read_study, report_markdown

        with TemporaryDirectory() as tmp:
            root = make_sample_repo(Path(tmp) / "demo")
            (root / "regen" / "runs" / "study").mkdir(parents=True)
            study = read_study(load_spec(root), root / "regen" / "runs" / "study")
            text = report_markdown(study)
            print("\\n".join(line for line in text.splitlines() if line.startswith("#")))
        ```
    """
    out = [f"# Report of the study `{study.path}`", ""]
    for title, blocks in _sections(study):
        out += [f"## {title}", ""]
        for block in blocks:
            if isinstance(block, str):
                out += [block, ""]
            elif isinstance(block, tuple):
                if figures is not None:
                    out += [f"![{block[1]}]({figures}/{block[0]}.svg)", ""]
            elif block and isinstance(block[0], list):
                rows: list[list[str]] = block  # type: ignore[assignment]
                out.append("| " + " | ".join(_cell(c) for c in rows[0]) + " |")
                out.append("|" + "|".join(":--" for _ in rows[0]) + "|")
                out += [
                    "| " + " | ".join(_cell(c) for c in row) + " |" for row in rows[1:]
                ]
                out.append("")
            else:
                out += [f"- {item}" for item in block] + [""]
    if summary is not None:
        out += [
            "## Summary written by a model",
            "",
            _NOTE.format(
                model=summary.model, seed=summary.seed, sha=summary.report_sha256
            ),
            "",
            summary.text,
            "",
            _summary_tail(summary),
            "",
        ]
    return "\n".join(out)


_STYLE = """
body { font: 15px/1.5 -apple-system, "Segoe UI", Helvetica, Arial, sans-serif;
       color: #111; background: #fff; max-width: 60rem; margin: 2rem auto; padding: 0 1rem; }
h1 { font-size: 1.5rem; } h2 { font-size: 1.15rem; margin-top: 2.2rem;
       border-bottom: 1px solid #999; padding-bottom: .2rem; }
table { border-collapse: collapse; margin: .8rem 0; font-size: .9rem; }
th, td { border: 1px solid #999; padding: .25rem .55rem; text-align: left;
       vertical-align: top; }
th { background: #eee; }
code { font: .88em ui-monospace, Menlo, Consolas, monospace; background: #f2f2f2;
       padding: 0 .2em; }
figure { margin: 1rem 0; } figcaption { font-size: .88rem; color: #333; }
svg { max-width: 100%; height: auto; border: 1px solid #ccc; }
.model { border-left: 4px solid #666; padding-left: 1rem; }
.note { font-size: .9rem; color: #333; }
"""


def _inline(text: str) -> str:
    """Escaped text in which a span between backquotes is code."""
    parts = escape(text).split("`")
    return "".join(
        f"<code>{part}</code>" if i % 2 else part for i, part in enumerate(parts)
    )


def report_html(study: Study, summary: ModelSummary | None = None) -> str:
    """The report of a study as one HTML page with the charts inside.

    The page holds the sections of `report_markdown`, each chart as an SVG element above
    its caption, and the tables with the numbers of the charts. It loads nothing: there
    is no script, no link to a style sheet, a font or an image, so the page can be opened
    from a disk without a network and archived as one file.

    Args:
        study: The study.
        summary: The summary of a model, or None.

    Returns:
        str: The HTML document.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import load_spec, make_sample_repo
        from babregen.study import read_study, report_html

        with TemporaryDirectory() as tmp:
            root = make_sample_repo(Path(tmp) / "demo")
            (root / "regen" / "runs" / "study").mkdir(parents=True)
            study = read_study(load_spec(root), root / "regen" / "runs" / "study")
            page = report_html(study)
            print(page.count("<svg"), "charts,", "<script" in page)
        ```
    """
    charts = study_charts(study)
    title = f"Report of the study {study.path}"
    out = [
        "<!DOCTYPE html>",
        '<html lang="en">',
        "<head>",
        '<meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        f"<title>{escape(title)}</title>",
        f"<style>{_STYLE}</style>",
        "</head>",
        "<body>",
        f"<h1>{_inline(f'Report of the study `{study.path}`')}</h1>",
    ]
    for heading, blocks in _sections(study):
        out.append(f"<h2>{escape(heading)}</h2>")
        for block in blocks:
            if isinstance(block, str):
                out.append(f"<p>{_inline(block)}</p>")
            elif isinstance(block, tuple):
                out.append(
                    f"<figure>\n{chart_svg(charts[block[0]])}"
                    f"<figcaption>{_inline(block[1])}</figcaption>\n</figure>"
                )
            elif block and isinstance(block[0], list):
                rows: list[list[str]] = block  # type: ignore[assignment]
                out.append("<table>")
                out.append(
                    "<tr>"
                    + "".join(f"<th>{_inline(c)}</th>" for c in rows[0])
                    + "</tr>"
                )
                for row in rows[1:]:
                    out.append(
                        "<tr>"
                        + "".join(f"<td>{_inline(c)}</td>" for c in row)
                        + "</tr>"
                    )
                out.append("</table>")
            else:
                out.append("<ul>")
                out += [f"<li>{_inline(str(item))}</li>" for item in block]
                out.append("</ul>")
    if summary is not None:
        note = _NOTE.format(
            model=summary.model, seed=summary.seed, sha=summary.report_sha256
        )
        out.append("<h2>Summary written by a model</h2>")
        out.append(f'<p class="note">{_inline(note)}</p>')
        out.append('<div class="model">')
        for paragraph in re.split(r"\n\s*\n", summary.text):
            out.append(f"<p>{_inline(paragraph)}</p>")
        out.append("</div>")
        out.append(f'<p class="note">{_inline(_summary_tail(summary))}</p>')
    out += ["</body>", "</html>", ""]
    return "\n".join(out)


_NUMBER = re.compile(r"(?<![\w.])\d+(?:[.,]\d+)*(?![\w]|\.\d)")


def model_summary(report: str, text: str, model: str, seed: int) -> ModelSummary:
    """Wrap the summary that a model wrote from `report`.

    The function calls no model. It records the hash of the report that the model got
    and compares the numbers: every number of `text` (digits, with ``.`` or ``,`` inside)
    that does not stand as a number in `report` is listed, so that a reader sees a figure
    that the model made up or computed itself. A number inside a word or an identifier
    (``M003``, ``seed1``) is not looked at.

    Args:
        report: The report text that the model got, without a summary section.
        text: What the model wrote.
        model: The identifier of the model.
        seed: The seed of the request.

    Returns:
        ModelSummary: The summary for `report_markdown` and `report_html`.

    Examples:
        ```{python}
        from babregen.study import model_summary

        report = "| all | 12 | 10 | 2 |\\n28 of 31 mutants were killed (90.3%).\\n"
        summary = model_summary(report, "10 of 12 runs (83%) were accepted.\\n", "m", 3)
        print(summary.unknown_numbers, summary.report_sha256[:8])
        ```
    """
    known = set(_NUMBER.findall(report))
    unknown: list[str] = []
    for number in _NUMBER.findall(text):
        if number not in known and number not in unknown:
            unknown.append(number)
    return ModelSummary(
        model=model,
        seed=seed,
        text=text.strip(),
        report_sha256=hashlib.sha256(report.encode("utf-8")).hexdigest(),
        unknown_numbers=tuple(unknown),
    )
