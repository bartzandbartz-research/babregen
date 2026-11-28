# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Draft the unit record of a module from the source tree (``babregen new-unit``)."""

from __future__ import annotations

import ast
import textwrap
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

from babregen.checks import Finding, check_unit
from babregen.scan import find_importers, imports_of, parse_file, public_names
from babregen.spec import (
    PACES,
    RegenSpec,
    SpecError,
    load_unit,
    module_path,
    toml_string,
)

__all__ = ["scaffold_unit", "write_unit"]


_WIDTH = 96


def _toml_list(key: str, values: Sequence[str]) -> str:
    line = f"{key} = [" + ", ".join(toml_string(v) for v in values) + "]"
    if len(line) <= _WIDTH:
        return line
    return "\n".join(
        [f"{key} = ["] + [f"    {toml_string(v)}," for v in values] + ["]"]
    )


def scaffold_unit(spec: RegenSpec, module: str, pace: str) -> tuple[Path, str]:
    """Draft ``regen/units/<unit>.toml`` for a module that has no unit record yet.

    Everything that can be read from the tree is filled in: the first paragraph of the
    module docstring as summary, the public names (``__all__``, else public defs,
    classes and upper-case constants), the package imports as ``depends_on``, and every
    file that references the module as a consumer (test files named after the module as
    ``unit_tests``). The record names neither the unit nor its path: both follow from the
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
        top = ref.split("/", 1)[0]
        if not ref.endswith(".py"):
            consumers.append((ref, "doc"))
        elif top == arch.source_dir:
            consumers.append((ref, "code"))
        elif top == "tests" and Path(ref).stem.startswith(f"test_{leaf}"):
            unit_tests.append(ref)
        else:
            consumers.append((ref, "test" if top == "tests" else "code"))

    header = [
        line
        for line in arch.source.read_text(encoding="utf-8").splitlines()
        if line.startswith("# SPDX-")
    ]
    body = textwrap.fill(
        summary.replace("\\", "\\\\").replace('"""', '\\"""'),
        _WIDTH,
        break_on_hyphens=False,
        break_long_words=False,
    )
    lines = header + [
        "",
        f"# Drafted by `babregen new-unit` on {datetime.now(UTC).date().isoformat()}. Review every field;",
        "# `babregen check` fails with INTENT01 until the first [[intent]] item is written.",
        "",
        f'summary = """\n{body}\n"""',
        f"pace = {toml_string(pace)}",
        _toml_list("public", public),
        _toml_list("depends_on", depends_on),
        f"evaluations = []  # e.g. tests/test_regen_eval_{leaf}.py, marked pytest.mark.regen",
        _toml_list("unit_tests", unit_tests),
        "",
        '# Intent: what must stay true for any implementation, and why. Ask "what would a',
        '# competent stranger get wrong?" and turn every incident that touched the module into',
        "# an item with an evaluation and a decision record.",
        "#",
        "# [[intent]]",
        f'# id = "{leaf[:3].upper()}-1"',
        '# scope = ""  # where the requirement applies',
        '# invariant = ""  # what must remain true',
        '# reason = ""  # why the invariant matters',
        "# evaluations = []  # test functions in the evaluation files above",
        "# decisions = []  # ids of regen/decisions/<id>.toml",
    ]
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
    ]
    return target, "\n".join(lines) + "\n"


def write_unit(spec: RegenSpec, module: str, pace: str) -> tuple[Path, list[Finding]]:
    """Write the draft of `scaffold_unit` to disk, reload it and check it.

    This is the sequence behind ``babregen new-unit`` without ``--dry-run``: draft the
    record, write it to ``regen/units/``, load the file that now exists and run the unit
    check on it, so the caller sees at once what is still open.

    Args:
        spec: The loaded spec.
        module: Dotted module name, with or without the package prefix.
        pace: ``fast``, ``medium`` or ``slow``.

    Returns:
        tuple[Path, list[Finding]]: The path of the new record and the findings of
            `babregen.check_unit` on it. A fresh draft always has ``INTENT01``.

    Raises:
        SpecError: If the module already has a unit record, `pace` is unknown or the
            written file does not load.
        FileNotFoundError: If the module has no file below the source directory.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import load_spec, make_sample_repo, write_unit

        with TemporaryDirectory() as tmp:
            root = make_sample_repo(Path(tmp) / "demo")
            (root / "regen/units/core.calc.toml").unlink()
            target, findings = write_unit(load_spec(root), "core.calc", "slow")
            print(target.relative_to(root))
            print([f.id for f in findings])
        ```
    """
    target, text = scaffold_unit(spec, module, pace)
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        with target.open("x", encoding="utf-8") as handle:
            handle.write(text)
    except FileExistsError:
        raise SpecError(f"{target} already exists") from None
    return target, check_unit(spec, load_unit(target, spec.architecture))
