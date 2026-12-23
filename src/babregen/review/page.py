# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The page engine: one self-contained HTML file for a person to answer items on.

A `PageSpec` lists ordered items. Per item the page offers a start button (the time is
noted), the facts and one set of fields that locks when saved (the time is noted). A saved
answer can be opened again until the answers are submitted or downloaded: the stage is
final, not the single save. A table at the end of the page lists the answers before they are
sent. Both reviews use it, one page each: the page of the coding (one item for the runs of
one cause) and the page of the gate (one item for the survivors of one place with one
proposed verdict).

The page is a single file with the style sheet and the script inlined, no external
resource, no timestamp and no absolute path, so the same spec gives the same bytes.
Nothing is ever pre-selected. A page holds only what its stage may show: a page cannot keep
a secret from a person who reads its source, so what must not influence an answer is not in
the file at all. The answers are kept in the browser's ``localStorage`` under a key that
holds the page hash, and are exported by a pure script function, driven by the export table
of the page data, as a file that equals `babregen.review.formats.dump` byte for byte.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path

from babregen._tools import ConfigurationError
from babregen.review import formats
from babregen.review._assets import CSS, JS
from babregen.review._engine import esc
from babregen.review.vocab import Term

__all__ = [
    "STYLE",
    "Column",
    "Item",
    "MetaField",
    "PageSpec",
    "Question",
    "build_page",
    "details",
    "keep_or_write_page",
    "page_file_matches",
    "page_sha256",
    "strip_rater",
]

STYLE = CSS
"""The style sheet of a review page. The graphical interface of the package babregen-slm uses it
too, so that its control pages look like the pages to answer on."""

_ID = re.compile(r"[A-Za-z][A-Za-z0-9_.-]*")
_SOURCES = ("const", "meta", "item", "state", "part")
_URL_ATTRIBUTES = ("src", "href", "action", "data", "poster")
_REMOTE = re.compile(r"\s*(?:https?:)?//", re.IGNORECASE)
_REMOTE_STYLE = re.compile(r"""url\(\s*["']?\s*(?:https?:)?//|@import""", re.IGNORECASE)
_PRESELECTED = re.compile(
    r"<(?:input|option)\b[^>]*\b(?:checked|selected)\b", re.IGNORECASE
)
_DEFAULTS = {"text": "", "int": 0, "bool": False}
_AFTER_DOWNLOAD = (
    "The file is downloaded. This page is finished: change nothing here. Next, give "
    "the file, unchanged, to the intake of this review. With the interface of "
    "babregen-slm, open its page Study and follow the block to the page of the "
    "directory. In a terminal, run the intake command of the review."
)
_AFTER_COMMANDS = (
    "The file {file} is downloaded; a browser puts it into the directory Downloads "
    "unless you chose another one. This page is finished: change nothing here. Next, "
    "open a terminal, go to the directory of the project (the one that holds the "
    "directory regen) and run these commands in this order. Give the file unchanged. "
    "With the interface of babregen-slm, open its page Study instead and follow the "
    "block to the page of the directory."
)
_AFTER_DOWNLOAD_SERVED = (
    "The file is a copy. The answers are not yet taken in. Press Submit the answers: "
    "the interface that serves this page takes them in."
)
_REVIEW = (
    '<div class="top" data-review><h2>Your answers</h2>'
    '<p class="small">Read them once more. A row opens its item with "Change". When every '
    "item is saved, send the answers with the button in the bar at the top or below "
    "this table. After that they are final.</p>"
    "<table data-review-table></table>"
    '<button type="button" data-submit-below hidden disabled>Submit the answers</button>'
    "</div>"
)
"""The table of the answers at the end of a page. The script fills it from the answers, so
the file holds none of them."""
_NAME_FIELD = re.compile(r'(<input type="text" data-meta="[^"]*") value="[^"]*">')
"""What the bar says once the download button was pressed: where the file goes next. A page
that is served says instead that the file is a copy and that the submit takes the answers in."""


