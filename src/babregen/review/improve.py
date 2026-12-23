# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The review of `babregen improve`: suggestions for the records, accepted one by one.

A proposer writes suggestions. A check without a model runs for each one, and a suggestion
that fails it is not shown. A person accepts, changes or refuses each suggestion on one
offline page. The intake writes one patch for each accepted suggestion, and `apply` commits
each patch alone. No suggestion is planted. The seal, the page, the intake and the check are
those of the gate and the coding (`babregen.review._sealed`), with a draw probability of 0.

The only kind of suggestion is the evaluation: one new test function and the intent item
that names it. The caller gives the facts of the study and the check of a suggestion, since
this module runs no test (see `babregen.commands.improve`).
"""

from __future__ import annotations

import ast
import difflib
import os
import re
import tempfile
import tomllib
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

import babregen._git as _git  # noqa: PLR0402 - the check reads "from babregen import" as the root package
from babregen._tools import ConfigurationError
from babregen.judge import sha256, utc_now
from babregen.review import _engine, _sealed, vocab
from babregen.review._engine import esc
from babregen.review.page import Column, Item, MetaField, PageSpec, Question, details
from babregen.spec import toml_string

__all__ = [
    "Checked",
    "Checker",
    "Failed",
    "Result",
    "apply",
    "check",
    "intake",
    "prepare",
    "report",
]

Checked = _sealed.Checked
"""What `check` found (see `babregen.review.gate.Checked`)."""

Failed = _sealed.Failed
"""Checked content fails: one line for each problem (see `babregen.review.gate.Failed`)."""

_REVIEW = _sealed.Review(
    name="improve",
    ids=("unit", "id"),
    rating_ids=("item",),
    complete=False,
    answer="kind",
    words=vocab.SUGGESTIONS,
    count="items",
    item="suggestion",
    result="decisions.toml",
    rated="rated",
    probability=0.0,
)

_BRIEF = """\
You suggest new evaluations for a unit of regenerative software. improve.toml holds mutants of
a module that survive the evaluations of the unit, each with the reason why a person rated it
as a gap, and the intent items of the unit. An evaluation is a pytest function that guards a
promise of one intent item. It passes with the original module and fails with the mutant.

Write few functions, each for as many mutants as it really kills. A function imports nothing:
it uses the names that its evaluation file imports already. It uses no name that starts with an
underscore, has a new name that starts with test_ and states the behaviour, and asks only for
what the intent item promises. If no intent item promises what the mutant changes, suggest
nothing for that mutant.

