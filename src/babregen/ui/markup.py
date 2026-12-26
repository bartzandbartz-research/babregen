# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The text of records, advice and suggestions as HTML, with no mark of its source.

Only what the records use is read: code in backticks, emphasis, lists, headings and fenced
code. Every text is escaped. A name that the caller knows becomes a link to its file and line,
and an id of an intent item becomes a label.
"""

from __future__ import annotations

import ast
import contextlib
import re
from collections.abc import Callable, Collection
from html import escape
from pathlib import Path

__all__ = ["Find", "finder", "inline", "link", "rich"]

Find = Callable[[str], str]
"""The place of a name as ``path:line``, or ``""`` if the name is no file and no test."""

_NAME = (
    r"(?<![\w/.-])(?:(?:[\w.-]+/)*[\w-]+\.(?:py|toml|md|jsonl?|svg|txt)(?::\d+)?"
    r"|test_\w+(?:\[[^\]\s]*\])?)"
)
_CODE = re.compile(r"(``[^`]+``|`[^`\n]+`)")
_EMPHASIS = re.compile(r"(?<![\w*])(\*{1,2})(?=[^\s*])(.+?)(?<=[^\s*])\1(?![\w*])")


def link(label: str, at: str) -> str:
    """A link that opens the place `at` (``path:line``) in the editor.

    Args:
        label: The words of the link.
        at: The place; without one the words alone are returned.

    Returns:
        str: The HTML.

    Examples:
        ```{python}
        from babregen.ui.markup import link

        print(link("calc.py", "src/calc.py:3"))
        ```
    """
    if not at:
        return escape(label)
    return f'<a href="#" data-at="{escape(at)}">{escape(label)}</a>'


def _plain(text: str, find: Find, ids: Collection[str], tip: str) -> str:
    """`text` escaped, with its names as links and its ids as labels."""
    known = "|".join(map(re.escape, sorted(ids, key=len, reverse=True)))
    pattern = f"({_NAME}" + (rf"|(?<![\w-])(?:{known})(?![\w-])" if known else "") + ")"
    made = []
    for number, part in enumerate(re.split(pattern, text)):
        if not number % 2:
            made.append(escape(part))
        elif part in ids:
            made.append(f'<span class="id" title="{escape(tip)}">{escape(part)}</span>')
        else:
            made.append(link(part, find(part)))
    return "".join(made)


def inline(
    text: str, find: Find = lambda _: "", ids: Collection[str] = (), tip: str = ""
) -> str:
    """One line of text: code without its backticks, emphasis, links and ids.

    Args:
        text: The text.
        find: What gives the place of a name.
        ids: The ids of intent items that the text may name.
        tip: What a label says when the pointer rests on it.

    Returns:
        str: The HTML.

    Examples:
        ```{python}
        from babregen.ui.markup import inline

        print(inline("`mu` is *half*, see CAL-1.", ids=["CAL-1"]))
        ```
    """
    made = []
    for number, part in enumerate(_CODE.split(text)):
        if number % 2:
            code = part.strip("`")
            made.append(f"<code>{_plain(code, find, ids, tip)}</code>")
            continue
        made.append(_EMPHASIS.sub(r"<em>\2</em>", _plain(part, find, ids, tip)))
    return "".join(made)


def rich(
    text: str, find: Find = lambda _: "", ids: Collection[str] = (), tip: str = ""
) -> str:
    """A text of several lines: paragraphs, lists, headings and fenced code.

    Args:
        text: The text.
        find: What gives the place of a name.
        ids: The ids of intent items that the text may name.
        tip: What a label says when the pointer rests on it.

    Returns:
        str: The HTML.

    Examples:
        ```{python}
        from babregen.ui.markup import rich

        print(rich("## Head\\n- one `a`\\n- two"))
        ```
    """
    made: list[str] = []
    items: list[str] = []
    fence: list[str] | None = None
    for line in [*text.split("\n"), ""]:
        if fence is not None:
            if line.startswith("```"):
                made.append(f"<pre>{escape(chr(10).join(fence))}</pre>")
                fence = None
            else:
                fence.append(line)
            continue
        if line.startswith("- "):
            items.append(f"<li>{inline(line[2:], find, ids, tip)}</li>")
            continue
        if items:
            made.append(f"<ul>{''.join(items)}</ul>")
            items = []
        if line.startswith("```"):
            fence = []
        elif head := re.match(r"(#{1,4}) (.*)", line):
            level = len(head[1]) + 1
            made.append(f"<h{level}>{inline(head[2], find, ids, tip)}</h{level}>")
        elif line:
            made.append(f"<p>{inline(line, find, ids, tip)}</p>")
    if fence is not None:
        made.append(f"<pre>{escape(chr(10).join(fence))}</pre>")
    return "".join(made)


def finder(root: Path, study: str = "") -> Find:
    """What finds the file or the test that a word names in a project.

    Args:
        root: The project root.
        study: The name of the study, whose files are also named alone.

    Returns:
        Find: The place of a word as ``path:line`` below `root`, or ``""``.

    Examples:
        ```{python}
        from pathlib import Path

        from babregen.ui.markup import finder

        print(repr(finder(Path("no-project"))("calc.py")))
        ```
    """
    root = Path(root).resolve()
    tests: dict[str, str] = {}

    def scan() -> None:
        for path in sorted(root.glob("tests/**/*.py")):
            rel = path.relative_to(root).as_posix()
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.FunctionDef) and node.name.startswith("test_"):
                    tests[node.name] = f"{rel}:{node.lineno}"

    def find(word: str) -> str:
        name, _, line = word.partition(":")
        if name.startswith("test_") and "." not in name:
            if not tests:
                with contextlib.suppress(OSError, SyntaxError, ValueError):
                    scan()
            return tests.get(name.split("[")[0], "")
        for base in ("", f"regen/runs/{study}/", "regen/units/", "tests/"):
            path = root / base / name
            if path.is_file() and path.resolve().is_relative_to(root):
                return f"{base}{name}" + (f":{line}" if line else "")
        return ""

    return find
