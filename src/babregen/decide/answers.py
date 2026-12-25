# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The only reader and writer of ``decisions.toml``, the answers of a study.

The file lies directly below the study directory. It holds a ``[[decision]]`` block for
each answer of a person and, once a model advises, an ``[[advice]]`` block for each advice.
Blocks are only appended, so that what stands in the file stays as it was written.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from babregen._tools import read_toml
from babregen.decide.words import ONE_BY_ONE
from babregen.spec import toml_string

__all__ = ["FILE", "Answers", "add_decision", "read"]

FILE = "decisions.toml"
"""The name of the file of the answers, directly below the study directory."""


@dataclass(frozen=True)
class Answers:
    """What ``decisions.toml`` of a study holds.

    Attributes:
        decisions (Mapping[str, Mapping[str, object]]): The answers of a person by the id
            of the question, in the order of the file.
        advice (Mapping[str, Mapping[str, object]]): The first advice (``n = 1``) by the
            id of the question.

    Examples:
        ```{python}
        from babregen.decide.answers import Answers

        print(Answers({}, {}).decisions)
        ```
    """

    decisions: Mapping[str, Mapping[str, object]]
    advice: Mapping[str, Mapping[str, object]]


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
    return Answers(
        {str(b.get("id")): b for b in data.get("decision", [])},
        {str(b.get("id")): b for b in data.get("advice", []) if b.get("n") == 1},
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
            add_decision(Path(tmp), item, "gap", "no test adds",
                         decided_by="me", decided_at="2026-12-26T10:00:00Z")
            print(read(Path(tmp)).decisions["gate-calc-6"]["answer"])
        ```
    """
    block: dict[str, object] = {
        key: item[key] for key in ("id", "place", "unit", "names", "members")
    }
    block |= {"answer": answer, "reason": " ".join(reason.split())}
    proposed = read(study).advice.get(str(item["id"]), {}).get("answer")
    if proposed and answer not in ("unknown", ONE_BY_ONE):
        block["followed"] = answer == proposed
    block |= {"decided_by": decided_by, "decided_at": decided_at}
    _append(study, "decision", block)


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
