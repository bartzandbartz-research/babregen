# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Read the ``regen/`` tree: architecture, units and decisions.

The ``regen/`` directory of a repository holds the knowledge a module needs to be
deleted and rebuilt: ``regen/architecture.toml`` (the compilation target),
``regen/units/<unit>.toml`` (one regenerable unit each) and
``regen/decisions/<id>.toml`` (provenance records). This module parses those files
into frozen dataclasses and rejects anything outside the schema with `SpecError`: a
missing field, a value of the wrong type, a value outside its vocabulary and every key
the schema does not list, at any level, with the file, the key and its line. The name
of a unit is the package plus the stem of its record, and the path of its module follows
from the name, so neither is a key. The schema is one table, `FIELDS`: for each record
kind the `Field` descriptions that the loaders read; it is part of the stability contract.
It imports nothing from the rest of the package and
never imports the modules the spec describes.
"""

from __future__ import annotations

import difflib
import json
import re
import tomllib
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path, PurePosixPath, PureWindowsPath

__all__ = [
    "CONSUMER_KINDS",
    "DECISION_STATUSES",
    "EVIDENCE_PREFIXES",
    "EVIDENCE_STATUSES",
    "FIELDS",
    "PACES",
    "SUGGESTION_STATUSES",
    "Alternative",
    "Architecture",
    "Consumer",
    "Decision",
    "Evidence",
    "Field",
    "IntentItem",
    "RegenSpec",
    "SpecError",
    "Suggestion",
    "Unit",
    "find_repo_root",
    "fold",
    "has_line_break",
    "hint",
    "load_architecture",
    "load_decision",
    "load_evidence",
    "load_spec",
    "load_suggestion",
    "load_unit",
    "locate",
    "locate_name",
    "module_path",
    "resolve_unit",
    "similar",
    "skip_string",
    "toml_string",
    "toml_tokens",
]

PACES = ("fast", "medium", "slow")
CONSUMER_KINDS = ("code", "test", "doc", "external")
DECISION_STATUSES = ("active", "superseded", "expired")
EVIDENCE_STATUSES = ("observed", "promoted", "dismissed")
"""The statuses of an evidence record. A new record is ``observed``."""
SUGGESTION_STATUSES = ("suggested", "accepted", "rejected")
"""The statuses of a suggestion record. A new record is ``suggested``."""
EVIDENCE_PREFIXES = ("file", "commit", "KB", "url")


def similar(word: str, candidates: Iterable[str]) -> str | None:
    """The one candidate that is close to `word`, or None.

    The match is `difflib.get_close_matches` with a cutoff of 0.75; `word` itself is never
    its own suggestion, and the candidates are sorted first so that the result does not
    depend on their order.

    Args:
        word: The name that matched nothing.
        candidates: The valid names.

    Returns:
        str | None: The best match, or None when nothing is close enough.

    Examples:
        ```{python}
        from babregen.spec import similar

        print(similar("pase", ["pace", "public", "summary"]))
        print(similar("risk", ["pace", "public", "summary"]))
        ```
    """
    found = difflib.get_close_matches(
        word, sorted(set(candidates) - {word}), n=1, cutoff=0.75
    )
    return found[0] if found else None


def hint(suggestion: str | None) -> str:
    """The text that a message ends with when a similar name exists, else the empty string.

    Examples:
        ```{python}
        from babregen.spec import hint

        print(repr(hint("pace")), repr(hint(None)))
        ```
    """
    return f"; a similar name exists: '{suggestion}'" if suggestion else ""


class SpecError(ValueError):
    """A file under ``regen/`` is missing a field or holds a value outside its vocabulary.

    The message is the text the command line prints. `path` and `line` are the
    location of the error: the file, and the line when the error has one.

    Attributes:
        detail: The message without its location: what is wrong, without the file, the
            line and the suggestion. `str` of the error is the location, the detail and
            the suggestion put together.
        path: The file the error is about, or None.
        line: The 1-based line of the error, or None. An unknown key carries the line
            of the key, a TOML syntax error its line (from the error, or from its text
            on Python versions whose error has no ``lineno``).
        suggestion: A similar valid name (an unknown key, an unknown unit), or None.
            When there is one the message ends with ``; a similar name exists: 'X'``.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import SpecError, load_spec, make_sample_repo

        with TemporaryDirectory() as tmp:
            root = make_sample_repo(Path(tmp) / "demo")
            unit = root / "regen" / "units" / "core.calc.toml"
            unit.write_text(unit.read_text().replace('"fast"', '"warp"'))
            try:
                load_spec(root)
            except SpecError as exc:
                print(str(exc).replace(tmp, "<tmp>"))
                print(exc.path.name, exc.line)
        ```
    """

    def __init__(
        self,
        detail: str,
        *,
        path: Path | None = None,
        line: int | None = None,
        suggestion: str | None = None,
        located: bool = True,
    ) -> None:
        where = ""
        if path is not None:
            where = f"{path}:{line}: " if line and located else f"{path}: "
        super().__init__(where + detail + hint(suggestion))
        self.detail = detail
        self.path = path
        self.line = line
        self.suggestion = suggestion


@dataclass(frozen=True)
class IntentItem:
    """One intent item of a unit, in the three parts of Fowler, *Regenerative Software*, ch. 3.

    Attributes:
        id: Stable identifier, for example ``"LVL-1"``.
        scope: Where the requirement applies.
        invariant: What must remain true, independent of any implementation.
        reason: Why the invariant matters. Mandatory, because intent without a reason
            cannot be revisited honestly.
        evaluations: Names of test functions in the unit's evaluation files that check
            the invariant.
        decisions: Ids of decision records in ``regen/decisions/`` behind the invariant.

    Examples:
        ```{python}
        from babregen import IntentItem

        item = IntentItem(
            id="C-1",
            scope="add",
            invariant="add(a, b) == a + b",
            reason="Callers rely on plain arithmetic.",
            evaluations=("test_add",),
        )
        print(item.id, item.invariant, item.evaluations)
        ```
    """

    id: str
    scope: str
    invariant: str
    reason: str
    evaluations: tuple[str, ...] = ()
    decisions: tuple[str, ...] = ()


@dataclass(frozen=True)
class Consumer:
    """Something that depends on a unit and would notice its deletion.

    Attributes:
        ref: A repository-relative path, or for ``external`` a free text (written
            ``<repo>:<path>`` for a file of a downstream repository).
        kind: ``code``, ``test`` or ``doc`` (a file of this repository) or
            ``external`` (anything else: a downstream file, a scheduled run, a person).
            Only the first three are checked against the tree.
        note: What the consumer relies on.

    Examples:
        ```{python}
        from babregen import Consumer

        consumer = Consumer(ref="src/samplepkg/app/main.py", kind="code", note="sums values")
        print(consumer.ref, consumer.kind)
        ```
    """

    ref: str
    kind: str
    note: str = ""


@dataclass(frozen=True)
class Unit:
    """A regenerable unit: one module plus the knowledge needed to rebuild it.

    Attributes:
        name: Dotted module name, ``<package>.<stem of the record>`` (the stem
            ``__init__`` names the package itself; a dotted stem is a nested module),
            for example ``"samplepkg.core.calc"``.
        path: Repository-relative POSIX path of the implementation, derived from `name`
            and normalised: ``<source_dir>/<package>/<a>/<b>/__init__.py`` if that file
            exists (a package directory wins over a module of the same name), else
            ``<source_dir>/<package>/<a>/<b>.py``.
        summary: One-paragraph purpose of the unit.
        pace: ``fast``, ``medium`` or ``slow``, see ``[pace]`` in ``architecture.toml``.
            The loader does not check it: it is empty when the record declares none and
            holds the value as written when that is not a pace, and ``check`` reports both
            (``PACE01``, ``PACE02``).
        public: Public names the unit must define (its contract).
        depends_on: Modules of the package the unit may import.
        evaluations: Repository-relative paths of the durable evaluation files.
        unit_tests: Repository-relative paths of the implementation-coupled tests
            (the ephemeral layer, regenerated with the code).
        intent: The intent items.
        consumers: Known dependents.
        source: Path of the TOML file the unit was read from.
        requires: Names of the executables that the evaluations and unit tests start,
            for example ``("node",)``. Scoring puts exactly these on its ``PATH``.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import load_spec, make_sample_repo

        with TemporaryDirectory() as tmp:
            spec = load_spec(make_sample_repo(Path(tmp) / "demo"))
            unit = spec.units["samplepkg.core.calc"]
            print(unit.name, unit.path, unit.pace, unit.public)
        ```
    """

    name: str
    path: str
    summary: str
    pace: str
    public: tuple[str, ...]
    depends_on: tuple[str, ...]
    evaluations: tuple[str, ...]
    unit_tests: tuple[str, ...]
    intent: tuple[IntentItem, ...]
    consumers: tuple[Consumer, ...]
    source: Path
    requires: tuple[str, ...] = ()


@dataclass(frozen=True)
class Alternative:
    """A rejected option of a decision, kept because negative knowledge is the most fragile.

    Attributes:
        option: What was considered.
        rejected_because: Why it lost.

    Examples:
        ```{python}
        from babregen import Alternative

        alternative = Alternative(option="use floats", rejected_because="rounding surprises")
        print(alternative.option)
        ```
    """

    option: str
    rejected_because: str


@dataclass(frozen=True)
class Decision:
    """A provenance record: why the system has a particular shape.

    Attributes:
        id: File stem in ``regen/decisions/``.
        title: One line.
        date: When the decision was taken.
        status: ``active``, ``superseded`` or ``expired``.
        driver: What forced the decision (incident, requirement, measurement).
        decision: What was decided, and what it protects.
        approved_by: Who stands behind it.
        alternatives: Rejected options.
        evidence: References, each ``KB:<entry>``, ``commit:<sha>``, ``file:<path>`` or ``url:<url>``.
        assumes: Conditions the decision rests on. When one of them changes the record
            is suspect.
        review_after: Date after which `check` reports the record as due for review.
        source: Path of the TOML file.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import load_spec, make_sample_repo

        with TemporaryDirectory() as tmp:
            spec = load_spec(make_sample_repo(Path(tmp) / "demo"))
            decision = spec.decisions["why-add"]
            print(decision.id, decision.status, decision.date)
        ```
    """

    id: str
    title: str
    date: date
    status: str
    driver: str
    decision: str
    approved_by: str
    alternatives: tuple[Alternative, ...]
    evidence: tuple[str, ...]
    assumes: tuple[str, ...]
    review_after: date | None
    source: Path


@dataclass(frozen=True)
class Architecture:
    """The compilation target every regenerated module must fit into.

    Attributes:
        package: Top-level package name (``"samplepkg"``).
        source_dir: Repository-relative directory that holds the package, normalised
            (``"src/"`` is ``"src"``); never empty, absolute or outside the repository.
        allowed: For every subpackage (or top-level module) of the package, the
            subpackages it may import.
        pace_policy: For every pace, the verification a change at that pace needs.
        conventions: Rules every implementation follows (formatting, docstrings, ...).
        open_choices: Implementation choices deliberately left to the generator.
        decisions: Ids of provenance records behind the architecture itself.
        known_cycles: Accepted import cycles between subpackages, each a sorted pair.
            A cycle that is not listed fails the check (``COMPILE04``).
        scan_dirs: Directories whose Python files count as consumers.
        doc_globs: Glob patterns (relative to the root) of documents whose text counts
            as a consumer, for example ``"docs/**/*.qmd"``.
        source: Path of ``architecture.toml``.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import load_spec, make_sample_repo

        with TemporaryDirectory() as tmp:
            spec = load_spec(make_sample_repo(Path(tmp) / "demo"))
            arch = spec.architecture
            print(arch.package, arch.source_dir, arch.allowed["app"])
        ```
    """

    package: str
    source_dir: str
    allowed: dict[str, tuple[str, ...]]
    pace_policy: dict[str, str]
    conventions: tuple[str, ...]
    open_choices: tuple[str, ...]
    decisions: tuple[str, ...]
    known_cycles: tuple[tuple[str, str], ...]
    scan_dirs: tuple[str, ...]
    doc_globs: tuple[str, ...]
    source: Path


@dataclass(frozen=True)
class Evidence:
    """An evidence record: one observation about a unit.

    The record names the intent item that the observation is about. It names none when
    no intent item of the unit states the behaviour that was observed. An observation is
    no authority. It enters no regeneration bundle and changes no
    verdict. A person promotes it with a new intent item, a new evaluation or a new
    decision, and the record then names what it became.

    Attributes:
        id: File stem in ``regen/evidence/``.
        unit: Dotted module name of the unit that the observation is about.
        intent: Id of the intent item that the observation is about. Empty when no
            intent item of the unit states the behaviour that was observed.
        date: When the observation was made.
        origin: Where the observation comes from: an incident, a log, a report of a user.
        statement: What was observed.
        status: ``observed``, ``promoted`` or ``dismissed``.
        review_after: Date after which `check` reports an observed record as due.
        became: What a promoted observation became: an intent id, an evaluation, a
            decision id, or the commit or the address of a repair (``commit:<sha>``,
            ``url:<url>``).
        signal: The stable key of the signal that a tool wrote the record for. A tool
            writes a signal once. Empty for a record that a person wrote.
        settled: When the record was promoted or dismissed.
        reason: Why the record was dismissed, or a note on what it became.
        source: Path of the TOML file.

    Examples:
        ```{python}
        from datetime import date
        from pathlib import Path

        from babregen.spec import Evidence

        seen = Evidence(
            id="2026-12-18-calc-c-1",
            unit="samplepkg.core.calc",
            intent="C-1",
            date=date(2026, 12, 18),
            origin="a report of a user",
            statement="add(2, True) returned 3.",
            status="observed",
            review_after=None,
            became="",
            signal="",
            settled=None,
            reason="",
            source=Path("regen/evidence/2026-12-18-calc-c-1.toml"),
        )
        print(seen.unit, seen.intent, seen.status)
        ```
    """

    id: str
    unit: str
    intent: str
    date: date
    origin: str
    statement: str
    status: str
    review_after: date | None
    became: str
    signal: str
    settled: date | None
    reason: str
    source: Path


@dataclass(frozen=True)
class Suggestion:
    """A suggestion record: one intent item that somebody suggests for a unit.

    A suggestion is no authority. It enters no regeneration bundle and changes no verdict.
    A person accepts it with ``babregen add intent UNIT --suggestion ID``, which appends the
    intent item to the unit record, and the suggestion then names the item it became.

    Attributes:
        id: File stem in ``regen/suggestions/``.
        unit: Dotted module name of the unit that the suggestion is for.
        date: When the suggestion was made.
        origin: Who or what made the suggestion: a model with its prompt, a person, a tool.
        scope: Where the suggested requirement applies.
        invariant: What must remain true, as suggested.
        reason: Why the invariant matters, as suggested.
        status: ``suggested``, ``accepted`` or ``rejected``.
        became: The id of the intent item that an accepted suggestion became.
        source: Path of the TOML file.

    Examples:
        ```{python}
        from datetime import date
        from pathlib import Path

        from babregen.spec import Suggestion

        draft = Suggestion(
            id="2026-12-18-calc",
            unit="samplepkg.core.calc",
            date=date(2026, 12, 18),
            origin="a local model",
            scope="add",
            invariant="add(x, 0) == x",
            reason="zero is the identity",
            status="suggested",
            became="",
            source=Path("regen/suggestions/2026-12-18-calc.toml"),
        )
        print(draft.unit, draft.status)
        ```
    """

    id: str
    unit: str
    date: date
    origin: str
    scope: str
    invariant: str
    reason: str
    status: str
    became: str
    source: Path


@dataclass
class RegenSpec:
    """Everything under ``regen/``: the architecture, the units and the decisions.

    Attributes:
        root: Repository root.
        architecture: The compilation target.
        units: Units by dotted module name.
        decisions: Decisions by id.
        evidence: Evidence records by id.
        suggestions: Suggestion records by id.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import load_spec, make_sample_repo

        with TemporaryDirectory() as tmp:
            spec = load_spec(make_sample_repo(Path(tmp) / "demo"))
            print(sorted(spec.units), sorted(spec.decisions))
        ```
    """

    root: Path
    architecture: Architecture
    units: dict[str, Unit] = field(default_factory=dict)
    decisions: dict[str, Decision] = field(default_factory=dict)
    evidence: dict[str, Evidence] = field(default_factory=dict)
    suggestions: dict[str, Suggestion] = field(default_factory=dict)


@dataclass(frozen=True)
class Field:
    """One field of a record kind: the unit of the schema of ``regen/``.

    `FIELDS` lists the fields of the three record kinds. The loaders, the error messages
    and the documentation all read this one description; no other list of keys, types,
    required keys or vocabularies exists.

    Attributes:
        key: The TOML key.
        kind: What the value is. ``text`` is a string, ``texts`` an array of strings,
            ``pairs`` an array of two-string arrays (loaded sorted), ``date`` a TOML date
            or an ISO date string, ``table`` a table whose keys are the `items`, ``tables``
            an array of tables whose fields are the `items`, and ``map`` a table with
            free keys whose values are arrays of strings.
        required: Whether the key must be present. A required ``text`` must also be
            non-empty unless `empty` is set; a required ``map`` must hold a key.
        prose: Whether a text (or each text of ``texts``) is a prose field: it is folded
            into one line, so it is for sentences and not for code or anything that needs its
            line breaks.
        choices: The vocabulary of a ``text``; empty when any string is allowed.
        default: The value of an absent ``text`` that has a vocabulary.
        empty: Whether the generic check of a required ``text`` (not blank after
            stripping) is skipped for this field. It only exempts the field from that
            check; a rule of the field itself may still refuse the empty string, as the
            normalisation of ``source_dir`` does (``source_dir = ""`` is an error).
        nonblank: Whether a ``text`` that is present, or each entry of ``texts``, must not
            be empty after stripping; the entries of a list of prose and the policies of
            ``[pace]`` are.
        items: The fields of a ``table`` or of each item of ``tables``.
        label: For ``tables``, the key of the item field that names an item in
            messages (``id``, ``ref`` or ``option``).
        unique: Whether the value of this field is unique among the items of its array.
        advised: A vocabulary that the loader does not enforce (the check reports a value
            outside it); the JSON Schema lists it as an ``enum``.
        doc: One sentence that says what the field is; the JSON Schema shows it as the
            ``description``.

    Examples:
        ```{python}
        from babregen.spec import FIELDS

        status = next(f for f in FIELDS["decision"] if f.key == "status")
        print(status.kind, status.choices, status.default)
        ```
    """

    key: str
    kind: str
    required: bool = False
    prose: bool = False
    choices: tuple[str, ...] = ()
    default: str | None = None
    empty: bool = False
    items: tuple[Field, ...] = ()
    label: str = ""
    unique: bool = False
    advised: tuple[str, ...] = ()
    doc: str = ""
    nonblank: bool = False


# The schema, in the order the loaders read it. A key outside a table is an error.
FIELDS: dict[str, tuple[Field, ...]] = {
    "architecture": (
        Field("package", "text", required=True, doc="Name of the top-level package."),
        Field(
            "source_dir",
            "text",
            required=True,
            empty=True,
            doc="Directory, relative to the repository root, that holds the package.",
        ),
        Field(
            "allowed",
            "map",
            required=True,
            doc="For every subpackage or top-level module, the subpackages it may import.",
        ),
        Field(
            "pace",
            "table",
            items=tuple(
                Field(
                    pace,
                    "text",
                    prose=True,
                    nonblank=True,
                    doc=f"The verification a change at pace {pace} needs.",
                )
                for pace in PACES
            ),
            doc="For every pace, the verification a change at that pace needs.",
        ),
        Field(
            "known_cycles",
            "pairs",
            doc="Accepted import cycles, each a pair of subpackages.",
        ),
        Field(
            "scan_dirs",
            "texts",
            doc="Directories whose Python files count as consumers.",
        ),
        Field(
            "doc_globs",
            "texts",
            doc="Glob patterns of documents whose text counts as a consumer.",
        ),
        Field(
            "conventions",
            "texts",
            prose=True,
            nonblank=True,
            doc="Rules every implementation follows.",
        ),
        Field(
            "open_choices",
            "texts",
            prose=True,
            nonblank=True,
            doc="Implementation choices left to the generator.",
        ),
        Field(
            "decisions",
            "texts",
            doc="Ids of the decision records behind the architecture itself.",
        ),
    ),
    "unit": (
        Field(
            "summary",
            "text",
            required=True,
            prose=True,
            doc="One paragraph of purpose.",
        ),
        Field(
            "pace",
            "text",
            advised=PACES,
            doc="How fast the unit changes; the policy is in architecture.toml.",
        ),
        Field(
            "public",
            "texts",
            doc="Public names the unit must define (its contract).",
        ),
        Field(
            "depends_on",
            "texts",
            doc="Modules of the package the unit may import, as module or module.name.",
        ),
        Field(
            "evaluations",
            "texts",
            doc="Repository-relative paths of the durable evaluation files.",
        ),
        Field(
            "unit_tests",
            "texts",
            doc="Repository-relative paths of the implementation-coupled tests.",
        ),
        Field(
            "requires",
            "texts",
            doc=(
                "Names of the executables the evaluations and unit tests start, for "
                "example node. Scoring puts exactly these on its PATH."
            ),
        ),
        Field(
            "intent",
            "tables",
            label="id",
            doc="What must stay true for any implementation, and why.",
            items=(
                Field(
                    "id",
                    "text",
                    required=True,
                    unique=True,
                    doc="Stable identifier of the item, for example LVL-1.",
                ),
                Field(
                    "scope",
                    "text",
                    required=True,
                    prose=True,
                    doc="Where the requirement applies.",
                ),
                Field(
                    "invariant",
                    "text",
                    required=True,
                    prose=True,
                    doc="What must remain true, whatever the implementation.",
                ),
                Field(
                    "reason",
                    "text",
                    required=True,
                    prose=True,
                    doc="Why the invariant matters.",
                ),
                Field(
                    "evaluations",
                    "texts",
                    doc="Test functions in the evaluation files that check the invariant.",
                ),
                Field(
                    "decisions",
                    "texts",
                    doc="Ids of the decision records behind the invariant.",
                ),
            ),
        ),
        Field(
            "consumers",
            "tables",
            label="ref",
            doc="Something that depends on the unit and would notice its deletion.",
            items=(
                Field(
                    "ref",
                    "text",
                    required=True,
                    doc="A repository-relative path, or free text for an external consumer.",
                ),
                Field(
                    "kind",
                    "text",
                    required=True,
                    choices=CONSUMER_KINDS,
                    doc="code, test or doc (a file here) or external.",
                ),
                Field("note", "text", prose=True, doc="What the consumer relies on."),
            ),
        ),
    ),
    "decision": (
        Field(
            "title",
            "text",
            required=True,
            prose=True,
            doc="What was decided, in one line.",
        ),
        Field("date", "date", required=True, doc="When the decision was taken."),
        Field(
            "status",
            "text",
            choices=DECISION_STATUSES,
            default="active",
            doc="active (default), superseded or expired.",
        ),
        Field(
            "driver",
            "text",
            required=True,
            prose=True,
            doc="What forced the decision: an incident, a requirement, a measurement.",
        ),
        Field(
            "decision",
            "text",
            required=True,
            prose=True,
            doc="What was decided, and what it protects.",
        ),
        Field(
            "approved_by",
            "text",
            required=True,
            doc="Who stands behind the decision.",
        ),
        Field(
            "evidence",
            "texts",
            doc="References: file:<path>, commit:<sha>, KB:<entry> or url:<url>.",
        ),
        Field(
            "assumes",
            "texts",
            prose=True,
            nonblank=True,
            doc="Conditions the decision rests on.",
        ),
        Field(
            "review_after",
            "date",
            doc="Date after which the check reports the record as due for review.",
        ),
        Field(
            "alternatives",
            "tables",
            label="option",
            doc="Rejected options, kept because negative knowledge is fragile.",
            items=(
                Field(
                    "option",
                    "text",
                    required=True,
                    prose=True,
                    doc="What was considered.",
                ),
                Field(
                    "rejected_because",
                    "text",
                    prose=True,
                    doc="Why it lost.",
                ),
            ),
        ),
    ),
    "evidence": (
        Field(
            "unit",
            "text",
            required=True,
            doc="Dotted module name of the unit that the observation is about.",
        ),
        Field(
            "intent",
            "text",
            nonblank=True,
            doc="Id of the intent item that the observation is about. "
            "Absent when no intent item states the behaviour that was observed.",
        ),
        Field("date", "date", required=True, doc="When the observation was made."),
        Field(
            "origin",
            "text",
            required=True,
            prose=True,
            doc="Where the observation comes from: an incident, a log, a report of a user.",
        ),
        Field(
            "statement",
            "text",
            required=True,
            prose=True,
            doc="What was observed.",
        ),
        Field(
            "status",
            "text",
            choices=EVIDENCE_STATUSES,
            default="observed",
            doc="observed (default), promoted or dismissed.",
        ),
        Field(
            "review_after",
            "date",
            doc="Date after which the check reports an observed record as due.",
        ),
        Field(
            "became",
            "text",
            doc="What a promoted observation became: an intent id, an evaluation, a "
            "decision id, or the repair as commit:<sha> or url:<url>.",
        ),
        Field(
            "signal",
            "text",
            nonblank=True,
            doc="The stable key of the signal that a tool wrote the record for. "
            "A tool writes a signal once.",
        ),
        Field(
            "settled",
            "date",
            doc="When the record was promoted or dismissed.",
        ),
        Field(
            "reason",
            "text",
            prose=True,
            doc="Why the record was dismissed, or a note on what it became.",
        ),
    ),
    "suggestion": (
        Field(
            "unit",
            "text",
            required=True,
            doc="Dotted module name of the unit that the suggestion is for.",
        ),
        Field("date", "date", required=True, doc="When the suggestion was made."),
        Field(
            "origin",
            "text",
            required=True,
            prose=True,
            doc="Who or what made the suggestion: a model with its prompt, a person, a tool.",
        ),
        Field(
            "scope",
            "text",
            required=True,
            prose=True,
            doc="Where the suggested requirement applies.",
        ),
        Field(
            "invariant",
            "text",
            required=True,
            prose=True,
            doc="What must remain true, as suggested.",
        ),
        Field(
            "reason",
            "text",
            required=True,
            prose=True,
            doc="Why the invariant matters, as suggested.",
        ),
        Field(
            "status",
            "text",
            choices=SUGGESTION_STATUSES,
            default="suggested",
            doc="suggested (default), accepted or rejected.",
        ),
        Field(
            "became",
            "text",
            doc="The id of the intent item that an accepted suggestion became.",
        ),
    ),
}

_WHERE = {
    "architecture": "the architecture",
    "unit": "a unit record",
    "decision": "a decision record",
    "evidence": "an evidence record",
    "suggestion": "a suggestion record",
}


_KINDS = {
    str: "a string",
    dict: "a table",
    list: "an array",
    int: "an integer",
    float: "a float",
    bool: "a boolean",
    date: "a date",
    datetime: "a date and time",
}
# A line that is a table header: `[name]` or `[[name]]` and at most a comment after it. Only
# a line that starts a statement can be one (see `_source_lines`).
_TABLE_HEADER = re.compile(r"^[ \t]*\[\[?[^\[\]]*\]\]?[ \t]*(?:#.*)?$")
_MASK = "\x00"


def skip_string(text: str, i: int) -> tuple[int, list[int]]:
    """The end of the TOML string that opens at `text[i]`, and its line-end backslashes.

    A basic string (``"``) honours escapes; a literal string (``'``) does not. Either is
    multi-line when it opens with three quotes, and then up to two more quotes before the
    closing three belong to the value. A single-line string ends at its closing quote or
    before the line break.

    Args:
        text: The TOML text.
        i: The offset of the opening quote.

    Returns:
        tuple[int, list[int]]: The offset after the string, and the offsets of the
            backslashes that end a line inside a multi-line basic string.

    Examples:
        ```{python}
        from babregen.spec import skip_string

        text = "a = ['x]', 1]  # [b]"
        end, backslashes = skip_string(text, 5)
        print(repr(text[5:end]), backslashes)
        ```
    """
    quote = text[i]
    triple = quote * 3
    multi = text.startswith(triple, i)
    i += 3 if multi else 1
    found: list[int] = []
    while i < len(text):
        char = text[i]
        if quote == '"' and char == "\\":
            if multi and re.compile(r"[ \t]*\r?\n").match(text, i + 1):
                found.append(i)
            i += 2
        elif multi and text.startswith(triple, i):
            i += 3
            for _ in range(2):  # up to two more quotes belong to the value
                if i < len(text) and text[i] == quote:
                    i += 1
            return i, found
        elif not multi and char == "\n":
            return i, found
        elif not multi and char == quote:
            return i + 1, found
        else:
            i += 1
    return i, found


def toml_tokens(text: str) -> Iterator[tuple[str, int, int]]:
    """Split TOML text into strings, comments, line breaks and single characters.

    This is the one scanner of the package that knows where a string or a comment is, so
    that a bracket, a ``#`` or a ``[`` inside a string never counts as TOML syntax.

    Args:
        text: The TOML text.

    Returns:
        Iterator[tuple[str, int, int]]: ``(kind, start, end)`` with `kind` one of ``"string"``,
            ``"comment"``, ``"newline"`` (a line feed outside a string) and ``"char"``
            (any other character but blanks).

    Examples:
        ```{python}
        from babregen.spec import toml_tokens

        text = 'a = ["x]", 1]  # [b]'
        print([text[s:e] for kind, s, e in toml_tokens(text) if kind != "char"])
        ```
    """
    i = 0
    while i < len(text):
        char = text[i]
        if char == "\n":
            yield "newline", i, i + 1
            i += 1
        elif char == "#":
            end = text.find("\n", i)
            end = len(text) if end < 0 else end
            yield "comment", i, end
            i = end
        elif char in "\"'":
            end, _ = skip_string(text, i)
            yield "string", i, end
            i = end
        else:
            if char not in " \t\r":
                yield "char", i, i + 1
            i += 1


def _statement_starts(text: str) -> list[bool]:
    """For every line of `text`: whether it starts a statement.

    A line inside a multi-line string, or in the middle of an array or an inline table, does
    not, so a line that merely looks like a header or an assignment is not mistaken for one.
    """
    starts, depth = [True], 0
    for kind, start, end in toml_tokens(text):
        if kind == "newline":
            starts.append(depth == 0)
        elif kind == "string":
            starts.extend([False] * text.count("\n", start, end))
        elif kind == "char":
            depth = max(
                0, depth + {"[": 1, "{": 1, "]": -1, "}": -1}.get(text[start], 0)
            )
    return starts


def _found(value: object) -> str:
    """What a value is, for an error message: its kind and, short, the value."""
    kind = _KINDS.get(type(value), f"a {type(value).__name__}")
    if isinstance(value, dict):
        return kind
    text = repr(value)
    return f"{kind} {text if len(text) <= 40 else text[:37] + '...'}"


def _source_text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def _source_lines(path: Path) -> list[str]:
    """The lines of a record, split at line feeds as TOML does.

    A line that does not start a statement (inside a multi-line string or an array) is
    prefixed with a NUL, so that no pattern for a header or an assignment, which all start
    at the beginning of the line, can match it.
    """
    text = _source_text(path)
    if text is None:
        return []
    lines = [line.removesuffix("\r") for line in text.split("\n")]
    marked = [
        line if start else _MASK + line
        for line, start in zip(lines, _statement_starts(text), strict=True)
    ]
    return marked[:-1] if marked and marked[-1] == "" else marked


def _first_header(lines: list[str]) -> int:
    return next(
        (n for n, text in enumerate(lines) if _TABLE_HEADER.match(text)), len(lines)
    )


def _assignment(key: str, value: str | None = None) -> re.Pattern[str]:
    """The line ``key = ...``, or ``key = "value"`` with a closing comment at most."""
    head = rf"^[ \t]*[\"']?{re.escape(key)}[\"']?[ \t]*="
    tail = r"" if value is None else rf"[ \t]*[\"']{re.escape(value)}[\"'][ \t]*(#.*)?$"
    return re.compile(head + tail)


def _header(table: str, array: bool | None = None) -> re.Pattern[str]:
    """The header line of ``[table]`` or ``[[table]]`` (either, with `array` None)."""
    name = rf"[ \t]*[\"']?{re.escape(table)}[\"']?[ \t]*"
    forms = {True: rf"\[\[{name}\]\]", False: rf"\[{name}\]"}
    end = r"[ \t]*(?:#.*)?$"
    if array is None:
        return re.compile(rf"^[ \t]*(?:{forms[True]}|{forms[False]}){end}")
    return re.compile(rf"^[ \t]*{forms[array]}{end}")


def _unique(lines: list[str], pattern: re.Pattern[str], first: int = 1) -> int | None:
    """The number of the one line that matches (numbered from `first`), else None."""
    hits = [n for n, text in enumerate(lines, first) if pattern.match(text)]
    return hits[0] if len(hits) == 1 else None


class _Table:
    """One TOML table that is being read: its data and where it is, for error messages.

    Every typed read of the schema goes through here, so that a value of the wrong type is
    one `SpecError` that names the file, the key, the line (when it can be found), the
    type expected and what was found, wherever the key stands.
    """

    def __init__(
        self,
        data: dict,
        source: Path,
        where: str,
        table: str | None = None,
        index: int | None = None,
    ) -> None:
        self.data = data
        self.source = source
        self.where = where
        self.table = table  # the [table] or [[table]] this one was read from, or None
        self.index = index  # its position in the array of tables, or None

    def line(self, key: str | None = None) -> int | None:
        """The line of `key` in this table, or of its header (key None)."""
        lines = _source_lines(self.source)
        if self.table is None:  # the top of the file, above the first header
            if key is None:
                return None
            top = _unique(lines[: _first_header(lines)], _assignment(key))
            return top or _unique(lines, _header(key))  # an unknown table has a header
        pattern = _header(self.table, self.index is not None)
        headers = [n for n, text in enumerate(lines) if pattern.match(text)]
        position = self.index or 0
        if position >= len(headers):
            return None
        at = headers[position]
        if key is None:
            return at + 1
        body = lines[at + 1 :]
        return _unique(body[: _first_header(body)], _assignment(key), at + 2)

    def error(
        self, message: str, key: str | None = None, suggestion: str | None = None
    ) -> SpecError:
        """A `SpecError` at the line of `key` (or of the header of this table)."""
        line = self.line(key)
        if line is None and key is not None:
            line = self.line(None)  # a key that cannot be found: the table it is in
        return SpecError(message, path=self.source, line=line, suggestion=suggestion)

    def only(self, allowed: set[str]) -> None:
        """Raise for the first key that the schema does not list."""
        for key in self.data:
            if key not in allowed:
                raise self.error(
                    f"unknown key '{key}' in {self.where}", key, similar(key, allowed)
                )

    def wrong(self, key: str, expected: str) -> SpecError:
        """The error for a value of a type other than `expected`."""
        return self.error(
            f"key '{key}' in {self.where} must be {expected}, "
            f"found {_found(self.data[key])}",
            key,
        )

    def text(self, key: str, default: str = "") -> str:
        """An optional string."""
        value = self.data.get(key, default)
        if not isinstance(value, str):
            raise self.wrong(key, "a string")
        return value

    def strings(self, key: str) -> tuple[str, ...]:
        """An optional array of strings."""
        value = self.data.get(key, [])
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            raise self.wrong(key, "an array of strings")
        return tuple(value)

    def pairs(self, key: str) -> tuple[tuple[str, str], ...]:
        """An optional array of pairs of strings, each pair sorted."""
        value = self.data.get(key, [])
        if not isinstance(value, list) or not all(
            isinstance(pair, list)
            and len(pair) == 2
            and all(isinstance(s, str) for s in pair)
            for pair in value
        ):
            raise self.wrong(key, "an array of pairs of strings")
        return tuple((min(pair), max(pair)) for pair in value)

    def when(self, key: str) -> date | None:
        """A date: a TOML date, or a string in ISO format; None if absent."""
        if key not in self.data:
            return None
        value = self.data[key]
        if isinstance(value, datetime):
            return value.date()
        if isinstance(value, date):
            return value
        if not isinstance(value, str):
            raise self.wrong(key, "a date or an ISO date string")
        try:
            return date.fromisoformat(value)
        except ValueError as exc:
            raise self.error(
                f"key '{key}' in {self.where} is not an ISO date: {value!r}", key
            ) from exc

    def tables(self, key: str, label: str) -> list[_Table]:
        """The array of tables ``[[key]]``; the string `label` names an item."""
        value = self.data.get(key, [])
        if not isinstance(value, list) or not all(isinstance(t, dict) for t in value):
            raise self.wrong(key, "an array of tables")
        items = []
        for index, raw in enumerate(value):
            name = raw.get(label)
            named = f"'{name}'" if isinstance(name, str) and name else f"{index + 1}"
            items.append(
                _Table(raw, self.source, f"the [[{key}]] item {named}", key, index)
            )
        return items


def _read(path: Path) -> dict:
    try:
        with path.open("rb") as handle:
            return tomllib.load(handle)
    except tomllib.TOMLDecodeError as exc:
        line = getattr(exc, "lineno", None)  # Python 3.14 and later
        if line is None:
            found = re.search(r"\(at line (\d+)", str(exc))
            line = int(found[1]) if found else None
        raise SpecError(
            f"invalid TOML ({exc})", path=path, line=line, located=False
        ) from exc
    except UnicodeDecodeError as exc:
        raise SpecError(f"not UTF-8 text ({exc})", path=path) from exc


_BREAK = r"(?:\r\n|\r(?!\n)|\n)"
_BLANK_LINE = re.compile(rf"{_BREAK}[ \t]*{_BREAK}")
_LINE_BREAK = re.compile(rf"[ \t]*{_BREAK}[ \t]*")


def has_line_break(value: str) -> bool:
    """Whether `value` holds a line break: a line feed or a carriage return.

    Other separators, U+2028 and U+0085 among them, are no line break for the folding rule.

    Examples:
        ```{python}
        from babregen.spec import has_line_break

        print(has_line_break("one line"), has_line_break("two" + chr(10) + "lines"))
        ```
    """
    return "\n" in value or "\r" in value


def fold(value: str) -> str:
    """The folded value of a prose string: stripped, every line break one space.

    Each line break (CRLF, a lone CR or LF) with the blanks and tabs around it becomes one
    space; all other whitespace is kept. U+2028 and U+0085 are no line break for this rule.

    Args:
        value: The prose as loaded from TOML.

    Returns:
        str: The one-line paragraph.

    Raises:
        ValueError: If the stripped value holds a blank line; a prose field is one
            paragraph.

    Examples:
        ```{python}
        from babregen.spec import fold

        print(repr(fold("  Adds  numbers," + chr(10) + "   and sums them. ")))
        ```
    """
    value = value.strip()
    if _BLANK_LINE.search(value):
        raise ValueError("contains a blank line; a prose field holds one paragraph")
    return _LINE_BREAK.sub(" ", value)


def _fold(table: _Table, key: str, value: str, prose: bool) -> str:
    """Fold a prose value into one line, or refuse a line break in a name."""
    if not prose:
        if has_line_break(value):
            raise table.error(
                f"key '{key}' in {table.where} contains a line break; "
                "only a prose field may be wrapped",
                key,
            )
        return value
    try:
        return fold(value)
    except ValueError as exc:
        raise table.error(f"key '{key}' in {table.where} {exc}", key) from exc


def _missing(table: _Table, key: str) -> SpecError:
    return table.error(f"missing required key '{key}' in {table.where}")


def _empty(table: _Table, key: str) -> SpecError:
    return table.error(f"key '{key}' in {table.where} is empty", key)


def _read_text(table: _Table, entry: Field) -> str:
    """A ``text`` field: folded or checked, required, in its vocabulary, as `entry` says."""
    key = entry.key
    if key not in table.data:
        if entry.choices and entry.default is not None:
            return entry.default
        if entry.required:
            raise _missing(table, key)
        return ""
    value = _fold(table, key, table.text(key), entry.prose)
    if entry.choices:
        if value not in entry.choices:
            raise table.error(
                f"key '{key}' in {table.where} is {value!r}, "
                f"expected one of {entry.choices}",
                key,
            )
    elif (entry.nonblank or (entry.required and not entry.empty)) and not value.strip():
        raise _empty(table, key)
    return value


def _read_texts(table: _Table, entry: Field) -> tuple[str, ...]:
    """A ``texts`` field: every entry folded or checked, and not blank when `nonblank`."""
    values = tuple(
        _fold(table, entry.key, v, entry.prose) for v in table.strings(entry.key)
    )
    if entry.nonblank and not all(v.strip() for v in values):
        raise table.error(
            f"key '{entry.key}' in {table.where} holds an empty entry", entry.key
        )
    return values


def _read_table(table: _Table, entry: Field, root: str) -> dict:
    """A ``table`` or ``map`` entry, as a dict of the keys that are present."""
    key = entry.key
    raw = table.data.get(key)
    if entry.kind == "map" and entry.required and (raw is None or raw == {}):
        raise SpecError(f"missing required table [{key}]", path=table.source)
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise table.wrong(key, "a table")
    if entry.kind == "map":
        inner = _Table(raw, table.source, f"[{key}]", key)
        for name in raw:  # a key is a name too
            _fold(inner, name, name, False)
        return {
            name: tuple(_fold(inner, name, v, False) for v in inner.strings(name))
            for name in raw
        }
    inner = _Table(raw, table.source, f"[{key}] of {_WHERE[root]}", key)
    values = _read_fields(inner, entry.items, root)
    return {name: values[name] for name in raw}


def _read_tables(table: _Table, entry: Field, root: str) -> tuple[dict, ...]:
    """A ``tables`` entry: every item read against the fields of `entry.items`."""
    items, seen = [], set()
    unique = next((f for f in entry.items if f.unique), None)
    for child in table.tables(entry.key, entry.label):
        if unique is not None:  # the identity comes first: it names the item
            value = _read_text(child, unique)
            if value in seen:
                raise child.error(
                    f"{entry.key} {unique.key} '{value}' appears twice", unique.key
                )
            seen.add(value)
        items.append(_read_fields(child, entry.items, root))
    return tuple(items)


def _read_fields(table: _Table, fields: tuple[Field, ...], root: str) -> dict:
    """Read `table` against `fields`: unknown keys first, then every entry in order."""
    table.only({entry.key for entry in fields})
    values: dict[str, object] = {}
    for entry in fields:
        match entry.kind:
            case "text":
                values[entry.key] = _read_text(table, entry)
            case "texts":
                values[entry.key] = _read_texts(table, entry)
            case "pairs":
                values[entry.key] = tuple(
                    tuple(_fold(table, entry.key, s, False) for s in pair)
                    for pair in table.pairs(entry.key)
                )
            case "date":
                value = table.when(entry.key)
                if value is None and entry.required:
                    raise _missing(table, entry.key)
                values[entry.key] = value
            case "table" | "map":
                values[entry.key] = _read_table(table, entry, root)
            case "tables":
                values[entry.key] = _read_tables(table, entry, root)
    return values


def _read_record(path: Path, kind: str) -> dict:
    """Read the TOML file `path` as a record of `kind` against `FIELDS`."""
    data = _read(path)
    return _read_fields(_Table(data, path, _WHERE[kind]), FIELDS[kind], kind)


def _source_dir(value: str, source: Path | None = None) -> str:
    """Normalise `source_dir` (``"src/"`` and ``"./src"`` are ``"src"``, ``"."`` stays).

    Raises:
        SpecError: If it is empty, absolute or leaves the repository (a ``..`` part).
    """
    path = PurePosixPath(value)
    if not value.strip():
        problem = "is empty"
    elif path.is_absolute() or PureWindowsPath(value).is_absolute():
        problem = "is absolute"
    elif ".." in path.parts:
        problem = "leaves the repository"
    else:
        return path.as_posix()
    raise SpecError(
        f"source_dir {value!r} {problem}: it must be a relative path inside the repository",
        path=source,
    )


def locate(
    path: Path | str, key: str, value: str | None = None, top_level: bool = False
) -> int | None:
    """Find the line of a TOML key such as ``id = "C-1"``, or of a table header, in a file.

    ``tomllib`` keeps no positions, so this is a line-oriented text search. It looks for
    a line that holds the key, an equals sign and the quoted value, for example
    ``module = "core"``. The key may be bare or quoted. Without `value` any line with
    the key matches, and so does the header ``[key]`` or ``[[key]]`` of a table of that
    name. A key that appears on several lines is ambiguous, so the search
    then returns None rather than a possibly wrong line. With `top_level` only the lines
    before the first table header (``[x]`` or ``[[x]]``) are searched, so a unit-level key
    such as ``evaluations`` is not confused with the same key of an ``[[intent]]`` item.

    Args:
        path: The TOML file.
        key: The key, for example ``"id"`` or ``"summary"``, or a table name.
        value: The string value, without quotes. None matches the key alone.
        top_level: Search only the part of the file before the first table header.

    Returns:
        int | None: The 1-based line number, or None if the file cannot be read, the
            line is missing or it is not unique.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import make_sample_repo
        from babregen.spec import locate

        with TemporaryDirectory() as tmp:
            root = make_sample_repo(Path(tmp) / "demo")
            unit = root / "regen" / "units" / "core.calc.toml"
            print(locate(unit, "summary", "Adds numbers."))
            print(locate(unit, "summary", "No such summary."))
            print(locate(unit, "evaluations"), locate(unit, "evaluations", top_level=True))
            print(locate(unit, "consumers"))
        ```
    """
    lines = _source_lines(Path(path))
    if top_level:
        lines = lines[: _first_header(lines)]
    assignment, header = _assignment(key, value), _header(key)
    hits = [
        number
        for number, text in enumerate(lines, 1)
        if assignment.match(text) or (value is None and header.match(text))
    ]
    return hits[0] if len(hits) == 1 else None


def locate_name(
    path: Path | str, key: str, name: str, item_id: str | None = None
) -> int | None:
    """Find the line of a name inside the array that holds it.

    A finding about a name in ``evaluations = [...]`` is more useful at the line of that
    name than at the line of the key, when the array stands on several lines. The search
    is over the array of `key` at the top of the file (no `item_id`) or in the
    ``[[intent]]`` item whose ``id`` is `item_id`. A name that is not found in the array
    (an escaped one, say) gives the line of the key.

    Args:
        path: The TOML file.
        key: The key of the array, for example ``"evaluations"`` or ``"decisions"``.
        name: The string to find, without quotes.
        item_id: The id of the intent item, or None for the top of the file.

    Returns:
        int | None: The 1-based line, or None if the file cannot be read, the item or the
            key does not exist or the key is not unique in its scope.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import make_sample_repo
        from babregen.spec import locate_name

        with TemporaryDirectory() as tmp:
            root = make_sample_repo(Path(tmp) / "demo")
            unit = root / "regen" / "units" / "core.calc.toml"
            print(locate_name(unit, "evaluations", "test_add", item_id="C-1"))
            print(locate_name(unit, "public", "add"))
        ```
    """
    text = _source_text(Path(path))
    if text is None:
        return None
    lines = _source_lines(Path(path))
    scope, first = lines[: _first_header(lines)], 1
    if item_id is not None:
        starts = [
            n for n, line in enumerate(lines) if _header("intent", True).match(line)
        ]
        for start in starts:
            body = lines[start + 1 :]
            body = body[: _first_header(body)]
            if any(_assignment("id", item_id).match(line) for line in body):
                scope, first = body, start + 2
                break
        else:
            return None
    head = _unique(scope, _assignment(key), first)
    if head is None:
        return None
    # Scan the array that the key opens, skipping strings and comments, for the name.
    raw = text.split("\n")
    begin = sum(len(line) + 1 for line in raw[: head - 1])
    begin += raw[head - 1].find("=") + 1
    depth = 0
    for kind, start, end in toml_tokens(text[begin:]):
        if kind == "char":
            depth += {"[": 1, "]": -1}.get(text[begin + start], 0)
            if depth == 0 and text[begin + start] == "]":
                break
        elif kind == "string" and depth > 0:
            try:
                value = tomllib.loads("x = " + text[begin + start : begin + end])["x"]
            except tomllib.TOMLDecodeError:
                continue
            if value == name:
                return text.count("\n", 0, begin + start) + 1
        elif kind == "newline" and depth == 0:
            break
    return head


def find_repo_root(start: Path | str | None = None) -> Path:
    """Walk up from `start` to the first directory that holds ``regen/architecture.toml``.

    Args:
        start: Directory to start from. Defaults to the current working directory.

    Returns:
        Path: The repository root.

    Raises:
        FileNotFoundError: If no parent directory holds ``regen/architecture.toml``.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import find_repo_root, make_sample_repo

        with TemporaryDirectory() as tmp:
            root = make_sample_repo(Path(tmp) / "demo")
            print(find_repo_root(root / "src" / "samplepkg").name)
        ```
    """
    here = Path(start or Path.cwd()).resolve()
    for candidate in (here, *here.parents):
        if (candidate / "regen" / "architecture.toml").is_file():
            return candidate
    raise FileNotFoundError(f"no regen/architecture.toml above {here}")


def load_architecture(path: Path) -> Architecture:
    """Read ``regen/architecture.toml``.

    Args:
        path: Path of the file.

    Returns:
        Architecture: The parsed compilation target.

    Raises:
        SpecError: If a required field is missing, a key of the schema is unknown or a
            key of ``[pace]`` is not a pace.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import make_sample_repo
        from babregen.spec import load_architecture

        with TemporaryDirectory() as tmp:
            root = make_sample_repo(Path(tmp) / "demo")
            arch = load_architecture(root / "regen" / "architecture.toml")
            print(arch.package, sorted(arch.allowed))
        ```
    """
    values = _read_record(path, "architecture")
    return Architecture(
        package=values["package"],
        source_dir=_source_dir(values["source_dir"], path),
        allowed=values["allowed"],
        pace_policy=values["pace"],
        conventions=values["conventions"],
        open_choices=values["open_choices"],
        decisions=values["decisions"],
        known_cycles=tuple((min(pair), max(pair)) for pair in values["known_cycles"]),
        scan_dirs=values["scan_dirs"] or ("src", "tests", "scripts"),
        doc_globs=values["doc_globs"],
        source=path,
    )


def module_path(root: Path, source_dir: str, package: str, name: str) -> str:
    """The repository-relative path of the module of a unit, derived from its name.

    That is ``<source_dir>/<a>/<b>/__init__.py`` if that file exists below `root`, else
    ``<source_dir>/<a>/<b>.py`` for the name ``<a>.<b>``, which starts with `package`; the
    package itself is its ``__init__.py``. A package directory therefore wins over a
    module of the same name. The path is POSIX, normalised (``source_dir`` ``"src/"`` and
    ``"./src"`` are ``src``; ``"."`` adds nothing) and never starts with ``./``. The file
    need not exist: the check reports a unit whose module is missing.

    Args:
        root: The repository root, where a package directory is looked for.
        source_dir: The ``source_dir`` of the architecture.
        package: The top-level package.
        name: The dotted module name, which starts with `package`.

    Returns:
        str: The repository-relative POSIX path.

    Raises:
        SpecError: If `source_dir` is empty, absolute or leaves the repository.

    Examples:
        ```{python}
        from pathlib import Path

        from babregen.spec import module_path

        print(module_path(Path("."), "src/", "pkg", "pkg.core.calc"))
        ```
    """
    base = PurePosixPath(_source_dir(source_dir), *name.split("."))
    if name == package or (root / base / "__init__.py").is_file():
        return (base / "__init__.py").as_posix()
    return base.with_name(base.name + ".py").as_posix()


def _unit_name(path: Path, package: str) -> str:
    """The unit named by a record: ``<package>.<stem>``, the package for the stem ``__init__``.

    The stem is a dotted module name below the package (``core.sub.mod`` is the module
    ``<package>.core.sub.mod``): every part must be a Python identifier, and no part may be
    ``__init__``, which the record of a package replaces by its directory name.
    """
    stem = path.stem
    if stem == "__init__":
        return package
    parts = stem.split(".")
    if parts[-1] == "__init__" and len(parts) > 1:
        raise SpecError(
            f"the stem '{stem}' names no module; the record of the package "
            f"{package}.{'.'.join(parts[:-1])} is {'.'.join(parts[:-1])}.toml",
            path=path,
        )
    if not all(part.isidentifier() for part in parts) or "__init__" in parts:
        raise SpecError(
            f"the stem '{stem}' is not a dotted module name "
            "(every part must be a Python identifier)",
            path=path,
        )
    return f"{package}.{stem}"


_TOOL_NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._+-]*")
"""An entry of ``requires``: a name as it is typed, never a path or an option."""


def load_unit(path: Path, architecture: Architecture) -> Unit:
    """Read one ``regen/units/<stem>.toml`` file.

    The unit is named ``<package>.<stem>`` after the architecture's package (the stem
    ``__init__`` names the package itself), and its module path is derived from that
    name; the record holds neither. A dotted stem is a nested module (``core.sub.mod.toml``
    is ``<package>.core.sub.mod``), so a module outside ``<source_dir>/<package>/`` cannot
    be a unit.

    Args:
        path: Path of the file.
        architecture: The architecture the unit belongs to.

    Returns:
        Unit: The parsed unit.

    Raises:
        SpecError: If a required field is missing, a value has the wrong type, a key of
            the schema is unknown, a consumer kind is unknown, an intent id repeats or
            the stem is not a dotted module name (a part that is not an identifier, or
            ``__init__`` as a part: the record of a package is ``<package dir>.toml``),
            or an entry of ``requires`` is not the plain name of an executable.
            A missing or unknown ``pace`` is no error here: ``check`` reports it.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import make_sample_repo
        from babregen.spec import load_architecture, load_unit

        with TemporaryDirectory() as tmp:
            root = make_sample_repo(Path(tmp) / "demo")
            arch = load_architecture(root / "regen" / "architecture.toml")
            unit = load_unit(root / "regen" / "units" / "core.calc.toml", arch)
            print(unit.name, unit.path, [item.id for item in unit.intent])
        ```
    """
    name = _unit_name(path, architecture.package)
    values = _read_record(path, "unit")
    for tool in values["requires"]:
        if not _TOOL_NAME.fullmatch(tool):
            raise SpecError(
                f"{path}: requires names '{tool}': give the name of an executable as "
                "it is typed, without a directory (letters, digits, '.', '_', '+', '-')"
            )
    return Unit(
        name=name,
        path=module_path(
            path.parents[2],  # <root>/regen/units/<stem>.toml
            architecture.source_dir,
            architecture.package,
            name,
        ),
        summary=values["summary"],
        pace=values["pace"],
        public=values["public"],
        depends_on=values["depends_on"],
        evaluations=values["evaluations"],
        unit_tests=values["unit_tests"],
        intent=tuple(IntentItem(**item) for item in values["intent"]),
        consumers=tuple(Consumer(**item) for item in values["consumers"]),
        source=path,
        requires=tuple(dict.fromkeys(values["requires"])),
    )


def load_decision(path: Path) -> Decision:
    """Read one ``regen/decisions/<id>.toml`` provenance record.

    Args:
        path: Path of the file. Its stem is the decision id.

    Returns:
        Decision: The parsed record.

    Raises:
        SpecError: If a required field is missing, a key of the schema is unknown, a
            date is malformed or a vocabulary value is unknown.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import make_sample_repo
        from babregen.spec import load_decision

        with TemporaryDirectory() as tmp:
            root = make_sample_repo(Path(tmp) / "demo")
            decision = load_decision(root / "regen" / "decisions" / "why-add.toml")
            print(decision.id, decision.title)
        ```
    """
    values = _read_record(path, "decision")
    return Decision(
        id=path.stem,
        alternatives=tuple(Alternative(**item) for item in values.pop("alternatives")),
        source=path,
        **values,
    )


def load_evidence(path: Path) -> Evidence:
    """Read one ``regen/evidence/<id>.toml`` evidence record.

    Args:
        path: Path of the file. Its stem is the id of the record.

    Returns:
        Evidence: The parsed record.

    Raises:
        SpecError: If a required field is missing, a key of the schema is unknown, a
            date is malformed or the status is unknown.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen.explain import example_text
        from babregen.spec import load_evidence

        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "2026-12-18-calc-c-1.toml"
            path.write_text(example_text("evidence"), encoding="utf-8")
            seen = load_evidence(path)
            print(seen.id, seen.unit, seen.status)
        ```
    """
    values = _read_record(path, "evidence")
    return Evidence(id=path.stem, source=path, **values)


def load_suggestion(path: Path) -> Suggestion:
    """Read one ``regen/suggestions/<id>.toml`` suggestion record.

    Args:
        path: Path of the file. Its stem is the id of the record.

    Returns:
        Suggestion: The parsed record.

    Raises:
        SpecError: If a required field is missing, a key of the schema is unknown, the
            date is malformed or the status is unknown.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen.explain import example_text
        from babregen.spec import load_suggestion

        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "2026-12-18-calc.toml"
            path.write_text(example_text("suggestion"), encoding="utf-8")
            draft = load_suggestion(path)
            print(draft.id, draft.unit, draft.status)
        ```
    """
    values = _read_record(path, "suggestion")
    return Suggestion(id=path.stem, source=path, **values)


def load_spec(root: Path | str) -> RegenSpec:
    """Read the whole ``regen/`` tree below `root`.

    Args:
        root: Repository root (the directory that holds ``regen/``).

    Returns:
        RegenSpec: Architecture, units and decisions.

    Raises:
        SpecError: If any file is malformed or holds a key outside the schema.
        FileNotFoundError: If ``regen/architecture.toml`` does not exist.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import load_spec, make_sample_repo

        with TemporaryDirectory() as tmp:
            spec = load_spec(make_sample_repo(Path(tmp) / "demo"))
            print(len(spec.units), "unit,", len(spec.decisions), "decision")
        ```
    """
    root = Path(root).resolve()
    regen = root / "regen"
    spec = RegenSpec(
        root=root, architecture=load_architecture(regen / "architecture.toml")
    )
    for path in sorted((regen / "units").glob("*.toml")):
        unit = load_unit(path, spec.architecture)
        spec.units[unit.name] = unit
    for path in sorted((regen / "decisions").glob("*.toml")):
        spec.decisions[path.stem] = load_decision(path)
    for path in sorted((regen / "evidence").glob("*.toml")):
        spec.evidence[path.stem] = load_evidence(path)
    for path in sorted((regen / "suggestions").glob("*.toml")):
        spec.suggestions[path.stem] = load_suggestion(path)
    return spec


def toml_string(value: str) -> str:
    """The TOML basic string for `value`; the one string writer of the package.

    Args:
        value: Any string.

    Returns:
        str: The string in double quotes with every escape that TOML needs.

    Examples:
        ```{python}
        from babregen.spec import toml_string

        print(toml_string('say "hi"' + chr(10)))
        ```
    """
    # A JSON string is a valid TOML basic string (same escapes, u-escapes included); DEL
    # is the one control character JSON leaves bare and TOML does not allow.
    return json.dumps(value, ensure_ascii=False).replace("\x7f", "\\u007f")


def resolve_unit(spec: RegenSpec, name: str) -> Unit:
    """Find a unit by its dotted name or by a unique suffix of it.

    Args:
        spec: The loaded spec.
        name: Dotted module name (``"samplepkg.core.calc"``), or a suffix that
            identifies exactly one unit (``"core.calc"``, ``"calc"``).

    Returns:
        Unit: The matching unit.

    Raises:
        SpecError: If `name` matches no unit or more than one.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import SpecError, load_spec, make_sample_repo, resolve_unit

        with TemporaryDirectory() as tmp:
            spec = load_spec(make_sample_repo(Path(tmp) / "demo"))
            print(resolve_unit(spec, "core.calc").name)
            try:
                resolve_unit(spec, "nope")
            except SpecError as exc:
                print("SpecError:", exc)
        ```
    """
    if name in spec.units:
        return spec.units[name]
    matches = [
        u
        for u in spec.units.values()
        if u.name.endswith("." + name) or u.name.split(".", 1)[-1] == name
    ]
    if len(matches) == 1:
        return matches[0]
    known = {u.name.split(".", 1)[-1] for u in spec.units.values()} | set(spec.units)
    raise SpecError(
        f"unknown unit '{name}'; known: {sorted(spec.units)}",
        suggestion=similar(name, known),
    )
