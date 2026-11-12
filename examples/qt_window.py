"""Simple cad viewer."""

from __future__ import annotations

import sys
import typing

from PySide6.QtGui import QMouseEvent
from qtpy.QtCore import Qt
from qtpy.QtWidgets import QApplication, QWidget
from typing_extensions import override

from composeui_cad import Viewer, check_step_path

if typing.TYPE_CHECKING:
    from PySide6.QtGui import QPaintEngine
    from qtpy.QtGui import QCloseEvent, QMouseEvent, QPaintEvent, QResizeEvent, QWheelEvent

app = QApplication(sys.argv)


class CadWidget(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.viewer = None
        self.setAttribute(Qt.WidgetAttribute.WA_PaintOnScreen)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self._pan_position: tuple[int, int] | None = None

    def start_viewer(self) -> None:
        self.viewer = Viewer(int(self.winId()))
        self.update()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if self.viewer is None:
            return
        if event.button() == Qt.MouseButton.LeftButton:
            x, y = self._current_pixel_coordinates(event)
            self.viewer.start_rotation(x, y)

        if event.button() == Qt.MouseButton.MiddleButton:
            self._pan_position = self._current_pixel_coordinates(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self.viewer is None:
            return
        if event.buttons() & Qt.MouseButton.LeftButton:
            x, y = self._current_pixel_coordinates(event)
            self.viewer.rotate(x, y)
            self.update()
        elif event.buttons() & Qt.MouseButton.MiddleButton and self._pan_position is not None:
            x, y = self._current_pixel_coordinates(event)
            previous_x, previous_y = self._pan_position
            self.viewer.pan(x - previous_x, previous_y - y)
            self._pan_position = (x, y)
            self.update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.MiddleButton:
            self._pan_position = None

    def wheelEvent(self, event: QWheelEvent) -> None:
        if self.viewer is None:
            return
        steps = event.angleDelta().y() / 120
        if steps != 0.0:
            self.viewer.zoom(1.1**steps)
            self.update()

    def _current_pixel_coordinates(self, event: QMouseEvent) -> tuple[int, int]:
        position = event.position()
        scale = self.devicePixelRatioF()
        return (int(position.x() * scale), int(position.y() * scale))

    @override
    def paintEngine(self) -> QPaintEngine | None:
        return None

    def paintEvent(self, event: QPaintEvent) -> None:
        if self.viewer is not None:
            self.viewer.redraw()
            return

    def resizeEvent(self, event: QResizeEvent) -> None:
        if self.viewer is not None:
            self.viewer.resize()
            self.update()

    def closeEvent(self, event: QCloseEvent) -> None:
        self.viewer = None
        super().closeEvent(event)


widget = CadWidget()
widget.setWindowTitle("CAD viewer")
widget.resize(800, 600)
widget.show()
widget.start_viewer()

model = check_step_path("tests/data/step/screw.step")
widget.viewer.display(model)
del model
widget.update()

print("Qt platform:", app.platformName())
print("Native window ID:", int(widget.winId()))

sys.exit(app.exec())
