from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING
from unittest.mock import Mock, patch

import pytest
from qtpy.QtCore import QCoreApplication, QEvent, QPoint, QPointF, Qt
from qtpy.QtGui import QMouseEvent, QWheelEvent
from qtpy.QtWidgets import QWidget

from composeui_cad import Model, ViewerInvalidError, check_step_path
from composeui_cad.qtcadwidget import QtCadWidget

if TYPE_CHECKING:
    from collections.abc import Generator

    from pytestqt.qtbot import QtBot

SCREW_STEP_FILE = Path(__file__).parent / "data" / "step" / "screw.step"
LINKRODS_STEP_FILE = Path(__file__).parent / "data" / "step" / "linkrods.step"


@pytest.fixture
def widget(qtbot: QtBot) -> Generator[QtCadWidget]:
    widget = QtCadWidget()
    qtbot.add_widget(widget)
    widget.resize(800, 600)
    try:
        yield widget
    finally:
        widget.close()
        widget.deleteLater()
        QCoreApplication.sendPostedEvents(widget, QEvent.Type.DeferredDelete)


# @pytest.mark.skipif(not os.environ.get("DISPLAY"), reason="Requires X11 or XWayland")
def test_starts_when_shown(qtbot: QtBot, widget: QtCadWidget) -> None:
    model = check_step_path(SCREW_STEP_FILE)
    widget.set_model(model)
    widget.show()
    qtbot.wait_exposed(widget)
    with pytest.raises(RuntimeError, match="already been started"):
        widget.start_viewer()


@pytest.mark.parametrize(
    ("backend", "platform", "message"),
    [
        ("egl", "xcb", "requires the X11 viewer backend"),
        ("x11", "wayland", "requires Qt's xcb platform"),
    ],
)
def test_rejects_incompatible_backend_or_platform(
    widget: QtCadWidget,
    backend: str,
    platform: str,
    message: str,
) -> None:
    with (
        patch("composeui_cad.qtcadwidget.render_backend", backend),
        patch("composeui_cad.qtcadwidget.QApplication") as application,
        patch("composeui_cad.qtcadwidget.Viewer") as viewer,
    ):
        application.platformName.return_value = platform

        with pytest.raises(RuntimeError, match=message):
            widget.start_viewer()

        viewer.assert_not_called()


def test_hide_and_show_keeps_the_model(qtbot: QtBot, widget: QtCadWidget) -> None:
    model = check_step_path(SCREW_STEP_FILE)
    widget.set_model(model)
    widget.show()
    qtbot.wait_exposed(widget)
    widget.hide()
    widget.show()
    qtbot.wait_exposed(widget)
    # Showing it again did not replace the running viewer.
    with pytest.raises(RuntimeError, match="already been started"):
        widget.start_viewer()


def _find_point_displaying_model(
    qtbot: QtBot, widget: QtCadWidget, changes: list[Model | None]
) -> QPoint | None:
    point = None
    # Try points across the view until one hits the displayed model.
    for x in range(80, 800, 80):
        for y in range(60, 600, 60):
            point = QPoint(x, y)
            qtbot.mouseClick(widget, Qt.MouseButton.RightButton, pos=point)
            if changes:
                break
        if changes:
            break
    return point


def test_selection_reports_the_model(qtbot: QtBot, widget: QtCadWidget) -> None:
    model = check_step_path(SCREW_STEP_FILE)
    widget.set_model(model)
    changes: list[Model | None] = []

    def record_change(model: Model | None) -> None:
        changes.append(model)

    widget.selection_changed.connect(record_change)
    widget.show()
    qtbot.wait_exposed(widget)
    point = _find_point_displaying_model(qtbot, widget, changes)
    assert point is not None
    assert changes == [model]
    # Selecting the same object again should not report a change
    qtbot.mouseClick(widget, Qt.MouseButton.RightButton, pos=point)
    assert changes == [model]
    # The corner is outside the fitted model
    qtbot.mouseClick(widget, Qt.MouseButton.RightButton, pos=QPoint(1, 1))
    assert changes == [model, None]


def test_replacing_model_selects_new_model(qtbot: QtBot, widget: QtCadWidget) -> None:
    screw_model = check_step_path(SCREW_STEP_FILE)
    linkrods_model = check_step_path(LINKRODS_STEP_FILE)
    widget.set_model(screw_model)
    changes: list[Model | None] = []
    widget.selection_changed.connect(changes.append)
    widget.show()
    qtbot.wait_exposed(widget)
    # replace the model
    widget.set_model(linkrods_model)
    point = _find_point_displaying_model(qtbot, widget, changes)
    assert point is not None
    assert changes == [linkrods_model]


