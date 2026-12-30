"""Compare the work of the current sources with the one of the commit where their branch starts."""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import TYPE_CHECKING

from scripts.measured_geometry import LIST_EDGES, LIST_EDGES_OF_TWICE, list_operations
from scripts.measured_operations import MISSING
from scripts.test_backends import ROOT, build_extensions, stage_package

if TYPE_CHECKING:
    from collections.abc import Mapping

    from typing_extensions import TypeAlias

    # None for an operation that fails: the older version can lack what it uses
    Counts: TypeAlias = Mapping[str, "int | None"]

OUTPUT = ROOT / "build/measure"
REPORT = OUTPUT / "report.md"
GEOMETRY = "scripts.measured_geometry"
WIDGET = "scripts.measured_widget"
ROUNDS = 3
# The same sources differ by about 1%.
ALLOWED_CHANGE = 0.03
# Twice the parts are twice the work, or four times for a loop in a loop.
ALLOWED_GROWTH = 3
CACHEGRIND_PROCESSES = 4
CACHEGRIND = (
    "valgrind",
    "--tool=cachegrind",
    "--cache-sim=no",
    "--instr-at-start=no",
    "--cachegrind-out-file=/dev/null",
)
CACHEGRIND_SOURCE = """
#include <valgrind/cachegrind.h>
#ifndef CACHEGRIND_START_INSTRUMENTATION
#error "Valgrind 3.22 or newer is required"
#endif
void start_counting(void) { CACHEGRIND_START_INSTRUMENTATION; }
void stop_counting(void) { CACHEGRIND_STOP_INSTRUMENTATION; }
"""
MARK = " **<--**"


def format_count(count: int) -> str:
    """Return a number of instructions in millions."""
    return f"{count / 1e6:,.2f} M"


def describe_changes(before: Counts, after: Mapping[str, int]) -> str:
    """Return a Markdown table of the two versions, with a mark on what someone must look at."""
    lines = ["| Operation | Before | After | Change |", "| --- | ---: | ---: | ---: |"]
    for name, count in after.items():
        old_count = before[name]
        if old_count is None:
            lines.append(f"| {name} | - | {format_count(count)} | fails before |")
            continue
        change = count / old_count - 1
        mark = MARK if abs(change) > ALLOWED_CHANGE else ""
        lines.append(
            f"| {name} | {format_count(old_count)} | {format_count(count)} | {change:+.1%}{mark} |"
        )
    growth = after[LIST_EDGES_OF_TWICE] / after[LIST_EDGES]
    mark = MARK if growth > ALLOWED_GROWTH else ""
    lines += ["", f"Twice the parts take {growth:.1f} times the work to list the edges.{mark}"]
    return "\n".join(lines) + "\n"


def require_counts(counts: Counts) -> dict[str, int]:
    """Return the counts of the current sources, which must have every operation."""
    found = {name: count for name, count in counts.items() if count is not None}
    if missing := counts.keys() - found.keys():
        msg = f"The current sources cannot: {', '.join(sorted(missing))}"
        raise RuntimeError(msg)
    return found


def export_commit(commit: str) -> Path:
    """Write the sources of a commit in a directory, which keeps its build for the next time."""
    # A build works only for the version of Python that made it.
    directory = OUTPUT / f"{commit}-{sys.implementation.cache_tag}"
    if directory.is_dir():
        return directory
    shutil.rmtree(OUTPUT, ignore_errors=True)  # the sources of an older commit
    partial = OUTPUT / "partial"
    partial.mkdir(parents=True)
    archive = OUTPUT / "sources.tar"
    run_git("archive", "--output", str(archive), commit)
    shutil.unpack_archive(archive, partial)
    return partial.rename(directory)


def run_git(*arguments: str) -> str:
    """Run Git in the repository, and return what it prints."""
    return subprocess.check_output(["git", *arguments], cwd=ROOT, text=True).strip()  # noqa: S603, S607


