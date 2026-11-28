# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Commands that live in a module of their own.

A module of this package that defines ``register(sub)`` adds one command to the command
line: ``register`` calls `add_command` with the name, the handler and the arguments of
the parser. `registrars` finds the modules, so adding a command adds a file and changes
neither ``cli.py`` nor a list.
"""

from __future__ import annotations

import argparse
import importlib
import pkgutil
from collections.abc import Callable

from babregen.spec import RegenSpec

__all__ = ["Handler", "Registrar", "add_command", "registrars"]

Handler = Callable[[argparse.Namespace, "RegenSpec | None"], int]
"""A command: it gets the parsed arguments and the loaded records (None for a command
that needs no regen/ tree) and returns the exit code."""

Registrar = Callable[["argparse._SubParsersAction"], None]
"""A function that adds one command to the sub-parsers."""


def add_command(
    sub: argparse._SubParsersAction,
    name: str,
    handler: Handler,
    *,
    needs_spec: bool = True,
    **kwargs: object,
) -> argparse.ArgumentParser:
    """Add one command to the sub-parsers and return its parser.

    Args:
        sub: The object that ``ArgumentParser.add_subparsers`` returned.
        name: The command name.
        handler: What runs the command; it gets the arguments and the records.
        needs_spec: Whether the records of ``regen/`` must be loaded first. A command
            that sets this to False runs without a ``regen/`` tree, and its handler
            gets None for the records.
        **kwargs: Passed to ``add_parser`` (``help``, ``description``).

    Returns:
        argparse.ArgumentParser: The parser of the command, to add its arguments to.

    Examples:
        ```{python}
        import argparse

        from babregen.commands import add_command

        parser = argparse.ArgumentParser()
        sub = parser.add_subparsers(dest="command")
        add_command(sub, "hello", lambda args, spec: 0, needs_spec=False, help="say hello")
        args = parser.parse_args(["hello"])
        print(args.command, args.needs_spec)
        ```
    """
    command = sub.add_parser(name, **kwargs)  # type: ignore[arg-type]
    command.set_defaults(handler=handler, needs_spec=needs_spec)
    return command


def registrars() -> list[Registrar]:
    """The ``register`` function of every module of this package that has one.

    Returns:
        list[Registrar]: In the order of the module names.

    Examples:
        ```{python}
        from babregen.commands import registrars

        print(len(registrars()) >= 1)
        ```
    """
    found = []
    for info in sorted(pkgutil.iter_modules(__path__), key=lambda i: i.name):
        if info.name.startswith("_"):
            continue
        module = importlib.import_module(f"{__name__}.{info.name}")
        register = getattr(module, "register", None)
        if register is not None:
            found.append(register)
    return found
