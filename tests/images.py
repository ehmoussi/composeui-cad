"""What the tests read in a rendered image."""

from __future__ import annotations

from typing import TYPE_CHECKING

from qtpy.QtCore import QPoint

if TYPE_CHECKING:
    from qtpy.QtGui import QImage

    from composeui_cad.qtcadwidget import QtCadWidget


def count_red(image: QImage) -> int:
    """Return the number of pixels that are mostly red."""
    colors = (image.pixelColor(x, y) for x in range(image.width()) for y in range(image.height()))
    return sum(color.red() > color.green() + color.blue() for color in colors)


def find_top_dot(widget: QtCadWidget, color: str) -> QPoint | None:
    """Return the center of the highest dot of an axis, from the pixels of the screen."""
    image = widget.grab().toImage()
    scale = image.devicePixelRatio()
    size = round(120 * scale)
    for y in range(size):
        columns = [
            x
            for x in range(image.width() - size, image.width())
            if image.pixelColor(x, y).name() == color
        ]
        if columns:
            return QPoint(round(sum(columns) / len(columns) / scale), round(y / scale) + 5)
    return None
