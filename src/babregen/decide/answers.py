# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The only reader and writer of ``decisions.toml``, the answers of a study.

The file lies directly below the study directory. It holds a ``[[decision]]`` block for
each answer of a person, an ``[[advice]]`` block for each advice of a model, a ``[[question]]``
block for each question that a person asked a model and a ``[[suggestion]]`` block for each
suggestion of a model.
Blocks are only appended, so that what stands in the file stays as it was written, except
for an answer that the person changes: `remove` takes its blocks out, and keeps advice and
questions. The requests to the model and its replies lie beside it in ``advice.jsonl``.
"""

from __future__ import annotations

import re
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from babregen._tools import read_toml
from babregen.decide.advice import Advice
from babregen.decide.words import ONE_BY_ONE, UNDECIDED
from babregen.spec import toml_string

__all__ = [
    "FILE",
    "LOG",
    "Answers",
    "add_advice",
    "add_decision",
    "add_question",
    "add_suggestion",
    "count",
    "read",
    "remove",
    "said",
]

FILE = "decisions.toml"
"""The name of the file of the answers, directly below the study directory."""

LOG = "advice.jsonl"
"""The name of the log of the requests for advice, beside `FILE`."""


@dataclass(frozen=True)
class Answers:
    """What ``decisions.toml`` of a study holds.

    Attributes:
        decisions (Mapping[str, Mapping[str, object]]): The answers of a person by the id
            of the question, in the order of the file.
        advice (Mapping[str, Mapping[str, object]]): The first advice (``n = 1``) by the
            id of the question.
        second (Mapping[str, Mapping[str, object]]): The second answer of the model
            (``n = 2``) by the id of the question.
        suggested (tuple[Mapping[str, object], ...]): Every suggestion, in the order of
            the file.
        questions (tuple[Mapping[str, object], ...]): Every question that a person asked
            a model, in the order of the file.

    Examples:
        ```{python}
        from babregen.decide.answers import Answers

        print(Answers({}, {}).decisions)
        ```
    """

    decisions: Mapping[str, Mapping[str, object]]
    advice: Mapping[str, Mapping[str, object]]
    second: Mapping[str, Mapping[str, object]] = field(default_factory=dict)
    suggested: tuple[Mapping[str, object], ...] = ()
    questions: tuple[Mapping[str, object], ...] = ()

    def asked(self, ident: str) -> list[Mapping[str, object]]:
        """The questions that a person asked a model about the question `ident`."""
        return [b for b in self.questions if b["id"] == ident]

    @property
    def suggestions(self) -> dict[str, Mapping[str, object]]:
        """The last suggestion for each question, by the id of the question. One
        suggestion can stand for several questions (``for`` and ``also``)."""
        return {
            str(ident): block
            for block in self.suggested
            for ident in (block["for"], *block.get("also", []))  # type: ignore[misc]
        }

    @property
    def latest(self) -> list[Mapping[str, object]]:
        """The suggestions of `suggestions`, each once."""
        return list({str(b["id"]): b for b in self.suggestions.values()}.values())


def read(study: Path) -> Answers:
    """The answers of the study in the directory `study`.

    Args:
        study: The study directory.

    Returns:
        Answers: Empty if the study holds no file.

    Raises:
        ConfigurationError: If the file cannot be read or is not a TOML file.

    Examples:
        ```{python}
        from pathlib import Path

        from babregen.decide.answers import read

        print(read(Path("no-study")))
        ```
    """
    path = study / FILE
    data = read_toml(path) if path.is_file() else {}
    first, second = (
        {str(b.get("id")): b for b in data.get("advice", []) if b.get("n") == n}
        for n in (1, 2)
    )
    return Answers(
        {str(b.get("id")): b for b in data.get("decision", [])},
        first,
        second,
        tuple(data.get("suggestion", [])),
        tuple(data.get("question", [])),
    )


def add_decision(
    study: Path,
    item: Mapping[str, object],
    answer: str,
    reason: str,
    *,
    decided_by: str,
    decided_at: str,
) -> None:
    """Append the answer of a person to the question `item`.

    The block holds ``followed`` if there is a usable first advice for the question and the
    person could decide: whether the answer is that of the advice.

    Args:
        study: The study directory.
        item: The question, as `babregen.decide.items` gives it.
        answer: The key of the chosen answer.
        reason: Why, in the words of the person; line breaks become spaces.
        decided_by: Who answered.
        decided_at: When, in UTC.

    Raises:
        ConfigurationError: If the file is there and cannot be read.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen.decide.answers import add_decision, read

        item = {"id": "gate-calc-6", "place": "gate", "unit": "calc",
                "names": ["M002"], "members": ["M002"]}
        with TemporaryDirectory() as tmp:
            add_decision(Path(tmp), item, "evaluation-gap", "no test adds",
                         decided_by="me", decided_at="2026-12-26T10:00:00Z")
            print(read(Path(tmp)).decisions["gate-calc-6"]["answer"])
        ```
    """
    block: dict[str, object] = {
        key: item[key] for key in ("id", "place", "unit", "names", "members")
    }
    block |= {"answer": answer, "reason": " ".join(reason.split())}
    proposed = read(study).advice.get(str(item["id"]), {}).get("answer")
    if proposed and answer not in (UNDECIDED, ONE_BY_ONE):
        block["followed"] = answer == proposed
    block |= {"decided_by": decided_by, "decided_at": decided_at}
    _append(study, "decision", block)


def add_advice(
    study: Path,
    ident: str,
    advice: Advice,
    *,
    n: int,
    seed: int,
    model: str,
    prompt_sha256: str,
    tokens: int,
    reasoning_tokens: int,
    seconds: float,
) -> None:
    """Append what the model advised on the question `ident`.

    A range that the reply did not name, or named wrongly, is not in the block.

    Args:
        study: The study directory.
        ident: The id of the question.
        advice: The checked reply, as `babregen.decide.advice.read` gives it; without an
            answer if no reply could be used.
        n: 1 for the advice, 2 for a second answer.
        seed: The seed of the request that gave the reply.
        model: The build of the model.
        prompt_sha256: The hash of the messages of the request.
        tokens: The tokens of the reply, its reasoning included.
        reasoning_tokens: Those of the reasoning.
        seconds: How long the request or requests took.

    Raises:
        ConfigurationError: If the file is there and cannot be read.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen.decide.advice import Advice
        from babregen.decide.answers import add_advice, read

        with TemporaryDirectory() as tmp:
            add_advice(Path(tmp), "gate-calc-6", Advice("evaluation-gap", "no test adds"), n=1,
                       seed=1, model="m@bf16", prompt_sha256="0" * 64, tokens=30,
                       reasoning_tokens=12, seconds=2.0)
            print(read(Path(tmp)).advice["gate-calc-6"]["answer"])
        ```
    """
    read(study)  # a file that cannot be read is not appended to
    block: dict[str, object] = {
        "id": ident,
        "n": n,
        "answer": advice.answer,
        "reason": advice.reason,
    }
    block |= advice.ranges
    block |= {
        "problem": advice.problem,
        "seed": seed,
        "model": model,
        "prompt_sha256": prompt_sha256,
        "tokens": tokens,
        "reasoning_tokens": reasoning_tokens,
        "seconds": round(seconds, 1),
    }
    _append(study, "advice", block)


def add_question(study: Path, block: Mapping[str, object]) -> None:
    """Append one question that a person asked a model, with the answer.

    A question without an answer, because the person stopped it or the server failed, is
    kept too: its ``problem`` says why.

    Args:
        study: The study directory.
        block: ``id`` of the question of the study, ``n``, ``question``, ``answer``,
            ``problem`` and what the request was.

    Raises:
        ConfigurationError: If the file is there and cannot be read.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen.decide.answers import add_question, read

        with TemporaryDirectory() as tmp:
            block = {"id": "a", "n": 1, "question": "Why?", "answer": "", "problem": "stopped"}
            add_question(Path(tmp), block)
            print(read(Path(tmp)).asked("a")[0]["problem"])
        ```
    """
    read(study)  # a file that cannot be read is not appended to
    _append(study, "question", block)


def add_suggestion(study: Path, block: Mapping[str, object]) -> None:
    """Append one suggestion of a model, with what its check found.

    Args:
        study: The study directory.
        block: The suggestion, as `babregen.decide.suggest.make` gives it.

    Raises:
        ConfigurationError: If the file is there and cannot be read.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen.decide.answers import add_suggestion, read

        with TemporaryDirectory() as tmp:
            add_suggestion(Path(tmp), {"id": "suggest-a", "for": "a", "problem": ""})
            print(read(Path(tmp)).suggestions["a"]["id"])
        ```
    """
    read(study)  # a file that cannot be read is not appended to
    _append(study, "suggestion", block)


def remove(study: Path, ident: str) -> None:
    """Take the answer to the question `ident` out of the file, so that it is asked again.

    With it go the answers to the single changes of its place and everything that was made
    for it: what the records should say, the suggestions and their answers. The advice stays.

    Args:
        study: The study directory.
        ident: The id of the question.

    Raises:
        ConfigurationError: If the file cannot be read.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen.decide.answers import add_decision, read, remove

        item = {"id": "a", "place": "gate", "unit": "calc", "names": [], "members": []}
        with TemporaryDirectory() as tmp:
            add_decision(Path(tmp), item, "harmless", "no", decided_by="me",
                         decided_at="2026-12-26T10:00:00Z")
            remove(Path(tmp), "a")
            print(read(Path(tmp)).decisions)
        ```
    """
    stored = read(study)
    gone = {ident, f"say-{ident}"}
    made = [b for b in stored.suggested if ident in (b["for"], *b.get("also", []))]  # type: ignore[misc]
    gone |= {str(b["id"]) for b in made}
    whole = set(stored.decisions.get(ident, {}).get("members", []))  # type: ignore[call-overload]
    gone |= {
        i
        for i, b in stored.decisions.items()
        if b.get("place") == "gate" and whole >= set(b["members"]) != set()  # type: ignore[arg-type]
    }
    path = study / FILE
    head, *blocks = re.split(r"^(?=\[\[)", path.read_text("utf-8"), flags=re.MULTILINE)

    def kept(block: str) -> bool:
        table, _, body = block.partition("\n")
        fields = tomllib.loads(body)
        if table in ("[[advice]]", "[[question]]"):
            return True
        return fields.get("id") not in gone

    path.write_text(head + "".join(filter(kept, blocks)), encoding="utf-8")


def count(answers: Answers) -> dict[str, int]:
    """How often the first advice was followed, and what a second answer said.

    Args:
        answers: The answers of a study, as `read` gives them.

    Returns:
        dict[str, int]: ``followed`` and ``not_followed`` answers, ``undecided`` (a
            person who could not decide a question with a usable advice), ``second``
            (the questions for which a second answer was asked) and ``differ`` (those
            where it was another one).

    Examples:
        ```{python}
        from babregen.decide.answers import Answers, count

        print(count(Answers({"a": {"followed": True}}, {})))
        ```
    """
    taken = [b.get("followed") for b in answers.decisions.values()]
    return {
        "followed": taken.count(True),
        "not_followed": taken.count(False),
        "undecided": sum(
            b.get("answer") == UNDECIDED
            and bool(answers.advice.get(i, {}).get("answer"))
            for i, b in answers.decisions.items()
        ),
        "second": len(answers.second),
        "differ": sum(
            bool(b.get("answer"))
            and b["answer"] != answers.advice.get(i, {}).get("answer")
            for i, b in answers.second.items()
        ),
    }


def said(counts: Mapping[str, int], who: str = "You") -> str:
    """The counts of `count` as sentences, or ``""`` if no advice could be followed.

    Args:
        counts: As `count` gives them.
        who: Who answered, the subject of the sentences.

    Returns:
        str: What `who` did with the advice, and that this does not show whether the
            advice was right.

    Examples:
        ```{python}
        from babregen.decide.answers import said

        counts = {"followed": 2, "not_followed": 1, "undecided": 0, "second": 0,
                  "differ": 0}
        print(said(counts))
        ```
    """
    followed, not_followed = counts["followed"], counts["not_followed"]
    undecided, second, differ = counts["undecided"], counts["second"], counts["differ"]
    total = followed + not_followed + undecided
    if not total:
        return ""
    questions = "questions" if total > 1 else "question"
    parts = [f"followed the advice in {followed} of {total} {questions}"]
    if not_followed:
        parts.append(f"answered otherwise in {not_followed}")
    if undecided:
        parts.append(f"could not decide in {undecided}")
    listed = " and ".join(filter(None, [", ".join(parts[:-1]), parts[-1]]))
    lines = [f"{who} {listed}."]
    if second == 1:
        lines.append(
            f"{who} asked for a second answer once, and it "
            + ("differed." if differ else "did not differ.")
        )
    elif second:
        lines.append(
            f"{who} asked for a second answer {second} times, and "
            f"{differ or 'none'} differed."
        )
    lines.append("These counts do not show whether the advice was right.")
    return " ".join(lines)


def _value(value: object) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, list | tuple):
        return f"[{', '.join(_value(v) for v in value)}]"
    return str(value) if isinstance(value, int | float) else toml_string(str(value))


def _append(study: Path, table: str, block: Mapping[str, object]) -> None:
    path = study / FILE
    old = path.read_text(encoding="utf-8") if path.is_file() else "format = 1\n"
    lines = "".join(f"{key} = {_value(value)}\n" for key, value in block.items())
    path.write_text(f"{old}[[{table}]]\n{lines}", encoding="utf-8")
