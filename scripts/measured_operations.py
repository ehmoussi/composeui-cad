"""Run operations of the package in this process, and count their instructions."""

from __future__ import annotations

import argparse
import ctypes
import json
import os
import platform
import struct
import sys
from pathlib import Path
from typing import TYPE_CHECKING, NamedTuple

import composeui_cad

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

# perf_event_open has no function in the C library, only a number for each architecture.
PERF_EVENT_OPEN = {"x86_64": 298, "aarch64": 241}
HARDWARE = 0
INSTRUCTIONS = 1
# Count the threads that start later too, and neither the kernel nor the hypervisor.
INHERIT = 1 << 1
EXCLUDE_KERNEL = 1 << 5
EXCLUDE_HYPERVISOR = 1 << 6
CLOSE_ON_EXEC = 8
ATTRIBUTES_SIZE = 112
READ_FORMAT_OFFSET = 32
# The time that the counter was wanted, then the time that it counted
READ_TIMES = 1 << 0 | 1 << 1
# The exit code when the package does not have an operation
MISSING = 3
MISSING_ERRORS = (AttributeError, TypeError)


class Operation(NamedTuple):
    """An operation to count: ``prepare`` gives what one call runs, and is not counted."""

    prepare: Callable[[], Callable[[], object]]
    calls: int = 1


class InstructionCounter:
    """Count the instructions of this process, and of the threads that start after it."""

    def __init__(self) -> None:
        """Open the counter of the processor, or raise ``OSError``."""
        attributes = bytearray(ATTRIBUTES_SIZE)
        struct.pack_into("IIQ", attributes, 0, HARDWARE, ATTRIBUTES_SIZE, INSTRUCTIONS)
        flags = INHERIT | EXCLUDE_KERNEL | EXCLUDE_HYPERVISOR
        struct.pack_into("QQ", attributes, READ_FORMAT_OFFSET, READ_TIMES, flags)
        libc = ctypes.CDLL(None, use_errno=True)
        self._descriptor: int = libc.syscall(
            PERF_EVENT_OPEN[platform.machine()],
            (ctypes.c_char * ATTRIBUTES_SIZE).from_buffer(attributes),
            0,  # this process
            -1,  # on any processor
            -1,  # in no group
            CLOSE_ON_EXEC,
        )
        if self._descriptor < 0:
            code = ctypes.get_errno()
            raise OSError(code, f"No instruction counter: {os.strerror(code)}")

    def read(self) -> int:
        """Return the instructions since the counter was opened."""
        count, wanted_time, counted_time = struct.unpack("QQQ", os.read(self._descriptor, 24))
        if counted_time != wanted_time:
            msg = "The processor shared its counter with another program: measure again"
            raise RuntimeError(msg)
        return int(count)


def count_instructions(counter: InstructionCounter, operation: Operation) -> int:
    """Return the instructions of one call, after a first call that is not counted."""
    first, *calls = [operation.prepare() for _ in range(operation.calls + 1)]
    first()
    before = counter.read()
    for call in calls:
        call()
    return (counter.read() - before) // operation.calls


def count_if_present(counter: InstructionCounter, name: str, operation: Operation) -> int | None:
    """Return the instructions of one call, or ``None`` if the package lacks the operation."""
    try:
        return count_instructions(counter, operation)
    except MISSING_ERRORS as error:
        sys.stderr.write(f"Cannot {name}: {error}\n")
        return None


def run_for_cachegrind(
    operation: Operation, start: Callable[[], object], stop: Callable[[], object]
) -> None:
    """Run an operation once, then run the calls to count between ``start`` and ``stop``."""
    first, *calls = [operation.prepare() for _ in range(operation.calls + 1)]
    first()
    start()
    for call in calls:
        call()
    # The return releases the models, whose work changes by several percent for the same sources.
    stop()


def main(list_operations: Callable[[], Mapping[str, Operation]]) -> None:
    """Run one operation for Cachegrind, or count each one and write the counts as JSON."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--package", required=True, type=Path)
    parser.add_argument("--result", type=Path)
    parser.add_argument("--only")
    parser.add_argument("--cachegrind", type=Path)
    args = parser.parse_args()
    # The two versions must not both run the installed package.
    if args.package not in Path(composeui_cad.__file__).parents:
        msg = f"Expected the package of {args.package}, found {composeui_cad.__file__}"
        raise RuntimeError(msg)
    if args.only is not None:
        try:
            library = ctypes.CDLL(str(args.cachegrind))
            operation = list_operations()[args.only]
            run_for_cachegrind(operation, library.start_counting, library.stop_counting)
        except MISSING_ERRORS as error:
            sys.stderr.write(f"Cannot {args.only}: {error}\n")
            sys.exit(MISSING)
        return
    # It misses the threads that start before it.
    counter = InstructionCounter()
    counts = {
        name: count_if_present(counter, name, operation)
        for name, operation in list_operations().items()
    }
    args.result.write_text(json.dumps(counts), encoding="utf-8")
