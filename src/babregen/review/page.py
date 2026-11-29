# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The page engine: one self-contained HTML file for a person to answer items on.

A `PageSpec` lists ordered items. Per item the page offers a start button (the time is
noted), the facts, a first set of fields that locks when saved (the time is noted), and
optionally a block that is revealed only after that save, together with a second set of
fields (its time is noted; a change is counted unless the page is final). Two uses share
it: coding with "own answer first" (first set, then proposal and second set) and the gate
(one item per survivor, one set, saving is final).

The page is a single file with the style sheet and the script inlined, no external
resource, no timestamp and no absolute path, so the same spec gives the same bytes.
Nothing is ever pre-selected. Content that must stay hidden until the save lives in the
JSON data block and not in visible markup. The answers are kept in the browser's
``localStorage`` under a key that holds the page hash, and are exported by a pure script
function, driven by the export table of the page data, as a file that equals
`babregen.review.formats.dump` byte for byte.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path

from babregen._tools import ConfigurationError
from babregen.review import formats
from babregen.review._assets import CSS, JS
from babregen.review._engine import esc
from babregen.review.vocab import Term

__all__ = [
    "Column",
    "Item",
    "MetaField",
    "PageSpec",
    "Question",
    "build_page",
    "details",
    "page_sha256",
    "terms_table",
]

_ID = re.compile(r"[A-Za-z][A-Za-z0-9_.-]*")
_SOURCES = ("const", "meta", "item", "state")
_URL_ATTRIBUTES = ("src", "href", "action", "data", "poster")
_REMOTE = re.compile(r"\s*(?:https?:)?//", re.IGNORECASE)
_REMOTE_STYLE = re.compile(r"""url\(\s*["']?\s*(?:https?:)?//|@import""", re.IGNORECASE)
_PRESELECTED = re.compile(
    r"<(?:input|option)\b[^>]*\b(?:checked|selected)\b", re.IGNORECASE
)
_DEFAULTS = {"text": "", "int": 0, "bool": False}


@dataclass(frozen=True)
class Question:
    """One field of a field set.

    Attributes:
        key (str): The state key; it is also the key of the export column that reads it.
        label (str): The question as shown.
        kind (str): ``radio`` (one of `choices`), ``line`` (one line of text) or
            ``text`` (several lines).
        choices (tuple[Term, ...]): The options of a ``radio``; never pre-selected.
        required (bool): Whether an answer is needed to save.
        differs (tuple[str, str] | None): Two keys; the answer is also needed when the
            values of these two keys differ (a reason for a changed answer).
        help (str): A small hint under the label.

    Examples:
        ```{python}
        from babregen.review.page import Question
        from babregen.review.vocab import CONFIDENCE

        print(Question("own_confidence", "Confidence", choices=CONFIDENCE).kind)
        ```
    """

    key: str
    label: str
    kind: str = "radio"
    choices: tuple[Term, ...] = ()
    required: bool = True
    differs: tuple[str, str] | None = None
    help: str = ""


@dataclass(frozen=True)
class Item:
    """One thing to answer on a page.

    Attributes:
        id (str): Unique, starts with a letter; used as HTML id and in the state.
        title (str): The heading.
        summary_html (str): Always visible, a line or two of context.
        facts_html (str): Visible after the start button; long material belongs in
            `details`.
        after_html (str | None): Revealed only after the first save, with the second
            set; ``None`` if the item has no such step. It is carried in the JSON data
            of the page, not in visible markup.
        skip (tuple[str, ...]): Keys of questions that are not asked for this item.
        consts (Mapping[str, str | int | bool]): Values for export columns with the
            source ``item``.

    Examples:
        ```{python}
        from babregen.review.page import Item

        print(Item("m1", "Mutant M001").id)
        ```
    """

    id: str
    title: str
    summary_html: str = ""
    facts_html: str = ""
    after_html: str | None = None
    skip: tuple[str, ...] = ()
    consts: Mapping[str, str | int | bool] = field(default_factory=dict)


@dataclass(frozen=True)
class MetaField:
    """A text the person types once for the whole page, such as the rater's name.

    Attributes:
        key (str): The meta name that export columns read.
        label (str): The label as shown.

    Examples:
        ```{python}
        from babregen.review.page import MetaField

        print(MetaField("rater", "Your name"))
        ```
    """

    key: str
    label: str


