from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from qtpy.QtCore import QPoint, Qt

from composeui_cad import check_step_path
from composeui_cad.qtcadwidget import QtCadWidget

if TYPE_CHECKING:
    from pytestqt.qtbot import QtBot

STEP_FILE = Path(__file__).parent / "data" / "step" / "screw.step"


# @pytest.mark.skipif(not os.environ.get("DISPLAY"), reason="Requires X11 or XWayland")
def test_starts_when_shown(qtbot: QtBot) -> None:
    model = check_step_path(STEP_FILE)
    widget = QtCadWidget()
    qtbot.add_widget(widget)
    widget.resize(800, 600)
    widget.set_model(model)

    with pytest.raises(RuntimeError, match="already been set"):
        widget.set_model(model)
    try:
        widget.show()
        qtbot.wait_exposed(widget)
        with pytest.raises(RuntimeError, match="already been started"):
            widget.start_viewer()
    finally:
        widget.close()


def test_hide_and_show_keeps_the_model(qtbot: QtBot) -> None:
    model = check_step_path(STEP_FILE)
    widget = QtCadWidget()
    qtbot.add_widget(widget)
    widget.resize(800, 600)
    widget.set_model(model)
    try:
        widget.show()
        qtbot.wait_exposed(widget)
        widget.hide()
        widget.show()
        qtbot.wait_exposed(widget)
        # The original model is still held after showing the widget again
        with pytest.raises(RuntimeError, match="already been set"):
            widget.set_model(model)
        # Showing it again did not replace the running viewer.
        with pytest.raises(RuntimeError, match="already been started"):
            widget.start_viewer()
    finally:
        widget.close()


def test_selection_reports_the_model(qtbot: QtBot) -> None:
    model = check_step_path(STEP_FILE)
    widget = QtCadWidget()
    qtbot.add_widget(widget)
    widget.resize(800, 600)
    widget.set_model(model)

    changes = []
    widget.selection_changed.connect(changes.append)
    try:
        widget.show()
        qtbot.wait_exposed(widget)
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
        assert point is not None
        assert changes == [model]
        # Selecting the same object again should not report a change
        qtbot.mouseClick(widget, Qt.MouseButton.RightButton, pos=point)
        assert changes == [model]
        # The corner is outside the fitted model
        qtbot.mouseClick(widget, Qt.MouseButton.RightButton, pos=QPoint(1, 1))
        assert changes == [model, None]
    finally:
        widget.close()
