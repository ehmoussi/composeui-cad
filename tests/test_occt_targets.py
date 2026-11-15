"""Check which OCCT variants the Makefile builds and installs."""

from __future__ import annotations

import subprocess
from pathlib import Path
from shutil import which

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(
    ("target", "x11", "egl", "install"),
    [
        ("build-occt", True, True, False),
        ("build-occt-x11", True, False, False),
        ("build-occt-egl", False, True, False),
        ("install-occt", True, True, True),
        ("install-occt-x11", True, False, True),
        ("install-occt-egl", False, True, True),
    ],
)
def test_occt_target_variants(target: str, x11: bool, egl: bool, install: bool) -> None:
    make = which("make")
    assert make is not None
    result = subprocess.run(  # noqa: S603  # Targets come from the fixed parameter list.
        [make, "-n", "-o", "download-occt", target],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    assert ("-DUSE_XLIB=ON" in result.stdout) is x11
    assert ("-DUSE_XLIB=OFF" in result.stdout) is egl
    assert ("cmake --install build/occt --config Release" in result.stdout) is (install and x11)
    assert ("cmake --install build/occt-egl --config Release" in result.stdout) is (install and egl)
