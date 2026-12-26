# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of the unit babregen.context (regen/units/context.toml).

They bind to the public contract of the unit only (`build_context`, `public_contract`)
and build every repository with `babregen.make_sample_repo`: the bundle carries no
body text of the unit's module, its bytes are pinned, its sections come in a fixed
order, it copies the evaluation files and nothing else from the tree, and an unknown
unit yields no bundle.
"""

from __future__ import annotations

import ast
import dataclasses
import hashlib
import re
from pathlib import Path

import pytest

from babregen import load_spec, make_sample_repo
from babregen.context import (
    BEFORE,
    BUNDLES,
    build_context,
    bundle_parts,
    bundle_section,
    dependency_stubs,
    public_contract,
)
from babregen.spec import SpecError

pytestmark = pytest.mark.regen

UNIT = "samplepkg.core.calc"
RECORD = "regen/units/core.calc.toml"
FENCE = "`" * 3

# The bundle of the unmodified sample repository, byte for byte. Archived runs record
# the SHA-256 of their bundle, so this text and its hash are a stability contract.
SAMPLE_BUNDLE = "\n".join(
    [
        "# Regeneration bundle: samplepkg.core.calc",
        "",
        (
            "Write `src/samplepkg/core/calc.py` from scratch. You do not get the "
            "current implementation. Keep every public name and signature of the "
            "contract below, satisfy every intent item, and import nothing outside "
            "`depends_on`."
        ),
        "",
        "## Purpose",
        "",
        "Adds numbers.",
        "",
        "Pace: fast (evals).",
        "",
        "## Architecture (compilation target)",
        "",
        "- `allowed`, what `core` may import: nothing inside the package",
        "- `depends_on`, what this unit may import: nothing inside the package",
        "- convention: be nice",
        "- open choice: helper names",
        "",
        "## Intent",
        "",
        "### C-1",
        "",
        "- scope: add",
        "- invariant: add(a, b) == a + b",
        "- reason: arithmetic",
        "- evaluations: test_add",
        "- decisions: why-add",
        "",
        "## Provenance",
        "",
        "### why-add: Addition is needed",
        "",
        "- status: active, date 2026-01-01, approved by tester",
        "- driver: a user asked",
        "- decision: provide add",
        "- evidence: file:src/samplepkg/core/calc.py",
        "- assumes: integers only",
        "",
        "## Public contract (signatures and docstrings, no bodies)",
        "",
        f"{FENCE}python",
        '"""Calculator."""',
        "",
        "",
        "def add(a: int, b: int) -> int:",
        '    """Add two numbers."""',
        "    ...",
        FENCE,
        "",
        "## Durable evaluations",
        "",
        "`tests/test_regen_eval_calc.py`",
        "",
        f"{FENCE}python",
        "import pytest",
        "",
        "from samplepkg.core.calc import add",
        "",
        "pytestmark = pytest.mark.regen",
        "",
        "",
        "def test_add():",
        "    assert add(2, 3) == 5",
        FENCE,
        "",
        "## Consumers (must keep working)",
        "",
        "- `src/samplepkg/app/main.py` (code): sums values with add",
        "- `docs/guide.qmd` (doc): teaches add",
    ]
)
SAMPLE_BUNDLE += "\n"
SAMPLE_SHA256 = "c68b8e7ce02639f27c0ff28787d778a14bf2cec0eb92cf167f9b9ebefaacec0c"

# A module with a body in every place a body can hide. Every string that must stay
# out of the bundle contains SECRET.
RICH_MODULE = '''"""Calculator.

Adds numbers.
"""

import functools

_TABLE = "SECRET-CONSTANT"


@functools.cache
def add(a: int, b: int = 0, *, scale: float = 1.0) -> int:
    """Add two numbers.

    Args:
        a: First.
        b: Second.
    """

    def inner():
        return "SECRET-NESTED"

    return a + b + len("SECRET-BODY")


async def fetch(n: int) -> int:
    """Fetch."""
    return n + len("SECRET-ASYNC")


class Counter:
    """Counts."""

    start: int = 0
    step = 1
    print("SECRET-CLASS-STATEMENT")

    class Meta:
        tag = "SECRET-NESTED-CLASS"

    if True:
        flag = "SECRET-CLASS-IF"

    def __init__(self, n: int = 0) -> None:
        self.n = n or len("SECRET-INIT")

    def __len__(self) -> int:
        return len("SECRET-DUNDER")

    def bump(self) -> int:
        """Bump."""
        self.n += len("SECRET-METHOD")
        return self.n

    def _private(self) -> str:
        """SECRET-PRIVATE-DOC"""
        return "SECRET-PRIVATE"

    "SECRET-LATE-STRING"


class Empty:
    def _only_private(self):
        return "SECRET-EMPTY"


def _helper() -> str:
    """SECRET-HELPER-DOC"""
    return "SECRET-HELPER"


if True:

    def late() -> str:
        return "SECRET-TOP-IF"
'''
RICH_CONTRACT = '''"""Calculator.

