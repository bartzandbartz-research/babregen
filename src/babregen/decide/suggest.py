# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""What a model suggests after a person answered a question, checked by code, and how an
accepted suggestion is written into the project.

Three verdicts ask for a repair. "Evaluation gap" asks for one test and the intent item that
it guards. "Record gap" and "Overstrict evaluation" ask for a new wording of the invariant of
one intent item, and the model that writes it never sees a function body. `make` checks each reply and asks once more with what
was wrong. This module sends nothing: the walk gives `make` a function that does.
"""

from __future__ import annotations

import ast
import difflib
import hashlib
import re
import textwrap
import tomllib
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

import babregen._git as _git  # noqa: PLR0402 - the check reads "from babregen import" as the root package
from babregen._tools import DEFAULT_TIMEOUT, ConfigurationError, read_toml
from babregen.checks import run_checks
from babregen.context import BEFORE, public_contract
from babregen.decide import advice, runs
from babregen.judge import base_inputs
from babregen.mutation import kills
from babregen.spec import RegenSpec, SpecError, load_spec, resolve_unit, toml_string

__all__ = [
    "GO",
    "apply",
    "kind",
    "make",
    "names_no_fact",
    "pending",
    "shown",
    "unscored",
]

GO = "after-account"
"""The id of the answer with which a person asks for suggestions after the account."""

_WORDS, _SENTENCES = 120, 5  # the most that a new invariant may have
_E_LINES, _E_CHARS = 6, 240  # of the error lines of one failed evaluation

# The two roles, worded as they were measured with the model before this was built.
_SYSTEM = {
    "evaluation": """\
You write one test for the developer of a Python package. A study found a gap in the
tests of one unit, and your test closes it. The developer decides whether to keep it.

A unit of the package is described by its records: purpose, intent items, decisions, and
the public contract, which is the signatures and docstrings. An intent item has a name
such as UPD-1 and states one invariant. Evaluations are the tests that check the unit.
They are printed with the records, as one file.

Below are the records of a unit, its module, one or more small changes of the module
that no evaluation noticed, and the reason of the developer, who judged that an
evaluation is missing. Write one test function that passes on the module as it is and
fails on the module with a change. If there are several changes, it should fail on as
many of them as one plain test can.

The test:
- is one function without arguments. Its name starts with `test_` and says in words what
  must hold. No evaluation in the file has this name.
- will stand at the end of the file of evaluations. It may use the names that this file
  imports or defines, and the public names of the unit, which the program imports for
  you. It has no import statement.
- calls the unit through its public names only, and uses no name that starts with an
  underscore.
- checks what the records state. Expect a value only if the records give it or you can
  work it out from a formula in the records. Compare floats with a tolerance.

Reply in this form and with nothing else:

intent: UPD-1
reason: One or two plain sentences for the developer: which call the test makes, and
what it expects.
```python
def test_...():
    ...
```

intent: the name of the one intent item whose invariant the test guards. If no intent
item promises this behaviour, write `intent: none`, say so in the reason, and leave the
code out.""",
    "sentence": """\
You propose a new wording for one sentence of the records of a Python package. The
developer decides whether to keep it.

A unit of the package is described by its records. An intent item has a name such as
UPD-1 and states one invariant: one or a few sentences that say what must hold. A model
writes the module of the unit again from the records alone. This is a rebuild. The
evaluations are the tests that check a rebuild.

Below are the records of one unit, the evaluations that failed on a rebuild, and the
reason of the developer, who judged that the records are at fault: they are silent,
unclear or wrong where the rebuild went wrong, or an evaluation demands what they do not
state. You do not see the module or the rebuild. Choose the one intent item whose
invariant should have told the rebuild what to do, and write this invariant anew so that
it answers the reason of the developer.

The new invariant:
- keeps what the old invariant states and what is still true. It changes or adds only
  what the reason asks for.
- is one to five plain English sentences, like the invariants in the records. A short
  expression in backticks is allowed where the old invariant has one. It has no list,
  no heading and no code block.
- states only what the records and the failed evaluations support. Invent no value and
  no formula.

Reply in this form and with nothing else:

