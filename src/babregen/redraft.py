# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""What ``babregen new-unit`` drafts, compared with the unit record that a commit holds.

``babregen redraft`` answers one question for each unit: how much of the record can the
tool derive from the tree? It checks the commit out into a throw-away worktree, deletes the
record of the unit, drafts it again with `babregen.write.scaffold_unit` (with the pace of
the record), runs the static check on the draft and compares the two texts field by field.
The working tree is never touched. `compare_draft` is the pure comparison of two texts, and
`redraft` does the git work around it.
"""

from __future__ import annotations

import tomllib
from collections import Counter
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from pathlib import Path

import babregen._git as _git  # noqa: PLR0402 - the check reads "from babregen import" as the root package
from babregen._tools import ConfigurationError
from babregen.checks import Finding, run_checks
from babregen.judge import scratch_worktree
from babregen.spec import RegenSpec, SpecError, load_spec, resolve_unit
from babregen.write import scaffold_unit

__all__ = [
    "FORMAT",
    "DraftComparison",
    "compare_draft",
    "redraft",
    "redraft_cells",
    "redraft_commit",
    "redraft_document",
    "redraft_lines",
    "redraft_table",
]

FORMAT = 1
"""The number of the JSON format of `redraft_document`."""

_ARCHITECTURE = "regen/architecture.toml"
_TABLE_HEAD = (
    "unit | public names | dependencies | dependent files | test files | notes "
    "| intent items | lines"
)
_TABLE_RULE = "|---|---|---|---:|---:|---:|---:|---:|"


@dataclass(frozen=True)
class DraftComparison:
    """The draft of one unit against its record.

    Attributes:
        unit: Dotted module name.
        pace: The pace of the record, which the draft uses too.
        commit: The full hash of the commit that holds the record.
        keys: The sorted keys of the draft.
        public_same: Whether draft and record hold the same ``public``.
        depends_same: Whether draft and record hold the same ``depends_on``.
        roles_same: Whether draft and record hold the same ``unit_tests`` and the
            same ``evaluations``.
        kinds_same: Whether both map the same consumer references to the same kinds.
        dependent_files: Files of the record inside the repository: the consumers whose
            kind is not ``external``, the unit tests and the evaluation files.
        dependent_found: How many of them the draft lists, as a consumer, a unit test
            or an evaluation file.
        missed: The sorted names of the files that the draft lacks.
        undeclared: The sorted names that only the draft lists.
        test_files: Unit tests and evaluation files of the record.
        test_files_found: How many of them the draft lists in ``unit_tests`` or
            ``evaluations``.
        notes: Consumers of the record with a note that is not empty.
        draft_notes: The same for the draft.
        intent_items: Intent items of the record.
        draft_intent_items: Intent items of the draft.
        summary_same: Whether the summaries agree once whitespace is collapsed.
        lines: Lines of the record.
        draft_lines: Lines of the draft.
        errors: The sorted IDs of the findings of level error that the check reports
            for the draft.
        warnings: The IDs of the other findings, each with its number.
        draft_summary: The summary of the draft with its whitespace collapsed. It is the
            first paragraph of the docstring of the module.

    Examples:
        ```{python}
        from babregen.redraft import compare_draft

        record = 'summary = "S."\\npace = "fast"\\npublic = ["f"]\\n'
        row = compare_draft("pkg.m", record, record, [], "0" * 40)
        print(row.unit, row.pace, row.public_same, row.lines, row.draft_lines)
        ```
    """

    unit: str
    pace: str
    commit: str
    keys: tuple[str, ...]
    public_same: bool
    depends_same: bool
    roles_same: bool
    kinds_same: bool
    dependent_files: int
    dependent_found: int
    missed: tuple[str, ...]
    undeclared: tuple[str, ...]
    test_files: int
    test_files_found: int
    notes: int
    draft_notes: int
    intent_items: int
    draft_intent_items: int
    summary_same: bool
    lines: int
    draft_lines: int
    errors: tuple[str, ...]
    warnings: dict[str, int]
    draft_summary: str


def _flat(text: str) -> str:
    return " ".join(text.split())


def _kinds(record: dict) -> dict[str, str]:
    return {c["ref"]: c["kind"] for c in record.get("consumers", [])}


def _noted(record: dict) -> int:
    return sum(bool(c.get("note", "").strip()) for c in record.get("consumers", []))


def compare_draft(
    unit: str,
    record_text: str,
    draft_text: str,
    findings: Sequence[Finding],
    commit: str,
) -> DraftComparison:
    """Compare the draft of a unit with its record, field by field.

    The function reads two texts and a list of findings and starts nothing, so it needs
    neither git nor a repository.

    Args:
        unit: Dotted module name of the unit.
        record_text: The unit record as the commit holds it.
        draft_text: The draft that ``new-unit`` writes for the same module.
        findings: The findings of the check that concern the draft, as `redraft` selects
            them: the ones that name the record file or the unit.
        commit: The full hash of the commit, stored in the result.

    Returns:
        DraftComparison: Every value that ``babregen redraft`` reports for the unit.

    Raises:
        tomllib.TOMLDecodeError: If one of the texts is not TOML.

    Examples:
        ```{python}
        from babregen.checks import Finding
        from babregen.redraft import compare_draft

        record = (
            'summary = "S."\\npace = "slow"\\npublic = ["f"]\\nunit_tests = ["tests/t.py"]\\n'
            '[[consumers]]\\nref = "a.py"\\nkind = "code"\\nnote = "uses f"\\n'
        )
        draft = record.replace("uses f", "")
        found = [Finding("error", "INTENT01", "regen/units/m.toml", None, "no intent")]
        row = compare_draft("pkg.m", record, draft, found, "0" * 40)
        print(row.notes, row.draft_notes, row.errors, row.dependent_found, row.dependent_files)
        ```
    """
    record = tomllib.loads(record_text)
    draft = tomllib.loads(draft_text)
    tests = set(record.get("unit_tests", [])) | set(record.get("evaluations", []))
    inside = {c["ref"] for c in record.get("consumers", []) if c["kind"] != "external"}
    inside |= tests
    listed_tests = set(draft.get("unit_tests", [])) | set(draft.get("evaluations", []))
    found = set(_kinds(draft)) | listed_tests
    return DraftComparison(
        unit=unit,
        pace=record["pace"],
        commit=commit,
        keys=tuple(sorted(draft)),
        public_same=draft.get("public", []) == record.get("public", []),
        depends_same=draft.get("depends_on", []) == record.get("depends_on", []),
        roles_same=(draft.get("unit_tests", []), draft.get("evaluations", []))
        == (record.get("unit_tests", []), record.get("evaluations", [])),
        kinds_same=_kinds(draft) == _kinds(record),
        dependent_files=len(inside),
        dependent_found=len(found & inside),
        missed=tuple(sorted(inside - found)),
        undeclared=tuple(sorted(found - inside)),
        test_files=len(tests),
        test_files_found=len(tests & listed_tests),
        notes=_noted(record),
        draft_notes=_noted(draft),
        intent_items=len(record.get("intent", [])),
        draft_intent_items=len(draft.get("intent", [])),
        summary_same=_flat(draft["summary"]) == _flat(record["summary"]),
        lines=len(record_text.splitlines()),
        draft_lines=len(draft_text.splitlines()),
        errors=tuple(sorted({f.id for f in findings if f.level == "error"})),
        warnings=dict(
            sorted(Counter(f.id for f in findings if f.level != "error").items())
        ),
        draft_summary=_flat(draft["summary"]),
    )


def redraft_commit(root: Path, commit: str = "HEAD") -> str:
    """The full hash of the commit that `commit` names.

    Args:
        root: The project root, inside a git repository.
        commit: Any name of a commit that git resolves, ``HEAD`` by default.

    Returns:
        str: The full hash.

    Raises:
        ConfigurationError: If `commit` begins with a dash or is no commit of the
            repository, or `root` is in no git repository.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen._tools import ConfigurationError
        from babregen.redraft import redraft_commit

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            try:
                redraft_commit(root)
            except ConfigurationError as exc:
                print("no repository:", "not a git repository" in str(exc))
        ```
    """
    if commit.startswith("-"):
        raise ConfigurationError(f"a commit may not begin with '-': {commit}")
    return _git.commit_of(root, commit)


def redraft(
    root: Path, units: Sequence[str] = (), commit: str = "HEAD"
) -> list[DraftComparison]:
    """Draft the record of each unit again and compare it with the record of a commit.

    The commit is checked out into a temporary worktree outside the repository. There the
    record of a unit is deleted, the draft is made with the pace of the record and
    written in its place, the static check runs on that tree, and the record is put back
    before the next unit. The working tree of `root` is not changed. The worktree is
    removed again, also after an error.

    Args:
        root: The project root, inside a git repository.
        units: Unit names, each a dotted name or a unique suffix. Empty: every unit of
            the spec at `commit`.
        commit: The commit that holds the records, ``HEAD`` by default.

    Returns:
        list[DraftComparison]: One entry per unit, in the order given, or by name for
            every unit.

    Raises:
        ConfigurationError: If `commit` is no commit, `root` is in no git repository,
            the commit holds no ``regen/architecture.toml``, its records do not load,
            the module file of a unit is missing at it, or a record cannot be compared.
            The messages name the commit and the unit, never a temporary path.
        ExternalToolError: If git is not on ``PATH``.
        SpecError: If a unit is unknown or ambiguous.

    Examples:
        ```{python}
        import subprocess
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import make_sample_repo
        from babregen.redraft import redraft

        def git(root, *args):
            subprocess.run(
                ["git", "-c", "user.name=t", "-c", "user.email=t@example.org", *args],
                cwd=root, check=True, capture_output=True,
            )

        with TemporaryDirectory() as tmp:
            root = make_sample_repo(Path(tmp) / "demo")
            git(root, "init", "-q")
            git(root, "add", ".")
            git(root, "commit", "-q", "-m", "init")
            for row in redraft(root, ["calc"]):
                print(row.unit, row.public_same, row.draft_intent_items, row.errors)
        ```
    """
    full = redraft_commit(root, commit)
    short = full[:12]
    architecture = _git.blob(root, full, _ARCHITECTURE)
    if architecture is None:
        raise ConfigurationError(f"commit {short} holds no {_ARCHITECTURE}")

    def load(tree: Path) -> RegenSpec:
        try:
            return load_spec(tree)
        except SpecError as exc:  # the text of the error names the temporary tree
            raise ConfigurationError(
                f"the records at commit {short} do not load: {exc.detail}"
            ) from exc

    rows: list[DraftComparison] = []
    # The worktree deletes one file on entry. It is the architecture here, put back at once,
    # because the units that exist at the commit are not known before it is open.
    with scratch_worktree(root, full, _ARCHITECTURE) as tree:
        (tree / _ARCHITECTURE).write_bytes(architecture)
        spec = load(tree)
        chosen = (
            [resolve_unit(spec, name) for name in units]
            if units
            else [spec.units[name] for name in sorted(spec.units)]
        )
        for unit in chosen:
            record = unit.source
            kept = record.read_text(encoding="utf-8")
            record.unlink()
            try:
                try:
                    target, draft = scaffold_unit(load(tree), unit.name, unit.pace)
                except FileNotFoundError as exc:
                    raise ConfigurationError(
                        f"{unit.name}: its module file is missing at commit {short}"
                    ) from exc
                target.write_text(draft, encoding="utf-8")
                rel = target.relative_to(tree.resolve()).as_posix()
                found = [
                    f
                    for f in run_checks(load(tree))
                    if f.path == rel or f.message.startswith(f"{unit.name}:")
                ]
            finally:
                record.write_text(kept, encoding="utf-8")
            try:
                rows.append(compare_draft(unit.name, kept, draft, found, full))
            except (KeyError, TypeError, tomllib.TOMLDecodeError) as exc:
                raise ConfigurationError(
                    f"{unit.name}: the record at commit {short} cannot be compared "
                    f"with its draft ({type(exc).__name__})"
                ) from exc
    return rows


def _share(found: int, total: int) -> str:
    return f"{found} of {total}"


def _ids(row: DraftComparison) -> str:
    errors = ", ".join(row.errors) or "none"
    warnings = ", ".join(f"{id_} ({n})" for id_, n in row.warnings.items()) or "none"
    return f"errors {errors}. Warnings {warnings}."


def redraft_cells(rows: Sequence[DraftComparison]) -> list[list[str]]:
    """The cells of the comparison table: a header row, then one row for each unit.

    Args:
        rows: The result of `redraft`.

    Returns:
        list[list[str]]: The columns unit, public names, dependencies, dependent files,
            test files, notes, intent items and lines, as text. The first two columns
            after the unit say ``same`` or ``differ``, the others say ``N of M``: what
            the draft holds out of what the record holds.

    Examples:
        ```{python}
        from babregen.redraft import compare_draft, redraft_cells

        record = 'summary = "S."\\npace = "fast"\\npublic = ["f"]\\n'
        print(redraft_cells([compare_draft("pkg.m", record, record, [], "0" * 40)])[1])
        ```
    """
    return [
        [cell.strip() for cell in _TABLE_HEAD.split("|")],
        *(
            [
                row.unit,
                "same" if row.public_same else "differ",
                "same" if row.depends_same else "differ",
                _share(row.dependent_found, row.dependent_files),
                _share(row.test_files_found, row.test_files),
                _share(row.draft_notes, row.notes),
                _share(row.draft_intent_items, row.intent_items),
                _share(row.draft_lines, row.lines),
            ]
            for row in rows
        ),
    ]


def redraft_lines(rows: Sequence[DraftComparison]) -> list[str]:
    """The line of each unit under the table: its check IDs and its gaps.

    Args:
        rows: The result of `redraft`.

    Returns:
        list[str]: One line for each unit, always: the unit, then the check IDs of its
            draft by level, for example ``pkg.m: errors INTENT01. Warnings COMPACT05
            (3).``, with ``none`` where a level has no finding. Only when present, the
            line goes on with the missed and the undeclared files.

    Examples:
        ```{python}
        from babregen.redraft import compare_draft, redraft_lines

        record = 'summary = "S."\\npace = "fast"\\npublic = ["f"]\\n'
        print(redraft_lines([compare_draft("pkg.m", record, record, [], "0" * 40)]))
        ```
    """
    lines = []
    for row in rows:
        parts = [_ids(row)]
        if row.missed:
            parts.append("Missed: " + ", ".join(row.missed) + ".")
        if row.undeclared:
            parts.append("Undeclared: " + ", ".join(row.undeclared) + ".")
        lines.append(f"{row.unit}: " + " ".join(parts))
    return lines


def redraft_table(rows: Sequence[DraftComparison]) -> str:
    """The comparison as a Markdown table, with a line of check IDs for each unit.

    Args:
        rows: The result of `redraft`.

    Returns:
        str: A pipe table of `redraft_cells`. Under it comes the line of each unit
            from `redraft_lines`. There is no trailing newline.

    Examples:
        ```{python}
        from babregen.redraft import compare_draft, redraft_table

        record = 'summary = "S."\\npace = "fast"\\npublic = ["f"]\\n'
        print(redraft_table([compare_draft("pkg.m", record, record, [], "0" * 40)]))
        ```
    """
    head, *body = redraft_cells(rows)
    lines = [
        "| " + " | ".join(head) + " |",
        _TABLE_RULE,
        *("| " + " | ".join(cells) + " |" for cells in body),
    ]
    notes = redraft_lines(rows)
    return "\n".join([*lines, *([""] if notes else []), *notes])


def redraft_document(commit: str, rows: Sequence[DraftComparison]) -> dict:
    """The comparison as the document of ``babregen redraft --format json``.

    Args:
        commit: The full hash of the commit that was compared.
        rows: The result of `redraft`.

    Returns:
        dict: ``format`` (the integer `FORMAT`), ``commit`` and ``units``, a list with
            every field of `DraftComparison` for each unit, in the order of the fields.
            Sequences become lists.

    Examples:
        ```{python}
        import json

        from babregen.redraft import compare_draft, redraft_document

        record = 'summary = "S."\\npace = "fast"\\npublic = ["f"]\\n'
        row = compare_draft("pkg.m", record, record, [], "0" * 40)
        print(json.dumps(redraft_document("0" * 40, [row]))[:80])
        ```
    """
    return {
        "format": FORMAT,
        "commit": commit,
        "units": [
            {
                name: list(value) if isinstance(value, tuple) else value
                for name, value in asdict(row).items()
            }
            for row in rows
        ],
    }
