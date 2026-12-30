"""Check the OCCT configuration that the Makefile builds and installs."""

from __future__ import annotations

import subprocess
from pathlib import Path
from shutil import which

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(("target", "install"), [("build-occt", False), ("install-occt", True)])
def test_occt_target_uses_egl(target: str, *, install: bool) -> None:
    make = which("make")
    assert make is not None
    result = subprocess.run(  # noqa: S603  # Targets come from the fixed parameter list.
        [make, "-n", "-o", "download-occt", target, "OCCT_CMAKE_ARGS=-DUSE_XLIB=ON"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    # CMake keeps the last value, and the viewer cannot use an OCCT build with GLX.
    assert result.stdout.rindex("-DUSE_XLIB=OFF") > result.stdout.rindex("-DUSE_XLIB=ON")
    assert ("cmake --install build/occt-egl" in result.stdout) is install