@dataclass(frozen=True)
class Question:
    """One field of a field set.

    Attributes:
        key (str): The state key; it is also the key of the export column that reads it.
        label (str): The question as shown.
        kind (str): ``radio`` (one of `choices`), ``text`` (a few lines, kept as one
            line with single blanks), ``apart`` (for each part of the item a list with
            "as the group" and the `choices`, folded behind the label, in which ``{n}`` is
            the number of parts; asked only of an item with more than one part, and
            exported as the table inside the row of the item) or ``code``
            (a text that starts as `Item.code` and is kept with its lines).
        choices (tuple[Term, ...]): The options of a ``radio``; never pre-selected. Each
            is shown with its definition and its hint, so that the page needs no separate
            table of the words. For an ``apart``, what a part can get in place of the
            answer of its item.
        of (str): For an ``apart``, the key of the ``radio`` whose answer a part
            replaces. The page refuses to save a part with the answer of its item.
        required (bool): Whether an answer is needed to save.
        differs (tuple[str, str] | None): Two keys; the answer is also needed when the
            values of these two keys differ (a reason for a changed answer). A key is
            read from the answers of the item and, if it is not a question of the page,
            from `Item.consts`.
        help (str): A small hint under the label.

    Examples:
        ```{python}
        from babregen.review.page import Question
        from babregen.review.vocab import RATINGS

        print(Question("verdict", "Verdict", choices=RATINGS).kind)
        ```
    """

    key: str
    label: str
    kind: str = "radio"
    choices: tuple[Term, ...] = ()
    required: bool = True
    differs: tuple[str, str] | None = None
    help: str = ""
    of: str = ""


@dataclass(frozen=True)
class Item:
    """One thing to answer on a page.

    Attributes:
        id (str): Unique, starts with a letter; used as HTML id and in the state.
        title (str): The heading.
        summary_html (str): Always visible, a line or two of context.
        facts_html (str): Visible after the start button; long material belongs in
            `details`.
        skip (tuple[str, ...]): Keys of questions that are not asked for this item.
        consts (Mapping[str, str | int | bool]): Values for export columns with the
            source ``item``, and for the keys of `Question.differs` that are no question.
        parts (tuple[tuple[str, str], ...]): What the item holds, if one answer stands
            for several things: the id and the label of each (see ``apart``).
        lead_html (str): Shown above the item, outside it and always visible: what the
            item shares with the items that follow.
        code (str): The text that a ``code`` question starts with.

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
    skip: tuple[str, ...] = ()
    consts: Mapping[str, str | int | bool] = field(default_factory=dict)
    parts: tuple[tuple[str, str], ...] = ()
    lead_html: str = ""
    code: str = ""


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
            ``page_sha256``, ``exported_at``), ``item`` (`Item.consts` by `name`),
            ``state`` (what the person did: an answer or a time, by `name`; in
            `PageSpec.part_columns` the answer for the part) or ``part`` (the id of the
            part, in `PageSpec.part_columns`).
        name (str): The name inside the source; the key if empty.
        value (str | int | bool | None): The value of a ``const`` column.

    Examples:
        ```{python}
        from babregen.review.page import Column

        print(Column("format", "const", value=1))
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
        questions (tuple[Question, ...]): The fields of every item; they lock when saved
            and open again with the button "Change".
        start_key (str): The state key of the time of the start button.
        save_key (str): The state key of the time of the save.
        start_label (str): The text of the start button.
        save_label (str): The text of the save button.
        meta (tuple[MetaField, ...]): The texts typed once; all are required to export.
        kind (str): The file kind the export writes (a key of
            `babregen.review.formats.FIELDS`) with exactly one array of tables, one
            table per item.
        file_prefix (str): The downloaded file is ``<file_prefix>-<hash8>.toml``.
        top (tuple[Column, ...]): The export columns of the top level of the file, in
            the order of the kind.
        columns (tuple[Column, ...]): The export columns of the table of one item, in
            the order of the kind. Every required key of the kind needs a column.
        part_columns (tuple[Column, ...]): The export columns of the table inside the
            row of an item, one table for each part that an ``apart`` answers.
        after (tuple[str, ...]): The commands that follow the download, in their order,
            as a terminal in the directory of the project takes them. ``FILE`` stands
            for the downloaded file. The page shows them once the file is downloaded.

    Examples:
        ```{python}
        from babregen.review.page import Column, Item, PageSpec, Question
        from babregen.review.vocab import VERDICTS

        spec = PageSpec(
            title="Demo",
            items=(Item("a", "A", consts={"unit": "u", "id": "M1"}),),
            questions=(Question("verdict", "Verdict", choices=VERDICTS),),
            start_key="shown_at", save_key="rated_at",
            kind="gate-rating", file_prefix="demo", top=(), columns=(),
        )
        print(len(spec.items))
        ```
    """

    title: str
    items: tuple[Item, ...]
    questions: tuple[Question, ...]
    start_key: str
    save_key: str
    kind: str
    file_prefix: str
    top: tuple[Column, ...]
    columns: tuple[Column, ...]
    intro_html: str = ""
    start_label: str = "Start"
    save_label: str = "Save"
    meta: tuple[MetaField, ...] = ()
    part_columns: tuple[Column, ...] = ()
    after: tuple[str, ...] = ()