Adds numbers.
"""


@functools.cache
def add(a: int, b: int=0, *, scale: float=1.0) -> int:
    """Add two numbers.

    Args:
        a: First.
        b: Second.
    """
    ...


async def fetch(n: int) -> int:
    """Fetch."""
    ...


class Counter:
    """Counts."""
    start: int = ...
    step = ...

    def __init__(self, n: int=0) -> None:
        ...

    def __len__(self) -> int:
        ...

    def bump(self) -> int:
        """Bump."""
        ...


class Empty:
    ...
'''


@pytest.fixture
def root(tmp_path: Path) -> Path:
    return make_sample_repo(tmp_path / "repo")


def put(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def swap(root: Path, rel: str, old: str, new: str) -> None:
    path = root / rel
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new), encoding="utf-8")


def rich(root: Path) -> None:
    put(root, "src/samplepkg/core/calc.py", RICH_MODULE)
    swap(
        root,
        RECORD,
        'public = ["add"]',
        'public = ["add", "fetch", "Counter", "Empty"]',
    )


def test_no_body_text_of_the_module_reaches_the_bundle(root: Path):
    """CTX-1: only the module docstring and the public signatures and docstrings."""
    rich(root)
    spec = load_spec(root)
    contract = public_contract(spec, UNIT)
    bundle = build_context(spec, UNIT)
    assert "SECRET" not in contract
    assert "SECRET" not in bundle
    assert contract in bundle
    for kept in (
        '"""Calculator.',
        "def add(a: int, b: int=0, *, scale: float=1.0) -> int:",
        "Args:",
        "async def fetch(n: int) -> int:",
        "start: int = ...",
        "def __init__(self, n: int=0) -> None:",
        "def __len__(self) -> int:",
        "def bump(self) -> int:",
        '"""Bump."""',
        "class Empty:",
    ):
        assert kept in contract, kept
    ast.parse(contract)  # the contract is valid Python


# A module that holds an expression with recognisable text in every place but the
# signature: a class body, the module level, a nested definition. Whatever reaches the
# bundle through a place that the stub printer copies as it is would show SECRET.
LEAKY_MODULE = '''"""Calculator."""

import functools

REGISTRY = {}
REGISTRY["a"] = len("SECRET-MODULE-STATEMENT")
_TABLE = {"SECRET-MODULE-DICT": 1}
print("SECRET-MODULE-CALL")

if True:
    LATE = "SECRET-MODULE-IF"


def tag(label):
    return lambda f: f


@tag("DECORATOR-KEPT")
@functools.cache
def add(a: int, b: "int" = len("DEFAULT-KEPT"), *, scale: float = 1.0) -> int:
    """Add two numbers."""

    class Local:
        value = "SECRET-LOCAL-CLASS"

    def inner(x=len("SECRET-INNER-DEFAULT")):
        return lambda: "SECRET-LAMBDA"

    return a + b + len("SECRET-BODY")


class Box(dict):
    """A box."""

    limit = len("SECRET-CLASS-CALL")
    table: dict[str, int] = {"SECRET-CLASS-DICT": 1}
    first = second = "SECRET-CLASS-CHAIN"
    bare: int
    registry["SECRET-CLASS-KEY"] = "SECRET-CLASS-SUBSCRIPT"
    self.value = "SECRET-CLASS-ATTRIBUTE"
    x, y = ("SECRET-CLASS-TUPLE", 1)
    total += len("SECRET-CLASS-AUGMENTED")
    print("SECRET-CLASS-STATEMENT")
    42

    class Meta:
        tag = "SECRET-NESTED-CLASS"

    def method(self, n: int = len("DEFAULT-KEPT")) -> int:
        """Method."""

        def deeper():
            return "SECRET-NESTED-FUNCTION"

        return n

    @staticmethod
    @tag("DECORATOR-KEPT")
    def make() -> "Box":
        return Box()
'''


def test_no_expression_outside_the_signature_reaches_the_bundle(root: Path):
    """CTX-1: an expression survives only in the signature (parameters, annotations,
    default values, decorators, base classes) and in a docstring; every other
    expression of the stub, a class-level value included, is `...`."""
    put(root, "src/samplepkg/core/calc.py", LEAKY_MODULE)
    swap(root, RECORD, 'public = ["add"]', 'public = ["add", "Box"]')
    spec = load_spec(root)
    contract = public_contract(spec, UNIT)
    bundle = build_context(spec, UNIT)
    assert "SECRET" not in contract
    assert "SECRET" not in bundle
    assert contract in bundle
    for kept in (
        '"""Calculator."""',
        "@tag('DECORATOR-KEPT')",
        "@functools.cache",
        "def add(a: int, b: 'int'=len('DEFAULT-KEPT'), *, scale: float=1.0) -> int:",
        '"""Add two numbers."""',
        "class Box(dict):",
        '"""A box."""',
        "def method(self, n: int=len('DEFAULT-KEPT')) -> int:",
        '"""Method."""',
        "@staticmethod",
        "def make() -> 'Box':",
    ):
        assert kept in contract, kept
    # A class-level assignment keeps its targets and its annotation, and its value is `...`.
    for stub in (
        "    limit = ...",
        "    table: dict[str, int] = ...",
        "    first = second = ...",
        "    bare: int\n",
    ):
        assert stub in contract, stub
    assert contract.count("DECORATOR-KEPT") == 2
    assert contract.count("DEFAULT-KEPT") == 2
    ast.parse(contract)  # the contract is valid Python


def test_the_contract_of_a_rich_module_is_pinned(root: Path):
    """CTX-1, CTX-2: the stubs are rendered the same way, byte for byte."""
    rich(root)
    assert public_contract(load_spec(root), UNIT) == RICH_CONTRACT


