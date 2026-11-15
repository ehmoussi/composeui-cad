"""CAD qt widget."""

from __future__ import annotations

import typing
import weakref

from PySide6.QtGui import QMouseEvent
from qtpy.QtCore import Qt
from qtpy.QtCore import Signal as QtSignal
from qtpy.QtWidgets import QApplication, QWidget
from typing_extensions import override

from composeui_cad import Model, Viewer
from composeui_cad._core import render_backend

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
        self._viewer: Viewer | None = None
        self._model: Model | None = None
        self.selected_model: Model | None = None
        self.setAttribute(Qt.WidgetAttribute.WA_PaintOnScreen)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self._pan_position: tuple[int, int] | None = None
        widget_ref = weakref.ref(self)

        def release_on_destroyed() -> None:
            widget = widget_ref()
            if widget is not None:
                widget._release_viewer()  # noqa: SLF001
                widget._model = None  # noqa: SLF001

        self.destroyed.connect(release_on_destroyed)

    def set_model(self, model: Model) -> None:
        if self._viewer is not None:
            self._viewer.display(model)
        self._model = model
        if self.selected_model is not None:
            self.selected_model = None
            self.selection_changed.emit(None)
        self.update()

    def fit_all(self) -> None:
        if self._viewer is not None:
            self._viewer.fit_all()

    def start_viewer(self) -> None:
        if self._viewer is not None:
            msg = "The viewer has already been started"
            raise RuntimeError(msg)
        if render_backend != "x11":
            msg = "QtCadWidget requires the X11 viewer backend"
            raise RuntimeError(msg)
        if QApplication.platformName() != "xcb":
            msg = "QtCadWidget requires Qt's xcb platform"
            raise RuntimeError(msg)
        self._viewer = Viewer(int(self.winId()))
        self.update()

    def _release_viewer(self) -> None:
        self._viewer = None
        self.selected_model = None
        self._pan_position = None

    @override
    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        if self._viewer is None:
            self.start_viewer()
            if self._model is not None and self._viewer is not None:
                self._viewer.display(self._model)

    @override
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

    @override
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

    @override
    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.MiddleButton:
            self._pan_position = None

    @override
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
    def paintEngine(self) -> QPaintEngine | None:  # type: ignore[override]
        return None

    @override
    def paintEvent(self, event: QPaintEvent) -> None:
        if self._viewer is not None:
            self._viewer.redraw()
            return

    @override
    def resizeEvent(self, event: QResizeEvent) -> None:
        if self._viewer is not None:
            self._viewer.resize()
            self.update()

    @override
    def closeEvent(self, event: QCloseEvent) -> None:
        had_selection = self.selected_model is not None
        self._release_viewer()
        if had_selection:
            self.selection_changed.emit(None)
        super().closeEvent(event)
