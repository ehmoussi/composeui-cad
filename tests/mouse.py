"""Mouse events for the tests of the widgets."""

from __future__ import annotations

from typing import TYPE_CHECKING

from qtpy.QtCore import QCoreApplication, QEvent, QPoint, QPointF, Qt
from qtpy.QtGui import QMouseEvent

if TYPE_CHECKING:
    from pytestqt.qtbot import QtBot

    from composeui_cad.qtcadwidget import QtCadWidget


def move_mouse(widget: QtCadWidget, position: QPoint) -> None:
    """Move the mouse to a place without a button."""
    event = QMouseEvent(
        QEvent.Type.MouseMove,
        QPointF(position),
        QPointF(position),
        Qt.MouseButton.NoButton,
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
    )
    QCoreApplication.sendEvent(widget, event)


def rest_mouse(qtbot: QtBot, widget: QtCadWidget, position: QPoint) -> None:
    """Move the mouse to a place, and wait until the widget finds a face there."""

    def is_found() -> bool:
        # The tests share a display: the window of another one can send the real mouse away.
        if widget.pointer != QPointF(position):
            move_mouse(widget, position)
        return widget.hovered_pick is not None

    qtbot.waitUntil(is_found)