intent: UPD-1
reason: One or two plain sentences for the developer: what the old invariant left open,
and what the new one says.
invariant: The new wording of the invariant.

intent: the name of the one intent item whose invariant you write anew. If no intent
item of the unit is at fault, write `intent: none`, say so in the reason, and leave the
invariant out.""",
}

_AGAIN = {
    "evaluation": "then a fenced block ```python with one test function",
    "sentence": "then `invariant:` with one to five plain English sentences and nothing "
    "after them",
}

_NONE = "no intent item promises this behaviour"
_DROPPED = ("leave", "another", "not applied")  # answers that drop a suggestion


# The verdicts that ask for a sentence, as the role for a sentence reads them.
_SENTENCE_FOR = {
    ("gate", "record-gap"): "The records do not state what matters here.",
    ("coding", "record-gap"): "The records are at fault, not the rebuild.",
    ("coding", "overstrict-evaluation"): "An evaluation demands what no record states.",
}


def kind(decision: Mapping[str, object]) -> str:
    """What the answer of a person asks a model for.

    Args:
        decision: The block of an answer (`babregen.decide.answers.read`).

    Returns:
        str: ``evaluation`` for an ``evaluation-gap``, ``sentence`` for a ``record-gap``
            of either place and for an ``overstrict-evaluation``, ``""`` for every other
            answer.

    Examples:
        ```{python}
        from babregen.decide.suggest import kind

        print(kind({"place": "gate", "answer": "evaluation-gap"}))
        ```
    """
    place, answer = decision.get("place"), str(decision.get("answer"))
    if (place, answer) == ("gate", "evaluation-gap"):
        return "evaluation"
    return "sentence" if (place, answer) in _SENTENCE_FOR else ""


def pending(
    decisions: Mapping[str, Mapping[str, object]],
    suggestions: Mapping[str, Mapping[str, object]],
) -> list[str]:
    """The answers for which a suggestion has to be written.

    Args:
        decisions: The answers by the id of the question.
        suggestions: The last suggestion for each question, by its id.

    Returns:
        list[str]: The ids of the questions, in the order of the answers, whose answer
            asks for a suggestion and has none, or whose suggestion the person asked to
            have written again. A gap whose changes are all noticed by a suggestion that
            waits or was accepted needs none; it comes back if that one is not accepted.

    Examples:
        ```{python}
        from babregen.decide.suggest import pending

        print(pending({}, {}))
        ```
    """

    def answered(block: Mapping) -> str:
        return str(decisions.get(str(block["id"]), {}).get("answer", ""))

    noticed = {
        (str(block["unit"]), str(name))
        for block in suggestions.values()
        if not block["problem"] and answered(block) not in _DROPPED
        for name in block["notices"]  # type: ignore[attr-defined]
    }
    made = []
    for ident, decision in decisions.items():
        if not (asks := kind(decision)):
            continue
        if block := suggestions.get(ident):
            if block["for"] != ident or answered(block) != "another":
                continue
        elif asks == "evaluation" and all(
            (str(decision["unit"]), str(name)) in noticed
            for name in decision["members"]  # type: ignore[attr-defined]
        ):
            continue
        made.append(ident)
    return made


def names_no_fact(spec: RegenSpec, unit: str, reason: str) -> bool:
    """Whether a reason names no value and no name from the code of a unit, so that a
    new sentence cannot be written from it.

    Args:
        spec: The records of the project.
        unit: The unit.
        reason: The reason of the person.

    Returns:
        bool: True if the reason holds no digit, no backtick and none of the names that
            the records and the contract of the unit write in backticks, and none of its
            public names.

    Examples:
        ```{python}
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import load_spec, make_sample_repo
        from babregen.decide.suggest import names_no_fact

        with TemporaryDirectory() as tmp:
            spec = load_spec(make_sample_repo(Path(tmp) / "demo"))
            print(names_no_fact(spec, "samplepkg.core.calc", "unclear"))
            print(names_no_fact(spec, "samplepkg.core.calc", "add 1 and 2 give 3"))
        ```
    """
    if re.search(r"[\d`]", reason):
        return False
    found = resolve_unit(spec, unit)
    known = found.source.read_text("utf-8") + public_contract(spec, found.name)
    codes = set(re.findall(r"`([A-Za-z_]\w*)[`(.]", known)) | set(found.public)
    return not codes & set(re.findall(r"\w+", reason))


def _evidence(text: str) -> dict[str, list[str]]:
    """The error lines of each failed evaluation in the output of pytest: only lines that
    pytest marks with ``E``, so no line of the rebuild and no line of a test."""
    out: dict[str, list[str]] = {}
    name = ""
    for line in text.splitlines():
        if head := re.match(r"^_{3,} (test_\w+)(\[.*\])? _{3,}$", line):
            name = head.group(1) if head.group(1) not in out else ""
            if name:
                out[name] = []
            continue
        if line.startswith("====") and "FAILURES" not in line:
            name = ""
        if name and line.startswith("E ") and len(out[name]) < _E_LINES:
            body = " ".join(line[1:].split())
            out[name].append(
                body if len(body) <= _E_CHARS else body[:_E_CHARS] + " ..."
            )
    return out


def _failed(item: Mapping[str, object], study: Path) -> str:
    """The evaluations that the run of a question failed, with their error lines."""
    run = runs.read_run(study / str(item["members"][0]))  # type: ignore[index]
    final = run.final
    errors: dict[str, list[str]] = {}
    counted = ""
    if final:
        printed = run.path / f"evaluations-{final.n}.txt"
        errors = _evidence(printed.read_text("utf-8")) if printed.is_file() else {}
        counted = (
            f"{final.evaluations_failed} of "
            f"{final.evaluations_failed + final.evaluations_passed} evaluations failed "
            "(a test with several cases counts once for each case). "
        )
    lines = []
    for name in sorted({str(n).split("::")[-1] for n in item["names"]}):  # type: ignore[attr-defined]
        lines += [f"- {name}", *(f"    {line}" for line in errors.get(name, []))]
    return (
        f"{counted}For each failed test, its name and the error lines:\n\n"
        + "\n".join(lines)
    )


def _request(
    spec: RegenSpec,
    item: Mapping[str, object],
    decision: Mapping[str, object],
    study: Path,
    said: str,
) -> tuple[str, str]:
    """The system and the user message of the request for one suggestion."""
    asks, reason = kind(decision), str(decision.get("reason", ""))
    system = _SYSTEM[asks]
    if asks == "evaluation":
        _, user = advice.request(item)
        return system, f"{user}\n## The reason of the developer\n\n{reason}\n"
    unit = spec.units[str(decision["unit"])]
    failed = (
        _failed(item, study)
        if decision["place"] == "coding"
        else "None: the developer found the gap at a change of the module that no "
        "evaluation noticed."
    )
    words = f"\nWhat the records should say: {said}" if said else ""
    user = (
        f"## The records of the unit `{unit.name}` (regen/units/{unit.source.name})\n\n"
        f"{unit.source.read_text('utf-8')}\n"
        "## The public contract of the unit (signatures and docstrings, no bodies)\n\n"
        f"```python\n{public_contract(spec, unit.name).rstrip()}\n```\n\n"
        f"## The evaluations that failed on the rebuild\n\n{failed}"
        "\n\n## The answer of the developer\n\n"
        f"{_SENTENCE_FOR[str(decision['place']), str(decision['answer'])]} "
        f"Reason: {reason}{words}\n"
    )
    return system, user


# --- the reply and its check ---------------------------------------------------------


def _read(reply: str, kind: str) -> tuple[str, str, str, str]:
    """The intent item, the reason and the new text of a reply, and what is wrong."""
    intents = re.findall(r"^intent:[ \t]*`?([\w-]+)`?[ \t]*$", reply, re.MULTILINE)
    until = "```" if kind == "evaluation" else "invariant:"
    found = re.search(
        rf"^reason:\s*(.+?)(?=^{until}|\Z)", reply, re.MULTILINE | re.DOTALL
    )
    reason = " ".join(found.group(1).split()) if found else ""
    if kind == "evaluation":
        code = re.findall(
            r"^```(?:python)?\n(.*?)^```", reply, re.MULTILINE | re.DOTALL
        )
        body = code[-1] if code else ""
    else:
        new = re.search(r"^invariant:\s*(.+)\Z", reply, re.MULTILINE | re.DOTALL)
        body = new.group(1).strip() if new else ""
        if len(body) > 1 and body[0] == body[-1] and body[0] in "\"'":
            body = body[1:-1].strip()
    if len(set(intents)) != 1:
        return "", reason, body, f"the reply names {len(intents)} intent items, not one"
    if intents[0] == "none":
        return "", reason, "", _NONE
    missing = "no code block with a test" if kind == "evaluation" else "no `invariant:`"
    return intents[0], reason, body, "" if body else f"the reply holds {missing}"


def _form(code: str, taken: set[str]) -> tuple[str, str]:
    """The name of the function of `code` and what is wrong with its form."""
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        return "", f"the code does not parse: {exc.msg}"
    if len(tree.body) != 1 or not isinstance(tree.body[0], ast.FunctionDef):
        return "", "the code block is not one function and nothing else"
    func = tree.body[0]
    if not func.name.startswith("test_"):
        return func.name, "the name of the function does not start with test_"
    if func.name in taken:
        return func.name, f"an evaluation has the name {func.name} already"
    bound = _bound_inside(func)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import | ast.ImportFrom):
            return func.name, "the test has an import statement"
        if isinstance(node, ast.Name) and node.id == "__import__":
            return func.name, "the test calls __import__"
        private = (
            node.attr
            if isinstance(node, ast.Attribute) and node.attr.startswith("_")
            else (
                node.id
                if isinstance(node, ast.Name)
                and node.id.startswith("_")
                and node.id not in bound
                else ""
            )
        )
        if private:
            return func.name, f"the test uses the private name {private}"
    if func.body[0].lineno == func.lineno:
        return func.name, "the body of the test must stand on lines of its own"
    return func.name, ""


def _bound_inside(func: ast.FunctionDef) -> set[str]:
    return {"_"} | {
        node.id if isinstance(node, ast.Name) else node.arg
        for node in ast.walk(func)
        if isinstance(node, ast.arg)
        or (isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store))
    }


def _with_import(code: str, unit: str, public: Sequence[str], tests: str) -> str:
    """`code` with an import, in its body, of the public names of the unit that it uses
    and that the file of the evaluations `tests` does not bind."""
    func = ast.parse(code).body[0]
    assert isinstance(func, ast.FunctionDef)
    bound: set[str] = set()
    for node in ast.parse(tests).body:
        if isinstance(node, ast.Import | ast.ImportFrom):
            bound |= {a.asname or a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.FunctionDef | ast.ClassDef):
            bound.add(node.name)
        elif isinstance(node, ast.Assign):
            bound |= {t.id for t in node.targets if isinstance(t, ast.Name)}
    used = {n.id for n in ast.walk(func) if isinstance(n, ast.Name)}
    need = sorted((used & set(public)) - bound - _bound_inside(func))
    if not need:
        return code
    at = func.body[1 if ast.get_docstring(func) and len(func.body) > 1 else 0]
    lines = code.split("\n")
    line = f"{' ' * at.col_offset}from {unit} import {', '.join(need)}"
    return "\n".join([*lines[: at.lineno - 1], line, *lines[at.lineno - 1 :]])


def _flat(text: str) -> str:
    return " ".join(text.split())


def _sentences(text: str) -> int:
    plain = re.sub(r"`[^`]*`", "X", _flat(text))
    return len([p for p in re.split(r"(?<=[.!?])\s+(?=[A-Z`X])", plain) if p.strip()])


def _wording(new: str, old: str, known: str) -> str:
    """What is wrong with the new invariant `new` in place of `old`; `known` is the text
    of the records and of the contract."""
    if "```" in new or '"""' in new or "'''" in new:
        return "the invariant holds a code block or a triple quote"
    if _flat(new) == _flat(old):
        return "the invariant is the old one, word for word"
    for line in new.splitlines():
        if re.match(r"\s*([-*+] |#|\d+[.)] |\|)", line):
            return "the invariant holds a list, a heading or a table"
        if re.match(
            r"\s*(def |class |import |from \w+ import |return |for .*:$|if .*:$|assert |>>> )",
            line,
        ):
            return "the invariant holds a line of code"
        if re.match(
            r"\s*(intent|reason|invariant|evaluations|decisions|scope)\s*[:=]", line
        ):
            return "the invariant holds a second field of the form or of the records"
    if "\n\n" in new.strip():
        return "the invariant has more than one paragraph"
    if not new.isascii():
        odd = sorted({c for c in new if not c.isascii()})
        return "the invariant holds characters that are not plain ASCII: " + " ".join(
            odd
        )
    if (count := _sentences(new)) > _SENTENCES:
        return f"the invariant has {count} sentences, more than {_SENTENCES}"
    if (count := len(new.split())) > _WORDS:
        return f"the invariant has {count} words, more than {_WORDS}"
    if not re.search(r"[.!?]$", _flat(new)):
        return "the invariant does not end as a sentence"
    known = _flat(known)
    for expression in re.findall(r"`([^`]*)`", new):
        if _flat(expression) not in known:
            return (
                f"the expression `{_flat(expression)}` stands in neither the records "
                "nor the contract"
            )
    return ""


