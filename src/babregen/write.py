# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Every command that writes a record: ``unit``, ``add decision``, ``add intent``, ``add consumer``.

A writer either creates a file or appends one complete ``[[...]]`` block to a record; it
never rewrites existing text, so comments, layout and line endings stay as they are.
Accepting a suggestion and settling an evidence record (`promote_evidence`,
`dismiss_evidence`) append the status and what follows from it to the record. All of
them share one protocol:

1. The old text is read, and the new text is the old text (plus a line break if it does not
   end in one), a blank line and the block.
2. Old and new text are parsed with `tomllib`, and the new value must equal the old value
   with exactly one item appended.
3. The new text is loaded with the strict loader of `babregen.spec`.
4. The text is written to a temporary file in the same directory, which then replaces the
   record (``os.replace``), or is linked to the new name when the file is created, so that
   a file that appeared meanwhile is never overwritten.

When a step fails nothing is written, and the error is a `SpecError` (exit code 2). With
``dry_run`` the steps 1 to 3 run and the text that would be created or appended is
returned; nothing is written. No writer asks a question. The prose that a writer is given
is folded as the loader folds it (blanks and tabs also collapse to one blank) and written
wrapped at the width of the project, without a backslash; every value is escaped, so that
it loads back as it was given.
"""

from __future__ import annotations

import ast
import copy
import os
import re
import shutil
import tempfile
import textwrap
import tomllib
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path, PurePosixPath

from babregen.checks import (
    Finding,
    check_decisions,
    check_evidence,
    check_suggestions,
    check_unit,
)
from babregen.scan import (
    defined_evaluations,
    find_importers,
    imports_of,
    parse_file,
    public_names,
)
from babregen.spec import (
    DECISION_STATUSES,
    EVIDENCE_PREFIXES,
    FIELDS,
    PACES,
    Evidence,
    Field,
    RegenSpec,
    SpecError,
    Suggestion,
    Unit,
    fold,
    hint,
    load_architecture,
    load_decision,
    load_evidence,
    load_spec,
    load_suggestion,
    load_unit,
    module_path,
    resolve_unit,
    similar,
    toml_string,
)

__all__ = [
    "Written",
    "add_consumer",
    "add_evidence",
    "add_intent",
    "add_suggestion",
    "dismiss_evidence",
    "new_decision",
    "promote_evidence",
    "scaffold_unit",
    "write_unit",
]

_WIDTH = 96
_DECISION_ID = re.compile(r"[a-z0-9]+(?:[._-][a-z0-9]+)*")
_DECISION_ID_LENGTH = 100
_ITEM_ID = re.compile(r"(?P<prefix>.*-)(?P<number>\d+)")


@dataclass(frozen=True)
class Written:
    """What a writer did: the record, the text and, after a write, what is still open.

    Attributes:
        path: The record that was created or appended to.
        text: Exactly the text that was created (a new file) or appended (a blank line and
            one block), or, in a dry run, the text that would be.
        created: Whether the record is a new file.
        written: Whether the file was written; False in a dry run.
        findings: The findings of the check for the record after the write: ``check_unit``
            for a unit, the findings about the file for a decision. Empty in a dry run.
        next: One sentence that says what remains to be done.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import add_consumer, load_spec, make_sample_repo

        with TemporaryDirectory() as tmp:
            root = make_sample_repo(Path(tmp) / "demo")
            (root / "scripts").mkdir()
            (root / "scripts/use_it.py").write_text("from samplepkg.core import calc\\n")
            done = add_consumer(
                load_spec(root), "core.calc", "scripts/use_it.py", note="runs add"
            )
            print(done.report(root))
        ```
    """

    path: Path
    text: str
    created: bool
    written: bool
    findings: tuple[Finding, ...]
    next: str

    def report(self, root: Path) -> str:
        """The lines a command prints after a write: ``wrote PATH``, ``next:``, the findings.

        The findings come last, under ``still open (babregen check will report):``, and
        only when there are any, so that the two lines that say what happened and what to
        do are the first two.

        Args:
            root: The repository root, which the path is shown relative to.

        Returns:
            str: The lines, without a trailing line feed.
        """
        lines = [
            f"wrote {self.path.relative_to(root).as_posix()}",
            f"next: {self.next}",
        ]
        if self.findings:
            lines.append("still open (babregen check will report):")
            lines += [finding.format() for finding in self.findings]
        return "\n".join(lines)


# --- rendering: values to TOML text ---------------------------------------------------------


def _toml_list(key: str, values: Sequence[str]) -> str:
    """``key = [...]`` of names, on one line if it fits the width, else one name per line."""
    line = f"{key} = [" + ", ".join(toml_string(v) for v in values) + "]"
    if len(line) <= _WIDTH:
        return line
    return "\n".join(
        [f"{key} = ["] + [f"    {toml_string(v)}," for v in values] + ["]"]
    )


def _canon(value: str, key: str) -> str:
    """The prose as the writer keeps it: folded as the loader folds it, blanks collapsed."""
    try:
        return re.sub(r"[ \t]+", " ", fold(value))
    except ValueError as exc:
        raise SpecError(f"'{key}' {exc}") from exc


def _wrap(text: str, width: int) -> list[str]:
    """The lines of `text` wrapped at `width`, each escaped for the inside of ``\"\"\"``."""
    lines = textwrap.wrap(
        text, width, break_on_hyphens=False, break_long_words=False
    ) or [""]
    return [toml_string(line)[1:-1] for line in lines]


def _prose(key: str, value: str) -> str:
    """``key = "..."`` of a prose value; wrapped into a multi-line string when it is long."""
    text = _canon(value, key)
    single = f"{key} = {toml_string(text)}"
    if len(single) <= _WIDTH:
        return single
    lines = _wrap(text, _WIDTH)
    return "\n".join([f'{key} = """', *lines[:-1], f'{lines[-1]}"""'])


def _prose_list(key: str, values: Sequence[str]) -> str:
    """``key = [...]`` of prose values: one per line, a long one as a wrapped string."""
    texts = [_canon(v, key) for v in values]
    one = f"{key} = [" + ", ".join(toml_string(t) for t in texts) + "]"
    if len(one) <= _WIDTH:
        return one
    lines = [f"{key} = ["]
    for text in texts:
        short = f"    {toml_string(text)},"
        if len(short) <= _WIDTH:
            lines.append(short)
            continue
        wrapped = [f"    {line}" for line in _wrap(text, _WIDTH - 4)]
        lines += ['    """', *wrapped[:-1], f'{wrapped[-1]}""",']
    lines.append("]")
    return "\n".join(lines)


def _render(fields: tuple[Field, ...], values: Mapping[str, object]) -> list[str]:
    """The lines of a table or of a record: the keys `values` has, in the order of FIELDS.

    An array of tables is rendered as one ``[[key]]`` block per item, after the plain keys.
    """
    lines: list[str] = []
    blocks: list[str] = []
    for entry in fields:
        if entry.key not in values:
            continue
        value = values[entry.key]
        match entry.kind:
            case "text":
                assert isinstance(value, str)
                lines.append(
                    _prose(entry.key, value)
                    if entry.prose
                    else f"{entry.key} = {toml_string(value)}"
                )
            case "texts":
                assert isinstance(value, Sequence)
                lines.append(
                    _prose_list(entry.key, value)
                    if entry.prose
                    else _toml_list(entry.key, value)
                )
            case "date":
                assert isinstance(value, date)
                lines.append(f"{entry.key} = {value.isoformat()}")
            case "tables":
                assert isinstance(value, Sequence)
                for item in value:
                    blocks.append(
                        "\n".join([f"[[{entry.key}]]", *_render(entry.items, item)])
                    )
            case _:  # pragma: no cover - the writers use no other kind
                raise ValueError(f"cannot write a field of kind {entry.kind!r}")
    return lines + [part for block in blocks for part in ("", block)]


def _normal(
    fields: tuple[Field, ...],
    values: Mapping[str, object],
    prose: Callable[[str, str], str],
) -> dict:
    """`values` as the loader would hold them: prose passed through `prose`, lists as tuples."""
    found: dict[str, object] = {}
    for entry in fields:
        if entry.key not in values:
            continue
        value = values[entry.key]
        match entry.kind:
            case "text" if entry.prose:
                assert isinstance(value, str)
                found[entry.key] = prose(value, entry.key)
            case "texts":
                assert isinstance(value, (list, tuple))
                found[entry.key] = tuple(
                    prose(v, entry.key) if entry.prose else v for v in value
                )
            case "tables":
                assert isinstance(value, (list, tuple))
                found[entry.key] = tuple(
                    _normal(entry.items, item, prose) for item in value
                )
            case _:
                found[entry.key] = value
    return found


def _holds(
    fields: tuple[Field, ...], parsed: Mapping[str, object], given: Mapping[str, object]
) -> None:
    """Refuse a text that does not load back as the values that were given.

    The parsed values are folded; the given ones are folded and have their blanks
    collapsed, which is what the writer wrote.
    """
    found = _normal(fields, parsed, lambda value, key: fold(value))
    wanted = _normal(fields, given, _canon)
    key = _first_difference(found, wanted)
    if key is not None:
        raise SpecError(
            f"the value of '{key}' would not load back as it was given: wrapping cannot "
            "keep every whitespace or control character in a prose value"
        )


def _first_difference(found: object, wanted: object, key: str = "") -> str | None:
    """The key of the first value in which `found` and `wanted` differ, or None."""
    if isinstance(found, dict) and isinstance(wanted, dict):
        for name in [*wanted, *(n for n in found if n not in wanted)]:
            inner = _first_difference(found.get(name), wanted.get(name), name)
            if inner is not None:
                return inner
        return None
    if (
        isinstance(found, tuple)
        and isinstance(wanted, tuple)
        and len(found) == len(wanted)
    ):
        for one, other in zip(found, wanted, strict=True):
            inner = _first_difference(one, other, key)
            if inner is not None:
                return inner
        return None
    return None if found == wanted else key


# --- the write protocol ---------------------------------------------------------------------


def _relative(spec: RegenSpec, path: Path) -> str:
    return path.relative_to(spec.root).as_posix()


def _parse(text: str, path: Path, what: str) -> dict:
    try:
        return tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise SpecError(f"{what} does not parse ({exc})", path=path) from exc


def _header(spec: RegenSpec) -> list[str]:
    """The SPDX lines of ``architecture.toml``, which a new record carries as well."""
    return [
        line
        for line in spec.architecture.source.read_text(encoding="utf-8").splitlines()
        if line.startswith("# SPDX-")
    ]


def _load_copy(
    path: Path, text: str, layout: str, load: Callable[[Path], object]
) -> None:
    """Run the strict loader on `text` as if it were the file `path`.

    The loaders read a file and take the unit or decision name from its name, so the text
    is put in a scratch directory under the relative name `layout`; an error is reported
    against the real path.
    """
    try:
        with tempfile.TemporaryDirectory(prefix="babregen-") as scratch:
            copy_path = Path(scratch) / layout
            copy_path.parent.mkdir(parents=True, exist_ok=True)
            copy_path.write_bytes(text.encode("utf-8"))
            try:
                load(copy_path)
            except SpecError as exc:
                raise SpecError(
                    f"the record would not load: {exc.detail}",
                    path=path,
                    line=exc.line,
                    suggestion=exc.suggestion,
                ) from exc
    except OSError as exc:
        raise SpecError(f"cannot check {path.name}: {exc.strerror}") from exc


def _commit(path: Path, data: bytes, old: bytes | None) -> None:
    """Write `data` to a temporary file next to `path`, then replace or link it into place.

    `old` is the content that was read (None for a new file). A file that changed since is
    not replaced, and a new file is never written over one that exists.
    """
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        descriptor, name = tempfile.mkstemp(
            dir=path.parent, prefix=f".{path.name}.", suffix=".tmp"
        )
    except OSError as exc:
        raise SpecError(f"cannot write {path}: {exc.strerror}") from exc
    scratch = Path(name)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        if old is None:
            umask = os.umask(0)
            os.umask(umask)
            os.chmod(scratch, 0o666 & ~umask)  # mkstemp makes a private file
            try:
                os.link(scratch, path)
            except FileExistsError:
                raise SpecError(f"{path} already exists") from None
            except OSError:  # no hard links on this file system: still exclusive
                try:
                    with path.open("xb") as target:
                        target.write(data)
                except FileExistsError:
                    raise SpecError(f"{path} already exists") from None
        else:
            if path.read_bytes() != old:
                raise SpecError(f"{path} changed while it was being written")
            shutil.copymode(path, scratch)
            os.replace(scratch, path)
    except OSError as exc:
        raise SpecError(f"cannot write {path}: {exc.strerror}") from exc
    finally:
        scratch.unlink(missing_ok=True)


def _create(
    path: Path,
    text: str,
    layout: str,
    load: Callable[[Path], object],
    dry_run: bool,
) -> tuple[str, bool]:
    """Create `path` with `text`; returns the text and whether the file was written."""
    try:
        exists = path.exists()
    except OSError as exc:
        raise SpecError(f"cannot write {path}: {exc.strerror}") from exc
    if exists:
        raise SpecError(f"{path} already exists")
    _parse(text, path, "the new record")
    _load_copy(path, text, layout, load)
    if dry_run:
        return text, False
    _commit(path, text.encode("utf-8"), None)
    return text, True


def _append(
    spec: RegenSpec,
    path: Path,
    block: str,
    array: str,
    layout: str,
    load: Callable[[Path], object],
    dry_run: bool,
) -> tuple[str, bool]:
    """Append `block`, one ``[[array]]`` item, to `path`; returns the appended text and
    whether the file was written."""
    rel = _relative(spec, path)
    real = Path(
        os.path.realpath(path)
    )  # a symbolic link stays a link: its target is written
    try:
        old = real.read_bytes()
        old_text = old.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise SpecError(f"{rel} is not UTF-8 text ({exc})") from exc
    except OSError as exc:
        raise SpecError(f"cannot read {rel}: {exc.strerror}") from exc
    if not os.access(real, os.W_OK):
        raise SpecError(f"{rel} is read-only")
    old_data = _parse(old_text, path, "the record")
    # The line ending of the last line that has one; "\n" for a record without any.
    breaks = re.findall(r"\r?\n", old_text)
    eol = breaks[-1] if breaks else "\n"
    appended = ("" if old_text.endswith("\n") else eol) + eol + block.replace("\n", eol)
    item = _parse(block, path, "the new block")
    if list(item) != [array] or len(item[array]) != 1:  # pragma: no cover - ours
        raise SpecError(f"the new block is not one [[{array}]] item")
    try:
        new_data = tomllib.loads(old_text + appended)
    except tomllib.TOMLDecodeError as exc:
        if array in old_data:
            raise SpecError(
                f"cannot append [[{array}]] to {rel}: it keeps '{array}' in a form that "
                f"takes no new table (an inline array); write [[{array}]] tables by hand",
                path=path,
            ) from exc
        raise SpecError(
            f"the record with the new block does not parse ({exc})", path=path
        ) from exc
    expected = copy.deepcopy(old_data)
    expected.setdefault(array, []).append(item[array][0])
    if new_data != expected:  # pragma: no cover - a block that changes old values
        raise SpecError(
            f"the new block would change more than one item of {rel}", path=path
        )
    _load_copy(path, old_text + appended, layout, load)
    if dry_run:
        return appended, False
    _commit(real, old + appended.encode("utf-8"), old)
    return appended, True


def _result(
    spec: RegenSpec,
    path: Path,
    done: tuple[str, bool],
    created: bool,
    findings: Callable[[RegenSpec], list[Finding]],
    next_: str,
) -> Written:
    text, written = done
    return Written(
        path=path,
        text=text,
        created=created,
        written=written,
        findings=tuple(findings(load_spec(spec.root)) if written else ()),
        next=next_,
    )


def _problems(problems: list[tuple[str, str | None]]) -> None:
    """Raise one `SpecError` for all problems; with one, its suggestion is the error's."""
    if len(problems) == 1:
        raise SpecError(problems[0][0], suggestion=problems[0][1])
    if problems:
        raise SpecError(
            f"{len(problems)} problems:\n"
            + "\n".join(f"  {text}{hint(close)}" for text, close in problems)
        )


def _no_duplicates(option: str, values: Sequence[str]) -> None:
    for value in values:
        if values.count(value) > 1:
            raise SpecError(f"{option} '{value}' is given twice")


# --- unit -------------------------------------------------------------------------------


def _kind_of(ref: str, source_dir: str) -> str:
    """The kind of a consumer file: the rule of ``unit`` and of ``add consumer``.

    A file that is not Python is a ``doc``, a Python file below the source directory is
    ``code``, one below ``tests`` is a ``test``, any other is ``code``.
    """
    top = ref.split("/", 1)[0]
    if not ref.endswith(".py"):
        return "doc"
    if top == source_dir:
        return "code"
    return "test" if top == "tests" else "code"


def scaffold_unit(spec: RegenSpec, module: str, pace: str) -> tuple[Path, str]:
    """Draft ``regen/units/<unit>.toml`` for a module that has no unit record yet.

    Everything that can be read from the tree is filled in: the first paragraph of the
    module docstring as summary, the public names (``__all__``, else public defs,
    classes and upper-case constants), the package imports as ``depends_on``, and every
    file that references the module as a consumer (test files named after the module as
    ``unit_tests``, and ``tests/test_regen_eval_<module>.py``, which the unit's durable
    evaluations are written in, as ``evaluations``). The record names neither the unit nor its path: both follow from the
    file name. What only a person can supply is left open: the intent items, the
    evaluations, the decisions and the external consumers. The
    draft therefore fails ``check`` with ``INTENT01`` until at least one intent item is
    written, so a scaffold can never pass the check unreviewed.

    Args:
        spec: The loaded spec.
        module: Dotted module name, with or without the package prefix.
        pace: ``fast``, ``medium`` or ``slow``.

    Returns:
        tuple[Path, str]: Target path of the record and its TOML text.

    Raises:
        SpecError: If the module already has a unit record or `pace` is unknown.
        FileNotFoundError: If the module has no file below the source directory.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import load_spec, make_sample_repo, scaffold_unit

        with TemporaryDirectory() as tmp:
            root = make_sample_repo(Path(tmp) / "demo")
            (root / "regen/units/core.calc.toml").unlink()
            target, text = scaffold_unit(load_spec(root), "core.calc", "slow")
            print(target.relative_to(root))
            print([line for line in text.splitlines() if line.startswith(("pace", "public"))])
        ```
    """
    arch = spec.architecture
    name = (
        module if module.split(".")[0] == arch.package else f"{arch.package}.{module}"
    )
    stem = name.split(".", 1)[1] if "." in name else "__init__"
    target = spec.root / "regen" / "units" / f"{stem}.toml"
    if name in spec.units:
        raise SpecError(
            f"unit '{name}' is already defined in {spec.units[name].source}"
        )
    if target.exists():
        raise SpecError(f"{target} already exists")
    if pace not in PACES:
        raise SpecError(f"pace {pace!r} is not one of {', '.join(PACES)}")
    rel = module_path(spec.root, arch.source_dir, arch.package, name)
    impl = spec.root / rel
    if not impl.is_file():
        raise FileNotFoundError(f"module '{name}' has no file {rel}")
    tree = parse_file(impl)
    if tree is None:
        raise SpecError(f"{rel} does not parse")
    doc = (ast.get_docstring(tree) or "").split("\n\n")[0]
    summary = " ".join(doc.split()) or f"TODO: what {name} is for."
    public = public_names(tree)
    depends_on = sorted(
        {
            t
            for t, _ in imports_of(tree, name, impl.name == "__init__.py")
            if t.split(".")[0] == arch.package and t != name
        }
    )
    leaf = name.rpartition(".")[2]
    evaluations: list[str] = []
    unit_tests: list[str] = []
    consumers: list[tuple[str, str]] = []
    importers = find_importers(
        spec.root,
        name,
        public,
        source_dir=arch.source_dir,
        scan_dirs=arch.scan_dirs,
        doc_globs=arch.doc_globs,
    )
    for ref in importers:
        if ref == f"tests/test_regen_eval_{leaf}.py":
            evaluations.append(ref)
        elif (
            ref.endswith(".py")
            and ref.split("/", 1)[0] == "tests"
            and Path(ref).stem.startswith(f"test_{leaf}")
        ):
            unit_tests.append(ref)
        else:
            consumers.append((ref, _kind_of(ref, arch.source_dir)))

    header = _header(spec)
    lines = (
        header
        + [""] * bool(header)
        + [
            f"# Drafted by `babregen unit` on {datetime.now(UTC).date().isoformat()}. Review every field;",
            "# `babregen check` fails with INTENT01 until the first [[intent]] item is written.",
            "",
            _prose("summary", summary),
            f"pace = {toml_string(pace)}",
            _toml_list("public", public),
            _toml_list("depends_on", depends_on),
            (
                _toml_list("evaluations", evaluations)
                if evaluations
                else f"evaluations = []  # e.g. tests/test_regen_eval_{leaf}.py, marked pytest.mark.regen"
            ),
            _toml_list("unit_tests", unit_tests),
            "",
            '# Intent: what must stay true for any implementation, and why. Ask "what would a',
            '# competent stranger get wrong?" and turn every incident that touched the module into',
            "# an item with an evaluation and a decision record. `babregen add intent` appends one.",
            "#",
            "# [[intent]]",
            f'# id = "{leaf[:3].upper()}-1"',
            '# scope = ""  # where the requirement applies',
            '# invariant = ""  # what must remain true',
            '# reason = ""  # why the invariant matters',
            "# evaluations = []  # test functions in the evaluation files above",
            "# decisions = []  # ids of regen/decisions/<id>.toml",
        ]
    )
    for ref, kind in consumers:
        lines += [
            "",
            "[[consumers]]",
            f"ref = {toml_string(ref)}",
            f'kind = "{kind}"',
            'note = ""',
        ]
    lines += [
        "",
        '# Add what the tree cannot show as kind = "external": downstream files',
        '# (ref = "<repo>:<path>"), scheduled runs and people (a free-text ref).',
        "# `babregen add consumer` appends a consumer; say in its note what it relies on.",
    ]
    return target, "\n".join(lines) + "\n"


def write_unit(spec: RegenSpec, module: str, pace: str) -> Written:
    """Write the draft of `scaffold_unit` to disk, reload it and check it.

    This is the sequence behind ``babregen unit`` without ``--dry-run``: draft the
    record, load the draft with the strict loader, create the file in ``regen/units/``
    without overwriting one that exists, load the file that now exists and run the unit
    check on it, so the caller sees at once what is still open.

    Args:
        spec: The loaded spec.
        module: Dotted module name, with or without the package prefix.
        pace: ``fast``, ``medium`` or ``slow``.

    Returns:
        Written: The new record (``path``, ``text``), with ``findings`` the findings of
            `babregen.check_unit` on it (a fresh draft always has ``INTENT01``) and the
            ``next`` step; ``report`` formats them as the command prints them.

    Raises:
        SpecError: If the module already has a unit record, `pace` is unknown, the draft
            does not load or the file cannot be written.
        FileNotFoundError: If the module has no file below the source directory.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import load_spec, make_sample_repo, write_unit

        with TemporaryDirectory() as tmp:
            root = make_sample_repo(Path(tmp) / "demo")
            (root / "regen/units/core.calc.toml").unlink()
            done = write_unit(load_spec(root), "core.calc", "slow")
            print(done.path.relative_to(root))
            print([f.id for f in done.findings])
        ```
    """
    target, text = scaffold_unit(spec, module, pace)
    _create(
        target,
        text,
        f"regen/units/{target.name}",
        lambda path: load_unit(path, spec.architecture),
        dry_run=False,
    )
    fresh = load_spec(spec.root)
    unit = load_unit(target, fresh.architecture)
    return Written(
        path=target,
        text=text,
        created=True,
        written=True,
        findings=tuple(check_unit(fresh, fresh.units[unit.name])),
        next="write the intent items and evaluations, then run babregen check",
    )


# --- add decision ---------------------------------------------------------------------------


def _repository_path(
    spec: RegenSpec, ref: str, what: str, *, file_only: bool = False
) -> Path:
    """Require `ref` to be an existing, plain, repository-relative path; else a `SpecError`.

    The path must stay inside the repository after symbolic links are followed, and with
    `file_only` it must be a file. A similar name from the directory of `ref` is the
    suggestion of the error. Returns the resolved path.
    """
    path = PurePosixPath(ref)
    if path.is_absolute() or ".." in path.parts or path.as_posix() != ref:
        raise SpecError(
            f"{what} '{ref}' is not a repository-relative path in its plain form "
            "(no leading ./, no .., no trailing /)"
        )
    target = spec.root / ref
    if target.exists():
        real = target.resolve()
        if not real.is_relative_to(spec.root.resolve()):
            raise SpecError(f"{what} '{ref}' leads out of the repository")
        if file_only and not real.is_file():
            raise SpecError(f"{what} '{ref}' is not a file")
        return real
    siblings = (
        sorted(p.name for p in target.parent.iterdir())
        if target.parent.is_dir()
        else []
    )
    close = similar(path.name, siblings)
    raise SpecError(
        f"{what} '{ref}' does not exist",
        suggestion=str(path.with_name(close)) if close else None,
    )


def new_decision(
    spec: RegenSpec,
    decision_id: str,
    *,
    title: str,
    driver: str,
    decision: str,
    approved_by: str,
    decided_on: date | None = None,
    status: str = "active",
    review_after: date | None = None,
    evidence: Sequence[str] = (),
    assumes: Sequence[str] = (),
    alternatives: Sequence[tuple[str, str]] = (),
    cite: bool = False,
    dry_run: bool = False,
) -> Written:
    """Create ``regen/decisions/<id>.toml``: the writer behind ``babregen add decision``.

    The file is created and never overwritten. The text is the SPDX header of the
    architecture, the keys that were given in the order of the schema, and one
    ``[[alternatives]]`` block per rejected option. Nothing is made up: a key that has no
    value is left out, and the loader rejects a required value that is empty.

    With `cite` the id is also added to ``decisions`` of ``regen/architecture.toml``, which
    cites the record for the whole package. This is the one place where a writer changes a
    line that exists: the id is put at the end of the list, which must be written on one
    line, and every other byte of the file stays. A list in another form is refused before
    the record is created.

    Args:
        spec: The loaded spec.
        decision_id: The id, which is the file name without ``.toml``: letters and digits,
            with ``.``, ``-`` or ``_`` between them.
        title: What was decided, in one line (prose).
        driver: What forced the decision (prose).
        decision: What was decided, and what it protects (prose).
        approved_by: Who stands behind the decision.
        decided_on: The date of the decision; today (UTC) by default.
        status: ``active`` (default), ``superseded`` or ``expired``.
        review_after: Date after which the check reports the record as due for review.
        evidence: References: ``file:<path>`` (which must exist), ``commit:<sha>``,
            ``KB:<entry>`` or ``url:<url>``.
        assumes: Conditions the decision rests on (prose).
        alternatives: Pairs of a rejected option and why it lost (prose).
        cite: Also add the id to ``decisions`` of ``regen/architecture.toml``.
        dry_run: Check everything and return the text, but write nothing.

    Returns:
        Written: The new file, its text and the findings of the check about it.

    Raises:
        SpecError: If the id is not valid, the file exists, the status or an evidence
            prefix is unknown, a ``file:`` evidence does not exist, a prose value holds a
            blank line, a name holds a line break or the result would not load; with
            `cite`, if ``decisions`` of the architecture is not written on one line.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import load_spec, make_sample_repo, new_decision

        with TemporaryDirectory() as tmp:
            root = make_sample_repo(Path(tmp) / "demo")
            done = new_decision(
                load_spec(root),
                "why-sub",
                title="Subtraction is provided",
                driver="A user asked for it.",
                decision="Provide sub next to add.",
                approved_by="maintainer",
                dry_run=True,
            )
            print(done.text)
        ```
    """
    if (
        not _DECISION_ID.fullmatch(decision_id)
        or decision_id.endswith(".toml")
        or len(decision_id) > _DECISION_ID_LENGTH
    ):
        raise SpecError(
            f"'{decision_id[:40]}' is not a decision id: lower-case letters and digits, with "
            f"., - or _ between them, at most {_DECISION_ID_LENGTH} characters, and not ending in "
            ".toml (it is the file name without .toml)"
        )
    if status not in DECISION_STATUSES:
        raise SpecError(
            f"status {status!r} is not one of {', '.join(DECISION_STATUSES)}"
        )
    _no_duplicates("evidence", evidence)
    when = decided_on or datetime.now(UTC).date()
    if review_after is not None and review_after <= when:
        raise SpecError(
            f"review_after {review_after.isoformat()} must be later than the date of the "
            f"decision, {when.isoformat()}"
        )
    problems: list[tuple[str, str | None]] = []
    for ref in evidence:
        kind, _, value = ref.partition(":")
        if kind not in EVIDENCE_PREFIXES:
            known = ", ".join(f"{p}:" for p in EVIDENCE_PREFIXES)
            problems.append(
                (f"evidence '{ref}' has an unknown prefix; use one of {known}", None)
            )
        elif not value.strip():
            problems.append((f"evidence '{ref}' has nothing after the prefix", None))
        elif kind == "file":
            try:
                _repository_path(spec, value, "evidence file")
            except SpecError as exc:
                close = f"file:{exc.suggestion}" if exc.suggestion else None
                problems.append((exc.detail, close))
    _problems(problems)
    values: dict[str, object] = {
        "title": title,
        "date": when,
        "status": status,
        "driver": driver,
        "decision": decision,
        "approved_by": approved_by,
    }
    if evidence:
        values["evidence"] = list(evidence)
    if assumes:
        values["assumes"] = list(assumes)
    if review_after:
        values["review_after"] = review_after
    if alternatives:
        values["alternatives"] = [
            {"option": option, "rejected_because": why} for option, why in alternatives
        ]
    fields = FIELDS["decision"]
    spdx = _header(spec)
    header = [*spdx, ""] if spdx else []
    block = "\n".join([*header, *_render(fields, values)]) + "\n"
    path = spec.root / "regen" / "decisions" / f"{decision_id}.toml"
    _holds(fields, _parse(block, path, "the new record"), values)
    cited = _cited(spec, decision_id) if cite else None
    done = _create(path, block, path.name, load_decision, dry_run)
    if cited is not None and done[1]:
        _commit(*cited)
    return _result(
        spec,
        path,
        done,
        True,
        lambda fresh: [
            f for f in check_decisions(fresh) if f.path == _relative(spec, path)
        ],
        (
            f"it is cited in `decisions` of {_relative(spec, spec.architecture.source)}; "
            "run babregen check"
            if cite
            else "cite it from an intent item (babregen add intent UNIT --decision "
            f"{decision_id}) or from `decisions` of architecture.toml, then run babregen check"
        ),
    )


def add_evidence(
    spec: RegenSpec,
    unit_name: str,
    intent_id: str | None = None,
    *,
    origin: str,
    statement: str,
    observed_on: date | None = None,
    review_after: date | None = None,
    evidence_id: str | None = None,
    signal: str | None = None,
    dry_run: bool = False,
) -> Written:
    """Create ``regen/evidence/<id>.toml``: the writer behind ``babregen add evidence``.

    The record holds one observation about a unit. It has no ``status`` line, which
    means ``observed``, so that settling the record appends to it. It
    names the intent item that the observation is about, or none when no intent item of
    the unit states the behaviour that was observed. It enters no regeneration bundle.
    An existing file is never overwritten.

    Args:
        spec: The loaded spec.
        unit_name: The unit, by its dotted module name or a unique suffix.
        intent_id: The id of one intent item of the unit. ``None`` when no intent item
            states the behaviour that was observed.
        origin: Where the observation comes from.
        statement: What was observed.
        observed_on: The date of the observation. Defaults to today (UTC).
        review_after: Date after which the check reports the record as due.
        evidence_id: The file name without ``.toml``. Defaults to the date, the stem of
            the unit and the intent id (when one is given), with a number when that name
            is taken.
        signal: The stable key of the signal, when a tool writes the record. The caller
            decides whether a signal that a record holds is written again.
        dry_run: Return the text and write nothing.

    Returns:
        Written: The path, the text and, after a write, the findings about the record.

    Raises:
        SpecError: If the unit or the intent item does not exist, the id is not a file
            name of a record, ``review_after`` is not later than the date, or the file
            exists.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import load_spec, make_sample_repo
        from babregen.write import add_evidence

        with TemporaryDirectory() as tmp:
            root = make_sample_repo(Path(tmp) / "demo")
            done = add_evidence(
                load_spec(root),
                "core.calc",
                "C-1",
                origin="a report of a user",
                statement="add(2, True) returned 3.",
                dry_run=True,
            )
            print(done.path.name)
            print(done.text)
        ```
    """
    unit = resolve_unit(spec, unit_name)
    ids = [item.id for item in unit.intent]
    if intent_id is not None and intent_id not in ids:
        raise SpecError(
            f"unit '{unit.name}' has no intent item '{intent_id}'",
            suggestion=similar(intent_id, ids),
        )
    when = observed_on or datetime.now(UTC).date()
    if review_after is not None and review_after <= when:
        raise SpecError(
            f"review_after {review_after.isoformat()} must be later than the date of the "
            f"observation, {when.isoformat()}"
        )
    folder = spec.root / "regen" / "evidence"
    if evidence_id is None:
        stem = unit.source.stem.rsplit(".", 1)[-1]
        parts = [when.isoformat(), stem, *([intent_id] if intent_id else [])]
        base = "-".join(parts).lower()
        base = re.sub(r"[^a-z0-9]+", "-", base).strip("-")
        evidence_id, number = base, 1
        while (folder / f"{evidence_id}.toml").exists():
            number += 1
            evidence_id = f"{base}-{number}"
    elif (
        not _DECISION_ID.fullmatch(evidence_id)
        or evidence_id.endswith(".toml")
        or len(evidence_id) > _DECISION_ID_LENGTH
    ):
        raise SpecError(
            f"'{evidence_id[:40]}' is not an evidence id: lower-case letters and digits, "
            f"with ., - or _ between them, at most {_DECISION_ID_LENGTH} characters, and "
            "not ending in .toml (it is the file name without .toml)"
        )
    values: dict[str, object] = {
        "unit": unit.name,
        "date": when,
        "origin": origin,
        "statement": statement,
    }
    if intent_id is not None:
        values["intent"] = intent_id
    if review_after:
        values["review_after"] = review_after
    if signal is not None:
        values["signal"] = signal
    fields = FIELDS["evidence"]
    spdx = _header(spec)
    header = [*spdx, ""] if spdx else []
    block = "\n".join([*header, *_render(fields, values)]) + "\n"
    path = folder / f"{evidence_id}.toml"
    _holds(fields, _parse(block, path, "the new record"), values)
    done = _create(path, block, path.name, load_evidence, dry_run)
    return _result(
        spec,
        path,
        done,
        True,
        lambda fresh: [
            f for f in check_evidence(fresh) if f.path == _relative(spec, path)
        ],
        f"settle the observation: babregen observe promote {evidence_id} --became WHAT "
        f"(or babregen add intent {unit.name} --observation {evidence_id} for a new intent "
        f"item), or babregen observe dismiss {evidence_id} --reason WHY",
    )


_REPAIRS = ("commit", "url")
_SETTLEMENT = ("status", "became", "settled", "reason")


def _open_evidence(
    spec: RegenSpec, evidence_id: str, unit: Unit | None = None
) -> tuple[Evidence, bytes, str]:
    """The evidence record `evidence_id` and its content, if it can still be settled."""
    seen = spec.evidence.get(evidence_id)
    if seen is None:
        raise SpecError(
            f"unknown evidence record '{evidence_id}'",
            suggestion=similar(evidence_id, spec.evidence),
        )
    rel = _relative(spec, seen.source)
    if unit is not None and seen.unit != unit.name:
        raise SpecError(
            f"{rel} is an observation about {seen.unit}, not about {unit.name}"
        )
    if seen.status != "observed":
        raise SpecError(f"{rel} is {seen.status}: only an observed record is settled")
    try:
        old = Path(os.path.realpath(seen.source)).read_bytes()
        text = old.decode("utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise SpecError(f"cannot read {rel}: {exc}") from exc
    data = _parse(text, seen.source, "the record")
    taken = [key for key in _SETTLEMENT if key in data]
    if taken:
        raise SpecError(
            f"{rel} has a `{taken[0]}` line, so the settlement cannot be appended: "
            "remove the line (a record without a `status` line is observed)",
            path=seen.source,
        )
    return seen, old, text


def _settle(
    spec: RegenSpec,
    seen: Evidence,
    old: bytes,
    text: str,
    values: Mapping[str, object],
    dry_run: bool,
) -> tuple[str, bool]:
    """Append the status and the other keys of `values` to an observed evidence record.

    `_open_evidence` made sure that the record has no line of a settlement: a record
    without a ``status`` line is observed, and the write protocol only appends. Returns
    the lines that were appended and whether the file was written.
    """
    path = seen.source
    rel = _relative(spec, path)
    data = _parse(text, path, "the record")
    breaks = re.findall(r"\r?\n", text)
    eol = breaks[-1] if breaks else "\n"
    lines = [
        line.replace("\n", eol) for line in _render(FIELDS["evidence"], dict(values))
    ]
    appended = ("" if text.endswith("\n") else eol) + eol.join(lines) + eol
    settled = _parse(text + appended, path, "the settled record")
    _holds(
        FIELDS["evidence"],
        {key: value for key, value in settled.items() if key in values},
        values,
    )
    if {key: value for key, value in settled.items() if key not in values} != data:
        raise SpecError(  # pragma: no cover - a line that changes old values
            f"settling would change more than the status of {rel}", path=path
        )
    _load_copy(path, text + appended, path.name, load_evidence)
    if dry_run:
        return appended, False
    _commit(Path(os.path.realpath(path)), old + appended.encode("utf-8"), old)
    return appended, True


def _settled_on(seen: Evidence, when: date | None) -> date:
    when = when or datetime.now(UTC).date()
    if when < seen.date:
        raise SpecError(
            f"the record cannot be settled on {when.isoformat()}, before the date of the "
            f"observation, {seen.date.isoformat()}"
        )
    return when


def _evidence_result(
    spec: RegenSpec, seen: Evidence, done: tuple[str, bool], next_: str
) -> Written:
    return _result(
        spec,
        seen.source,
        done,
        False,
        lambda fresh: [
            f for f in check_evidence(fresh) if f.path == _relative(spec, seen.source)
        ],
        next_,
    )


def promote_evidence(
    spec: RegenSpec,
    evidence_id: str,
    became: str,
    *,
    reason: str | None = None,
    settled_on: date | None = None,
    dry_run: bool = False,
) -> Written:
    """Mark an observed evidence record as promoted: ``babregen observe promote``.

    A promoted observation became something that lasts. `became` names it: an intent
    item of the unit, an evaluation of the unit, a decision record, or the repair of the
    package as ``commit:<sha>`` or ``url:<url>``. The status ``promoted``, the key
    ``became`` and the date ``settled`` are appended to the record.

    Args:
        spec: The loaded spec.
        evidence_id: The id of the record, its file name without ``.toml``.
        became: What the observation became.
        reason: A note on the step (prose).
        settled_on: The date of the step. Defaults to today (UTC).
        dry_run: Return the lines that would be appended and write nothing.

    Returns:
        Written: The record, the appended lines and the findings about the record.

    Raises:
        SpecError: If the record is unknown or not observed any more, `became` names
            nothing that exists, the date is before the observation, or the record has
            a ``status`` line.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import load_spec, make_sample_repo
        from babregen.write import add_evidence, promote_evidence

        with TemporaryDirectory() as tmp:
            root = make_sample_repo(Path(tmp) / "demo")
            add_evidence(
                load_spec(root),
                "core.calc",
                origin="a report of a user",
                statement="add(2, True) returned 3.",
                evidence_id="seen-1",
            )
            done = promote_evidence(load_spec(root), "seen-1", "C-1", dry_run=True)
            print(done.text)
        ```
    """
    seen, old, text = _open_evidence(spec, evidence_id)
    unit = spec.units.get(seen.unit)
    names = [
        *([item.id for item in unit.intent] if unit else []),
        *(defined_evaluations(spec.root, unit) if unit else []),
        *spec.decisions,
    ]
    prefix, _, rest = became.partition(":")
    if became not in names and not (prefix in _REPAIRS and rest.strip()):
        raise SpecError(
            f"'{became[:60]}' is no intent item and no evaluation of {seen.unit}, no "
            "decision record and no repair (commit:<sha> or url:<url>)",
            suggestion=similar(became, names),
        )
    values: dict[str, object] = {
        "status": "promoted",
        "became": became,
        "settled": _settled_on(seen, settled_on),
    }
    if reason is not None:
        values["reason"] = reason
    done = _settle(spec, seen, old, text, values, dry_run)
    return _evidence_result(spec, seen, done, "run babregen check")


def dismiss_evidence(
    spec: RegenSpec,
    evidence_id: str,
    reason: str,
    *,
    settled_on: date | None = None,
    dry_run: bool = False,
) -> Written:
    """Mark an observed evidence record as dismissed: ``babregen observe dismiss``.

    A dismissed observation changes nothing. The record stays, and the status
    ``dismissed``, the date ``settled`` and the reason are appended to it, so that the
    next person who sees the same behaviour finds the judgement.

    Args:
        spec: The loaded spec.
        evidence_id: The id of the record, its file name without ``.toml``.
        reason: Why nothing follows from the observation (prose).
        settled_on: The date of the step. Defaults to today (UTC).
        dry_run: Return the lines that would be appended and write nothing.

    Returns:
        Written: The record, the appended lines and the findings about the record.

    Raises:
        SpecError: If the record is unknown or not observed any more, the reason is
            blank, the date is before the observation, or the record has a ``status``
            line.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import load_spec, make_sample_repo
        from babregen.write import add_evidence, dismiss_evidence

        with TemporaryDirectory() as tmp:
            root = make_sample_repo(Path(tmp) / "demo")
            add_evidence(
                load_spec(root),
                "core.calc",
                origin="a log of a consumer",
                statement="add(0.1, 0.2) returned 0.30000000000000004.",
                evidence_id="seen-1",
            )
            done = dismiss_evidence(
                load_spec(root), "seen-1", "binary floats are no promise", dry_run=True
            )
            print(done.text)
        ```
    """
    seen, old, text = _open_evidence(spec, evidence_id)
    if not reason.strip():
        raise SpecError("a dismissed observation needs a reason")
    values: dict[str, object] = {
        "status": "dismissed",
        "settled": _settled_on(seen, settled_on),
        "reason": reason,
    }
    done = _settle(spec, seen, old, text, values, dry_run)
    return _evidence_result(spec, seen, done, "run babregen check")


def add_suggestion(
    spec: RegenSpec,
    unit_name: str,
    *,
    origin: str,
    scope: str,
    invariant: str,
    reason: str,
    suggested_on: date | None = None,
    suggestion_id: str | None = None,
    dry_run: bool = False,
) -> Written:
    """Create ``regen/suggestions/<id>.toml``: the writer behind ``babregen add suggestion``.

    The record holds one suggested intent item with the status ``suggested``. It enters no
    regeneration bundle. An existing file is never overwritten. The record carries no
    ``status`` line, so that accepting it appends one (``add_intent`` with `suggestion`).

    Args:
        spec: The loaded spec.
        unit_name: The unit, by its dotted module name or a unique suffix.
        origin: Who or what made the suggestion.
        scope: Where the suggested requirement applies.
        invariant: What must remain true, as suggested.
        reason: Why the invariant matters, as suggested.
        suggested_on: The date of the suggestion. Defaults to today (UTC).
        suggestion_id: The file name without ``.toml``. Defaults to the date and the stem of
            the unit, with a number when that name is taken.
        dry_run: Return the text and write nothing.

    Returns:
        Written: The path, the text and, after a write, the findings about the record.

    Raises:
        SpecError: If the unit does not exist, the id is not a file name of a record or
            the file exists.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import load_spec, make_sample_repo
        from babregen.write import add_suggestion

        with TemporaryDirectory() as tmp:
            root = make_sample_repo(Path(tmp) / "demo")
            done = add_suggestion(
                load_spec(root),
                "core.calc",
                origin="a local model",
                scope="add",
                invariant="add(x, 0) == x",
                reason="zero is the identity",
                dry_run=True,
            )
            print(done.path.name)
            print(done.text)
        ```
    """
    unit = resolve_unit(spec, unit_name)
    when = suggested_on or datetime.now(UTC).date()
    folder = spec.root / "regen" / "suggestions"
    if suggestion_id is None:
        stem = unit.source.stem.rsplit(".", 1)[-1]
        base = re.sub(r"[^a-z0-9]+", "-", f"{when.isoformat()}-{stem}".lower())
        base = base.strip("-")
        suggestion_id, number = base, 1
        while (folder / f"{suggestion_id}.toml").exists():
            number += 1
            suggestion_id = f"{base}-{number}"
    elif (
        not _DECISION_ID.fullmatch(suggestion_id)
        or suggestion_id.endswith(".toml")
        or len(suggestion_id) > _DECISION_ID_LENGTH
    ):
        raise SpecError(
            f"'{suggestion_id[:40]}' is not a suggestion id: lower-case letters and digits, "
            f"with ., - or _ between them, at most {_DECISION_ID_LENGTH} characters, and "
            "not ending in .toml (it is the file name without .toml)"
        )
    values: dict[str, object] = {
        "unit": unit.name,
        "date": when,
        "origin": origin,
        "scope": scope,
        "invariant": invariant,
        "reason": reason,
    }
    fields = FIELDS["suggestion"]
    spdx = _header(spec)
    header = [*spdx, ""] if spdx else []
    block = "\n".join([*header, *_render(fields, values)]) + "\n"
    path = folder / f"{suggestion_id}.toml"
    _holds(fields, _parse(block, path, "the new record"), values)
    done = _create(path, block, path.name, load_suggestion, dry_run)
    return _result(
        spec,
        path,
        done,
        True,
        lambda fresh: [
            f for f in check_suggestions(fresh) if f.path == _relative(spec, path)
        ],
        f"read the suggestion, then accept it (babregen add intent {unit.name} --suggestion "
        f'{suggestion_id}) or reject it (append status = "rejected" to the record)',
    )


def _open_suggestion(
    spec: RegenSpec, unit: Unit, suggestion_id: str
) -> tuple[Suggestion, bytes, str]:
    """The suggestion `suggestion_id` of `unit` and its content, if it can still be accepted."""
    draft = spec.suggestions.get(suggestion_id)
    if draft is None:
        raise SpecError(
            f"unknown suggestion '{suggestion_id}'",
            suggestion=similar(suggestion_id, spec.suggestions),
        )
    rel = _relative(spec, draft.source)
    if draft.unit != unit.name:
        raise SpecError(f"{rel} is a suggestion for {draft.unit}, not for {unit.name}")
    if draft.status != "suggested":
        raise SpecError(f"{rel} is {draft.status}: only a suggested record is accepted")
    try:
        old = draft.source.read_bytes()
        text = old.decode("utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise SpecError(f"cannot read {rel}: {exc}") from exc
    if "status" in _parse(text, draft.source, "the suggestion"):
        raise SpecError(
            f"{rel} has a `status` line, so the acceptance cannot be appended: remove "
            "the line (a record without it is suggested)"
        )
    return draft, old, text


def _accept(draft: Suggestion, old: bytes, text: str, item_id: str) -> None:
    """Append the status ``accepted`` and the id of the new item to the suggestion."""
    breaks = re.findall(r"\r?\n", text)
    eol = breaks[-1] if breaks else "\n"
    appended = ("" if text.endswith("\n") else eol) + (
        f'status = "accepted"{eol}became = {toml_string(item_id)}{eol}'
    )
    path = draft.source
    _load_copy(path, text + appended, path.name, load_suggestion)
    _commit(Path(os.path.realpath(path)), old + appended.encode("utf-8"), old)


_DECISIONS_LINE = re.compile(r"(decisions[ \t]*=[ \t]*\[)([^\]\r\n]*)(\].*)")


def _cited(spec: RegenSpec, decision_id: str) -> tuple[Path, bytes, bytes] | None:
    """The architecture record with `decision_id` at the end of its ``decisions``.

    Returns the file to write, its new content and the content that was read, as `_commit`
    takes them, or None if the list names the id already. Nothing is written here. The
    list must stand on one line before the first table; a record without the key gets the
    line at its end if it has no table. The new text must parse to the old value with
    exactly this id added, so a line that only looks like the list is never changed.
    """
    path = spec.architecture.source
    rel = _relative(spec, path)
    real = Path(os.path.realpath(path))  # a symbolic link stays a link
    try:
        old = real.read_bytes()
        old_text = old.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise SpecError(f"{rel} is not UTF-8 text ({exc})") from exc
    except OSError as exc:
        raise SpecError(f"cannot read {rel}: {exc.strerror}") from exc
    old_data = _parse(old_text, path, "the architecture record")
    listed = old_data.get("decisions", [])
    if decision_id in listed:
        return None
    if not os.access(real, os.W_OK):
        raise SpecError(f"{rel} is read-only")
    by_hand = SpecError(
        f"--cite cannot add '{decision_id}' to `decisions` of {rel}: the file has no "
        "list `decisions = [...]` on one line above its first table. Nothing was "
        "written; add the id in an editor, or run the command without --cite",
        path=path,
    )
    lines = old_text.splitlines(keepends=True)
    tables = [i for i, line in enumerate(lines) if line.lstrip().startswith("[")]
    top = lines[: tables[0]] if tables else lines
    found = [
        (i, match)
        for i, line in enumerate(top)
        if (match := _DECISIONS_LINE.fullmatch(line.rstrip("\r\n")))
    ]
    quoted = f'"{decision_id}"'
    if len(found) == 1:
        i, match = found[0]
        inner = match[2].rstrip()
        joined = (
            quoted
            if not inner
            else f"{inner} {quoted}" if inner.endswith(",") else f"{inner}, {quoted}"
        )
        eol = lines[i][len(lines[i].rstrip("\r\n")) :]
        lines[i] = f"{match[1]}{joined}{match[3]}{eol}"
    elif not found and "decisions" not in old_data and not tables:
        breaks = re.findall(r"\r?\n", old_text)
        eol = breaks[-1] if breaks else "\n"
        lines.append(
            ("" if not old_text or old_text.endswith("\n") else eol)
            + f"decisions = [{quoted}]{eol}"
        )
    else:
        raise by_hand
    new_text = "".join(lines)
    try:
        new_data = tomllib.loads(new_text)
    except tomllib.TOMLDecodeError:
        raise by_hand from None
    if new_data != {**old_data, "decisions": [*listed, decision_id]}:
        raise by_hand
    _load_copy(path, new_text, path.name, load_architecture)
    return real, new_text.encode("utf-8"), old


# --- add intent and add consumer ------------------------------------------------------------


def _next_intent_id(unit: Unit) -> str:
    """The id of the next intent item: the dominant ``PREFIX-`` of the items plus the next number.

    The prefix is what stands before the last hyphen and the digits after it, so
    ``CAL-`` and ``CALC-`` are two prefixes. The dominant one is the most common (the first
    seen on a tie); its number is the highest of its items plus one, with the zeros that the
    highest one had. With no item that has such an id, the prefix is the first three letters
    of the module name in upper case, as ``unit`` suggests.
    """
    counts: Counter[str] = Counter()
    highest: dict[str, str] = {}
    for item in unit.intent:
        found = _ITEM_ID.fullmatch(item.id)
        if found is None:
            continue
        prefix, number = found["prefix"], found["number"]
        counts[prefix] += 1
        if prefix not in highest or int(number) > int(highest[prefix]):
            highest[prefix] = number
    if counts:
        top = max(counts.values())
        prefix = next(p for p in counts if counts[p] == top)
        number = highest[prefix]
        width = len(number) if number.startswith("0") else 0
        n = int(number) + 1
    else:
        prefix, width, n = f"{unit.name.rpartition('.')[2][:3].upper()}-", 0, 1
    taken = {item.id for item in unit.intent}
    while f"{prefix}{str(n).zfill(width)}" in taken:
        n += 1
    return f"{prefix}{str(n).zfill(width)}"


def _append_to_unit(
    spec: RegenSpec,
    unit: Unit,
    array: str,
    item: Mapping[str, object],
    next_: str,
    dry_run: bool,
) -> Written:
    """Append one ``[[array]]`` item to the record of `unit` by the write protocol."""
    items = next(f.items for f in FIELDS["unit"] if f.key == array)
    block = "\n".join([f"[[{array}]]", *_render(items, item)]) + "\n"
    _holds(items, _parse(block, unit.source, "the new block")[array][0], item)
    done = _append(
        spec,
        unit.source,
        block,
        array,
        f"regen/units/{unit.source.name}",
        lambda path: load_unit(path, spec.architecture),
        dry_run,
    )
    return _result(
        spec,
        unit.source,
        done,
        False,
        lambda fresh: check_unit(fresh, fresh.units[unit.name]),
        next_,
    )


def add_intent(
    spec: RegenSpec,
    unit: str,
    *,
    scope: str | None = None,
    invariant: str | None = None,
    reason: str | None = None,
    item_id: str | None = None,
    evaluations: Sequence[str] = (),
    decisions: Sequence[str] = (),
    suggestion: str | None = None,
    observation: str | None = None,
    dry_run: bool = False,
) -> Written:
    """Append one ``[[intent]]`` block to a unit record: the writer behind ``babregen add intent``.

    The prose is given, never drafted by this package: the loader rejects an empty
    required string, and a placeholder that passed it would pass in silence. Every
    evaluation must be defined in an evaluation file of the unit and every decision must
    exist; all wrong names are reported at once, each with a similar name when there is
    one.

    With `suggestion` the call accepts one suggestion record of the unit. A prose value that
    is not given is taken from the suggestion, and a given one replaces it. After the item
    is appended, the status ``accepted`` and the id of the item are appended to the
    suggestion. One call accepts one suggestion.

    With `observation` the call promotes one observed evidence record of the unit. After
    the item is appended, the status ``promoted``, the id of the item in ``became`` and
    the date ``settled`` are appended to the record. The prose of the item is given: an observation
    holds no invariant.

    Args:
        spec: The loaded spec.
        unit: A unit name or a unique suffix of it, as ``resolve_unit`` takes.
        scope: Where the requirement applies (prose). Required without `suggestion`.
        invariant: What must remain true, whatever the implementation (prose). Required
            without `suggestion`.
        reason: Why the invariant matters (prose). Required without `suggestion`.
        item_id: The id of the item. By default the dominant ``PREFIX-`` of the existing
            ids plus the highest number plus one; with no such item, the first three
            letters of the module name in upper case and ``-1``.
        evaluations: Test functions in the evaluation files of the unit.
        decisions: Ids of decision records.
        suggestion: The id of a suggestion record of the unit that this item accepts.
        observation: The id of an observed evidence record of the unit that became this
            item.
        dry_run: Check everything and return the text, but write nothing.

    Returns:
        Written: The record, the appended text and the findings of ``check_unit`` for it.

    Raises:
        SpecError: If the unit or an evaluation or a decision is unknown, the id exists,
            the record keeps its intent as an inline array, a prose value holds a blank
            line, a name holds a line break, the result would not load, a prose value is
            missing, the suggestion is unknown, belongs to another unit or is not
            suggested any more, or the observation is unknown, belongs to another unit
            or is settled already.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import add_intent, load_spec, make_sample_repo

        with TemporaryDirectory() as tmp:
            root = make_sample_repo(Path(tmp) / "demo")
            done = add_intent(
                load_spec(root),
                "core.calc",
                scope="add",
                invariant="add(0, x) == x",
                reason="zero is the identity",
                evaluations=["test_add"],
                dry_run=True,
            )
            print(done.text)
        ```
    """
    target = resolve_unit(spec, unit)
    accepted = _open_suggestion(spec, target, suggestion) if suggestion else None
    observed = _open_evidence(spec, observation, target) if observation else None
    # the day is checked before the item is appended, so that nothing is half done
    promoted_on = _settled_on(observed[0], None) if observed else None
    if accepted:
        scope = accepted[0].scope if scope is None else scope
        invariant = accepted[0].invariant if invariant is None else invariant
        reason = accepted[0].reason if reason is None else reason
    missing = [
        name
        for name, value in (
            ("scope", scope),
            ("invariant", invariant),
            ("reason", reason),
        )
        if value is None
    ]
    if missing:
        raise SpecError(
            f"an intent item needs {', '.join(missing)}: give the prose, or name a "
            "suggestion record that holds it"
        )
    assert scope is not None and invariant is not None and reason is not None
    item_id = item_id or _next_intent_id(target)
    if item_id in {item.id for item in target.intent}:
        raise SpecError(
            f"intent id '{item_id}' already exists in {_relative(spec, target.source)}"
        )
    _no_duplicates("evaluation", evaluations)
    _no_duplicates("decision", decisions)
    available = defined_evaluations(spec.root, target)
    problems: list[tuple[str, str | None]] = []
    if evaluations and not target.evaluations:
        problems.append(
            (
                (
                    f"{target.name} lists no evaluation file in `evaluations` of "
                    f"{_relative(spec, target.source)}, so evaluation "
                    f"'{evaluations[0]}' cannot be checked: add the file to the record first"
                ),
                None,
            )
        )
    for name in evaluations if target.evaluations else ():
        if name not in available:
            where = f"the evaluation files of {target.name}"
            problems.append(
                (
                    f"evaluation '{name}' is not defined in {where}",
                    similar(name, available),
                )
            )
    for name in decisions:
        if name not in spec.decisions:
            problems.append(
                (f"unknown decision '{name}'", similar(name, spec.decisions))
            )
    _problems(problems)
    item: dict[str, object] = {
        "id": item_id,
        "scope": scope,
        "invariant": invariant,
        "reason": reason,
    }
    if evaluations:
        item["evaluations"] = list(evaluations)
    if decisions:
        item["decisions"] = list(decisions)
    if not evaluations:
        next_ = "write the evaluation and name it in `evaluations` of the item, then run babregen check"
    elif not decisions:
        next_ = "write the decision record behind the item (babregen add decision), then run babregen check"
    else:
        next_ = "run babregen check"
    done = _append_to_unit(spec, target, "intent", item, next_, dry_run)
    if accepted and done.written:
        _accept(*accepted, item_id)
    if observed and promoted_on and done.written:
        _settle(
            spec,
            *observed,
            {"status": "promoted", "became": item_id, "settled": promoted_on},
            False,
        )
    return done


def add_consumer(
    spec: RegenSpec,
    unit: str,
    ref: str,
    *,
    kind: str | None = None,
    note: str = "",
    dry_run: bool = False,
) -> Written:
    """Append one ``[[consumers]]`` block to a unit record: the writer behind ``babregen add consumer``.

    Args:
        spec: The loaded spec.
        unit: A unit name or a unique suffix of it.
        ref: A repository-relative path in its plain form, or, for kind ``external``, free
            text such as ``<repo>:<path>``.
        kind: ``code``, ``test``, ``doc`` or ``external``. By default the rule of
            ``unit``: a file that is not Python is a ``doc``, a Python file below the
            source directory is ``code``, one below ``tests`` is a ``test``, any other
            is ``code``.
        note: What the consumer relies on (prose). Without it the block has no ``note``.
        dry_run: Check everything and return the text, but write nothing.

    Returns:
        Written: The record, the appended text and the findings of ``check_unit`` for it.

    Raises:
        SpecError: If the unit is unknown, `ref` is already declared (as a consumer, an
            evaluation file or a unit test), a ref that is not external does not exist
            (a similar path is suggested when its directory holds one), the record keeps
            its consumers as an inline array or the result would not load.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import add_consumer, load_spec, make_sample_repo

        with TemporaryDirectory() as tmp:
            root = make_sample_repo(Path(tmp) / "demo")
            (root / "scripts").mkdir()
            (root / "scripts/use_it.py").write_text("from samplepkg.core import calc\\n")
            done = add_consumer(
                load_spec(root), "core.calc", "scripts/use_it.py", dry_run=True
            )
            print(done.text)
        ```
    """
    target = resolve_unit(spec, unit)
    declared = {
        **{c.ref: "a consumer" for c in target.consumers},
        **{r: "an evaluation file" for r in target.evaluations},
        **{r: "a unit test" for r in target.unit_tests},
    }
    if ref in declared:
        raise SpecError(
            f"'{ref}' is already declared as {declared[ref]} of {target.name}"
        )
    if kind != "external":
        real = _repository_path(spec, ref, "consumer", file_only=True)
        if real == target.source.resolve():
            raise SpecError(f"'{ref}' is the record of {target.name} itself")
        for other, what in declared.items():
            # The same file in another spelling (a case-insensitive file system, a link).
            if (spec.root / other).exists() and os.path.samefile(
                real, spec.root / other
            ):
                raise SpecError(
                    f"'{ref}' is already declared as {what} of {target.name}, as '{other}'"
                )
    kind = kind or _kind_of(ref, spec.architecture.source_dir)
    item: dict[str, object] = {"ref": ref, "kind": kind}
    if note:
        item["note"] = note
    next_ = (
        "run babregen check"
        if note
        else f"add a `note` that says what {ref} relies on, then run babregen check"
    )
    return _append_to_unit(spec, target, "consumers", item, next_, dry_run)
