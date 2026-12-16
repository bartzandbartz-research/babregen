# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Commands that live in a module of their own.

A module of this package that defines ``register(sub)`` adds one command to the command
line: ``register`` calls `add_command` with the name, the handler and the arguments of
the parser. `registrars` finds the modules, so adding a command adds a file and changes
neither ``cli.py`` nor a list. The order of the commands in ``--help`` is deliberate: a
``register`` function carries its place as ``register.position`` (a number), and `order`
sorts by it, then by module name.
"""

from __future__ import annotations

import argparse
import importlib
import pkgutil
from collections.abc import Callable, Iterable

from babregen.spec import RegenSpec

__all__ = ["Handler", "Registrar", "add_command", "order", "position", "registrars"]

Handler = (
    Callable[[argparse.Namespace, RegenSpec], int]
    | Callable[[argparse.Namespace, "RegenSpec | None"], int]
)
"""A command: it gets the parsed arguments and the loaded records (None for a command
that needs no regen/ tree) and returns the exit code."""

Registrar = Callable[["argparse._SubParsersAction[argparse.ArgumentParser]"], None]
"""A function that adds one command to the sub-parsers."""


def add_command(
    sub: argparse._SubParsersAction[argparse.ArgumentParser],
    name: str,
    handler: Handler,
    *,
    needs_spec: bool = True,
    help: str | None = None,
    description: str | None = None,
) -> argparse.ArgumentParser:
    """Add one command to the sub-parsers and return its parser.

    Args:
        sub: The object that ``ArgumentParser.add_subparsers`` returned.
        name: The command name.
        handler: What runs the command; it gets the arguments and the records.
        needs_spec: Whether the records of ``regen/`` must be loaded first. A command
            that sets this to False runs without a ``regen/`` tree, and its handler
            gets None for the records.
        help: The one-line help of the command in ``--help``.
        description: The description in the help of the command itself.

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
    command = sub.add_parser(name, help=help, description=description)
    command.set_defaults(handler=handler, needs_spec=needs_spec)
    return command


def position(place: int) -> Callable[[Registrar], Registrar]:
    """Decorator that gives a ``register`` function its place in the order of ``--help``.

    Examples:
        ```{python}
        from babregen.commands import position

        @position(3)
        def register(sub): ...

        print(register.position)
        ```
    """

    def mark(register: Registrar) -> Registrar:
        # a function declares no attribute, and `order` reads it back with getattr
        setattr(register, "position", place)  # noqa: B010
        return register

    return mark


def order(registers: Iterable[Registrar]) -> list[Registrar]:
    """The `registers` in the order of their ``position`` (then of their module and name).

    A function without a ``position`` comes after every function that has one.

    Examples:
        ```{python}
        from babregen.commands import order

        def first(sub): ...
        def second(sub): ...
        second.position = 1
        print([f.__name__ for f in order([first, second])])
        ```
    """
    return sorted(
        registers,
        key=lambda r: (
            getattr(r, "position", 10**6),
            r.__module__,
            getattr(r, "__name__", ""),
        ),
    )


def registrars() -> list[Registrar]:
    """The ``register`` function of every module of this package that has one.

    Returns:
        list[Registrar]: In the order of `order`.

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
    return order(found)