def _accepted_runs(study: Path, unit: str) -> list[runs.Run]:
    """The rebuilds of `unit` that the study accepted."""
    stem = unit.split(".", 1)[-1]
    made = []
    for record in sorted(study.glob("*/run.toml")):
        data = read_toml(record)
        if (
            (data.get("unit"), data.get("accepted")) == (stem, True)
            and data.get("protocol") != "score"
            # written from the records as they were: not a rebuild of these records
            and data.get("inputs", {}).get("bundle") != BEFORE
        ):
            made.append(runs.read_run(record.parent))
    return made


def _error(output: str) -> str:
    """The error with which a test failed, on one line, without its file and line."""
    failed = runs.failing_evaluations(output)
    lines = list(failed[0].crash) if failed else output.splitlines()
    said = next((x for x in lines if x.startswith("E ")), lines[0] if lines else "")
    # pytest names a line of the changed copy, which is no line of the person's file
    return re.sub(r"^\S+\.py:\d+: ", "", _flat(said.removeprefix("E ")))[:120]


def _tried(
    spec: RegenSpec, decision: Mapping, study: Path, intent: str, code: str
) -> tuple[dict[str, object], str]:
    """Run the suggested test; what it did, and what is wrong with the suggestion."""
    unit = spec.units[decision["unit"]]
    file = unit.evaluations[0]
    taken = {
        node.name
        for path in unit.evaluations
        for node in ast.walk(ast.parse((spec.root / path).read_text("utf-8")))
        if isinstance(node, ast.FunctionDef)
    }
    if intent not in {i.id for i in unit.intent}:
        return {}, f"the unit has no intent item {intent}"
    name, problem = _form(code, taken)
    if problem:
        return {}, problem
    code = (
        _with_import(
            code, unit.name, unit.public, (spec.root / file).read_text("utf-8")
        ).rstrip()
        + "\n"
    )
    report = read_toml(study / "mutation" / f"{unit.name}.toml")
    alive = [str(m["id"]) for m in report.get("mutant", []) if not m.get("killed")]
    rebuilds = {
        run.path.name: path.read_text("utf-8")
        for run in _accepted_runs(study, unit.name)
        if run.final and (path := runs.candidate_file(run, run.final.n))
    }
    out = kills(
        spec,
        unit.name,
        alive,
        f"{file}::{name}",
        code=code,
        modules=rebuilds,
        timeout=DEFAULT_TIMEOUT,
    )
    if out["original"]:
        return {}, f"the test fails on the module as it is: {_error(out['original'])}"
    notices = [ident for ident in alive if out[ident]]
    if not set(notices) & set(decision["members"]):
        return {}, "the test notices none of the changes"
    found = {
        "file": file,
        "name": name,
        "text": code,
        "notices": notices,
        "how": [f"{ident}: {_error(out[ident])}" for ident in notices],
        "rebuilds": len(rebuilds),
        "fails": sum(bool(out[run]) for run in rebuilds),
    }
    return found, ""


