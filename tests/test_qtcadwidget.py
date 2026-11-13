from __future__ import annotations

from collections.abc import Generator
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from qtpy.QtCore import QCoreApplication, QEvent, QPoint, Qt
from qtpy.QtWidgets import QWidget

from composeui_cad import Model, check_step_path
from composeui_cad.qtcadwidget import QtCadWidget

if TYPE_CHECKING:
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
    qtbot: QtBot, widget: QtCadWidget, changes: list[Model]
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
    changes = []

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
    changes = []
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
    changes = []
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
    changes = []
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
    changes = []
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
    changes = []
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