# Public names bound by assignment, among a public class whose class-level values are
# literals too. SECRET marks what must stay out: the values that are not literals, the
# names that are not public and the class-level values.
ASSIGNED_MODULE = '''"""Settings."""

LIMIT = 3
RULE: str = "accept/1"
ERRORS = (ValueError, KeyError)
TABLE: dict[str, tuple[int, ...]] = {"a": (1, 2), "b": ()}
NEGATIVE = -1.5
NOTHING = None
COMPUTED = len("SECRET-COMPUTED")
ANNOTATED: int = len("SECRET-ANNOTATED")
LABEL = f"SECRET-{LIMIT}"
SQUARES = [n * n for n in range(len("SECRET-COMPREHENSION"))]
BARE: int
PAIR = _HIDDEN = "paired"
_PRIVATE = "SECRET-PRIVATE"
UNLISTED = "SECRET-UNLISTED"


def add(a: int, b: int) -> int:
    """Add."""
    return a + b


LATE = "late"


class Box:
    """A box."""

    size = 3
    name: str = "SECRET-CLASS-LITERAL"
'''
ASSIGNED_CONTRACT = '''"""Settings."""


LIMIT = 3
RULE: str = 'accept/1'
ERRORS = ...
TABLE: dict[str, tuple[int, ...]] = {'a': (1, 2), 'b': ()}
NEGATIVE = -1.5
NOTHING = None
COMPUTED = ...
ANNOTATED: int = ...
LABEL = ...
SQUARES = ...
BARE: int
PAIR = 'paired'


def add(a: int, b: int) -> int:
    """Add."""
    ...


LATE = 'late'


class Box:
    """A box."""
    size = ...
    name: str = ...
'''
ASSIGNED_PUBLIC = [
    "LIMIT",
    "RULE",
    "ERRORS",
    "TABLE",
    "NEGATIVE",
    "NOTHING",
    "COMPUTED",
    "ANNOTATED",
    "LABEL",
    "SQUARES",
    "BARE",
    "PAIR",
    "add",
    "LATE",
    "Box",
]


def assigned(root: Path) -> None:
    put(root, "src/samplepkg/core/calc.py", ASSIGNED_MODULE)
    names = ", ".join(f'"{n}"' for n in ASSIGNED_PUBLIC)
    swap(root, RECORD, 'public = ["add"]', f"public = [{names}]")


def test_a_public_name_bound_by_assignment_is_in_the_contract(root: Path):
    """CTX-7: `NAME = <literal>` or `NAME = ...`, annotation kept; CTX-1 stays: no
    other value of the module, and no class-level value, however literal."""
    assigned(root)
    spec = load_spec(root)
    contract = public_contract(spec, UNIT)
    bundle = build_context(spec, UNIT)
    assert "SECRET" not in contract and "SECRET" not in bundle
    assert contract in bundle
    for stub in (
        "\nLIMIT = 3\n",
        "\nRULE: str = 'accept/1'\n",
        "\nERRORS = ...\n",
        "\nTABLE: dict[str, tuple[int, ...]] = {'a': (1, 2), 'b': ()}\n",
        "\nNEGATIVE = -1.5\n",
        "\nNOTHING = None\n",
        "\nCOMPUTED = ...\n",
        "\nANNOTATED: int = ...\n",
        "\nBARE: int\n",
        "\nPAIR = 'paired'\n",
    ):
        assert stub in contract, stub
    for absent in ("_PRIVATE", "_HIDDEN", "UNLISTED"):
        assert absent not in contract, absent
    # The class-level value of a public class is `...` even when it is a literal.
    assert "    size = ...\n" in contract and "size = 3" not in contract
    ast.parse(contract)


def test_the_contract_of_public_assigned_names_is_pinned(root: Path):
    """CTX-7, CTX-2: the order and the bytes of the stubs of assigned names: assignments
    that follow each other are one block, every def and class is set off by two blank
    lines."""
    assigned(root)
    assert public_contract(load_spec(root), UNIT) == ASSIGNED_CONTRACT


# A public name that is bound more than once, by a def, or by an alias, in every spelling:
# each has exactly one stub in the contract. A binding inside `if` or `try` and an import
# have none.
REBOUND_MODULE = """import os
from os import sep as SEP

type Alias = int | str
type Generic[T] = list[T]
Aug = 1
Aug += 2
M = 1
M = os.getcwd()
Pair: int = 1
Pair = 2
A = B = 1
A = 2
Once = 3
if True:
    COND = 5
try:
    TR = 6
except ImportError:
    TR = 7


def f(x):
    return x


f = staticmethod(f)
"""
REBOUND_PUBLIC = ["Alias", "Generic", "SEP", "Aug", "M", "Pair", "A", "B", "Once"]
REBOUND_PUBLIC += ["COND", "TR", "f"]
REBOUND_CONTRACT = """type Alias = int | str
type Generic[T] = list[T]
Aug = ...
M = ...
Pair = ...
A = B = ...
Once = 3


def f(x):
    ...
"""


def test_a_public_name_has_exactly_one_stub_or_none(root: Path):
    """CTX-7: a name bound more than once at the top level is `NAME = ...`, once, at its
    first binding; an alias is shown as written; a def keeps its own stub and a later
    assignment of its name has none; an import and a binding inside `if` or `try` have no
    stub."""
    put(root, "src/samplepkg/core/calc.py", REBOUND_MODULE)
    names = ", ".join(f'"{n}"' for n in REBOUND_PUBLIC)
    swap(root, RECORD, 'public = ["add"]', f"public = [{names}]")
    assert public_contract(load_spec(root), UNIT) == REBOUND_CONTRACT


def test_a_class_assignment_with_a_target_that_is_no_name_is_dropped(root: Path):
    """CTX-1: `a, b = 1, 2`, `self.x = 1`, `d[k] = 1` and a chain that has one such target
    are dropped with their values; a chain of names stays, with `...`."""
    put(
        root,
        "src/samplepkg/core/calc.py",
        "class C:\n    a, b = 1, 2\n    d[1] = 2\n    p = q = 3\n    r = s.t = 4\n"
        "    z: int = 5\n",
    )
    swap(root, RECORD, 'public = ["add"]', 'public = ["C"]')
    assert public_contract(load_spec(root), UNIT) == (
        "class C:\n    p = q = ...\n    z: int = ...\n"
    )