def _reworded(
    spec: RegenSpec, decision: Mapping, intent: str, new: str
) -> tuple[dict[str, object], str]:
    """What the new sentence replaces, and what is wrong with it."""
    unit = spec.units[decision["unit"]]
    old = next((i.invariant for i in unit.intent if i.id == intent), None)
    if old is None:
        return {}, f"the unit has no intent item {intent}"
    known = unit.source.read_text("utf-8") + public_contract(spec, unit.name)
    if problem := _wording(new, old, known):
        return {}, problem
    file = unit.source.relative_to(spec.root).as_posix()
    return {"file": file, "text": _flat(new), "old": _flat(old)}, ""


Ask = Callable[[str, str, Sequence[str], int], tuple[str, str]]
"""Send one request: the system and the user message, the refused reply with the sentence
of the refusal if there was one, and the seed. It returns the reply and why no reply can be
used, ``""`` if it can."""


def make(
    spec: RegenSpec,
    item: Mapping[str, object],
    decision: Mapping[str, object],
    *,
    study: Path,
    said: str = "",
    n: int = 1,
    ask: Ask,
) -> dict[str, object]:
    """One suggestion for one answer, checked; a refused reply is asked once more.

    Args:
        spec: The records of the project.
        item: The question that was answered, as `babregen.decide.items` gives it.
        decision: The block of its answer, of which `kind` gives an evaluation or a
            sentence.
        study: The study directory.
        said: What the person says the records should say, if the reason names no fact.
        n: 1 for the first suggestion for this answer, 2 for another one.
        ask: What sends a request.

    Returns:
        dict[str, object]: The block ``[[suggestion]]`` without ``model`` and
            ``seconds``. ``problem`` is ``""`` for a suggestion that passed its check;
            otherwise ``text`` is empty.

    Raises:
        ConfigurationError: If a file of the study cannot be read.

    Examples:
        ```{python}
        from babregen.decide.suggest import make

        print(make.__name__)  # it asks a model about a finished study
        ```
    """
    asks = kind(decision)
    system, user = _request(spec, item, decision, study, said)
    follow: list[str] = []
    for seed in (2 * n - 1, 2 * n):
        reply, problem = ask(system, user, follow, seed)
        intent, reason, body, refused = _read(reply, asks)
        problem = problem or refused
        found: dict[str, object] = {}
        if not problem:
            found, problem = (
                _tried(spec, decision, study, intent, body)
                if asks == "evaluation"
                else _reworded(spec, decision, intent, body)
            )
        if not problem or problem == _NONE:
            break
        follow = [
            reply or "(no text)",
            (
                f"Your reply was refused: {problem}. Reply again in the form: one line "
                f"`intent:`, one line `reason:`, {_AGAIN[asks]}."
            ),
        ]
    ident = str(item["id"])
    block: dict[str, object] = {
        "id": f"suggest-{ident}" + (f"-{n}" if n > 1 else ""),
        "for": ident,
        "kind": asks,
        "unit": decision["unit"],
        "intent": intent,
        "n": n,
        "reason": reason,
        "file": "",
        "name": "",
        "text": "",
        "old": "",
        "notices": [],
        "how": [],
        "rebuilds": 0,
        "fails": 0,
        "problem": problem,
        "seed": seed,
    }
    return block | found


