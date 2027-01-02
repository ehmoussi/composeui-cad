"""Build the native extensions and test them on X11 and on Wayland."""

from __future__ import annotations

import argparse
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING, TextIO

if TYPE_CHECKING:
    from collections.abc import Generator

ROOT = Path(__file__).resolve().parents[1]
WAYLAND_TESTS = [
    "tests/test_docs.py::test_qt_window_page_works",
    "tests/test_docs.py::test_click_page_works",
    "tests/test_docs.py::test_labels_page_works",
    "tests/test_docs.py::test_composeui_page_works",
    "tests/test_memory.py::test_widget_keeps_no_memory",
    "tests/test_qtcadwidget.py",
    "tests/test_model_preparation.py",
    "tests/test_model_lifetime.py",
    "tests/test_geometry_view.py",
    "tests/test_labels.py",
    "tests/test_picking.py",
]
WESTON_TIMEOUT = 10
# AddressSanitizer finds a use of memory outside an object or after its release, UBSan an invalid
# operation, and the assertions of libstdc++ an index outside a container. All of them stop the
# process at the first error.
SANITIZER_FLAGS = (
    "-fsanitize=address,undefined -fno-sanitize-recover=undefined -fno-omit-frame-pointer"
    " -D_GLIBCXX_ASSERTIONS"
)
SANITIZER_ENV = {
    # - handle_segv: the tests check what a crash does to the process, so it must stay a SIGSEGV.
    # - handle_abort: show the callers of an assertion, also when pytest has its own handler.
    # - detect_leaks: Python and Qt keep memory until the end. tests/test_memory.py finds our leaks.
    "ASAN_OPTIONS": "handle_segv=0:handle_abort=2:detect_leaks=0",
    "UBSAN_OPTIONS": "print_stacktrace=1",
}
# What a process can write when it ends, after the report of pytest. nanobind lists the objects of
# the extensions that are still there.
ERROR_REPORT = re.compile("ERROR: AddressSanitizer|: runtime error: |nanobind: leaked")
# Several processes run each suite. All of them load this plugin.
WORKERS = 4
PLUGIN_NAME = "check_staged_package"
PLUGIN = """
import os
import pytest
from qtpy.QtCore import QCoreApplication, QEvent

@pytest.fixture(scope="session", autouse=True)
def check_package_and_platform(qapp):
    from composeui_cad import _core, _viewer
    for extension in (_core, _viewer):
        path = extension.__file__
        assert path.startswith(os.environ["CAD_TEST_PACKAGE"]), path
    assert qapp.platformName() == os.environ["QT_QPA_PLATFORM"], qapp.platformName()
    yield
    # pytest-qt deletes the widgets of a test in the event loop of a later one. After the last test,
    # its widgets would keep their models until the process ends.
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
"""
SITE_CUSTOMIZE = """
import sys
sys.meta_path[:] = [
    finder for finder in sys.meta_path
    if type(finder).__module__ != "_editable_skbc_composeui_cad"
]
"""


def run(
    command: list[str], *, env: dict[str, str] | None = None, stderr: TextIO | None = None
) -> None:
    """Run a command from the root of the repository, and stop if it fails."""
    subprocess.run(command, cwd=ROOT, env=env, stderr=stderr, check=True)  # noqa: S603


def build_extensions(prefix: Path, root: Path = ROOT, *, sanitize: bool = False) -> list[Path]:
    """Build the native extensions of a source tree against OCCT, and give their files.

    With ``sanitize``, they check their own memory, and need ``find_sanitizers`` to load.
    """
    config = prefix.resolve() / "lib/cmake/opencascade"
    if not (config / "OpenCASCADEConfig.cmake").is_file():
        msg = f"OCCT CMake package not found in {config}"
        raise FileNotFoundError(msg)
    nanobind_dir = subprocess.check_output(
        [sys.executable, "-m", "nanobind", "--cmake_dir"], text=True
    ).strip()
    build = root / ("build/test-memory-errors" if sanitize else "build/test-egl")
    options = ["-DCMAKE_BUILD_TYPE=Release"]
    if sanitize:
        options = [
            "-DCMAKE_BUILD_TYPE=RelWithDebInfo",
            f"-DCMAKE_CXX_FLAGS={SANITIZER_FLAGS}",
        ]
    run(
        [
            "cmake",
            "-S",
            str(root),
            "-B",
            str(build),
            "-DSKBUILD_PROJECT_NAME=composeui_cad",
            f"-DPython_EXECUTABLE={sys.executable}",
            f"-Dnanobind_DIR={nanobind_dir}",
            f"-DOpenCASCADE_DIR={config}",
            *options,
        ]
    )
    run(["cmake", "--build", str(build), "--config", "Release", "--parallel", "4"])
    extensions: list[Path] = []
    for name in ("_core", "_viewer"):
        found = list(build.glob(f"{name}.*.so"))
        if len(found) != 1:
            msg = f"Expected one native extension {name} in {build}, found {found}"
            raise RuntimeError(msg)
        extensions.append(found[0])
    return extensions


