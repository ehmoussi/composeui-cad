from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import TYPE_CHECKING
from unittest.mock import patch

import pytest
from qtpy.QtCore import QCoreApplication, QEvent, QPoint, QPointF, Qt
from qtpy.QtGui import QMouseEvent, QOffscreenSurface, QOpenGLContext, QWheelEvent

import composeui_cad
from composeui_cad import check_step_path
from composeui_cad._core import render_backend
from composeui_cad.qteglcadwidget import QtEglCadWidget

if TYPE_CHECKING:
    from pytestqt.qtbot import QtBot

    from composeui_cad import Model


SCREW_STEP_FILE = Path(__file__).parent / "data" / "step" / "screw.step"
LINKRODS_STEP_FILE = Path(__file__).parent / "data" / "step" / "linkrods.step"


def _select_model(qtbot: QtBot, widget: QtEglCadWidget, model: Model) -> QPoint:
    for x in range(80, 800, 80):
        for y in range(60, 600, 60):
            qtbot.mouseClick(widget, Qt.MouseButton.RightButton, pos=QPoint(x, y))
            if widget.selected_model is model:
                return QPoint(x, y)
    pytest.fail("Model was not selectable")


@pytest.mark.usefixtures("qapp")
def test_rejects_x11_viewer_backend() -> None:
    with (
        patch("composeui_cad.qteglcadwidget.render_backend", "x11"),
        pytest.raises(RuntimeError, match="requires the EGL viewer backend"),
    ):
        QtEglCadWidget()


@pytest.mark.skipif(render_backend != "egl", reason="Requires the EGL viewer build")
def test_model_can_be_selected_after_close_and_reopen(qtbot: QtBot) -> None:
    model = check_step_path(SCREW_STEP_FILE)

    widget = QtEglCadWidget()
    qtbot.add_widget(widget)
    widget.resize(800, 600)
    widget.set_model(model)

    selections: list[Model | None] = []
    widget.selection_changed.connect(selections.append)

    for _ in range(2):
        widget.show()
        qtbot.wait_exposed(widget)
        assert not widget.grabFramebuffer().isNull()

        _select_model(qtbot, widget, model)
        widget.close()

    assert selections == [model, None, model, None]


@pytest.mark.skipif(render_backend != "egl", reason="Requires the EGL viewer build")
def test_selection_reports_changes_only(qtbot: QtBot) -> None:
    model = check_step_path(SCREW_STEP_FILE)
    widget = QtEglCadWidget()
    qtbot.add_widget(widget)
    widget.resize(800, 600)
    widget.set_model(model)
    selections: list[Model | None] = []
    widget.selection_changed.connect(selections.append)

    widget.show()
    qtbot.wait_exposed(widget)
    assert not widget.grabFramebuffer().isNull()
    point = _select_model(qtbot, widget, model)
    qtbot.mouseClick(widget, Qt.MouseButton.RightButton, pos=point)
    assert selections == [model]
    qtbot.mouseClick(widget, Qt.MouseButton.RightButton, pos=QPoint(1, 1))
    assert widget.selected_model is None
    assert selections == [model, None]


@pytest.mark.skipif(render_backend != "egl", reason="Requires the EGL viewer build")
def test_replacing_selected_model_updates_selection(qtbot: QtBot) -> None:
    first = check_step_path(SCREW_STEP_FILE)
    replacement = check_step_path(LINKRODS_STEP_FILE)
    widget = QtEglCadWidget()
    qtbot.add_widget(widget)
    widget.resize(800, 600)
    widget.set_model(first)
    selections: list[Model | None] = []
    widget.selection_changed.connect(selections.append)

    widget.show()
    qtbot.wait_exposed(widget)
    assert not widget.grabFramebuffer().isNull()
    _select_model(qtbot, widget, first)
    widget.set_model(replacement)
    assert selections == [first, None]
    assert widget.selected_model is None

    assert not widget.grabFramebuffer().isNull()
    _select_model(qtbot, widget, replacement)
    assert selections == [first, None, replacement]