# --- what a person sees ----------------------------------------------------------------


def _piece(title: str, kind: str, text: str, wrap: int = 0) -> dict[str, object]:
    return {"title": title, "kind": kind, "text": text} | (
        {"wrap": wrap} if wrap else {}
    )


def shown(block: Mapping[str, object]) -> list[dict[str, object]]:
    """The evidence of the question about a suggestion.

    Args:
        block: A suggestion that passed its check.

    Returns:
        list[dict[str, object]]: For a test its text and what it did when it ran; for a
            sentence the old one and the new one, with ``[-removed-]`` and ``{+added+}``
            words.

    Examples:
        ```{python}
        from babregen.decide.suggest import shown

        block = {"kind": "sentence", "intent": "CAL-1", "old": "It adds two numbers.",
                 "text": "It adds two integers."}
        print(shown(block)[1]["text"])
        ```
    """
    old, new = str(block.get("old", "")), str(block["text"])
    if block["kind"] == "sentence":
        before, after = old.split(), new.split()
        struck, added = [], []
        for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(
            None, before, after, autojunk=False
        ).get_opcodes():
            gone, come = " ".join(before[i1:i2]), " ".join(after[j1:j2])
            if gone:
                struck.append(gone if tag == "equal" else f"[-{gone}-]")
            if come:
                added.append(come if tag == "equal" else f"{{+{come}+}}")
        title = f"The old sentence ({block['intent']})"
        return [
            _piece(title, "words", " ".join(struck), 40),
            _piece("The new sentence", "words", " ".join(added), 40),
        ]
    rebuilds, fails = int(block["rebuilds"]), int(block["fails"])  # type: ignore[call-overload]
    gave: dict[str, list[str]] = {}  # the changes that gave one error stand in one line
    for how in block["how"]:  # type: ignore[attr-defined]
        change, _, error = str(how).partition(": ")
        gave.setdefault(error, []).append(change)
    lines = [
        "It passes on your module; I ran it twice.",
        f"It has {len(new.rstrip().splitlines())} lines.",
        (
            "It notices these changes of the code, which your tests did not notice, "
            "each with the error that the change gave:"
        ),
        *(f"  {', '.join(changes)}: {error}" for error, changes in gave.items()),
    ]
    if rebuilds:
        lines.append(
            f"It passes on {rebuilds - fails} of {rebuilds} accepted rebuilds."
            + (
                " A rebuild that it fails on would not be accepted with this test."
                if fails
                else ""
            )
        )
    return [
        _piece(f"The new test ({block['file']})", "code", new.rstrip()),
        _piece("What I tried", "text", "\n".join(lines), 6),
    ]