@dataclass(frozen=True)
class Column:
    """One column of the export table: where the value of a key of the file comes from.

    Attributes:
        key (str): The key of the file; it must be a key of the kind in
            `babregen.review.formats.FIELDS`.
        source (str): ``const`` (the `value` below), ``meta`` (a `MetaField` or one of
            ``page_sha256``, ``exported_at``), ``item`` (`Item.consts` by `name`) or
            ``state`` (what the person did: an answer or a time, by `name`).
        name (str): The name inside the source; the key if empty.
        value (str | int | bool | None): The value of a ``const`` column.

    Examples:
        ```{python}
        from babregen.review.page import Column

        print(Column("stage", "const", value="blind"))
        ```
    """

    key: str
    source: str
    name: str = ""
    value: str | int | bool | None = None


@dataclass(frozen=True)
class PageSpec:
    """Everything a page shows and exports.

    Attributes:
        title (str): The page title.
        intro_html (str): Text above the items; long material belongs in `details`.
        items (tuple[Item, ...]): The items in the order shown.
        first (tuple[Question, ...]): The first field set; locks for good when saved.
        start_key (str): The state key of the time of the start button.
        first_key (str): The state key of the time of the first save.
        start_label (str): The text of the start button.
        first_label (str): The text of the first save button.
        second (tuple[Question, ...]): The second field set, shown with the revealed
            block; empty if no item has one.
        second_key (str): The state key of the time of the second save.
        second_label (str): The text of the second save button.
        final (bool): Whether the last save is final. If not, a change button reopens
            the second set and `revisions_key` counts the changes.
        revisions_key (str): The state key of the number of changes; needed if not
            `final` and a second set exists.
        meta (tuple[MetaField, ...]): The texts typed once; all are required to export.
        kind (str): The file kind the export writes (a key of
            `babregen.review.formats.FIELDS`) with exactly one array of tables, one
            table per item.
        file_prefix (str): The downloaded file is ``<file_prefix>-<hash8>.toml``.
        top (tuple[Column, ...]): The export columns of the top level of the file, in
            the order of the kind.
        columns (tuple[Column, ...]): The export columns of the table of one item, in
            the order of the kind. Every required key of the kind needs a column.

    Examples:
        ```{python}
        from babregen.review.page import Column, Item, PageSpec, Question
        from babregen.review.vocab import VERDICTS

        spec = PageSpec(
            title="Demo",
            items=(Item("a", "A", consts={"unit": "u", "id": "M1"}),),
            first=(Question("verdict", "Verdict", choices=VERDICTS),),
            start_key="shown_at", first_key="rated_at", final=True,
            kind="gate-verdicts", file_prefix="demo", top=(), columns=(),
        )
        print(len(spec.items))
        ```
    """

    title: str
    items: tuple[Item, ...]
    first: tuple[Question, ...]
    start_key: str
    first_key: str
    kind: str
    file_prefix: str
    top: tuple[Column, ...]
    columns: tuple[Column, ...]
    intro_html: str = ""
    start_label: str = "Start"
    first_label: str = "Save"
    second: tuple[Question, ...] = ()
    second_key: str = ""
    second_label: str = "Save"
    final: bool = False
    revisions_key: str = ""
    meta: tuple[MetaField, ...] = ()


class _Resources(HTMLParser):
    """Finds what a browser would load from a network: the elements and the style of a page.

    Only real markup counts: an attribute that points to a remote address, a ``style``
    attribute or ``<style>`` element that loads one. Text content, escaped or not, is
    never a resource, so code that mentions ``@importlib`` or ``url(//x)`` is fine. The
    content of ``<script>`` is the script of the engine and the JSON data block.
    """

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.remote = False
        self._style = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._style = tag == "style"
        for name, value in attrs:
            if value is None:
                continue
            if name.lower() in _URL_ATTRIBUTES and _REMOTE.match(value):
                self.remote = True
            if name.lower() == "style" and _REMOTE_STYLE.search(value):
                self.remote = True

    def handle_endtag(self, tag: str) -> None:
        if tag == "style":
            self._style = False

    def handle_data(self, data: str) -> None:
        if self._style and _REMOTE_STYLE.search(data):
            self.remote = True