# The dependencies of the unit, one for each way an entry of `depends_on` is resolved. The
# bodies, the class-level value and the names that no rule shows carry SECRET.
DEPENDENCIES = {
    # a module that is a unit: its `public`, not its `__all__`
    "src/samplepkg/core/rules.py": """\"\"\"Rules.\"\"\"

__all__ = ["check", "other"]

LIMIT = 3
SECRET_TABLE = {"SECRET-RULES-TABLE": 1}


def check(value: int, limit: int = LIMIT) -> bool:
    \"\"\"Whether the value is within the limit.\"\"\"
    return value <= len("SECRET-RULES-BODY")


def other() -> None:
    \"\"\"Not public.\"\"\"


def _helper() -> str:
    return "SECRET-RULES-HELPER"
""",
    # a package without a unit: its `__all__`; an imported name has no stub
    "src/samplepkg/core/names/__init__.py": """\"\"\"Names.\"\"\"

from samplepkg.core.rules import check

__all__ = ["Name", "make", "MISSING", "check"]

MISSING = object()


class Name:
    \"\"\"A name.\"\"\"

    label = len("SECRET-NAMES-CLASS")

    def __init__(self, text: str) -> None:
        self.text = text or "SECRET-NAMES-INIT"


def make(text: str = "x") -> Name:
    \"\"\"Make a name.\"\"\"
    return Name(text)


def extra() -> int:
    \"\"\"Not in __all__.\"\"\"
    return 1
""",
    # a module without `__all__`: its public functions and classes, no assignment
    "src/samplepkg/core/plain.py": """\"\"\"Plain.\"\"\"

CONST = 1
lower = 2
_PRIVATE = "SECRET-PLAIN-PRIVATE"


def fn(a, b=2):
    \"\"\"Fn.\"\"\"
    return a + b


class Klass:
    \"\"\"Klass.\"\"\"

    def run(self) -> None:
        \"\"\"Run.\"\"\"


def _hidden():
    return "SECRET-PLAIN-HIDDEN"
""",
    # entries of the form module.name
    "src/samplepkg/core/several.py": """\"\"\"Several.\"\"\"


def pick(items: list[int], index: int = 0) -> int:
    \"\"\"Pick one.\"\"\"
    return items[index] + len("SECRET-SEVERAL-BODY")


def leave() -> None:
    \"\"\"Not asked for.\"\"\"
""",
    "regen/units/core.rules.toml": """summary = "Rules."
pace = "fast"
public = ["check", "LIMIT"]

[[intent]]
id = "R-1"
scope = "check"
invariant = "check(v) is v <= LIMIT"
reason = "limit"
evaluations = ["test_rules"]
""",
}
ENTRIES = [
    "samplepkg.core.rules",
    "samplepkg.core.names",
    "samplepkg.core.plain",
    "samplepkg.core.several.pick",
    "samplepkg.core.rules.LIMIT",
]
DEPENDENCY_SECTION = f"""## Contracts of dependencies

### samplepkg.core.rules

{FENCE}python
LIMIT = 3


def check(value: int, limit: int=LIMIT) -> bool:
    \"\"\"Whether the value is within the limit.\"\"\"
    ...
{FENCE}

### samplepkg.core.names

{FENCE}python
MISSING = ...


class Name:
    \"\"\"A name.\"\"\"
    label = ...

    def __init__(self, text: str) -> None:
        ...


def make(text: str='x') -> Name:
    \"\"\"Make a name.\"\"\"
    ...
{FENCE}

### samplepkg.core.plain

{FENCE}python
CONST = 1


def fn(a, b=2):
    \"\"\"Fn.\"\"\"
    ...


class Klass:
    \"\"\"Klass.\"\"\"

    def run(self) -> None:
        \"\"\"Run.\"\"\"
        ...
{FENCE}

### pick (from samplepkg.core.several)

{FENCE}python
def pick(items: list[int], index: int=0) -> int:
    \"\"\"Pick one.\"\"\"
    ...
{FENCE}

### LIMIT (from samplepkg.core.rules)

{FENCE}python
LIMIT = 3
{FENCE}

"""


def set_entries(root: Path, entries: list[str]) -> None:
    """Write the `depends_on` of the unit."""
    path = root / RECORD
    listed = ", ".join(f'"{e}"' for e in entries)
    path.write_text(
        re.sub(
            r"depends_on = \[[^\]]*\]",
            f"depends_on = [{listed}]",
            path.read_text(encoding="utf-8"),
        ),
        encoding="utf-8",
    )


def depend(root: Path, entries: list[str]) -> None:
    for rel, text in DEPENDENCIES.items():
        put(root, rel, text)
    set_entries(root, entries)


def test_the_bundle_carries_the_contracts_of_its_dependencies(root: Path):
    """CTX-8: the stubs of what the unit may import, by the rules of CTX-1 and CTX-7."""
    depend(root, ENTRIES)
    bundle = build_context(load_spec(root), UNIT)
    assert "SECRET" not in bundle
    section = bundle.split("## Contracts of dependencies\n")[1].split(
        "## Durable evaluations"
    )[0]
    # The unit: its `public`. The package: its `__all__`. The plain module: its public
    # functions and classes. module.name: that one name.
    assert "def check(value: int, limit: int=LIMIT) -> bool:" in section
    assert "LIMIT = 3" in section
    assert "def other" not in section and "_helper" not in section
    assert "class Name:" in section and "def make(text: str='x') -> Name:" in section
    assert "MISSING = ..." in section and "label = ..." in section
    assert "def extra" not in section and "check(" in section  # only the unit's
    assert section.count("def check(") == 1  # the import in names has no stub
    assert "def fn(a, b=2):" in section and "class Klass:" in section
    # A module without `__all__` shows its public constants as `public` does for unit.
    assert (
        "CONST = 1" in section and "_PRIVATE" not in section and "lower" not in section
    )
    assert "def pick(items: list[int], index: int=0) -> int:" in section
    assert "def leave" not in section
    assert '"""Rules."""' not in bundle.split("## Contracts")[1]  # no module docstring
    # Where the entries come in the record, they come in the bundle, one subsection each.
    headings = [line for line in section.splitlines() if line.startswith("### ")]
    assert headings == [
        "### samplepkg.core.rules",
        "### samplepkg.core.names",
        "### samplepkg.core.plain",
        "### pick (from samplepkg.core.several)",
        "### LIMIT (from samplepkg.core.rules)",
    ]
    # The public contract of the unit itself is still above.
    assert bundle.index("## Public contract") < bundle.index(
        "## Contracts of dependencies"
    )
    assert bundle.index("## Contracts of dependencies") < bundle.index(
        "## Durable evaluations"
    )