For each function give the unit, the id of the first mutant that it kills, the kind
"evaluation", the id of the intent item, all mutants that it kills, the code and one or two
plain sentences as the reason."""
"""The brief that `prepare` writes to BRIEF.md for the proposer."""


@dataclass(frozen=True)
class Result:
    """What the check of one suggested evaluation found.

    Attributes:
        why (str): Why the suggestion fails the check, or the empty string.
        kills (tuple[str, ...]): The mutants that the function kills.
        passes (int): On how many accepted rebuilds of the study it passes.
        rebuilds (int): How many accepted rebuilds it ran on.
        fails (tuple[tuple[str, str], ...]): For each accepted rebuild on which it fails
            the run and the line of the function that fails there.

    Examples:
        ```{python}
        from babregen.review.improve import Result

        print(Result("kills no mutant").why)
        ```
    """

    why: str
    kills: tuple[str, ...] = ()
    passes: int = 0
    rebuilds: int = 0
    fails: tuple[tuple[str, str], ...] = ()


Checker = Callable[[Mapping[str, object], Mapping[str, object]], Result]
"""The check of a suggestion, from the manifest and a row with unit, intent, code and the
claimed kills. A suggestion passes only if every claimed mutant is killed."""


def _normal(code: object) -> str:
    return str(code).replace("\r\n", "\n").strip("\n") + "\n"


def _slot(row: Mapping[str, object]) -> str:
    return f"{row['unit']}:{row['id']}"


def _rows(data: Mapping[str, object], key: str) -> list[dict]:
    return _engine.tables(data, key, optional=True)


def _function(code: str) -> str:
    """The name of the one function of a suggestion, after `check` accepted it."""
    return next(n.name for n in ast.parse(code).body if isinstance(n, ast.FunctionDef))


class _Session(_sealed.Session):
    def __init__(self, root: Path, directory: Path | str, checker: Checker | None):
        path, rel = _engine.review_dir(root, directory)
        manifest = path / "improve.toml"
        if not manifest.is_file():
            raise ConfigurationError(
                f"{rel}: no improve.toml (run `babregen improve prepare`)"
            )
        self.data = _sealed.load(manifest, "improve")
        super().__init__(
            _REVIEW, root.resolve(), path, str(self.data["babregen_version"])
        )
        self.checker = checker
        self.recheck = False
        self.results: dict[str, Result] = {}
        self.items = _rows(self.data, "item")
        self.dropped = _rows(self.data, "dropped")

    @property
    def names(self) -> list[str]:
        return [str(item["id"]) for item in self.items]

    @property
    def asked(self) -> list[str]:
        return [_slot(row) for row in _rows(self.data, "mutant")]

    def members(self, name: str) -> list[str]:
        # the proposal of an item is the one of its first mutant (see `grouped`)
        return next(
            [f"{item['unit']}:{item['kills'][0]}"]
            for item in self.items
            if item["id"] == name
        )

    def grouped(self) -> None:
        if self.items:
            return
        assert self.checker is not None
        honest = _sealed.honest_proposals(self)
        items: list[dict] = []
        dropped: list[dict] = []
        for slot in self.asked:
            if slot not in honest:
                continue
            row = {**honest[slot], "code": _normal(honest[slot]["code"])}
            first = str(row["id"])
            claimed = dict.fromkeys([first, *row.get("kills", ())])
            found = self.checker(self.data, {**row, "kills": tuple(claimed)})
            why = found.why
            if not why and any(
                _function(i["code"]) == _function(row["code"]) for i in items
            ):
                why = "has the name of another suggestion"
            if why:
                dropped.append({"unit": row["unit"], "id": first, "why": why})
                continue
            items.append(
                {
                    "id": f"I{len(items) + 1}",
                    "unit": row["unit"],
                    "kind": row["kind"],
                    "intent": row["intent"],
                    "path": self._intent(row)["path"],
                    "function": _function(row["code"]),
                    "code": row["code"],
                    "reason": row["reason"],
                    # the mutant of the proposal comes first
                    "kills": [first, *(k for k in found.kills if k != first)],
                    "passes": found.passes,
                    "rebuilds": found.rebuilds,
                    "fails_on": [run for run, _ in found.fails],
                    "fails_with": [line for _, line in found.fails],
                }
            )
        if not items:
            self.path(_sealed.SEALED, "proposals.toml").unlink()
            lines = [f"{d['unit']} {d['id']}: {d['why']}" for d in dropped]
            raise ConfigurationError(
                "no suggestion passed the checks, so there is nothing to review"
                + "".join(f"\n  {line}" for line in lines or ["none was made"])
                + "\nrun the command again to ask the proposer once more"
            )
        self.items, self.dropped = items, dropped

    def _intent(self, row: Mapping[str, object]) -> Mapping[str, object]:
        return next(
            i
            for i in _rows(self.data, "intent")
            if (i["unit"], i["id"]) == (row["unit"], row["intent"])
        )

    def _link(self, path: object, text: str) -> str:
        """A link to a file of the project, relative to the review directory."""
        href = esc(Path(os.path.relpath(self.root / str(path), self.dir)).as_posix())
        return f'<a href="{href}" title="{href}">{esc(text)}</a>'

    def open_gaps(self, decisions: Mapping[str, Mapping] | None = None) -> list[dict]:
        """The mutants that no suggestion kills: no shown one, or with `decisions` (by
        item) no accepted or changed one."""
        killed = {
            (item["unit"], ident)
            for item in self.items
            for row in [(decisions or {}).get(item["id"], item)]
            if row.get("decision") != "refuse"
            for ident in row["kills"]
        }
        return [
            m for m in _rows(self.data, "mutant") if (m["unit"], m["id"]) not in killed
        ]

    def _open_html(self) -> str:
        gaps = self.open_gaps()
        if not gaps:
            return ""
        rows = "".join(
            f"<li>{esc(m['unit'])} {esc(m['id'])}, line {m['line']}: "
            f"<code>{esc(m['original'])}</code> becomes <code>{esc(m['mutated'])}</code>. "
            f"{esc(m['reason'])}</li>"
            for m in gaps
        )
        return (
            f"<p><strong>{len(gaps)} of {len(_rows(self.data, 'mutant'))} gaps are still "
            "without an evaluation</strong>: no suggestion that is shown here kills "
            f"{esc(', '.join(str(m['id']) for m in gaps))}.</p>"
            + details(
                "The gaps that are still without an evaluation", f"<ul>{rows}</ul>"
            )
        )

    def settled(self) -> None:
        self.data = {**self.data, "item": self.items, "dropped": self.dropped}
        _sealed.dump(self.path(self.manifest), "improve", self.data)

    def faults(self, rating: Mapping[str, object]) -> list[str]:
        out, names = [], []
        by_id = {str(item["id"]): item for item in self.items}
        for row in _rows(rating, "rating"):
            item = by_id.get(str(row["item"]))
            if item is None:
                continue
            edited = str(row["code"]).strip() and _normal(row["code"]) != item["code"]
            if row["decision"] != "change":
                if edited:
                    out.append(
                        f"{item['id']}: the text is edited but the decision is "
                        f"{row['decision']}"
                    )
                if row["decision"] == "accept":
                    names.append(item["function"])
                continue
            if not edited:
                out.append(
                    f"{item['id']}: the decision is change but nothing is edited"
                )
                continue
            code = _normal(row["code"])
            if self.recheck:
                assert self.checker is not None
                asked = {"unit": item["unit"], "intent": item["intent"]}
                found = self.checker(self.data, {**asked, "code": code, "kills": ()})
                self.results[str(item["id"])] = found
                if found.why:
                    out.append(f"{item['id']}: the edited text {found.why}")
                    continue
            try:
                names.append(_function(code))
            except (SyntaxError, StopIteration):
                out.append(f"{item['id']}: the edited text is no function")
        out += [
            f"two accepted suggestions have the function {name}"
            for name in sorted({n for n in names if names.count(n) > 1})
        ]
        return out

    def page_spec(self, shown: Mapping[str, dict]) -> PageSpec:
        diffs = {_slot(m): m for m in _rows(self.data, "mutant")}
        dropped = "".join(
            f"<li>{esc(d['unit'])} {esc(d['id'])}: {esc(d['why'])}</li>"
            for d in _rows(self.data, "dropped")
        )
        intro = (
            "<p>Each suggestion is one additional durable evaluation: a test function "
            "that is added to the evaluation file of its unit and from then on judges "
            "every rebuild of the unit. It closes a gap that the gate found, because "
            "mutants that survive the present evaluations fail it.</p>"
            "<p>A language model wrote these suggestions. No suggestion is planted. "
            "Each passed these checks: it imports nothing, uses no private name, passes twice with "
            "the original module and fails with every mutant that it claims. A check "
            "does not say that the promise is right. Accept, change or refuse each "
            "suggestion on its own and give a reason.</p>"
            + (details("Suggestions that are not shown", f"<ul>{dropped}</ul>"))
            * bool(dropped)
            + self._open_html()
        )
        rebuilt = {(r["unit"], r["run"]): r for r in _rows(self.data, "rebuild")}
        items = []
        for item in self.items:
            intent = self._intent(item)
            rebuilds = (
                f"passes on {item['passes']} of {item['rebuilds']} accepted rebuilds"
                if item["rebuilds"]
                else "no accepted rebuild to compare with"
            )
            mutants = "".join(
                f"<p><strong>{esc(ident)}</strong>: {esc(m['reason'])}</p>"
                f"<pre>{esc(m['diff'])}</pre>"
                for ident in item["kills"]
                for m in [diffs[f"{item['unit']}:{ident}"]]
            )
            items.append(
                Item(
                    str(item["id"]),
                    f"{item['id']}: {item['function']}",
                    summary_html=(
                        f"<p>{esc(item['unit'])}, intent item {esc(item['intent'])}: "
                        f"{esc(intent['invariant'])}</p>"
                    ),
                    facts_html=(
                        f"<p><strong>kills {esc(', '.join(item['kills']))}; "
                        f"{rebuilds}</strong></p>"
                        + "".join(
                            f"<p>It fails on the accepted rebuild {link}: "
                            f"<code>{esc(line)}</code></p>"
                            for run, line in zip(
                                item.get("fails_on", ()),
                                item.get("fails_with", ()),
                                strict=True,
                            )
                            for link in [
                                self._link(
                                    rebuilt[(item["unit"], run)]["path"], str(run)
                                )
                            ]
                        )
                        + (
                            "<p>If you accept it, such a rebuild is rejected from then "
                            "on. Accept it only if the intent item promises what the "
                            "function asks for at that line.</p>"
                        )
                        * bool(item.get("fails_on"))
                        + f"<p>The model says: {esc(item['reason'])}</p>"
                        f"<p>The function goes to <code>{esc(item['path'])}</code> and "
                        "its name into the list of the intent item.</p>"
                        + details("The changes that it kills", mutants)
                    ),
                    consts={"item": str(item["id"]), "kind": str(item["kind"])},
                    code=str(item["code"]),
                )
            )
        return PageSpec(
            title=f"Suggestions for additional durable evaluations for {self.data['study']}",
            items=tuple(items),
            questions=(
                Question("decision", "Your decision", choices=vocab.DECISIONS),
                Question(
                    "reason",
                    "Reason",
                    kind="text",
                    help="One or two sentences: does the intent item promise what the "
                    "function asks for, and why do you accept, change or refuse it? The "
                    "reason goes into the commit of an accepted suggestion and into the "
                    "report.",
                ),
                Question(
                    "code",
                    "The additional durable evaluation",
                    kind="code",
                    required=False,
                    help="This function is added to the evaluation file if you accept. "
                    "Edit it only for the decision change.",
                ),
            ),
            start_key="shown_at",
            save_key="rated_at",
            meta=(MetaField("rater", "Your name"),),
            kind="improve-rating",
            file_prefix="improve",
            intro_html=intro,
            top=(
                Column("format", "const", value=1),
                Column("rater", "meta"),
                Column("page_sha256", "meta"),
                Column("exported_at", "meta"),
            ),
            columns=(
                Column("item", "item"),
                Column("decision", "state"),
                Column("reason", "state"),
                Column("code", "state"),
                Column("shown_at", "state"),
                Column("rated_at", "state"),
                Column("proposal", "item", name="kind"),
            ),
        )


# ----------------------------------------------------------------------------- patches


def _registered(text: str, intent: str, name: str, where: str) -> str:
    """The unit record with `name` appended to the list `evaluations` of one intent item."""
    blocks = re.split(r"(?m)^(?=\[\[)", text)
    for index, block in enumerate(blocks):
        if block.startswith("[[intent]]") and re.search(
            rf'(?m)^id\s*=\s*"{re.escape(intent)}"', block
        ):
            found = re.search(r"(?ms)^evaluations\s*=\s*\[(.*?)\]", block)
            if not found:
                break
            inner = found[1]
            if "\n" in inner:
                head = inner.rstrip().rstrip(",")
                inner = f"{head},\n    {toml_string(name)},\n"
            else:
                inner = ", ".join(filter(None, [inner.strip(), toml_string(name)]))
            blocks[index] = block[: found.start(1)] + inner + block[found.end(1) :]
            break
    out = "".join(blocks)
    wanted = tomllib.loads(text)
    for item in wanted.get("intent", []):
        if item.get("id") == intent:
            item.setdefault("evaluations", []).append(name)
    if out == text or tomllib.loads(out) != wanted:
        raise ConfigurationError(
            f"{where}: cannot add {name} to the evaluations of {intent}"
        )
    return out


def _at_commit(s: _Session, path: str) -> str:
    """The text of a file at the commit at which the suggestions were prepared."""
    raw = _git.blob(s.root, str(s.data["commit"]), path)
    if raw is None:
        raise ConfigurationError(f"{path}: not in the commit {s.data['commit']}")
    return raw.decode("utf-8")


def _record(s: _Session, unit: str) -> str:
    """The unit record among the inputs: the one whose name ends the unit."""
    for row in _rows(s.data, "input"):
        path = str(row["path"])
        if path.startswith("regen/units/") and f".{unit}".endswith(
            f".{Path(path).stem}"
        ):
            return path
    raise ConfigurationError(f"improve.toml: no record of {unit} among the inputs")


def _patches(s: _Session, rating: Mapping[str, object]) -> list[tuple[str, str, str]]:
    """For each accepted suggestion, in order: the item, its function and the patch.

    Each patch starts from the files with the patches before it applied, so that they
    apply one after the other.
    """
    prefix = _git.prefix(s.root)
    items = {str(item["id"]): item for item in s.items}
    files: dict[str, str] = {}
    out = []
    for row in _rows(rating, "rating"):
        if row["decision"] == "refuse":
            continue
        item = items[str(row["item"])]
        code = _normal(row["code"]) if row["decision"] == "change" else item["code"]
        name = _function(str(code))
        path, record = str(item["path"]), _record(s, str(item["unit"]))
        old = {p: files.get(p) or _at_commit(s, p) for p in (path, record)}
        new = {
            path: old[path].rstrip("\n") + "\n\n\n" + str(code),
            record: _registered(old[record], str(item["intent"]), name, record),
        }
        patch = "".join(
            "".join(
                difflib.unified_diff(
                    old[p].splitlines(keepends=True),
                    new[p].splitlines(keepends=True),
                    f"a/{prefix}{p}",
                    f"b/{prefix}{p}",
                )
            )
            for p in (path, record)
        )
        files.update(new)
        out.append((str(item["id"]), name, patch))
    return out


def _patch_name(number: int, function: str) -> str:
    return f"patches/{number}-{function.removeprefix('test_')[:60]}.patch"


def _decisions(s: _Session, rating: Mapping[str, object]) -> tuple[list[dict], dict]:
    """The rows of decisions.toml and the texts of the patches by their names."""
    patches = {
        item: (_patch_name(number, function), function, text)
        for number, (item, function, text) in enumerate(_patches(s, rating), 1)
    }
    items = {str(item["id"]): item for item in s.items}
    rows = []
    for row in _rows(rating, "rating"):
        item = items[str(row["item"])]
        name, function, text = patches.get(str(row["item"]), ("", item["function"], ""))
        found = s.results.get(str(item["id"]))
        rows.append(
            {
                **{k: item[k] for k in ("unit", "intent", "path")},
                "item": item["id"],
                "function": function,
                "decision": row["decision"],
                "reason": row["reason"],
                "kills": list(found.kills) if found else item["kills"],
                "passes": found.passes if found else item["passes"],
                "rebuilds": found.rebuilds if found else item["rebuilds"],
                "patch": name,
                "patch_sha256": _engine.sha256_bytes(text.encode()) if name else "",
            }
        )
    return rows, {name: text for name, _, text in patches.values()}


# ------------------------------------------------------------------------------- steps


def prepare(
    root: Path,
    directory: Path | str,
    proposer: Sequence[str],
    checker: Checker,
    material: Mapping[str, object] | None = None,
    rater: str | None = None,
) -> tuple[Path, int, int, int]:
    """Ask the proposer, check its suggestions, seal and write the page ``improve.html``.

    A step whose file exists is not repeated, as in the gate.

    Args:
        root: The project root.
        directory: The review directory, below ``regen/runs/``.
        proposer: The program and its arguments; ``{pass}`` and ``{dir}`` are replaced.
        checker: The check of one suggestion.
        material: The facts of the study, as the keys of the file kind ``improve`` without
            ``babregen_version`` and ``created``; needed to start the directory.
        rater: The name that the field "Your name" starts with.

    Returns:
        tuple[Path, int, int, int]: The page, its size, the number of suggestions that it
            shows and the number that failed a check.

    Raises:
        ConfigurationError: If the directory is not started and there is no `material`,
            it holds files but no ``improve.toml``, or no suggestion passes the checks.
        Failed: If the proposer does not deliver.

    Examples:
        ```{python}
        from babregen.review.improve import prepare

        print(prepare.__name__)
        ```
    """
    _sealed.require_proposer(proposer)
    path, _ = _engine.review_dir(root, directory)
    if not (path / "improve.toml").is_file():
        if material is None:
            raise ConfigurationError(f"{directory}: not started")
        if path.is_dir() and any(path.iterdir()):
            raise ConfigurationError(
                f"{directory}: holds files but no improve.toml; nothing is overwritten, "
                "so give a directory that does not exist yet"
            )
        _sealed.start(path)
        (path / "BRIEF.md").write_text(_BRIEF + "\n", encoding="utf-8")
        _sealed.dump(
            path / "improve.toml",
            "improve",
            {
                "babregen_version": _engine.running_version(),
                "created": utc_now(),
                **material,
            },
        )
    s = _Session(root, directory, checker)
    try:
        _, size = _sealed.prepare(s, proposer, directory, rater)
    except Failed:
        raise Failed(
            [f"{directory}: the proposer did not deliver; see sealed/propose.log"]
        ) from None
    return s.page, size, len(s.items), len(_rows(s.data, "dropped"))


def intake(
    root: Path, directory: Path | str, file: Path | str, checker: Checker
) -> list[dict]:
    """Take in the answers of the page and write the patches. Nothing else is written.

    An edited function is checked again. The files that the suggestions were made from
    must be as they were then.

    Args:
        root: The project root.
        directory: The review directory.
        file: The downloaded file of the page.
        checker: The check of one suggestion, for an edited one.

    Returns:
        list[dict]: The rows of ``decisions.toml``.

    Raises:
        ConfigurationError: If a file changed since `prepare`, or the answers were taken
            in already.
        Failed: If the file is invalid or an edited function fails its check.

    Examples:
        ```{python}
        from babregen.review.improve import intake

        print(intake.__name__)
        ```
    """
    s = _Session(root, directory, checker)
    for row in _rows(s.data, "input"):
        path = s.root / str(row["path"])
        if not path.is_file() or sha256(path) != row["sha256"]:
            raise ConfigurationError(
                f"{row['path']}: changed since the suggestions were prepared"
            )
    s.recheck = True
    data, _ = _sealed.take_in(s, file)
    rows, patches = _decisions(s, data)
    s.path("patches").mkdir(exist_ok=True)
    for name, text in patches.items():
        s.path(name).write_text(text, encoding="utf-8")
    _sealed.dump(
        s.path("decisions.toml"),
        "improve-decisions",
        {"rater": data["rater"], "written_at": utc_now(), "suggestion": rows},
    )
    _sealed.unseal(s)
    return rows


def check(root: Path, directory: Path | str) -> Checked:
    """Verify a directory of suggestions as far as it has come, as the gate does.

    The inputs are read from the commit at which the suggestions were prepared, so an
    applied patch is no finding.

    Args:
        root: The project root.
        directory: The review directory.

    Returns:
        Checked: What fails, what could not be verified here, and how far it came.

    Examples:
        ```{python}
        from babregen.review.improve import check

        print(check.__name__)
        ```
    """
    s = _Session(root, directory, None)
    problems = [
        f"{row['path']}: not the file of the commit of improve.toml"
        for row in _rows(s.data, "input")
        if _engine.sha256_bytes(_at_commit(s, str(row["path"])).encode())
        != row["sha256"]
    ]

    def results(data: dict[str, object], opened: _sealed.Opened) -> list[str]:
        written = _sealed.load(s.path("decisions.toml"), "improve-decisions")
        rows, patches = _decisions(s, data)
        out = []
        counted = ("kills", "passes", "rebuilds")  # of an edited text: by a run
        for old, new in zip(_rows(written, "suggestion"), rows, strict=False):
            skip = counted if old["decision"] == "change" else ()
            if {k: v for k, v in old.items() if k not in skip} != {
                k: v for k, v in new.items() if k not in skip
            }:
                out.append(f"decisions.toml: {new['item']} is not what the rating says")
        if len(_rows(written, "suggestion")) != len(rows):
            out.append("decisions.toml: it does not hold each suggestion once")
        for name, text in patches.items():
            if not s.path(name).is_file() or s.path(name).read_text("utf-8") != text:
                out.append(f"{name}: not the patch that the rating gives")
        return out

    return _sealed.check(s, problems, results)


def apply(root: Path, directory: Path | str) -> list[tuple[str, str]]:
    """Apply each accepted patch and commit it alone.

    Nothing is applied unless the tree is clean and every patch applies.

    Args:
        root: The project root.
        directory: The review directory, committed with its answers.

    Returns:
        list[tuple[str, str]]: For each commit the item and the new commit.

    Raises:
        ConfigurationError: If there are no decisions, the tree is not clean, a patch is
            not the one of the decisions or does not apply, or git fails.

    Examples:
        ```{python}
        from babregen.review.improve import apply

        print(apply.__name__)
        ```
    """
    s = _Session(root, directory, None)
    if not s.path("decisions.toml").is_file():
        raise ConfigurationError(f"{directory}: the answers are not taken in")
    rows = _rows(
        _sealed.load(s.path("decisions.toml"), "improve-decisions"), "suggestion"
    )
    if dirty := _git.status_entries(s.root, ["."]):
        raise ConfigurationError(
            "the tree is not clean; commit the review directory and everything else "
            f"first ({', '.join(path for _, path in dirty[:5])})"
        )
    rows = [row for row in rows if row["patch"]]
    paths = [s.path(str(row["patch"])) for row in rows]
    for row, path in zip(rows, paths, strict=True):
        if not path.is_file() or sha256(path) != row["patch_sha256"]:
            raise ConfigurationError(
                f"{row['patch']}: missing or not the patch of decisions.toml"
            )
    if not rows:
        return []
    top = s.root
    for _ in Path(_git.prefix(s.root)).parts:
        top = top.parent
    # git applies the parts of one file one after the other, but not those of two files
    with tempfile.NamedTemporaryFile(suffix=".patch") as whole:
        whole.write(b"".join(path.read_bytes() for path in paths))
        whole.flush()
        _git.out(top, "apply", "--check", whole.name)
    done = []
    for row, path in zip(rows, paths, strict=True):
        _git.out(top, "apply", "--index", str(path))
        _git.out(
            s.root,
            "commit",
            "-q",
            "-m",
            f"test: add {row['function']} for {row['unit']} {row['intent']}",
            "-m",
            f"Suggestion {row['item']} of {s.rel()}, accepted with the reason: "
            f"{row['reason']}",
        )
        done.append((str(row["item"]), _git.commit_of(s.root)))
    return done


def report(root: Path, directory: Path | str) -> str:
    """What a directory of suggestions says, as Markdown.

    Args:
        root: The project root.
        directory: The review directory.

    Returns:
        str: One table with a row for each suggestion, and what is not shown.

    Examples:
        ```{python}
        from babregen.review.improve import report

        print(report.__name__)
        ```
    """
    s = _Session(root, directory, None)
    decisions = {}
    if s.path("decisions.toml").is_file():
        data = _sealed.load(s.path("decisions.toml"), "improve-decisions")
        decisions = {r["item"]: r for r in _rows(data, "suggestion")}
    lines = [
        f"# Suggestions for `{s.data['study']}`",
        "",
        "| no. | unit | intent | function | kills | rebuilds | decision | reason |",
        "|:--|:--|:--|:--|:--|:--|:--|:--|",
    ]
    for item in s.items:
        row = decisions.get(item["id"], item)
        # the rebuilds of an edited text are counted and not named
        named = () if row.get("decision") == "change" else item.get("fails_on", ())
        failed = ", ".join(named)
        lines.append(
            f"| {item['id']} | {item['unit']} | {item['intent']} | `{row['function']}` "
            f"| {', '.join(row['kills'])} | {row['passes']} of {row['rebuilds']}"
            f"{', fails on ' + failed if failed else ''} "
            f"| {row.get('decision', 'open')} "
            f"| {str(row['reason'] if decisions else '').replace('|', '/')} |"
        )
    if dropped := _rows(s.data, "dropped"):
        lines += ["", "Not shown, since a check failed:", ""]
        lines += [f"- {d['unit']} {d['id']}: {d['why']}" for d in dropped]
    if gaps := s.open_gaps(decisions):
        lines += ["", "Still without an evaluation:", ""]
        lines += [
            f"- {m['unit']} {m['id']}, line {m['line']}: `{m['original']}` becomes "
            f"`{m['mutated']}`"
            for m in gaps
        ]
    return "\n".join(lines) + "\n"