def _loads_resource(markup: str) -> bool:
    """Whether `markup` loads a resource from a network."""
    found = _Resources()
    found.feed(markup)
    found.close()
    return found.remote


def terms_table(terms: tuple[Term, ...], hints: bool = True) -> str:
    """A table of the words of a vocabulary, for the intro of a page.

    Args:
        terms: The vocabulary.
        hints: Whether to add the column "how to tell it from its neighbour".

    Returns:
        str: An HTML table.

    Examples:
        ```{python}
        from babregen.review.page import terms_table
        from babregen.review.vocab import VERDICTS

        print(terms_table(VERDICTS, hints=False))
        ```
    """
    head = "<tr><th>Word</th><th>Meaning</th>" + ("<th>Hint</th>" if hints else "")
    rows = [head + "</tr>"]
    for term in terms:
        cells = f"<th>{esc(term.name)}</th><td>{esc(term.definition)}</td>"
        if hints:
            cells += f"<td>{esc(term.hint)}</td>"
        rows.append(f"<tr>{cells}</tr>")
    return "<table>" + "".join(rows) + "</table>"


def details(summary: str, body_html: str, opened: bool = False) -> str:
    """A ``<details>`` element for long material.

    Args:
        summary: The visible line, plain text.
        body_html: The content, HTML.
        opened: Whether it starts open.

    Returns:
        str: The HTML.

    Examples:
        ```{python}
        from babregen.review.page import details

        print(details("The bundle", "<pre>text</pre>"))
        ```
    """
    flag = " open" if opened else ""
    return f"<details{flag}><summary>{esc(summary)}</summary>{body_html}</details>"


def _question(spec_id: str, q: Question) -> str:
    name = f"{spec_id}__{q.key}"
    label = esc(q.label)
    note = f' <span class="small">{esc(q.help)}</span>' if q.help else ""
    attrs = f'data-q="{esc(q.key)}" data-kind="{q.kind}" data-label="{label}"'
    if q.kind == "radio":
        options = "".join(
            f'<label><input type="radio" name="{esc(name)}" value="{esc(t.name)}"> '
            f"{esc(t.name)}</label>"
            for t in q.choices
        )
        return f"<fieldset {attrs}><legend>{label}{note}</legend>{options}</fieldset>"
    control = (
        f'<input type="text" name="{esc(name)}">'
        if q.kind == "line"
        else f'<textarea name="{esc(name)}" rows="3"></textarea>'
    )
    return f'<label class="text" {attrs}>{label}{note}{control}</label>'


def _form(
    item: Item, which: str, questions: tuple[Question, ...], spec: PageSpec
) -> str:
    asked = [q for q in questions if q.key not in item.skip]
    final = which == "first" or spec.final
    save = spec.first_label if which == "first" else spec.second_label
    change = ""
    if which == "second" and not spec.final:
        change = (
            ' <button type="button" class="plain" data-change hidden>Change</button>'
        )
    hidden = " hidden" if which == "second" else ""
    note = " (cannot be changed after saving)" if final else ""
    return (
        f'<form data-set="{which}"{hidden}>'
        + "".join(_question(item.id, q) for q in asked)
        + '<p class="error" data-error hidden></p>'
        + f'<button type="button" data-save>{esc(save)}</button>{change}'
        + f'<span class="small">{note}</span>'
        + "</form>"
    )


def _section(item: Item, spec: PageSpec) -> str:
    parts = [
        f'<section class="item" id="{item.id}">',
        f"<h2>{esc(item.title)}</h2>",
        f'<div class="summary">{item.summary_html}</div>',
        f'<button type="button" data-start>{esc(spec.start_label)}</button>',
        '<div class="body" hidden>',
        f'<div class="facts">{item.facts_html}</div>',
        _form(item, "first", spec.first, spec),
    ]
    if item.after_html is not None:
        parts += ['<div class="after" data-after hidden></div>']
        parts += [_form(item, "second", spec.second, spec)]
    parts += ['<span class="saved" data-saved hidden></span></div></section>']
    return "\n".join(parts)