def test_the_section_of_the_dependencies_is_pinned(root: Path):
    """CTX-8, CTX-3, CTX-2: the bytes and the place of the section; none without
    `depends_on`, as the pinned sample bundle shows."""
    depend(root, ENTRIES)
    bundle = build_context(load_spec(root), UNIT)
    assert (
        f"{FENCE}\n\n{DEPENDENCY_SECTION}## Durable evaluations\n\n" in bundle
    ), bundle
    headings = [line for line in bundle.splitlines() if line.startswith(("# ", "## "))]
    assert headings == [
        "# Regeneration bundle: samplepkg.core.calc",
        "## Purpose",
        "## Architecture (compilation target)",
        "## Intent",
        "## Provenance",
        "## Public contract (signatures and docstrings, no bodies)",
        "## Contracts of dependencies",
        "## Durable evaluations",
        "## Consumers (must keep working)",
    ]
    # The same bytes again, from another place; and a unit without entries has no section.
    assert build_context(load_spec(root), UNIT) == bundle
    assert "Contracts of dependencies" not in SAMPLE_BUNDLE
    assert "Contracts of dependencies" not in build_context(
        load_spec(make_sample_repo(root.parent / "plain")), UNIT
    )


def test_dependency_stubs_gives_the_stubs_of_one_entry(root: Path):
    """CTX-8: `dependency_stubs` is the section's source: the stubs of one entry, each
    flagged as an assignment or not."""
    depend(root, ENTRIES)
    spec = load_spec(root)
    assert dependency_stubs(spec, "samplepkg.core.rules.LIMIT") == [("LIMIT = 3", True)]
    stubs = dependency_stubs(spec, "samplepkg.core.rules")
    assert [assigned for _, assigned in stubs] == [True, False]
    assert stubs[1][0].startswith("def check(value: int, limit: int=LIMIT) -> bool:")
    with pytest.raises(SpecError):
        dependency_stubs(spec, "samplepkg.core.rules.missing")


def test_an_entry_named_twice_is_printed_once_at_its_first_place(root: Path):
    """CTX-8: the same string twice in `depends_on` gives one subsection; `rules` and
    `rules.LIMIT` are different entries."""
    depend(
        root, ["samplepkg.core.rules", "samplepkg.core.names", "samplepkg.core.rules"]
    )
    bundle = build_context(load_spec(root), UNIT)
    headings = [
        line for line in bundle.splitlines() if line.startswith("### samplepkg")
    ]
    assert headings == ["### samplepkg.core.rules", "### samplepkg.core.names"]
    depend(root, ["samplepkg.core.rules", "samplepkg.core.rules.LIMIT"])
    bundle = build_context(load_spec(root), UNIT)
    headings = [line for line in bundle.splitlines() if line.startswith("### ")]
    assert headings[-2:] == [
        "### samplepkg.core.rules",
        "### LIMIT (from samplepkg.core.rules)",
    ]


def test_the_line_of_imports_names_modules_and_names_apart(root: Path):
    """CTX-8: a module of the entries is its dotted name, the definitions of one module
    are one item `from <module>: <names>` at the place of the first; the items are
    separated by `;`, so that no dotted name reads as a module that holds a definition.
    """
    prefix = "- `depends_on`, what this unit may import: "

    def line(entries: list[str]) -> str:
        depend(root, entries)
        bundle = build_context(load_spec(root), UNIT)
        (found,) = [x for x in bundle.splitlines() if x.startswith(prefix)]
        return found[len(prefix) :]

    assert line(ENTRIES) == (
        "samplepkg.core.rules; samplepkg.core.names; samplepkg.core.plain; "
        "from samplepkg.core.several: pick; from samplepkg.core.rules: LIMIT"
    )
    assert (
        line(
            [
                "samplepkg.core.rules.LIMIT",
                "samplepkg.core.names",
                "samplepkg.core.rules.check",
            ]
        )
        == "from samplepkg.core.rules: LIMIT, check; samplepkg.core.names"
    )
    assert (
        line(["samplepkg.core.rules.LIMIT"] * 2) == "from samplepkg.core.rules: LIMIT"
    )
    assert "babregen.scan.defined_evaluations" not in line(ENTRIES)


def test_a_dependency_without_a_public_name_says_so(root: Path):
    """CTX-8: an entry with no stub is named, with a sentence in place of the block."""
    put(root, "src/samplepkg/core/bare.py", "def _only():\n    return 1\n")
    set_entries(root, ["samplepkg.core.bare"])
    bundle = build_context(load_spec(root), UNIT)
    assert (
        "## Contracts of dependencies\n\n### samplepkg.core.bare\n\n"
        "No public name.\n\n## Durable evaluations" in bundle
    )


