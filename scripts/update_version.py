"""Set or verify the release version of babregen.

``pyproject.toml`` is the single source of truth: ``babregen.__version__`` is read
from the installed metadata and the documentation reads the version through
``docs/pre-render.py``. This script therefore touches ``pyproject.toml`` only. It is
invoked by ``make release``.

Usage:
    python scripts/update_version.py --set 0.1.0     # write the release version
    python scripts/update_version.py --set 0.1.0 --dry-run
    python scripts/update_version.py --verify        # print the current version
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

PYPROJECT = Path(__file__).resolve().parent.parent / "pyproject.toml"
_VERSION_LINE = re.compile(r'^version\s*=\s*"([^"]+)"', re.MULTILINE)


def current_version(text: str) -> str:
    """Read the project version from the text of ``pyproject.toml``.

    Args:
        text: The file content.

    Returns:
        str: The value of the first top-level ``version`` key.

    Raises:
        ValueError: If no such key exists.
    """
    match = _VERSION_LINE.search(text)
    if match is None:
        raise ValueError("could not find the version line in pyproject.toml")
    return match.group(1)


def set_version(version: str, dry_run: bool = False) -> bool:
    """Write `version` into ``pyproject.toml``.

    Args:
        version: ``X.Y.Z``.
        dry_run: Report the change without writing it.

    Returns:
        bool: True if the file changed (or would change).

    Raises:
        ValueError: If `version` is not ``X.Y.Z`` or the version line is missing.
    """
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
        raise ValueError(f"invalid version '{version}': expected X.Y.Z")
    text = PYPROJECT.read_text(encoding="utf-8")
    current_version(text)
    updated, count = _VERSION_LINE.subn(f'version = "{version}"', text, count=1)
    if count != 1 or updated == text:
        print(f"pyproject.toml already at version {version}")
        return False
    if dry_run:
        print(f"[dry run] would set pyproject.toml version to {version}")
        return True
    PYPROJECT.write_text(updated, encoding="utf-8")
    print(f"set pyproject.toml version to {version}")
    return True


def main(argv: list[str] | None = None) -> int:
    """Entry point.

    Args:
        argv: Arguments without the program name. Defaults to ``sys.argv[1:]``.

    Returns:
        int: Exit code, 0 on success and 1 on an invalid version.
    """
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--set", metavar="X.Y.Z", dest="set_version")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--verify", action="store_true", help="print the version")
    args = parser.parse_args(argv)
    try:
        if args.set_version:
            set_version(args.set_version, dry_run=args.dry_run)
        else:
            print(current_version(PYPROJECT.read_text(encoding="utf-8")))
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