def run_module(
    module: str, package: Path, *arguments: str, prefix: tuple[str, ...] = ()
) -> tuple[bool, str]:
    """Run a module of operations. Return whether the package has them, and the messages."""
    env = {
        **os.environ,
        "PYTHONPATH": str(package),
        "PYTHONHASHSEED": "0",
        # Else only the first run compiles the package, and Cachegrind counts it.
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    result = subprocess.run(  # noqa: S603
        [*prefix, sys.executable, "-m", module, "--package", str(package), *arguments],
        cwd=ROOT,
        env=env,
        stderr=subprocess.PIPE,
        text=True,
        check=False,
    )
    if result.returncode not in {0, MISSING}:
        msg = f"{module} failed:\n{result.stderr}"
        raise RuntimeError(msg)
    return result.returncode == 0, result.stderr


def count_with_processor(package: Path) -> dict[str, int | None]:
    """Return the instructions of one call of each operation, counted by the processor."""
    counts: dict[str, int | None] = {}
    for module in (GEOMETRY, WIDGET):
        result = package / "counts.json"
        _, messages = run_module(module, package, "--result", str(result))
        sys.stderr.write(messages)
        counts.update(json.loads(result.read_text(encoding="utf-8")))
    return counts


def keep_lowest(rounds: list[dict[str, int | None]]) -> dict[str, int | None]:
    """Return the lowest count of each operation, the one that other work disturbs least."""
    return {
        name: min((count for counts in rounds if (count := counts[name]) is not None), default=None)
        for name in rounds[0]
    }


def read_cachegrind_count(messages: str) -> int:
    """Return the instructions that Cachegrind counted."""
    found = re.search(r"I\s+refs:\s+([\d,]+)", messages)
    if found is None:
        msg = f"Cachegrind gave no count:\n{messages}"
        raise RuntimeError(msg)
    return int(found[1].replace(",", ""))


def build_cachegrind_library(directory: Path) -> Path:
    """Build the functions that tell Cachegrind which part of a process to count."""
    source, library = directory / "cachegrind.c", directory / "cachegrind.so"
    source.write_text(CACHEGRIND_SOURCE, encoding="utf-8")
    subprocess.run(  # noqa: S603
        ["cc", "-shared", "-fPIC", "-o", str(library), str(source)],  # noqa: S607
        check=True,
    )
    return library


def count_with_cachegrind(packages: list[Path]) -> list[dict[str, int | None]]:
    """Return the instructions of one call of each operation without a display, in each version.

    Cachegrind simulates the processor, so other processes do not change its counts.
    """
    with tempfile.TemporaryDirectory() as temporary:
        directory = Path(temporary)
        operations = list_operations(directory)
        library = build_cachegrind_library(directory)

        def count(package: Path, name: str) -> int | None:
            has_operation, messages = run_module(
                GEOMETRY,
                package,
                "--only",
                name,
                "--cachegrind",
                str(library),
                prefix=CACHEGRIND,
            )
            if not has_operation:
                sys.stderr.write(messages)
                return None
            return read_cachegrind_count(messages) // operations[name].calls

        with ThreadPoolExecutor(CACHEGRIND_PROCESSES) as pool:
            runs = [
                {name: pool.submit(count, package, name) for name in operations}
                for package in packages
            ]
            return [{name: found.result() for name, found in run.items()} for run in runs]


def main() -> None:
    """Build the two versions, count their instructions, and write the report."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--occt", required=True, type=Path)
    parser.add_argument("--base", default="origin/main")
    parser.add_argument("--cachegrind", action="store_true")
    args = parser.parse_args()
    commit = run_git("merge-base", "HEAD", args.base)
    trees = [export_commit(commit), ROOT]
    with tempfile.TemporaryDirectory(prefix="composeui-cad-measure-") as temporary:
        packages = [Path(temporary) / name for name in ("before", "after")]
        for tree, package in zip(trees, packages):
            stage_package(package, build_extensions(args.occt, tree), tree)
        if args.cachegrind:
            before, after = count_with_cachegrind(packages)
        else:
            # One version after the other, so that a change of the machine reaches both.
            rounds = [
                [count_with_processor(package) for package in packages] for _ in range(ROUNDS)
            ]
            before, after = (keep_lowest(list(counts)) for counts in zip(*rounds))
    changes = describe_changes(before, require_counts(after))
    report = (
        f"## Instructions, compared with {commit[:7]}\n\n{changes}\n"
        "Correct each mark, or explain it in the pull request.\n"
    )
    REPORT.write_text(report, encoding="utf-8")
    sys.stdout.write(f"\n{report}")


if __name__ == "__main__":
    main()
