"""Check the package isolation and the Wayland compositor of the test runner."""

from __future__ import annotations

import os
import socket
import subprocess
import sys
from pathlib import Path

import pytest

from composeui_cad import _core, _viewer
from scripts.test_backends import find_weston, stage_package, wayland_compositor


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
