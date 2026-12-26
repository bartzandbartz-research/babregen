# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""What a model is asked before a person is, and how its reply is read.

`request` builds the two messages of one request for a question of a study
(`babregen.decide.items`), and `read` checks the reply. There are two roles, one for each
place: the changes that no evaluation noticed (``gate``) and a failed rebuild
(``coding``). This module sends nothing: the walk does, with
`babregen.drivers.chat.Session`, so that a program can read `babregen.decide` and still
cannot call a model.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass, field

from babregen.decide import words
from babregen.decide.place import numbered, split_lines

__all__ = ["Advice", "read", "request"]

_MOST = 6  # the lines that a range may name

_COMMON = """\
You advise a developer who must judge one finding of a study on a Python package. The
developer decides. You give one piece of advice and the lines that support it.

A unit of the package is described by its records: purpose, intent items, decisions, and
the public contract, which is the signatures and docstrings. Evaluations are the tests
that check the unit. They are printed with the records but are not records themselves. The
line `evaluations:` of an intent item only lists the names of tests and states nothing itself."""

_ROLES = {
    "gate": """\
Below are the records of a unit, its module, and one or more small changes of the module
that no evaluation noticed. Decide what they are:

- evaluation-gap: Evaluation gap, a test is missing. Some call through a public name gives
  another result, or another type of error, than the original, and the records demand the
  behaviour that the change alters.
- record-gap: Record gap, the specification is missing. The change alters something that the
  records do not state, so no evaluation could be owed yet.
- harmless: Harmless change. No call through a public name can tell the original and the
  changed module apart, or they differ only in a detail that nobody needs fixed, such as
  the wording of a message.

Before you choose harmless, look for a call that tells the original and the changed module
apart. If the changes are not all of one kind, answer for most of them and name the others
in the reason.""",
    "coding": """\
Below are the records that a model was given, the original module, which it did not see,
the module that it wrote (the rebuild), and the evaluations that the rebuild fails. Decide
why it fails:

- record-gap: Record gap. The records are silent or unclear, or a careful reader could have
  understood them as the rebuild does.
- model-gap: Model gap. The records say it, and the rebuild does not do it.
- overstrict-evaluation: Overstrict evaluation. An evaluation demands something that no
  record states.

First find the difference that makes the evaluations fail. Ignore names, layout and order.""",
}

_REPLY = """\
Reply with one JSON object and nothing else:
{{"answer": "...", "reason": "...", "module": [12, 14], {key}"records": [31, 33]}}

answer: one of the words above.
reason: one to three plain sentences for a developer who has not read the code. Say what
is different and which record speaks about it.
module: two numbers, the first and the last line of the one passage of the {shown}
that shows it best. A passage has at most 6 lines.
{original}records: the one passage of the records that speaks about it, also two numbers and at
most 6 lines. Leave it out if none does.
Use the line numbers that are printed in front of the lines."""

# A gate has no rebuild, so its reply has no passage of an original.
_FORMS = {
    "gate": _REPLY.format(key="", shown="module", original=""),
    "coding": _REPLY.format(
        key='"original": [20, 22], ',
        shown="rebuild",
        original="original: the same passage in the original module.\n",
    ),
}


@dataclass(frozen=True)
class Advice:
    """The reply of a model to one question, checked.

    Attributes:
        answer (str): A word of the place, or ``""`` if the reply cannot be used.
        reason (str): Why, on one line.
        ranges (Mapping[str, tuple[int, int]]): The first and last line that the reply
            names in the module, the original module and the records, under ``module``,
            ``original`` and ``records``, at most six lines each; lines that are not in the
            file are not there.
        problem (str): Why the reply cannot be used; ``""`` if it can.

    Examples:
        ```{python}
        from babregen.decide.advice import Advice

        print(Advice("evaluation-gap", "no test calls it with zero").answer)
        ```
    """

    answer: str = ""
    reason: str = ""
    ranges: Mapping[str, tuple[int, int]] = field(default_factory=dict)
    problem: str = ""


def _text(source: str) -> str:
    lines = split_lines(source)
    return numbered(lines, (), 1, len(lines))


