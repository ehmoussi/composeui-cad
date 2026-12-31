"""Check what the comparison of two versions reports, and what it refuses."""

from __future__ import annotations

import subprocess
import sys
import weakref
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

import composeui_cad as cad
from scripts import measured_operations
from scripts.measure import (
    MARK,
    describe_changes,
    read_cachegrind_count,
    require_counts,
    run_module,
)
from scripts.measured_geometry import LIST_EDGES, LIST_EDGES_OF_TWICE, copy_parts

if TYPE_CHECKING:
    from collections.abc import Callable

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(
    ("before", "after", "change", "is_marked"),
    [
        pytest.param(1000, 1020, "+2.0%", False, id="same"),
        pytest.param(1000, 1040, "+4.0%", True, id="slower"),
        # Less work can also be work that the new version forgets.
        pytest.param(1000, 960, "-4.0%", True, id="faster"),
        pytest.param(None, 1000, "fails before", False, id="new"),
    ],
)
def test_changes_are_marked(
    before: int | None, after: int, change: str, *, is_marked: bool
) -> None:
    edges = {LIST_EDGES: 100, LIST_EDGES_OF_TWICE: 200}
    report = describe_changes({**edges, "read": before}, {**edges, "read": after})
    (line,) = (line for line in report.splitlines() if line.startswith("| read "))
    assert change in line
    assert (MARK in line) is is_marked
    assert report.count(MARK) == is_marked


@pytest.mark.parametrize(("twice", "is_marked"), [(205, False), (400, True)])
def test_quadratic_growth_is_marked(twice: int, *, is_marked: bool) -> None:
    # Both versions are the same, so only the growth can have a mark.
    counts = {LIST_EDGES: 100, LIST_EDGES_OF_TWICE: twice}
    report = describe_changes(counts, counts)
    assert (MARK in report.splitlines()[-1]) is is_marked


def test_operation_that_fails_now_is_refused() -> None:
    with pytest.raises(RuntimeError, match="cannot: read"):
        require_counts({"read": None, "fuse": 1000})


@pytest.mark.parametrize(
    ("code", "has_operation"), [(0, True), (measured_operations.MISSING, False)]
)
def test_missing_operation_is_told_apart(tmp_path: Path, code: int, *, has_operation: bool) -> None:
    (tmp_path / "operations.py").write_text(f"raise SystemExit({code})", encoding="utf-8")
    assert run_module("operations", tmp_path) == (has_operation, "")


def test_other_failure_is_not_a_missing_operation(tmp_path: Path) -> None:
    (tmp_path / "operations.py").write_text("raise ValueError('broken')", encoding="utf-8")
    with pytest.raises(RuntimeError, match="broken"):
        run_module("operations", tmp_path)


def test_cachegrind_counts_only_the_calls() -> None:
    events: list[str] = []

    def prepare() -> Callable[[], object]:
        events.append("prepare")

        def call() -> None:
            events.append("call")

        weakref.finalize(call, events.append, "release")
        return call

    operation = measured_operations.Operation(prepare, calls=2)
    measured_operations.run_for_cachegrind(
        operation, lambda: events.append("start"), lambda: events.append("stop")
    )
    before, counted, after = ["prepare"] * 3 + ["call"], ["call"] * 2, ["release"] * 3
    assert events == [*before, "start", *counted, "stop", *after]


def test_missing_counter_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    # No system has this call, as a virtual machine that has no counter.
    monkeypatch.setattr(
        measured_operations,
        "PERF_EVENT_OPEN",
        dict.fromkeys(measured_operations.PERF_EVENT_OPEN, 100_000),
    )
    with pytest.raises(OSError, match="No instruction counter"):
        measured_operations.InstructionCounter()


def test_cachegrind_count_is_read() -> None:
    count = 1_506_420_401
    assert read_cachegrind_count(f"==12== Cachegrind\n==12== I   refs:      {count:,}\n") == count
    with pytest.raises(RuntimeError, match="gave no count"):
        read_cachegrind_count("==12== Cachegrind\n")


def test_copied_parts_are_all_read(tmp_path: Path) -> None:
    source = ROOT / "tests/data/step/pairs.step"
    copies = tmp_path / "copies.step"
    copies.write_text(copy_parts(source.read_text(encoding="utf-8"), 2), encoding="utf-8")
    once, twice = cad.read_step(source), cad.read_step(copies)
    assert len(twice.parts) == 2 * len(once.parts)
    assert len(twice.list_edges()) == 2 * len(once.list_edges())


def test_package_of_another_version_is_refused(tmp_path: Path) -> None:
    result = subprocess.run(  # noqa: S603  # The arguments are fixed.
        [sys.executable, "-m", "scripts.measured_geometry", "--package", str(tmp_path)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    assert result.returncode != 0
    assert f"Expected the package of {tmp_path}" in result.stderr
