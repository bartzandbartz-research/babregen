# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Mutation score: plant mutants in a unit and count how many its evaluations kill.

A mutant is the unit's module with one small, deliberate change: a comparison turned
round, ``and`` swapped for ``or``, a ``not`` dropped, a condition negated, a constant changed, an
arithmetic or set operator swapped, a call statement, ``continue`` or ``break`` deleted,
a ``raise`` replaced by ``pass`` or a returned value replaced by ``None``. Each mutant is written into a throw-away copy of the repository (the source
directory, the directories of the evaluation files and the pytest configuration) and
the unit's evaluations are run against it. A mutant is killed if at least one evaluation
fails or errors, or if the run exceeds its time limit. The mutation score is the number
of killed mutants divided by the number of planted mutants, taken over the unit's
durable evaluations only. A timeout or an error kills a mutant like a failure does.
Equivalent mutants stay in the denominator, so the value is a lower bound of the
mutation score of Jia and Harman (2011).

The mutants are generated from the syntax tree, so the mutated module is written with
`ast.unparse`: comments and formatting are lost, the behaviour of everything that was not
mutated is kept. Some mutants do not change behaviour at all (equivalent mutants); a
surviving mutant therefore asks for a human look, it is not proof of a missing
evaluation.

The command runs the evaluations once per mutant. It is deterministic but slow and,
like the drivers, never part of ``make guard``.
"""

from __future__ import annotations

import ast
import copy
import difflib
import shutil
import subprocess
import tempfile
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from babregen import __version__
from babregen._tools import ConfigurationError, require_timeout
from babregen.judge import (
    Tally,
    accept,
    evaluate,
    head_state,
    resolve_python,
    run_pytest,
    sha256,
    tool_versions,
)
from babregen.spec import RegenSpec, Unit, resolve_unit, toml_string

__all__ = [
    "Mutant",
    "MutantResult",
    "ScoreReport",
    "generate_mutants",
    "kills",
    "mutation_score",
    "score_markdown",
    "score_toml",
]

_COMPARE: dict[type, type] = {
    ast.Lt: ast.LtE,
    ast.LtE: ast.Lt,
    ast.Gt: ast.GtE,
    ast.GtE: ast.Gt,
    ast.Eq: ast.NotEq,
    ast.NotEq: ast.Eq,
    ast.In: ast.NotIn,
    ast.NotIn: ast.In,
    ast.Is: ast.IsNot,
    ast.IsNot: ast.Is,
}
_BINARY: dict[type, type] = {
    ast.Add: ast.Sub,
    ast.Sub: ast.Add,
    ast.Mult: ast.Div,
    ast.Div: ast.Mult,
    ast.BitAnd: ast.BitOr,
    ast.BitOr: ast.BitAnd,
}
_BOOL: dict[type, type] = {ast.And: ast.Or, ast.Or: ast.And}
_ROOT_FILES = ("pyproject.toml", "conftest.py", "pytest.ini", "setup.cfg", "tox.ini")
_SKIP = shutil.ignore_patterns("__pycache__", "*.pyc", ".pytest_cache")


@dataclass(frozen=True)
class Mutant:
    """One planted change of a module.

    Attributes:
        id: ``M001``, ``M002``, ... in source order.
        line: Line of the changed node in the original module.
        end_line: Last line of the changed node.
        operator: ``compare``, ``boolean``, ``negation``, ``condition``,
            ``constant``, ``operator``, ``statement``, ``raise`` or ``return``.
        original: The changed expression or statement before the change.
        mutated: The same after the change.
        diff: Unified diff, two lines of context, between the unparsed original and the
            mutated module (headers ``--- original`` and ``+++ <id>``). It tells two
            mutants on one line apart, which the cut ``original`` and ``mutated`` may not.
        source: The whole mutated module.

    Examples:
        ```{python}
        from babregen.mutation import generate_mutants

        mutant = generate_mutants("def f(x):\\n    return x < 1\\n")[0]
        print(mutant.id, mutant.line, mutant.operator, mutant.original, "->", mutant.mutated)
        ```
    """

    id: str
    line: int
    end_line: int
    operator: str
    original: str
    mutated: str
    diff: str
    source: str = field(repr=False)


@dataclass(frozen=True)
class MutantResult:
    """The outcome of running the evaluations against one mutant.

    Attributes:
        mutant: The mutant.
        killed: True if an evaluation failed or errored, or the run timed out.
        detail: ``"3 failed"``, ``"error"``, ``"timeout"`` or ``"survived"``.

    Examples:
        ```{python}
        from babregen.mutation import MutantResult, generate_mutants

        mutant = generate_mutants("X = 1\\n")[0]
        print(MutantResult(mutant, True, "1 failed").killed)
        ```
    """

    mutant: Mutant
    killed: bool
    detail: str


@dataclass(frozen=True)
class ScoreReport:
    """Mutation score of one unit.

    Attributes:
        unit: Dotted module name.
        module: Path of the module, relative to the project root.
        module_sha256: SHA-256 of the module file that the mutants were made from.
        evaluations: The evaluation files that were run.
        baseline_passed: Evaluations that pass on the unchanged module.
        results: One result per mutant, in source order.
        base: Full SHA of ``HEAD`` when the mutants were run.
        dirty: Whether the working tree, which is what is mutated, differed from `base`.
        python: Version of the interpreter that ran pytest.
        pytest: Version of pytest in it.
        packages_sha256: SHA-256 of the distributions installed in it, as ``run.toml``
            records it under ``[tool]``.
        timeout_s: Seconds one evaluation run could take.

    Examples:
        ```{python}
        from babregen.mutation import MutantResult, ScoreReport, generate_mutants

        mutants = generate_mutants("def f(x):\\n    return x + 1\\n")
        results = (MutantResult(mutants[0], True, "1 failed"),
                   MutantResult(mutants[1], False, "survived"))
        facts = ("0" * 40, False, "3.14.0", "9.0.0", "0" * 64, 120.0)
        report = ScoreReport("pkg.f", "src/pkg/f.py", "0" * 64, ("tests/test_f.py",), 1, results, *facts)
        print(report.killed, report.planted, report.score)
        ```
    """

    unit: str
    module: str
    module_sha256: str
    evaluations: tuple[str, ...]
    baseline_passed: int
    results: tuple[MutantResult, ...]
    base: str
    dirty: bool
    python: str
    pytest: str
    packages_sha256: str
    timeout_s: float

    @property
    def planted(self) -> int:
        """int: Number of mutants run."""
        return len(self.results)

    @property
    def killed(self) -> int:
        """int: Number of mutants killed."""
        return sum(r.killed for r in self.results)

    @property
    def score(self) -> float:
        """float: Killed mutants as a share of planted ones (1.0 without mutants)."""
        return self.killed / self.planted if self.planted else 1.0


def _short(node: ast.AST, limit: int = 70) -> str:
    if isinstance(node, ast.If):  # the condition, not the whole block
        return "if " + _short(node.test, limit - 3)
    if isinstance(node, ast.While):
        return "while " + _short(node.test, limit - 6)
    text = " ".join(ast.unparse(node).split())
    return text if len(text) <= limit else text[: limit - 3] + "..."


def _negated_elsewhere(test: ast.expr) -> bool:
    """True if another operator already negates `test` (a ``not`` or one comparison)."""
    if isinstance(test, ast.UnaryOp) and isinstance(test.op, ast.Not):
        return True
    return (
        isinstance(test, ast.Compare)
        and len(test.ops) == 1
        and type(test.ops[0]) in _COMPARE
    )


def _alternatives(node: ast.AST) -> Iterator[tuple[str, Callable[[ast.AST], ast.AST]]]:
    """The mutations of one node: (operator, function that returns the changed node)."""
    if isinstance(node, ast.Compare):
        for k, op in enumerate(node.ops):
            if type(op) in _COMPARE:

                def swap(n: ast.AST, k: int = k) -> ast.AST:
                    assert isinstance(n, ast.Compare)
                    n.ops[k] = _COMPARE[type(n.ops[k])]()
                    return n

                yield "compare", swap
    elif isinstance(node, ast.BoolOp) and type(node.op) in _BOOL:

        def swap_bool(n: ast.AST) -> ast.AST:
            assert isinstance(n, ast.BoolOp)
            n.op = _BOOL[type(n.op)]()
            return n

        yield "boolean", swap_bool
    elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):

        def drop_not(n: ast.AST) -> ast.AST:
            assert isinstance(n, ast.UnaryOp)
            return n.operand

        yield "negation", drop_not
    elif isinstance(node, (ast.BinOp, ast.AugAssign)) and type(node.op) in _BINARY:

        def swap_bin(n: ast.AST) -> ast.AST:
            assert isinstance(n, (ast.BinOp, ast.AugAssign))
            n.op = _BINARY[type(n.op)]()
            return n

        yield "operator", swap_bin
    elif isinstance(node, (ast.If, ast.While)) and not _negated_elsewhere(node.test):

        def negate(n: ast.AST) -> ast.AST:
            assert isinstance(n, (ast.If, ast.While))
            n.test = ast.UnaryOp(op=ast.Not(), operand=n.test)
            return n

        yield "condition", negate
    elif isinstance(node, (ast.Continue, ast.Break)) or (
        isinstance(node, ast.Expr) and isinstance(node.value, ast.Call)
    ):
        yield "statement", lambda n: ast.Pass()
    elif isinstance(node, ast.Constant):
        value = node.value
        if isinstance(value, bool):
            yield "constant", lambda n: ast.Constant(not value)
        elif isinstance(value, (int, float)):
            yield "constant", lambda n: ast.Constant(value + 1)
    elif isinstance(node, ast.Raise):
        yield "raise", lambda n: ast.Pass()
    elif (
        isinstance(node, ast.Return)
        and node.value is not None
        and not (isinstance(node.value, ast.Constant) and node.value.value is None)
    ):
        yield "return", lambda n: ast.Return(value=ast.Constant(None))


def _sites(tree: ast.AST) -> Iterator[ast.AST]:
    """The nodes that may be mutated, in a fixed order.

    Annotations, docstrings (string constants are never mutated), ``__all__`` and
    the bodies of ``if TYPE_CHECKING:`` blocks are skipped.
    """

    def walk(node: ast.AST) -> Iterator[ast.AST]:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for child in (
                *node.decorator_list,
                *node.args.defaults,
                *node.args.kw_defaults,
            ):
                if child is not None:
                    yield from walk(child)
            for stmt in node.body:
                yield from walk(stmt)
            return
        if isinstance(node, ast.AnnAssign):
            if node.value is not None:
                yield from walk(node.value)
            return
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == "__all__" for t in node.targets
        ):
            return
        if isinstance(node, ast.If) and "TYPE_CHECKING" in ast.unparse(node.test):
            for stmt in node.orelse:
                yield from walk(stmt)
            return
        if isinstance(node, (ast.Import, ast.ImportFrom, ast.arg)):
            return
        yield node
        for child in ast.iter_child_nodes(node):
            yield from walk(child)

    yield from walk(tree)


def generate_mutants(source: str) -> list[Mutant]:
    """All mutants of a module, in source order.

    Args:
        source: The module's source code.

    Returns:
        list[Mutant]: One mutant per mutable node and operator. Mutations that leave
            the unparsed module unchanged are dropped.

    Raises:
        SyntaxError: If `source` does not parse.

    Examples:
        ```{python}
        from babregen.mutation import generate_mutants

        source = "def check(x):\\n    if x < 0 and x != -1:\\n        raise ValueError(x)\\n"
        for m in generate_mutants(source):
            print(m.id, m.line, m.operator, m.original, "->", m.mutated)
        ```
    """
    plan: list[tuple[int, int, int, int, str, str]] = (
        []
    )  # (site, alternative, line, end line, op, original)
    for s, node in enumerate(_sites(ast.parse(source))):
        line = getattr(node, "lineno", 0)
        end_line = getattr(node, "end_lineno", None) or line
        for a, (operator, _) in enumerate(_alternatives(node)):
            plan.append((s, a, line, end_line, operator, _short(node)))
    baseline = ast.unparse(ast.parse(source))
    mutants: list[Mutant] = []
    for s, a, line, end_line, operator, original in plan:
        tree = ast.parse(source)
        target = next(n for k, n in enumerate(_sites(tree)) if k == s)
        _, change = list(_alternatives(target))[a]
        changed = change(copy.deepcopy(target))
        _replace(tree, target, changed)
        ast.fix_missing_locations(tree)
        text = ast.unparse(tree)
        if text == baseline:
            continue
        mutant_id = f"M{len(mutants) + 1:03d}"
        diff = difflib.unified_diff(
            baseline.splitlines(),
            text.splitlines(),
            fromfile="original",
            tofile=mutant_id,
            n=2,
            lineterm="",
        )
        mutants.append(
            Mutant(
                id=mutant_id,
                line=line,
                end_line=end_line,
                operator=operator,
                original=original,
                mutated=_short(changed),
                diff="\n".join(diff) + "\n",
                source=text + "\n",
            )
        )
    return mutants


def _replace(tree: ast.AST, old: ast.AST, new: ast.AST) -> None:
    """Put `new` where `old` is in `tree` (in place)."""
    for parent in ast.walk(tree):
        for name, value in ast.iter_fields(parent):
            if value is old:
                setattr(parent, name, new)
                return
            if isinstance(value, list) and any(v is old for v in value):
                value[[v is old for v in value].index(True)] = new
                return
    raise ValueError("node not found")  # pragma: no cover - sites come from the tree


def _copy_repo(root: Path, unit: Unit, dest: Path) -> None:
    """Copy what the evaluations need: the sources, their test directories, the config.

    The sources are the top directory of the unit's module: the source directory, or in
    a flat layout (``source_dir = "."``) the package itself.
    """
    tops = {Path(unit.path).parts[0]} | {Path(e).parts[0] for e in unit.evaluations}
    for top in sorted(tops):
        src = root / top
        if src.is_dir():
            shutil.copytree(src, dest / top, ignore=_SKIP)
        elif src.is_file():
            shutil.copy2(src, dest / top)
    for name in _ROOT_FILES:
        if (root / name).is_file():
            shutil.copy2(root / name, dest / name)


def _verdict(tally: Tally, baseline: int) -> tuple[bool, str]:
    if tally.failed:
        return True, f"{tally.failed} failed"
    if tally.passed < baseline or tally.errors:
        return True, "error"
    return False, "survived"


def mutation_score(
    spec: RegenSpec,
    name: str | Unit,
    *,
    python: Path | None = None,
    max_mutants: int | None = None,
    timeout: float,
    progress: Callable[[MutantResult], None] | None = None,
) -> ScoreReport:
    """Run the unit's evaluations against every mutant of its module.

    Args:
        spec: The loaded spec.
        name: The unit, as a dotted module name, its unique suffix or a
            `babregen.Unit`.
        python: Interpreter for pytest. Defaults to ``<root>/.venv/bin/python`` if it
            exists, else the running interpreter.
        max_mutants: Run only the first `max_mutants` mutants (in source order).
            Defaults to all.
        timeout: Seconds one evaluation run may take; a slower mutant counts as
            killed. Positive and finite; there is no default (``--timeout`` of the
            command line defaults to 120).
        progress: Called with each result as soon as it is known.

    Returns:
        ScoreReport: The results, in source order.

    Raises:
        SpecError: If `name` matches no unit or more than one.
        ConfigurationError: If the unit declares no evaluation file, the evaluations do
            not all pass on the unchanged module, or `spec` is not in a git repository
            with a commit (the report records the base commit).
        ExternalToolError: If ``git`` is not installed.

    Examples:
        ```{python}
        import subprocess
        import sys
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import load_spec, make_sample_repo
        from babregen.mutation import mutation_score

        def git(root, *args):
            subprocess.run(
                ["git", "-c", "user.name=t", "-c", "user.email=t@example.org", *args],
                cwd=root, check=True, capture_output=True,
            )

        with TemporaryDirectory() as tmp:
            root = make_sample_repo(Path(tmp) / "demo")
            git(root, "init", "-q")
            git(root, "add", ".")
            git(root, "commit", "-q", "-m", "init")
            spec = load_spec(root)
            report = mutation_score(spec, "core.calc", python=Path(sys.executable), timeout=60)
            for r in report.results:
                print(r.mutant.id, r.mutant.original, "->", r.mutant.mutated, r.detail)
            print(f"{report.killed}/{report.planted}")
        ```
    """
    require_timeout(timeout, "--timeout")
    unit = name if isinstance(name, Unit) else resolve_unit(spec, name)
    if not unit.evaluations:
        raise ConfigurationError(f"{unit.name} declares no evaluation file")
    root = spec.root
    source_dir = spec.architecture.source_dir
    interpreter = resolve_python(root, python)
    base, dirty = head_state(
        root
    )  # the facts of the run; mutants are made from the tree
    py_version, pytest_version, packages = tool_versions(
        interpreter, source_dir, timeout
    )
    module_sha256 = sha256(root / unit.path)
    original = (root / unit.path).read_text(encoding="utf-8")
    mutants = generate_mutants(original)
    if max_mutants is not None:
        mutants = mutants[:max_mutants]
    tests = list(unit.evaluations)
    results: list[MutantResult] = []
    with tempfile.TemporaryDirectory(prefix="babregen-mutate-") as tmp:
        work = Path(tmp)
        _copy_repo(root, unit, work)
        # `evaluate`: a baseline that runs into the time limit is one error, no traceback
        baseline, _ = evaluate(
            work, tests, interpreter, source_dir, timeout, requires=unit.requires
        )
        if not accept(baseline, Tally(0, 0, 0)):
            raise ConfigurationError(
                f"the evaluations of {unit.name} do not pass on the unchanged module "
                f"({baseline.passed} passed, {baseline.failed} failed, "
                f"{baseline.errors} errors, {baseline.skipped} skipped)"
            )
        passed = baseline.passed
        target = work / unit.path
        for mutant in mutants:
            target.write_text(mutant.source, encoding="utf-8")
            try:
                tally, _ = run_pytest(
                    work,
                    tests,
                    interpreter,
                    source_dir,
                    timeout,
                    requires=unit.requires,
                )
                killed, detail = _verdict(tally, passed)
            except subprocess.TimeoutExpired:
                killed, detail = True, "timeout"
            result = MutantResult(mutant, killed, detail)
            results.append(result)
            if progress is not None:
                progress(result)
    return ScoreReport(
        unit.name,
        unit.path,
        module_sha256,
        tuple(tests),
        passed,
        tuple(results),
        base,
        dirty,
        py_version,
        pytest_version,
        packages,
        timeout,
    )


def score_markdown(report: ScoreReport) -> str:
    """The surviving mutants and the mutation score, as Markdown.

    Args:
        report: The result of `mutation_score`.

    Returns:
        str: A heading, the base commit and whether the working tree was dirty, the
            versions of Python and pytest, one table row per surviving mutant (the killed ones are only
            counted) and the line ``Mutation score: K/N (P %).``

    Examples:
        ```{python}
        from babregen.mutation import (
            MutantResult, ScoreReport, generate_mutants, score_markdown,
        )

        mutants = generate_mutants("def f(x):\\n    return x + 1\\n")
        results = (MutantResult(mutants[0], True, "1 failed"),
                   MutantResult(mutants[1], False, "survived"))
        facts = ("0" * 40, False, "3.14.0", "9.0.0", "0" * 64, 120.0)
        print(score_markdown(ScoreReport("pkg.f", "src/pkg/f.py", "0" * 64, ("t.py",), 1, results, *facts)))
        ```
    """
    lines = [
        f"# Mutation score: {report.unit}",
        "",
        (
            f"{report.baseline_passed} evaluations in {', '.join(report.evaluations)}, "
            f"{report.planted} mutants."
        ),
        "",
        (
            f"Base commit `{report.base}`, working tree "
            f"{'dirty (the mutants were made from it)' if report.dirty else 'clean'}; "
            f"Python {report.python}, pytest {report.pytest}."
        ),
        "",
    ]
    survivors = [r for r in report.results if not r.killed]
    if survivors:
        lines += [
            "## Surviving mutants",
            "",
            "| mutant | line | operator | original | mutated |",
            "|---|---:|---|---|---|",
        ]
        for r in survivors:
            m = r.mutant
            original = m.original.replace("|", "\\|")
            mutated = m.mutated.replace("|", "\\|")
            lines.append(
                f"| {m.id} | {m.line} | {m.operator} | `{original}` | `{mutated}` |"
            )
        lines.append("")
    lines.append(
        f"Mutation score: {report.killed}/{report.planted} "
        f"({100 * report.score:.0f} %)."
    )
    return "\n".join(lines)


def score_toml(report: ScoreReport) -> str:
    """The full result as TOML, one ``[[mutant]]`` table per mutant, for archiving.

    Args:
        report: The result of `mutation_score`.

    Returns:
        str: TOML text that starts with ``format = 1`` and has ``unit``, ``module``
            (relative to the root), ``module_sha256`` (of the module the mutants were made
            from), ``babregen_version``, ``base`` (the full SHA),
            ``dirty``, ``python``, ``pytest``, ``packages_sha256``, ``timeout_s``, ``evaluations``,
            ``baseline_passed``, ``planted``, ``killed`` and the mutants (each with ``end_line``
            and ``diff`` besides ``id``, ``line``, ``operator``, ``original``, ``mutated``,
            ``killed`` and ``detail``).

    Examples:
        ```{python}
        import tomllib

        from babregen.mutation import (
            MutantResult, ScoreReport, generate_mutants, score_toml,
        )

        mutants = generate_mutants("X = 1\\n")
        results = (MutantResult(mutants[0], True, "1 failed"),)
        facts = ("0" * 40, False, "3.14.0", "9.0.0", "0" * 64, 120.0)
        report = ScoreReport("pkg.x", "src/pkg/x.py", "0" * 64, ("t.py",), 1, results, *facts)
        print(tomllib.loads(score_toml(report))["killed"])
        ```
    """
    lines = [
        "format = 1",
        f"unit = {toml_string(report.unit)}",
        f"module = {toml_string(report.module)}",
        f"module_sha256 = {toml_string(report.module_sha256)}",
        f"babregen_version = {toml_string(__version__)}",
        f"base = {toml_string(report.base)}",
        f"dirty = {'true' if report.dirty else 'false'}",
        f"python = {toml_string(report.python)}",
        f"pytest = {toml_string(report.pytest)}",
        f"packages_sha256 = {toml_string(report.packages_sha256)}",
        f"timeout_s = {float(report.timeout_s)!r}",
        "evaluations = [" + ", ".join(toml_string(e) for e in report.evaluations) + "]",
        f"baseline_passed = {report.baseline_passed}",
        f"planted = {report.planted}",
        f"killed = {report.killed}",
        "",
    ]
    for r in report.results:
        m = r.mutant
        lines += [
            "[[mutant]]",
            f"id = {toml_string(m.id)}",
            f"line = {m.line}",
            f"end_line = {m.end_line}",
            f"operator = {toml_string(m.operator)}",
            f"original = {toml_string(m.original)}",
            f"mutated = {toml_string(m.mutated)}",
            f"diff = {toml_string(m.diff)}",
            f"killed = {'true' if r.killed else 'false'}",
            f"detail = {toml_string(r.detail)}",
            "",
        ]
    return "\n".join(lines)


def kills(
    spec: RegenSpec,
    unit: str,
    ids: Sequence[str],
    function: str,
    *,
    code: str = "",
    modules: Mapping[str, str] | None = None,
    python: Path | None = None,
    timeout: float,
) -> dict[str, str]:
    """Where one test function fails: the original, named mutants and other modules.

    The function runs alone in a copy of the repository. It runs twice on the unchanged
    module of the unit. If it fails there, nothing else is run.

    Args:
        spec: The loaded spec.
        unit: The unit, as a dotted module name or its unique suffix.
        ids: The mutants, by the ids of `generate_mutants` for the module as it is now.
        function: The test as ``path::name``, the path relative to the project root.
        code: Text to append to the file of the function in the copy, for a test that
            is not in the repository yet.
        modules: Further versions of the module, by a name of the caller's choice.
        python: Interpreter for pytest, as in `mutation_score`.
        timeout: Seconds one run may take. A run that takes longer fails.

    Returns:
        dict[str, str]: The output of pytest where the function fails and ``""`` where
            it passes, for ``original``, for each id and for each name of `modules`.

    Raises:
        SpecError: If `unit` matches no unit or more than one.
        ConfigurationError: If an id names no mutant of the module.

    Examples:
        ```{python}
        import sys
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import load_spec, make_sample_repo
        from babregen.mutation import kills

        with TemporaryDirectory() as tmp:
            spec = load_spec(make_sample_repo(Path(tmp) / "demo"))
            found = kills(
                spec, "core.calc", [], "tests/test_regen_eval_calc.py::test_more",
                code="\\ndef test_more():\\n    assert True\\n",
                python=Path(sys.executable), timeout=60,
            )
            print(found)
        ```
    """
    require_timeout(timeout, "--timeout")
    found = resolve_unit(spec, unit)
    root = spec.root
    interpreter = resolve_python(root, python)
    original = (root / found.path).read_text(encoding="utf-8")
    mutants = {m.id: m.source for m in generate_mutants(original)}
    if unknown := [ident for ident in ids if ident not in mutants]:
        raise ConfigurationError(f"{found.name} has no mutant {', '.join(unknown)}")
    with tempfile.TemporaryDirectory(prefix="babregen-kills-") as tmp:
        work = Path(tmp)
        _copy_repo(root, found, work)
        if code:
            test = work / function.split("::")[0]
            test.write_text(
                test.read_text(encoding="utf-8").rstrip("\n") + "\n\n\n" + code,
                encoding="utf-8",
            )

        def fails(source: str) -> str:
            (work / found.path).write_text(source, encoding="utf-8")
            tally, output = evaluate(
                work,
                [function],
                interpreter,
                spec.architecture.source_dir,
                timeout,
                requires=found.requires,
            )
            return "" if accept(tally, Tally(0, 0, 0)) else output or "failed"

        out = {"original": fails(original) or fails(original)}
        if not out["original"]:
            variants = {ident: mutants[ident] for ident in ids} | dict(modules or {})
            out |= {name: fails(source) for name, source in variants.items()}
    return out
