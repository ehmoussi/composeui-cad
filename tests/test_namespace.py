"""Check the namespace of the package, as in ``import composeui_cad as cad``."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

import composeui_cad as cad
from composeui_cad.app import view
from composeui_cad.qtcadwidget import QtCadWidget

STEP_FILE = Path(__file__).parent / "data" / "step" / "screw.step"
# Each child process hides an optional package, as if it was not installed.
HIDE = """
import sys

class Hidden:
    def find_spec(self, name, path=None, target=None):
        if name.partition(".")[0] == sys.argv[1]:
            raise ModuleNotFoundError(f"No module named {name!r}", name=name)

sys.meta_path.insert(0, Hidden())
import composeui_cad as cad
"""


def _run_child(script: str, *arguments: str) -> None:
    result = subprocess.run(  # noqa: S603  # Interpreter and script are fixed.
        [sys.executable, "-c", script, *arguments],
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr


def test_each_public_name_is_found_and_listed() -> None:
    assert set(cad.__all__) <= set(dir(cad))
    for name in cad.__all__:
        assert getattr(cad, name) is getattr(cad, name)
    assert cad.GeometryView is view.GeometryView
    assert cad.QtCadWidget is QtCadWidget


def test_wrong_name_is_an_attribute_error() -> None:
    with pytest.raises(AttributeError, match="'composeui_cad' has no attribute 'GeometryVue'"):
        cad.GeometryVue  # type: ignore[attr-defined]  # noqa: B018  # The access is the test.


def test_import_loads_no_optional_package() -> None:
    script = """
import sys
import composeui_cad as cad

cad.read_step(sys.argv[1])
unexpected = {"attrs", "composeui", "qtpy", "PySide6", "composeui_cad._viewer"} & set(sys.modules)
assert not unexpected, unexpected
"""
    _run_child(script, str(STEP_FILE))


@pytest.mark.parametrize(
    ("package", "name", "extra"),
    [("composeui", "GeometryView", "ui"), ("qtpy", "QtCadWidget", "qt")],
)
def test_error_names_the_missing_extra(package: str, name: str, extra: str) -> None:
    script = """
cad.read_step(sys.argv[4])
try:
    getattr(cad, sys.argv[2])
except ImportError as error:
    assert f"`{sys.argv[3]}` extra" in str(error), error
else:
    raise AssertionError("no error")
"""
    _run_child(HIDE + script, package, name, extra, str(STEP_FILE))


def test_other_missing_module_keeps_its_own_error() -> None:
    script = """
try:
    cad.QtCadWidget
except ModuleNotFoundError as error:
    assert error.name == "PySide6.QtOpenGL", error
else:
    raise AssertionError("no error")
"""
    _run_child(HIDE.replace('name.partition(".")[0]', "name") + script, "PySide6.QtOpenGL")


@pytest.mark.parametrize("name", ["QtCadWidget", "Viewer"])
def test_error_says_that_the_system_has_no_viewer(name: str) -> None:
    # A build on another system, such as macOS, can lack this extension.
    script = """
cad.read_step(sys.argv[3])
try:
    getattr(cad, sys.argv[2])
except ImportError as error:
    assert "needs Linux or Windows" in str(error), error
else:
    raise AssertionError("no error")
"""
    hide = HIDE.replace('name.partition(".")[0]', "name")
    _run_child(hide + script, "composeui_cad._viewer", name, str(STEP_FILE))
