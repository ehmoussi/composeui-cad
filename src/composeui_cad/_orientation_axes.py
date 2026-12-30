"""Axes in the corner of the CAD widget, which show how the camera is turned."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, NamedTuple

from qtpy.QtCore import QPointF, QRectF, Qt
from qtpy.QtGui import QColor, QPainter, QPaintEvent, QPen
from qtpy.QtWidgets import QWidget
from typing_extensions import override

if TYPE_CHECKING:
    from composeui_cad.viewer import Camera, Vector

# The names and the colors of the axes, as for the meshes of ComposeUI
_AXES = (("x", "#f87171"), ("y", "#4ade80"), ("z", "#60a5fa"))
_SIZE = 96
_RADIUS = 9.0
_LENGTH = _SIZE / 2 - _RADIUS - 1


class _End(NamedTuple):
    """An end of an axis on the screen."""

    direction: Vector
    name: str
    color: str
    place: QPointF
    depth: float  # toward the user


class OrientationAxes(QWidget):
    """Draw the axes. The mouse events go to the widget below, which asks for the end there."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setFixedSize(_SIZE, _SIZE)
        self._camera: Camera | None = None

    def show_camera(self, camera: Camera) -> None:
        if camera != self._camera:
            self._camera = camera
            self.update()

    def get_direction(self, position: QPointF) -> Vector | None:
        """Return the direction of the end under a position of the parent, the nearest first."""
        place = position - QPointF(self.pos())
        for end in reversed(self._get_ends()):
            gap = place - end.place
            if math.hypot(gap.x(), gap.y()) <= _RADIUS:
                return end.direction
        return None

    @override
    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        center = QPointF(_SIZE / 2, _SIZE / 2)
        for end in self._get_ends():
            painter.setPen(QPen(QColor(end.color), 2))
            painter.drawLine(center, end.place)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(end.color))
            painter.drawEllipse(end.place, _RADIUS, _RADIUS)
            if sum(end.direction) > 0:
                painter.setPen(QColor("black"))
                size = QPointF(_RADIUS, _RADIUS)
                painter.drawText(
                    QRectF(end.place - size, end.place + size),
                    Qt.AlignmentFlag.AlignCenter,
                    end.name.upper(),
                )
        painter.end()

    def _get_ends(self) -> list[_End]:
        """Return the ends of the axes, the farthest from the user first."""
        if self._camera is None:  # before the first paint
            return []
        position, focal_point, view_up = self._camera
        toward = _normalize(tuple(eye - at for eye, at in zip(position, focal_point)))
        right = _normalize(_cross(view_up, toward))
        up = _cross(toward, right)
        ends: list[_End] = []
        for axis, (name, color) in enumerate(_AXES):
            for sign in (-1.0, 1.0):
                direction = [0.0, 0.0, 0.0]
                direction[axis] = sign
                place = QPointF(
                    _SIZE / 2 + sign * right[axis] * _LENGTH, _SIZE / 2 - sign * up[axis] * _LENGTH
                )
                x, y, z = direction
                ends.append(_End((x, y, z), name, color, place, sign * toward[axis]))
        return sorted(ends, key=lambda end: end.depth)


def _cross(a: Vector, b: Vector) -> Vector:
    return a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]


def _normalize(vector: tuple[float, ...]) -> Vector:
    length = math.hypot(*vector)
    x, y, z = (component / length for component in vector)
    return x, y, z