def test_a_dependency_that_cannot_be_read_yields_no_bundle(root: Path):
    """CTX-8: no bundle that silently lacks a contract it names."""
    depend(root, ["samplepkg.core.names"])
    assert "class Name:" in build_context(load_spec(root), UNIT)
    for entries, error, said in (
        (["nowhere"], FileNotFoundError, "module 'nowhere' does not exist"),
        (
            ["samplepkg.core.missing.name"],
            FileNotFoundError,
            "module 'samplepkg.core.missing.name' does not exist",
        ),
        # `missing` can be a name of the package `samplepkg.core`, which defines none.
        (
            ["samplepkg.core.missing"],
            SpecError,
            (
                "no module 'samplepkg.core.missing' exists, and 'samplepkg.core' "
                "defines no top-level 'missing'"
            ),
        ),
        (
            ["samplepkg.core.several.nothing"],
            SpecError,
            "defines no top-level 'nothing'",
        ),
    ):
        set_entries(root, entries)
        with pytest.raises(error) as caught:
            build_context(load_spec(root), UNIT)
        assert said in str(caught.value), entries
    set_entries(root, ["samplepkg.core.names"])
    put(root, "src/samplepkg/core/names/__init__.py", "def broken(:\n")
    with pytest.raises(
        SyntaxError, match=r"^src/samplepkg/core/names/__init__\.py:1: "
    ):
        build_context(load_spec(root), UNIT)


def test_a_module_that_does_not_parse_yields_no_bundle(root: Path):
    """CTX-1: no bundle without a contract."""
    put(root, "src/samplepkg/core/calc.py", "def add(a, b:\n    return a + b\n")
    spec = load_spec(root)
    for build in (public_contract, build_context):
        with pytest.raises(
            SyntaxError, match=r"^src/samplepkg/core/calc\.py:\d+: \S"
        ) as e:
            build(spec, UNIT)
        assert "\n" not in str(e.value)


def test_a_module_that_is_not_utf8_yields_no_bundle(root: Path):
    """CTX-1: bytes that do not decode are a SyntaxError too, for the module of the unit
    and for a dependency; the message starts with the path and holds one line."""
    (root / "src/samplepkg/core/calc.py").write_bytes(b"\xff")
    spec = load_spec(root)
    for build in (public_contract, build_context):
        with pytest.raises(
            SyntaxError, match=r"^src/samplepkg/core/calc\.py: not valid UTF-8"
        ) as e:
            build(spec, UNIT)
        assert "\n" not in str(e.value)
    put(root, "src/samplepkg/core/calc.py", "def add(a, b):\n    return a + b\n")
    (root / "src/samplepkg/core/names").mkdir(parents=True, exist_ok=True)
    (root / "src/samplepkg/core/names/__init__.py").write_bytes(b"x = '\xff'\n")
    set_entries(root, ["samplepkg.core.names"])
    with pytest.raises(
        SyntaxError, match=r"^src/samplepkg/core/names/__init__\.py: not valid UTF-8"
    ) as e:
        build_context(load_spec(root), UNIT)
    assert "\n" not in str(e.value)


def test_the_sample_bundle_is_pinned_byte_for_byte(root: Path):
    """CTX-2: the bundle and its SHA-256 are a stability contract."""
    spec = load_spec(root)
    bundle = build_context(spec, UNIT)
    assert bundle == SAMPLE_BUNDLE
    assert hashlib.sha256(bundle.encode("utf-8")).hexdigest() == SAMPLE_SHA256
    assert build_context(spec, "core.calc") == bundle
    assert build_context(spec, "calc") == bundle


def test_the_bundle_does_not_depend_on_place_or_unrelated_files(tmp_path: Path):
    """CTX-2: same records, module and evaluations give the same bytes."""
    first = make_sample_repo(tmp_path / "a")
    second = make_sample_repo(tmp_path / "deeper" / "b")
    put(second, "src/samplepkg/core/other.py", "def other():\n    return 1\n")
    put(second, "docs/other.qmd", "samplepkg.core.calc\n")
    put(second, "regen/runs/2026-10-01-core.calc/run.toml", 'unit = "core.calc"\n')
    put(second, "tests/test_calc.py", "def test_x():\n    assert True\n")
    one = build_context(load_spec(first), UNIT)
    assert one == build_context(load_spec(second), UNIT)
    assert one == build_context(load_spec(first), UNIT)
    assert str(first) not in one


def test_sections_and_provenance_come_in_a_fixed_order(root: Path):
    """CTX-3: headings, intent items, decisions and consumers in a fixed order."""
    with (root / RECORD).open("a", encoding="utf-8") as f:
        f.write(
            '\n[[intent]]\nid = "C-0"\nscope = "add"\ninvariant = "add(a, 0) == a"\n'
            'reason = "identity"\nevaluations = ["test_add"]\n'
            'decisions = ["a-rule", "why-add"]\n'
        )
    put(
        root,
        "regen/decisions/a-rule.toml",
        'title = "A rule"\ndate = 2026-02-01\nstatus = "active"\ndriver = "d"\n'
        'decision = "x"\napproved_by = "tester"\n'
        'evidence = ["file:src/samplepkg/core/calc.py", "url:https://example.org"]\n'
        'assumes = ["a1", "a2"]\nreview_after = 2099-01-01\n\n'
        '[[alternatives]]\noption = "opt"\nrejected_because = "because"\n',
    )
    bundle = build_context(load_spec(root), UNIT)
    headings = [line for line in bundle.splitlines() if line.startswith(("# ", "## "))]
    assert headings == [
        "# Regeneration bundle: samplepkg.core.calc",
        "## Purpose",
        "## Architecture (compilation target)",
        "## Intent",
        "## Provenance",
        "## Public contract (signatures and docstrings, no bodies)",
        "## Durable evaluations",
        "## Consumers (must keep working)",
    ]
    assert bundle.index("### C-1") < bundle.index("### C-0")  # record order
    assert bundle.count("### why-add: Addition is needed") == 1  # cited twice
    rule = (
        "### a-rule: A rule\n\n"
        "- status: active, date 2026-02-01, approved by tester\n"
        "- driver: d\n"
        "- decision: x\n"
        "- rejected: opt (because)\n"
        "- evidence: file:src/samplepkg/core/calc.py\n"
        "- evidence: url:https://example.org\n"
        "- assumes: a1\n"
        "- assumes: a2\n\n"
        "### why-add: Addition is needed\n"
    )
    assert rule in bundle  # sorted by id
    assert bundle.index("main.py") < bundle.index("docs/guide.qmd")
    assert bundle.endswith("- `docs/guide.qmd` (doc): teaches add\n")


