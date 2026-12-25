# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Every public symbol has a Google-style docstring whose live example runs.

The examples are ``{python}`` cells as Quarto executes them at render time; this test
executes the same cells, so a broken example fails the suite and not only the docs
build.
"""

from __future__ import annotations

import contextlib
import importlib
import inspect
import io
import re
import textwrap

import pytest

import babregen

MODULES = [
    "babregen.spec",
    "babregen.sample",
    "babregen.scan",
    "babregen.checks",
    "babregen.reports",
    "babregen.context",
    "babregen.compact",
    "babregen.write",
    "babregen.cli",
    "babregen.commands",
    "babregen.schema",
    "babregen.jsonout",
    "babregen._tools",
    "babregen.judge",
    "babregen.drivers.chat",
    "babregen.drivers.lms",
    "babregen.drivers.local",
    "babregen.review",
    "babregen.decide.words",
    "babregen.decide.runs",
    "babregen.decide.place",
    "babregen.decide.items",
    "babregen.review.vocab",
    "babregen.review.formats",
    "babregen.review.page",
    "babregen.review.coding",
    "babregen.review.gate",
]
SECTION_ORDER = ["Args", "Returns", "Attributes", "Raises", "Note", "Examples"]
CELL = re.compile(r"^```\{python\}\n(.*?)^```$", re.DOTALL | re.MULTILINE)


def _public_symbols():
    seen: dict[str, object] = {}
    for name in babregen.__all__:
        if name != "__version__":
            seen[f"babregen.{name}"] = getattr(babregen, name)
    for module_name in MODULES:
        module = importlib.import_module(module_name)
        for name in getattr(module, "__all__", ()):
            obj = getattr(module, name)
            if inspect.isclass(obj) or inspect.isfunction(obj):
                seen.setdefault(f"{module_name}.{name}", obj)
    unique: dict[int, tuple[str, object]] = {}
    for key, obj in seen.items():
        if inspect.isclass(obj) or inspect.isfunction(obj):
            current = unique.get(id(obj))
            if current is None or len(key) > len(current[0]):
                unique[id(obj)] = (key, obj)  # prefer the defining module path
    return dict(unique.values())


SYMBOLS = _public_symbols()


def _examples(doc: str) -> str | None:
    """The text after ``Examples:``, dedented, or None."""
    lines = doc.splitlines()
    for i, line in enumerate(lines):
        if line.strip() == "Examples:":
            return "\n".join(lines[i + 1 :])
    return None


def test_public_symbols_are_found():
    assert len(SYMBOLS) >= 60


@pytest.mark.parametrize("key", sorted(SYMBOLS))
def test_symbol_has_summary_sections_and_runnable_examples(key, tmp_path, monkeypatch):
    obj = SYMBOLS[key]
    doc = inspect.getdoc(obj) or ""
    assert doc, f"{key} has no docstring"
    assert doc.splitlines()[0].endswith("."), f"{key}: summary line must end in '.'"
    headers = [
        h
        for h in re.findall(r"^([A-Z][A-Za-z ]+):$", doc, re.MULTILINE)
        if h in SECTION_ORDER
    ]
    assert headers == sorted(headers, key=SECTION_ORDER.index), f"{key}: {headers}"
    examples = _examples(doc)
    assert examples is not None, f"{key} has no Examples section"
    assert examples.lstrip(" ").startswith(
        "```{python}\n"
    ), f"{key}: the fence must follow 'Examples:' directly, without a blank line"
    cells = CELL.findall(textwrap.dedent(examples) + "\n")
    assert cells, f"{key}: no {{python}} cell"
    monkeypatch.chdir(tmp_path)
    for cell in cells:
        with contextlib.redirect_stdout(io.StringIO()):
            code = compile(cell, f"<{key} example>", "exec")
            exec(code, {"__name__": "example"})  # noqa: S102


@pytest.mark.parametrize(
    "key", sorted(k for k, v in SYMBOLS.items() if inspect.isclass(v))
)
def test_public_methods_have_docstrings(key):
    cls = SYMBOLS[key]
    for name, member in vars(cls).items():
        if name.startswith("_") or not inspect.isfunction(member):
            continue
        assert inspect.getdoc(member), f"{key}.{name} has no docstring"
