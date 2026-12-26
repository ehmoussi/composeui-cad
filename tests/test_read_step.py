"""Test STEP file reading."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from composeui_cad import Model, read_step

STEP_FILE = Path(__file__).parent / "data" / "step" / "screw.step"


def test_load_valid_step_file() -> None:
    model = read_step(STEP_FILE)
    assert isinstance(model, Model)


def test_missing_step_file_raises(tmp_path: Path) -> None:
    missing_file = tmp_path / "missing.step"
    with pytest.raises(ValueError, match="Failed to read"):
        read_step(missing_file)


def test_invalid_step_file_raises(tmp_path: Path) -> None:
    invalid_file = tmp_path / "invalid.step"
    invalid_file.write_text("Not a step file.")
    with pytest.raises(ValueError, match="Failed to read"):
        read_step(invalid_file)


@pytest.mark.skipif(sys.platform != "linux", reason="Linux dynamic loader behavior")
def test_load_without_ld_library_path() -> None:
    env = os.environ.copy()
    env.pop("LD_LIBRARY_PATH", None)
    result = subprocess.run(  # noqa: S603  # Interpreter and script are fixed.
        [
            sys.executable,
            "-c",
            (
                "import sys; from composeui_cad import Model, read_step; "
                "assert isinstance(read_step(sys.argv[1]), Model)"
            ),
            str(STEP_FILE.resolve()),
        ],
        capture_output=True,
        text=True,
        env=env,
        check=False,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