def test_a_unit_without_cited_decisions_has_no_provenance_section(root: Path):
    """CTX-3: the section appears only when an intent item cites a decision."""
    swap(root, RECORD, 'decisions = ["why-add"]', "decisions = []")
    bundle = build_context(load_spec(root), UNIT)
    assert "## Provenance" not in bundle
    assert "why-add" not in bundle and "- decisions:" not in bundle
    assert bundle == SAMPLE_BUNDLE.replace("- decisions: why-add\n", "").replace(
        SAMPLE_BUNDLE[
            SAMPLE_BUNDLE.index("## Provenance") : SAMPLE_BUNDLE.index(
                "## Public contract"
            )
        ],
        "",
    )


def test_a_line_that_renders_a_key_of_a_record_starts_with_the_key(root: Path):
    """CTX-3: an intent item is rendered under the names of its keys and names its
    decision records in the order of the record; the two lines of the imports start
    with the keys `allowed` and `depends_on`."""
    with (root / RECORD).open("a", encoding="utf-8") as f:
        f.write(
            '\n[[intent]]\nid = "C-0"\nscope = "add"\ninvariant = "add(a, 0) == a"\n'
            'reason = "identity"\nevaluations = ["test_add"]\n'
            'decisions = ["why-add", "a-rule", "no-record"]\n'
            '\n[[intent]]\nid = "C-2"\nscope = "add"\ninvariant = "add(0, 0) == 0"\n'
            'reason = "zero"\nevaluations = ["test_add"]\ndecisions = []\n'
        )
    put(
        root,
        "regen/decisions/a-rule.toml",
        'title = "A rule"\ndate = 2026-02-01\nstatus = "active"\ndriver = "d"\n'
        'decision = "x"\napproved_by = "tester"\n',
    )
    bundle = build_context(load_spec(root), UNIT)
    intent = bundle[bundle.index("## Intent") : bundle.index("## Provenance")]
    keys = {
        block.splitlines()[0]: [
            line.split(":")[0] for line in block.splitlines()[1:] if line
        ]
        for block in intent.split("### ")[1:]
    }
    cited = ["- scope", "- invariant", "- reason", "- evaluations", "- decisions"]
    assert keys == {"C-1": cited, "C-0": cited, "C-2": cited[:-1]}
    # The ids as the record lists them, also one that no decision record has (PROV01).
    assert "- decisions: why-add, a-rule, no-record\n" in intent
    provenance = bundle[
        bundle.index("## Provenance") : bundle.index("## Public contract")
    ]
    assert [x for x in provenance.splitlines() if x.startswith("### ")] == [
        "### a-rule: A rule",
        "### why-add: Addition is needed",
    ]
    architecture = bundle[bundle.index("## Architecture") : bundle.index("## Intent")]
    assert [x.split(",")[0] for x in architecture.splitlines() if x[:3] == "- `"] == [
        "- `allowed`",
        "- `depends_on`",
    ]
    # The task sentence names the key that the line of the unit's imports starts with.
    assert "import nothing outside `depends_on`." in bundle.split("## Purpose")[0]
    assert "checked by" not in bundle


def test_the_pace_line_names_the_policy_or_says_none_declared(root: Path):
    """CTX-6: `Pace: <pace> (<policy>).`, or `Pace: none declared.`; no risk, no
    decision invariant."""
    spec = load_spec(root)
    bundle = build_context(spec, UNIT)
    assert "\nPace: fast (evals).\n" in bundle
    assert "Risk" not in bundle and "risk" not in bundle
    unit = spec.units[UNIT]
    spec.units[UNIT] = dataclasses.replace(unit, pace="")
    undeclared = build_context(spec, UNIT)
    assert "\nPace: none declared.\n" in undeclared
    assert undeclared == bundle.replace("Pace: fast (evals).", "Pace: none declared.")
    # A pace that is not one of the three has no policy; the line says so.
    spec.units[UNIT] = dataclasses.replace(unit, pace="turbo")
    invalid = build_context(spec, UNIT)
    assert "\nPace: turbo (not a valid pace).\n" in invalid
    assert "()" not in invalid.split("## Architecture")[0]
    assert invalid == bundle.replace(
        "Pace: fast (evals).", "Pace: turbo (not a valid pace)."
    )


def test_only_the_evaluation_files_are_copied_into_the_bundle(root: Path):
    """CTX-4: evaluations verbatim in record order; unit tests and consumers never."""
    put(root, "tests/test_calc.py", "def test_unit_add():\n    assert 'UNIT-TEST'\n")
    put(
        root,
        "tests/test_regen_eval_more.py",
        "import pytest\n\npytestmark = pytest.mark.regen\n\n\n"
        "def test_more():\n    assert 'MORE-EVALUATION'\n\n\n",
    )
    swap(
        root,
        RECORD,
        'evaluations = ["tests/test_regen_eval_calc.py"]',
        'evaluations = ["tests/test_regen_eval_calc.py", '
        '"tests/test_regen_eval_more.py"]\nunit_tests = ["tests/test_calc.py"]',
    )
    bundle = build_context(load_spec(root), UNIT)
    assert "UNIT-TEST" not in bundle and "test_unit_add" not in bundle
    assert "result = add(result, value)" not in bundle  # a consumer's source
    assert "Use `samplepkg.core.calc` to add numbers." not in bundle  # a document
    calc = "`tests/test_regen_eval_calc.py`"
    more = "`tests/test_regen_eval_more.py`"
    assert bundle.index(calc) < bundle.index(more) < bundle.index("## Consumers")
    assert (
        f"{more}\n\n{FENCE}python\nimport pytest\n\npytestmark = pytest.mark.regen\n\n\n"
        f"def test_more():\n    assert 'MORE-EVALUATION'\n{FENCE}\n" in bundle
    )


