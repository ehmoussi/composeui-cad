"""CAD qt widget."""

from __future__ import annotations

import typing

from PySide6.QtGui import QMouseEvent
from qtpy.QtCore import Qt
from qtpy.QtCore import Signal as QtSignal
from qtpy.QtWidgets import QWidget
from typing_extensions import assert_type, override

from composeui_cad import Model, Viewer

if typing.TYPE_CHECKING:
    from PySide6.QtGui import QPaintEngine
    from qtpy.QtGui import (
        QCloseEvent,
        QMouseEvent,
        QPaintEvent,
        QResizeEvent,
        QShowEvent,
        QWheelEvent,
    )


class QtCadWidget(QWidget):
    selection_changed = QtSignal(object)

    def __init__(self) -> None:
        super().__init__()
        self._viewer = None
        self._model: Model | None = None
        self.selected_model: Model | None = None
        self.setAttribute(Qt.WidgetAttribute.WA_PaintOnScreen)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self._pan_position: tuple[int, int] | None = None

    def set_model(self, model: Model) -> None:
        if self._model is not None:
            msg = "A model has already been set"
            raise RuntimeError(msg)
        if self._viewer is not None:
            self._viewer.display(model)
        self._model = model
        self.update()

    def fit_all(self) -> None:
        if self._viewer is not None:
            self._viewer.fit_all()

    def start_viewer(self) -> None:
        if self._viewer is not None:
            msg = "The viewer has already been started"
            raise RuntimeError(msg)
        self._viewer = Viewer(int(self.winId()))
        self.update()

    def release_viewer(self) -> None:
        self._viewer = None
        self._model = None
        self.selected_model = None
        self._pan_position = None

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        if self._viewer is None:
            self.start_viewer()
            if self._model is not None:
                self._viewer.display(self._model)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if self._viewer is None:
            return
        if event.button() == Qt.MouseButton.LeftButton:
            x, y = self._current_pixel_coordinates(event)
            self._viewer.start_rotation(x, y)
        if event.button() == Qt.MouseButton.RightButton:
            x, y = self._current_pixel_coordinates(event)
            selected = self._viewer.select_at(x, y)
            selected_model = self._model if selected else None
            if selected_model is not self.selected_model:
                self.selected_model = selected_model
                self.selection_changed.emit(selected_model)
            self.update()
        if event.button() == Qt.MouseButton.MiddleButton:
            self._pan_position = self._current_pixel_coordinates(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._viewer is None:
            return
        if event.buttons() & Qt.MouseButton.LeftButton:
            x, y = self._current_pixel_coordinates(event)
            self._viewer.rotate(x, y)
            self.update()
        elif event.buttons() & Qt.MouseButton.MiddleButton and self._pan_position is not None:
            x, y = self._current_pixel_coordinates(event)
            previous_x, previous_y = self._pan_position
            self._viewer.pan(x - previous_x, previous_y - y)
            self._pan_position = (x, y)
            self.update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.MiddleButton:
            self._pan_position = None

    def wheelEvent(self, event: QWheelEvent) -> None:
        if self._viewer is None:
            return
        steps = event.angleDelta().y() / 120
        if steps != 0.0:
            self._viewer.zoom(1.1**steps)
            self.update()

    def _current_pixel_coordinates(self, event: QMouseEvent) -> tuple[int, int]:
        position = event.position()
        scale = self.devicePixelRatioF()
        return (int(position.x() * scale), int(position.y() * scale))

    @override
    def paintEngine(self) -> QPaintEngine | None:
        return None

    def paintEvent(self, event: QPaintEvent) -> None:
        if self._viewer is not None:
            self._viewer.redraw()
            return

    def resizeEvent(self, event: QResizeEvent) -> None:
        if self._viewer is not None:
            self._viewer.resize()
            self.update()

    def closeEvent(self, event: QCloseEvent) -> None:
        self.release_viewer()
        super().closeEvent(event)
