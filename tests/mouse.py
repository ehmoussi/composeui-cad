"""Mouse events for the tests of the widgets, and where the camera shows a point."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

from qtpy.QtCore import QCoreApplication, QEvent, QPoint, QPointF, Qt
from qtpy.QtGui import QMouseEvent, QVector3D

from tests.approx import approx

if TYPE_CHECKING:
    from pytestqt.qtbot import QtBot

    from composeui_cad.qtcadwidget import QtCadWidget
    from composeui_cad.viewer import Vector


def project(widget: QtCadWidget, point: Vector) -> tuple[float, float]:
    """Return where the camera shows a point, with 30 degrees from the bottom to the top."""
    camera = widget.camera
    assert camera is not None
    position, focal_point, view_up = (QVector3D(*vector) for vector in camera)
    forward = (focal_point - position).normalized()
    right = QVector3D.crossProduct(forward, view_up).normalized()
    up = QVector3D.crossProduct(right, forward)
    gap = QVector3D(*point) - position
    scale = widget.height() / 2 / math.tan(math.radians(15)) / QVector3D.dotProduct(gap, forward)
    return (
        widget.width() / 2 + scale * QVector3D.dotProduct(gap, right),
        widget.height() / 2 - scale * QVector3D.dotProduct(gap, up),
    )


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


def check_upright(widget: QtCadWidget, vertical: Vector) -> None:
    """Check that the vertical, the sight, and the top of the screen are in the same plane."""
    camera = widget.camera
    assert camera is not None
    a, b, c = (at - eye for eye, at in zip(camera.position, camera.focal_point))
    length = math.hypot(a, b, c)
    (d, e, f), (g, h, i) = camera.view_up, vertical
    lean = (b * f - c * e) * g + (c * d - a * f) * h + (a * e - b * d) * i
    assert lean / length == approx(0, abs=1e-6)
    assert d * g + e * h + f * i > 0