@pytest.mark.skipif(render_backend != "egl", reason="Requires the EGL viewer build")
def test_input_before_initialization_keeps_model_available(qtbot: QtBot) -> None:
    model = check_step_path(SCREW_STEP_FILE)
    widget = QtEglCadWidget()
    qtbot.add_widget(widget)
    widget.resize(800, 600)
    widget.set_model(model)
    widget.fit_all()

    position = QPointF(100, 100)
    press = QMouseEvent(
        QEvent.Type.MouseButtonPress,
        position,
        position,
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    move = QMouseEvent(
        QEvent.Type.MouseMove,
        position,
        position,
        Qt.MouseButton.NoButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    wheel = QWheelEvent(
        position,
        position,
        QPoint(),
        QPoint(0, 120),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase,
        False,  # noqa: FBT003  # Qt requires this positional argument.
    )
    for event in (press, move, wheel):
        QCoreApplication.sendEvent(widget, event)

    assert widget.selected_model is None
    widget.show()
    qtbot.wait_exposed(widget)
    assert not widget.grabFramebuffer().isNull()
    _select_model(qtbot, widget, model)


@pytest.mark.skipif(render_backend != "egl", reason="Requires the EGL viewer build")
def test_resize_updates_framebuffer_and_keeps_model_selectable(qtbot: QtBot) -> None:
    model = check_step_path(SCREW_STEP_FILE)
    widget = QtEglCadWidget()
    qtbot.add_widget(widget)
    widget.resize(800, 600)
    widget.set_model(model)
    widget.show()
    qtbot.wait_exposed(widget)
    assert not widget.grabFramebuffer().isNull()

    width, height = 640, 480
    widget.resize(width, height)
    qtbot.waitUntil(lambda: widget.width() == width and widget.height() == height)
    image = widget.grabFramebuffer()
    assert not image.isNull()
    assert image.width() == round(widget.width() * widget.devicePixelRatioF())
    assert image.height() == round(widget.height() * widget.devicePixelRatioF())

    for x in range(64, 640, 64):
        for y in range(48, 480, 48):
            qtbot.mouseClick(widget, Qt.MouseButton.RightButton, pos=QPoint(x, y))
            if widget.selected_model is model:
                return
    pytest.fail("Model was not selectable after resize")


@pytest.mark.skipif(render_backend != "egl", reason="Requires the EGL viewer build")
def test_zero_sized_widget_does_not_render(qtbot: QtBot) -> None:
    widget = QtEglCadWidget()
    qtbot.add_widget(widget)
    widget.resize(800, 600)
    widget.set_model(check_step_path(SCREW_STEP_FILE))
    widget.show()
    qtbot.wait_exposed(widget)
    assert not widget.grabFramebuffer().isNull()
    widget.resize(0, 0)
    assert widget.width() == 0
    assert widget.height() == 0

    class UnexpectedViewer:
        def resize(self, _width: int, _height: int) -> None:
            pytest.fail("A zero-sized widget must not resize the viewer")

        def redraw(self) -> None:
            pytest.fail("A zero-sized widget must not redraw the viewer")

    # Qt normally suppresses paint callbacks at zero size; exercise the defensive callback.
    with patch.object(widget, "_viewer", UnexpectedViewer()):
        widget.paintGL()


@pytest.mark.skipif(render_backend != "egl", reason="Requires the EGL viewer build")
def test_fit_all_restores_view_after_zoom(qtbot: QtBot) -> None:
    widget = QtEglCadWidget()
    qtbot.add_widget(widget)
    widget.resize(800, 600)
    widget.set_model(check_step_path(SCREW_STEP_FILE))
    widget.show()
    qtbot.wait_exposed(widget)
    original = widget.grabFramebuffer()
    assert not original.isNull()

    position = QPointF(350, 250)
    no_scroll = QWheelEvent(
        position,
        position,
        QPoint(),
        QPoint(),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase,
        False,  # noqa: FBT003  # Qt requires this positional argument.
    )
    QCoreApplication.sendEvent(widget, no_scroll)
    assert widget.grabFramebuffer() == original

    wheel = QWheelEvent(
        position,
        position,
        QPoint(),
        QPoint(0, 480),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase,
        False,  # noqa: FBT003  # Qt requires this positional argument.
    )
    QCoreApplication.sendEvent(widget, wheel)
    zoomed = widget.grabFramebuffer()
    assert zoomed != original
    widget.fit_all()
    fitted = widget.grabFramebuffer()
    assert fitted != zoomed


@pytest.mark.skipif(render_backend != "egl", reason="Requires the EGL viewer build")
def test_existing_current_context_remains_current(qtbot: QtBot) -> None:
    widget = QtEglCadWidget()
    qtbot.add_widget(widget)
    widget.resize(800, 600)
    widget.set_model(check_step_path(SCREW_STEP_FILE))
    widget.show()
    qtbot.wait_exposed(widget)
    assert not widget.grabFramebuffer().isNull()

    widget.makeCurrent()
    try:
        context = widget.context()
        assert QOpenGLContext.currentContext() == context
        widget.fit_all()
        assert QOpenGLContext.currentContext() == context
    finally:
        widget.doneCurrent()


@pytest.mark.skipif(render_backend != "egl", reason="Requires the EGL viewer build")
def test_previous_context_is_restored(qtbot: QtBot) -> None:
    widget = QtEglCadWidget()
    qtbot.add_widget(widget)
    widget.resize(800, 600)
    widget.set_model(check_step_path(SCREW_STEP_FILE))
    widget.show()
    qtbot.wait_exposed(widget)
    assert not widget.grabFramebuffer().isNull()

    other = QOpenGLContext()
    other.setFormat(widget.context().format())
    assert other.create()
    surface = QOffscreenSurface()
    surface.setFormat(other.format())
    surface.create()
    assert surface.isValid()
    assert other.makeCurrent(surface)
    try:
        widget.fit_all()
        assert QOpenGLContext.currentContext() == other
        assert other.surface() == surface
        with (
            patch.object(widget, "makeCurrent"),
            pytest.raises(RuntimeError, match="Could not make the widget's OpenGL context current"),
        ):
            widget.fit_all()
        assert QOpenGLContext.currentContext() == other
        assert other.surface() == surface
    finally:
        other.doneCurrent()


@pytest.mark.skipif(render_backend != "egl", reason="Requires the EGL viewer build")
def test_context_restoration_failure_is_reported(qtbot: QtBot) -> None:
    widget = QtEglCadWidget()
    qtbot.add_widget(widget)
    widget.resize(800, 600)
    widget.set_model(check_step_path(SCREW_STEP_FILE))
    widget.show()
    qtbot.wait_exposed(widget)
    assert not widget.grabFramebuffer().isNull()

    other = QOpenGLContext()
    other.setFormat(widget.context().format())
    assert other.create()
    surface = QOffscreenSurface()
    surface.setFormat(other.format())
    surface.create()
    assert surface.isValid()
    assert other.makeCurrent(surface)
    try:
        with (
            patch.object(other, "makeCurrent", return_value=False),
            pytest.raises(RuntimeError, match="Could not restore the previous OpenGL context"),
        ):
            widget.fit_all()
    finally:
        other.doneCurrent()


@pytest.mark.skipif(render_backend != "egl", reason="Requires the EGL viewer build")
def test_failed_acquisition_reports_failure_to_restore_previous_context(qtbot: QtBot) -> None:
    widget = QtEglCadWidget()
    qtbot.add_widget(widget)
    widget.resize(800, 600)
    widget.set_model(check_step_path(SCREW_STEP_FILE))
    widget.show()
    qtbot.wait_exposed(widget)
    assert not widget.grabFramebuffer().isNull()

    other = QOpenGLContext()
    other.setFormat(widget.context().format())
    assert other.create()
    surface = QOffscreenSurface()
    surface.setFormat(other.format())
    surface.create()
    assert surface.isValid()
    assert other.makeCurrent(surface)
    try:
        with (
            patch.object(widget, "makeCurrent", side_effect=other.doneCurrent),
            patch.object(other, "makeCurrent", return_value=False),
            pytest.raises(RuntimeError, match="Could not restore the previous OpenGL context"),
        ):
            widget.fit_all()
        assert QOpenGLContext.currentContext() is None
    finally:
        other.doneCurrent()


@pytest.mark.skipif(render_backend != "egl", reason="Requires the EGL viewer build")
def test_current_context_without_surface_is_rejected(qtbot: QtBot) -> None:
    widget = QtEglCadWidget()
    qtbot.add_widget(widget)
    widget.resize(800, 600)
    widget.set_model(check_step_path(SCREW_STEP_FILE))
    widget.show()
    qtbot.wait_exposed(widget)
    assert not widget.grabFramebuffer().isNull()

    other = QOpenGLContext()
    other.setFormat(widget.context().format())
    assert other.create()
    surface = QOffscreenSurface()
    surface.setFormat(other.format())
    surface.create()
    assert surface.isValid()
    assert other.makeCurrent(surface)
    try:
        with (
            patch.object(other, "surface", return_value=None),
            pytest.raises(RuntimeError, match="current OpenGL context has no surface"),
        ):
            widget.fit_all()
        assert QOpenGLContext.currentContext() == other
    finally:
        other.doneCurrent()


@pytest.mark.skipif(render_backend != "egl", reason="Requires the EGL viewer build")
def test_context_acquisition_failure_rejects_operation(qtbot: QtBot) -> None:
    widget = QtEglCadWidget()
    qtbot.add_widget(widget)
    widget.resize(800, 600)
    widget.set_model(check_step_path(SCREW_STEP_FILE))
    widget.show()
    qtbot.wait_exposed(widget)
    assert not widget.grabFramebuffer().isNull()
    widget.doneCurrent()

    with (
        patch.object(widget, "makeCurrent"),
        pytest.raises(RuntimeError, match="Could not make the widget's OpenGL context current"),
    ):
        widget.fit_all()
    assert QOpenGLContext.currentContext() != widget.context()


@pytest.mark.skipif(render_backend != "egl", reason="Requires the EGL viewer build")
def test_missing_context_rejects_operation(qtbot: QtBot) -> None:
    widget = QtEglCadWidget()
    qtbot.add_widget(widget)
    widget.resize(800, 600)
    widget.set_model(check_step_path(SCREW_STEP_FILE))
    widget.show()
    qtbot.wait_exposed(widget)
    assert not widget.grabFramebuffer().isNull()

    with (
        patch.object(widget, "context", return_value=None),
        pytest.raises(RuntimeError, match="does not have an OpenGL context"),
    ):
        widget.fit_all()


@pytest.mark.skipif(render_backend != "egl", reason="Requires the EGL viewer build")
@pytest.mark.parametrize("failure_stage", ["constructor", "display"])
def test_initialization_failure_reports_once_and_can_retry(
    qtbot: QtBot, failure_stage: str
) -> None:
    model = check_step_path(SCREW_STEP_FILE)
    widget = QtEglCadWidget()
    qtbot.add_widget(widget)
    widget.resize(800, 600)
    widget.set_model(model)
    errors: list[str] = []
    widget.initialization_failed.connect(errors.append)
    released: list[bool] = []

    class FailingViewer:
        def display(self, _model: Model) -> None:
            msg = "display failed"
            raise RuntimeError(msg)

        def __del__(self) -> None:
            released.append(True)

    def make_viewer(_width: int, _height: int) -> FailingViewer:
        if failure_stage == "constructor":
            msg = "constructor failed"
            raise RuntimeError(msg)
        return FailingViewer()

    message = f"{failure_stage} failed"
    with patch("composeui_cad.qteglcadwidget.Viewer", side_effect=make_viewer):
        widget.show()
        qtbot.wait_exposed(widget)
        qtbot.waitUntil(lambda: errors == [message])
        assert widget.initialization_error == message
        widget.update()
        widget.grabFramebuffer()
        assert errors == [message]
        if failure_stage == "display":
            assert released == [True]

    widget.retry_initialization()
    assert widget.initialization_error is None
    assert not widget.grabFramebuffer().isNull()
    _select_model(qtbot, widget, model)


@pytest.mark.skipif(render_backend != "egl", reason="Requires the EGL viewer build")
def test_context_released_when_model_display_fails(qtbot: QtBot) -> None:
    original = check_step_path(SCREW_STEP_FILE)
    replacement = check_step_path(LINKRODS_STEP_FILE)
    widget = QtEglCadWidget()
    qtbot.add_widget(widget)
    widget.resize(800, 600)
    widget.set_model(original)
    widget.show()
    qtbot.wait_exposed(widget)
    assert not widget.grabFramebuffer().isNull()
    widget.doneCurrent()
    assert QOpenGLContext.currentContext() != widget.context()

    class FailingViewer:
        def display(self, _model: Model) -> None:
            msg = "display failed"
            raise RuntimeError(msg)

    with (
        patch.object(widget, "_viewer", FailingViewer()),
        pytest.raises(RuntimeError, match="display failed"),
    ):
        widget.set_model(replacement)

    assert QOpenGLContext.currentContext() != widget.context()
    _select_model(qtbot, widget, original)


@pytest.mark.skipif(render_backend != "egl", reason="Requires the EGL viewer build")
def test_render_failure_is_reported_once_and_can_retry(qtbot: QtBot) -> None:
    widget = QtEglCadWidget()
    qtbot.add_widget(widget)
    widget.resize(800, 600)
    widget.set_model(check_step_path(SCREW_STEP_FILE))
    widget.show()
    qtbot.wait_exposed(widget)
    assert not widget.grabFramebuffer().isNull()

    errors: list[str] = []
    widget.rendering_failed.connect(errors.append)

    class Viewer:
        fail = True
        calls = 0

        def redraw(self) -> None:
            self.calls += 1
            if self.fail:
                msg = "redraw failed"
                raise RuntimeError(msg)

    viewer = Viewer()
    with patch.object(widget, "_viewer", viewer):
        widget.update()
        qtbot.waitUntil(lambda: errors == ["redraw failed"])
        assert widget.rendering_error == "redraw failed"
        widget.update()
        widget.grabFramebuffer()
        assert errors == ["redraw failed"]
        viewer.fail = False
        widget.retry_rendering()
        expected_calls = 2
        qtbot.waitUntil(lambda: viewer.calls == expected_calls)
        assert widget.rendering_error is None
    widget.close()


@pytest.mark.skipif(render_backend != "egl", reason="Requires the EGL viewer build")
@pytest.mark.parametrize("control", ["rotate", "pan", "zoom"])
def test_view_controls_change_rendered_image(qtbot: QtBot, control: str) -> None:
    widget = QtEglCadWidget()
    qtbot.add_widget(widget)
    widget.resize(800, 600)
    widget.set_model(check_step_path(SCREW_STEP_FILE))
    widget.show()
    qtbot.wait_exposed(widget)
    before = widget.grabFramebuffer()
    assert not before.isNull()

    start = QPointF(350, 250)
    end = QPointF(500, 350)
    if control == "zoom":
        event = QWheelEvent(
            start,
            start,
            QPoint(),
            QPoint(0, 360),
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
            Qt.ScrollPhase.NoScrollPhase,
            False,  # noqa: FBT003  # Qt requires this positional argument.
        )
        QCoreApplication.sendEvent(widget, event)
    else:
        button = Qt.MouseButton.LeftButton if control == "rotate" else Qt.MouseButton.MiddleButton
        press = QMouseEvent(
            QEvent.Type.MouseButtonPress,
            start,
            start,
            button,
            button,
            Qt.KeyboardModifier.NoModifier,
        )
        move = QMouseEvent(
            QEvent.Type.MouseMove,
            end,
            end,
            Qt.MouseButton.NoButton,
            button,
            Qt.KeyboardModifier.NoModifier,
        )
        release = QMouseEvent(
            QEvent.Type.MouseButtonRelease,
            end,
            end,
            button,
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
        )
        for mouse_event in (press, move, release):
            QCoreApplication.sendEvent(widget, mouse_event)

    after = widget.grabFramebuffer()
    assert not after.isNull()
    assert after != before, f"{control} did not change the rendered image"


@pytest.mark.skipif(render_backend != "egl", reason="Requires the EGL viewer build")
def test_reparenting_recreates_context_and_preserves_model() -> None:
    # Isolate native context destruction and recreation in case a driver crashes or hangs.
    script = """
import sys
sys.path.insert(0, sys.argv[1])
sys.meta_path[:] = [
    finder for finder in sys.meta_path
    if type(finder).__module__ != "_editable_skbc_composeui_cad"
]
from qtpy.QtCore import QPoint, Qt
from qtpy.QtTest import QTest
from qtpy.QtWidgets import QApplication, QWidget
from composeui_cad import check_step_path
from composeui_cad.qteglcadwidget import QtEglCadWidget

app = QApplication([])
app.setQuitOnLastWindowClosed(False)
first = QWidget()
second = QWidget()
first.resize(800, 600)
second.resize(800, 600)
widget = QtEglCadWidget(first)
widget.resize(800, 600)
model = check_step_path(sys.argv[2])
widget.set_model(model)
selections = []
widget.selection_changed.connect(selections.append)
first.show()
widget.show()
assert QTest.qWaitForWindowExposed(first, 5000), "first window was not exposed"
assert not widget.grabFramebuffer().isNull()
for x in range(80, 800, 80):
    for y in range(60, 600, 60):
        QTest.mouseClick(widget, Qt.MouseButton.RightButton, pos=QPoint(x, y))
        if widget.selected_model is model:
            break
    if widget.selected_model is model:
        break
assert widget.selected_model is model, "model was not selectable before reparenting"
destroyed = []
widget.context().aboutToBeDestroyed.connect(lambda: destroyed.append(True))
second.show()
assert QTest.qWaitForWindowExposed(second, 5000), "second window was not exposed"
widget.setParent(second)
widget.show()
app.processEvents()
assert destroyed, "the original context was not destroyed"
assert widget.selected_model is None, "selection was not cleared when the context was destroyed"
assert selections == [model, None], "context destruction did not report the selection change"
assert not widget.grabFramebuffer().isNull()
for x in range(80, 800, 80):
    for y in range(60, 600, 60):
        QTest.mouseClick(widget, Qt.MouseButton.RightButton, pos=QPoint(x, y))
        if widget.selected_model is model:
            break
    if widget.selected_model is model:
        break
assert widget.selected_model is model, "model was not selectable after reparenting"
assert selections == [model, None, model]
widget.close()
first.close()
second.close()
"""
    package_root = str(Path(composeui_cad.__file__).absolute().parent.parent)
    result = subprocess.run(  # noqa: S603
        [sys.executable, "-c", script, package_root, str(SCREW_STEP_FILE.resolve())],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.skipif(render_backend != "egl", reason="Requires the EGL viewer build")
def test_close_and_reopen_has_no_gl_or_surface_warning() -> None:
    # Capture native output through process shutdown, not just pytest's test-body capture.
    bootstrap = """
import sys
sys.path.insert(0, sys.argv[1])
sys.meta_path[:] = [
    finder for finder in sys.meta_path
    if type(finder).__module__ != "_editable_skbc_composeui_cad"
]
import pytest
sys.exit(pytest.main([
    sys.argv[2], "--no-cov", "-s", "-q",
    "-k", "test_model_can_be_selected_after_close_and_reopen",
]))
"""
    package_root = str(Path(composeui_cad.__file__).absolute().parent.parent)
    result = subprocess.run(  # noqa: S603
        [sys.executable, "-c", bootstrap, package_root, str(Path(__file__).resolve())],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    output = result.stdout + result.stderr
    assert result.returncode == 0, output
    assert "GL_INVALID_ENUM" not in output, output
    assert "a Window is created without a EGL Surface" not in output, output


@pytest.mark.skipif(render_backend != "egl", reason="Requires the EGL viewer build")
def test_native_operation_and_context_restoration_failures_are_both_reported(
    tmp_path: Path,
) -> None:
    compiler = shutil.which("cc")
    assert compiler is not None
    shim = tmp_path / "egl_failure_shim.so"
    source = Path(__file__).with_name("egl_failure_shim.c")
    subprocess.run(  # noqa: S603  # Compile the fixed test shim.
        [compiler, "-shared", "-fPIC", str(source), "-ldl", "-o", str(shim)],
        check=True,
        timeout=30,
    )
    script = """
import ctypes, sys
sys.path.insert(0, sys.argv[1])
sys.meta_path[:] = [
    finder for finder in sys.meta_path
    if type(finder).__module__ != "_editable_skbc_composeui_cad"
]
from qtpy.QtWidgets import QApplication
from composeui_cad import EglContextRestoreError
from composeui_cad.qteglcadwidget import QtEglCadWidget

app = QApplication([])
widget = QtEglCadWidget()
widget.resize(100, 100)
widget.show()
app.processEvents()
assert widget.initialization_error is None
widget.makeCurrent()
try:
    ctypes.CDLL(None).inject_egl_restore_failure()
    try:
        widget._viewer.zoom(-1)
    except EglContextRestoreError as error:
        assert "Zoom factor must be positive" in str(error), str(error)
        assert "Failed to restore the previous EGL context and surfaces" in str(error), str(error)
    else:
        raise AssertionError("Expected an EGL context restoration error")
finally:
    widget.doneCurrent()
widget.close()
app.processEvents()
"""
    package_root = str(Path(composeui_cad.__file__).absolute().parent.parent)
    env = os.environ.copy()
    env["LD_PRELOAD"] = str(shim)
    result = subprocess.run(  # noqa: S603  # Run the native failure scenario in isolation.
        [sys.executable, "-c", script, package_root],
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
