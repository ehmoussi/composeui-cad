"""Build both native viewer variants, and test both on X11 and the EGL one on Wayland."""

from __future__ import annotations

import argparse
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Generator

ROOT = Path(__file__).resolve().parents[1]
EGL_TESTS = ["tests/test_qteglcadwidget.py", "tests/test_model_preparation.py"]
WESTON_TIMEOUT = 10
BOOTSTRAP = """
import os, sys
sys.path.insert(0, os.environ["CAD_TEST_PACKAGE"])
sys.meta_path[:] = [
    finder for finder in sys.meta_path
    if type(finder).__module__ != "_editable_skbc_composeui_cad"
]
import pytest
class BackendCheck:
    @pytest.fixture(scope="session", autouse=True)
    def check_backend(self, qapp):
        from composeui_cad._core import render_backend
        assert render_backend == os.environ["CAD_TEST_BACKEND"], render_backend
        assert qapp.platformName() == os.environ["QT_QPA_PLATFORM"], qapp.platformName()
raise SystemExit(pytest.main(sys.argv[1:], plugins=[BackendCheck()]))
"""
SITE_CUSTOMIZE = """
import sys
sys.meta_path[:] = [
    finder for finder in sys.meta_path
    if type(finder).__module__ != "_editable_skbc_composeui_cad"
]
"""


def run(command: list[str], *, env: dict[str, str] | None = None) -> None:
    subprocess.run(command, cwd=ROOT, env=env, check=True)  # noqa: S603


def build_backend(name: str, prefix: Path, nanobind_dir: str) -> Path:
    config = prefix.resolve() / "lib/cmake/opencascade"
    if not (config / "OpenCASCADEConfig.cmake").is_file():
        msg = f"OCCT CMake package not found in {config}"
        raise FileNotFoundError(msg)
    build = ROOT / "build" / f"test-{name}"
    run(
        [
            "cmake",
            "-S",
            str(ROOT),
            "-B",
            str(build),
            "-DSKBUILD_PROJECT_NAME=composeui_cad",
            f"-DPython_EXECUTABLE={sys.executable}",
            f"-Dnanobind_DIR={nanobind_dir}",
            f"-DOpenCASCADE_DIR={config}",
            f"-DCOMPOSEUI_CAD_USE_EGL={'ON' if name == 'egl' else 'OFF'}",
            "-DCMAKE_BUILD_TYPE=Release",
        ]
    )
    run(["cmake", "--build", str(build), "--config", "Release", "--parallel", "4"])
    extensions = list(build.glob("_core*.so"))
    if len(extensions) != 1:
        msg = f"Expected one native extension in {build}, found {extensions}"
        raise RuntimeError(msg)
    return extensions[0]


def stage_package(directory: Path, extension: Path) -> None:
    package = directory / "composeui_cad"
    package.mkdir(parents=True)
    for source in (ROOT / "src/composeui_cad").glob("*.py"):
        (package / source.name).symlink_to(source)
    (package / extension.name).symlink_to(extension)
    (directory / "sitecustomize.py").write_text(SITE_CUSTOMIZE, encoding="utf-8")


def find_weston() -> str:
    weston = shutil.which("weston")
    if weston is None:
        msg = "Weston is required to test native Wayland. Install the weston package"
        raise FileNotFoundError(msg)
    return weston


@contextmanager
def wayland_compositor(weston: str) -> Generator[dict[str, str]]:
    """Run a private headless Weston and yield the environment that selects it."""
    # A Unix socket path has a short limit, so do not nest this directory in another one.
    with tempfile.TemporaryDirectory(prefix="cad-wayland-") as temporary:
        runtime = Path(temporary)
        env = {"XDG_RUNTIME_DIR": temporary, "WAYLAND_DISPLAY": "composeui-cad"}
        log = runtime / "weston.log"
        with log.open("w", encoding="utf-8") as output:
            process = subprocess.Popen(  # noqa: S603  # The arguments are fixed.
                [
                    weston,
                    "--backend=headless-backend.so",
                    f"--socket={env['WAYLAND_DISPLAY']}",
                    "--width=1280",
                    "--height=1024",
                    "--idle-time=0",
                    "--no-config",
                ],
                env={**os.environ, **env},
                stdout=output,
                stderr=subprocess.STDOUT,
            )
        try:
            deadline = time.monotonic() + WESTON_TIMEOUT
            while not (runtime / env["WAYLAND_DISPLAY"]).is_socket():
                if process.poll() is not None or time.monotonic() > deadline:
                    msg = f"Weston did not start:\n{log.read_text(encoding='utf-8')}"
                    raise RuntimeError(msg)
                time.sleep(0.05)
            yield env
        finally:
            if process.poll() is not None:
                # The tests only show a lost connection: the log holds the cause.
                sys.stderr.write(
                    f"Weston exited with code {process.returncode}:\n"
                    f"{log.read_text(encoding='utf-8')}\n"
                )
            process.terminate()
            try:
                process.wait(timeout=WESTON_TIMEOUT)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


def run_tests(targets: list[str], pytest_args: list[str], env: dict[str, str]) -> None:
    run(
        [
            sys.executable,
            "-c",
            BOOTSTRAP,
            *targets,
            "--cov=src",
            "--cov-append",
            "--cov-report=",
            "--cov-fail-under=0",
            *pytest_args,
        ],
        env=env,
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--x11-occt", required=True, type=Path)
    parser.add_argument("--egl-occt", required=True, type=Path)
    args, pytest_args = parser.parse_known_args()
    weston = find_weston()
    # Python skips cleanup on SIGTERM by default, which would leave Weston running.
    signal.signal(signal.SIGTERM, lambda signum, _frame: sys.exit(128 + signum))

    nanobind_dir = subprocess.check_output(
        [sys.executable, "-m", "nanobind", "--cmake_dir"], text=True
    ).strip()
    extensions = {
        "x11": build_backend("x11", args.x11_occt, nanobind_dir),
        "egl": build_backend("egl", args.egl_occt, nanobind_dir),
    }
    with tempfile.TemporaryDirectory(prefix="composeui-cad-tests-") as temporary:
        temp = Path(temporary)
        env = os.environ.copy()
        env["COVERAGE_FILE"] = str(temp / ".coverage")
        env.pop("QT_XCB_GL_INTEGRATION", None)
        environments = {}
        for backend, extension in extensions.items():
            package_root = temp / backend
            stage_package(package_root, extension)
            environments[backend] = {
                **env,
                "CAD_TEST_PACKAGE": str(package_root),
                "CAD_TEST_BACKEND": backend,
                "PYTHONPATH": str(package_root),
                "QT_QPA_PLATFORM": "xcb",
            }
        run_tests(["tests"], pytest_args, environments["x11"])
        egl = environments["egl"]
        run_tests(EGL_TESTS, pytest_args, {**egl, "QT_XCB_GL_INTEGRATION": "xcb_egl"})
        with wayland_compositor(weston) as compositor:
            # Without DISPLAY, nothing can fall back to X11.
            egl.pop("DISPLAY", None)
            run_tests(EGL_TESTS, pytest_args, {**egl, **compositor, "QT_QPA_PLATFORM": "wayland"})
        run([sys.executable, "-m", "coverage", "report", "--show-missing"], env=env)


if __name__ == "__main__":
    main()
