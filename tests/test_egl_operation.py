"""Exercise native operation and EGL restoration failures."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from composeui_cad.viewer import EglContextRestoreError


def test_context_restore_error_is_a_runtime_error() -> None:
    assert issubclass(EglContextRestoreError, RuntimeError)


def test_egl_restoration_reports_both_failures(tmp_path: Path) -> None:
    compiler = shutil.which("c++")
    assert compiler is not None
    source = Path(__file__).with_name("egl_operation_test.cpp")
    executable = tmp_path / "egl_operation_test"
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
