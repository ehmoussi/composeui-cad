"""Test the check of the ``NOLINT`` comments, which ``make check-cpp`` runs."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from scripts.check_nolint import list_errors, main

if TYPE_CHECKING:
    from pathlib import Path


@pytest.mark.parametrize(
    "text",
    [
        "int a;",
        "// NOLINTNEXTLINE(misc-one)  # The library needs it.",
        "int a; // NOLINT(misc-one,cert-dcl37-c)  # The library needs it.",
        "// The library needs it.\n// NOLINTBEGIN(misc-one)\nint a;\n// NOLINTEND(misc-one)",
    ],
)
def test_explained_nolint_is_accepted(tmp_path: Path, text: str) -> None:
    path = tmp_path / "code.h"
    path.write_text(text, encoding="utf-8")
    assert list_errors(path) == []


@pytest.mark.parametrize(
    ("text", "line", "error"),
    [
        ("int a; // NOLINT", 1, "name the checks"),
        ("int a; // NOLINT  # The library needs it.", 1, "name the checks"),
        ("\n// NOLINTNEXTLINE(misc-*)  # The library needs it.", 2, "name the checks"),
        ("// NOLINTNEXTLINE(misc-one)", 1, "give the reason"),
        ("// NOLINTNEXTLINE(misc-one)  # ", 1, "give the reason"),
        ("int a;\n// NOLINTBEGIN(misc-one)", 2, "on the line above"),
        ("// ----\n// NOLINTBEGIN(misc-one)", 2, "on the line above"),
        ("int a; /* NOLINT(misc-one) */", 1, "write one // NOLINT"),
        (
            "/* NOLINT */ int a; // NOLINT(misc-one)  # The library needs it.",
            1,
            "write one // NOLINT",
        ),
    ],
)
def test_unexplained_nolint_is_refused(tmp_path: Path, text: str, line: int, error: str) -> None:
    path = tmp_path / "code.h"
    path.write_text(text, encoding="utf-8")
    (message,) = list_errors(path)
    assert message.startswith(f"{path}:{line}: ")
    assert error in message


def test_check_fails_for_a_wrong_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    good = tmp_path / "good.h"
    good.write_text("int a;", encoding="utf-8")
    wrong = tmp_path / "wrong.h"
    wrong.write_text("int a; // NOLINT", encoding="utf-8")
    monkeypatch.setattr("sys.argv", ["check_nolint", str(good)])
    main()
    monkeypatch.setattr("sys.argv", ["check_nolint", str(good), str(wrong)])
    with pytest.raises(SystemExit, match=r"wrong\.h:1: name the checks"):
        main()
