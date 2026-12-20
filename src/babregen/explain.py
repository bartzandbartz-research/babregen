# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""What ``babregen help ID`` and ``babregen help example KIND`` print.

The texts are data: `EXPLANATIONS` holds one `Explanation` per check ID and `EXAMPLES` one
complete, commented record per record kind. Both use the names of the sample repository
(`babregen.make_sample_repo`), so that the tests can run them: the corrected fragment of
every explanation must load and leave the check clean of its ID, the wrong fragment
reproduces the ID in the sample repository (``commit:`` evidence needs git), and each example
loads with the strict loader and checks clean when it replaces the sample's own record. The
level and the condition of a check are not copied here; they are read from
`babregen.checks.CHECKS`. The wording of these texts is not part of the stability contract;
that every ID has an explanation is.
"""

from __future__ import annotations

from dataclasses import dataclass

from babregen.checks import CHECKS
from babregen.spec import SpecError, similar

__all__ = [
    "EXAMPLES",
    "EXPLANATIONS",
    "TEMPLATES",
    "Explanation",
    "example_text",
    "explain_text",
]


@dataclass(frozen=True)
class Explanation:
    """The explanation of one check ID: a wrong fragment, the corrected one and the fix.

    The fragments are written against the sample repository. Replacing `right` by `wrong`
    in `file` of the sample repository, after the edits of `setup`, gives a repository
    that reports the ID; `right` is what the file holds when it does not.

    Attributes:
        file: The repository-relative path of the file that holds the fragments.
        wrong: The fragment that triggers the check.
        right: The corrected fragment. It occurs in `file` of the sample repository after
            the edits of `setup`.
        fix: What the usual fix is, in a sentence or two.
        setup: Edits that the sample repository needs before the fragments apply, as
            ``(path, old, new)``; an empty `old` writes the whole file `path` as `new`.
            They are the same for the wrong and the right state.
        missing: Whether the wrong state is that `file` does not exist (then `wrong` only
            says so).

    Examples:
        ```{python}
        from babregen.explain import EXPLANATIONS

        print(EXPLANATIONS["EVAL03"].wrong)
        ```
    """

    file: str
    wrong: str
    right: str
    fix: str
    setup: tuple[tuple[str, str, str], ...] = ()
    missing: bool = False


_CALC = "src/samplepkg/core/calc.py"
_EVALS = "tests/test_regen_eval_calc.py"
_UNIT = "regen/units/core.calc.toml"
_ARCH = "regen/architecture.toml"
_DECISION = "regen/decisions/why-add.toml"
_RUN = "regen/runs/2026-01-01-calc/run.toml"
_EVIDENCE = "regen/evidence/2026-12-18-calc-c-1.toml"
_SEEN = (
    (
        _EVIDENCE,
        "",
        (
            'unit = "samplepkg.core.calc"\nintent = "C-1"\ndate = 2026-12-18\n'
            'origin = "a report of a user"\nstatement = "add(2, True) returned 3."\n'
            "review_after = 2099-01-01\n"
        ),
    ),
)
_SETTLED = (
    (
        _EVIDENCE,
        "",
        (
            'unit = "samplepkg.core.calc"\nintent = "C-1"\ndate = 2026-12-18\n'
            'origin = "a report of a user"\nstatement = "add(2, True) returned 3."\n'
            'status = "promoted"\nbecame = "C-1"\nsettled = 2026-12-19\n'
        ),
    ),
)
_SUGGESTION = "regen/suggestions/2026-12-18-calc.toml"
_DRAFTED = (
    (
        _SUGGESTION,
        "",
        (
            'unit = "samplepkg.core.calc"\ndate = 2026-12-18\n'
            'origin = "a local model"\nscope = "add"\n'
            'invariant = "add(x, 0) == x"\nreason = "zero is the identity"\n'
            'status = "suggested"\n'
        ),
    ),
)

# A second module of the package, imported by `calc`, for the checks about dependencies.
_OTHER = (
    "src/samplepkg/core/other.py",
    "",
    '"""Helper."""\n\n\ndef helper() -> int:\n    return 1\n',
)
_IMPORT_OTHER = (
    _CALC,
    '"""Calculator."""\n',
    '"""Calculator."""\n\nfrom samplepkg.core.other import helper\n',
)
_USE_OTHER = (_UNIT, "depends_on = []", 'depends_on = ["samplepkg.core.other"]')
# A finished record for `other`, so that a unit can depend on it.
_OTHER_UNIT = (
    "regen/units/core.other.toml",
    "",
    (
        'summary = "A helper."\npace = "fast"\npublic = ["helper"]\ndepends_on = []\n'
        f'evaluations = ["{_EVALS}"]\n\n[[intent]]\nid = "O-1"\nscope = "helper"\n'
        'invariant = "helper() == 1"\nreason = "a stable helper"\nevaluations = ["test_add"]\n'
    ),
)
# An archived run of the unit that judged the current bundle and module.
_RUN_RECORD = (
    _RUN,
    "",
    (
        'unit = "core.calc"\nstatus = "completed"\nstarted = "2026-01-01T00:00:00Z"\n\n'
        '[inputs]\nbundle_sha256 = "<sha256 of the current bundle>"\n'
        'module_sha256 = "<sha256 of the current module>"\n'
    ),
)

_INTENT = (
    "[[intent]]\n"
    'id = "C-1"\n'
    'scope = "add"\n'
    'invariant = "add(a, b) == a + b"\n'
    'reason = "arithmetic"\n'
    'evaluations = ["test_add"]\n'
    'decisions = ["why-add"]'
)
_MAIN_CONSUMER = (
    "[[consumers]]\n"
    'ref = "src/samplepkg/app/main.py"\n'
    'kind = "code"\n'
    'note = "sums values with add"'
)

EXPLANATIONS: dict[str, Explanation] = {
    "INTENT01": Explanation(
        _UNIT,
        "# no [[intent]] item in this record",
        _INTENT,
        "Write at least one [[intent]] item: scope, invariant, reason, and the "
        "evaluations that check it. Ask what a competent stranger would get wrong. "
        "`babregen add intent UNIT` appends the block.",
    ),
    "INTENT02": Explanation(
        _UNIT,
        "evaluations = []",
        'evaluations = ["test_add"]',
        "Name the test functions that check the invariant, or write the evaluation first "
        "and then name it. An invariant that no evaluation checks is a wish.",
    ),
    "COMPILE01": Explanation(
        _CALC,
        "def add(a: int, b: int) -> int",
        "def add(a: int, b: int) -> int:",
        "Repair the syntax error in the file the finding names. Until it parses, the "
        "tool cannot read its imports, so the other checks about the package are blind to it.",
    ),
    "COMPILE02": Explanation(
        _ARCH,
        "app = []",
        'app = ["core"]',
        "Either remove the import, or, if the dependency is wanted, allow it in "
        "[allowed] and say why in a decision record. Forbidden imports are how the "
        "layers erode.",
    ),
    "COMPILE03": Explanation(
        _ARCH,
        "# the subpackage 'extra' has no line here",
        "extra = []",
        "List the new subpackage in [allowed] with the subpackages it may import "
        "(none, here). Adding a subpackage is a deliberate architecture change.",
        setup=(
            ("src/samplepkg/extra/__init__.py", "", ""),
            (_ARCH, 'app = ["core"]\n', 'app = ["core"]\nextra = []\n'),
        ),
    ),
    "COMPILE04": Explanation(
        _ARCH,
        "known_cycles = []",
        'known_cycles = [["app", "core"]]',
        "Break the cycle by moving the shared part into a third subpackage. Only when "
        "the cycle is accepted for now, list the pair in known_cycles and record why.",
        setup=(
            ("src/samplepkg/core/back.py", "", "from samplepkg.app import main\n"),
            (_ARCH, "core = []", 'core = ["app"]'),
            (_ARCH, "known_cycles = []", 'known_cycles = [["app", "core"]]'),
        ),
    ),
    "COMPILE05": Explanation(
        "src/samplepkg/core/util.py",
        "# src/samplepkg/core/util.py does not exist",
        '"""Utilities."""',
        "The record regen/units/core.util.toml names the module samplepkg.core.util, "
        "which has no file. Create the module, or rename or delete the record.",
        setup=(
            ("src/samplepkg/core/util.py", "", '"""Utilities."""\n'),
            (
                "regen/units/core.util.toml",
                "",
                (
                    'summary = "Utilities."\npace = "fast"\npublic = []\n'
                    f'evaluations = ["{_EVALS}"]\n\n[[intent]]\nid = "U-1"\nscope = "util"\n'
                    'invariant = "nothing yet"\nreason = "placeholder"\n'
                    'evaluations = ["test_add"]\n'
                ),
            ),
        ),
        missing=True,
    ),
    "COMPILE06": Explanation(
        _UNIT,
        'public = ["ad"]',
        'public = ["add"]',
        "Correct the name (the finding names a similar one) or define it in the module. "
        "`public` is the contract of the unit and must name only what the module defines.",
    ),
    "COMPILE07": Explanation(
        _UNIT,
        "depends_on = []",
        'depends_on = ["samplepkg.core.other"]',
        "Add the imported module to depends_on, narrowed to module.name when the unit "
        "uses nothing else of it, or remove the import. The generator is told what the "
        "unit may use from depends_on only.",
        setup=(_OTHER, _IMPORT_OTHER, _USE_OTHER),
    ),
    "COMPILE08": Explanation(
        _UNIT,
        'depends_on = ["samplepkg.core.othr"]',
        'depends_on = ["samplepkg.core.other"]',
        "Correct the name (the finding names a similar one). An entry must name a module "
        "of the package, or a name that module defines.",
        setup=(_OTHER, _IMPORT_OTHER, _USE_OTHER),
    ),
    "EVAL01": Explanation(
        _UNIT,
        'evaluations = ["tests/test_regen_eval_cal.py"]',
        'evaluations = ["tests/test_regen_eval_calc.py"]',
        "Correct the path, or create the evaluation file. The paths are relative to the "
        "repository root.",
    ),
    "EVAL02": Explanation(
        _EVALS,
        "    assert add(2, 3) ==",
        "    assert add(2, 3) == 5",
        "Repair the syntax error. An evaluation that does not parse judges nothing.",
    ),
    "EVAL03": Explanation(
        _UNIT,
        'evaluations = ["test_ad"]',
        'evaluations = ["test_add"]',
        "Correct the name: the finding names a similar one when it exists. When no test "
        "has that name, the evaluation is missing: write the test, then name it.",
    ),
    "EVAL04": Explanation(
        _EVALS,
        "# no pytestmark in this file",
        "pytestmark = pytest.mark.regen",
        "Mark the file with a module-level `pytestmark = pytest.mark.regen`, or decorate "
        "every test with `@pytest.mark.regen`. The marker is what `make regen-eval` "
        "selects.",
    ),
    "EVAL05": Explanation(
        _EVALS,
        "from samplepkg.core.calc import add, _helper",
        "from samplepkg.core.calc import add",
        "Import only names that are in `public`: an evaluation binds to the boundary of "
        "the unit, not to its internals. If the name belongs to the contract, add it to "
        "`public`.",
    ),
    "PROV01": Explanation(
        _UNIT,
        'decisions = ["why-ad"]',
        'decisions = ["why-add"]',
        "Correct the id (the finding names a similar one), or write the decision record "
        "with `babregen add decision ID`. The id is the file name without `.toml`.",
    ),
    "PROV02": Explanation(
        _ARCH,
        'decisions = ["why-ad"]',
        'decisions = ["why-add"]',
        "Correct the id, or write the decision record that the architecture cites.",
        setup=((_ARCH, "decisions = []", 'decisions = ["why-add"]'),),
    ),
    "PROV03": Explanation(
        _DECISION,
        'evidence = ["file:src/samplepkg/core/calcs.py"]',
        'evidence = ["file:src/samplepkg/core/calc.py"]',
        "Correct the path, or drop the evidence if the file is gone for good. The path "
        "is relative to the repository root.",
    ),
    "PROV04": Explanation(
        _DECISION,
        'evidence = ["commit:0000000"]',
        'evidence = ["commit:4f2a9c1"]',
        "Use the abbreviated hash of a commit that is in this repository (`git log "
        "--oneline`). The right fragment shows a placeholder hash.",
        setup=(
            (
                _DECISION,
                'evidence = ["file:src/samplepkg/core/calc.py"]',
                'evidence = ["commit:4f2a9c1"]',
            ),
        ),
    ),
    "PROV05": Explanation(
        _DECISION,
        'evidence = ["fil:src/samplepkg/core/calc.py"]',
        'evidence = ["file:src/samplepkg/core/calc.py"]',
        "Start every reference with one of `file:`, `commit:`, `KB:` or `url:`.",
    ),
    "PROV06": Explanation(
        _DECISION,
        "review_after = 2020-01-01",
        "review_after = 2099-01-01",
        "Read the assumptions of the record. If they still hold, move review_after "
        "forward; if not, write a new decision and set this one to `superseded`.",
    ),
    "PROV07": Explanation(
        _DECISION,
        'status = "superseded"',
        'status = "active"',
        "An intent item rests on a decision that is no longer active. Cite the decision "
        "that replaced it, or restore the status if it was set by mistake.",
    ),
    "PROV08": Explanation(
        _RUN,
        'bundle_sha256 = "sha256 of the bundle of an earlier day"',
        'bundle_sha256 = "<sha256 of the current bundle>"',
        "The records changed after the newest archived run. Its verdict is evidence of "
        "its day only: regenerate the unit (`babregen run`) or score a candidate "
        "(`babregen score`) to get a run that judged the current bundle. Only a "
        'record with status = "completed", a unit that is the record stem of a '
        "unit and a hash under [inputs] is read; any other record that parses is "
        "ignored, and a started that is not YYYY-MM-DDTHH:MM:SSZ ranks it oldest.",
        setup=(_RUN_RECORD,),
    ),
    "PROV09": Explanation(
        _RUN,
        'module_sha256 = "sha256 of the module of an earlier day"',
        'module_sha256 = "<sha256 of the current module>"',
        "The module changed after the newest archived run replaced it. Run the "
        "regeneration or the scoring again. Only a record with status = "
        '"completed", a unit that is the record stem of a unit and a hash under '
        "[inputs] is read; any other record that parses is ignored, and a started "
        "that is not YYYY-MM-DDTHH:MM:SSZ ranks it oldest.",
        setup=(_RUN_RECORD,),
    ),
    "PROV10": Explanation(
        _RUN,
        "unit = core.calc",
        'unit = "core.calc"',
        "Repair the syntax of the run record, or restore it from git. The tool writes "
        "it, so a hand edit is the likely cause.",
        setup=((_RUN, "", 'unit = "core.calc"\n'),),
    ),
    "PROV11": Explanation(
        _EVIDENCE,
        'intent = "C-9"',
        'intent = "C-1"',
        "Name a unit by its dotted module name and one of its intent items by its id. "
        "If the item was removed, dismiss the record or point it to the item that "
        "replaced it.",
        setup=_SEEN,
    ),
    "PROV12": Explanation(
        _EVIDENCE,
        "review_after = 2020-01-01",
        "review_after = 2099-01-01",
        "Decide what the observation means. Promote it with a new intent item, a new "
        "evaluation or a new decision, dismiss it, or move review_after forward.",
        setup=_SEEN,
    ),
    "PROV13": Explanation(
        _EVIDENCE,
        "# no became key",
        'became = "C-1"',
        "Promote an observation with `babregen observe promote ID --became WHAT`, or "
        "with `babregen add intent UNIT --observation ID` for a new intent item. "
        "`became` names the id of an intent item, an evaluation, the id of a decision "
        "record, or the repair as commit:<sha> or url:<url>. An observation that became "
        "nothing is observed or dismissed.",
        setup=_SETTLED,
    ),
    "PROV14": Explanation(
        _SUGGESTION,
        'unit = "samplepkg.core.calcs"',
        'unit = "samplepkg.core.calc"',
        "Name the unit by its dotted module name. If the unit is gone, set the status of "
        "the suggestion to rejected or delete the record.",
        setup=_DRAFTED,
    ),
    "PROV15": Explanation(
        _SUGGESTION,
        'status = "accepted"',
        'status = "suggested"',
        "Accept a suggestion with `babregen add intent UNIT --suggestion ID`. The command "
        "appends the intent item to the unit record and then the status and `became` to "
        "the suggestion. A record that is suggested or rejected names nothing in `became`.",
        setup=_DRAFTED,
    ),
    "PROV16": Explanation(
        _EVIDENCE,
        "# no settled key",
        "settled = 2026-12-19",
        "Settle an observation with a command: `babregen observe promote ID --became "
        "WHAT` or `babregen observe dismiss ID --reason WHY`. The command appends the "
        "status, the date `settled` and the reason. A dismissed record gives a reason, "
        "and an observed record names neither `settled` nor `became`.",
        setup=_SETTLED,
    ),
    "PACE01": Explanation(
        _UNIT,
        "# no pace key",
        'pace = "fast"',
        "Give the unit a pace: fast, medium or slow. The policy of the pace in "
        "architecture.toml says what verification a change to it needs.",
    ),
    "PACE02": Explanation(
        _UNIT,
        'pace = "warp"',
        'pace = "fast"',
        "Use one of fast, medium or slow.",
    ),
    "PACE03": Explanation(
        _ARCH,
        "# no policy for fast",
        'fast = "evals"',
        "Add the missing line to [pace]: what verification a change at that pace needs. "
        "The bundle shows it to the generator.",
    ),
    "PACE04": Explanation(
        _UNIT,
        'pace = "slow"  # but it depends on samplepkg.core.other, whose pace is fast',
        'pace = "fast"',
        "A slow unit rests on a fast one, which may change under it. This is a risk and "
        "not an error: `check` passes and `check --strict` fails. Change one of the paces "
        "or remove the dependency, or accept the risk.",
        setup=(_OTHER, _IMPORT_OTHER, _USE_OTHER, _OTHER_UNIT),
    ),
    "DELETE01": Explanation(
        _UNIT,
        "# no [[consumers]] entry for src/samplepkg/app/main.py",
        _MAIN_CONSUMER,
        "Declare the file as a consumer, with a note that says what it relies on: "
        "`babregen add consumer UNIT REF`. A dependent that is not declared is outside "
        "the blast radius of a regeneration.",
    ),
    "DELETE02": Explanation(
        _UNIT,
        'ref = "docs/guides.qmd"',
        'ref = "docs/guide.qmd"',
        "Correct the path (`babregen add consumer` suggests a similar one), or delete the "
        "entry if the file is gone.",
    ),
    "DELETE03": Explanation(
        _UNIT,
        "public = []",
        'public = ["add"]',
        "A consumer uses a name that the unit does not promise. Add the name to `public` "
        "if it is part of the contract, or change the consumer.",
    ),
    "COMPACT01": Explanation(
        _ARCH,
        'app = ["core"]\nlegacy = []',
        'app = ["core"]',
        "Delete the line of the subpackage that no longer exists.",
    ),
    "COMPACT02": Explanation(
        _ARCH,
        'core = ["app"]',
        "core = []",
        "Delete the edge that no import uses: an allowed edge nobody needs is a "
        "dependency that a later import can use unnoticed.",
    ),
    "COMPACT03": Explanation(
        _ARCH,
        'known_cycles = [["app", "core"]]',
        "known_cycles = []",
        "Remove the pair: the cycle is gone, and the exception should go with it.",
    ),
    "COMPACT04": Explanation(
        _UNIT,
        'depends_on = ["samplepkg.core.other"]',
        "depends_on = []",
        "Remove the entry that the module no longer imports, or the generator is told "
        "of a dependency that does not exist.",
        setup=(_OTHER,),
    ),
    "COMPACT05": Explanation(
        _UNIT,
        'evaluations = ["test_add"]',
        'evaluations = ["test_add", "test_add_zero"]',
        "Name the test in the intent item it checks, or delete the test if it checks "
        "nothing that the records promise.",
        setup=(
            (
                _EVALS,
                "assert add(2, 3) == 5\n",
                "assert add(2, 3) == 5\n\n\ndef test_add_zero():\n    assert add(0, 0) == 0\n",
            ),
            (
                _UNIT,
                'evaluations = ["test_add"]',
                'evaluations = ["test_add", "test_add_zero"]',
            ),
        ),
    ),
    "COMPACT06": Explanation(
        _UNIT,
        "decisions = []",
        'decisions = ["why-add"]',
        "Cite the decision from the intent item it protects, or from `decisions` of "
        "architecture.toml; if nothing rests on it any more, set its status to `expired`.",
    ),
    "COMPACT07": Explanation(
        "docs/guide.qmd",
        "Use the calculator to add numbers.",
        "Use `samplepkg.core.calc` to add numbers.",
        "Delete the consumer entry if the file does not use the unit any more, or restore "
        "the reference if the file lost it by mistake.",
    ),
}
"""One `Explanation` per check ID of `babregen.checks.CHECKS`, in the order of that table.