def test_failed_load_keeps_displayed_model(
    qtbot: QtBot, widget: QtCadWidget, tmp_path: Path
) -> None:
    model = check_step_path(SCREW_STEP_FILE)
    widget.set_model(model)
    changes: list[Model | None] = []
    widget.selection_changed.connect(changes.append)
    widget.show()
    qtbot.wait_exposed(widget)

    with pytest.raises(ValueError, match="Failed to read"):
        widget.set_model(check_step_path(tmp_path / "missing.step"))

    _find_point_displaying_model(qtbot, widget, changes)
    assert widget.selected_model is model
    assert changes == [model]


def test_replacing_selected_model_clears_selection(qtbot: QtBot, widget: QtCadWidget) -> None:
    screw_model = check_step_path(SCREW_STEP_FILE)
    linkrods_model = check_step_path(LINKRODS_STEP_FILE)
    widget.set_model(screw_model)
    changes: list[Model | None] = []
    widget.selection_changed.connect(changes.append)
    widget.show()
    qtbot.wait_exposed(widget)
    point = _find_point_displaying_model(qtbot, widget, changes)
    assert point is not None
    assert changes == [screw_model]
    assert widget.selected_model is screw_model
    widget.set_model(linkrods_model)
    assert widget.selected_model is None
    assert changes == [screw_model, None]


def test_closing_selected_model_clears_selection(qtbot: QtBot, widget: QtCadWidget) -> None:
    model = check_step_path(SCREW_STEP_FILE)
    widget.set_model(model)
    changes: list[Model | None] = []
    widget.selection_changed.connect(changes.append)
    widget.show()
    qtbot.wait_exposed(widget)

    _find_point_displaying_model(qtbot, widget, changes)
    assert widget.selected_model is model
    assert changes == [model]

    widget.close()
    assert widget.selected_model is None
    assert changes == [model, None]


def test_reopening_displays_same_model(qtbot: QtBot, widget: QtCadWidget) -> None:
    model = check_step_path(SCREW_STEP_FILE)
    widget.set_model(model)
    changes: list[Model | None] = []
    widget.selection_changed.connect(changes.append)
    widget.show()
    qtbot.wait_exposed(widget)

    widget.close()
    widget.show()
    qtbot.wait_exposed(widget)

    _find_point_displaying_model(qtbot, widget, changes)
    assert widget.selected_model is model
    assert changes == [model]


def test_parent_destruction_releases_viewer(qtbot: QtBot) -> None:
    parent = QWidget()
    widget = QtCadWidget()
    widget.setParent(parent)
    widget.set_model(check_step_path(SCREW_STEP_FILE))

    parent.resize(800, 600)
    parent.show()
    qtbot.wait_exposed(parent)

    assert widget._viewer is not None  # noqa: SLF001

    parent.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    assert widget._viewer is None  # noqa: SLF001
    assert widget._model is None  # noqa: SLF001


def _mouse_event(
    event_type: QEvent.Type, button: Qt.MouseButton, buttons: Qt.MouseButton, x: int, y: int
) -> QMouseEvent:
    return QMouseEvent(
        event_type,
        QPointF(x, y),
        QPointF(x, y),
        button,
        buttons,
        Qt.KeyboardModifier.NoModifier,
    )


def _wheel_event(delta: int) -> QWheelEvent:
    return QWheelEvent(
        QPointF(100, 100),
        QPointF(100, 100),
        QPoint(),
        QPoint(0, delta),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase,
        False,  # noqa: FBT003  # Qt requires this positional argument.
    )


def test_input_before_show_is_ignored(widget: QtCadWidget) -> None:
    widget.fit_all()
    widget.mousePressEvent(
        _mouse_event(
            QEvent.Type.MouseButtonPress,
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.LeftButton,
            100,
            100,
        )
    )
    widget.mouseMoveEvent(
        _mouse_event(
            QEvent.Type.MouseMove, Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton, 120, 110
        )
    )
    widget.wheelEvent(_wheel_event(120))
    assert widget.selected_model is None