# --- writing an accepted suggestion ----------------------------------------------------

_HEADER = re.compile(r"^\[\[?[A-Za-z_][\w.-]*\]\]?[ \t]*$", re.MULTILINE)


def _edited(text: str, intent: str, change: Callable[[str], str]) -> str:
    """The record `text` with the block of the intent item `intent` changed."""
    starts = [m.start() for m in _HEADER.finditer(text)]
    for start, end in zip(starts, [*starts[1:], len(text)], strict=True):
        block = text[start:end]
        item = tomllib.loads(block) if block.startswith("[[intent]]") else None
        if item and item["intent"][0].get("id") == intent:
            return text[:start] + change(block) + text[end:]
    raise ValueError(f"the record has no block of the intent item {intent}")


def _listed(block: str, name: str) -> str:
    """The block of an intent item that names the evaluation `name` too."""
    found = re.search(r"^evaluations[ \t]*=[ \t]*\[", block, re.MULTILINE)
    if not found:
        body = block.rstrip()
        return f"{body}\nevaluations = [{toml_string(name)}]{block[len(body) :]}"
    close = block.index("]", found.end())
    inner = block[found.end() : close]
    kept = inner.rstrip().rstrip(",")
    if "\n" in inner:
        inner = f"{kept},\n  {toml_string(name)},\n"
    else:
        inner = f"{kept}, {toml_string(name)}" if kept.strip() else toml_string(name)
    return block[: found.end()] + inner + block[close:]