def _table(spec: PageSpec) -> dict[str, object]:
    """The export table, checked against `formats.FIELDS`."""
    try:
        fields = formats.FIELDS[spec.kind]
    except KeyError:
        raise ConfigurationError(f"unknown file kind {spec.kind!r}") from None
    tables = [f for f in fields if f.type == "table"]
    if len(tables) != 1:
        raise ConfigurationError(f"{spec.kind}: an export needs exactly one table")
    scalars = [f for f in fields if f.type != "table"]
    out: dict[str, object] = {
        "kind": spec.kind,
        "table": tables[0].key,
        "file_prefix": spec.file_prefix,
    }
    for name, columns, declared in (
        ("top", spec.top, scalars),
        ("rows", spec.columns, list(tables[0].items)),
    ):
        by_key = {f.key: f for f in declared}
        keys = [c.key for c in columns]
        order = [f.key for f in declared if f.key in keys]
        if len(set(keys)) != len(keys) or keys != order or not set(keys) <= set(by_key):
            raise ConfigurationError(
                f"export {name} of {spec.kind}: columns {keys} are not keys of the "
                f"kind in its order {[f.key for f in declared]}"
            )
        missing = [f.key for f in declared if f.required and f.key not in keys]
        if missing:
            raise ConfigurationError(
                f"export {name} of {spec.kind}: no column for {', '.join(missing)}"
            )
        out[name] = [_column(c, by_key[c.key]) for c in columns]
    return out


def _column(col: Column, declared: formats.Field) -> dict[str, object]:
    if col.source not in _SOURCES:
        raise ConfigurationError(f"column {col.key}: unknown source {col.source!r}")
    if declared.type not in _DEFAULTS:
        raise ConfigurationError(f"column {col.key}: type {declared.type} not exported")
    out: dict[str, object] = {
        "key": col.key,
        "type": declared.type,
        "source": col.source,
        "name": col.name or col.key,
    }
    if col.source == "const":
        out["value"] = col.value
    if col.source == "state":
        out["default"] = _DEFAULTS[declared.type]
    return out


def _check(spec: PageSpec) -> None:
    ids = [item.id for item in spec.items]
    if not ids or len(set(ids)) != len(ids) or not all(map(_ID.fullmatch, ids)):
        raise ConfigurationError(
            "a page needs items with unique ids that start with a letter"
        )
    if not spec.first:
        raise ConfigurationError("a page needs a first field set")
    has_after = [item.after_html is not None for item in spec.items]
    if any(has_after) and not (spec.second and spec.second_key):
        raise ConfigurationError(
            "an item with a revealed block needs a second field set"
        )
    if spec.second and not spec.final and not spec.revisions_key:
        raise ConfigurationError(
            "a page whose second save can change needs revisions_key"
        )
    for q in (*spec.first, *spec.second):
        if q.kind not in ("radio", "line", "text") or (
            q.kind == "radio" and not q.choices
        ):
            raise ConfigurationError(f"question {q.key}: bad kind or no choices")


def _data(spec: PageSpec, content_sha256: str) -> dict[str, object]:
    def questions(qs: tuple[Question, ...]) -> list[dict[str, object]]:
        return [
            {"key": q.key, "required": q.required, "differs": list(q.differs or ())}
            for q in qs
        ]

    return {
        "title": spec.title,
        "content_sha256": content_sha256,
        "steps": {
            "start_key": spec.start_key,
            "first_key": spec.first_key,
            "second_key": spec.second_key,
            "revisions_key": spec.revisions_key,
            "final": spec.final,
        },
        "questions": {
            "first": questions(spec.first),
            "second": questions(spec.second),
        },
        "meta": [{"key": m.key, "label": m.label} for m in spec.meta],
        "items": [
            {
                "id": item.id,
                "consts": dict(item.consts),
                "has_after": item.after_html is not None,
                "after_html": item.after_html or "",
            }
            for item in spec.items
        ],
        "export": _table(spec),
    }


