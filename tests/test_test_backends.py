"""Check test backend isolation in child processes."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from composeui_cad import _core
from scripts.test_backends import stage_package


def test_staged_backend_is_used_by_child_process(tmp_path: Path) -> None:
    extension = Path(_core.__file__).resolve()
    stage_package(tmp_path, extension)
    env = os.environ.copy()
    env["PYTHONPATH"] = str(tmp_path)
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "import composeui_cad._core as core; print(core.__file__)",
        ],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    assert Path(result.stdout.strip()) == tmp_path / "composeui_cad" / extension.name
