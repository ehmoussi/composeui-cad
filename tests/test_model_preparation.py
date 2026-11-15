"""Check preservation and recovery after native viewer failures."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

import composeui_cad
from composeui_cad import _core


@pytest.mark.skipif(sys.platform != "linux", reason="Requires Linux LD_PRELOAD and ldd")
@pytest.mark.parametrize("failure_stage", ["display", "cleanup", "remove", "fit", "control"])
def test_native_failure_preservation_and_recovery(tmp_path: Path, failure_stage: str) -> None:
    compiler = shutil.which("c++")
    assert compiler is not None
    shim = tmp_path / "occt_display_failure.so"
    source = Path(__file__).with_name("occt_display_failure_shim.cpp")
    subprocess.run(  # noqa: S603  # Compile the fixed test shim.
        [compiler, "-shared", "-fPIC", str(source), "-ldl", "-o", str(shim)],
        check=True,
        timeout=30,
    )
    ldd = shutil.which("ldd")
    assert ldd is not None
    dependencies = subprocess.run(  # noqa: S603  # Inspect the loaded extension.
        [ldd, _core.__file__], capture_output=True, text=True, check=True, timeout=30
    ).stdout
    match = re.search(r"libTKV3d\.so\S*\s+=>\s+(.+?)\s+\(0x", dependencies)
    assert match is not None, dependencies
    env = os.environ.copy()
    env["LD_PRELOAD"] = str(shim)
    env["CAD_TEST_OCCT_LIBRARY"] = match.group(1)
    package_root = str(Path(composeui_cad.__file__).absolute().parent.parent)
    script = """
import ctypes, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
if list((Path(sys.argv[1]) / "composeui_cad").glob("_core*.so")):
    sys.meta_path[:] = [
        finder for finder in sys.meta_path
        if type(finder).__module__ != "_editable_skbc_composeui_cad"
    ]
from qtpy.QtCore import QPoint, Qt
from qtpy.QtTest import QTest
from qtpy.QtWidgets import QApplication
from composeui_cad import ViewerInvalidError, check_step_path
from composeui_cad._core import render_backend
if render_backend == "egl":
    from composeui_cad.qteglcadwidget import QtEglCadWidget as Widget
else:
    from composeui_cad.qtcadwidget import QtCadWidget as Widget

app = QApplication([])

def select_model(widget, model):
    for x in range(80, 800, 80):
        for y in range(60, 600, 60):
            QTest.mouseClick(widget, Qt.MouseButton.RightButton, pos=QPoint(x, y))
            if widget.selected_model is model:
                return
    raise AssertionError("model is not selectable")

def rendered_image(widget):
    if render_backend == "egl":
        image = widget.grabFramebuffer()
    else:
        widget.repaint()
        image = widget.screen().grabWindow(widget.winId()).toImage()
    assert not image.isNull()
    return image

widget = Widget()
widget.resize(800, 600)
original = check_step_path(sys.argv[2])
replacement = check_step_path(sys.argv[3])
widget.set_model(original)
changes = []
widget.selection_changed.connect(changes.append)
widget.show()
assert QTest.qWaitForWindowExposed(widget, 5000)
app.processEvents()
select_model(widget, original)
before = rendered_image(widget)
native = widget._viewer
assert native.is_valid
shim = ctypes.CDLL(None)
stage = sys.argv[4]
if stage in ("display", "cleanup"):
    shim.inject_occt_display_failure()
if stage == "control":
    shim.inject_occt_fit_failure()
elif stage != "display":
    getattr(shim, "inject_occt_" + stage + "_failure")()
try:
    if stage == "control":
        widget.fit_all()
    else:
        widget.set_model(replacement)
except RuntimeError as error:
    if stage in ("display", "cleanup"):
        assert "injected display failure" in str(error), str(error)
    if stage == "cleanup":
        assert "injected cleanup failure" in str(error), str(error)
    if stage == "remove":
        assert "injected removal failure" in str(error), str(error)
    if stage in ("fit", "control"):
        assert "injected fitting failure" in str(error), str(error)
else:
    raise AssertionError("Expected candidate display to fail")
if stage == "display":
    assert native.is_valid
    assert widget.selected_model is original
    assert changes == [original]
    assert rendered_image(widget) == before, "rendering changed after failed preparation"
    QTest.mouseClick(widget, Qt.MouseButton.RightButton, pos=QPoint(1, 1))
    assert widget.selected_model is None
    select_model(widget, original)
    assert changes == [original, None, original]
else:
    assert not native.is_valid
    assert widget.viewer_error is not None
    assert widget.selected_model is None
    assert changes == [original, None]
    for operation in (
        lambda: native.display(replacement),
        lambda: native.start_rotation(1, 1),
        lambda: native.rotate(2, 2),
        lambda: native.zoom(2),
        lambda: native.pan(1, 1),
        native.fit_all,
        lambda: native.select_at(1, 1),
        native.redraw,
        lambda: native.resize(100, 100) if render_backend == "egl" else native.resize(),
        lambda: widget.set_model(replacement),
    ):
        try:
            operation()
        except ViewerInvalidError:
            pass
        else:
            raise AssertionError("invalid viewer accepted an operation")
    widget.fit_all()
    widget.retry_initialization()
    app.processEvents()
    assert widget.viewer_error is None
    assert widget._viewer is not native
    select_model(widget, original)
    assert changes == [original, None, original]
    assert rendered_image(widget) == before, "recovery did not restore the committed model"
widget.set_model(replacement)
assert widget.selected_model is None
assert changes == [original, None, original, None]
select_model(widget, replacement)
assert changes == [original, None, original, None, replacement]
assert rendered_image(widget) != before, "replacement was not rendered after retry"
widget.close()
assert not widget._pending_viewers if render_backend == "egl" else widget._viewer is None
widget.close()
"""
    data = Path(__file__).parent / "data" / "step"
    result = subprocess.run(  # noqa: S603  # Isolate the native failure.
        [
            sys.executable,
            "-c",
            script,
            package_root,
            str(data / "screw.step"),
            str(data / "linkrods.step"),
            failure_stage,
        ],
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr
