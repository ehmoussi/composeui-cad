"""Build and test both native viewer variants with combined Python coverage."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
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
    def check_backend(self):
        from composeui_cad._core import render_backend
        assert render_backend == os.environ["CAD_TEST_BACKEND"], render_backend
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


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--x11-occt", required=True, type=Path)
    parser.add_argument("--egl-occt", required=True, type=Path)
    args, pytest_args = parser.parse_known_args()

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
        for backend, extension in extensions.items():
            package_root = temp / backend
            stage_package(package_root, extension)
            env["CAD_TEST_PACKAGE"] = str(package_root)
            env["CAD_TEST_BACKEND"] = backend
            env["PYTHONPATH"] = str(package_root)
            if backend == "egl":
                env["QT_XCB_GL_INTEGRATION"] = "xcb_egl"
            else:
                env.pop("QT_XCB_GL_INTEGRATION", None)
            targets = (
                ["tests"]
                if backend == "x11"
                else ["tests/test_qteglcadwidget.py", "tests/test_model_preparation.py"]
            )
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
        run([sys.executable, "-m", "coverage", "report", "--show-missing"], env=env)


if __name__ == "__main__":
    main()