The key is the ID, for example ``EVAL03``; ``babregen help ID`` prints the entry. Every ID
of the table has an entry, and a test pins that.
"""


def _indent(text: str) -> str:
    return "\n".join(
        f"    {line}" if line else "" for line in text.rstrip("\n").splitlines()
    )


def explain_text(check_id: str) -> str:
    """The explanation of one check ID, as ``babregen help`` prints it.

    The text names the level and the condition of the check, a fragment that triggers it, the
    corrected fragment and the usual fix. The ID is accepted in lower case.

    Args:
        check_id: A check ID, for example ``"EVAL03"``.

    Returns:
        str: The text, ending in a line feed.

    Raises:
        SpecError: If the ID is not one of `babregen.checks.CHECKS`; the error carries a
            similar ID when there is one.

    Examples:
        ```{python}
        from babregen.explain import explain_text

        print(explain_text("eval03"))
        ```
    """
    key = check_id.strip().upper()
    if key not in EXPLANATIONS:
        raise SpecError(
            f"unknown check ID '{check_id}' (the IDs are INTENT, COMPILE, EVAL, PROV, PACE, "
            "DELETE and COMPACT, each followed by two digits)",
            suggestion=similar(key, EXPLANATIONS),
        )
    level, condition = next((lv, c) for i, lv, c in CHECKS if i == key)
    entry = EXPLANATIONS[key]
    return (
        f"{key} ({level}): {condition}\n\n"
        f"Wrong, in {entry.file}:\n\n{_indent(entry.wrong)}\n\n"
        f"Right:\n\n{_indent(entry.right)}\n\n"
        f"Fix: {entry.fix}\n"
    )


EXAMPLES: dict[str, str] = {
    "architecture": '''\
# regen/architecture.toml: the compilation target of the package. `babregen check`
# compares it with the imports of the source tree. The names below are those of the
# sample repository (babregen.make_sample_repo).

package = "samplepkg"  # the top-level package
source_dir = "src"     # the directory that holds it, relative to the repository root

# Provenance of this file: ids of regen/decisions/<id>.toml.
decisions = ["why-add"]

# Where consumers are looked for: Python files below scan_dirs and the documents that
# doc_globs match. Without scan_dirs the default is src, tests and scripts.
scan_dirs = ["src", "tests", "scripts"]
doc_globs = ["docs/*.qmd"]

# Import cycles between subpackages that are accepted for now, as pairs. Empty is best.
known_cycles = []

# Prose fields are folded: wrap a paragraph over several lines, write no backslash. A line
# break and the blanks around it load as one space.
conventions = [
    """
    Every public function has a docstring that says what it returns and when it
    raises.""",
]
open_choices = [
    "the names of private helpers",
]

# Subpackage -> the subpackages it may import. Every subpackage and top-level module is
# listed, and the list matches the imports exactly.
[allowed]
"__init__" = []
core = []
app = ["core"]

# For every pace that a unit declares, what a change at that pace needs.
[pace]
fast = "ordinary tests and a clean babregen check"
slow = """
durable evaluations (pytest -m regen), a clean babregen check, and a decision record
for a change of the contract."""
''',
    "unit": '''\
# regen/units/core.calc.toml: the record of the unit samplepkg.core.calc. The file name is
# the unit name without the package; the module path follows from it
# (src/samplepkg/core/calc.py). The names are those of the sample repository.

# One paragraph: what the unit is for. Prose fields are folded, so a paragraph may be
# wrapped over several lines without a backslash.
summary = """
Adds numbers. The one function of the package that callers use to sum two integers;
everything else is a private helper."""
pace = "fast"                 # fast, medium or slow; the policy is in architecture.toml
public = ["add"]              # the contract: names the module must define
depends_on = []               # modules of the package the unit may import
evaluations = ["tests/test_regen_eval_calc.py"]  # the durable evaluation files
unit_tests = []               # tests that are coupled to the implementation
requires = []                 # executables the evaluations start, for example "node"

# Intent: what must stay true for any implementation, and why.
[[intent]]
id = "C-1"
scope = "add"
invariant = """
add(a, b) returns a + b for any two integers, whatever the implementation."""
reason = """
Callers sum values with it and rely on plain arithmetic."""
evaluations = ["test_add"]    # test functions in the evaluation files above
decisions = ["why-add"]       # ids of regen/decisions/<id>.toml

# Consumers: what depends on the unit and would notice its deletion. Say what each one
# relies on.
[[consumers]]
ref = "src/samplepkg/app/main.py"
kind = "code"                 # code, test, doc or external
note = "sums the values of a list with add"

[[consumers]]
ref = "docs/guide.qmd"
kind = "doc"
note = "teaches add to a reader"

# What the tree cannot show is an external consumer: ref = "<repo>:<path>" for a file of
# another repository, or free text for a scheduled run or a person.
''',
    "decision": '''\
# regen/decisions/why-add.toml: a decision record. The file name is the id that intent
# items cite (decisions = ["why-add"]). The names are those of the sample repository.

title = "Addition is provided by the package"  # what was decided, in one line
date = 2026-01-01
status = "active"       # active (the default), superseded or expired

# What forced the decision: an incident, a requirement, a measurement. Prose is folded:
# wrap it, write no backslash.
driver = """
A user asked for a function that sums two integers, and three scripts had their own
copy of it."""
decision = """
The package provides add(a, b) in samplepkg.core.calc and promises plain arithmetic.
The scripts call it instead of keeping a copy."""
approved_by = "maintainer"  # who stands behind the decision

# References: file:<path>, commit:<sha>, KB:<entry> or url:<url>.
evidence = ["file:src/samplepkg/core/calc.py"]

# What the decision rests on. When one of these stops holding, review the record.
assumes = [
    "callers sum integers only",
]
# review_after = 2027-06-01  # the check warns when this date has passed

# Rejected options, kept because negative knowledge is fragile.
[[alternatives]]
option = "keep a copy of the sum in every script"
rejected_because = """
the copies drift, and a fix would have to be made three times."""
''',
    "evidence": '''\
# regen/evidence/2026-12-18-calc-c-1.toml: an evidence record. It holds one observation
# about a unit: something a running system or a user showed. An observation is no
# authority. It enters no regeneration bundle. The names are those of the sample
# repository.

unit = "samplepkg.core.calc"   # the dotted module name of the unit
# The id of the intent item that the observation is about. Leave the key out when no
# intent item of the unit states the behaviour that was observed.
intent = "C-1"
date = 2026-12-18

# Where the observation comes from, and what was observed. Prose is folded: wrap it,
# write no backslash.
origin = "a report of a user of the command line"
statement = """
add(2, True) returned 3. The caller expected an error, because True is no number of
items."""

review_after = 2027-06-01    # the check warns when an observed record passes this date

# A record without a `status` line is observed. A person settles it with a command, which
# appends the lines below. `babregen observe promote ID --became WHAT` names what the
# observation became: an intent item, an evaluation, a decision record, or the repair as
# commit:<sha> or url:<url>. `babregen observe dismiss ID --reason WHY` says why nothing
# follows from it.
# status = "promoted"
# became = "C-2"
# settled = 2026-12-19
#
# A record that a tool wrote names the stable key of its signal, so that the tool writes
# the same signal once.
# signal = "run:5d8aa3152545e321"
''',
    "suggestion": '''\
# regen/suggestions/2026-12-18-calc.toml: a suggestion record. It holds one intent item that
# somebody suggests for a unit: a model, a tool or a person. A suggestion is no authority. It
# enters no regeneration bundle. The names are those of the sample repository.

unit = "samplepkg.core.calc"   # the dotted module name of the unit
date = 2026-12-18

# Who or what made the suggestion. For a model: its name and the hash of its prompt.
origin = "a local model, prompt sha256 0f3a"

# The three prose keys of an intent item, as suggested. Prose is folded: wrap it, write no
# backslash.
scope = "add"
invariant = """
add(x, 0) returns x for every number x."""
reason = """
Callers add an empty batch to a running total and expect the total to stay."""

# The status is suggested (the default), accepted or rejected, and it stands at the end of the
# file. A person accepts with `babregen add intent UNIT --suggestion ID`: the command appends
# the intent item to the unit record and the two lines below to this file. A person rejects
# by writing status = "rejected" here.
# status = "accepted"
# became = "C-2"
''',
}
"""One complete, commented, valid record for each record kind.