def _canonical(data: dict[str, object]) -> str:
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def _render(spec: PageSpec) -> tuple[str, str, str]:
    """The body markup, the canonical JSON of the data, and its SHA-256."""
    _check(spec)
    sections = "\n".join(_section(item, spec) for item in spec.items)
    body = f'<div class="top">{spec.intro_html}</div>\n{sections}'
    content = hashlib.sha256(body.encode("utf-8")).hexdigest()
    canonical = _canonical(_data(spec, content))
    return body, canonical, hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def page_sha256(spec: PageSpec) -> str:
    """The hash of a page: SHA-256 of the canonical JSON of its data.

    The data holds the hash of the visible markup, the revealed blocks, the questions
    and the export table, so the hash covers everything the page shows. An export carries
    it as ``page_sha256``, and the intake rebuilds the page to compare.

    Args:
        spec: The page.

    Returns:
        str: 64 hex digits.

    Raises:
        ConfigurationError: If the spec is inconsistent.

    Examples:
        ```{python}
        from babregen.review.page import (
            Column, Item, PageSpec, Question, page_sha256,
        )
        from babregen.review.vocab import VERDICTS

        spec = PageSpec(
            title="Demo", items=(Item("a", "A", consts={"unit": "u", "id": "M1"}),),
            first=(Question("verdict", "Verdict", choices=VERDICTS),
                   Question("reason", "Reason", kind="line")),
            start_key="shown_at", first_key="rated_at", final=True,
            kind="gate-verdicts", file_prefix="demo",
            top=(Column("format", "const", value=1),
                 Column("rater", "const", value="fixture-rater"),
                 Column("written_at", "meta", "exported_at")),
            columns=(Column("unit", "item"), Column("id", "item"),
                     Column("verdict", "state"), Column("reason", "state"),
                     Column("drawn", "const", value=False)),
        )
        print(len(page_sha256(spec)))
        ```
    """
    return _render(spec)[2]


def build_page(spec: PageSpec, root: Path | None = None) -> str:
    """Build the page as one HTML text.

    Args:
        spec: The page.
        root: The project root; the build refuses a page that contains its absolute
            path.

    Returns:
        str: A self-contained HTML file: same spec, same bytes.

    Raises:
        ConfigurationError: If the spec is inconsistent (ids, questions, export table
            against `babregen.review.formats.FIELDS`), if anything is pre-selected, if
            the page would load an external resource, or if it contains `root`.

    Examples:
        ```{python}
        from babregen.review.page import (
            Column, Item, MetaField, PageSpec, Question, build_page,
        )
        from babregen.review.vocab import VERDICTS

        spec = PageSpec(
            title="Demo",
            items=(Item("a", "A", facts_html="<p>facts</p>",
                        consts={"unit": "u", "id": "M1"}),),
            first=(Question("verdict", "Verdict", choices=VERDICTS),
                   Question("reason", "Reason", kind="line")),
            start_key="shown_at", first_key="rated_at", final=True,
            meta=(MetaField("rater", "Your name"),),
            kind="gate-verdicts", file_prefix="demo",
            top=(Column("format", "const", value=1), Column("rater", "meta"),
                 Column("written_at", "meta", "exported_at")),
            columns=(Column("unit", "item"), Column("id", "item"),
                     Column("verdict", "state"), Column("reason", "state"),
                     Column("drawn", "const", value=False)),
        )
        page = build_page(spec)
        print(page == build_page(spec), "checked" in page, len(page) > 1000)
        ```
    """
    body, canonical, digest = _render(spec)
    safe = (
        canonical.replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
    )
    bar = "".join(
        f'<label>{esc(m.label)} <input type="text" data-meta="{esc(m.key)}"></label>'
        for m in spec.meta
    )
    text = (
        '<!doctype html>\n<html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f'<meta name="page-sha256" content="{digest}">\n'
        f"<title>{esc(spec.title)}</title>\n<style>\n{CSS}</style></head><body>\n"
        f'<div class="bar"><strong data-progress></strong>{bar}'
        '<button type="button" data-export disabled>Download</button></div>\n'
        '<p class="storage" data-storage hidden>Your answers are not kept across reloads: '
        "this browser does not let the page store them. Keep this page open until you "
        "have downloaded the file.</p>\n"
        f"<main>\n<h1>{esc(spec.title)}</h1>\n{body}\n</main>\n"
        f'<script type="application/json" id="data">{safe}</script>\n'
        f"<script>{JS}</script>\n</body></html>\n"
    )
    raw = "\n".join([body, *(i.after_html or "" for i in spec.items)])
    for piece in (raw, text):
        if _PRESELECTED.search(piece):
            raise ConfigurationError("the page pre-selects an answer")
        if _loads_resource(piece.replace(JS, "").replace(CSS, "")):
            raise ConfigurationError("the page loads an external resource")
    if root is not None and str(root.resolve()) in text:
        raise ConfigurationError(
            f"the page contains the absolute path {root.resolve()}"
        )
    return text