def request(item: Mapping[str, object]) -> tuple[str, str]:
    """The system and the user message of the request for one question.

    Args:
        item: The question, as `babregen.decide.items` gives it, with its ``material``.

    Returns:
        tuple[str, str]: The system message (the common text, the role and the form of
            the reply) and the user message (the records, the modules and the changes or
            the failed evaluations, every line with its number).

    Examples:
        ```{python}
        from babregen.decide.advice import request

        material = {"records": "## Intent\\n", "module": ("calc.py", "X = 1\\n"),
                    "changes": [{"id": "M001", "diff": "-X = 1\\n+X = 2"}]}
        system, user = request({"place": "gate", "material": material})
        print(user)
        ```
    """
    place = str(item["place"])
    material: dict = item["material"]  # type: ignore[assignment]
    system = "\n\n".join((_COMMON, _ROLES[place], _FORMS[place]))
    parts = [f"## The records\n\n{_text(material['records'])}"]
    if place == "gate":
        name, source = material["module"]
        parts.append(f"## The module ({name})\n\n{_text(source)}")
        changes = [
            f"### {c['id']}\n\n{c['diff'].rstrip()}" for c in material["changes"]
        ]
        parts.append("## The changes\n\n" + "\n\n".join(changes))
    else:
        name, source = material["original"]
        parts.append(f"## The original module ({name})\n\n{_text(source)}")
        rebuilt = material["module"]
        parts.append(
            f"## The rebuild ({rebuilt[0]})\n\n{_text(rebuilt[1])}"
            if rebuilt
            else "## The rebuild\n\nThe model wrote no module."
        )
        failed = [
            "\n".join([node, *(f"    {line}" for line in crash)])
            for node, crash in material["failed"]
        ]
        parts.append(
            "## The evaluations that the rebuild fails\n\n" + "\n".join(failed)
        )
    return system, "\n\n".join(parts) + "\n"


def _range(found: object, source: str) -> tuple[int, int] | None:
    """The passage that the line numbers `found` name in `source`, cut after 6 lines."""
    if not (isinstance(found, list) and found and all(type(n) is int for n in found)):
        return None
    first, last = found[0], max(found)
    if not 1 <= first <= last <= len(split_lines(source)):
        return None
    return first, min(last, first + _MOST - 1)


def read(reply: str, item: Mapping[str, object]) -> Advice:
    """The advice that the text `reply` of a model holds.

    Args:
        reply: The text of the model.
        item: The question that was asked.

    Returns:
        Advice: With `problem` and no answer if the text from the first ``{`` to the last
            ``}`` is no JSON object, ``answer`` is no word of the place or ``reason`` is
            no text. Lines that are not in their file are left out, a longer passage
            is cut after six lines, and the advice stays.

    Examples:
        ```{python}
        from babregen.decide.advice import read

        item = {"place": "gate", "material": {"records": "r", "module": ("m.py", "x = 1")}}
        print(read('{"answer": "evaluation-gap", "reason": "no test", "module": [1, 9]}', item))
        print(read("I think it is a gap.", item).problem)
        ```
    """
    start, end = reply.find("{"), reply.rfind("}")
    try:
        data = json.loads(reply[start : end + 1]) if 0 <= start < end else None
    except ValueError:
        data = None
    if not isinstance(data, dict):
        return Advice(problem="the reply holds no JSON object")
    place = str(item["place"])
    terms = words.VERDICTS if place == "gate" else words.CATEGORIES
    answer, reason = data.get("answer"), data.get("reason")
    if answer not in words.names(terms):
        return Advice(
            problem=f"the answer is not one of {', '.join(words.names(terms))}"
        )
    if not (isinstance(reason, str) and reason.strip()):
        return Advice(problem="the reply gives no reason")
    material: dict = item["material"]  # type: ignore[assignment]
    texts = {"records": material["records"]}
    texts |= {
        key: material[key][1] for key in ("module", "original") if material.get(key)
    }
    ranges = {
        key: found
        for key, source in texts.items()
        if (found := _range(data.get(key), source))
    }
    return Advice(str(answer), " ".join(reason.split()), ranges)