def _after_html(spec: PageSpec, digest: str) -> str:
    """What the page says once the file is downloaded: the commands of the review with
    the name of the file, or a general text for a page without commands."""
    if not spec.after:
        return esc(_AFTER_DOWNLOAD)
    name = f"{spec.file_prefix}-{digest[:8]}.toml"
    commands = "\n".join(c.replace("FILE", f"~/Downloads/{name}") for c in spec.after)
    return f"{esc(_AFTER_COMMANDS.format(file=name))}<pre>{esc(commands)}</pre>"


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


def _question(item: Item, q: Question) -> str:
    name = f"{item.id}__{q.key}"
    label = esc(q.label)
    note = f' <span class="small">{esc(q.help)}</span>' if q.help else ""
    attrs = f'data-q="{esc(q.key)}" data-kind="{q.kind}" data-label="{label}"'
    if q.kind == "radio":
        options = "".join(
            f'<label class="choice"><input type="radio" name="{esc(name)}" '
            f'value="{esc(t.name)}"> <strong>{esc(t.name)}</strong>: '
            f"{esc(t.definition)}"
            + (f' <span class="small">{esc(t.hint)}</span>' if t.hint else "")
            + "</label>"
            for t in q.choices
        )
        return f"<fieldset {attrs}><legend>{label}{note}</legend>{options}</fieldset>"
    if q.kind == "apart":
        options = '<option value="">as the group</option>' + "".join(
            f'<option value="{esc(t.name)}">{esc(t.name)}</option>' for t in q.choices
        )
        rows = "".join(
            f'<label class="part">{esc(text)} <select name="{esc(name)}__{esc(part)}" '
            f'data-part="{esc(part)}">{options}</select></label>'
            for part, text in item.parts
        )
        summary = label.replace("{n}", str(len(item.parts)))
        return (
            f'<fieldset {attrs} data-of="{esc(q.of)}"><details class="apart">'
            f"<summary>{summary}</summary>{note}{rows}</details></fieldset>"
        )
    control = f'<textarea name="{esc(name)}" rows="3"></textarea>'
    if q.kind == "code":
        control = (
            f'<textarea name="{esc(name)}" rows="{item.code.count(chr(10)) + 2}" '
            f'class="code" spellcheck="false">{esc(item.code)}</textarea>'
        )
    return f'<label class="text" {attrs}>{label}{note}{control}</label>'


def _form(item: Item, spec: PageSpec) -> str:
    asked = [
        q
        for q in spec.questions
        if q.key not in item.skip and (q.kind != "apart" or len(item.parts) > 1)
    ]
    return (
        "<form>"
        + "".join(_question(item, q) for q in asked)
        + '<p class="error" data-error hidden></p>'
        + f'<button type="button" data-save>{esc(spec.save_label)}</button>'
        + '<button type="button" class="plain" data-change hidden>Change</button>'
        + '<span class="small"> (can be changed until the answers are submitted)</span>'
        + "</form>"
    )


