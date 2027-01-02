"""Draws the labels over the CAD widget."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, NamedTuple

from qtpy.QtCore import QPointF, QRectF, QSizeF, Qt
from qtpy.QtGui import QColor, QFontMetricsF, QPainter, QPaintEvent, QPalette, QPen, QPolygonF
from qtpy.QtWidgets import QWidget
from typing_extensions import override

from composeui_cad._labels import ARROW_LENGTH, Projection, place_labels

if TYPE_CHECKING:
    from collections.abc import Sequence

    from composeui_cad._labels import Dimension, Mark, PlacedLabel, Shape
    from composeui_cad.viewer import Camera

# `app/static/labels.js` has the same values for a browser: change both together.
_MARGIN_X, _MARGIN_Y = 7, 3
_LINE_WIDTH = 1.5
_EXTENSION_WIDTH = 1.0
_ARROW_WIDTH = 4.0
_DOT_RADIUS = 3.5
_END_RADIUS = 2.5
# The line of the background's color around a line, so that it shows on each part
_HALO = 2.5
# Of a label whose point is behind a part
_HIDDEN_OPACITY = 0.6
_TEXT_FLAGS = Qt.AlignmentFlag.AlignCenter


class Scene(NamedTuple):
    """The labels to draw, and what the camera sees."""

    marks: Sequence[Mark]
    #: whether the parts hide all the points of each label
    hidden: Sequence[bool]
    camera: Camera
    #: of the faces shown, or ``None`` if no distance needs it
    shape: Shape | None


class LabelLayer(QWidget):
    """Draw the labels. The mouse events go to the widget below."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        # Qt gives a window without a size the one of its children.
        self.resize(parent.size())
        self._scene: Scene | None = None

    def show_scene(self, scene: Scene | None) -> None:
        if scene != self._scene:
            self._scene = scene
            self.update()

    @override
    def paintEvent(self, event: QPaintEvent) -> None:
        if self._scene is not None:
            painter = QPainter(self)
            draw_scene(painter, self._scene, QSizeF(self.size()), self.palette())
            painter.end()


def draw_scene(painter: QPainter, scene: Scene, size: QSizeF, palette: QPalette) -> None:
    """Draw the labels on a picture of the model that has this size."""
    metrics = QFontMetricsF(painter.font())
    projection = Projection(scene.camera, (size.width(), size.height()))
    marks = [
        (mark, _measure(metrics, mark.text), is_hidden)
        for mark, is_hidden in zip(scene.marks, scene.hidden)
    ]
    placed = place_labels(marks, projection, scene.shape)
    placed.sort(key=lambda label: not label.is_hidden)  # the hidden ones under the others
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    for draw in (_draw_lines, _draw_text):  # the texts over all the lines
        for label in placed:
            painter.setOpacity(_HIDDEN_OPACITY if label.is_hidden else 1.0)
            draw(painter, label, palette)
    painter.setOpacity(1.0)


def _measure(metrics: QFontMetricsF, text: str) -> tuple[float, float]:
    size = metrics.size(0, text)
    return size.width() + 2 * _MARGIN_X, size.height() + 2 * _MARGIN_Y


def _draw_lines(painter: QPainter, label: PlacedLabel, palette: QPalette) -> None:
    for color, more in (
        (palette.base().color(), 0.0 if label.is_hidden else _HALO),
        (_get_color(label, palette), 0.0),
    ):
        if label.source is not None:
            painter.setPen(QPen(color, _LINE_WIDTH + more))
            painter.drawLine(QPointF(*label.source), QPointF(*label.box.find_side(label.source)))
        if label.dimension is not None:
            _draw_dimension(painter, label.dimension, color, more)
        radius = _DOT_RADIUS if label.dimension is None else _END_RADIUS
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        for dot in label.dots:
            painter.drawEllipse(QPointF(*dot), radius + more / 2, radius + more / 2)


def _draw_dimension(painter: QPainter, dimension: Dimension, color: QColor, more: float) -> None:
    painter.setPen(QPen(color, _EXTENSION_WIDTH + more))
    for point, beyond in dimension.extensions:
        painter.drawLine(QPointF(*point), QPointF(*beyond))
    start, end = (QPointF(*place) for place in dimension.line)
    gap = end - start
    length = math.hypot(gap.x(), gap.y())
    if length == 0:
        return  # The camera looks along the distance.
    along = QPointF(gap.x() / length, gap.y() / length)
    if dimension.has_outer_arrows:
        along = -along
        out = along * (2 * ARROW_LENGTH)
        painter.setPen(QPen(color, _LINE_WIDTH + more))
        painter.drawLine(start, start + out)
        painter.drawLine(end, end - out)
    painter.setPen(QPen(color, _LINE_WIDTH + more))
    painter.drawLine(start, end)
    painter.setPen(QPen(color, more) if more else QPen(Qt.PenStyle.NoPen))
    painter.setBrush(color)
    across = QPointF(-along.y(), along.x()) * _ARROW_WIDTH
    for tip, back in ((start, along * ARROW_LENGTH), (end, -along * ARROW_LENGTH)):
        painter.drawPolygon(QPolygonF([tip, tip + back + across, tip + back - across]))


def _draw_text(painter: QPainter, label: PlacedLabel, palette: QPalette) -> None:
    frame = QRectF(*label.box)
    painter.setPen(QPen(_get_color(label, palette), 1))
    painter.setBrush(palette.base())
    painter.drawRoundedRect(frame, 4, 4)
    painter.setPen(palette.text().color())
    painter.drawText(frame, _TEXT_FLAGS, label.text)


def _get_color(label: PlacedLabel, palette: QPalette) -> QColor:
    return palette.text().color() if label.color is None else QColor(label.color)