def test_a_missing_evaluation_file_yields_no_bundle(root: Path):
    """CTX-4: a bundle never silently lacks an evaluation (exit code 2 in the CLI)."""
    (root / "tests/test_regen_eval_calc.py").unlink()
    with pytest.raises(FileNotFoundError) as caught:
        build_context(load_spec(root), UNIT)
    message = str(caught.value)
    assert "\n" not in message and "Errno" not in message
    assert UNIT in message and "tests/test_regen_eval_calc.py" in message
    assert str(root) not in message


def test_an_unknown_or_ambiguous_unit_yields_no_bundle(root: Path):
    """CTX-5: SpecError, which the command line maps to exit code 2."""
    put(
        root,
        "regen/units/app.calc.toml",
        'summary = "x"\npace = "fast"\n\n'
        '[[intent]]\nid = "A-1"\nscope = "x"\ninvariant = "x"\nreason = "x"\n'
        'evaluations = ["test_add"]\n',
    )
    spec = load_spec(root)
    for name in ("nope", "samplepkg.core", "calc"):
        with pytest.raises(SpecError):
            build_context(spec, name)
        with pytest.raises(SpecError):
            public_contract(spec, name)
    assert build_context(spec, "core.calc").startswith(
        "# Regeneration bundle: samplepkg.core.calc\n"
    )


def test_the_bundle_is_its_parts_and_a_decision_part_is_decision_lines(root: Path):
    """CTX-9: the parts joined are the bundle; headings belong to no node."""
    from babregen.context import Part, bundle_parts, decision_lines

    rich(root)
    spec = load_spec(root)
    parts = bundle_parts(spec, "core.calc")
    assert all(isinstance(part, Part) for part in parts)
    joined = "\n".join(line for part in parts for line in part.lines) + "\n"
    assert joined == build_context(spec, "core.calc")
    named = [part.node for part in parts if part.node]
    assert len(named) == len(set(named))
    assert named[0] == "unit:samplepkg.core.calc"
    headings = [line for part in parts if not part.node for line in part.lines]
    assert "## Intent" in headings and "## Durable evaluations" in headings
    assert not [
        line
        for part in parts
        if part.node
        for line in part.lines
        if line.startswith("## ") and not part.node.startswith(("unit:", "evaluation:"))
    ]
    by_node = {part.node: part.lines for part in parts}
    for key, decision in spec.decisions.items():
        if f"decision:{key}" in by_node:
            assert by_node[f"decision:{key}"] == tuple(decision_lines(decision))


def test_a_section_of_the_bundle_runs_from_its_heading_to_the_next_heading(tmp_path):
    spec = load_spec(make_sample_repo(tmp_path / "demo"))
    bundle = build_context(spec, "samplepkg.core.calc")
    lines = bundle.splitlines(keepends=True)
    heads = [n for n, line in enumerate(lines) if line.startswith(("## ", "### "))]
    assert len(heads) > 3
    for first, last in zip(heads, [*heads[1:], len(lines)], strict=True):
        assert bundle_section(bundle, lines[first].rstrip()) == "".join(
            lines[first:last]
        )
    # the beginning of a heading is enough, and the first match counts
    assert bundle_section(bundle, "## Intent").startswith("## Intent")
    assert "\n### " not in bundle_section(bundle, "## Intent")
    # every line of the bundle from the first heading on lies in exactly one section
    assert "".join(bundle_section(bundle, lines[n].rstrip()) for n in heads) == "".join(
        lines[heads[0] :]
    )
    with pytest.raises(ValueError, match="no heading that starts with '## Nothing'"):
        bundle_section(bundle, "## Nothing")


def test_the_contract_bundle_holds_the_contracts_and_nothing_else_of_the_records(
    root: Path,
):
    put(root, "src/samplepkg/core/rules.py", "def check(v: int) -> bool:\n    ...\n")
    swap(root, RECORD, "depends_on = []", 'depends_on = ["samplepkg.core.rules"]')
    spec = load_spec(root)
    full = build_context(spec, UNIT)
    lean = build_context(spec, UNIT, "contract")
    title = lean.split("## ")[0]
    assert title == (
        f"# Regeneration bundle: {UNIT}\n\n"
        "Write `src/samplepkg/core/calc.py` from scratch. Keep every public name and "
        "signature of the contract below. Import only the standard library and the "
        "modules whose contracts are shown.\n\n"
    )
    assert [line for line in lean.splitlines() if line.startswith("## ")] == [
        "## Public contract (signatures and docstrings, no bodies)",
        "## Contracts of dependencies",
    ]
    # The two sections are those of the full bundle, byte for byte.
    start = full.index("## Public contract")
    assert lean[len(title) :] == full[start : full.index("## Durable evaluations")]
    parts = bundle_parts(spec, UNIT, "contract")
    assert [p.node for p in parts if p.node] == [
        f"contract:{UNIT}",
        "dependency:samplepkg.core.rules",
    ]
    assert build_context(spec, UNIT, "full") == full


def test_an_unknown_bundle_is_refused(root: Path):
    assert BUNDLES == ("full", "contract")
    with pytest.raises(ValueError, match="bundle 'lean' is not one of full, contract"):
        build_context(load_spec(root), UNIT, "lean")


def test_the_bundle_before_is_named_and_not_built(root: Path):
    assert BEFORE not in BUNDLES
    with pytest.raises(ValueError, match="not one of"):
        build_context(load_spec(root), "core.calc", BEFORE)