def _said(block: str, new: str) -> str:
    """The block of an intent item with the invariant `new`."""
    found = re.search(r"^invariant[ \t]*=[ \t]*(\"\"\"|'''|\"|')", block, re.MULTILINE)
    if not found:
        raise ValueError("the intent item has no invariant in the file")
    quote = found.group(1)
    end = block.index(quote, found.end()) + len(quote)
    filled = textwrap.fill(new, 90, break_long_words=False, break_on_hyphens=False)
    filled = filled.replace("\\", "\\\\")
    return f'{block[: found.start()]}invariant = """\n{filled}"""{block[end:]}'


def _changes(spec: RegenSpec, block: Mapping[str, object]) -> dict[str, str]:
    """The new text of each file that an accepted suggestion changes."""
    unit = spec.units[str(block["unit"])]
    record = unit.source.relative_to(spec.root).as_posix()
    text, intent = unit.source.read_text("utf-8"), str(block["intent"])
    if block["kind"] == "sentence":
        new = str(block["text"])
        return {record: _edited(text, intent, lambda b: _said(b, new))}
    file, name = str(block["file"]), str(block["name"])
    tests = (spec.root / file).read_text("utf-8").rstrip("\n")
    return {
        file: f"{tests}\n\n\n{str(block['text']).rstrip()}\n",
        record: _edited(text, intent, lambda b: _listed(b, name)),
    }


