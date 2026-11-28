# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The JSON documents of ``babregen check --format json``.

A check prints one document with the summary and the findings; records that do not load
print one with the error. Both carry the number of the format, which changes only with the
stability contract (``docs/schema.qmd``, "Stability contract").
"""

from __future__ import annotations

from pathlib import Path

from babregen.checks import Finding
from babregen.spec import RegenSpec, SpecError, hint

__all__ = ["FORMAT", "check_document", "error_document"]

FORMAT = 1
"""The number of the JSON format."""


def check_document(spec: RegenSpec, findings: list[Finding]) -> dict:
    """The document of a check: the format number, the summary and the findings.

    Args:
        spec: The loaded spec (its number of units goes into the summary).
        findings: The findings of `run_checks`, in the order of the text output.

    Returns:
        dict: ``format``, ``summary`` (``units``, ``errors``, ``warnings``) and
            ``findings``, each with ``path``, ``line``, ``level``, ``id``, ``message``
            and ``suggestion``; ``line`` and ``suggestion`` are None where there is none.
            The message does not hold the suggestion.

    Examples:
        ```{python}
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from babregen import load_spec, make_sample_repo, run_checks
        from babregen.jsonout import check_document

        with TemporaryDirectory() as tmp:
            spec = load_spec(make_sample_repo(Path(tmp) / "demo"))
            print(json.dumps(check_document(spec, run_checks(spec))))
        ```
    """
    errors = sum(f.level == "error" for f in findings)
    return {
        "format": FORMAT,
        "summary": {
            "units": len(spec.units),
            "errors": errors,
            "warnings": len(findings) - errors,
        },
        "findings": [
            {
                "path": f.path,
                "line": f.line,
                "level": f.level,
                "id": f.id,
                "message": f.message,
                "suggestion": f.suggestion,
            }
            for f in findings
        ],
    }


def error_document(exc: Exception, root: Path) -> dict:
    """The document of records that do not load: the format number and the error.

    Args:
        exc: The error that stopped the command (a `SpecError` or another user error).
        root: The repository root; a path below it is given relative to it.

    Returns:
        dict: ``format`` and ``error`` with ``path``, ``line``, ``message`` and
            ``suggestion``. The message is the text of the error without its path, line
            and suggestion; ``path`` is None for an error that names no file.

    Examples:
        ```{python}
        from pathlib import Path

        from babregen.jsonout import error_document
        from babregen.spec import SpecError

        print(error_document(SpecError("unknown unit 'u'"), Path("."))["error"])
        ```
    """
    path = getattr(exc, "path", None)
    line = getattr(exc, "line", None)
    suggestion = getattr(exc, "suggestion", None)
    message = str(exc)
    if isinstance(exc, SpecError):
        message = message.removesuffix(hint(suggestion))
        prefix = f"{path}:{line}: " if line else f"{path}: "
        if path is not None:
            message = message.removeprefix(prefix)
    shown = None
    if path is not None:
        try:
            shown = Path(path).resolve().relative_to(root.resolve()).as_posix()
        except ValueError:
            shown = str(path)
    return {
        "format": FORMAT,
        "error": {
            "path": shown,
            "line": line,
            "message": message,
            "suggestion": suggestion,
        },
    }
