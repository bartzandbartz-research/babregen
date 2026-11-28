# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""babregen: Regenerative Software tooling (stdlib only).

Chad Fowler's *Regenerative Software* treats code as disposable and the system's
knowledge as the asset. This package reads that knowledge from the tracked
``regen/`` tree of a repository and checks it against the source tree. It uses the
standard library only and never imports the modules it describes.

The command line is ``babregen [--root DIR] <command>`` (see `babregen.cli.main`);
the functions below are the programmatic interface. The judge of a candidate module
lives in `babregen.judge`, the driver that regenerates a unit with a local model in
`babregen.drivers`, and the mutation analysis that measures mutation score in
`babregen.mutation`; none is imported here.
"""

from importlib.metadata import PackageNotFoundError, version

from babregen.checks import (
    Finding,
    check_architecture,
    check_decisions,
    check_unit,
    run_checks,
)
from babregen.compact import compaction_report
from babregen.context import build_context, public_contract
from babregen.measures import (
    UnitMeasures,
    measure_units,
    measures_table,
    unit_measures,
)
from babregen.reports import (
    DeletionResult,
    deletion_test,
)
from babregen.sample import make_sample_repo
from babregen.scan import find_importers
from babregen.spec import (
    Alternative,
    Architecture,
    Consumer,
    Decision,
    IntentItem,
    RegenSpec,
    SpecError,
    Unit,
    find_repo_root,
    load_spec,
    resolve_unit,
)
from babregen.write import (
    Written,
    add_consumer,
    add_intent,
    new_decision,
    scaffold_unit,
    write_unit,
)

try:
    __version__ = version("babregen")
except PackageNotFoundError:  # pragma: no cover - running from an unbuilt tree
    __version__ = "0+unknown"

__all__ = [
    "Alternative",
    "Architecture",
    "Consumer",
    "Decision",
    "DeletionResult",
    "Finding",
    "IntentItem",
    "RegenSpec",
    "SpecError",
    "Unit",
    "UnitMeasures",
    "Written",
    "__version__",
    "add_consumer",
    "add_intent",
    "build_context",
    "check_architecture",
    "check_decisions",
    "check_unit",
    "compaction_report",
    "deletion_test",
    "find_importers",
    "find_repo_root",
    "load_spec",
    "make_sample_repo",
    "measure_units",
    "measures_table",
    "new_decision",
    "public_contract",
    "resolve_unit",
    "run_checks",
    "scaffold_unit",
    "unit_measures",
    "write_unit",
]