def find_sanitizers() -> str:
    """Give the libraries that a process must load first to use the checked extensions."""
    compiler = shutil.which("c++")
    if compiler is None:
        msg = "A C++ compiler is required"
        raise FileNotFoundError(msg)
    paths: list[str] = []
    # AddressSanitizer looks for the exceptions of libstdc++ when it starts, before Python loads it.
    for name in ("libasan.so", "libubsan.so", "libstdc++.so.6"):
        path = subprocess.check_output(  # noqa: S603  # The arguments are fixed.
            [compiler, f"-print-file-name={name}"], text=True
        ).strip()
        # The compiler gives the name alone when it does not have the library.
        if not Path(path).is_absolute():
            msg = f"{compiler} does not have {name}. The check of the memory needs GCC"
            raise FileNotFoundError(msg)
        paths.append(path)
    return " ".join(paths)


def stage_package(directory: Path, extensions: list[Path], root: Path = ROOT) -> None:
    """Make a package from links to the sources of a tree and to its extensions."""
    package = directory / "composeui_cad"
    package.mkdir(parents=True)
    sources = root / "src/composeui_cad"
    for source in sources.rglob("*.py"):
        target = package / source.relative_to(sources)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.symlink_to(source)
    # The web server refuses a file whose link leaves its folder, so link the folder.
    (package / "app/static").symlink_to(sources / "app/static")
    for extension in extensions:
        (package / extension.name).symlink_to(extension)
    (directory / "sitecustomize.py").write_text(SITE_CUSTOMIZE, encoding="utf-8")
    (directory / f"{PLUGIN_NAME}.py").write_text(PLUGIN, encoding="utf-8")


def find_weston() -> str:
    """Give the path of Weston, which the tests on Wayland need."""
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
    """Run pytest on several processes, and add to the coverage unless ``--no-cov`` is given.

    Fail also if a process reports a leak or a memory error when it ends.
    """
    command = [
        sys.executable,
        "-m",
        "pytest",
        *targets,
        "-p",
        PLUGIN_NAME,
        f"--numprocesses={WORKERS}",
        "--cov=src",
        "--cov-append",
        "--cov-report=",
        "--cov-fail-under=0",
        *pytest_args,
    ]
    with tempfile.TemporaryFile("w+", encoding="utf-8", errors="replace") as log:
        try:
            run(command, env=env, stderr=log)
        finally:
            log.seek(0)
            reports = log.read()
            sys.stderr.write(reports)
    # pytest ignores how its processes end, once their tests have passed.
    if ERROR_REPORT.search(reports):
        msg = "The tests passed, but a process reported a leak or an error when it ended"
        raise RuntimeError(msg)


def run_sanitized_tests(pytest_args: list[str], env: dict[str, str]) -> None:
    """Run the tests with the checked extensions."""
    arguments = [
        "--no-cov",
        # An error stops the process: pytest would lose its report if it captured it.
        "--capture=sys",
        # AddressSanitizer replaces malloc, so the count of the kept memory is always 0.
        "--ignore=tests/test_memory.py",
        # The browser would load AddressSanitizer too. tests/test_display_data.py checks the C++
        # code that the web view uses.
        "--ignore=tests/test_web.py",
        "--ignore=tests/test_web_labels.py",
        *pytest_args,
    ]
    run_tests(["tests"], arguments, {**env, **SANITIZER_ENV})


def main() -> None:
    """Build the extensions, run the tests, and report their coverage.

    All the tests run on X11, then the tests of the widgets on Wayland. With ``--sanitize``, the
    extensions check their own memory, and the tests run on X11 only, without the coverage.
    """
    parser = argparse.ArgumentParser()
    parser.add_argument("--occt", required=True, type=Path)
    parser.add_argument("--sanitize", action="store_true")
    args, pytest_args = parser.parse_known_args()
    weston = None if args.sanitize else find_weston()
    # Python skips cleanup on SIGTERM by default, which would leave Weston running.
    signal.signal(signal.SIGTERM, lambda signum, _frame: sys.exit(128 + signum))

    extensions = build_extensions(args.occt, sanitize=args.sanitize)
    with tempfile.TemporaryDirectory(prefix="composeui-cad-tests-") as temporary:
        temp = Path(temporary)
        package_root = temp / "package"
        stage_package(package_root, extensions)
        env = {
            **os.environ,
            "COVERAGE_FILE": str(temp / ".coverage"),
            "CAD_TEST_PACKAGE": str(package_root),
            "PYTHONPATH": str(package_root),
            "QT_QPA_PLATFORM": "xcb",
        }
        # The widget module must select EGL by itself.
        env.pop("QT_XCB_GL_INTEGRATION", None)
        if weston is None:  # with --sanitize
            env["LD_PRELOAD"] = find_sanitizers()
            run_sanitized_tests(pytest_args, env)
            return
        run_tests(["tests"], pytest_args, env)
        with wayland_compositor(weston) as compositor:
            wayland_env = {**env, **compositor, "QT_QPA_PLATFORM": "wayland"}
            # Without DISPLAY, nothing can fall back to X11.
            wayland_env.pop("DISPLAY", None)
            run_tests(WAYLAND_TESTS, pytest_args, wayland_env)
        run([sys.executable, "-m", "coverage", "report", "--show-missing"], env=env)


if __name__ == "__main__":
    main()
