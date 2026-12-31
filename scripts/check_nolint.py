"""Refuse a ``NOLINT`` that does not name its checks or give its reason: clang-tidy accepts it."""

from __future__ import annotations

import re
import sys
from pathlib import Path

COMMENT = re.compile(
    r"// NOLINT(?P<kind>NEXTLINE|BEGIN|END)?"
    r"(?P<checks>\([a-z][\w.-]*(,[a-z][\w.-]*)*\))?"
    r"(?P<reason>  # \w.*)?"
)
WRONG_FORM = "write one // NOLINT, // NOLINTNEXTLINE, // NOLINTBEGIN, or // NOLINTEND in a line"
MISSING_CHECKS = "name the checks, as in NOLINTNEXTLINE(misc-example), without * or spaces"
MISSING_REASON = "give the reason, as in NOLINTNEXTLINE(misc-example)  # Reason."
MISSING_COMMENT = "give the reason in a comment on the line above NOLINTBEGIN"


def find_missing_reason(comment: re.Match[str], line_above: str) -> str | None:
    """Return what to add if a ``NOLINT`` has no reason."""
    if comment["kind"] == "END":
        return None
    if comment["kind"] == "BEGIN":
        # clang-format cuts a reason after a long list of checks.
        has_reason = re.match(r"\s*// \w", line_above) and "NOLINT" not in line_above
        return None if has_reason else MISSING_COMMENT
    return MISSING_REASON if comment["reason"] is None else None


def find_error(line: str, line_above: str) -> str | None:
    """Return what is wrong with the ``NOLINT`` of a line, if it has one."""
    if "NOLINT" not in line:
        return None
    comment = COMMENT.search(line)
    if comment is None or line.count("NOLINT") > 1:
        return WRONG_FORM
    if comment["checks"] is None:
        return MISSING_CHECKS
    return find_missing_reason(comment, line_above)


def list_errors(path: Path) -> list[str]:
    """Return the errors of a C or C++ file, with their lines."""
    lines = path.read_text(encoding="utf-8").splitlines()
    errors = (find_error(line, above) for line, above in zip(lines, ["", *lines]))
    return [f"{path}:{number}: {error}" for number, error in enumerate(errors, 1) if error]


def main() -> None:
    """Check the files of the command line."""
    errors = [error for name in sys.argv[1:] for error in list_errors(Path(name))]
    if errors:
        sys.exit("\n".join(errors))


if __name__ == "__main__":
    main()
