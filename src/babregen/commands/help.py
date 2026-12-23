# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""``babregen help [TOPIC [KIND]] [-o FILE]``: explain a check, show an example or a schema.

``help ID`` explains a check ID, ``help example KIND`` prints one complete record of a
kind, and ``help schema KIND`` prints its JSON Schema. Without a topic the command lists
what it can show. It needs no ``regen/`` tree.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from babregen._tools import CONTEXT_LENGTH, ConfigurationError
from babregen.commands import add_command, position
from babregen.commands._output import write_file
from babregen.explain import EXAMPLES, TEMPLATES, example_text, explain_text
from babregen.schema import schema_text
from babregen.spec import FIELDS

__all__ = ["register"]

_PROFILE = f"""\
# regen/models.toml: the model profiles of the project. One table for each profile.
# `babregen run UNIT --profile small` takes the options of the run from it. With one
# profile in the file, `--profile` may be left out. An option on the command line takes
# precedence over the profile.

[small]
model = "qwen3-coder-30b"  # the identifier that the model server lists
model_sha256 = "0000000000000000000000000000000000000000000000000000000000000000"
context_length = {CONTEXT_LENGTH}     # the context length the server loaded the model with
protocol = "study-protocol"  # the id of an active decision record in regen/decisions/

# Optional. What is left out has the default of the option of `babregen run`.
template = "chatml"        # chatml, mistral or qwen4
reasoning = "off"          # off, on or none
temperature = 0.7
top_p = 0.8
top_k = 20
score_timeout = 600.0      # seconds that one scoring call may take
endpoint = "http://127.0.0.1:1234"
"""


def _kind(args: argparse.Namespace, kinds: list[str]) -> str:
    """The kind after ``example`` or ``schema``, or an error that lists the kinds."""
    listed = ", ".join(kinds)
    if len(args.topic) != 2:
        raise ConfigurationError(
            f"babregen help {args.topic[0]} KIND: the kinds are: {listed}"
        )
    if args.topic[1] not in kinds:
        raise ConfigurationError(
            f"no {args.topic[0]} of {args.topic[1]!r}; the kinds are: {listed}"
        )
    return args.topic[1]


def _run(args: argparse.Namespace, spec: object) -> int:
    examples = sorted([*EXAMPLES, *TEMPLATES, "profile"])
    schemas = sorted(FIELDS)
    if not args.topic:
        print("babregen help ID            explain a check ID, for example EVAL03")
        print("babregen help example KIND  one complete, valid, commented record:")
        print("                            " + ", ".join(examples))
        print("babregen help schema KIND   the JSON Schema of a record kind:")
        print("                            " + ", ".join(schemas))
        print("babregen next               what to do next in this project")
        return 0
    if args.topic[0] == "example":
        kind = _kind(args, examples)
        text = _PROFILE if kind == "profile" else example_text(kind)
    elif args.topic[0] == "schema":
        text = schema_text(_kind(args, schemas))
    elif len(args.topic) == 1:
        text = explain_text(args.topic[0])
    else:
        raise ConfigurationError(
            "babregen help takes a check ID, example KIND or schema KIND"
        )
    if args.output:
        write_file(args.output, text)
        print(f"wrote {args.output}")
    else:
        print(text, end="")
    return 0


@position(11)
def register(sub: argparse._SubParsersAction) -> None:
    """Add the ``help`` command; it needs no ``regen/`` tree."""
    command = add_command(
        sub,
        "help",
        _run,
        needs_spec=False,
        help="explain a check ID, or print an example or the JSON Schema of a record kind",
    )
    command.add_argument(
        "topic",
        nargs="*",
        metavar="TOPIC",
        help="a check ID such as EVAL03 (any case), or example KIND, or schema KIND; "
        "nothing lists the topics",
    )
    command.add_argument(
        "-o",
        "--output",
        type=Path,
        default=None,
        metavar="FILE",
        help="write to FILE instead of stdout",
    )
