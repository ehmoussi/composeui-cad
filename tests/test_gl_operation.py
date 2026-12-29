"""Exercise the failures of a native operation and of the restoration of its context."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from composeui_cad.viewer import ContextRestoreError


def test_context_restore_error_is_a_runtime_error() -> None:
    assert issubclass(ContextRestoreError, RuntimeError)


def test_context_restoration_reports_both_failures(tmp_path: Path) -> None:
    compiler = shutil.which("c++")
    assert compiler is not None
    source = Path(__file__).with_name("gl_operation_test.cpp")
    executable = tmp_path / "gl_operation_test"
    subprocess.run(  # noqa: S603  # Compiler and source are fixed by the test.
        [compiler, "-std=c++17", str(source), "-o", str(executable)],
        check=True,
        timeout=60,
    )
    subprocess.run(  # noqa: S603  # The executable was just compiled above.
        [str(executable)],
        check=True,
        timeout=10,
    )
