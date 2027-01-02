"""Test the installed package on Windows, with a software OpenGL.

``python scripts/test_windows_wheel.py [--gpu] [pytest arguments]``. ``--gpu`` uses the graphics
driver. Its card can change a pixel by one level between two images, which some tests refuse.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

TESTS = Path(__file__).resolve().parents[1] / "tests"
# The other files need `make`, a compiler, or Weston, or have nothing that runs on Windows.
FILES = [
    "test_display_data.py",
    "test_docs.py",
    "test_geometry_view.py",
    "test_measures.py",
    "test_model_lifetime.py",
    "test_namespace.py",
    "test_operations.py",
    "test_picking.py",
    "test_qt_platform.py",
    "test_qtcadwidget.py",
    "test_read_step.py",
]
# Mesa, a software OpenGL. The one of PySide6 is too old for OCCT.
MESA_URL = (
    "https://github.com/pal1000/mesa-dist-win/releases/download/26.3.3/"
    "mesa3d-26.3.3-release-msvc.7z"
)
MESA_SHA256 = "13e1eac06eae95235d9fc539479e76249aae620073db2a9f3724c25a4d92f48c"
# Python runs it first in each process. Windows then gives this library to Qt and to OCCT, which
# both ask for opengl32.dll, instead of its own one, which is too old without a graphics driver.
SITE_CUSTOMIZE = """
import ctypes, os
ctypes.WinDLL(os.environ["CAD_TEST_OPENGL"])
"""


def download_mesa(directory: Path) -> Path:
    """Download Mesa, check it, and return its OpenGL library."""
    archive = directory / "mesa.7z"
    urllib.request.urlretrieve(MESA_URL, archive)  # The address is fixed.
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    if digest != MESA_SHA256:
        msg = f"{MESA_URL} has the SHA-256 {digest}, not {MESA_SHA256}"
        raise SystemExit(msg)
    # The tar of Windows reads this format. Another one can come first in PATH.
    tar = Path(os.environ["SYSTEMROOT"], "System32", "tar.exe")
    subprocess.run([str(tar), "-xf", str(archive), "x64"], cwd=directory, check=True)  # noqa: S603
    return directory / "x64" / "opengl32.dll"


def main() -> int:
    """Run the tests on the installed package, and give the exit code of pytest."""
    arguments = sys.argv[1:]
    command = [sys.executable, "-m", "pytest", *(str(TESTS / name) for name in FILES)]
    if "--gpu" in arguments:
        arguments.remove("--gpu")
        return subprocess.call([*command, *arguments])  # noqa: S603  # The caller gives them.
    temporary = Path(tempfile.mkdtemp(prefix="cad-opengl-"))
    try:
        opengl = download_mesa(temporary)
        site = temporary / "site"
        site.mkdir()
        (site / "sitecustomize.py").write_text(SITE_CUSTOMIZE, encoding="utf-8")
        env = {
            **os.environ,
            "PYTHONPATH": str(site),
            "CAD_TEST_OPENGL": str(opengl),
            # Mesa could otherwise choose Direct3D.
            "GALLIUM_DRIVER": "llvmpipe",
        }
        return subprocess.call([*command, *arguments], env=env)  # noqa: S603
    finally:
        # Windows cannot delete a library that a child process still holds.
        shutil.rmtree(temporary, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