def test_view_controls_forward_input(qtbot: QtBot, widget: QtCadWidget) -> None:
    widget.set_model(check_step_path(SCREW_STEP_FILE))
    widget.show()
    qtbot.wait_exposed(widget)
    viewer = widget._viewer  # noqa: SLF001
    assert viewer is not None
    with pytest.raises(ValueError, match="Zoom factor must be positive"):
        viewer.zoom(0)
    spy = Mock(wraps=viewer)
    with patch.object(widget, "_viewer", spy):
        widget.fit_all()
        spy.fit_all.assert_called_once_with()

        widget.mousePressEvent(
            _mouse_event(
                QEvent.Type.MouseButtonPress,
                Qt.MouseButton.LeftButton,
                Qt.MouseButton.LeftButton,
                100,
                100,
            )
        )
        widget.mouseMoveEvent(
            _mouse_event(
                QEvent.Type.MouseMove, Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton, 120, 110
            )
        )
        scale = widget.devicePixelRatioF()
        spy.start_rotation.assert_called_once_with(int(100 * scale), int(100 * scale))
        spy.rotate.assert_called_once_with(int(120 * scale), int(110 * scale))

        widget.mousePressEvent(
            _mouse_event(
                QEvent.Type.MouseButtonPress,
                Qt.MouseButton.MiddleButton,
                Qt.MouseButton.MiddleButton,
                100,
                100,
            )
        )
        widget.mouseMoveEvent(
            _mouse_event(
                QEvent.Type.MouseMove,
                Qt.MouseButton.NoButton,
                Qt.MouseButton.MiddleButton,
                120,
                110,
            )
        )
        spy.pan.assert_called_once_with(
            int(120 * scale) - int(100 * scale), int(100 * scale) - int(110 * scale)
        )
        widget.mouseReleaseEvent(
            _mouse_event(
                QEvent.Type.MouseButtonRelease,
                Qt.MouseButton.MiddleButton,
                Qt.MouseButton.NoButton,
                120,
                110,
            )
        )
        widget.wheelEvent(_wheel_event(120))
        spy.zoom.assert_called_once_with(pytest.approx(1.1))
        widget.wheelEvent(_wheel_event(0))
        spy.zoom.assert_called_once()

        widget.resize(700, 500)
        assert spy.resize.called


@pytest.mark.parametrize("operation", ["replace", "paint"])
@pytest.mark.parametrize("retry_failure", ["constructor", "display"])
def test_invalid_viewer_recovery_retains_committed_model(
    qtbot: QtBot, widget: QtCadWidget, operation: str, retry_failure: str
) -> None:
    model = check_step_path(SCREW_STEP_FILE)
    widget.set_model(model)
    widget.show()
    qtbot.wait_exposed(widget)
    changes: list[Model | None] = []
    errors: list[str] = []
    widget.selection_changed.connect(changes.append)
    widget.rendering_failed.connect(errors.append)
    _find_point_displaying_model(qtbot, widget, changes)
    native = widget._viewer  # noqa: SLF001
    assert native is not None
    native.invalidate()
    if operation == "replace":
        with pytest.raises(ViewerInvalidError):
            widget.set_model(check_step_path(LINKRODS_STEP_FILE))
    else:
        widget.update()
        qtbot.waitUntil(lambda: widget.viewer_error is not None)
    assert widget.viewer_error is not None
    assert widget.selected_model is None
    assert changes == [model, None]
    assert len(errors) == 1
    with pytest.raises(ViewerInvalidError):
        widget.set_model(model)
    widget.fit_all()
    widget.hide()
    widget.show()
    assert widget.viewer_error is not None

    def fail_retry(*_args: object) -> None:
        msg = "retry failed"
        raise RuntimeError(msg)

    with patch("composeui_cad.qtcadwidget.Viewer") as constructor:
        if retry_failure == "constructor":
            constructor.side_effect = fail_retry
        else:
            constructor.return_value.display.side_effect = fail_retry
        with pytest.raises(RuntimeError, match="retry failed"):
            widget.retry_initialization()
        if retry_failure == "display":
            constructor.return_value.close.assert_called_once_with()
    assert widget.viewer_error == "retry failed"
    widget.retry_initialization()
    widget.retry_initialization()
    assert widget.viewer_error is None
    assert widget._viewer is not native  # noqa: SLF001
    changes.clear()
    _find_point_displaying_model(qtbot, widget, changes)
    assert widget.selected_model is model
    assert changes == [model]


@pytest.mark.parametrize("failure_stage", ["constructor", "display"])
def test_initialization_failure_is_reported_and_can_recover(
    qtbot: QtBot, widget: QtCadWidget, failure_stage: str
) -> None:
    model = check_step_path(SCREW_STEP_FILE)
    widget.set_model(model)
    errors: list[str] = []
    widget.rendering_failed.connect(errors.append)

    def fail_initialization(*_args: object) -> None:
        msg = "initialization failed"
        raise RuntimeError(msg)

    with patch("composeui_cad.qtcadwidget.Viewer") as constructor:
        if failure_stage == "constructor":
            constructor.side_effect = fail_initialization
        else:
            constructor.return_value.display.side_effect = fail_initialization
        widget.show()
        qtbot.wait_exposed(widget)
        assert widget.viewer_error == "initialization failed"
        assert errors == ["initialization failed"]
        assert widget._viewer is None  # noqa: SLF001
        if failure_stage == "display":
            constructor.return_value.close.assert_called_once_with()
    if failure_stage == "constructor":
        widget.retry_initialization()
    else:
        widget.close()
        widget.show()
        qtbot.wait_exposed(widget)
    assert widget.viewer_error is None
    changes: list[Model | None] = []
    widget.selection_changed.connect(changes.append)
    _find_point_displaying_model(qtbot, widget, changes)
    assert changes == [model]