The keys are ``architecture``, ``unit``, ``decision``, ``evidence`` and ``suggestion``; ``babregen help example KIND`` prints
the entry. Each loads with the strict loader.
"""


TEMPLATES: dict[str, str] = {
    "agents": """\
# regen/agents.toml: the commands that the buttons of the graphical interface run for the
# coding (`babregen-slm start`, package babregen-slm). Only a person writes this file, in an
# editor; the browser has no form for a command line. A command runs only after you approved
# it once in a terminal: `babregen-slm start` asks for it and shows every
# argument in full, the working directory, the resolved program and the time limit, and a
# changed command, role or project needs a new approval.
#
# The command is a list of arguments. No shell is involved and nothing is expanded except the
# two words {brief} and {target}, which are replaced by paths below the project: {brief} is
# the brief of the role in the coding directory, and {target} is its proposals/ directory.
# The agent starts in the project root, without standard input, in a process group of its own.
# Its output is kept in a log that the page does not show until the coding is complete.

format = 1

[[agent]]
role = "coding-propose"                # writes a proposal for each run
argv = ["<program>", "<argument>", "Read {brief} and write the proposals below {target}."]
timeout_s = 900

[[agent]]
role = "coding-check"                  # a second agent that checks each proposal
argv = ["<program>", "<argument>", "Read {brief} and write the checks below {target}."]
timeout_s = 900

# The two agents of the gate have no entry: `gate assign`, `gate seal` and the agents that
# write the two proposals are run by an operator in a terminal, never by this interface,
# because whoever drew and sealed the proposals does not rate.
""",
}
"""Templates of files that are no record: what ``babregen help example`` prints for them."""


def example_text(kind: str) -> str:
    """The example record of a kind, as ``babregen help example`` prints it.

    Args:
        kind: ``"architecture"``, ``"unit"``, ``"decision"``, ``"evidence"`` or
            ``"suggestion"``.

    Returns:
        str: One complete TOML record with comments and folded prose. It uses the names of
            the sample repository and checks clean when it replaces the corresponding
            record there.

    Raises:
        SpecError: If `kind` is not one of the three kinds.

    Examples:
        ```{python}
        from babregen.explain import example_text

        print(example_text("decision"))
        ```
    """
    kinds = {**EXAMPLES, **TEMPLATES}
    if kind not in kinds:
        raise SpecError(
            f"unknown record kind '{kind}'; the kinds are {', '.join(kinds)}",
            suggestion=similar(kind, kinds),
        )
    return kinds[kind]