def _section(item: Item, spec: PageSpec) -> str:
    return "\n".join(
        [
            f'{item.lead_html}<section class="item" id="{item.id}">',
            f"<h2>{esc(item.title)}</h2>",
            f'<div class="summary">{item.summary_html}</div>',
            f'<button type="button" data-start>{esc(spec.start_label)}</button>',
            '<div class="body" hidden>',
            f'<div class="facts">{item.facts_html}</div>',
            _form(item, spec),
            '<span class="saved" data-saved hidden></span></div></section>',
        ]
    )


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
    inner = [f for f in tables[0].items if f.type == "table"]
    apart = [q.key for q in spec.questions if q.kind == "apart"]
    if len(inner) != len(apart) or len(inner) > 1:
        raise ConfigurationError(
            f"{spec.kind}: one question of the kind apart for the one table inside a row"
        )
    for name, columns, declared in (
        ("top", spec.top, scalars),
        ("rows", spec.columns, [f for f in tables[0].items if f.type != "table"]),
        *(("parts", spec.part_columns, list(f.items)) for f in inner),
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
    if inner:
        out["parts"] = {
            "table": f"{tables[0].key}.{inner[0].key}",
            "question": apart[0],
            "rows": out["parts"],
        }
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
    if not spec.questions:
        raise ConfigurationError("a page needs questions")
    radios = [q.key for q in spec.questions if q.kind == "radio"]
    for q in spec.questions:
        if q.kind not in ("radio", "text", "apart", "code") or (
            q.kind in ("radio", "apart") and not q.choices
        ):
            raise ConfigurationError(f"question {q.key}: bad kind or no choices")
        if q.kind == "apart" and q.of not in radios:
            raise ConfigurationError(f"question {q.key}: `of` names no radio question")


def _data(spec: PageSpec, content_sha256: str) -> dict[str, object]:
    def questions(qs: tuple[Question, ...]) -> list[dict[str, object]]:
        return [
            {"key": q.key, "required": q.required, "differs": list(q.differs or ())}
            for q in qs
        ]

    return {
        "title": spec.title,
        "content_sha256": content_sha256,
        "steps": {"start_key": spec.start_key, "save_key": spec.save_key},
        "questions": questions(spec.questions),
        "meta": [{"key": m.key, "label": m.label} for m in spec.meta],
        "items": [
            {
                "id": item.id,
                "consts": dict(item.consts),
                "parts": [part for part, _ in item.parts],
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
    body = f'<div class="top">{spec.intro_html}</div>\n{sections}\n{_REVIEW}'
    content = hashlib.sha256(body.encode("utf-8")).hexdigest()
    canonical = _canonical(_data(spec, content))
    return body, canonical, hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def page_sha256(spec: PageSpec) -> str:
    """The hash of a page: SHA-256 of the canonical JSON of its data.

    The data holds the hash of the visible markup, the questions and the export table, so
    the hash covers everything the page shows. An export carries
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
        from babregen.review.vocab import CODINGS

        spec = PageSpec(
            title="Demo", items=(Item("a", "A", consts={"item": "I1"}),),
            questions=(Question("category", "Category", choices=CODINGS),
                       Question("reason", "Reason", kind="text")),
            start_key="shown_at", save_key="rated_at",
            kind="coding-rating", file_prefix="demo",
            top=(Column("format", "const", value=1),
                 Column("rater", "const", value="fixture-rater"),
                 Column("page_sha256", "meta"), Column("exported_at", "meta")),
            columns=(Column("item", "item"),
                     Column("category", "state"), Column("reason", "state"),
                     Column("shown_at", "state"), Column("rated_at", "state"),
                     Column("proposal", "const", value="records")),
        )
        print(len(page_sha256(spec)))
        ```
    """
    return _render(spec)[2]


def strip_rater(text: str) -> str:
    """The page without the name that `build_page` put into its fields.

    A page built with a name is the page that the files give plus that name, so a page file is
    compared with the rebuild after this function took the name out.

    Args:
        text: A page built by `build_page`.

    Returns:
        str: The same page, as `build_page` builds it without a name.

    Examples:
        ```{python}
        from babregen.review.page import strip_rater

        print(strip_rater('<input type="text" data-meta="rater" value="Ada">'))
        ```
    """
    return _NAME_FIELD.sub(r"\1>", text)


def page_file_matches(path: Path, built: Collection[str]) -> bool:
    """Whether a page file is one of the pages that the files give.

    The name of the rater in the file does not count: it is taken out before the
    comparison (`strip_rater`). This is the one comparison of a page file with its
    rebuild, for the gate and for the coding step.

    Args:
        path: The page file, which must exist.
        built: The pages rebuilt from the files, each as `build_page` gives it without a
            name.

    Returns:
        bool: ``True`` if the text of the file, without a name, equals one of `built`.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen.review.page import page_file_matches

        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "page.html"
            path.write_text('<input type="text" data-meta="rater" value="Ada">')
            print(page_file_matches(path, {'<input type="text" data-meta="rater">'}))
            print(page_file_matches(path, {"another page"}))
        ```
    """
    return strip_rater(path.read_text(encoding="utf-8")) in built


def keep_or_write_page(
    path: Path, built: Collection[str], named: Callable[[], str], shown: str
) -> int:
    """Keep a page file that is the page the files give, or write the page that is missing.

    A file that exists is never written again, so the name that its rater typed stays. A
    file that exists and is not one of `built` is refused: the page would then show
    something else than the files, and its answers could not be taken in.

    Args:
        path: The page file.
        built: The pages rebuilt from the files, without a name (see `page_file_matches`).
        named: Gives the text to write if the file is missing: the page with the name of
            the rater in its field. It is called only then.
        shown: How the refusal names the file.

    Returns:
        int: The size of the file in bytes, whether it was kept or written.

    Raises:
        ConfigurationError: If the file exists and is not the page that the files give;
            the message is ``SHOWN: exists and is not the page that the files give``.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen.review.page import keep_or_write_page

        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "page.html"
            print(keep_or_write_page(path, {"page"}, lambda: "page", "page.html"))
            print(keep_or_write_page(path, {"page"}, lambda: "not called", "page.html"))
        ```
    """
    if path.exists():
        if not page_file_matches(path, built):
            raise ConfigurationError(
                f"{shown}: exists and is not the page that the files give"
            )
    else:
        path.write_text(named(), encoding="utf-8")
    return path.stat().st_size


def build_page(
    spec: PageSpec, root: Path | None = None, rater: str | None = None
) -> str:
    """Build the page as one HTML text.

    Args:
        spec: The page.
        root: The project root; the build refuses a page that contains its absolute
            path.
        rater: The name that is the initial value of each text field of the bar (the
            rater or the coder), escaped. The person can still change it, and a name that
            the browser stored for this page wins. ``None``: the fields start empty.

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
                        consts={"item": "I1", "unit": "u"},
                        parts=(("M1", "mutant 1"), ("M2", "mutant 2"))),),
            questions=(Question("verdict", "Verdict", choices=VERDICTS),
                       Question("reason", "Reason", kind="text"),
                       Question("own", "Judged differently", kind="apart",
                                choices=VERDICTS, required=False, of="verdict")),
            start_key="shown_at", save_key="rated_at",
            meta=(MetaField("rater", "Your name"),),
            kind="gate-rating", file_prefix="demo",
            top=(Column("format", "const", value=1), Column("rater", "meta"),
                 Column("page_sha256", "meta"), Column("exported_at", "meta")),
            columns=(Column("item", "item"),
                     Column("verdict", "state"), Column("reason", "state"),
                     Column("shown_at", "state"), Column("rated_at", "state"),
                     Column("proposal", "const", value="gap")),
            part_columns=(Column("unit", "item"), Column("id", "part"),
                          Column("verdict", "state")),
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
        '<button type="button" data-export disabled>Download</button>'
        '<form method="post" action="" data-submit hidden>'
        '<textarea name="answers" hidden></textarea>'
        f'<input type="hidden" name="page_sha256" value="{digest}">'
        '<button type="submit" data-submit-button disabled>Submit the answers</button>'
        "</form>"
        f'<span class="next" data-next hidden>{_after_html(spec, digest)}</span>'
        f'<span class="next" data-next-served hidden>{esc(_AFTER_DOWNLOAD_SERVED)}</span>'
        "</div>\n"
        '<p class="storage" data-storage hidden>Your answers are not kept across reloads: '
        "this browser does not let the page store them. Keep this page open until you "
        "have downloaded the file.</p>\n"
        f"<main>\n<h1>{esc(spec.title)}</h1>\n{body}\n</main>\n"
        f'<script type="application/json" id="data">{safe}</script>\n'
        f"<script>{JS}</script>\n</body></html>\n"
    )
    if _PRESELECTED.search(text):
        raise ConfigurationError("the page pre-selects an answer")
    if _loads_resource(text.replace(JS, "").replace(CSS, "")):
        raise ConfigurationError("the page loads an external resource")
    if root is not None and str(root.resolve()) in text:
        raise ConfigurationError(
            f"the page contains the absolute path {root.resolve()}"
        )
    if rater:
        # after the checks: the name is data, and a word in it is no pre-selection
        value = f' value="{esc(rater)}">'
        for m in spec.meta:
            field = f'<input type="text" data-meta="{esc(m.key)}">'
            text = text.replace(field, field[:-1] + value)
    return text
