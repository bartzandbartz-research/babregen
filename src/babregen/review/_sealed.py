# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""What the gate and the coding share: the proposals of an agent, the draw and the seal.

Private to `babregen.review`. Both reviews are one step: a proposer writes one honest
proposal for each item, `draw` decides from a fresh seed which items show a planted
proposal, the proposer writes those, and ``seal.toml`` commits to the three files of
``sealed/`` and to the page by hashes. The person answers on one page, the intake checks
the file against the page and opens the draw, and the check verifies all of it. A review
says what differs in a `Review` (the names of its files and keys, the words of an answer)
and in a `Session` (its items and its page); the procedure is written here once.

A page cannot keep a secret, so the page holds the shown proposal of each item and nothing
that tells a planted proposal from an honest one. The draw and the honest proposals lie in
``sealed/``, which stays out of every commit (``.gitignore``) until the intake. Only
`prepare` reads it before the intake.
"""

from __future__ import annotations

import os
import secrets
import subprocess
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

import babregen._git as _git  # noqa: PLR0402 - the check reads "from babregen import" as the root package
from babregen._tools import ConfigurationError, write_atomic
from babregen.judge import sha256, utc_now
from babregen.review import _engine, formats, vocab
from babregen.review._engine import ReviewStatus
from babregen.review.page import (
    PageSpec,
    build_page,
    keep_or_write_page,
    page_file_matches,
    page_sha256,
)

__all__ = [
    "Checked",
    "Failed",
    "Opened",
    "Review",
    "Session",
    "check",
    "draw",
    "dump",
    "groups",
    "honest_proposals",
    "load",
    "new_seed",
    "page_problem",
    "prepare",
    "start",
    "status",
    "take_in",
]

SEALED = "sealed"
_GITIGNORE = f"{SEALED}/\n"
_FILES = ("proposals", "planted", "draw")
"""The sealed files, in the order of ``seal.toml``."""
_PASSES = {"honest": "proposals", "planted": "planted"}
"""The passes of the proposer, each with the sealed file that it writes."""
_NOT_DELIVERED = (
    "the proposer did not deliver; the details are in sealed/propose.log, which the "
    "rater does not open. Run the command again."
)
"""What `prepare` says for every failure of a pass: no pass and no item is named."""


class Failed(Exception):
    """Content was checked and fails: the exit code is 1.

    Attributes:
        problems (list[str]): One line per problem, ``{path}: {message}``.

    Examples:
        ```{python}
        from babregen.review.gate import Failed

        print(Failed(["gate.toml: x"]).problems)
        ```
    """

    def __init__(self, problems: Sequence[str]) -> None:
        super().__init__("; ".join(problems))
        self.problems = list(problems)


@dataclass(frozen=True)
class Checked:
    """What `check` found.

    Attributes:
        problems (list[str]): What fails, one line each; empty if the review is in order.
        notes (list[str]): What `check` could not verify here, and why.
        reached (str): How far the review has come: ``started``, ``sealed`` or
            ``complete``.

    Examples:
        ```{python}
        from babregen.review.gate import Checked

        print(Checked([], [], "sealed").reached)
        ```
    """

    problems: list[str]
    notes: list[str]
    reached: str


@dataclass(frozen=True)
class Review:
    """What differs between the two reviews in the sealed part.

    Attributes:
        name (str): ``gate`` or ``coding``: the manifest is ``NAME.toml``, the page
            ``NAME.html``, and the file kinds are ``NAME-proposals``, ``NAME-draw``,
            ``NAME-seal`` and ``NAME-rating``.
        ids (tuple[str, ...]): The keys that name what a proposal is about, in a row of
            a proposals file and of the draw.
        rating_ids (tuple[str, ...]): The keys that name an item in a row of the rating.
        complete (bool): Whether the honest pass must deliver every proposal. If not, an
            item without a proposal is asked without one and is never drawn.
        answer (str): The key of what a proposal proposes and a rating answers.
        words (tuple[str, ...]): What a proposal can propose.
        count (str): The key of ``seal.toml`` that holds the number of items.
        item (str): The word for an item in a message.
        result (str): The file that the intake writes beside ``rating.toml``.
        rated (str): The stage of `status` after the intake and before the commit.
        probability (float): With what probability an item is drawn; 0 plants nothing.
    """

    name: str
    ids: tuple[str, ...]
    rating_ids: tuple[str, ...]
    complete: bool
    answer: str
    words: tuple[str, ...]
    count: str
    item: str
    result: str
    rated: str
    probability: float = vocab.PLANT_PROBABILITY

    def key(self, row: Mapping[str, object], rating: bool = False) -> str:
        """The name that a row is about, such as ``unit:M003``."""
        return ":".join(str(row[c]) for c in (self.rating_ids if rating else self.ids))


@dataclass
class Session:
    """A review directory, read. A review adds its items and builds its page.

    Attributes:
        review (Review): The review.
        root (Path): The project root, resolved.
        dir (Path): The review directory.
        version (str): The ``babregen_version`` of the manifest.
    """

    review: Review
    root: Path
    dir: Path
    version: str

    @property
    def names(self) -> list[str]:
        """The names of the items, in the order of the manifest."""
        raise NotImplementedError

    def page_spec(self, shown: Mapping[str, dict]) -> PageSpec:
        """The one page, with the proposals `shown`."""
        raise NotImplementedError

    @property
    def asked(self) -> list[str]:
        """The names that a proposal can be about: the survivors of a gate, the runs of
        a coding that have a pattern."""
        raise NotImplementedError

    def members(self, name: str) -> list[str]:
        """The proposals of the item `name`, by their names; empty for an item that is
        asked without a proposal. All of them propose one answer, and a draw plants all.
        """
        raise NotImplementedError

    @property
    def together(self) -> Sequence[Sequence[str]]:
        """Groups of items whose shown answers must stay different (see `draw`)."""
        return ()

    def grouped(self) -> None:
        """Called after the honest pass: a review whose items depend on the honest
        proposals forms them here, in memory."""

    def settled(self) -> None:
        """Called when the review is sealed: a review that formed its items writes them
        to its manifest here. Before the seal they would tell that an honest pass ended,
        and so, after a failure, that the planted pass ran and an item was drawn."""

    def refuse(self, row: dict) -> str:
        """Why a planted proposal that fits its format is refused, or the empty string."""
        return ""

    def faults(self, rating: Mapping[str, object]) -> list[str]:
        """What is wrong in a rating file that fits its format, beyond what every review
        checks; one phrase each."""
        return []

    def path(self, *parts: str) -> Path:
        return self.dir.joinpath(*parts)

    @property
    def name(self) -> str:
        """The review directory as a command in the directory of the project names it."""
        return Path(os.path.relpath(self.dir.resolve(), self.root)).as_posix()

    def rel(self, *parts: str) -> str:
        return self.path(*parts).relative_to(self.root).as_posix()

    @property
    def manifest(self) -> str:
        return f"{self.review.name}.toml"

    @property
    def page(self) -> Path:
        return self.path(f"{self.review.name}.html")

    def require_version(self) -> None:
        _engine.require_version(self.version, self.rel(self.manifest))


def load(path: Path, kind: str) -> dict[str, object]:
    """`_engine.load`, with a content failure of the file as `Failed`.

    A file that is absent is a usage error (`ConfigurationError`); a file that is there
    and wrong is what the check is about (`Failed`).
    """
    try:
        return _engine.load(path, kind)
    except _engine.Invalid as exc:
        raise Failed([str(exc)]) from None


def dump(path: Path, kind: str, data: dict[str, object]) -> None:
    """Write a file of the session in one step: an interrupt leaves no half of it."""
    write_atomic(path, formats.dump(kind, data).encode("utf-8"))


def epoch(stamp: object) -> int:
    """Seconds since the epoch of a time of a loaded file, a date of the calendar."""
    moment = formats.parse_time(str(stamp))
    assert moment is not None, stamp
    return int(moment.timestamp())


def start(path: Path) -> None:
    """Create a review directory with ``sealed/`` and the ``.gitignore`` that hides it."""
    path.mkdir(parents=True, exist_ok=True)
    (path / SEALED).mkdir(exist_ok=True)
    (path / ".gitignore").write_text(_GITIGNORE, encoding="utf-8")


def _proposals(
    s: Session, path: Path, names: Sequence[str], complete: bool = True
) -> dict[str, dict]:
    """A proposals file, with one proposal for every name of `names`: exactly one, or at
    most one if not `complete`."""
    data = load(path, f"{s.review.name}-proposals")
    found: dict[str, dict] = {}
    problems: list[str] = []
    for row in _engine.tables(data, "proposal", optional=True):
        key = s.review.key(row)
        if key in found:
            problems.append(f"{path}: two proposals for {key}")
        found[key] = {**row, "reason": " ".join(str(row["reason"]).split())}
    for key in sorted(set(names) - set(found)) if complete else ():
        problems.append(f"{path}: no proposal for {key}")
    for key in sorted(set(found) - set(names)):
        problems.append(f"{path}: {key} is not asked for")
    if problems:
        raise Failed(problems)
    return found


# ------------------------------------------------------------- the draw and the passes


def draw(
    seed: str,
    honest: Mapping[str, str],
    words: Sequence[str],
    probability: float = vocab.PLANT_PROBABILITY,
    together: Sequence[Sequence[str]] = (),
) -> dict[str, str]:
    """The drawn items of a review and the answer that is planted for each.

    The rule uses SHA-256 only, so that a reader computes the same draw from the sealed
    seed with any tool. An item is drawn if the first eight hexadecimal digits of the hash
    of ``seed:name:drawn``, read as a number and divided by 16**8, are below `probability`.
    Its planted answer is one of the `words` that are not the honest one, in their order:
    the one at the position that the hash of ``seed:name:verdict``, read as a number,
    leaves as remainder when divided by their count. Each item is drawn on its own.

    Items that stand `together` show different answers before the draw and must do so
    after it, or two equal answers would tell that one of them is planted. For such an
    item the answers that the other items of its group show, honest or planted, are no
    planted answer either, and an item for which no answer is left is not drawn.

    Args:
        seed: The seed of the draw, 64 hexadecimal digits.
        honest: For each item, by its name, the answer of its honest proposal.
        words: What a proposal can propose.
        probability: The probability with which an item is drawn.
        together: Groups of item names whose shown answers stay different.

    Returns:
        dict[str, str]: For each drawn item the planted answer, in the order of `honest`.
            It is never the honest answer.
    """
    group = {name: names for names in together for name in names}

    def number(name: str, what: str) -> int:
        return int(_engine.sha256_bytes(f"{seed}:{name}:{what}".encode()), 16)

    out: dict[str, str] = {}
    for name, answer in honest.items():
        if int(f"{number(name, 'drawn'):064x}"[:8], 16) / 16**8 < probability:
            taken = {answer} | {
                out.get(other, honest[other])
                for other in group.get(name, ())
                if other != name and other in honest
            }
            others = [word for word in words if word not in taken]
            if others:
                out[name] = others[number(name, "verdict") % len(others)]
    return out


def new_seed() -> str:
    """A fresh seed for the draw: 64 hexadecimal digits from the operating system.

    `prepare` calls the function by this name, so a test that needs a known draw replaces
    it.
    """
    return secrets.token_hex(32)


def _propose(s: Session, name: str, proposer: Sequence[str], directory: object) -> None:
    """Run the proposer for one pass without a shell and keep its output in a log.

    The output of the proposer may hold an answer or a reason, so it is appended to
    ``sealed/propose.log`` and never goes to the terminal. Both passes share the log, so
    that the names of the files do not say whether the second pass ran.
    """
    words = [
        word.replace("{pass}", name).replace("{dir}", str(directory))
        for word in proposer
    ]
    target = s.path(SEALED, f"{_PASSES[name]}.toml")
    try:
        with s.path(SEALED, "propose.log").open("ab") as out:
            done = subprocess.run(
                words,
                cwd=s.root,
                stdin=subprocess.DEVNULL,
                stdout=out,
                stderr=subprocess.STDOUT,
                check=False,
            )
    except OSError as exc:
        raise Failed([f"the proposer did not start ({exc.strerror})"]) from exc
    if done.returncode != 0:
        target.unlink(missing_ok=True)  # a partial proposal is none
        raise Failed([f"the proposer exited with {done.returncode}"])
    if not target.is_file():
        raise Failed([f"the proposer exited 0 but wrote no {target.name}"])


def _pass(
    s: Session,
    name: str,
    proposer: Sequence[str],
    directory: object,
    asked: Mapping[str, str],
) -> bool:
    """One pass of the proposer, unless its file is there and right.

    `asked` names the items that need a proposal, each with the answer that the proposal
    must argue for, or ``""`` if the proposer chooses it. A file that is there is checked
    like a new one: a wrong file that an interrupted call or the other pass left is
    removed, and the pass runs. A wrong file of this pass is removed too, so that the next
    call runs the pass again. Returns whether the proposer ran.
    """
    target = s.path(SEALED, f"{_PASSES[name]}.toml")
    answer, planted = s.review.answer, name == "planted"

    def wrong() -> list[str]:
        try:
            found = _proposals(s, target, list(asked), planted or s.review.complete)
        except Failed as failed:
            return failed.problems
        out = [
            f"{target}: {key} does not argue for the {answer} of the draw"
            for key, word in asked.items()
            if word and found[key][answer] != word
        ]
        for key, row in found.items() if planted else ():
            if why := s.refuse(row):
                out.append(f"{target}: {key}: {why}")
        return out

    if target.is_file() and wrong():
        target.unlink()
    if target.is_file():
        return False
    try:
        _propose(s, name, proposer, directory)
        problems = wrong()
    except Failed as failed:
        problems = failed.problems
    if problems:
        target.unlink(missing_ok=True)
        raise Failed([f"pass {name}: {line}" for line in problems])
    return True


def honest_proposals(s: Session) -> dict[str, dict]:
    """The honest proposals of ``sealed/proposals.toml``, by the name each is about."""
    return _proposals(s, s.path(SEALED, "proposals.toml"), s.asked, s.review.complete)


def groups(
    asked: Iterable[tuple[str, str, str]],
) -> list[tuple[str, str, str, list[str]]]:
    """The items of a review, formed from the honest proposals.

    `asked` gives, for each name that a proposal can be about, its key (what makes two
    names similar without a model) and the answer of its honest proposal. The names of
    one key with one answer form one item. The items are numbered ``I1``, ``I2``, ... in
    the order in which `asked` first names them, which does not depend on the answer.

    Returns:
        list[tuple[str, str, str, list[str]]]: For each item its id, its key, its answer
            and its names.
    """
    found: dict[tuple[str, str], list[str]] = {}
    for name, key, answer in asked:
        found.setdefault((key, answer), []).append(name)
    return [
        (f"I{n}", key, answer, names)
        for n, ((key, answer), names) in enumerate(found.items(), 1)
    ]


def _drawn(s: Session, seed: str, honest: Mapping[str, dict]) -> dict[str, str]:
    """For each proposal of a drawn item the planted answer: `draw` over the items that
    have a proposal, each with the answer that its proposals share."""
    answers = {
        name: str(honest[members[0]][s.review.answer])
        for name in s.names
        if (members := s.members(name))
    }
    return {
        key: word
        for name, word in draw(
            seed, answers, s.review.words, s.review.probability, s.together
        ).items()
        for key in s.members(name)
    }


def _proposed(s: Session, proposer: Sequence[str], directory: object) -> None:
    """The honest pass, the draw and, if an item was drawn, the planted pass.

    The items are formed anew in every call. If the honest pass ran, the draw and the
    planted proposals of an earlier call are removed: they belong to other proposals.

    Raises:
        Failed: If a pass fails, with the pass and the item in each line. `prepare`
            writes the lines to the log and raises one fixed sentence in their place.
    """
    review = s.review
    target = s.path(SEALED, "draw.toml")
    if _pass(s, "honest", proposer, directory, dict.fromkeys(s.asked, "")):
        target.unlink(missing_ok=True)
        s.path(SEALED, "planted.toml").unlink(missing_ok=True)
    s.grouped()
    if not target.is_file():
        honest = honest_proposals(s)
        seed = new_seed()
        rows = [
            {**{c: honest[key][c] for c in review.ids}, review.answer: word}
            for key, word in _drawn(s, seed, honest).items()
        ]
        dump(
            target,
            f"{review.name}-draw",
            {
                "salt": secrets.token_hex(32),
                "seed": seed,
                "probability": review.probability,
                "drawn": rows,
            },
        )
    asked = Opened(review, {}, {}, load(target, f"{review.name}-draw")).drawn
    if asked:
        _pass(s, "planted", proposer, directory, asked)


@dataclass
class Opened:
    """The sealed files, read: the honest proposals, the planted ones and the draw."""

    review: Review
    honest: dict[str, dict]
    planted: dict[str, dict]
    draw: dict[str, object]

    @property
    def drawn(self) -> dict[str, str]:
        """For each proposal of a drawn item the answer that the draw assigned."""
        return {
            self.review.key(d): str(d[self.review.answer])
            for d in _engine.tables(self.draw, "drawn", optional=True)
        }

    @property
    def shown(self) -> dict[str, dict]:
        """The proposals that the page shows."""
        return {**self.honest, **self.planted}


def _open(s: Session, seal_data: Mapping[str, object] | None = None) -> Opened:
    """Read ``sealed/``. With `seal_data`, each file must have the hash that the seal holds.

    Raises:
        ConfigurationError: If a file is missing or changed since the seal.
        Failed: If a file fails its format, or the proposals are not one for each item
            and one for each drawn item.
    """
    for name in _FILES if seal_data else ():
        path = s.path(SEALED, f"{name}.toml")
        if not path.is_file():
            raise ConfigurationError(f"{path}: the file is missing")
        if sha256(path) != seal_data[f"{name}_sha256"]:
            raise ConfigurationError(
                f"{path}: changed since the seal (seal.toml holds another hash)"
            )
    opened = Opened(
        s.review,
        honest_proposals(s),
        {},
        load(s.path(SEALED, "draw.toml"), f"{s.review.name}-draw"),
    )
    if opened.drawn or seal_data:
        path = s.path(SEALED, "planted.toml")
        opened.planted = _proposals(s, path, list(opened.drawn))
    missing = [
        key for name in s.names for key in s.members(name) if key not in opened.honest
    ]
    if missing:
        raise Failed(
            [
                f"{s.path(SEALED, 'proposals.toml')}: no proposal for {key}, "
                f"which the {s.review.item} of the manifest names"
                for key in missing
            ]
        )
    return opened


def _seal(s: Session) -> None:
    """Commit to the sealed files and to the page by hashes, in ``seal.toml``.

    The two proposal files are written again with a salt each, so that equal content
    gives different hashes; without a drawn item ``planted.toml`` is written with no
    proposal, so that every review holds the same files. ``seal.toml`` is written last and
    alone says that the review is sealed.
    """
    s.settled()
    opened = _open(s)
    kind = f"{s.review.name}-proposals"
    by = load(s.path(SEALED, "proposals.toml"), kind)["proposed_by"]
    for name, rows in (("proposals", opened.honest), ("planted", opened.planted)):
        dump(
            s.path(SEALED, f"{name}.toml"),
            kind,
            {
                "salt": secrets.token_hex(32),
                "proposed_by": by,
                "proposal": list(rows.values()),
            },
        )
    dump(
        s.path("seal.toml"),
        f"{s.review.name}-seal",
        {
            "sealed_at": utc_now(),
            f"{s.review.name}_sha256": sha256(s.path(s.manifest)),
            s.review.count: len(s.names),
            **{
                f"{name}_sha256": sha256(s.path(SEALED, f"{name}.toml"))
                for name in _FILES
            },
            "page_sha256": page_sha256(s.page_spec(opened.shown)),
        },
    )


def require_proposer(proposer: Sequence[str]) -> None:
    """Refuse a call of `prepare` without a proposer, before anything is written."""
    if not any(word.strip() for word in proposer):
        raise ConfigurationError(
            "no proposer: give the program and its arguments after `--`, for example "
            "`-- python propose.py {pass} {dir}`"
        )


def prepare(
    s: Session,
    proposer: Sequence[str],
    directory: Path | str,
    rater: str | None,
) -> tuple[bool, int]:
    """Take a started review to its page: the proposals, the draw, the seal, the page.

    Every step whose file exists is not repeated, so a call after a failure resumes at the
    step that failed. A sealed review is left as it is, and only a missing page is written
    again. A pass that fails says so in one fixed sentence, whatever failed: the pass and
    the item would tell the draw to the person who prepares, who may be the rater. The
    details are appended to ``sealed/propose.log``.

    Returns:
        tuple[bool, int]: Whether this call sealed the review, and the size of the page.

    Raises:
        ConfigurationError: If the directory was started with another version, or the
            page file exists and is not the page that the files give.
        Failed: If the proposer does not start, exits non-zero, writes no proposal file
            or a wrong one.
    """
    s.require_version()
    sealed_now = not s.path("seal.toml").exists()
    if sealed_now:
        s.path(SEALED).mkdir(exist_ok=True)
        try:
            _proposed(s, proposer, directory)
        except Failed as failed:
            # which pass failed, and for which item, would tell the draw: the log holds it
            with s.path(SEALED, "propose.log").open("a", encoding="utf-8") as log:
                log.writelines(f"prepare: {line}\n" for line in failed.problems)
            raise Failed([f"{directory}: {_NOT_DELIVERED}"]) from None
        _seal(s)
    built = _sealed_page(s)
    size = keep_or_write_page(
        s.page,
        {build_page(built, s.root)},
        lambda: build_page(built, s.root, rater),
        str(s.page),
    )
    return sealed_now, size


def _sealed_page(s: Session) -> PageSpec:
    """The page of a sealed review, rebuilt from the sealed files, which must have the
    hashes of ``seal.toml``."""
    seal_data = load(s.path("seal.toml"), f"{s.review.name}-seal")
    return s.page_spec(_open(s, seal_data).shown)


def _not_the_page(s: Session) -> str:
    return f"{s.page.name}: is not the page that the files give"


def page_problem(s: Session) -> str | None:
    """Why the page file of a sealed review is not the page that the files give.

    The page is rebuilt in memory, as `prepare` builds it, and compared with the file;
    the name of the rater in the file does not count. Nothing is written and no proposer
    runs. ``sealed/`` is read for the rebuild, and the answer tells nothing of it: it is
    ``None`` or one of two fixed sentences.
    """
    s.require_version()
    built = build_page(_sealed_page(s), s.root)
    if not s.page.is_file():
        return f"{s.page.name}: the file is missing"
    return None if page_file_matches(s.page, {built}) else _not_the_page(s)


# ------------------------------------------------------------------------------ status


def status(s: Session, **count: int) -> ReviewStatus:
    """Where a review directory stands, and what moves it on.

    The stage is found from the manifest, ``seal.toml``, the page, ``rating.toml`` and the
    result file and from git. Nothing below ``sealed/`` is read or hashed, and the answer
    does not say whether an item was drawn.
    """
    name, result = s.review.name, s.review.result
    reason = _engine.version_reason(s.version, s.rel(s.manifest))
    if reason is not None:
        return ReviewStatus("other-version", "check", reason, s.version, **count)
    if not s.path("seal.toml").is_file():
        return ReviewStatus("started", "prepare", None, s.version, **count)
    if not s.path("rating.toml").exists():
        seal_data = load(s.path("seal.toml"), f"{name}-seal")
        if sha256(s.path(s.manifest)) != seal_data[f"{name}_sha256"]:
            step, blocked = "check", f"{s.manifest} changed since the seal"
        elif not s.page.is_file():
            step = "prepare"
            blocked = (
                f"{s.page.name} is missing: `babregen {name} prepare` writes it again"
            )
        else:
            step, blocked = "intake", None
        return ReviewStatus("sealed", step, blocked, s.version, **count)
    done = s.path(result).exists() and all(
        _git.is_committed_clean(s.root, s.rel(file))
        for file in ("seal.toml", "rating.toml", result)
    )
    return ReviewStatus(
        "complete" if done else s.review.rated,
        "none" if done else "commit",
        None if done else f"The rating, {result} and sealed/ wait for their commit.",
        s.version,
        committed=done,
        **count,
    )


# ------------------------------------------------------------------------------ intake


def _rating_problems(
    s: Session,
    path: Path,
    data: dict[str, object],
    seal_data: Mapping[str, object],
    shown: Mapping[str, dict],
    now: int | None = None,
) -> list[str]:
    """Why a rating file is wrong, one line per problem; empty if it is in order.

    `now` is given by the intake, which also refuses a file exported in the future.
    """
    out: list[str] = []
    at, item = str(path), s.review.item
    if data["page_sha256"] != seal_data["page_sha256"]:
        out.append(
            f"{at}: page_sha256 is not the hash of the page that the seal names"
            + (
                f": the answers are not from {s.page.name} as it is now. The page was "
                "built again after you opened it, or the file is from another page. "
                "Reload the page, answer again and download the file again"
                if now is not None
                else ""
            )
        )
    rows = _engine.tables(data, "rating")
    keys = [s.review.key(r, rating=True) for r in rows]
    if len(set(keys)) != len(keys):
        out.append(f"{at}: {'an' if item[0] in 'aeiou' else 'a'} {item} is rated twice")
    for key in sorted(set(s.names) - set(keys)):
        out.append(f"{at}: {key} is not rated")
    for key in sorted(set(keys) - set(s.names)):
        out.append(f"{at}: {key} is not on the page")
    exported = epoch(data["exported_at"])
    skew = int(_engine.SKEW.total_seconds())
    if now is not None and exported > now + skew:
        out.append(f"{at}: exported_at is in the future")
    floor = epoch(seal_data["sealed_at"]) - skew
    for row, key in zip(rows, keys, strict=True):
        shown_at, rated = epoch(row["shown_at"]), epoch(row["rated_at"])
        if not shown_at <= rated <= exported:
            out.append(
                f"{at}: {key}: shown_at, rated_at and exported_at are not in order"
            )
        if shown_at < floor:
            out.append(f"{at}: {key}: shown_at is before the seal")
        if key in s.names and row["proposal"] != _shown_answer(s, key, shown):
            out.append(f"{at}: {key}: proposal is not what the page showed")
    return out + [f"{at}: {fault}" for fault in s.faults(data)]


def _shown_answer(s: Session, name: str, shown: Mapping[str, dict]) -> str:
    """What the page showed as the proposed answer of an item; empty without a proposal."""
    members = s.members(name)
    return str(shown[members[0]][s.review.answer]) if members else ""


def take_in(s: Session, file: Path | str) -> tuple[dict[str, object], Opened]:
    """Check the rating file of the page, archive it as ``rating.toml`` and open ``sealed/``.

    The file is copied byte for byte after these checks: its ``page_sha256`` is the hash
    that ``seal.toml`` holds and the hash of a rebuild of the page from the sealed files,
    every item is rated once, the times are in order and not before the seal, and the
    proposals it names are the ones the page showed. The caller writes the result file and
    then calls `unseal`.

    Raises:
        ConfigurationError: If the file is missing, the review is not sealed, a rating was
            taken in already, a sealed file is missing or changed since the seal, or the
            directory was started with another version.
        Failed: If the file is invalid.
    """
    name = s.review.name
    s.require_version()
    seal_path, target = s.path("seal.toml"), s.path("rating.toml")
    if not seal_path.is_file():
        raise ConfigurationError(f"{s.dir}: not sealed (run `babregen {name} prepare`)")
    if target.exists():
        raise ConfigurationError(f"{target}: exists; a {name} is taken in once")
    seal_data = load(seal_path, f"{name}-seal")
    if sha256(s.path(s.manifest)) != seal_data[f"{name}_sha256"]:
        raise ConfigurationError(f"{s.manifest} changed since the seal")
    source = Path(file)
    raw = _engine.read_download(source, str(file))  # what is validated is archived
    data = load(source, f"{name}-rating")
    opened = _open(s, seal_data)
    problems = _rating_problems(
        s, source, data, seal_data, opened.shown, int(time.time())
    )
    if page_sha256(s.page_spec(opened.shown)) != seal_data["page_sha256"]:
        problems.append(
            "seal.toml: page_sha256 is not the hash of the page that the files give"
        )
    if problems:
        raise Failed(problems)
    _engine.archive(source, raw, target, str(file))
    return data, opened


def unseal(s: Session) -> None:
    """Remove the ``.gitignore`` of `start`, so that ``sealed/`` is committed with the
    rating."""
    ignore = s.path(".gitignore")
    if ignore.is_file() and ignore.read_text(encoding="utf-8") == _GITIGNORE:
        ignore.unlink()


# ------------------------------------------------------------------------------- check


def _git_try[T](problems: list[str], what: str, call: Callable[[], T]) -> T | None:
    try:
        return call()
    except ConfigurationError as exc:
        problems.append(f"{what}: {exc}")
        return None


Results = Callable[[dict[str, object], Opened], list[str]]
"""The problems of the result file of a review, from its rating and the opened files."""


def check(s: Session, problems: list[str], results: Results) -> Checked:
    """Verify a review directory as far as it has come.

    `problems` holds what the review found in its manifest. Always checked: ``seal.toml``
    against its facts, and that ``seal.toml``, ``rating.toml`` and the result file equal
    their committed version and were committed once (a file that waits for its commit is a
    note). Before the intake nothing below ``sealed/`` is read. Once ``rating.toml``
    exists, ``sealed/`` must be present and is read: its files have the hashes of the
    seal, the draw is computed again from its seed (`draw`), the planted proposals are
    those of the drawn items and argue for the answer of the draw, the page is rebuilt and
    compared with the hash of the seal and with the page file, the rating is checked as
    the intake checks it, and `results` checks the result file. A page is verifiable with
    the babregen that built it: under another version the page is not compared, the other
    checks run, and a note names the version needed.
    """
    review, notes = s.review, []
    name, result = review.name, review.result
    seal_path, rated = s.path("seal.toml"), s.path("rating.toml").exists()
    if not seal_path.is_file():
        if rated:
            problems.append(f"rating.toml: exists but the {name} is not sealed")
        return Checked(problems, notes, "started")
    try:
        seal_data = load(seal_path, f"{name}-seal")
    except Failed as exc:
        return Checked([*problems, *exc.problems], notes, "sealed")
    if seal_data[f"{name}_sha256"] != sha256(s.path(s.manifest)):
        problems.append(f"seal.toml: {name}_sha256 is not the hash of {s.manifest}")
    if seal_data[review.count] != len(s.names):
        problems.append(
            f"seal.toml: {review.count} is {seal_data[review.count]}, {s.manifest} "
            f"holds {len(s.names)}"
        )
    for file in ("seal.toml", "rating.toml", result):
        if not s.path(file).exists():
            continue
        where = _git_try(problems, file, lambda n=file: _git.state(s.root, s.rel(n)))
        if where == "modified":
            problems.append(f"{file}: changed since its commit")
        elif where == "untracked":
            notes.append(f"{file}: not yet committed")
        elif where == "clean":
            again = _git_try(
                problems, file, lambda n=file: _engine.rewritten(s.root, s.rel(n))
            )
            if again:
                problems.append(f"{file}: {again}")
    if not rated:
        if s.path(result).exists():
            problems.append(f"{result}: exists but no rating is taken in")
        return Checked(problems, notes, "sealed")
    missing = False
    for file in _FILES:
        path = s.path(SEALED, f"{file}.toml")
        if not path.is_file():
            missing = True
        elif sha256(path) != seal_data[f"{file}_sha256"]:
            problems.append(
                f"sealed/{file}.toml: changed since the seal (seal.toml holds another hash)"
            )
    if missing:
        problems.append(
            "sealed/: missing, but the rating is taken in; commit sealed/ with the rating"
        )
    else:
        problems += _opened_problems(s, seal_data, notes, results)
    return Checked(problems, notes, "complete")


def _page_problems(
    s: Session, seal_data: Mapping[str, object], opened: Opened
) -> list[str]:
    """The page, rebuilt, against the hash of the seal and against the page file."""
    try:
        built = s.page_spec(opened.shown)
    except ConfigurationError as exc:
        return [f"{s.page.name}: cannot rebuild the page ({exc})"]
    out = []
    if page_sha256(built) != seal_data["page_sha256"]:
        out.append(
            "seal.toml: page_sha256 is not the hash of the page that the files give"
        )
    if s.page.exists() and not page_file_matches(s.page, {build_page(built, s.root)}):
        out.append(_not_the_page(s))
    return out


def _opened_problems(
    s: Session, seal_data: Mapping[str, object], notes: list[str], results: Results
) -> list[str]:
    """The draw, the planted proposals, the page, the rating and the result file, read
    from ``sealed/`` after the intake."""
    review = s.review
    answer, item, result = review.answer, review.item, review.result
    try:
        opened = _open(s)
        data = load(s.path("rating.toml"), f"{review.name}-rating")
    except Failed as exc:
        return exc.problems
    out: list[str] = []
    honest = {key: str(row[answer]) for key, row in opened.honest.items()}
    seed = str(opened.draw["seed"])
    if opened.draw["probability"] != review.probability:
        out.append(
            f"sealed/draw.toml: probability is {opened.draw['probability']}, the rule "
            f"gives {review.probability}"
        )
    elif opened.drawn != _drawn(s, seed, opened.honest):
        out.append(
            f"sealed/draw.toml: the drawn {item}s are not those that the seed gives"
        )
    for key, word in opened.drawn.items():
        if word == honest.get(key):
            out.append(
                f"sealed/draw.toml: {key}: the planted {answer} is the honest one"
            )
        if opened.planted[key][answer] != word:
            out.append(
                f"sealed/planted.toml: {key} does not argue for the {answer} of the draw"
            )
    other = _engine.other_version(s.version)
    if other:
        notes.append(other)
    else:
        out += _page_problems(s, seal_data, opened)
    out += _rating_problems(s, s.path("rating.toml"), data, seal_data, opened.shown)
    if not s.path(result).exists():
        return [*out, f"{result}: missing, but the rating is taken in"]
    try:
        return out + results(data, opened)
    except Failed as exc:
        return out + exc.problems
