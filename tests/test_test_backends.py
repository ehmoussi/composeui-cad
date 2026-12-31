"""Check the package isolation and the Wayland compositor of the test runner."""

from __future__ import annotations

import os
import socket
import subprocess
import sys
from pathlib import Path

import pytest

from composeui_cad import _core, _viewer
from scripts.test_backends import find_weston, run_tests, stage_package, wayland_compositor

STEP_FILE = Path(__file__).parent / "data" / "step" / "screw.step"


def test_staged_package_is_used_by_child_process(tmp_path: Path) -> None:
    assert _core.__file__ is not None
    assert _viewer.__file__ is not None
    extensions = [Path(_core.__file__).resolve(), Path(_viewer.__file__).resolve()]
    stage_package(tmp_path, extensions)
    env = os.environ.copy()
    env["PYTHONPATH"] = str(tmp_path)
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "from composeui_cad import _core, _viewer, app; "
                "print(_core.__file__, _viewer.__file__, app.__file__, sep='\\n')"
            ),
        ],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    package = tmp_path / "composeui_cad"
    expected = [package / path.name for path in extensions] + [package / "app/__init__.py"]
    assert result.stdout.splitlines() == [str(path) for path in expected]


def test_missing_weston_is_reported(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("PATH", str(tmp_path))
    with pytest.raises(FileNotFoundError, match="Install the weston package"):
        find_weston()


def test_weston_start_failure_shows_its_log(tmp_path: Path) -> None:
    weston = tmp_path / "weston"
    weston.write_text("#!/bin/sh\necho 'no usable backend'\nexit 1\n", encoding="utf-8")
    weston.chmod(0o755)
    with (
        pytest.raises(RuntimeError, match="no usable backend"),
        wayland_compositor(str(weston)),
    ):
        pytest.fail("A compositor that did not start must not run tests")


def test_weston_stops_when_the_tests_fail() -> None:
    clients: list[socket.socket] = []

    def fail_tests() -> None:
        with wayland_compositor(find_weston()) as env:
            client = socket.socket(socket.AF_UNIX)
            client.settimeout(10)
            client.connect(str(Path(env["XDG_RUNTIME_DIR"]) / env["WAYLAND_DISPLAY"]))
            clients.append(client)
            msg = "tests failed"
            raise ValueError(msg)

    with pytest.raises(ValueError, match="tests failed"):
        fail_tests()
    # The connection ends only when the compositor's process does.
    with clients[0] as client:
        assert client.recv(1) == b""


def _run_last_test(directory: Path, *lines: str) -> None:
    """Run a test that reads a model, in its own pytest, on one process."""
    test = directory / "test_last.py"
    body = "\n    ".join([f"model = read_step({str(STEP_FILE)!r})", *lines])
    test.write_text(
        f"""
import ctypes
from composeui_cad import QtCadWidget, read_step

def test_last(qtbot):
    {body}
""",
        encoding="utf-8",
    )
    # pytest-xdist would take this pytest for a process of the suite.
    env = {name: value for name, value in os.environ.items() if "PYTEST" not in name}
    run_tests([str(test)], ["--no-cov", "--numprocesses=1"], env)


def test_leak_after_the_tests_is_an_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(RuntimeError, match="reported a leak"):
        _run_last_test(tmp_path, "ctypes.pythonapi.Py_IncRef(ctypes.py_object(model))")
    assert "CadModel" in capsys.readouterr().err


def test_widget_of_the_last_test_is_not_a_leak(tmp_path: Path) -> None:
    _run_last_test(
        tmp_path,
        "widget = QtCadWidget()",
        "qtbot.addWidget(widget)",
        "widget.set_model(model)",
        # The signal keeps the widget after the test, until Qt deletes it.
        "widget.clicked.connect(lambda: widget)",
    )
