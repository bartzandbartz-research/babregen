# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The planned changes of a study, carried out after its runs without moving a branch.

A change is ``changes/<name>.patch`` of the project, with paths relative to the project
root, and the plan names the units that it must make stale. For each change the patch is
applied in a scratch worktree of ``HEAD`` and committed there under the tag
``babregen-<study>-change-<name>``. ``<study>/change/<name>/stale.json`` notes that commit
and the units of the plan whose nodes it changes, and each unit that the plan names is
rebuilt once from the commit. `babregen.studyfacts.planned_changes` reads the results.
"""

from __future__ import annotations

import json
import shutil
from itertools import count
from pathlib import Path

import babregen._git as _git  # noqa: PLR0402 - the check reads "from babregen import" as the root package
from babregen._tools import ConfigurationError, write_atomic
from babregen.graph import changed_nodes, unit_nodes
from babregen.judge import checkout
from babregen.spec import RegenSpec, load_spec
from babregen.studyfacts import CHANGE_DIR, planned_changes
from babregen.studyplan import StudyPlan

__all__ = ["apply_change", "changes_left", "next_rebuild", "on_first_machine"]


def on_first_machine(root: Path) -> bool:
    """Whether this machine carries out the planned changes: the one that froze the study.

    Args:
        root: The project root.

    Returns:
        bool: True; a study runs on one machine.

    Examples:
        ```{python}
        from pathlib import Path

        from babregen.changes import on_first_machine

        print(on_first_machine(Path(".")))
        ```
    """
    return True


def changes_left(root: Path, study_dir: str, plan: StudyPlan) -> tuple[str, ...]:
    """The planned changes that are not carried out to the end, in the order of the plan.

    Args:
        root: The project root.
        study_dir: The study directory below the project root.
        plan: The plan of the study.

    Returns:
        tuple[str, ...]: Their names; none on a machine that does not carry them out.

    Raises:
        ConfigurationError: If a file of a change cannot be read.

    Examples:
        ```{python}
        from pathlib import Path

        from babregen.changes import changes_left
        from babregen.studyplan import Change, StudyPlan

        plan = StudyPlan(changes=(Change("1-outside"),))
        print(changes_left(Path("."), "no-study", plan))
        ```
    """
    if not on_first_machine(root):
        return ()
    return tuple(
        c["name"]
        for c in planned_changes(root / study_dir, plan)
        if c["stale"] is None or len(c["rebuilds"]) < len(c["expected"])
    )


def apply_change(root: Path, study_dir: str, plan: StudyPlan, name: str) -> str:
    """The commit that holds the change `name`, made once and noted with what it made stale.

    The patch of ``HEAD`` is applied to a scratch worktree, committed there without a
    hook and tagged; no branch and no file of the project changes but
    ``<study_dir>/change/<name>/stale.json``. A change that is noted already is not made
    again.

    Args:
        root: The project root.
        study_dir: The study directory below the project root.
        plan: The plan of the study.
        name: A change of the plan.

    Returns:
        str: The full SHA of the commit.

    Raises:
        ConfigurationError: If the patch does not apply or changes nothing, or git fails.
        SpecError: If the changed records do not load.

    Examples:
        ```{python}
        from babregen.changes import apply_change

        print(apply_change.__name__)  # it commits into the repository of a study
        ```
    """
    note = root / study_dir / CHANGE_DIR / name / "stale.json"
    if note.is_file():
        return str(json.loads(note.read_text(encoding="utf-8"))["commit"])
    patch, tag = (
        f"changes/{name}.patch",
        f"babregen-{Path(study_dir).name}-change-{name}",
    )
    with checkout(root, "HEAD") as tree:
        before = _nodes(tree, plan)
        # from the top with --directory: in a subfolder git apply would skip every path
        top = Path(_git.out(tree, "rev-parse", "--show-toplevel"))
        where = _git.prefix(tree)
        inside = [f"--directory={where}"] if where else []
        done = _git.run(top, "apply", "--index", *inside, str(tree / patch))
        if done.returncode != 0:
            raise ConfigurationError(f"{patch} does not apply: {done.stderr.strip()}")
        _git.out(
            tree,
            "-c",
            "core.hooksPath=/dev/null",
            "-c",
            "commit.gpgsign=false",
            "commit",
            "-q",
            "-m",
            f"chore(study): the planned change {name}",
        )
        made = _git.commit_of(tree)
        _git.out(tree, "update-ref", f"refs/tags/{tag}", made)
        after = _nodes(tree, plan)
    stale = [u for u in plan.units if changed_nodes(before[u], after[u])]
    note.parent.mkdir(parents=True, exist_ok=True)
    said = json.dumps({"commit": made, "stale": stale}) + "\n"
    write_atomic(note, said.encode("utf-8"))
    return made


def _nodes(tree: Path, plan: StudyPlan) -> dict[str, dict[str, str]]:
    spec = load_spec(tree)
    return {unit: unit_nodes(spec, unit) for unit in plan.units}


def next_rebuild(
    spec: RegenSpec, study_dir: str, plan: StudyPlan, name: str
) -> tuple[str, Path] | None:
    """The next unit of the change `name` to rebuild and its new run directory.

    What a stopped command left without a ``run.toml`` is removed.

    Args:
        spec: The records of the project.
        study_dir: The study directory below the project root.
        plan: The plan of the study.
        name: A change of the plan.

    Returns:
        tuple[str, Path] | None: The unit and the directory, which does not exist, or
            None if every unit that the plan names for the change has its result.

    Raises:
        ConfigurationError: If a file of the change cannot be read.

    Examples:
        ```{python}
        from babregen.changes import next_rebuild

        print(next_rebuild.__name__)  # it reads a study that a walk has frozen
        ```
    """
    study = spec.root / study_dir
    found = next(c for c in planned_changes(study, plan) if c["name"] == name)
    have = {r["unit"] for r in found["rebuilds"]}
    for unit in found["expected"]:
        if unit in have:
            continue
        directory = study / CHANGE_DIR / name
        stem = f"{spec.units[unit].source.stem}-full-seed{plan.limits.first_seed}"
        for left in directory.glob(f"{stem}-try*"):
            if not (left / "run.toml").is_file():
                shutil.rmtree(left)
        k = next(k for k in count(1) if not (directory / f"{stem}-try{k}").exists())
        return unit, directory / f"{stem}-try{k}"
    return None
