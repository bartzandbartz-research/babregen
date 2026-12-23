# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""What ``gate prepare`` and ``coding prepare`` ask of a study before they open a directory.

A gate and a coding commit by themselves, and only their own files. In the study that
``regen/ui.toml`` names they therefore start after its machine part: after the runs are
reproduced and after the archive is committed. The interface refuses the two steps before
that, and these commands refuse with the same rule (`babregen.studyfacts.reviews_wait`).
"""

from __future__ import annotations

from pathlib import Path

import babregen.studyfacts as status
import babregen.studyplan as config
from babregen._tools import ConfigurationError
from babregen.spec import RegenSpec

__all__ = ["MACHINE_COMMIT", "after_machine_part"]

MACHINE_COMMIT = "study: controls, mutation analysis, canary, runs and reproduction"
"""The message of the commit of the machine part, as the refusal and the tutorial type it."""


def after_machine_part(spec: RegenSpec, directory: Path | str, what: str) -> None:
    """Refuse the start of `what` in the study while its machine part is open.

    A directory outside the study directory of ``regen/ui.toml``, and a project without a
    study, are not asked: the order is a rule of a study.

    Args:
        spec: The loaded records of the project.
        directory: The review directory that the command would open.
        what: ``"gate"`` or ``"coding"``, for the message.

    Raises:
        ConfigurationError: If the directory lies in the study and a run of the study is
            not reproduced, or a file of its machine part is not committed.
    """
    ui = config.load_ui(spec.root)
    study = ui.study_dir
    if not study:
        return
    root = spec.root.resolve()
    if not Path(directory).resolve().is_relative_to(root / study):
        return
    waits, changed = status.reviews_wait(spec.root, study, ui.plan)
    if waits == "runs":
        raise ConfigurationError(
            f"{directory} lies in the study {study}, and the {what} of a study starts "
            "after its machine part: it commits by itself, and a commit before the last "
            "run gives the runs another base commit than the controls. The runs of the "
            "study are not all reproduced. First end the runs, run `babregen rescore "
            f"{study} --out {study}/rescore` and commit the machine part. Nothing was "
            "written."
        )
    if waits == "commit":
        files = "1 file is" if len(changed) == 1 else f"{len(changed)} files are"
        raise ConfigurationError(
            f"{directory} lies in the study {study}, whose machine part is not "
            f"committed: {files} new or changed, the first is {changed[0]}. The {what} "
            "commits only its own files, so an archive that is not committed now stays "
            "out of the history of the study. Commit it first: `git add "
            f'{study} && git commit -m "{MACHINE_COMMIT}"`. Nothing was written.'
        )
