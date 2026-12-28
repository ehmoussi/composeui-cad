"""What the tests read in a rendered image."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from qtpy.QtGui import QImage


def count_red(image: QImage) -> int:
    """Return the number of pixels that are mostly red."""
    colors = (image.pixelColor(x, y) for x in range(image.width()) for y in range(image.height()))
    return sum(color.red() > color.green() + color.blue() for color in colors)