def apply(spec: RegenSpec, block: Mapping[str, object]) -> tuple[list[str], str]:
    """Write an accepted suggestion into the project, if ``babregen check`` allows it.

    The check may give no finding that it did not give before, apart from ``PROV08`` for
    the changed unit: a changed record has another bundle than the archived runs judged.
    The files are put back if it does.

    Args:
        spec: The records of the project, read from its files as they are.
        block: The suggestion.

    Returns:
        tuple[list[str], str]: The changed files and ``""``, or no file and why nothing
            was changed.

    Raises:
        ConfigurationError: If git fails, or a file that would be changed holds changes
            that are not committed.

    Examples:
        ```{python}
        from babregen.decide.suggest import apply

        print(apply.__name__)  # it writes into a finished study
        ```
    """
    root, unit = spec.root, str(block["unit"])
    try:
        changes = _changes(spec, block)
    except ValueError as exc:
        return [], str(exc)
    if dirty := [f for f in changes if not _git.is_committed_clean(root, f)]:
        raise ConfigurationError(
            f"{' and '.join(dirty)} holds changes that are not committed; commit them "
            "or set them aside with git stash"
        )
    before = {(f.id, f.path, f.message) for f in run_checks(spec)}
    old = {f: (root / f).read_bytes() for f in changes}
    for file, text in changes.items():
        (root / file).write_text(text, encoding="utf-8")
    try:
        new = [
            f"{f.id} {f.message}"
            for f in run_checks(load_spec(root))
            if (f.id, f.path, f.message) not in before
            and not (f.id == "PROV08" and f.message.startswith(f"{unit}:"))
        ]
    except SpecError as exc:
        new = [str(exc)]
    if new:
        for file, data in old.items():
            (root / file).write_bytes(data)
        return [], f"babregen check then reports: {new[0]}"
    return list(changes), ""


# --- the accepted rebuilds against the new evaluations ---------------------------------


def unscored(
    spec: RegenSpec,
    study: Path,
    decisions: Mapping[str, Mapping[str, object]],
    suggestions: Mapping[str, Mapping[str, object]],
) -> list[tuple[str, str, runs.Run]]:
    """The accepted rebuilds that are not scored against the accepted evaluations.

    Args:
        spec: The records of the project.
        study: The study directory.
        decisions: The answers of the study.
        suggestions: The suggestions of the study, as `pending` takes them.

    Returns:
        list[tuple[str, str, babregen.decide.runs.Run]]: The unit, the bundle and the run
            of each rebuild of a unit that got an accepted evaluation, without those that ``recheck/`` judged against the unit as it is
            committed now.

    Raises:
        ConfigurationError: If a run directory cannot be read or git fails.

    Examples:
        ```{python}
        from pathlib import Path

        from babregen.decide.suggest import unscored

        print(unscored(None, Path("no-study"), {}, {}))
        ```
    """
    units = {
        str(block["unit"])
        for block in suggestions.values()
        if block["kind"] == "evaluation"
        and decisions.get(str(block["id"]), {}).get("answer") == "accept"
    }
    made = []
    for unit in sorted(units):
        for run in _accepted_runs(study, unit):
            inputs = read_toml(run.path / "run.toml").get("inputs", {})
            bundle = str(inputs.get("bundle", "full"))
            record = study / "recheck" / run.path.name / "run.toml"
            if record.is_file():
                now = base_inputs(spec.root, "HEAD", unit, bundle).bundle
                judged = read_toml(record)["inputs"]["bundle_sha256"]
                if judged == hashlib.sha256(now.encode()).hexdigest():
                    continue
            made.append((unit, bundle, run))
    return made
