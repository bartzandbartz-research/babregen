# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of the place of a line (`babregen.decide.place`)."""

from __future__ import annotations

import pytest

from babregen.decide.place import excerpt, place

pytestmark = pytest.mark.regen


FUNCTION = (
    "def f(x, n):\n"  # 1
    "    bound = 2 + 4 / (n + 1)\n"  # 2: read by line 3 only
    "    ok = 1.0 if x < bound else 0.0\n"  # 3: read by line 8 only, twice
    "    twice = n * 2\n"  # 4: read by lines 5 and 8
    "    if twice > 9:\n"  # 5
    "        raise ValueError(\n"  # 6
    "            'big')\n"  # 7
    "    return ok * twice + ok\n"  # 8
)


def test_survivors_on_one_statement_or_on_a_statement_that_only_it_reads_share_a_place():
    # a statement, the statement that feeds it, and the one that feeds that
    assert {place(FUNCTION, line) for line in (2, 3, 8)} == {(2, 3, 8)}
    # a name that two statements read is merged into neither of them; the header of a
    # compound statement is a statement, and so is a statement below it
    assert place(FUNCTION, 4) == (4,)
    assert place(FUNCTION, 5) == (5,)
    assert place(FUNCTION, 6) == place(FUNCTION, 7) == (6, 7)
    # a line outside every statement of its function is a place of its own
    assert place(FUNCTION, 1) == (1,)
    # the feeder of a feeder belongs to the place of the last reader
    chain = "def g(a):\n    b = a + 1\n    c = b * 2\n    return c\n"
    assert {place(chain, line) for line in (2, 3, 4)} == {(2, 3, 4)}
    # a name is not merged into a reader of another function
    two = "def f():\n    a = 1\n    return a\n\ndef g(a):\n    return a\n"
    assert place(two, 2) == (2, 3) and place(two, 6) == (6,)
    # an augmented assignment reads its name, so `n` has two readers; an annotated
    # assignment feeds like a plain one
    more = "def f(a):\n    n = a\n    n += 1\n    k: int = a\n    return n + k\n"
    assert place(more, 2) == (2,) and place(more, 4) == (4, 5)


def place_of(source: str) -> list[tuple[int, ...]]:
    return [place(source, n) for n in range(1, len(source.splitlines()) + 1)]


def test_a_statement_is_joined_to_its_reader_inside_one_function_only():
    # a name of a module or of a class can be read from anywhere: no statement is joined
    module = "LIMIT = 10\n\ndef f(x):\n    return x > LIMIT\n\nX = 1\nY = X\n"
    assert place_of(module)[0] == (1,) and place_of(module)[5:] == [(6,), (7,)]
    klass = "class K:\n    A = 2\n    B = A\n\n    def m(self):\n        return 1\n"
    assert place_of(klass)[1:3] == [(2,), (3,)]
    # a constant below its reader is a place of its own, and its excerpt shows it
    below = "def f():\n    return X\n\nX = 1\n"
    assert place(below, 4) == (4,)
    assert ">    4  X = 1" in excerpt(below, place(below, 4))[1]
    # the excerpt shows every marked line, also one outside the definition of the first
    assert excerpt(below, (2, 4))[1].split("\n")[-1] == ">    4  X = 1"
    # a name that a definition, a lambda or a comprehension binds is not read from the
    # function; a name that it reads and does not bind is
    for inner in ("def g():\n        a = 2\n        return a", "g = lambda a: a"):
        shadow = f"def f():\n    a = 1\n    {inner}\n    return g\n"
        assert place(shadow, 2) == (2,), inner
    assert place("def f(ys):\n    x = 1\n    return [x for x in ys]\n", 2) == (2,)
    closure = (
        "def f():\n    a = 1\n    def g(b=1):\n        return a\n    return g, g\n"
    )
    assert place_of(closure)[1:4] == [(2, 3), (2, 3), (4,)]
    # the first iterable of a comprehension and a default are read in the function
    assert place("def f(x):\n    x = x + 1\n    return [x for x in x]\n", 2) == (
        2,
        3,
    )
    assert place("def f():\n    a = 1\n    return lambda a=a: a\n", 2) == (2, 3)


def test_handlers_cases_decorators_and_shared_lines_have_their_places():
    source = (
        "def f(x):\n"  # 1
        "    try:\n"  # 2
        "        g()\n"  # 3
        "    except ValueError:\n"  # 4
        "        y = 1\n"  # 5: read by line 6 only, inside the handler
        "        return y\n"  # 6
        "    match x:\n"  # 7
        "        case 1 if x > 0:\n"  # 8
        "            z = 2\n"  # 9: read by line 10 only, inside the case
        "            return z\n"  # 10
    )
    assert place_of(source)[1:] == [
        (2,), (3,), (4,), (5, 6), (5, 6), (7,), (8,), (9, 10), (9, 10),
    ]  # fmt: skip
    # the decorators of a definition and its header are one place; the statements of a
    # definition inside a function have their own places
    decorated = (
        "@dec(1,\n     2)\ndef f():\n    def g():\n        return 1\n    return g\n"
    )
    assert place_of(decorated) == [(1, 2, 3)] * 3 + [(4,), (5,), (6,)]
    # a mutant has no column: the statements of one line are one place
    line = "def f(q):\n    a = q + 1; b = q + 2\n    print(a)\n    print(b)\n"
    assert place_of(line)[1:] == [(2, 3, 4)] * 3
    assert place("def f(y):\n    if y > 0: z = y\n    return 0\n", 2) == (2,)


def test_the_excerpt_numbers_the_lines_of_a_module_with_a_form_feed_as_the_syntax_tree_does():
    source = 'X = "a\x0cb"\n\ndef f():\n    return 1\n'
    first, text = excerpt(source, [4])
    assert first == 3
    assert text.split("\n") == ["     3  def f():", ">    4      return 1"]


def test_the_excerpt_shows_the_method_not_the_class_and_a_window_for_a_module_statement():
    source = (
        "X = 1\n\nclass K:\n    A = 2\n\n    def f(self):\n        return 1\n\n"
        "    def g(self):\n        return 2\n\nY = 3\n"
    )
    assert excerpt(source, [7])[0] == 6
    assert excerpt(source, [10])[0] == 9
    first, text = excerpt(source, [12])  # module level: a window
    assert first == 4 and text.splitlines()[-1].startswith(">   12  Y = 3")
    assert excerpt(source, [4])[0] == 1  # class attribute: a window
    marked = excerpt(FUNCTION, [2, 3])[1].splitlines()  # every line of a place
    assert [ln[:6] for ln in marked if ln.startswith(">")] == [">    2", ">    3"]
