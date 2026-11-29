# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The JSON documents of ``babregen check --format json``.

A check prints one document with the summary and the findings; records that do not load
print one with the error. Both carry the number of the format, which changes only with the
stability contract (``docs/schema.qmd``, "Stability contract").
"""

from __future__ import annotations

import json
from pathlib import Path

from babregen.checks import Finding
from babregen.spec import SpecError, RegenSpec

FORMAT = 1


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
    errors = sum(1 for f in findings if f.level == "error")
    warnings = len(findings) - errors

    # Build findings list with exact key order: path, line, level, id, message, suggestion
    findings_list = [
        {
            "path": f.path,
            "line": f.line,
            "level": f.level,
            "id": f.id,
            "message": f.message,
            "suggestion": f.suggestion,
        }
        for f in findings
    ]

    # Build summary with exact key order: units, errors, warnings
    summary = {
        "units": len(spec.units),
        "errors": errors,
        "warnings": warnings,
    }

    # Return dict with exact key order: format, summary, findings
    return {
        "format": FORMAT,
        "summary": summary,
        "findings": findings_list,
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
    # Extract path, line, message, and suggestion from the exception
    if isinstance(exc, SpecError):
        path = exc.path
        line = exc.line
        suggestion = exc.suggestion
        # Message is the detail (without location info)
        message = exc.detail
    else:
        # For non-SpecError exceptions, path and line are None
        path = None
        line = None
        suggestion = None
        # Message is the full error text (str of exception)
        message = str(exc)

    # Handle path relative to root if it lies below it
    if path is not None:
        try:
            relative_path = path.relative_to(root)
            # Only convert to string if it's actually below root
            # If path is outside root, relative_to raises ValueError and we keep original
        except ValueError:
            # Path is outside root, keep as-is (absolute or unrelated)
            relative_path = path

        # If the path was successfully made relative, use that string representation
        if isinstance(relative_path, Path):
            path = str(relative_path)

    # Build error dict with exact key order: path, line, message, suggestion
    error = {
        "path": path,
        "line": line,
        "message": message,
        "suggestion": suggestion,
    }

    # Return dict with exact key order: format, error
    return {
        "format": FORMAT,
        "error": error,
    }
